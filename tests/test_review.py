"""Evidence provenance and claim-boundary regressions. @author cylovelife"""

import hashlib
import json
from pathlib import Path

import pytest

from research_rsi.review import audit_review


def ledger(tmp_path: Path, kind: str = "numerical") -> Path:
    (tmp_path / "evidence.txt").write_text("Observed numerical result; scope is this fixture.")
    payload = {
        "schema_version": 1,
        "claims": [
            {
                "id": "c1",
                "text": "Finite check passed",
                "kind": "numerical",
                "scope": "Synthetic fixture",
                "evidence_ids": ["e1"],
                "requires_unseen": False,
            }
        ],
        "evidence": [
            {
                "id": "e1",
                "kind": kind,
                "path": "evidence.txt",
                "sha256": hashlib.sha256((tmp_path / "evidence.txt").read_bytes()).hexdigest(),
                "exposure": "development",
            }
        ],
    }
    p = tmp_path / "review.json"
    p.write_text(json.dumps(payload))
    return p


def change(path: Path, field: str, key: str, value: object) -> None:
    data = json.loads(path.read_text())
    data[field][0][key] = value
    path.write_text(json.dumps(data))


def codes(path: Path, workspace: Path) -> set[str]:
    return {item.code for item in audit_review(path, workspace).issues}


def test_valid_ledger_is_read_only(tmp_path: Path) -> None:
    p = ledger(tmp_path)
    before = {x.name: x.read_bytes() for x in tmp_path.iterdir()}
    report = audit_review(p, tmp_path)
    assert report.consistent
    assert report.checked_evidence == 1
    assert before == {x.name: x.read_bytes() for x in tmp_path.iterdir()}


@pytest.mark.parametrize(
    "claim", ["theory", "empirical_effect", "source_execution", "submitted", "published", "novelty"]
)
def test_numeric_check_cannot_support_stronger_claim(tmp_path: Path, claim: str) -> None:
    p = ledger(tmp_path)
    change(p, "claims", "kind", claim)
    assert "evidence_kind_mismatch" in codes(p, tmp_path)


def test_user_submission_report_preserved_without_upgrade(tmp_path: Path) -> None:
    p = ledger(tmp_path, "user_report")
    change(p, "claims", "kind", "user_reported_submission")
    assert audit_review(p, tmp_path).consistent
    change(p, "claims", "kind", "submitted")
    assert "evidence_kind_mismatch" in codes(p, tmp_path)


def test_changed_or_missing_evidence_is_not_support(tmp_path: Path) -> None:
    p = ledger(tmp_path)
    (tmp_path / "evidence.txt").write_text("different")
    assert "hash_mismatch" in codes(p, tmp_path)
    (tmp_path / "evidence.txt").unlink()
    assert "missing_file" in codes(p, tmp_path)


def test_development_evidence_cannot_become_unseen(tmp_path: Path) -> None:
    p = ledger(tmp_path, "empirical")
    change(p, "claims", "kind", "empirical_effect")
    change(p, "claims", "requires_unseen", True)
    assert "exposed_evaluation" in codes(p, tmp_path)


def test_irrelevant_unseen_source_does_not_launder_development_result(tmp_path: Path) -> None:
    p = ledger(tmp_path, "empirical")
    data = json.loads(p.read_text())
    data["claims"][0].update(
        kind="empirical_effect", requires_unseen=True, evidence_ids=["e1", "e2"]
    )
    data["evidence"].append(
        {**data["evidence"][0], "id": "e2", "kind": "source", "exposure": "unseen"}
    )
    p.write_text(json.dumps(data))
    assert "exposed_evaluation" in codes(p, tmp_path)


def test_references_must_resolve(tmp_path: Path) -> None:
    p = ledger(tmp_path)
    change(p, "claims", "evidence_ids", ["missing"])
    assert "unknown_evidence" in codes(p, tmp_path)


def test_symlink_escape_is_rejected(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    p = ledger(workspace)
    outside = tmp_path / "outside.txt"
    outside.write_text("outside")
    (workspace / "evidence.txt").unlink()
    (workspace / "evidence.txt").symlink_to(outside)
    assert "outside_workspace" in codes(p, workspace)


def test_inside_workspace_compatibility_link_is_supported(tmp_path: Path) -> None:
    p = ledger(tmp_path)
    (tmp_path / "alias.txt").symlink_to("evidence.txt")
    change(p, "evidence", "path", "alias.txt")
    assert audit_review(p, tmp_path).consistent


@pytest.mark.parametrize(
    "payload",
    [[], {}, {"schema_version": True}, {"schema_version": 1, "claims": [], "evidence": []}],
)
def test_invalid_or_empty_review_cannot_pass(tmp_path: Path, payload: object) -> None:
    p = tmp_path / "review.json"
    p.write_text(json.dumps(payload))
    with pytest.raises(ValueError):
        audit_review(p, tmp_path)


def test_duplicate_id_is_rejected(tmp_path: Path) -> None:
    p = ledger(tmp_path)
    data = json.loads(p.read_text())
    data["evidence"].append(data["evidence"][0])
    p.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Duplicate"):
        audit_review(p, tmp_path)


def test_invalid_exposure_cannot_pass(tmp_path: Path) -> None:
    p = ledger(tmp_path)
    change(p, "evidence", "exposure", "probably fresh")
    with pytest.raises(ValueError):
        audit_review(p, tmp_path)


def test_cli_exit_codes_and_report(tmp_path: Path) -> None:
    import os
    import subprocess
    import sys

    path = ledger(tmp_path)
    command = [
        sys.executable,
        "-m",
        "research_rsi.cli",
        "audit-review",
        str(path),
        "--workspace",
        str(tmp_path),
    ]
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0
    assert json.loads(result.stdout)["consistent"] is True
    (tmp_path / "evidence.txt").write_text("changed")
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 2
    assert json.loads(result.stdout)["consistent"] is False
    path.write_text("not JSON")
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert "error:" in result.stderr


def test_peer_decision_needs_distinct_intact_submission(tmp_path: Path) -> None:
    p = ledger(tmp_path, "decision_record")
    data = json.loads(p.read_text())
    data["claims"][0].update(
        kind="peer_decision", verified_on="2026-12-12", evidence_ids=["e1", "pdf"]
    )
    data["evidence"].append(dict(data["evidence"][0], id="pdf", kind="submitted_manuscript"))
    p.write_text(json.dumps(data))
    assert "missing_submission" in codes(p, tmp_path)
    draft = tmp_path / "submitted.pdf"
    draft.write_bytes(b"synthetic submission")
    data["evidence"][1].update(
        path=draft.name, sha256=hashlib.sha256(draft.read_bytes()).hexdigest()
    )
    p.write_text(json.dumps(data))
    assert audit_review(p, tmp_path).consistent
    change(p, "claims", "verified_on", "2026-02-30")
    with pytest.raises(ValueError, match="verified_on"):
        audit_review(p, tmp_path)
    change(p, "claims", "kind", "published")
    assert "evidence_kind_mismatch" in codes(p, tmp_path)
