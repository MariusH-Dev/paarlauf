"""Plan and log measurements from an independently operated workflow."""

import hashlib
import uuid
from pathlib import Path

from .local import locked, persist, schedule
from .report import (
    HASHES,
    MEASUREMENTS,
    build_report,
    group_attempts,
    label,
    number,
    read_input,
    record,
    require,
    validate_plan,
    version,
)


def prepare(args):
    plan = read_input(args.template, "plan template")
    validate_plan(plan)
    require(1 <= args.pairs <= 10000, "pairs")
    for key in HASHES:
        path = getattr(args, key)
        require(path.is_file(), key)
        with path.open("rb") as stream:
            plan["conditions"][key] = hashlib.file_digest(stream, "sha256").hexdigest()
    plan["study_id"] = uuid.uuid4().hex
    if args.seed is not None:
        number(args.seed, "seed", integer=True)
        plan["conditions"]["seed"] = args.seed
    ids = sorted(v["id"] for v in plan["variants"])
    plan["slots"] = schedule(args.pairs, plan["conditions"]["seed"], ids)
    validate_plan(plan)
    require(not args.directory.exists(), "new study directory")
    args.directory.mkdir(mode=0o700, parents=True)
    persist(args.directory / "plan.json", plan)
    persist(args.directory / "attempts.json", [])
    return plan


def read(directory):
    plan = read_input(directory / "plan.json", "plan")
    validate_plan(plan)
    rows = read_input(directory / "attempts.json", "attempts")
    return plan, rows, group_attempts(plan, rows)


def attach_judgment(plan, rows, row, path):
    result = read_input(path, "judgment")
    record(
        result,
        "judgment",
        (
            "schema_version",
            "attempt_id",
            "status",
            "accepted",
            "defects",
            "judge_cost_usd",
            "judge_s",
            "checks",
            "platform",
            "inputs",
        ),
    )
    version(result)
    label(result["attempt_id"], "attempt_id")
    record(result["inputs"], "inputs", ("hidden_checks", "solution_sha256", "image", "evaluator"))
    require(
        result["inputs"]["hidden_checks"] == plan["conditions"]["hidden_checks"], "judgment hidden checks"
    )
    require(result["status"] is not None, "unfinished judgment")
    require(
        not any(r.get("observations", {}).get("judgment_id") == result["attempt_id"] for r in rows),
        "duplicate judgment",
    )
    if result["status"] == "completed":
        number(result["defects"], "defects", integer=True)
        number(result["checks"], "checks", integer=True, minimum=1)
        require(
            result["defects"] <= result["checks"] and result["accepted"] is (result["defects"] == 0),
            "judgment acceptance",
        )
    for key in ("status", "accepted", "defects", "judge_cost_usd"):
        row[key] = result[key]
    row["observations"] = {
        "judgment_id": result["attempt_id"],
        "inputs": result["inputs"],
        "platform": result["platform"],
        "judge_s": result["judge_s"],
    }


def append(args, *, check_revision=None):
    with locked(args.directory):
        plan, rows, groups = read(args.directory)
        if check_revision:
            check_revision(plan, rows)
        require(
            plan["suite"]
            not in (
                "boundary-v1",
                "simulated-review-v1",
                "claude-function-v1",
                "agent-function-v1",
                "agent-replay-v1",
                "ram-av-v1",
                "ram-native-v1",
                "ram-metal-v1",
            ),
            "manual study",
        )
        require(args.slot in groups, "slot")
        slot = next(s for s in plan["slots"] if s["id"] == args.slot)
        variant = next(v for v in plan["variants"] if v["id"] == slot["variant_id"])
        accepted = {"pass": True, "reject": False}.get(args.outcome)
        row = {
            "schema_version": 1,
            "study_id": plan["study_id"],
            "attempt_id": uuid.uuid4().hex,
            "slot_id": args.slot,
            "attempt_no": len(groups[args.slot]) + 1,
            "variant": variant,
            "conditions": plan["conditions"],
            "started_at": args.started_at,
            "ended_at": args.ended_at,
            "status": "completed" if accepted is not None else args.outcome,
            "accepted": accepted,
            **{k: getattr(args, k) for k in MEASUREMENTS},
        }
        require((args.outcome == "judged") == bool(args.judgment), "judgment")
        if args.judgment:
            require(
                not args.observations and args.defects is None and args.judge_cost_usd is None,
                "judgment overrides",
            )
            attach_judgment(plan, rows, row, args.judgment)
        if args.observations:
            row["observations"] = read_input(args.observations, "observations")
        rows.append(row)
        group_attempts(plan, rows)
        persist(args.directory / "attempts.json", rows)
        return {
            "attempt_id": row["attempt_id"],
            "slot_id": args.slot,
            "attempt_no": row["attempt_no"],
            "status": row["status"],
            "accepted": row["accepted"],
        }


def status(args):
    plan, rows, groups = read(args.directory)
    report = build_report(plan, rows, "preview")
    slots = sorted(plan["slots"], key=lambda s: s["position"])
    outcomes = {}
    for slot in slots:
        group = groups[slot["id"]]
        outcome = None
        if group and group[-1]["status"] is not None:
            outcome = any(row["accepted"] for row in group)
        outcomes.setdefault(slot["variant_id"], {})[slot["repetition"]] = outcome
    baseline = plan["baseline_id"]
    comparisons = []
    for name in sorted(outcomes.keys() - {baseline}):
        counts = dict(both=0, baseline_only=0, candidate_only=0, neither=0, unresolved=0)
        for rep, a in outcomes[baseline].items():
            b = outcomes[name][rep]
            if a is None or b is None:
                counts["unresolved"] += 1
            elif a and b:
                counts["both"] += 1
            elif a or b:
                counts["baseline_only" if a else "candidate_only"] += 1
            else:
                counts["neither"] += 1
        comparisons.append({"candidate": name, **counts})
    return {
        "study_id": plan["study_id"],
        "baseline_id": baseline,
        "complete": report["complete"],
        "unstarted": [s["id"] for s in slots if not groups[s["id"]]],
        "interrupted": [r["attempt_id"] for r in rows if r["status"] is None],
        "pairs": comparisons,
        "variants": report["variants"],
    }


def commands(sub):
    p = sub.add_parser("plan", help="hash task inputs and schedule paired repetitions")
    p.add_argument("directory", type=Path)
    p.add_argument("--template", required=True, type=Path)
    for k in HASHES:
        p.add_argument("--" + k.replace("_", "-"), required=True, type=Path)
    p.add_argument("--pairs", type=int, default=1)
    p.add_argument("--seed", type=int)
    p.set_defaults(run=prepare)
    p = sub.add_parser("record", help="append one manually observed outcome")
    p.add_argument("directory", type=Path)
    p.add_argument("outcome", choices=("judged", "pass", "reject", "failed", "timeout", "cancelled"))
    p.add_argument(
        "--confirm-conditions",
        action="store_true",
        required=True,
        help="confirm observed variant and conditions match the planned slot",
    )
    for flag in ("slot", "started-at", "ended-at"):
        p.add_argument("--" + flag, required=True)
    for k in MEASUREMENTS:
        p.add_argument("--" + k.replace("_", "-"), type=int if k in ("defects", "tokens") else float)
    p.add_argument("--observations", type=Path)
    p.add_argument("--judgment", type=Path)
    p.set_defaults(run=append)
    p = sub.add_parser("status", help="inspect open work and paired acceptance counts")
    p.add_argument("directory", type=Path)
    p.set_defaults(run=status)
