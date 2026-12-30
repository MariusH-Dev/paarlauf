"""Check recorded v1 evidence against a reusable local CI policy."""

from collections import defaultdict
from fractions import Fraction
from pathlib import Path

from paarlauf import av

from .report import build_report, label, number, read_input, record, require, version

EXIT_CODES = {"pass": 0, "regression": 1, "invalid": 2, "unknown": 3}
LIMITS = {
    "accepted": "max_accepted_drop",
    "defects_total": "max_defects_increase",
    "work_s": "max_work_s_increase_pct",
    "work_usd": "max_work_usd_increase_pct",
}


def policy(path):
    if path is None:
        return {"schema_version": 1, "min_repetitions": 1, "max_accepted_drop": 0}
    rules = read_input(path, "rules")
    record(rules, "rules", ("schema_version",), ("min_repetitions", *LIMITS.values()))
    version(rules)
    rules.setdefault("min_repetitions", 1)
    rules.setdefault("max_accepted_drop", 0)
    number(rules["min_repetitions"], "min_repetitions", integer=True, minimum=1)
    for name in LIMITS.values():
        if name in rules:
            number(rules[name], name, integer=not name.endswith("_pct"))
    return rules


def evidence(plan_file, attempts_file):
    plan = read_input(plan_file, "plan")
    attempts = read_input(attempts_file, "attempts")
    report = build_report(plan, attempts, "regression")
    # Prefer the same semantics as report for retries. An attempt can have a
    # closed status without a single evaluated solution for that slot.
    evaluated = {r["slot_id"] for r in attempts if r["status"] == "completed"}
    issues, hosts = set(), set()
    unknown_host = False
    actual = defaultdict(set)
    requested = defaultdict(set)
    for row in attempts:
        obs = row.get("observations", {})
        if plan["suite"] in av.SUITES:
            result = av.assess(plan, row)
            if {"exclusive", "host", "environment"}.intersection(result["failed"]):
                issues.add("host")
            host = result["host"]
            if host is None or host["exclusive"] is None:
                unknown_host = True
            if host:
                hosts.add(tuple(host[k] for k in ("os", "arch", "gpu", "environment")))
        if obs.get("error") == "invalid or missing model consistency":
            issues.add("model_conflict")
        variant = row["variant"]
        calls = obs.get("calls", [])
        if isinstance(calls, list):
            for call in calls:
                if isinstance(call, dict) and "model" in call:
                    label(call["model"], "observations.calls.model")
                    model = call["model"].lower()
                    actual[variant["cli"], variant["model"]].add(model)
                    requested[variant["cli"], model].add(variant["model"])
    if any(len(ids) > 1 for mapping in (actual, requested) for ids in mapping.values()):
        issues.add("model_conflict")
    # JSON array order has no meaning here. Dispatch order lives in position.
    identity = {
        key: sorted(items, key=lambda x: x["id"]) if key in ("variants", "slots") else items
        for key, items in plan.items()
        if key != "study_id"
    }
    return dict(
        plan=identity,
        study_id=plan["study_id"],
        issues=issues,
        models=actual,
        hosts=hosts,
        unknown_host=unknown_host,
        results={v["id"]: v for v in report["variants"]},
        complete=report["complete"],
        evaluated=len(evaluated) == len(plan["slots"]),
    )


def incompatibilities(current, prior):
    issues = current["issues"] | prior["issues"]
    if len(current["hosts"] | prior["hosts"]) > 1:
        issues.add("host")
    if current is prior:
        return issues
    if current["study_id"] == prior["study_id"]:
        issues.add("study_id")
    for field, value in current["plan"].items():
        if field == "conditions":
            for key, entry in value.items():
                if entry != prior["plan"]["conditions"][key]:
                    issues.add("conditions." + key)
        elif value != prior["plan"][field]:
            issues.add(field)
    common = current["models"].keys() & prior["models"].keys()
    if any(current["models"][k] != prior["models"][k] for k in common):
        issues.add("observed_models")
    return issues


def outcome(statuses):
    statuses = set(statuses)
    if "regression" in statuses:
        return "regression"
    return "unknown" if "unknown" in statuses else "pass"


def measurement(row, key):
    if key == "defects_total" and row["defects_samples"] != row["planned"]:
        return None
    return row[key]


def compare_variants(reference, candidate, rules):
    checks = {}
    for key, limit in LIMITS.items():
        if limit not in rules:
            continue
        before, after = measurement(reference, key), measurement(candidate, key)
        allowance = rules[limit]
        status = "unknown"
        if before is not None and after is not None:
            if key == "accepted":
                failed = before - after > allowance
            elif key == "defects_total":
                failed = after - before > allowance
            else:
                # A zero baseline permits zero. Avoid ratio division and binary
                # float errors when a candidate sits exactly on a boundary.
                failed = Fraction(str(after)) * 100 > Fraction(str(before)) * (
                    100 + Fraction(str(allowance))
                )
            status = "regression" if failed else "pass"
        checks[key] = dict(baseline=before, candidate=after, status=status)
    return dict(
        baseline_id=reference["id"],
        candidate_id=candidate["id"],
        status=outcome(v["status"] for v in checks.values()),
        checks=checks,
    )


def run(args):
    rules = policy(args.rules)
    current = evidence(args.plan, args.attempts)
    prior = evidence(*args.against) if args.against else current
    baseline = current["plan"]["baseline_id"]
    result = dict(
        schema_version=1,
        study_id=current["study_id"],
        reference_id=prior["study_id"],
        rules=rules,
        comparisons=[],
    )
    issues = incompatibilities(current, prior)
    if issues:
        return dict(result, status="invalid", reasons=sorted(issues))
    selected = [k for k in current["results"] if args.against or k != baseline]
    if args.candidate is not None:
        require(args.candidate in selected, "candidate")
        selected = [args.candidate]
    reasons = []
    if current["unknown_host"] or prior["unknown_host"]:
        reasons.append("unknown_host")
    if current["models"].keys() != prior["models"].keys():
        reasons.append("missing_observed_models")
    if current["results"][baseline]["planned"] < rules["min_repetitions"]:
        reasons.append("min_repetitions")
    if not current["complete"] or not prior["complete"]:
        reasons.append("incomplete")
    if not current["evaluated"] or not prior["evaluated"]:
        reasons.append("missing_evaluation")
    if reasons:
        return dict(result, status="unknown", reasons=reasons)
    comparisons = [
        compare_variants(
            prior["results"][key if args.against else baseline], current["results"][key], rules
        )
        for key in selected
    ]
    return dict(
        result, comparisons=comparisons, status=outcome(c["status"] for c in comparisons), reasons=[]
    )


def commands(sub):
    parser = sub.add_parser("check-regression", help="check recorded v1 attempts against local CI rules")
    parser.add_argument("plan", type=Path)
    parser.add_argument("attempts", type=Path)
    parser.add_argument(
        "--against",
        type=Path,
        nargs=2,
        metavar=("OLD_PLAN", "OLD_ATTEMPTS"),
        help="compare each variant with the same variant in an earlier matching study",
    )
    parser.add_argument("--candidate", help="restrict evaluation to one variant ID")
    parser.add_argument(
        "--rules", type=Path, help="v1 threshold policy JSON (default: no loss of acceptance)"
    )
    parser.set_defaults(run=run)
