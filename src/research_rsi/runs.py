"""Append-only run ledger bound to a frozen protocol. @author cylovelife

Field work fails in a specific way: the experiment that was run is not the experiment
that was frozen. The ledger records, per run, the protocol hash observed at logging
time, so a later protocol edit surfaces as drift instead of silent history rewriting.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from research_rsi.artifacts import read_object
from research_rsi.protocol import model_call_limit
from research_rsi.report import CheckReport, Issue

LEDGER = "runs.jsonl"


def _digest(path: Path) -> str:
    hasher = hashlib.sha256()
    hasher.update(path.read_bytes())
    return hasher.hexdigest()


def _entries(directory: Path) -> list[dict[str, object]]:
    ledger = directory / LEDGER
    if not ledger.is_file():
        return []
    rows = []
    for line in ledger.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("Ledger lines must be JSON objects")
            rows.append(row)
    return rows


def _call_count(row: dict[str, object], protocol: dict[str, object]) -> int | None:
    count = row.get("model_calls", None if protocol.get("schema_version") == 3 else 0)
    return count if type(count) is int and count >= 0 else None


def log_run(directory: Path, record: Path) -> dict[str, object]:
    """Append one run record; refuse duplicates and non-numeric metrics."""
    payload = json.loads(record.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Run record must be a JSON object")
    run_id = payload.get("run_id")
    if not isinstance(run_id, str) or not run_id.strip():
        raise ValueError("run_id must be non-empty text")
    exit_code = payload.get("exit_code")
    if type(exit_code) is not int:
        raise ValueError("exit_code must be an integer")
    protocol = directory / "protocol.json"
    spec = read_object(protocol) if protocol.is_file() else {}
    if _call_count(payload, spec) is None:
        raise ValueError("model_calls must be a non-negative integer")
    cost = payload.get("cost_cny", 0)
    if isinstance(cost, bool) or not isinstance(cost, (int, float)) or cost < 0:
        raise ValueError("cost_cny must be a non-negative number")
    metrics = payload.get("metrics", {})
    if not isinstance(metrics, dict) or not all(
        isinstance(key, str) and isinstance(value, (int, float)) and not isinstance(value, bool)
        for key, value in metrics.items()
    ):
        raise ValueError("metrics must map names to numbers")
    artifacts = payload.get("artifacts", [])
    if not isinstance(artifacts, list) or not all(isinstance(item, str) for item in artifacts):
        raise ValueError("artifacts must be a list of paths")

    existing = _entries(directory)
    if any(row.get("run_id") == run_id for row in existing):
        raise FileExistsError(f"Run already logged: {run_id}")

    freeze = directory / "freeze.json"
    entry: dict[str, object] = {
        **payload,
        "logged_at": datetime.now(UTC).isoformat(),
        "protocol_sha256": _digest(protocol) if protocol.is_file() else None,
        "frozen_at": None,
    }
    if freeze.is_file():
        receipt = json.loads(freeze.read_text(encoding="utf-8"))
        entry["frozen_at"] = receipt.get("frozen_at")
    with (directory / LEDGER).open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def report_runs(directory: Path) -> CheckReport:
    """Compare logged runs against the current protocol and its declared budget."""
    rows = _entries(directory)
    issues: list[Issue] = []
    if not rows:
        raise ValueError(f"No run ledger at {directory / LEDGER}")
    protocol = directory / "protocol.json"
    current = _digest(protocol) if protocol.is_file() else None
    payload = read_object(protocol) if protocol.is_file() else {}
    budget = model_call_limit(payload) if protocol.is_file() else None
    ceiling = str(budget) if budget is not None else "unbounded"
    if not protocol.is_file():
        ceiling = "unknown (no protocol)"
    elif budget is None and payload["schema_version"] < 3:
        ceiling += " (legacy zero)"
    failures = 0
    calls = 0
    cost = 0.0
    for row in rows:
        run_id = str(row.get("run_id"))
        if row.get("protocol_sha256") != current:
            issues.append(
                Issue(
                    "protocol_drift",
                    run_id,
                    "Run logged under a different protocol; the comparison no longer holds",
                )
            )
        if row.get("exit_code") != 0:
            failures += 1
        count = _call_count(row, payload)
        if count is None:
            issues.append(
                Issue("invalid_model_calls", run_id, "Expected explicit non-negative model_calls")
            )
        else:
            calls += count
        cost += float(row.get("cost_cny", 0) or 0)
        if not row.get("metrics"):
            issues.append(
                Issue(
                    "missing_metrics",
                    run_id,
                    "No metrics recorded; the run answers no question",
                    severity="warning",
                )
            )

    if budget is not None and calls > budget:
        issues.append(
            Issue(
                "budget_exceeded",
                "budget",
                f"{calls} model calls against a frozen ceiling of {budget}; amend in a new cycle",
            )
        )
    return CheckReport(
        name="runs",
        checked=len(rows),
        issues=tuple(issues),
        notes=(
            f"runs: {len(rows)}",
            f"non-zero exits: {failures}",
            f"model calls: {calls}",
            f"model call limit: {ceiling}",
            f"cost: {cost:.2f}",
            "Failed runs are data; deleting them is not.",
        ),
    )
