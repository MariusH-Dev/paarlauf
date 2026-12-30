"""Paired, deterministic demonstration of independent test-writing review."""

import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from .exchange import digest
from .local import locked, persist, schedule
from .report import build_report, number, read_input, record, require
from .runner import IMAGE, PROGRAMS, Docker, Stopped

# No file, prompt or program from the calling workspace is executed. The tiny
# fixture adapter edits one comparison in a fixed JS function. A new process
# generates a regression test from the public requirement alone.
CASES = {
    "minimum": (
        {
            "source": "function eligible(value) { return false; }",
            "direction": "minimum",
            "limit": 18,
            "inclusive": True,
        },
        [(10, False), (18, True), (23, True)],
    ),
    "maximum": (
        {
            "source": "function eligible(value) { return false; }",
            "direction": "maximum",
            "limit": 5,
            "inclusive": False,
        },
        [(0, True), (5, False), (6, False)],
    ),
}
WALL = 45


def make_plan(args, study, platform):
    task, checks = CASES[args.case]
    variants = [
        {
            "id": name,
            "model": "deterministic-rule-v1",
            "config": "fixed",
            "workflow": workflow,
            "cli": "fixture-js-v1",
        }
        for name, workflow in (("A", "single-pass"), ("B", "test-writing-review"))
    ]
    return {
        "schema_version": 1,
        "study_id": study,
        "origin": "synthetic",
        "suite": "boundary-v1",
        "task_class": "bugfix",
        "task_id": args.case,
        "base": digest(task["source"]),
        "factor": "workflow",
        "baseline_id": "A",
        "conditions": {
            "prompt": digest(task),
            "fixtures": digest(task["source"]),
            "hidden_checks": digest(checks),
            "rubric": digest("all checks pass"),
            "environment": platform + "/" + IMAGE,
            "tools": digest(PROGRAMS),
            "seed": args.seed,
            "accounting": "local-zero-fees-v1",
        },
        "budget": {"wall_s": WALL, "tokens": 0, "usd": 0, "max_attempts": 1},
        "variants": variants,
        "slots": schedule(args.pairs, args.seed),
    }


def evaluate(run, case, review):
    task, checks = CASES[case]
    patch = run("implement", task)
    observations = {"review_test": None, "reproduced": None}
    if review:
        test = run("review", {"task": task, "source": patch})
        actual = run("runtime", {"source": patch, "values": [test["value"]]})
        reproduced = actual != [test["expected"]]
        observations.update(review_test=digest(test), reproduced=reproduced)
        if reproduced:
            patch = run("repair", {"source": patch, "test": test})
    # The runtime receives inputs only, and the controller compares outputs.
    values, expected = zip(*checks, strict=True)
    outputs = run("runtime", {"source": patch, "values": values})
    require(
        isinstance(outputs, list)
        and len(outputs) == len(expected)
        and all(type(v) is bool for v in outputs),
        "evaluation",
    )
    defects = sum(a != b for a, b in zip(outputs, expected, strict=True))
    return {
        "accepted": not defects,
        "defects": defects,
        "status": "completed",
        "observations": {**observations, "patch": patch, "patch_sha256": digest(patch)},
    }


def guard(args):
    check_control(args.control, WALL * 2 * args.pairs)


def check_control(path, reserved):
    control = read_input(path, "queue control")
    flags = ("authorized", "foreground", "low_battery", "locked", "cancel")
    record(control, "queue control", (*flags, "wall_s"))
    require(all(type(control[k]) is bool for k in flags), "queue flags")
    number(control["wall_s"], "wall_s", integer=True)
    require(control["wall_s"] >= reserved, "reserved queue budget")
    if not control["authorized"] or any(control[k] for k in flags[1:]):
        raise Stopped("cancelled")


def now():
    return datetime.now(UTC).isoformat()


def execute(args, docker, plan, rows, slot):
    job = uuid.uuid4().hex
    variant = next(v for v in plan["variants"] if v["id"] == slot["variant_id"])
    row = {
        "schema_version": 1,
        "study_id": plan["study_id"],
        "attempt_id": job,
        "slot_id": slot["id"],
        "attempt_no": 1,
        "conditions": plan["conditions"],
        "variant": variant,
        "started_at": now(),
        "ended_at": None,
        "status": None,
        "accepted": None,
        "defects": None,
        "recall": None,
        "elapsed_s": None,
        "tokens": 0,
        "cost_usd": 0,
        "judge_cost_usd": 0,
    }
    rows.append(row)
    path = args.directory / "attempts.json"
    persist(path, rows)
    start = time.monotonic()

    def run(program, data):
        return docker.run(job, program, data, start + WALL, lambda: guard(args))

    try:
        result = evaluate(run, args.case, slot["variant_id"] == "B")
        if time.monotonic() - start > WALL:
            raise Stopped("timeout")
        guard(args)
        row.update(result)
    except Stopped as exc:
        row["status"] = str(exc)
    except (OSError, ValueError):
        row["status"] = "failed"
    elapsed = time.monotonic() - start
    docker.clean(job)
    row.update(ended_at=now(), elapsed_s=round(min(WALL, elapsed), 6))
    persist(path, rows)


def replay(args):
    number(args.seed, "seed", integer=True)
    require(1 <= args.pairs <= 10, "pairs (1-10)")
    try:
        guard(args)
        args.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with locked(args.directory), tempfile.TemporaryDirectory() as config:
            return dispatch(args, Docker(config))
    except Stopped:
        raise ValueError("queue paused, cancelled or unauthorized") from None


def dispatch(args, docker):
    root = args.directory
    source, log = root / "plan.json", root / "attempts.json"
    prior = read_input(source, "plan") if source.exists() else None
    rows = read_input(log, "attempts") if log.exists() else []
    if source.exists():
        build_report(prior, rows, "check")
        platform = prior["conditions"]["environment"].removesuffix("/" + IMAGE)
        require(prior == make_plan(args, prior["study_id"], platform), "changed replay")
        require(log.exists() or not (root / "report.json").exists(), "missing replay history")
        for row in rows:
            if row["status"] is None:
                docker.clean(row["attempt_id"])
                row.update(ended_at=now(), status="failed", observations={"interrupted": True})
                persist(log, rows)
    else:
        require(not log.exists() and not (root / "report.json").exists(), "new replay directory")
    guard(args)
    checks = docker.verify()
    guard(args)
    study = prior["study_id"] if prior else uuid.uuid4().hex
    plan = make_plan(args, study, checks["platform"])
    if prior is None:
        persist(source, plan)
    else:
        require(prior == plan, "changed replay; use a new directory")
    for slot in plan["slots"]:
        if any(row["slot_id"] == slot["id"] for row in rows):
            continue
        guard(args)
        execute(args, docker, plan, rows, slot)
    report = build_report(plan, rows, study + "-final")
    guard(args)
    persist(root / "report.json", report)
    return report


def commands(sub):
    p = sub.add_parser("replay", help="run a disposable synthetic workflow comparison")
    p.add_argument("directory", type=Path)
    p.add_argument("--control", required=True, type=Path, help="local queue permission file")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--pairs", type=int, default=1)
    p.add_argument("--case", choices=CASES, default="minimum")
    p.set_defaults(run=replay)
