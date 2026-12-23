"""Novelty ledger contracts. @author cylovelife"""

import json
from pathlib import Path

import pytest

from research_rsi.novelty import audit_novelty


def ledger(tmp_path: Path, **overrides: object) -> Path:
    payload: dict[str, object] = {
        "schema_version": 1,
        "question": "Does case folding improve duplicate title detection?",
        "claim_delta": "We isolate case folding under a fixed punctuation policy.",
        "strongest_alternative": "The source collections use different capitalisation rules.",
        "searched_at": "2020-01-03",
        "queries": [
            {"query": "title deduplication", "source": "arxiv", "date": "2020-01-01"},
            {
                "query": "case folding for matching",
                "source": "semantic-scholar",
                "date": "2020-01-01",
            },
            {"query": "citation matching", "source": "dblp", "date": "2020-01-02"},
        ],
        "neighbors": [
            {
                "id": "arXiv:0000.00000",
                "title": "Synthetic title matching study",
                "relationship": "same_problem",
                "delta": "They combine several normalisations. We vary case folding alone.",
                "read": True,
            },
            {
                "id": "10.0000/fixture",
                "title": "Synthetic benchmark for title matching",
                "relationship": "adjacent_method",
                "delta": "They test author names. We test titles.",
                "read": True,
            },
            {
                "id": "https://example.org/survey",
                "title": "Synthetic survey of record linkage",
                "relationship": "survey",
                "delta": "The survey covers matching without a case folding ablation.",
                "read": False,
            },
        ],
    }
    payload.update(overrides)
    path = tmp_path / "novelty.json"
    path.write_text(json.dumps(payload))
    return path


def test_complete_ledger_is_consistent(tmp_path: Path) -> None:
    report = audit_novelty(ledger(tmp_path))
    assert report.consistent, report.issues


def test_missing_delta_blocks(tmp_path: Path) -> None:
    path = ledger(tmp_path)
    payload = json.loads(path.read_text())
    payload["neighbors"][0]["delta"] = ""
    path.write_text(json.dumps(payload))
    codes = {issue.code for issue in audit_novelty(path).errors}
    assert "missing_delta" in codes


def test_absent_same_problem_needs_stated_basis(tmp_path: Path) -> None:
    path = ledger(tmp_path)
    payload = json.loads(path.read_text())
    payload["neighbors"][0]["relationship"] = "benchmark"
    path.write_text(json.dumps(payload))
    assert "missing_direct_neighbor" in {issue.code for issue in audit_novelty(path).errors}
    payload["no_direct_neighbor_reason"] = (
        "Three searches across three indexes found no isolated case folding study."
    )
    path.write_text(json.dumps(payload))
    assert audit_novelty(path).consistent


def test_thin_coverage_and_bad_identifier_block(tmp_path: Path) -> None:
    path = ledger(tmp_path)
    payload = json.loads(path.read_text())
    payload["neighbors"] = payload["neighbors"][:1]
    payload["neighbors"][0]["id"] = "some paper I remember"
    path.write_text(json.dumps(payload))
    codes = {issue.code for issue in audit_novelty(path).errors}
    assert {"thin_coverage", "unidentified_neighbor"} <= codes


def test_future_search_date_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="future"):
        audit_novelty(ledger(tmp_path, searched_at="2999-01-01"))


def test_unread_basis_is_only_a_warning(tmp_path: Path) -> None:
    path = ledger(tmp_path)
    payload = json.loads(path.read_text())
    for neighbor in payload["neighbors"]:
        neighbor["read"] = False
    path.write_text(json.dumps(payload))
    report = audit_novelty(path)
    assert report.consistent
    assert "unread_basis" in {issue.code for issue in report.warnings}
