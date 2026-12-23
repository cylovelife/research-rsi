"""Structural checks for a nearest-neighbour ledger. @author cylovelife

The AI-scientist failure literature is consistent on one point: novelty claims are the
most common fabricated contribution, because "no search result" is treated as "new".
This check cannot read the papers, so it enforces the *form* of a novelty argument:
retrieval was logged, candidates are identified, each candidate carries an explicit
delta, and the absence of a direct neighbour is stated rather than implied.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from research_rsi.report import CheckReport, Issue, is_placeholder

SOURCES = frozenset(
    {"arxiv", "semantic-scholar", "openalex", "google-scholar", "dblp", "pubmed", "acl-anthology"}
)
RELATIONSHIPS = frozenset(
    {"same_problem", "adjacent_method", "prior_theory", "survey", "benchmark", "no_direct_neighbor"}
)
IDENTIFIER = re.compile(r"^(10\.\d{4,9}/\S+|arXiv:\d{4}\.\d{4,5}(v\d+)?|https?://\S+)$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MIN_DELTA = 12


def _text(value: object, field: str, *, minimum: int = 1) -> str:
    if not isinstance(value, str) or len(value.strip()) < minimum:
        raise ValueError(f"{field} must be text of at least {minimum} characters")
    if is_placeholder(value):
        raise ValueError(f"{field} still contains a template placeholder")
    return value.strip()


def _rows(value: object, field: str) -> list[dict[str, object]]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field} must be a non-empty list")
    for item in value:
        if not isinstance(item, dict):
            raise ValueError(f"{field} entries must be objects")
    return value


def audit_novelty(path: Path, minimum_neighbors: int = 3) -> CheckReport:
    """Check that a novelty argument is stated, sourced and dated, not proven."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("Unsupported novelty schema_version")

    question = _text(payload.get("question"), "question", minimum=10)
    delta = _text(payload.get("claim_delta"), "claim_delta", minimum=MIN_DELTA)
    alternative = _text(
        payload.get("strongest_alternative"), "strongest_alternative", minimum=MIN_DELTA
    )
    searched_at = _text(payload.get("searched_at"), "searched_at")
    if not DATE.fullmatch(searched_at):
        raise ValueError("searched_at must be YYYY-MM-DD")
    if date.fromisoformat(searched_at) > date.today():
        raise ValueError("searched_at is in the future")

    queries = _rows(payload.get("queries"), "queries")
    neighbors = _rows(payload.get("neighbors"), "neighbors")
    issues: list[Issue] = []

    for index, query in enumerate(queries):
        subject = f"query[{index}]"
        text = query.get("query")
        source = query.get("source")
        if not isinstance(text, str) or len(text.strip()) < 4:
            issues.append(Issue("empty_query", subject, "Record the actual search string"))
        if source not in SOURCES:
            issues.append(Issue("unknown_source", subject, f"Use one of {sorted(SOURCES)}"))
        if not isinstance(query.get("date"), str) or not DATE.fullmatch(str(query.get("date"))):
            issues.append(Issue("undated_query", subject, "Record the search date"))

    seen: dict[str, int] = {}
    same_problem = 0
    read_any = False
    for index, neighbor in enumerate(neighbors):
        subject = str(neighbor.get("id") or f"neighbor[{index}]")
        identifier = str(neighbor.get("id") or "")
        if not IDENTIFIER.fullmatch(identifier):
            issues.append(
                Issue("unidentified_neighbor", subject, "Use a DOI, arXiv ID or stable URL")
            )
        seen[identifier] = seen.get(identifier, 0) + 1
        if not isinstance(neighbor.get("title"), str) or not str(neighbor.get("title")).strip():
            issues.append(Issue("untitled_neighbor", subject, "Record the candidate title"))
        relationship = neighbor.get("relationship")
        if relationship not in RELATIONSHIPS:
            issues.append(
                Issue("unknown_relationship", subject, f"Use one of {sorted(RELATIONSHIPS)}")
            )
        elif relationship == "same_problem":
            same_problem += 1
        neighbor_delta = neighbor.get("delta")
        if (
            not isinstance(neighbor_delta, str)
            or len(neighbor_delta.strip()) < MIN_DELTA
            or is_placeholder(neighbor_delta)
        ):
            issues.append(
                Issue(
                    "missing_delta",
                    subject,
                    "State what this work establishes and how the current claim differs",
                )
            )
        if neighbor.get("read") is True:
            read_any = True

    for identifier, count in seen.items():
        if identifier and count > 1:
            issues.append(Issue("duplicate_neighbor", identifier, f"Listed {count} times"))

    if len(neighbors) < minimum_neighbors:
        issues.append(
            Issue(
                "thin_coverage",
                "neighbors",
                f"Only {len(neighbors)} candidates; record at least {minimum_neighbors}",
            )
        )
    if same_problem == 0:
        reason = payload.get("no_direct_neighbor_reason")
        if not isinstance(reason, str) or len(reason.strip()) < MIN_DELTA:
            issues.append(
                Issue(
                    "missing_direct_neighbor",
                    "neighbors",
                    "No same-problem work found: state the search basis in "
                    "no_direct_neighbor_reason instead of implying first-mover status",
                )
            )
    if not read_any:
        issues.append(
            Issue(
                "unread_basis",
                "neighbors",
                "No candidate marked read=true; a delta written from titles alone is a guess",
                severity="warning",
            )
        )
    if len(queries) < 3:
        issues.append(
            Issue(
                "single_query",
                "queries",
                "Fewer than three query strings; one phrasing is not a literature search",
                severity="warning",
            )
        )
    if len(neighbors) < 5 and same_problem:
        issues.append(
            Issue(
                "narrow_search",
                "neighbors",
                "Fewer than five candidates recorded",
                severity="warning",
            )
        )

    return CheckReport(
        name="novelty",
        checked=len(neighbors),
        issues=tuple(issues),
        notes=(
            f"question: {question}",
            f"delta: {delta}",
            f"strongest alternative: {alternative}",
            f"same-problem neighbours recorded: {same_problem}",
        ),
    )
