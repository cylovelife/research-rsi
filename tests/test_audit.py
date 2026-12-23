"""Workspace-level aggregation contracts. @author cylovelife"""

import hashlib
import json
from pathlib import Path

from research_rsi.audit import audit_workspace


def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    research = root / "research"
    research.mkdir(parents=True)
    (research / "evidence.txt").write_text("finite check output")
    digest = hashlib.sha256((research / "evidence.txt").read_bytes()).hexdigest()
    (research / "review.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "claims": [
                    {
                        "id": "c1",
                        "text": "Finite check passed",
                        "kind": "numerical",
                        "scope": "fixture",
                        "evidence_ids": ["e1"],
                        "requires_unseen": False,
                    }
                ],
                "evidence": [
                    {
                        "id": "e1",
                        "kind": "numerical",
                        "path": "research/evidence.txt",
                        "sha256": digest,
                        "exposure": "development",
                    }
                ],
            }
        )
    )
    (research / "novelty.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "question": "Does case folding improve title matching?",
                "claim_delta": "We isolate the effect of case folding on title matches.",
                "strongest_alternative": "The collections use different style guides.",
                "searched_at": "2020-01-03",
                "queries": [
                    {"query": "title matching", "source": "arxiv", "date": "2020-01-01"},
                    {"query": "case folding", "source": "openalex", "date": "2020-01-01"},
                    {
                        "query": "citation matching",
                        "source": "dblp",
                        "date": "2020-01-02",
                    },
                ],
                "neighbors": [
                    {
                        "id": "arXiv:0000.00000",
                        "title": "Synthetic title matching study",
                        "relationship": "same_problem",
                        "delta": "They vary punctuation. We vary case folding.",
                        "read": True,
                    },
                    {
                        "id": "10.0000/fixture",
                        "title": "Synthetic benchmark for title matching",
                        "relationship": "adjacent_method",
                        "delta": "They compare names. We compare titles.",
                        "read": True,
                    },
                    {
                        "id": "https://example.org/survey",
                        "title": "Synthetic survey of record linkage",
                        "relationship": "survey",
                        "delta": "Does not isolate the effect of case folding.",
                        "read": False,
                    },
                ],
            }
        )
    )
    return root


def test_all_present_checks_run(tmp_path: Path) -> None:
    outcomes = {item.name: item for item in audit_workspace(workspace(tmp_path))}
    assert outcomes["evidence"].status == "consistent"
    assert outcomes["novelty"].status == "consistent"
    assert outcomes["results"].status == "absent"
    assert outcomes["checklist"].status == "absent"


def test_blocked_check_is_reported(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    (root / "research/evidence.txt").write_text("tampered")
    outcomes = {item.name: item for item in audit_workspace(root)}
    assert outcomes["evidence"].status == "blocked"


def test_malformed_ledger_does_not_hide_other_checks(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    (root / "research/results.json").write_text("{ not json")
    outcomes = {item.name: item for item in audit_workspace(root)}
    assert outcomes["results"].status == "invalid"
    assert outcomes["novelty"].status == "consistent"
