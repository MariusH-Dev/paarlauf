"""Comparison of complete, balanced runs without per-attempt journals."""

import math
from collections import defaultdict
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
