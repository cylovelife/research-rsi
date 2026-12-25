"""Offline command line entry point. @author cylovelife"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from research_rsi.artifacts import local_file, read_object, snapshot
from research_rsi.audit import CHECKS, audit_workspace
from research_rsi.checklist import PROFILES, audit_checklist
from research_rsi.novelty import audit_novelty
from research_rsi.protocol import create_cycle, freeze_cycle, verify_cycle
from research_rsi.report import CheckReport
from research_rsi.results import audit_results
from research_rsi.review import audit_review
from research_rsi.runs import log_run, report_runs
from research_rsi.workflow import (
    DECISIONS,
    audit_cases,
    evaluate_workflow,
    export_revision,
    record_decision,
    validate_plan,
)

EXIT_BLOCKED = 2


def _print_report(report: CheckReport) -> int:
    for note in report.notes:
        print(f"  note: {note}")
    for issue in report.issues:
        print(f"  {issue.severity.upper():7s} {issue.code:27s} {issue.subject}: {issue.message}")
    verdict = "consistent" if report.consistent else "blocked"
    print(f"{report.name}: {verdict} ({report.checked} checked)")
    print(f"  limit: {report.limitation}")
    return 0 if report.consistent else EXIT_BLOCKED


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local research protocol and evidence tools")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init-cycle", help="create an empty protocol draft")
    init.add_argument("directory", type=Path)

    freeze = sub.add_parser("freeze", help="hash the protocol and declared inputs")
    freeze.add_argument("directory", type=Path)
    freeze.add_argument("--anchor", type=Path, help="append the receipt hash to a ledger file")

    verify = sub.add_parser("verify", help="check frozen bytes and receipt fields")
    verify.add_argument("directory", type=Path)

    review = sub.add_parser("audit-review", help="check a claim/evidence ledger")
    review.add_argument("file", type=Path)
    review.add_argument("--workspace", type=Path, required=True)

    novelty = sub.add_parser("check-novelty", help="check a nearest-neighbour ledger")
    novelty.add_argument("file", type=Path)
    novelty.add_argument("--min-neighbors", type=int, default=3)

    results = sub.add_parser("check-results", help="check denominators, intervals, multiplicity")
    results.add_argument("file", type=Path)

    checklist = sub.add_parser("audit-checklist", help="check submission checklist coverage")
    checklist.add_argument("file", type=Path)
    checklist.add_argument("--profile", choices=sorted(PROFILES))

    runs = sub.add_parser("log-run", help="append one run record to a cycle ledger")
    runs.add_argument("directory", type=Path)
    runs.add_argument("--record", type=Path, required=True)

    report = sub.add_parser("report-runs", help="aggregate the run ledger and detect drift")
    report.add_argument("directory", type=Path)

    everything = sub.add_parser("audit-all", help="run every check present in a workspace")
    everything.add_argument("workspace", type=Path)
    everything.add_argument("--ledgers", type=Path, help="ledger directory relative to workspace")
    everything.add_argument(
        "--require", action="append", choices=sorted(CHECKS.values()), default=[]
    )

    copy = sub.add_parser("snapshot", help="copy one file to a new path and print SHA-256")
    copy.add_argument("source", type=Path)
    copy.add_argument("destination", type=Path)

    cases = sub.add_parser("audit-cases", help="verify and group casebooks across papers")
    cases.add_argument("directories", type=Path, nargs="+")

    evaluate = sub.add_parser("evaluate-workflow", help="check a paired workflow comparison")
    evaluate.add_argument("directory", type=Path)
    decision = sub.add_parser("record-decision", help="write a create-only decision record")
    decision.add_argument("directory", type=Path)
    decision.add_argument("status", choices=DECISIONS)
    decision.add_argument("--reason", required=True)
    export = sub.add_parser("export-revision", help="recover baseline or export adopted candidate")
    export.add_argument("directory", type=Path)
    export.add_argument("revision", choices=("baseline", "candidate"))
    export.add_argument("destination", type=Path)
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    try:
        if args.command == "init-cycle":
            create_cycle(args.directory)
            print("Created draft cycle; fill protocol.json before freezing.")
            return 0
        if args.command == "snapshot":
            print(snapshot(args.source, args.destination))
            return 0
        if args.command == "audit-cases":
            print(json.dumps(audit_cases(args.directories), indent=2, ensure_ascii=False))
            return 0
        if args.command == "evaluate-workflow":
            evaluation = evaluate_workflow(args.directory)
            print(json.dumps(asdict(evaluation), indent=2, ensure_ascii=False))
            return 0 if evaluation.eligible else EXIT_BLOCKED
        if args.command == "record-decision":
            record = record_decision(args.directory, args.status, args.reason)
            print(json.dumps(record, indent=2, ensure_ascii=False))
            return 0
        if args.command == "export-revision":
            print(export_revision(args.directory, args.revision, args.destination))
            return 0
        if args.command == "freeze":
            protocol = read_object(local_file(args.directory, "protocol.json"))
            if "workflow" in protocol:
                validate_plan(args.directory, protocol)
            print(
                json.dumps(freeze_cycle(args.directory, args.anchor), indent=2, ensure_ascii=False)
            )
            return 0
        if args.command == "verify":
            receipt = verify_cycle(args.directory)
            env = receipt.get("environment", {})
            suffix = f"; python {env.get('python', 'unrecorded')}" if env else ""
            print(
                f"Integrity verified: {len(receipt['files'])} files{suffix};"
                " not an effect evaluation."
            )
            return 0
        if args.command == "audit-review":
            report = audit_review(args.file, args.workspace)
            print(json.dumps({"consistent": report.consistent, **asdict(report)}, indent=2))
            return 0 if report.consistent else EXIT_BLOCKED
        if args.command == "check-novelty":
            return _print_report(audit_novelty(args.file, args.min_neighbors))
        if args.command == "check-results":
            return _print_report(audit_results(args.file))
        if args.command == "audit-checklist":
            return _print_report(audit_checklist(args.file, args.profile))
        if args.command == "log-run":
            entry = log_run(args.directory, args.record)
            prefix = str(entry["protocol_sha256"])[:12]
            print(f"Logged run {entry['run_id']} against protocol {prefix}")
            return 0
        if args.command == "report-runs":
            return _print_report(report_runs(args.directory))

        blocked = False
        outcomes = audit_workspace(args.workspace, args.ledgers)
        if all(item.status == "absent" for item in outcomes):
            print("audit-all: no ledgers found; check --ledgers")
            blocked = True
        for outcome in outcomes:
            if outcome.status in {"absent", "invalid"}:
                print(f"{outcome.name:10s} {outcome.status:8s} {outcome.detail}")
                blocked = blocked or outcome.status == "invalid" or outcome.name in args.require
                continue
            print(f"{outcome.name:10s} {outcome.status}")
            for issue in outcome.report.issues if outcome.report else ():
                head = f"  {issue.severity.upper():7s} {issue.code:27s} {issue.subject}"
                print(f"{head}: {issue.message}")
            blocked = blocked or outcome.status != "consistent"
        print(
            "audit-all: blocked by structural findings"
            if blocked
            else "audit-all: structurally consistent"
        )
        return EXIT_BLOCKED if blocked else 0
    except (OSError, ValueError, OverflowError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
