"""Run every check that has a file present in a workspace. @author cylovelife"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from research_rsi.checklist import audit_checklist
from research_rsi.novelty import audit_novelty
from research_rsi.report import CheckReport
from research_rsi.results import audit_results
from research_rsi.review import audit_review


@dataclass(frozen=True)
class Outcome:
    name: str
    status: str
    report: CheckReport | None = None
    detail: str = ""


CHECKS = {
    "review.json": "evidence",
    "novelty.json": "novelty",
    "results.json": "results",
    "checklist.json": "checklist",
}


def audit_workspace(workspace: Path) -> list[Outcome]:
    """Audit present ledgers; report absent ones as not present rather than passing."""
    workspace = workspace.resolve()
    research = workspace / "research"
    root = research if research.is_dir() else workspace
    outcomes: list[Outcome] = []
    for filename, name in CHECKS.items():
        path = root / filename
        if not path.is_file():
            outcomes.append(Outcome(name, "absent", detail=str(path)))
            continue
        try:
            if name == "evidence":
                report = audit_review(path, workspace)
            elif name == "novelty":
                report = audit_novelty(path)
            elif name == "results":
                report = audit_results(path)
            else:
                report = audit_checklist(path)
        except (OSError, ValueError) as exc:
            outcomes.append(Outcome(name, "invalid", detail=str(exc)))
            continue
        status = "consistent" if report.consistent else "blocked"
        outcomes.append(Outcome(name, status, report))
    return outcomes
