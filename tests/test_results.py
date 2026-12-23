"""Results ledger contracts: denominators, intervals, multiplicity, controls. @author cylovelife"""

import json
from pathlib import Path

from research_rsi.results import audit_results


def ledger(tmp_path: Path, **overrides: object) -> Path:
    comparison: dict[str, object] = {
        "id": "c1",
        "claim": "Case folding improves title matching accuracy on synthetic pairs",
        "metric": "accuracy",
        "direction": "higher",
        "sample_unit": "task",
        "n_planned": 60,
        "n_executed": 58,
        "n_excluded": 3,
        "exclusion_reasons": ["timeout", "invalid_title"],
        "estimate": 0.42,
        "ci_low": 0.31,
        "ci_high": 0.53,
        "ci_method": "paired bootstrap, 10k resamples",
        "test": "paired sign test",
        "p_value": 0.02,
        "attribution": True,
        "negative_control": "randomised grouping reproduced no gain",
    }
    comparison.update(overrides)
    payload = {
        "schema_version": 1,
        "comparisons": [comparison],
        "multiplicity": {"n_tests": 1, "correction": "none"},
    }
    path = tmp_path / "results.json"
    path.write_text(json.dumps(payload))
    return path


def codes(path: Path) -> set[str]:
    return {issue.code for issue in audit_results(path).errors}


def test_complete_results_are_consistent(tmp_path: Path) -> None:
    assert audit_results(ledger(tmp_path)).consistent


def test_estimate_outside_interval_blocks(tmp_path: Path) -> None:
    assert "estimate_outside_interval" in codes(ledger(tmp_path, estimate=0.61))


def test_executed_above_planned_blocks(tmp_path: Path) -> None:
    assert "denominator_mismatch" in codes(ledger(tmp_path, n_executed=61))


def test_exclusions_need_reasons(tmp_path: Path) -> None:
    assert "unexplained_exclusions" in codes(ledger(tmp_path, exclusion_reasons=[]))


def test_all_excluded_blocks(tmp_path: Path) -> None:
    assert "no_analysis_denominator" in codes(ledger(tmp_path, n_executed=3))


def test_attribution_needs_control(tmp_path: Path) -> None:
    assert "missing_negative_control" in codes(ledger(tmp_path, negative_control=""))


def test_multiple_tests_need_correction(tmp_path: Path) -> None:
    path = ledger(tmp_path)
    payload = json.loads(path.read_text())
    payload["multiplicity"] = {"n_tests": 4, "correction": "none"}
    path.write_text(json.dumps(payload))
    assert "uncorrected_multiplicity" in codes(path)


def test_small_sample_is_a_warning_not_a_block(tmp_path: Path) -> None:
    report = audit_results(
        ledger(tmp_path, n_planned=12, n_executed=12, n_excluded=0, exclusion_reasons=[])
    )
    assert report.consistent
    assert "small_sample" in {issue.code for issue in report.warnings}


def test_template_placeholder_blocks(tmp_path: Path) -> None:
    assert "placeholder_text" in codes(ledger(tmp_path, claim="REPLACE: the sentence"))
