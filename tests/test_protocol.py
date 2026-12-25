"""Behavioral contracts for frozen research cycles. @author cylovelife"""

import json
from pathlib import Path

import pytest

from research_rsi.protocol import create_cycle, freeze_cycle, verify_cycle


def prepared_cycle(tmp_path: Path) -> Path:
    cycle = tmp_path / "cycle-001"
    create_cycle(cycle)
    protocol = json.loads((cycle / "protocol.json").read_text())
    for key, value in protocol.items():
        if isinstance(value, str) and not value.strip():
            protocol[key] = f"Defined {key} for this test"
    protocol["inputs"] = ["inputs/example.txt"]
    (cycle / "inputs").mkdir()
    (cycle / "inputs/example.txt").write_text("fixed input")
    (cycle / "protocol.json").write_text(json.dumps(protocol))
    return cycle


def test_freeze_and_verify(tmp_path: Path) -> None:
    cycle = prepared_cycle(tmp_path)
    receipt = freeze_cycle(cycle)
    assert receipt["files"]["inputs/example.txt"]
    assert verify_cycle(cycle) == receipt


def test_creation_and_freeze_never_overwrite(tmp_path: Path) -> None:
    cycle = prepared_cycle(tmp_path)
    with pytest.raises(FileExistsError):
        create_cycle(cycle)
    freeze_cycle(cycle)
    before = (cycle / "freeze.json").read_bytes()
    with pytest.raises(FileExistsError):
        freeze_cycle(cycle)
    assert (cycle / "freeze.json").read_bytes() == before


@pytest.mark.parametrize("name", ["protocol.json", "inputs/example.txt"])
def test_reject_changed_frozen_bytes(tmp_path: Path, name: str) -> None:
    cycle = prepared_cycle(tmp_path)
    freeze_cycle(cycle)
    with (cycle / name).open("a") as stream:
        stream.write(" ")
    with pytest.raises(ValueError, match="changed"):
        verify_cycle(cycle)


def test_reject_missing_input(tmp_path: Path) -> None:
    cycle = prepared_cycle(tmp_path)
    freeze_cycle(cycle)
    (cycle / "inputs/example.txt").unlink()
    with pytest.raises(ValueError, match="missing"):
        verify_cycle(cycle)


def test_reject_unfilled_protocol(tmp_path: Path) -> None:
    create_cycle(tmp_path / "empty")
    with pytest.raises(ValueError, match="question"):
        freeze_cycle(tmp_path / "empty")
    assert not (tmp_path / "empty/freeze.json").exists()


@pytest.mark.parametrize("reference", ["../outside", "/tmp/outside", "freeze.json"])
def test_reject_invalid_input_paths(tmp_path: Path, reference: str) -> None:
    cycle = prepared_cycle(tmp_path)
    protocol = json.loads((cycle / "protocol.json").read_text())
    protocol["inputs"] = [reference]
    (cycle / "protocol.json").write_text(json.dumps(protocol))
    with pytest.raises(ValueError):
        freeze_cycle(cycle)


def test_reject_symlink_escape(tmp_path: Path) -> None:
    cycle = prepared_cycle(tmp_path)
    (tmp_path / "outside").write_text("not an experiment input")
    (cycle / "inputs/example.txt").unlink()
    (cycle / "inputs/example.txt").symlink_to(tmp_path / "outside")
    with pytest.raises(ValueError, match="outside"):
        freeze_cycle(cycle)


def test_reject_forged_empty_receipt(tmp_path: Path) -> None:
    cycle = prepared_cycle(tmp_path)
    freeze_cycle(cycle)
    receipt = json.loads((cycle / "freeze.json").read_text())
    receipt["files"] = {}
    (cycle / "freeze.json").write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="file set"):
        verify_cycle(cycle)


def test_receipt_records_environment_and_self_hash(tmp_path: Path) -> None:
    cycle = prepared_cycle(tmp_path)
    receipt = freeze_cycle(cycle)
    assert receipt["environment"]["python"].startswith("3.")
    assert len(receipt["receipt_sha256"]) == 64


def test_reject_rewritten_receipt_fields(tmp_path: Path) -> None:
    cycle = prepared_cycle(tmp_path)
    freeze_cycle(cycle)
    receipt = json.loads((cycle / "freeze.json").read_text())
    receipt["frozen_at"] = "2020-01-01T00:00:00+00:00"
    (cycle / "freeze.json").write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="Receipt fields changed"):
        verify_cycle(cycle)


def test_anchor_detects_dropped_receipt(tmp_path: Path) -> None:
    cycle = prepared_cycle(tmp_path)
    anchor = tmp_path / "anchor.jsonl"
    receipt = freeze_cycle(cycle, anchor)
    assert anchor.read_text().count(receipt["receipt_sha256"]) == 1
    anchor.write_text("")
    with pytest.raises(ValueError, match="absent from anchor"):
        verify_cycle(cycle)


def test_schema_one_protocol_still_freezes(tmp_path: Path) -> None:
    cycle = prepared_cycle(tmp_path)
    protocol = json.loads((cycle / "protocol.json").read_text())
    protocol["schema_version"] = 1
    for key in ("nearest_neighbor", "alternative_explanations", "sample_unit", "max_wall_minutes"):
        protocol.pop(key, None)
    (cycle / "protocol.json").write_text(json.dumps(protocol))
    assert freeze_cycle(cycle)["files"]["protocol.json"]


@pytest.mark.parametrize("calls", [-1, False, "1", 1.5])
def test_new_protocol_defaults_to_zero_rejects_invalid_limit(tmp_path: Path, calls: object) -> None:
    root = prepared_cycle(tmp_path)
    p = root / "protocol.json"
    data = json.loads(p.read_text())
    assert data["schema_version"] == 3 and data["max_model_calls"] == 0
    data.update(max_model_calls=calls)
    p.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="max_model_calls"):
        freeze_cycle(root)
