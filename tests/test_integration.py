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


def bound_paper(tmp_path: Path, text: str, **binding: object) -> Path:
    root = shutil.copytree(EXAMPLES / "paper", tmp_path / "ws")
    book = root / "records/review.json"
    p = root / "records/results.json"
    results = json.loads(p.read_text())
    row = results["comparisons"][0]
    row.update(
        unit="fraction_delta",
        contrast="new minus old",
        trigger="all tasks",
        statistic_source="paired mean",
        estimate=0.006324,
        ci_low=0.005,
        ci_high=0.01,
        interval_kind="confidence",
        denominator_basis="analyzed",
    )
    results["comparisons"].append(dict(row, id="other", estimate=0.006323))
    results["multiplicity"].update(n_tests=2, correction="Holm")
    p.write_text(json.dumps(results))
    data = json.loads(book.read_text())
    data["evidence"][0]["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    check = dict(index=2, comparison_id="delta", field="estimate", decimals=3)
    check.update(binding)
    data["claims"][0].update(text=text, value_checks=[check])
    book.write_text(json.dumps(data))
    (root / "draft.md").write_text(text)
    return book


def test_bound_trace_is_partial_and_explicit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p = bound_paper(tmp_path, "12 tasks, +0.632 pp and 0.632 pp")
    assert run("audit-review", p, "--workspace", p.parents[1]) == 0
    link = json.loads(capsys.readouterr().out)["links"][0]
    row = link["comparisons"][0]
    assert row["denominator"] == row["n_analyzed"] == 12
    assert row["ci_method"] and row["interval_kind"] == "confidence"
    assert row["contrast"] == "new minus old" and row["statistic_source"] == "paired mean"
    assert row["trigger"] == "all tasks" and row["direction"] == "lower"
    assert link["value_checks"][0]["verified"]
    assert link["unchecked_indices"] == [1, 3]


@pytest.mark.parametrize(
    "literal",
    [
        "−0.632 pp",
        "-0.632 pp",
        "− 0.632 pp",
        "0.632%",
        "0.6320 pp",
        "0.633 pp",
        "0.632",
        "0.632e1 pp",
    ],
)
def test_wrong_sign_unit_or_precision_blocks(tmp_path: Path, literal: str) -> None:
    p = bound_paper(tmp_path, "n=12, " + literal)
    assert run("audit-review", p, "--workspace", p.parents[1]) == 2
    assert run("audit-all", p.parents[1], "--ledgers", "records") == 2


@pytest.mark.parametrize(
    "binding",
    [
        dict(comparison_id="other"),
        dict(index=3),
        dict(index=True),
        dict(field="claim"),
        dict(decimals=-1),
        dict(scale=-1),
    ],
)
def test_invalid_value_mapping(tmp_path: Path, binding: dict[str, object]) -> None:
    p = bound_paper(tmp_path, "12 tasks, +0.632 pp", **binding)
    assert run("audit-review", p, "--workspace", p.parents[1]) != 0


def test_binding_requires_manuscript(tmp_path: Path) -> None:
    p = bound_paper(tmp_path, "12 tasks, +0.632 pp")
    data = json.loads(p.read_text())
    del data["manuscript"]
    p.write_text(json.dumps(data))
    assert run("audit-review", p, "--workspace", p.parents[1]) != 0


@pytest.mark.parametrize("kind", ["exact", "sensitivity", "identification"])
def test_descriptive_ranges_cannot_authorize_adoption(tmp_path: Path, kind: str) -> None:
    root = cycle(tmp_path)
    p = root / "results.json"
    data = json.loads(p.read_text())
    row = data["comparisons"][0]
    row.update(interval_kind=kind)
    if kind == "exact":
        row.update(ci_low=row["estimate"], ci_high=row["estimate"])
    p.write_text(json.dumps(data))
    assert run("evaluate-workflow", root) == 2
    assert decide(root, "adopt") != 0


@pytest.mark.parametrize("manuscript", ["−0.006324", "10.006324", "0.0063241", "0.006324%"])
def test_quote_must_not_clip_numeric_literal(tmp_path: Path, manuscript: str) -> None:
    p = bound_paper(tmp_path, "0.006324", index=1, decimals=6)
    (p.parents[1] / "draft.md").write_text(manuscript)
    assert run("audit-review", p, "--workspace", p.parents[1]) == 2


def test_duplicate_token_index_cannot_cover_two_comparisons(tmp_path: Path) -> None:
    p = bound_paper(tmp_path, "12 tasks, +0.632 pp")
    data = json.loads(p.read_text())
    claim = data["claims"][0]
    claim["comparison_ids"].append("other")
    claim["value_checks"].append(dict(claim["value_checks"][0], comparison_id="other"))
    p.write_text(json.dumps(data))
    assert run("audit-review", p, "--workspace", p.parents[1]) == 1


def test_proportion_and_counts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    text = "5/12 = 41.67％"
    p = bound_paper(tmp_path, text)
    data = json.loads(p.read_text())
    claim = data["claims"][0]
    claim["value_checks"] = [
        dict(index=i, field=k, comparison_id="delta", decimals=2 if i == 3 else 0)
        for i, k in enumerate(("numerator", "denominator", "estimate"), 1)
    ]
    table = p.with_name("results.json")
    results = json.loads(table.read_text())
    results["comparisons"][0].update(
        unit="proportion", numerator=5, estimate=5 / 12, ci_low=0.3, ci_high=0.5
    )
    table.write_text(json.dumps(results))
    data["evidence"][0]["sha256"] = hashlib.sha256(table.read_bytes()).hexdigest()
    p.write_text(json.dumps(data))
    assert run("audit-review", p, "--workspace", p.parents[1]) == 0
    assert json.loads(capsys.readouterr().out)["links"][0]["unchecked_indices"] == []
    claim["text"] = "5/11 = 41.67％"
    (p.parents[1] / "draft.md").write_text(claim["text"])
    p.write_text(json.dumps(data))
    assert run("audit-review", p, "--workspace", p.parents[1]) == 2


def test_legacy_unbound_never_implies_checked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p = bound_paper(tmp_path, "12 tasks, −0.632 pp")
    data = json.loads(p.read_text())
    del data["claims"][0]["value_checks"]
    t = p.with_name("results.json")
    table = json.loads(t.read_text())
    del table["comparisons"][0]["denominator_basis"]
    t.write_text(json.dumps(table))
    data["evidence"][0]["sha256"] = hashlib.sha256(t.read_bytes()).hexdigest()
    p.write_text(json.dumps(data))
    assert run("audit-review", p, "--workspace", p.parents[1]) == 0
    link = json.loads(capsys.readouterr().out)["links"][0]
    assert link["value_checks"] == [] and link["unchecked_indices"] == [1, 2]
    assert link["comparisons"][0]["denominator"] is None
