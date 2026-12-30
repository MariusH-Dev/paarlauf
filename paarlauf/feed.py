"""Local data exchange. No URL fetches, deployment or provider operations."""

import json
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from .exchange import canonical, command, database, digest, latest
from .report import label, number, read_input, record, require, utc, version

KEY = ("url", "revision", "model", "config", "suite")


def publication(args):
    ref = read_input(args.reference, "reference")
    record(ref, "publication", ("schema_version", *KEY, "retrieved_at", "score"))
    version(ref)
    for k in KEY:
        label(ref[k], k)
    url = urlsplit(ref["url"])
    require(
        url.scheme == "https"
        and url.hostname
        and not url.username
        and not url.password
        and not url.query
        and not url.fragment,
        "url",
    )
    utc(ref, "retrieved_at")
    if ref["score"] is not None:
        number(ref["score"], "score")
    key = digest([ref[k] for k in KEY])
    with database(args.store, True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS publications (id TEXT PRIMARY KEY, content TEXT)")
        existing = db.execute("SELECT content FROM publications WHERE id=?", (key,)).fetchone()
        if existing:
            require(json.loads(existing[0])["score"] == ref["score"], "publication conflict")
        else:
            db.execute("INSERT INTO publications VALUES (?,?)", (key, canonical(ref)))
    return {"candidate_id": key, "inserted": not existing}


def differences(report):
    baseline = next(v for v in report["variants"] if v["id"] == report["baseline_id"])
    for variant in report["variants"]:
        if variant is baseline:
            continue
        result = {"candidate": variant["id"]}
        for k in ("accepted", "work_usd", "judge_usd", "work_s", "defects_total", "recall_median"):
            a, b = baseline[k], variant[k]
            if a is None or b is None or not report["complete"]:
                result[k] = None
            elif k in ("defects_total", "recall_median") and any(
                v[k.split("_")[0] + "_samples"] != v["planned"] for v in (baseline, variant)
            ):
                result[k] = None
            elif type(a) is int and type(b) is int:
                result[k] = b - a
            else:
                result[k] = float(Decimal(str(b)) - Decimal(str(a)))
        yield result


def describe(row):
    content, plan_hash, evidence_hash, usage_known = row
    report = json.loads(content)
    reason = None
    if not evidence_hash:
        reason = "unverified"
    elif not report["complete"]:
        reason = "incomplete"
    elif not usage_known:
        reason = "unknown_usage"
    elif any(v["accepted"] < v["planned"] or v["defects_total"] for v in report["variants"]):
        reason = "quality"
    return {
        "report": report,
        "plan_sha256": plan_hash,
        "attempts_sha256": evidence_hash,
        "uncertainty": "One task only. Recorded observations are not independently authenticated.",
        "tradeoffs": list(differences(report)),
        "withheld": reason,
        "next_experiment": None
        if reason
        else "Repeat the paired comparison on a reserved unseen task of this class.",
    }


def feed(args):
    with database(args.store) as db:
        candidates = []
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='publications'").fetchone():
            candidates = [
                {"candidate_id": key, "external": json.loads(data)}
                for key, data in db.execute("SELECT * FROM publications ORDER BY id")
            ]
        return {
            "schema_version": 1,
            "activation_allowed": False,
            "candidates": candidates,
            "studies": [describe(row) for row in latest(db)],
        }


def commands(sub):
    p = command(sub, "publication", "record an approved external reference", publication)
    p.add_argument("reference", type=Path)
    p.add_argument("--approve", action="store_true", required=True, help="approve this local file")
    command(sub, "feed", "export evidence and external candidates separately", feed)
