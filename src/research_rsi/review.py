"""Read-only structural checks for research claim/evidence ledgers. @author cylovelife"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from research_rsi.artifacts import digest, local_file, read_object
from research_rsi.report import Issue
from research_rsi.results import audit_results, comparison_trace
from research_rsi.values import NUMBER, check_values

# Compatibility is a necessary structural condition, never a scientific judgement.
REQUIRED_EVIDENCE = {
    "theory": "proof",
    "numerical": "numerical",
    "empirical_effect": "empirical",
    "source_execution": "execution",
    "novelty": "literature",
    "peer_decision": "decision_record",
    "submitted": "platform_submission",
    "published": "public_record",
    "user_reported_submission": "user_report",
}
EVIDENCE_KINDS = frozenset(REQUIRED_EVIDENCE.values()) | {"source", "submitted_manuscript"}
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
    results_id: str | None
    comparison_ids: tuple[str, ...]
    value_checks: tuple[dict[str, object], ...]
    verified_on: str | None


@dataclass(frozen=True)
class ClaimLink:
    claim_id: str
    text: str
    evidence_ids: tuple[str, ...]
    line: int | None
    scope: str
    comparisons: tuple[dict[str, object], ...]
    value_checks: tuple[dict[str, object], ...]
    unchecked_indices: tuple[int, ...]
    verified_on: str | None


@dataclass(frozen=True)
class ReviewReport:
    checked_claims: int
    checked_evidence: int
    issues: tuple[Issue, ...]
    links: tuple[ClaimLink, ...] = ()
    manuscript_sha256: str | None = None
    manuscript: str | None = None
    limitation: str = (
        "Only registered numeric literals are checked. Structural consistency only. "
        "Evidence types and exposure are self-declared. "
        "Read the sources to assess support, authenticity, novelty and scientific validity. "
        "No publication authorization follows."
    )

    @property
    def consistent(self) -> bool:
        return not any(issue.severity == "error" for issue in self.issues)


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
            _text(row["results_id"]) if "results_id" in row else None,
            tuple(_text(i) for i in _list(row["comparison_ids"]))
            if "comparison_ids" in row
            else (),
            tuple(_object(i) for i in _list(row["value_checks"])) if "value_checks" in row else (),
            _text(row["verified_on"]) if "verified_on" in row else None,
        )
        if claim.kind == "peer_decision":
            try:
                if date.fromisoformat(claim.verified_on or "").isoformat() != claim.verified_on:
                    raise ValueError
            except ValueError as exc:
                raise ValueError("peer_decision requires verified_on (YYYY-MM-DD)") from exc
        if bool(claim.results_id) != bool(claim.comparison_ids):
            raise ValueError("Supply results_id and comparison_ids together")
        if len(set(claim.comparison_ids)) != len(claim.comparison_ids):
            raise ValueError("Duplicate comparison ID")
        if claim.kind not in REQUIRED_EVIDENCE:
            raise ValueError(f"Unknown claim kind: {claim.kind}")
        claims.append(claim)
    for records in (claims, evidence):
        if len({record.id for record in records}) != len(records):
            raise ValueError("Duplicate claim or evidence ID")
    return claims, evidence


def _comparisons(path: Path, issues: list[Issue]) -> dict[str, dict[str, object]]:
    report = audit_results(path)
    issues.extend(report.issues)
    if not report.consistent:
        return {}
    rows = _list(read_object(path)["comparisons"])
    result = {}
    for entry in rows:
        row = _object(entry)
        identifier = _text(row.get("id"))
        result[identifier] = comparison_trace(row)
    return result


def _trace(
    claims: list[Claim],
    valid: dict[str, Evidence],
    workspace: Path,
    manuscript: str | None,
    issues: list[Issue],
) -> tuple[ClaimLink, ...]:
    cache: dict[str, dict[str, dict[str, object]]] = {}
    # Match against the whole manuscript so a quote cannot drop a sign or suffix.
    spans = set()
    if manuscript and any(c.value_checks for c in claims):
        spans = {m.span() for m in NUMBER.finditer(manuscript)}
    links = []
    for claim in claims:
        line = None
        offset = None
        if manuscript is not None:
            start = manuscript.find(claim.text)
            if start < 0:
                issues.append(
                    Issue("claim_not_found", claim.id, "Exact text missing from manuscript")
                )
            elif manuscript.find(claim.text, start + 1) >= 0:
                issues.append(Issue("ambiguous_claim", claim.id, "Quote a unique passage"))
            else:
                offset = start
                line = manuscript.count("\n", 0, start) + 1
        rows = []
        ref = claim.results_id
        if ref:
            if ref not in claim.evidence_ids or ref not in valid:
                issues.append(Issue("invalid_results_link", claim.id, "Need intact linked results"))
            else:
                if claim.requires_unseen and valid[ref].exposure != "unseen":
                    issues.append(Issue("exposed_results", claim.id, "Results not declared unseen"))
                if ref not in cache:
                    cache[ref] = _comparisons(local_file(workspace, valid[ref].path), issues)
                for key in claim.comparison_ids:
                    if key not in cache[ref]:
                        issues.append(Issue("unknown_comparison", claim.id, key))
                    else:
                        rows.append(cache[ref][key])
        checks, unchecked = check_values(
            claim.id, claim.text, offset, spans, claim.value_checks, rows, issues
        )
        links.append(
            ClaimLink(
                claim.id,
                claim.text,
                claim.evidence_ids,
                line,
                claim.scope,
                tuple(rows),
                checks,
                unchecked,
                claim.verified_on,
            )
        )
    return tuple(links)


def audit_review(review_path: Path, workspace: Path) -> ReviewReport:
    """Check declared boundaries and hashes without modifying or executing any files."""
    workspace = workspace.resolve()
    if not workspace.is_dir() or not review_path.resolve().is_relative_to(workspace):
        raise ValueError("Review file must be inside an existing workspace")
    payload = read_object(review_path)
    claims, evidence = _parse(payload)
    manuscript = None
    source = None
    fingerprint = None
    if "manuscript" in payload:
        source = _text(payload["manuscript"])
        path = local_file(workspace, source)
        manuscript = path.read_text(encoding="utf-8")
        fingerprint = digest(path)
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
        elif digest(path) != item.sha256:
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
        if claim.kind == "peer_decision" and not any(
            ref in valid
            and valid[ref].kind == "submitted_manuscript"
            and valid[ref].sha256 not in {item.sha256 for item in supporting}
            for ref in claim.evidence_ids
        ):
            issues.append(
                Issue("missing_submission", claim.id, "Link a distinct submitted manuscript")
            )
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
    links = _trace(claims, valid, workspace, manuscript, issues)
    return ReviewReport(len(claims), len(evidence), tuple(issues), links, fingerprint, source)
