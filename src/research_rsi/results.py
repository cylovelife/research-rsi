"""Structural checks for a results ledger. @author cylovelife

Reviewers reject empirical claims for a short list of reasons: missing denominator,
no uncertainty, uncorrected multiple comparisons, and an effect attributed to a cause
without a negative control. Those are form errors, not judgement calls, so they can be
checked mechanically. What this module cannot check is whether the number is real.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from research_rsi.report import CheckReport, Issue, is_placeholder

DIRECTIONS = frozenset({"higher", "lower"})
NO_CORRECTION = frozenset({"", "none", "n/a"})
LOW_POWER = 30


def _require_text(row: dict[str, object], key: str, subject: str, issues: list[Issue]) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        issues.append(Issue("missing_field", subject, f"{key} must be non-empty text"))
        return ""
    if is_placeholder(value):
        issues.append(Issue("placeholder_text", subject, f"{key} still contains a template marker"))
        return ""
    return value.strip()


def _require_count(
    row: dict[str, object], key: str, subject: str, issues: list[Issue]
) -> int | None:
    value = row.get(key)
    if type(value) is not int or value < 0:
        issues.append(Issue("invalid_count", subject, f"{key} must be a non-negative integer"))
        return None
    return value


def _require_number(
    row: dict[str, object], key: str, subject: str, issues: list[Issue]
) -> float | None:
    value = row.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        issues.append(Issue("invalid_number", subject, f"{key} must be a number"))
        return None
    if not math.isfinite(value):
        issues.append(Issue("invalid_number", subject, f"{key} must be finite"))
        return None
    return float(value)


def audit_results(path: Path) -> CheckReport:
    """Check denominators, uncertainty, multiplicity and attribution controls."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("Unsupported results schema_version")
    comparisons = payload.get("comparisons")
    if not isinstance(comparisons, list) or not comparisons:
        raise ValueError("comparisons must be a non-empty list")

    issues: list[Issue] = []
    seen: set[str] = set()
    for index, row in enumerate(comparisons):
        if not isinstance(row, dict):
            raise ValueError("comparison entries must be objects")
        subject = str(row.get("id") or f"comparison[{index}]")
        if subject in seen:
            issues.append(Issue("duplicate_comparison", subject, "Comparison IDs must be unique"))
        seen.add(subject)
        _require_text(row, "claim", subject, issues)
        metric = _require_text(row, "metric", subject, issues)
        unit = _require_text(row, "sample_unit", subject, issues)
        _require_text(row, "ci_method", subject, issues)
        direction = row.get("direction")
        if direction not in DIRECTIONS:
            issues.append(
                Issue(
                    "unknown_direction", subject, f"direction must be one of {sorted(DIRECTIONS)}"
                )
            )

        planned = _require_count(row, "n_planned", subject, issues)
        executed = _require_count(row, "n_executed", subject, issues)
        excluded = _require_count(row, "n_excluded", subject, issues)
        reasons = row.get("exclusion_reasons", [])
        if not isinstance(reasons, list) or not all(isinstance(item, str) for item in reasons):
            issues.append(
                Issue("invalid_field", subject, "exclusion_reasons must be a list of strings")
            )
            reasons = []

        analyzed: int | None = None
        if planned is not None and executed is not None:
            if executed > planned:
                issues.append(
                    Issue(
                        "denominator_mismatch",
                        subject,
                        "n_executed exceeds n_planned; reuse of planned slots",
                    )
                )
            if excluded is not None:
                analyzed = executed - excluded
                if analyzed < 1:
                    issues.append(Issue("no_analysis_denominator", subject, "Nothing was analysed"))
        if excluded and not reasons:
            issues.append(
                Issue(
                    "unexplained_exclusions", subject, "n_excluded > 0 requires exclusion_reasons"
                )
            )
        if reasons and excluded == 0:
            issues.append(
                Issue("phantom_exclusions", subject, "exclusion_reasons listed but n_excluded is 0")
            )

        estimate = _require_number(row, "estimate", subject, issues)
        low = _require_number(row, "ci_low", subject, issues)
        high = _require_number(row, "ci_high", subject, issues)
        if low is not None and high is not None:
            if low >= high:
                issues.append(Issue("empty_interval", subject, "ci_low must be below ci_high"))
            elif estimate is not None and not (low <= estimate <= high):
                issues.append(
                    Issue(
                        "estimate_outside_interval",
                        subject,
                        "Point estimate lies outside its interval",
                    )
                )
        p_value = row.get("p_value")
        if p_value is not None:
            if isinstance(p_value, bool) or not isinstance(p_value, (int, float)):
                issues.append(Issue("invalid_p_value", subject, "p_value must be numeric"))
            elif not 0 <= float(p_value) <= 1:
                issues.append(Issue("invalid_p_value", subject, "p_value must be within [0, 1]"))

        if row.get("attribution") is True:
            control = row.get("negative_control")
            if not isinstance(control, str) or len(control.strip()) < 8:
                issues.append(
                    Issue(
                        "missing_negative_control",
                        subject,
                        "An attributed effect needs a control that could have reproduced it",
                    )
                )
        if analyzed is not None and analyzed < LOW_POWER:
            issues.append(
                Issue(
                    "small_sample",
                    subject,
                    f"{analyzed} analysed {unit or 'units'}; report the interval, "
                    "do not claim precision",
                    severity="warning",
                )
            )
        if metric and estimate in {0.0, 1.0}:
            issues.append(
                Issue(
                    "boundary_estimate",
                    subject,
                    "Estimate hits a boundary; suspect leakage or a ceiling",
                    severity="warning",
                )
            )

    multiplicity = payload.get("multiplicity") or {}
    if not isinstance(multiplicity, dict):
        raise ValueError("multiplicity must be an object")
    n_tests = multiplicity.get("n_tests", len(comparisons))
    if type(n_tests) is not int or n_tests < len(comparisons):
        issues.append(
            Issue(
                "underreported_tests", "multiplicity", "n_tests is below the number of comparisons"
            )
        )
    if type(n_tests) is not int:
        n_tests = len(comparisons)
    correction = str(multiplicity.get("correction", "")).strip().lower()
    if n_tests > 1 and correction in NO_CORRECTION:
        issues.append(
            Issue(
                "uncorrected_multiplicity",
                "multiplicity",
                f"{n_tests} tests reported without a correction; name the method or drop the claim",
            )
        )
    if n_tests > 1 and correction not in NO_CORRECTION and len(correction) < 4:
        issues.append(Issue("vague_correction", "multiplicity", "Name the correction method"))

    return CheckReport(
        name="results",
        checked=len(comparisons),
        issues=tuple(issues),
        notes=(f"comparisons: {len(comparisons)}", f"tests declared: {n_tests}"),
    )
