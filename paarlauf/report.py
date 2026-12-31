"""Offline v1 report producer. Inputs are data, never executable tasks."""

import json
import math
import re
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from statistics import median

IDENTITY = (
    "schema_version",
    "study_id",
    "origin",
    "suite",
    "task_class",
    "task_id",
    "base",
    "factor",
    "baseline_id",
)
STATUSES = ("completed", "failed", "timeout", "cancelled")
VARIANT = ("id", "model", "config", "workflow", "cli")
HASHES = ("prompt", "fixtures", "rubric", "hidden_checks")
REFERENCES = ("tools", "environment", "accounting")
BUDGET = ("wall_s", "tokens", "usd", "max_attempts")
MEASUREMENTS = ("defects", "recall", "elapsed_s", "tokens", "cost_usd", "judge_cost_usd")
ATTEMPT = (
    "schema_version",
    "study_id",
    "attempt_id",
    "slot_id",
    "attempt_no",
    "variant",
    "conditions",
    "started_at",
    "ended_at",
    "status",
    "accepted",
    *MEASUREMENTS,
)


def require(ok, field):
    if not ok:
        raise ValueError(f"invalid or missing {field}")


def record(data, name, fields, optional=()):
    require(isinstance(data, dict), name)
    for field in fields:
        require(field in data, f"{name}.{field}")
    require(not data.keys() - set(fields) - set(optional), f"{name} fields")


def label(value, field):
    require(isinstance(value, str) and value and value.isprintable() and value == value.strip(), field)


def number(value, field, *, integer=False, minimum=0):
    valid = type(value) is int or (not integer and type(value) is float and math.isfinite(value))
    require(valid and value >= minimum, field)


def version(data):
    require(type(data["schema_version"]) is int and data["schema_version"] == 1, "schema_version")


def validate_conditions(data):
    record(data, "conditions", (*HASHES, *REFERENCES, "seed"))
    for key in HASHES:
        require(isinstance(data[key], str) and re.fullmatch("[0-9a-f]{64}", data[key]), key)
    for key in REFERENCES:
        label(data[key], key)
    number(data["seed"], "seed", integer=True)


def validate_variant(variant):
    record(variant, "variant", VARIANT)
    for key in VARIANT:
        label(variant[key], key)


def validate_identity(plan):
    version(plan)
    for key in IDENTITY[1:]:
        label(plan[key], key)
    require(plan["origin"] in ("synthetic", "local"), "origin")
    factor = plan["factor"]
    if factor == "solo":
        require(plan["suite"] == "ram-metal-v1", "solo suite")
    else:
        require(factor in ("model", "workflow", "cli", "bundle"), "factor")


def validate_plan(plan):
    record(plan, "plan", (*IDENTITY, "conditions", "budget", "variants", "slots"))
    validate_identity(plan)
    validate_conditions(plan["conditions"])
    budget = plan["budget"]
    record(budget, "budget", BUDGET)
    for key in BUDGET:
        if key in ("usd", "tokens", "wall_s") and budget[key] is None:
            continue
        number(
            budget[key],
            key,
            integer=key in ("tokens", "max_attempts"),
            minimum=1 if key == "max_attempts" else 0,
        )

    validate_slots(plan["slots"], validate_variants(plan))


def validate_variants(plan):
    variants = plan["variants"]
    factor = plan["factor"]
    require(isinstance(variants, list), "variants")
    if factor == "solo":
        require(plan["suite"] == "ram-metal-v1" and len(variants) == 1, "solo variant")
    else:
        require(len(variants) >= 2, "variants")
    ids = set()
    for variant in variants:
        validate_variant(variant)
        require(variant["id"] not in ids, "variant.id")
        ids.add(variant["id"])
        for key in ("model", "config", "workflow", "cli"):
            if factor == "bundle" or key == factor or (key == "config" and factor == "model"):
                continue
            require(variant[key] == variants[0][key], f"factor: {key}")
    require(plan["baseline_id"] in ids, "baseline_id")
    return ids


def validate_slots(slots, ids):
    require(isinstance(slots, list) and slots and len(slots) % len(ids) == 0, "slots")
    count = len(slots) // len(ids)
    seen, pairs, positions = set(), set(), set()
    for slot in slots:
        record(slot, "slot", ("id", "variant_id", "repetition", "position"))
        label(slot["id"], "slot.id")
        require(slot["id"] not in seen, "slot.id")
        seen.add(slot["id"])
        label(slot["variant_id"], "variant_id")
        require(slot["variant_id"] in ids, "variant_id")
        number(slot["repetition"], "repetition", integer=True, minimum=1)
        pair = (slot["variant_id"], slot["repetition"])
        require(slot["repetition"] <= count and pair not in pairs, "repetition")
        pairs.add(pair)
        pos = slot["position"]
        number(pos, "position", integer=True, minimum=1)
        require(pos <= len(slots) and pos not in positions, "position")
        positions.add(pos)


def utc(row, field):
    value = row[field]
    pattern = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)"
    require(isinstance(value, str) and re.fullmatch(pattern, value), field)
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"invalid {field}") from None


def validate_outcome(row, task_class):
    start = utc(row, "started_at")
    if row["status"] is None:
        require(row["ended_at"] is None, "status/ended_at")
    else:
        require(row["status"] in STATUSES, "status")
        require(start <= utc(row, "ended_at"), "ended_at")
    if row["status"] == "completed":
        require(type(row["accepted"]) is bool, "accepted")
    else:
        require(row["accepted"] is None, "accepted")
    for key in MEASUREMENTS:
        if row[key] is not None:
            number(row[key], key, integer=key in ("tokens", "defects"))
    if row["recall"] is not None:
        require(task_class == "handoff" and row["recall"] <= 1, "recall")
    if "observations" in row:
        require(isinstance(row["observations"], dict), "observations")
        try:
            json.dumps(row["observations"], allow_nan=False)
        except (ValueError, RecursionError):
            raise ValueError("invalid observations") from None


def group_attempts(plan, attempts, *, inspect_av=False):
    from paarlauf.av import SUITES, assess

    require(isinstance(attempts, list), "attempts")
    variants = {v["id"]: v for v in plan["variants"]}
    expected = {s["id"]: variants[s["variant_id"]] for s in plan["slots"]}
    slots = {key: [] for key in expected}
    seen = set()
    for row in attempts:
        record(row, "attempt", ATTEMPT, ("observations",))
        version(row)
        require(row["study_id"] == plan["study_id"], "study_id")
        label(row["attempt_id"], "attempt_id")
        require(row["attempt_id"] not in seen, "attempt_id")
        seen.add(row["attempt_id"])
        slot = row["slot_id"]
        label(slot, "slot_id")
        require(slot in expected, "slot_id")
        validate_variant(row["variant"])
        validate_conditions(row["conditions"])
        for name, reference in (("variant", expected[slot]), ("conditions", plan["conditions"])):
            for key, value in reference.items():
                require(row[name][key] == value, f"{name}.{key}")
        validate_outcome(row, plan["task_class"])
        if plan["suite"] in SUITES and not inspect_av and row["status"] == "completed":
            result = assess(plan, row)
            require(not row["accepted"] or result["technical"] == "passed", "AV acceptance")
        number(row["attempt_no"], "attempt_no", integer=True, minimum=1)
        slots[slot].append(row)
    for group in slots.values():
        group.sort(key=lambda row: row["attempt_no"])
        validate_retries(group, plan["budget"])
    return slots


def validate_retries(group, budget):
    require(len(group) <= budget["max_attempts"], "budget.max_attempts")
    previous = None
    for index, row in enumerate(group, start=1):
        require(row["attempt_no"] == index, "attempt_no")
        if previous is not None:
            require(previous["status"] is not None, "retry after unresolved attempt")
            require(not previous["accepted"], "attempt after accepted result")
            require(utc(row, "started_at") >= utc(previous, "ended_at"), "started_at")
        previous = row
    # Unknown usage can never reduce the known lower bound.
    for field, limit in (("cost_usd", "usd"), ("elapsed_s", "wall_s"), ("tokens", "tokens")):
        if budget[limit] is None:
            continue
        known = sum(Decimal(str(row[field])) for row in group if row[field] is not None)
        require(known <= Decimal(str(budget[limit])), f"budget.{limit}")


def total(rows, field):
    if any(row[field] is None for row in rows):
        return None
    result = float(sum(Decimal(str(row[field])) for row in rows))
    require(math.isfinite(result), field)
    return result


def summarize(variant, groups):
    rows = [row for group in groups for row in group]
    evaluated = []
    for group in groups:
        for row in reversed(group):
            if row["status"] == "completed":
                evaluated.append(row)
                break
    defects = [row["defects"] for row in evaluated if row["defects"] is not None]
    recall = [row["recall"] for row in evaluated if row["recall"] is not None]
    accepted = sum(any(row["accepted"] for row in group) for group in groups)
    work = total(rows, "cost_usd")
    return {
        **{key: variant[key] for key in VARIANT},
        "planned": len(groups),
        "started": sum(bool(group) for group in groups),
        "attempts": len(rows),
        "unresolved": sum(row["status"] is None for row in rows),
        "by_status": {status: sum(row["status"] == status for row in rows) for status in STATUSES},
        "accepted": accepted,
        "defects_total": sum(defects) if defects else None,
        "defects_samples": len(defects),
        "recall_median": median(recall) if recall else None,
        "recall_samples": len(recall),
        "work_usd": work,
        "judge_usd": total(rows, "judge_cost_usd"),
        "work_s": total(rows, "elapsed_s"),
        "work_usd_per_acceptance": work / accepted if work is not None and accepted else None,
    }


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON field")
    return result


def read_float(text):
    value = float(text)
    if value == 0 and re.search("[1-9]", text.lower().partition("e")[0]):
        # Preserve underflow as an invalid number until we know the field name.
        return math.nan
    return value


def read_input(path, name):
    try:
        return json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields, parse_float=read_float
        )
    except (ValueError, OSError, RecursionError):
        raise ValueError(f"{name}: expected readable UTF-8 JSON with unique fields") from None


def render_report(plan_path, attempts_path, report_id, supersedes=None):
    """Return one deterministic JSON snapshot without modifying either source."""
    report = build_report(
        read_input(plan_path, "plan"), read_input(attempts_path, "attempts"), report_id, supersedes
    )
    return json.dumps(report, indent=2, allow_nan=False)


def build_report(plan, attempts, report_id, supersedes=None):
    label(report_id, "report_id")
    validate_plan(plan)
    slots = group_attempts(plan, attempts)
    groups = defaultdict(list)
    for slot in sorted(plan["slots"], key=lambda s: s["id"]):
        group = slots[slot["id"]]
        groups[slot["variant_id"]].append(group)
    variants = sorted(plan["variants"], key=lambda v: v["id"])
    complete = all(group and group[-1]["status"] is not None for group in slots.values())
    report = {
        **{key: plan[key] for key in IDENTITY},
        "report_id": report_id,
        "complete": complete,
        "variants": [summarize(v, groups[v["id"]]) for v in variants],
    }
    if supersedes is not None:
        label(supersedes, "supersedes")
        require(supersedes != report_id, "supersedes")
        report["supersedes"] = supersedes
    return report
