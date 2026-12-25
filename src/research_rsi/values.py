"""Check explicitly selected numeric literals in a unique quoted passage."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from research_rsi.report import Issue

COUNTS = ("n_planned", "n_executed", "n_excluded", "n_analyzed", "numerator", "denominator")
FIELDS = (*COUNTS, "estimate", "ci_low", "ci_high")
NUMBER = re.compile(
    r"(?:(?P<sign>[+−-])\s*)?"
    r"(?P<number>(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?|\.[0-9]+)"
    r"(?P<exponent>[Ee][+−-]?[0-9]+)?(?:\s*(?P<suffix>[%％]|pp\b|个百分点|百分点))?",
    re.IGNORECASE,
)


def _matches(match: re.Match[str], source: object, unit: object, decimals: int) -> bool:
    if type(source) not in (float, int) or match["exponent"]:
        return False
    digits = match["number"].replace(",", "")
    if len(digits.partition(".")[2]) != decimals:
        return False
    scale = 1
    suffix = match["suffix"]
    if suffix:
        units = ("proportion", "percent") if suffix in ("%", "％") else ("fraction_delta", "pp")
        if unit not in units:
            return False
        if unit == units[0]:
            scale = 100
    try:
        expected = (Decimal(str(source)) * scale).quantize(
            Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP
        )
        actual = Decimal((match["sign"] or "").replace("−", "-") + digits)
        return actual == expected and actual.is_signed() == expected.is_signed()
    except InvalidOperation:
        return False


def check_values(
    claim_id: str,
    text: str,
    offset: int | None,
    spans: set[tuple[int, int]],
    bindings: tuple[dict[str, object], ...],
    rows: list[dict[str, object]],
    issues: list[Issue],
) -> tuple[tuple[dict[str, object], ...], tuple[int, ...]]:
    """Return checked literals and all token positions still requiring review."""
    tokens = list(NUMBER.finditer(text))
    by_id = {row["id"]: row for row in rows}
    checks = []
    seen: set[int] = set()
    unchecked = set(range(1, len(tokens) + 1))
    for binding in bindings:
        index = binding.get("index")
        field = binding.get("field")
        ref = binding.get("comparison_id")
        decimals = binding.get("decimals")
        if (
            set(binding) != {"index", "field", "comparison_id", "decimals"}
            or type(index) is not int
            or index < 1
            or index in seen
            or not isinstance(ref, str)
            or not ref.strip()
            or field not in FIELDS
            or type(decimals) is not int
            or not 0 <= decimals <= 15
            or (field in COUNTS and decimals != 0)
        ):
            raise ValueError(f"Invalid or duplicate value_checks entry for {claim_id}")
        seen.add(index)
        token = tokens[index - 1] if index <= len(tokens) else None
        row = by_id.get(ref)
        verified = False
        if offset is None:
            issues.append(Issue("unlocated_value", claim_id, "Need a unique quote in manuscript"))
        elif row is None or row.get(field) is None:
            issues.append(Issue("unlinked_value", claim_id, f"No linked source for {ref}.{field}"))
        elif (
            token is None
            or (offset + token.start(), offset + token.end()) not in spans
            or not _matches(
                token, row[field], None if field in COUNTS else row.get("unit"), decimals
            )
        ):
            issues.append(
                Issue("value_mismatch", claim_id, f"Number {index} differs from {ref}.{field}")
            )
        else:
            verified = True
            unchecked.remove(index)
        checks.append(
            {**binding, "literal": token[0].strip() if token else None, "verified": verified}
        )
    return tuple(checks), tuple(sorted(unchecked))
