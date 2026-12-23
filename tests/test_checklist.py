"""Submission checklist contracts. @author cylovelife"""

import json
from pathlib import Path

from research_rsi.checklist import PROFILES, audit_checklist


def checklist(tmp_path: Path, profile: str = "neurips", **item: dict[str, str]) -> Path:
    items = {key: {"status": "reported", "where": "Sec. 4"} for key in PROFILES[profile]}
    items.update(item)
    path = tmp_path / "checklist.json"
    path.write_text(json.dumps({"schema_version": 1, "profile": profile, "items": items}))
    return path


def codes(path: Path, profile: str = "neurips") -> set[str]:
    return {issue.code for issue in audit_checklist(path, profile).errors}


def test_full_checklist_is_consistent(tmp_path: Path) -> None:
    report = audit_checklist(checklist(tmp_path))
    assert report.consistent
    assert "coverage: 100%" in report.notes


def test_missing_item_blocks(tmp_path: Path) -> None:
    path = checklist(tmp_path)
    payload = json.loads(path.read_text())
    del payload["items"]["uncertainty"]
    path.write_text(json.dumps(payload))
    assert "missing_item" in codes(path)


def test_skip_needs_reason(tmp_path: Path) -> None:
    assert "unjustified_skip" in codes(checklist(tmp_path, ablation={"status": "not_applicable"}))


def test_reported_needs_location(tmp_path: Path) -> None:
    assert "unlocated_claim" in codes(checklist(tmp_path, limitations={"status": "reported"}))


def test_profile_mismatch_is_flagged(tmp_path: Path) -> None:
    path = checklist(tmp_path, profile="acm")
    assert "missing_item" in codes(path, profile="neurips")


def test_template_marker_is_not_an_answer(tmp_path: Path) -> None:
    path = checklist(tmp_path, limitations={"status": "reported", "where": "REPLACE later"})
    assert "placeholder_text" in codes(path)
