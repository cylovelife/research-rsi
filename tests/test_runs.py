"""Run ledger contracts: append-only, drift detection, budget ceilings. @author cylovelife"""

import json
from pathlib import Path

import pytest

from research_rsi.protocol import create_cycle, freeze_cycle
from research_rsi.runs import log_run, report_runs


def cycle(
    tmp_path: Path, max_calls: int | None = 100, version: int | None = None, omit: bool = False
) -> Path:
    path = tmp_path / "cycle"
    create_cycle(path)
    protocol = json.loads((path / "protocol.json").read_text())
    for key, value in protocol.items():
        if isinstance(value, str) and not value.strip():
            protocol[key] = f"Defined {key} for this test"
    if version is not None:
        protocol["schema_version"] = version
    if omit:
        protocol.pop("max_model_calls")
    else:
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


@pytest.mark.parametrize(
    "version,limit,omit", [(1, 0, False), (2, 0, False), (3, None, True), (3, None, False)]
)
def test_unbounded_is_visible(tmp_path: Path, version: int, limit: int | None, omit: bool) -> None:
    path = cycle(tmp_path, limit, version, omit)
    log_run(path, record(tmp_path))
    report = report_runs(path)
    assert report.consistent
    assert "unbounded" in str(report.notes)
    assert ("legacy" in str(report.notes)) == (version < 3)


@pytest.mark.parametrize("limit", [0, 1])
def test_inclusive_budget_counts_failed_runs(tmp_path: Path, limit: int) -> None:
    path = cycle(tmp_path, limit)
    assert json.loads((path / "protocol.json").read_text())["schema_version"] == 3
    log_run(path, record(tmp_path, model_calls=limit, exit_code=1))
    assert report_runs(path).consistent
    log_run(path, record(tmp_path, "next", model_calls=1))
    assert "budget_exceeded" in {i.code for i in report_runs(path).errors}


@pytest.mark.parametrize("invalid", [None, True, -1, "0"])
def test_bad_or_missing_counts_cannot_clear_limit(tmp_path: Path, invalid: object) -> None:
    path = cycle(tmp_path, 0)
    entry = log_run(path, record(tmp_path, model_calls=0))
    if invalid is None:
        del entry["model_calls"]
    else:
        entry["model_calls"] = invalid
    (path / "runs.jsonl").write_text(json.dumps(entry))
    assert "invalid_model_calls" in {i.code for i in report_runs(path).errors}


def test_missing_count_rejected_before_irreversible_append(tmp_path: Path) -> None:
    path = cycle(tmp_path, 0)
    p = record(tmp_path)
    data = json.loads(p.read_text())
    del data["model_calls"]
    p.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="model_calls"):
        log_run(path, p)
    assert not (path / "runs.jsonl").exists()
    log_run(path, record(tmp_path, model_calls=0))
    assert report_runs(path).consistent
