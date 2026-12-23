"""Read-only structural checks for research claim/evidence ledgers. @author cylovelife"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from research_rsi.report import Issue

# Compatibility is a necessary structural condition, never a scientific judgement.
REQUIRED_EVIDENCE = {
    "theory": "proof",
    "numerical": "numerical",
    "empirical_effect": "empirical",
    "source_execution": "execution",
    "novelty": "literature",
    "submitted": "platform_submission",
    "published": "public_record",
    "user_reported_submission": "user_report",
}
EVIDENCE_KINDS = frozenset(REQUIRED_EVIDENCE.values()) | {"source"}
EXPOSURES = frozenset({"development", "unseen", "not_applicable"})


@dataclass(frozen=True)
class Evidence:
    id: str
    kind: str
    path: str
    sha256: str
    exposure: str


@dataclass(frozen=True)
class Claim:
    id: str
    text: str
    kind: str
    scope: str
    evidence_ids: tuple[str, ...]
    requires_unseen: bool


@dataclass(frozen=True)
class ReviewReport:
    checked_claims: int
    checked_evidence: int
    issues: tuple[Issue, ...]
    limitation: str = (
        "Structural consistency only. Evidence types and exposure are self-declared; "
        "read the sources to assess support, authenticity, novelty and scientific validity. "
        "No publication authorization follows."
    )

    @property
    def consistent(self) -> bool:
        return not self.issues


def _object(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise ValueError("Expected a JSON object")
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected non-empty text")
    return value


def _list(value: object) -> list[object]:
    if not isinstance(value, list) or not value:
        raise ValueError("Expected a non-empty list")
    return value


def _parse(payload: object) -> tuple[list[Claim], list[Evidence]]:
    data = _object(payload)
    version = data.get("schema_version")
    if type(version) is not int or version != 1:
        raise ValueError("Unsupported review schema_version")
    evidence = []
    for item in _list(data.get("evidence")):
        row = _object(item)
        record = Evidence(
            *(_text(row.get(key)) for key in ("id", "kind", "path", "sha256", "exposure"))
        )
        if record.kind not in EVIDENCE_KINDS or record.exposure not in EXPOSURES:
            raise ValueError(f"Unknown evidence kind or exposure: {record.id}")
        if not re.fullmatch(r"[a-f0-9]{64}", record.sha256):
            raise ValueError(f"Invalid SHA-256: {record.id}")
        evidence.append(record)
    claims = []
    for item in _list(data.get("claims")):
        row = _object(item)
        requires_unseen = row.get("requires_unseen", False)
        if type(requires_unseen) is not bool:
            raise ValueError("requires_unseen must be a boolean")
        claim = Claim(
            *(_text(row.get(key)) for key in ("id", "text", "kind", "scope")),
            tuple(_text(ref) for ref in _list(row.get("evidence_ids"))),
            requires_unseen,
        )
        if claim.kind not in REQUIRED_EVIDENCE:
            raise ValueError(f"Unknown claim kind: {claim.kind}")
        claims.append(claim)
    for records in (claims, evidence):
        if len({record.id for record in records}) != len(records):
            raise ValueError("Duplicate claim or evidence ID")
    return claims, evidence


def _sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def audit_review(review_path: Path, workspace: Path) -> ReviewReport:
    """Check declared boundaries and hashes without modifying or executing any files."""
    workspace = workspace.resolve()
    if not workspace.is_dir() or not review_path.resolve().is_relative_to(workspace):
        raise ValueError("Review file must be inside an existing workspace")
    claims, evidence = _parse(json.loads(review_path.read_text(encoding="utf-8")))
    issues = []
    valid = {}
    for item in evidence:
        reference = Path(item.path)
        if reference.is_absolute() or ".." in reference.parts:
            issues.append(Issue("outside_workspace", item.id, "Use a workspace-relative path"))
            continue
        try:
            path = (workspace / reference).resolve()
        except RuntimeError:
            issues.append(Issue("invalid_path", item.id, "Symlink loop in evidence path"))
            continue
        if not path.is_relative_to(workspace):
            issues.append(Issue("outside_workspace", item.id, "Evidence symlink escapes workspace"))
        elif not path.is_file():
            issues.append(Issue("missing_file", item.id, "Evidence is missing or not a file"))
        elif _sha256(path) != item.sha256:
            issues.append(
                Issue("hash_mismatch", item.id, "Evidence changed; reassess affected claims")
            )
        else:
            valid[item.id] = item
    known = {item.id for item in evidence}
    for claim in claims:
        for ref in claim.evidence_ids:
            if ref not in known:
                issues.append(Issue("unknown_evidence", claim.id, f"Unknown evidence ID: {ref}"))
        supporting = [
            valid[ref]
            for ref in claim.evidence_ids
            if ref in valid and valid[ref].kind == REQUIRED_EVIDENCE[claim.kind]
        ]
        if not supporting:
            issues.append(
                Issue(
                    "evidence_kind_mismatch",
                    claim.id,
                    f"Requires intact evidence of kind {REQUIRED_EVIDENCE[claim.kind]}",
                )
            )
        elif claim.requires_unseen and not any(item.exposure == "unseen" for item in supporting):
            issues.append(
                Issue(
                    "exposed_evaluation",
                    claim.id,
                    "No matching intact evidence declared unseen; do not relabel development data",
                )
            )
    return ReviewReport(len(claims), len(evidence), tuple(issues))
