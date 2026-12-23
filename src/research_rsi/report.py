"""Shared verdict types for the local structural checks. @author cylovelife"""

from __future__ import annotations

from dataclasses import dataclass

PLACEHOLDER_PREFIXES = ("replace", "todo", "tbd", "xxx", "placeholder", "待填", "示例")


def is_placeholder(text: str) -> bool:
    """Templates ship with markers; a filled ledger must not still contain them."""
    lowered = text.strip().lower()
    return not lowered or lowered.startswith(PLACEHOLDER_PREFIXES)


@dataclass(frozen=True)
class Issue:
    """A single finding. Severity separates hard failures from advisory notes."""

    code: str
    subject: str
    message: str
    severity: str = "error"


@dataclass(frozen=True)
class CheckReport:
    name: str
    checked: int
    issues: tuple[Issue, ...] = ()
    notes: tuple[str, ...] = ()
    limitation: str = (
        "Structural consistency only; a pass is not a scientific judgement, "
        "an originality finding, or a publication authorization."
    )

    @property
    def errors(self) -> tuple[Issue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == "error")

    @property
    def warnings(self) -> tuple[Issue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == "warning")

    @property
    def consistent(self) -> bool:
        return not self.errors
