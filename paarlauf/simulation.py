"""An offline pair of rule-based agents. All usage is virtual, all inputs built in."""

import operator
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .exchange import digest
from .local import locked, persist, schedule
from .replay import CASES, evaluate
from .report import build_report, number, read_input, record, require

SUITE = "simulated-review-v1"
TASKS = {"minimum": "Mindestalter ab 18 Jahren", "maximum": "Warenkorb mit weniger als 5 Artikeln"}
SECONDS = {"implement": 30, "review": 10, "reproduce": 5, "repair": 15}
OPERATORS = {">": operator.gt, "<": operator.lt, ">=": operator.ge, "<=": operator.le}


def make_plan(request):
    record(request, "simulation", ("id", "case", "pairs", "seed", "wall_s"))
    key, case = request["id"], request["case"]
    require(isinstance(key, str) and re.fullmatch("[a-f0-9]{32}", key), "simulation id")
    require(isinstance(case, str) and case in TASKS, "simulation case")
    for field, low, high in (("pairs", 1, 10), ("seed", 0, 2**32 - 1), ("wall_s", 1, 120)):
        number(request[field], field, integer=True, minimum=low)
        require(request[field] <= high, field)
    task, checks = CASES[case]
    seed, wall = request["seed"], request["wall_s"]
    conditions = dict(
        prompt=digest(task),
        fixtures=digest(task["source"]),
        rubric=digest("all checks pass"),
        hidden_checks=digest(checks),
        tools="boundary-rules-v1",
        environment="offline-simulation-v1",
        accounting="virtual-20-tokens-2-cents-per-second-v1",
        seed=seed,
    )
    variants = [
        dict(id=vid, model="rule-v1", config="fixed", cli="simulator-v1", workflow=name)
        for vid, name in (("A", "Ohne Review"), ("B", "Mit Test-Review"))
    ]
    return dict(
        schema_version=1,
        study_id="sim-" + key,
        origin="synthetic",
        suite=SUITE,
        task_class="Grenzwert",
        task_id=TASKS[case],
        base="fixture-" + case + "-v1",
        factor="workflow",
        baseline_id="A",
        conditions=conditions,
        variants=variants,
        slots=schedule(request["pairs"], seed),
        budget=dict(wall_s=wall, tokens=wall * 20, usd=wall * 2 / 100, max_attempts=1),
    )


def attempt(plan, case, slot, start):
    variant = next(v for v in plan["variants"] if v["id"] == slot["variant_id"])
    steps = []
    elapsed = 0
    limit_s = plan["budget"]["wall_s"]

    def charge(step):
        nonlocal elapsed
        if elapsed + SECONDS[step] > limit_s:
            elapsed = limit_s
            raise TimeoutError(step)
        elapsed += SECONDS[step]
        steps.append(step)

    def agent(program, data):
        # Only the reviewer's reproduction counts as work. Final checks are billed separately.
        if program == "runtime":
            if steps[-1] == "review":
                charge("reproduce")
            op, limit = data["source"]
            return [OPERATORS[op](value, limit) for value in data["values"]]
        charge(program)
        if program == "implement":
            return (">" if data["direction"] == "minimum" else "<", data["limit"])
        if program == "review":
            task = data["task"]
            return {"value": task["limit"], "expected": task["inclusive"]}
        if program == "repair":
            op, limit = data["source"]
            return (op + "=", limit)
        raise ValueError("unknown simulation step")

    try:
        result = evaluate(agent, case, variant["id"] == "B")
    except TimeoutError as exc:
        result = dict(status="timeout", accepted=None, defects=None, observations={"stopped_at": str(exc)})
    result["observations"]["steps"] = steps
    return dict(
        schema_version=1,
        study_id=plan["study_id"],
        slot_id=slot["id"],
        attempt_id=plan["study_id"] + "-" + slot["id"],
        attempt_no=1,
        variant=variant,
        conditions=plan["conditions"],
        started_at=start.isoformat(),
        ended_at=(start + timedelta(seconds=elapsed)).isoformat(),
        elapsed_s=elapsed,
        cost_usd=elapsed * 2 / 100,
        tokens=elapsed * 20,
        judge_cost_usd=0.1 if result["status"] == "completed" else 0,
        recall=None,
        **result,
    )


def simulate(root, request):
    plan = make_plan(request)
    directory = root / plan["study_id"]
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    source, log, final = (directory / f for f in ("plan.json", "attempts.json", "report.json"))
    require(
        not any(p.is_symlink() for p in (directory, source, log, final, directory / ".lock")),
        "simulation directory",
    )
    with locked(directory):
        if source.exists():
            require(read_input(source, "plan") == plan, "changed simulation")
            rows = read_input(log, "attempts")
            report = build_report(plan, rows, digest([plan, rows]))
            require(
                [r["slot_id"] for r in rows] == [s["id"] for s in plan["slots"][: len(rows)]],
                "simulation order",
            )
            require(
                all(
                    r["status"] in ("timeout", "completed")
                    and r["elapsed_s"] is not None
                    and r["attempt_id"] == plan["study_id"] + "-" + r["slot_id"]
                    for r in rows
                ),
                "simulation history",
            )
            if final.exists():
                require(report["complete"] and read_input(final, "report") == report, "report")
                return plan, rows, report
        else:
            require(
                not final.exists() and (not log.exists() or read_input(log, "attempts") == []),
                "simulation history",
            )
            rows = []
            persist(log, rows)
            persist(source, plan)
        clock = datetime(2026, 1, 1, tzinfo=UTC)
        clock += timedelta(seconds=sum(r["elapsed_s"] for r in rows))
        for slot in plan["slots"][len(rows) :]:
            row = attempt(plan, request["case"], slot, clock)
            clock += timedelta(seconds=row["elapsed_s"])
            rows.append(row)
            persist(log, rows)
        report = build_report(plan, rows, digest([plan, rows]))
        persist(final, report)
    return plan, rows, report


def run(args):
    key = uuid.uuid4().hex
    if args.study_id is not None:
        require(re.fullmatch("sim-[a-f0-9]{32}", args.study_id), "simulation id")
        key = args.study_id.removeprefix("sim-")
    _, _, report = simulate(
        args.workspace, dict(id=key, case=args.case, pairs=args.pairs, seed=args.seed, wall_s=args.wall_s)
    )
    return report


def commands(sub):
    parser = sub.add_parser("simulate", help="compare two simulated workflows offline")
    parser.add_argument("--workspace", type=Path, default=Path("runs/ui"))
    parser.add_argument("--case", choices=TASKS, default="minimum")
    parser.add_argument("--pairs", type=int, default=3, help="1–10 pairs")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--wall-s", type=int, default=60, help="1–120 virtual seconds per slot")
    parser.add_argument("--study-id", help="sim- plus 32 lowercase hex digits, reuse to resume")
    parser.add_argument("--summary", action="store_true", help="print a compact table instead of JSON")
    parser.set_defaults(run=run)


def summary(report: dict) -> str:
    """Render a finished simulation. Work totals exclude the separate judging fee."""
    lines = [
        f"Synthetic · {report['task_id']}",
        "",
        f"{'Workflow':<19}  {'Passed':>6}  {'Timeouts':>8}  {'Defects':>7}  {'Work s':>6}  {'Work USD':>8}",
    ]
    for row in report["variants"]:
        name = f"{row['id']}  {row['workflow']}"
        passed = f"{row['accepted']}/{row['planned']}"
        defects = row["defects_total"] if row["defects_samples"] == row["planned"] else "?"
        lines.append(
            f"{name:<19}  {passed:>6}  {row['by_status']['timeout']:>8}  {defects:>7}  "
            f"{row['work_s']:>6.0f}  {row['work_usd']:>8.2f}"
        )
    lines.extend(["", "Virtual time and cost. No model calls. ? = incomplete measurement."])
    return "\n".join(lines)
