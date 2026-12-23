"""Run ledger contracts: append-only, drift detection, budget ceilings. @author cylovelife"""

import json
from pathlib import Path

import pytest

from research_rsi.protocol import create_cycle, freeze_cycle
from research_rsi.runs import log_run, report_runs


def cycle(tmp_path: Path, max_calls: int = 100) -> Path:
    path = tmp_path / "cycle"
    create_cycle(path)
    protocol = json.loads((path / "protocol.json").read_text())
    for key, value in protocol.items():
        if isinstance(value, str) and not value.strip():
            protocol[key] = f"Defined {key} for this test"
    protocol["max_model_calls"] = max_calls
    protocol["inputs"] = ["spec.md"]
    (path / "spec.md").write_text("evaluation specification")
    (path / "protocol.json").write_text(json.dumps(protocol))
    freeze_cycle(path)
    return path


def record(tmp_path: Path, run_id: str = "r1", **overrides: object) -> Path:
    payload: dict[str, object] = {
        "run_id": run_id,
        "started_at": "2026-12-09T10:00:00+08:00",
        "exit_code": 0,
        "model_calls": 20,
        "cost_cny": 1.5,
        "metrics": {"accuracy": 0.42},
        "artifacts": ["out/metrics.json"],
    }
    payload.update(overrides)
    path = tmp_path / f"{run_id}.json"
    path.write_text(json.dumps(payload))
    return path


def test_log_then_report_is_consistent(tmp_path: Path) -> None:
    path = cycle(tmp_path)
    log_run(path, record(tmp_path))
    report = report_runs(path)
    assert report.consistent, report.issues
    assert "runs: 1" in report.notes


def test_duplicate_run_id_rejected(tmp_path: Path) -> None:
    path = cycle(tmp_path)
    log_run(path, record(tmp_path))
    with pytest.raises(FileExistsError):
        log_run(path, record(tmp_path))


def test_protocol_edit_surfaces_as_drift(tmp_path: Path) -> None:
    path = cycle(tmp_path)
    log_run(path, record(tmp_path))
    protocol = json.loads((path / "protocol.json").read_text())
    protocol["primary_metric"] = "a different metric chosen later"
    (path / "protocol.json").write_text(json.dumps(protocol))
    assert "protocol_drift" in {issue.code for issue in report_runs(path).errors}


def test_budget_ceiling_is_enforced(tmp_path: Path) -> None:
    path = cycle(tmp_path, max_calls=10)
    log_run(path, record(tmp_path))
    assert "budget_exceeded" in {issue.code for issue in report_runs(path).errors}


def test_failed_run_without_metrics_only_warns(tmp_path: Path) -> None:
    path = cycle(tmp_path)
    log_run(path, record(tmp_path, exit_code=1, metrics={}))
    report = report_runs(path)
    assert report.consistent
    assert "missing_metrics" in {issue.code for issue in report.warnings}
    assert "non-zero exits: 1" in report.notes


def test_empty_ledger_is_an_error_not_a_pass(tmp_path: Path) -> None:
    path = cycle(tmp_path)
    with pytest.raises(ValueError, match="No run ledger"):
        report_runs(path)
