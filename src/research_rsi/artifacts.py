"""Workspace-bound reads and create-only evidence snapshots."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def local_file(root: Path, name: str) -> Path:
    ref = Path(name)
    if ref.is_absolute() or ".." in ref.parts:
        raise ValueError(f"Expected a relative file path: {name}")
    path = (root / ref).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"Missing file or path escapes root: {name}")
    return path


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_object(path: Path) -> dict[str, object]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected an object in {path.name}")
    return data


def snapshot(source: Path, destination: Path, expected: str | None = None) -> str:
    """Copy one artifact exclusively, optionally requiring a known content hash."""
    if not source.is_file():
        raise ValueError("Expected a source file")
    hasher = hashlib.sha256()
    with source.open("rb") as src, destination.open("xb") as dst:
        try:
            for block in iter(lambda: src.read(1024 * 1024), b""):
                hasher.update(block)
                dst.write(block)
            dst.flush()
            if expected is not None and hasher.hexdigest() != expected:
                raise ValueError("Source changed during export")
        except (OSError, ValueError):
            destination.unlink(missing_ok=True)
            raise
    return hasher.hexdigest()
