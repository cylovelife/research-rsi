"""Submission-readiness checklist checker. @author cylovelife

The item labels are a local condensation of the NeurIPS ML Reproducibility Checklist,
REFORMS (Kapoor et al.) and the ACM artifact badging definitions. The official
documents remain authoritative; this module only records whether each item was
answered, where, and why it was skipped.
"""

from __future__ import annotations

import json
from pathlib import Path

from research_rsi.report import CheckReport, Issue, is_placeholder

CORE = {
    "claim_supported": "每条主张有对应证据与适用范围",
    "limitations": "局限、失败案例与不适用情形",
    "data_provenance": "数据来源、许可、版本与切分",
    "code_availability": "代码可获取且有版本标识",
    "compute_disclosure": "算力、耗时与总成本披露",
    "hyperparameters": "超参搜索范围与最终取值",
    "uncertainty": "种子、误差棒或置信区间",
    "baseline_fairness": "基线近期、同预算、可读到来源",
}

THEORY = {
    "assumptions": "每条定理的假设完整列出",
    "proof_completeness": "证明无缺口，或标明未证部分",
    "boundary_conditions": "边界参数、平局规则与渐近量级",
}

EMPIRICAL = {
    "leakage": "预处理在切分之后，无跨集样本",
    "ablation": "关键组件逐一消融",
    "negative_control": "无关信息负对照",
}

REPRO = {
    "env_lock": "环境与依赖版本锁定",
    "repro_script": "一键复现全部报告的数值",
    "expected_results": "预期输出与失败边界",
}

BADGING = {
    "artifact_available": "制品可公开、持久获取",
    "artifact_evaluated": "独立运行后结果与论文一致",
    "artifact_reusable": "文档足以被他人复用",
}

REFORMS = {
    "population": "科学主张针对的人群或分布",
    "sampling_frame": "抽样框架与代表性论证",
    "outcome_definition": "结局变量定义与描述统计",
}

PROFILES: dict[str, dict[str, str]] = {
    "neurips": {**CORE, **THEORY, **EMPIRICAL, **REPRO},
    "reforms": {**CORE, **EMPIRICAL, **REPRO, **REFORMS},
    "acm": {**CORE, **REPRO, **BADGING},
}
STATUSES = frozenset({"reported", "not_applicable", "missing"})


def audit_checklist(path: Path, profile: str | None = None) -> CheckReport:
    """Check that every required item is answered, located, or justified as skipped."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("Unsupported checklist schema_version")
    if profile is None:
        profile = payload.get("profile")
    if not isinstance(profile, str) or profile not in PROFILES:
        raise ValueError(f"Unknown profile {profile!r}; use one of {sorted(PROFILES)}")
    items = payload.get("items")
    if not isinstance(items, dict) or not items:
        raise ValueError("items must be a non-empty object")

    required = PROFILES[profile]
    issues: list[Issue] = []
    reported = skipped = 0
    for key, label in required.items():
        row = items.get(key)
        if row is None:
            issues.append(Issue("missing_item", key, f"Not answered: {label}"))
            continue
        if not isinstance(row, dict):
            issues.append(Issue("invalid_item", key, "Item must be an object"))
            continue
        status = row.get("status")
        if status not in STATUSES:
            issues.append(Issue("unknown_status", key, f"status must be one of {sorted(STATUSES)}"))
            continue
        if status == "reported":
            where = row.get("where")
            if not isinstance(where, str) or len(where.strip()) < 2:
                issues.append(
                    Issue("unlocated_claim", key, "Say where it is reported (section/page)")
                )
            elif is_placeholder(where):
                issues.append(Issue("placeholder_text", key, "Location is still a template marker"))
            else:
                reported += 1
        elif status == "not_applicable":
            why = row.get("why")
            if not isinstance(why, str) or len(why.strip()) < 8:
                issues.append(Issue("unjustified_skip", key, "not_applicable needs a reason"))
            elif is_placeholder(why):
                issues.append(Issue("placeholder_text", key, "Reason is still a template marker"))
            else:
                skipped += 1
        else:
            issues.append(Issue("unfilled_item", key, f"Marked missing: {label}"))

    for key in items:
        if key not in required:
            issues.append(
                Issue("unknown_item", key, "Not part of the selected profile", severity="warning")
            )

    total = len(required)
    coverage = reported / total if total else 0.0
    if coverage < 0.5:
        issues.append(
            Issue(
                "low_coverage",
                "profile",
                f"{reported}/{total} items located; a submission needs most of them answered",
                severity="warning",
            )
        )
    return CheckReport(
        name=f"checklist:{profile}",
        checked=total,
        issues=tuple(issues),
        notes=(
            f"reported: {reported}",
            f"not applicable: {skipped}",
            f"coverage: {coverage:.0%}",
            "Official checklists remain authoritative for wording and scope.",
        ),
    )
