"""Compare coding workflows on the same task and account for every attempt."""

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median


def label(obj, key):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError(f"{key} must be a non-empty, printable string")
    return value.strip()


def compare(study):
    """Keep each workflow separate and require equal numbers of measured runs."""
    if not isinstance(study, dict) or not isinstance(study.get("runs"), list):
        raise ValueError("expected an object with a runs array")
    result = {k: label(study, k) for k in ("task", "base", "model", "scenario")}
    groups = defaultdict(list)
    seen = set()
    for run in study["runs"]:
        if not isinstance(run, dict):
            raise ValueError("each run must be an object")
        name = label(run, "id")
        if name in seen:
            raise ValueError(f"duplicate run id: {name}")
        seen.add(name)
        defects = run.get("defects")
        if type(defects) is not int or defects < 0:
            raise ValueError(f"{name}: defects must be a non-negative integer")
        for field in ("cost_usd", "recall"):
            v = run.get(field)
            if type(v) not in (int, float) or not math.isfinite(v) or v < 0:
                raise ValueError(f"{name}: invalid or missing {field}")
        if run["recall"] > 1:
            raise ValueError(f"{name}: recall must be between 0 and 1")
        groups[label(run, "workflow")].append(run)
    if len(groups) < 2:
        raise ValueError("at least two workflows are required")
    if len({len(group) for group in groups.values()}) != 1:
        raise ValueError("unequal run counts, cannot compare defect totals")

    result["workflows"] = {
        key: {
            "runs": len(group),
            "defects_total": sum(r["defects"] for r in group),
            "recall_median": median(r["recall"] for r in group),
            "cost_usd_median": median(r["cost_usd"] for r in group),
        }
        for key, group in sorted(groups.items())
    }
    return result


def display(report):
    print(f"{report['task']} @ {report['base']} | {report['model']} | {report['scenario']}")
    width = max(len("Workflow"), *(len(k) for k in report["workflows"]))
    print(f"{'Workflow':<{width}}  Runs  Defects (sum)  Recall (median)  USD (median)")
    for name, row in report["workflows"].items():
        print(
            f"{name:<{width}}  {row['runs']:>4}  {row['defects_total']:>13}"
            f"  {row['recall_median']:>15.3f}  {row['cost_usd_median']:>12.2f}"
        )
    print("Descriptive only. No significance test or ranking.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    command = sub.add_parser("compare", help="summarize one local JSON study")
    command.add_argument("study", type=Path)
    command.add_argument("--json", action="store_true", help="emit a JSON report")
    command = sub.add_parser("report", help="summarize a v1 plan and recorded attempts as JSON")
    command.add_argument("plan", type=Path)
    command.add_argument("attempts", type=Path)
    command.add_argument("--report-id", required=True, help="unique ID for this report revision")
    command.add_argument("--supersedes")
    from . import (
        agent_replay,
        analyzer,
        av,
        capture,
        community,
        exchange,
        experiment,
        feed,
        hardware,
        judge,
        nights,
        regression,
        replay,
        repository,
        runner,
        setup,
        simulation,
        study,
        ui,
    )

    for module in (
        agent_replay,
        analyzer,
        av,
        capture,
        community,
        exchange,
        experiment,
        feed,
        hardware,
        judge,
        nights,
        regression,
        replay,
        repository,
        runner,
        setup,
        simulation,
        study,
        ui,
    ):
        module.commands(sub)
    args = parser.parse_args(argv)
    if args.command == "ui":
        try:
            ui.serve(args)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
        return
    if hasattr(args, "run"):
        try:
            result = args.run(args)
            print(json.dumps(result, indent=2, allow_nan=False))
            if args.command == "check-regression":
                raise SystemExit(regression.EXIT_CODES[result["status"]])
        except (ValueError, OverflowError, RecursionError) as exc:
            parser.error(str(exc))
        except OSError:
            parser.error("cannot access local resource")
        return
    if args.command == "report":
        from .report import render_report

        try:
            print(render_report(args.plan, args.attempts, args.report_id, args.supersedes))
        except (ValueError, OverflowError) as exc:
            parser.error(str(exc))
        return
    try:
        report = compare(json.loads(args.study.read_text(encoding="utf-8")))
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        display(report)
