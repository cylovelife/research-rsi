"""End-to-end CLI contracts for evidence links, scope and workflow decisions."""

import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

from research_rsi.cli import main

EXAMPLES = Path(__file__).parents[1] / "examples"


def run(*args: object) -> int:
    sys.argv = ["research-rsi", *map(str, args)]
    return main()


@pytest.fixture(autouse=True)
def preserve_argv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", sys.argv.copy())


def test_empty_is_not_success(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("audit-all", tmp_path) == 2
    assert "no ledgers" in capsys.readouterr().out


def test_review_across_directories(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = shutil.copytree(EXAMPLES / "paper", tmp_path / "ws")
    book = root / "records/review.json"
    assert run("audit-all", root, "--ledgers", "records", "--require", "evidence") == 0
    assert run("audit-all", root, "--ledgers", "records", "--require", "checklist") == 2
    capsys.readouterr()
    assert run("audit-review", book, "--workspace", root) == 0
    trace = json.loads(capsys.readouterr().out)["links"][0]
    assert trace["line"] == 3
    assert trace["comparisons"][0]["n_analyzed"] == 12
    (root / "draft.md").write_text("We proved a stronger claim.")
    assert run("audit-review", book, "--workspace", root) == 2
    assert "claim_not_found" in capsys.readouterr().out


def test_ledger_escape(tmp_path: Path) -> None:
    (tmp_path / "outside").symlink_to(tmp_path.parent)
    assert run("audit-all", tmp_path, "--ledgers", "outside") == 1


def test_unknown_comparison(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = shutil.copytree(EXAMPLES / "paper", tmp_path / "ws")
    book = root / "records/review.json"
    data = json.loads(book.read_text())
    data["claims"][0]["comparison_ids"] = ["missing"]
    book.write_text(json.dumps(data))
    assert run("audit-review", book, "--workspace", root) == 2
    assert "unknown_comparison" in capsys.readouterr().out


def test_snapshot_does_not_follow_later_edits(tmp_path: Path) -> None:
    src, dst = tmp_path / "source", tmp_path / "event"
    src.write_text("first")
    assert run("snapshot", src, dst) == 0
    src.write_text("later")
    assert run("snapshot", src, dst) == 1
    assert dst.read_text() == "first"


def cycle(tmp_path: Path, *, overlap: bool = False) -> Path:
    root = shutil.copytree(EXAMPLES / "workflow", tmp_path / "ws")
    protocol = root / "protocol.json"
    if overlap:
        data = json.loads(protocol.read_text())
        data["workflow"]["tasks"][0] = "dev-1"
        protocol.write_text(json.dumps(data))
    assert run("freeze", root) == (1 if overlap else 0)
    return root


def decide(root: Path, status: str) -> int:
    return run("record-decision", root, status, "--reason", "Checked the paired fixture")


def test_complete_cycle(tmp_path: Path) -> None:
    root = cycle(tmp_path)
    assert run("audit-cases", root) == 0
    assert run("evaluate-workflow", root) == 0
    assert decide(root, "adopt") == 0
    assert decide(root, "reject") == 1
    assert run("export-revision", root, "candidate", tmp_path / "new") == 0
    assert (tmp_path / "new").read_bytes() == (root / "candidate.md").read_bytes()
    (root / "results.json").write_text("{}")
    assert run("export-revision", root, "candidate", tmp_path / "changed") == 1
    assert not (tmp_path / "changed").exists()
    assert run("export-revision", root, "baseline", tmp_path / "old") == 0
    assert (tmp_path / "old").read_bytes() == (root / "baseline.md").read_bytes()
    assert run("export-revision", root, "baseline", tmp_path / "old") == 1


@pytest.mark.parametrize(
    "problem",
    [
        "overlap",
        "tamper",
        "missing",
        "cost",
        "drift",
        "exposure",
        "reused",
        "nan",
        "interval",
        "direction",
        "empty",
        "denominator",
    ],
)
def test_adoption_requires_valid_support(tmp_path: Path, problem: str) -> None:
    root = cycle(tmp_path, overlap=problem == "overlap")
    if problem == "overlap":
        assert not (root / "freeze.json").exists()
        return
    results = root / "results.json"
    data = json.loads(results.read_text())
    primary, cost = data["comparisons"]
    if problem == "tamper":
        (root / "candidate.md").write_text("changed")
    elif problem == "missing":
        primary["pairs"].pop("t1")
    elif problem == "cost":
        cost.update(estimate=5, ci_low=4, ci_high=6, pairs={k: [1, 6] for k in cost["pairs"]})
    elif problem == "drift":
        data["protocol_sha256"] = "0" * 64
    elif problem == "exposure":
        data["exposure"] = "development"
    elif problem == "reused":
        primary["pairs"]["t1"] = [1, 1]
    elif problem == "nan":
        primary["estimate"] = float("nan")
    elif problem == "interval":
        primary["ci_high"] = 1
    elif problem == "direction":
        primary["direction"] = "higher"
    elif problem == "empty":
        primary["pairs"] = {}
    elif problem == "denominator":
        primary["n_planned"] = 100
    results.write_text(json.dumps(data))
    assert decide(root, "adopt") != 0
    assert not (root / "decision.json").exists()


def test_stop_before_results_and_refuse_candidate(tmp_path: Path) -> None:
    root = cycle(tmp_path)
    (root / "results.json").unlink()
    assert decide(root, "stopped") == 0
    assert run("export-revision", root, "candidate", tmp_path / "new") == 1


def test_snapshot_hash(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    p = tmp_path / "test"
    p.write_bytes(b"bytes")
    assert run("snapshot", p, tmp_path / "copy") == 0
    assert hashlib.sha256(b"bytes").hexdigest() in capsys.readouterr().out


@pytest.mark.parametrize("status", ["reject", "inconclusive"])
def test_negative_decisions(tmp_path: Path, status: str) -> None:
    root = cycle(tmp_path)
    assert decide(root, status) == 0
    assert json.loads((root / "decision.json").read_text())["status"] == status
    assert run("export-revision", root, "candidate", tmp_path / "new") == 1


@pytest.mark.parametrize("missing", [True, False])
def test_guard_cannot_be_skipped(tmp_path: Path, missing: bool) -> None:
    root = shutil.copytree(EXAMPLES / "workflow", tmp_path / "ws")
    p = root / "protocol.json"
    spec = json.loads(p.read_text())
    spec["workflow"]["guards"] = {"omissions": 0.25}
    p.write_text(json.dumps(spec))
    assert run("freeze", root) == 0
    results = root / "results.json"
    data = json.loads(results.read_text())
    data["protocol_sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    if not missing:
        data["multiplicity"]["n_tests"] = 3
        data["comparisons"].append(dict(data["comparisons"][1], id="omitted", metric="omissions"))
    results.write_text(json.dumps(data))
    assert decide(root, "adopt") != 0


def test_case_source_tampering(tmp_path: Path) -> None:
    root = cycle(tmp_path)
    (root / "case-b.md").write_text("new evidence")
    assert run("audit-cases", root) == 1
    assert decide(root, "adopt") == 1


def test_bad_baseline_never_left_at_destination(tmp_path: Path) -> None:
    root = cycle(tmp_path)
    assert decide(root, "adopt") == 0
    (root / "baseline.md").write_text("modified")
    out = tmp_path / "old"
    assert run("export-revision", root, "baseline", out) == 1
    assert not out.exists()


def test_higher_gain_and_quality_guard(tmp_path: Path) -> None:
    root = shutil.copytree(EXAMPLES / "workflow", tmp_path / "ws")
    p = root / "protocol.json"
    spec = json.loads(p.read_text())
    spec["workflow"].update(guards={"omissions": 0.25}, direction="higher")
    spec["primary_metric"] = "correct"
    p.write_text(json.dumps(spec))
    assert run("freeze", root) == 0
    results = root / "results.json"
    data = json.loads(results.read_text())
    data["protocol_sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    primary = data["comparisons"][0]
    primary.update(
        metric="correct",
        direction="higher",
        estimate=2,
        ci_low=1.5,
        ci_high=2.5,
        pairs={k: v[::-1] for k, v in primary["pairs"].items()},
    )
    data["multiplicity"]["n_tests"] = 3
    data["comparisons"].append(
        dict(
            primary,
            id="omitted",
            metric="omissions",
            direction="lower",
            pairs={k: [1, 1] for k in primary["pairs"]},
            estimate=0,
            ci_low=-0.25,
            ci_high=0.25,
        )
    )
    results.write_text(json.dumps(data))
    assert decide(root, "adopt") == 0


@pytest.mark.parametrize("problem", ["ambiguous", "escape", "unseen", "results"])
def test_trace_failures(tmp_path: Path, problem: str) -> None:
    root = shutil.copytree(EXAMPLES / "paper", tmp_path / "ws")
    draft = root / "draft.md"
    book = root / "records/review.json"
    data = json.loads(book.read_text())
    if problem == "ambiguous":
        draft.write_text(draft.read_text() * 2)
    elif problem == "escape":
        outside = tmp_path / "other"
        draft.rename(outside)
        draft.symlink_to(outside)
    elif problem == "unseen":
        data["claims"][0]["requires_unseen"] = True
    else:
        (root / "records/results.json").write_text("{}")
    book.write_text(json.dumps(data))
    assert run("audit-review", book, "--workspace", root) != 0
