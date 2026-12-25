"""Connect development cases, paired workflow results, and recoverable revisions."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean

from research_rsi.artifacts import digest, local_file, read_object, snapshot
from research_rsi.protocol import verify_cycle
from research_rsi.report import is_placeholder
from research_rsi.results import audit_results

DECISIONS = ("adopt", "reject", "inconclusive", "stopped")


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or is_placeholder(value):
        raise ValueError("Expected non-placeholder text")
    return value.strip()


def _number(value: object) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Expected a finite number")
    return float(value)


def _rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list) or not value or not all(isinstance(x, dict) for x in value):
        raise ValueError("Expected a nonempty list of objects")
    return value


@dataclass(frozen=True)
class Case:
    task_id: str
    paper_id: str
    stage: str
    failure: str
    observation: str
    change: str
    path: str
    sha256: str


def _cases(root: Path) -> list[Case]:
    book = read_object(local_file(root, "cases.json"))
    if book.get("schema_version") != 1:
        raise ValueError("Unsupported case schema")
    cases = []
    for item in _rows(book.get("cases")):
        case = Case(**{key: _text(item.get(key)) for key in Case.__annotations__})
        if digest(local_file(root, case.path)) != case.sha256:
            raise ValueError(f"Case evidence changed: {case.task_id}")
        cases.append(case)
    return cases


def audit_cases(roots: list[Path]) -> dict[str, object]:
    """Group recurring failure types across explicit casebooks, without crawling projects."""
    groups: dict[str, list[Case]] = {}
    for root in roots:
        for case in _cases(root):
            groups.setdefault(case.failure, []).append(case)
    return {
        key: {
            "papers": sorted({c.paper_id for c in group}),
            "tasks": sorted({c.task_id for c in group}),
            "changes": sorted({c.change for c in group}),
            "stages": sorted({c.stage for c in group}),
        }
        for key, group in groups.items()
    }


@dataclass(frozen=True)
class Plan:
    baseline: str
    candidate: str
    primary_metric: str
    direction: str
    minimum: float
    cost_metric: str
    ceiling: float
    tasks: tuple[str, ...]
    guards: dict[str, float]


def validate_plan(root: Path, protocol: dict[str, object]) -> Plan:
    """Check opt-in workflow fields before freezing and when consuming the cycle."""
    spec = protocol.get("workflow")
    if not isinstance(spec, dict) or protocol.get("sample_unit") != "task":
        raise ValueError("Expected workflow plan with sample_unit=task")
    tasks = spec.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("List the planned evaluation tasks")
    guards = spec.get("guards", {})
    if not isinstance(guards, dict):
        raise ValueError("Expected a mapping of guard metrics to upper bounds")
    unknown = set(spec) - {
        "guards",
        "tasks",
        "direction",
        "min_gain",
        "cost_metric",
        "max_cost_increase",
    }
    if unknown:
        raise ValueError(f"Unknown workflow fields: {sorted(unknown)}")
    plan = Plan(
        _text(protocol.get("baseline")),
        _text(protocol.get("candidate")),
        _text(protocol.get("primary_metric")),
        _text(spec.get("direction")),
        _number(spec.get("min_gain")),
        _text(spec.get("cost_metric")),
        _number(spec.get("max_cost_increase")),
        tuple(map(_text, tasks)),
        {_text(key): _number(value) for key, value in guards.items()},
    )
    if plan.direction not in ("lower", "higher") or plan.minimum <= 0:
        raise ValueError("Expected lower/higher and positive min_gain")
    if plan.primary_metric == plan.cost_metric or len(set(plan.tasks)) != len(tasks):
        raise ValueError("Distinct metrics and unique task IDs required")
    if len(plan.guards) != len(guards) or {plan.primary_metric, plan.cost_metric}.intersection(
        plan.guards
    ):
        raise ValueError("Duplicate guard metric")
    cases = _cases(root)
    if set(plan.tasks).intersection(c.task_id for c in cases):
        raise ValueError("Development task reused for evaluation")
    required = {"cases.json", plan.baseline, plan.candidate, *(c.path for c in cases)}
    inputs = protocol.get("inputs")
    if (
        not isinstance(inputs, list)
        or not all(isinstance(i, str) for i in inputs)
        or not required.issubset(inputs)
    ):
        raise ValueError("Freeze cases, sources, baseline and candidate together")
    if {"results.json", "decision.json"}.intersection(inputs):
        raise ValueError("Do not freeze outcomes as workflow inputs")
    if digest(local_file(root, plan.baseline)) == digest(local_file(root, plan.candidate)):
        raise ValueError("Candidate and baseline are identical")
    return plan


def _paired(row: dict[str, object], plan: Plan, metric: str, direction: str) -> float:
    if (row.get("metric"), row.get("direction"), row.get("sample_unit")) != (
        metric,
        direction,
        "task",
    ):
        raise ValueError(f"Metric or direction differs from plan: {metric}")
    if (
        any(row.get(k) != len(plan.tasks) for k in ("n_planned", "n_executed"))
        or row.get("n_excluded") != 0
    ):
        raise ValueError("Workflow adoption requires every planned pair")
    pairs = row.get("pairs")
    if not isinstance(pairs, dict) or set(pairs) != set(plan.tasks):
        raise ValueError("Paired observations must match planned tasks")
    differences = []
    for pair in pairs.values():
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("Expected [baseline, candidate] per task")
        before, after = map(_number, pair)
        if metric == plan.cost_metric and min(before, after) < 0:
            raise ValueError("Negative cost")
        differences.append(after - before)
    delta = fmean(differences)
    if not math.isclose(delta, _number(row.get("estimate")), abs_tol=1e-12):
        raise ValueError(f"Paired mean disagrees with estimate: {metric}")
    return delta


@dataclass(frozen=True)
class Evaluation:
    eligible: bool
    reasons: tuple[str, ...]
    tasks: int
    gain: float
    cost_increase: float
    guard_changes: dict[str, float]
    results_sha256: str
    warnings: tuple[str, ...]
    limitation: str = (
        "Declared intervals and exposure are not independently verified. "
        "Eligibility does not establish effectiveness or install a revision."
    )


def _evaluate(root: Path, plan: Plan, protocol_hash: str) -> Evaluation:
    path = local_file(root, "results.json")
    fingerprint = digest(path)
    report = audit_results(path)
    if not report.consistent:
        raise ValueError("Invalid results: " + ", ".join(issue.code for issue in report.errors))
    data = read_object(path)
    if data.get("protocol_sha256") != protocol_hash:
        raise ValueError("Results reference a different protocol")
    rows = _rows(data.get("comparisons"))
    by_id = {_text(row.get("id")): row for row in rows}
    if not {"primary", "cost"}.issubset(by_id) or len(rows) != len(by_id):
        raise ValueError("Expected unique IDs including primary and cost")
    primary, cost = by_id.pop("primary"), by_id.pop("cost")
    guards = {_text(row.get("metric")): row for row in by_id.values()}
    if len(guards) != len(by_id) or guards.keys() != plan.guards.keys():
        raise ValueError("Quality guards differ from frozen plan")
    delta = _paired(primary, plan, plan.primary_metric, plan.direction)
    increase = _paired(cost, plan, plan.cost_metric, "lower")
    higher = plan.direction == "higher"
    gain = delta if higher else -delta
    lower_gain = _number(primary["ci_low"]) if higher else -_number(primary["ci_high"])
    reasons = []
    if any("interval_kind" in row and row["interval_kind"] != "confidence" for row in rows):
        reasons.append("Descriptive ranges cannot support workflow adoption")
    if len(plan.tasks) < 8:
        reasons.append("Fewer than eight paired tasks")
    if data.get("exposure") != "unseen":
        reasons.append("Evaluation not declared unseen")
    if lower_gain < plan.minimum:
        reasons.append("Gain interval does not clear the frozen minimum")
    if _number(cost["ci_high"]) > plan.ceiling:
        reasons.append("Cost interval exceeds the frozen maximum")
    guard_changes = {}
    for metric, row in guards.items():
        guard_changes[metric] = _paired(row, plan, metric, "lower")
        if _number(row["ci_high"]) > plan.guards[metric]:
            reasons.append(f"Quality guard exceeded: {metric}")
    if digest(path) != fingerprint:
        raise ValueError("Results changed during evaluation")
    return Evaluation(
        not reasons,
        tuple(reasons),
        len(plan.tasks),
        gain,
        increase,
        guard_changes,
        fingerprint,
        tuple(f"{i.subject}: {i.message}" for i in report.warnings),
    )


def _verified(root: Path) -> tuple[Plan, str, str]:
    for name in ("protocol.json", "freeze.json"):
        local_file(root, name)
    receipt = verify_cycle(root)
    if receipt["schema_version"] != 2:
        raise ValueError("Workflow evaluation requires a schema-2 receipt")
    plan = validate_plan(root, read_object(root / "protocol.json"))
    return plan, receipt["files"]["protocol.json"], receipt["receipt_sha256"]


def evaluate_workflow(root: Path) -> Evaluation:
    plan, protocol_hash, _ = _verified(root)
    return _evaluate(root, plan, protocol_hash)


def record_decision(root: Path, status: str, reason: str) -> dict[str, object]:
    if status not in DECISIONS:
        raise ValueError("Unknown workflow decision")
    plan, protocol_hash, receipt_hash = _verified(root)
    record: dict[str, object] = dict(
        schema_version=1,
        status=status,
        reason=_text(reason),
        recorded_at=datetime.now(UTC).isoformat(),
        receipt_sha256=receipt_hash,
        protocol_sha256=protocol_hash,
        baseline_sha256=digest(root / plan.baseline),
        candidate_sha256=digest(root / plan.candidate),
    )
    if status == "adopt":
        evaluation = _evaluate(root, plan, protocol_hash)
        if not evaluation.eligible:
            raise ValueError("; ".join(evaluation.reasons))
        record["evaluation"] = asdict(evaluation)
        record["results_sha256"] = evaluation.results_sha256
    elif (root / "results.json").exists():
        record["results_sha256"] = digest(local_file(root, "results.json"))
    with (root / "decision.json").open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    return record


def export_revision(root: Path, revision: str, destination: Path) -> str:
    """Rollback must remain possible even if the evaluated candidate or results have drifted."""
    record = read_object(local_file(root, "decision.json"))
    if revision == "candidate":
        plan, protocol_hash, receipt_hash = _verified(root)
        if record.get("status") != "adopt" or record.get("receipt_sha256") != receipt_hash:
            raise ValueError("No matching adoption decision")
        evaluation = _evaluate(root, plan, protocol_hash)
        if not evaluation.eligible or record.get("results_sha256") != evaluation.results_sha256:
            raise ValueError("Results changed or no longer eligible")
        name = plan.candidate
    elif revision == "baseline":
        protocol = local_file(root, "protocol.json")
        if digest(protocol) != record.get("protocol_sha256"):
            raise ValueError("Protocol no longer matches decision")
        name = _text(read_object(protocol).get("baseline"))
    else:
        raise ValueError("Expected candidate or baseline")
    return snapshot(local_file(root, name), destination, _text(record.get(revision + "_sha256")))
