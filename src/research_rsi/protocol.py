"""Create and verify local, explicitly frozen research protocols. @author cylovelife"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict, cast

SCHEMA_VERSION = 3

TEXT_FIELDS_V1 = (
    "question",
    "hypothesis",
    "baseline",
    "candidate",
    "primary_metric",
    "acceptance_rule",
    "holdout_policy",
    "stop_rule",
)

# v2 keeps every v1 obligation and adds the two questions reviewers fail papers on:
# what is the closest prior work, and what else could explain the same observation.
TEXT_FIELDS_V2 = TEXT_FIELDS_V1 + (
    "nearest_neighbor",
    "alternative_explanations",
    "sample_unit",
)


class FreezeReceipt(TypedDict, total=False):
    schema_version: int
    frozen_at: str
    files: dict[str, str]
    environment: dict[str, str]
    receipt_sha256: str
    anchor_path: str


def _text_fields(schema_version: int) -> tuple[str, ...]:
    if schema_version == 1:
        return TEXT_FIELDS_V1
    if schema_version in (2, 3):
        return TEXT_FIELDS_V2
    raise ValueError(f"Unsupported protocol schema: {schema_version}")


def model_call_limit(protocol: dict[str, object]) -> int | None:
    """Resolve a frozen call ceiling without reinterpreting legacy zeroes."""
    version = protocol.get("schema_version")
    if type(version) is not int or version not in (1, 2, 3):
        raise ValueError("Unsupported protocol schema")
    calls = protocol.get("max_model_calls")
    if version == 3 and calls is None:
        return None
    if type(calls) is not int or calls < 0:
        raise ValueError("max_model_calls must be a non-negative integer")
    return None if version < 3 and calls == 0 else calls


def create_cycle(directory: Path) -> None:
    """Create a draft protocol; refuse to overwrite an existing cycle."""
    directory.mkdir(parents=True, exist_ok=False)
    protocol = {
        "schema_version": SCHEMA_VERSION,
        **dict.fromkeys(TEXT_FIELDS_V2, ""),
        "max_model_calls": 0,
        "max_wall_minutes": 0,
        "inputs": [],
    }
    (directory / "protocol.json").write_text(
        json.dumps(protocol, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (directory / "decision.md").write_text(
        "# Decision record\n\nStatus: draft\n\n"
        "Record actual commands, code/model versions, costs, failures, and evidence paths.\n"
        "Compare against the frozen rule; choose adopt, reject, inconclusive, or stopped.\n"
        "A successful integrity check is not evidence of scientific improvement.\n",
        encoding="utf-8",
    )


def _input_path(directory: Path, reference: str) -> Path:
    path = Path(reference)
    if path.is_absolute() or ".." in path.parts or reference in {"freeze.json", "protocol.json"}:
        raise ValueError(f"Invalid input path: {reference}")
    resolved = (directory / path).resolve()
    if not resolved.is_relative_to(directory.resolve()):
        raise ValueError(f"Input outside cycle: {reference}")
    if not resolved.is_file():
        raise ValueError(f"Input missing or not a file: {reference}")
    return resolved


def _protocol(directory: Path) -> dict[str, object]:
    raw = json.loads((directory / "protocol.json").read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Protocol must be a JSON object")
    return raw


def _protocol_inputs(directory: Path) -> list[str]:
    protocol = _protocol(directory)
    schema_version = protocol.get("schema_version")
    if not isinstance(schema_version, int):
        raise ValueError("Unsupported protocol schema")
    for key in _text_fields(schema_version):
        value = protocol.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Protocol field must be filled: {key}")
    model_call_limit(protocol)
    if schema_version >= 2:
        minutes = protocol.get("max_wall_minutes", 0)
        if type(minutes) is not int or minutes < 0:
            raise ValueError("max_wall_minutes must be a non-negative integer")
    inputs = protocol.get("inputs")
    if not isinstance(inputs, list) or not inputs:
        raise ValueError("List at least one frozen input, including an evaluation specification")
    if not all(isinstance(item, str) and item.strip() for item in inputs):
        raise ValueError("inputs must contain non-empty relative file paths")
    if len(set(inputs)) != len(inputs):
        raise ValueError("Duplicate input paths")
    for item in inputs:
        _input_path(directory, item)
    return inputs


def _digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def _canonical_digest(payload: dict[str, object]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _environment() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "system": platform.system(),
        "machine": platform.machine(),
        "executable": Path(sys.executable).name,
    }


def _append_anchor(anchor: Path, cycle: Path, receipt: dict[str, object]) -> None:
    entry = {
        "frozen_at": receipt["frozen_at"],
        "cycle": str(cycle.resolve()),
        "receipt_sha256": receipt["receipt_sha256"],
        "files": receipt["files"],
    }
    anchor.parent.mkdir(parents=True, exist_ok=True)
    with anchor.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + "\n")


def freeze_cycle(directory: Path, anchor: Path | None = None) -> FreezeReceipt:
    """Freeze the declared protocol and inputs, without executing their contents."""
    if (directory / "freeze.json").exists():
        raise FileExistsError("Cycle already frozen; create a new cycle for protocol changes")
    inputs = _protocol_inputs(directory)
    body: FreezeReceipt = {
        "schema_version": 2,
        "frozen_at": datetime.now(UTC).isoformat(),
        "files": {
            "protocol.json": _digest(directory / "protocol.json"),
            **{name: _digest(_input_path(directory, name)) for name in inputs},
        },
        "environment": _environment(),
    }
    receipt: FreezeReceipt = {**body, "receipt_sha256": _canonical_digest(body)}
    if anchor is not None:
        _append_anchor(anchor, directory, receipt)
        receipt["anchor_path"] = str(anchor.resolve())
    with (directory / "freeze.json").open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    return receipt


def _check_anchor(receipt: dict[str, object], digest: str) -> None:
    anchor_path = receipt.get("anchor_path")
    if not isinstance(anchor_path, str) or not anchor_path:
        return
    anchor = Path(anchor_path)
    if not anchor.is_file():
        raise ValueError(f"Anchor ledger missing: {anchor_path}")
    for line in anchor.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if isinstance(entry, dict) and entry.get("receipt_sha256") == digest:
            return
    raise ValueError("Receipt hash absent from anchor ledger; freeze record may be rewritten")


def verify_cycle(directory: Path) -> FreezeReceipt:
    """Check byte integrity, not authenticity, truth or experimental effectiveness."""
    raw = json.loads((directory / "freeze.json").read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("schema_version") not in {1, 2}:
        raise ValueError("Unsupported freeze schema")
    files = raw.get("files")
    if not isinstance(files, dict) or "protocol.json" not in files:
        raise ValueError("Invalid frozen file set")
    # Check protocol bytes before parsing, so accidental edits are clearly reported.
    if _digest(directory / "protocol.json") != files["protocol.json"]:
        raise ValueError("Frozen protocol changed")
    inputs = _protocol_inputs(directory)
    if set(files) != {"protocol.json", *inputs}:
        raise ValueError("Frozen file set does not match protocol inputs")
    for name in inputs:
        if not isinstance(files[name], str) or _digest(_input_path(directory, name)) != files[name]:
            raise ValueError(f"Frozen input changed: {name}")
    frozen_at = raw.get("frozen_at")
    if not isinstance(frozen_at, str) or not frozen_at:
        raise ValueError("Missing freeze timestamp")
    if raw.get("schema_version") == 2:
        claimed = raw.get("receipt_sha256")
        if not isinstance(claimed, str) or not claimed:
            raise ValueError("Missing receipt hash")
        body = {
            key: value for key, value in raw.items() if key not in {"receipt_sha256", "anchor_path"}
        }
        if _canonical_digest(body) != claimed:
            raise ValueError("Receipt fields changed; recompute or refreeze a new cycle")
        _check_anchor(raw, claimed)
    return cast(
        FreezeReceipt,
        {key: value for key, value in raw.items() if key != "anchor_path"},
    )
