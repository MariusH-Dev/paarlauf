"""An explicitly selected, single-owner store. Never dereference report contents."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .report import (
    IDENTITY,
    STATUSES,
    VARIANT,
    build_report,
    label,
    number,
    read_input,
    record,
    require,
    validate_identity,
    validate_plan,
    validate_variants,
)

COUNTS = ("planned", "started", "attempts", "unresolved", "accepted", "defects_samples", "recall_samples")
METRICS = ("defects_total", "recall_median", "work_usd", "judge_usd", "work_s", "work_usd_per_acceptance")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def validate_stats(v, task):
    record(v, "summary", (*VARIANT, *COUNTS, *METRICS, "by_status"))
    for key in COUNTS:
        number(v[key], key, integer=True)
    by = v["by_status"]
    record(by, "by_status", STATUSES)
    for key in STATUSES:
        number(by[key], key, integer=True)
    require(v["planned"] and v["planned"] >= v["started"] >= v["unresolved"], "coverage")
    require(v["attempts"] == sum(by.values()) + v["unresolved"], "attempts")
    require(v["attempts"] >= v["started"] and bool(v["attempts"]) == bool(v["started"]), "started")
    require(v["accepted"] <= min(by["completed"], v["started"] - v["unresolved"]), "accepted")
    for key in METRICS:
        if v[key] is not None:
            number(v[key], key, integer=key == "defects_total")
    for metric, count in (("defects_total", "defects_samples"), ("recall_median", "recall_samples")):
        require(v[count] <= min(by["completed"], v["started"]), count)
        require(bool(v[count]) == (v[metric] is not None), metric)
    if v["recall_samples"]:
        require(task == "handoff" and v["recall_median"] <= 1, "recall_median")
    if not v["started"]:
        require(all(v[k] == 0 for k in ("work_s", "work_usd", "judge_usd")), "empty totals")
    work = v["work_usd"]
    expected = work / v["accepted"] if v["accepted"] and work is not None else None
    require(v["work_usd_per_acceptance"] == expected, "work_usd_per_acceptance")


def validate_report(data, plan=None):
    record(data, "report", (*IDENTITY, "report_id", "complete", "variants"), ("supersedes",))
    validate_identity(data)
    label(data["report_id"], "report_id")
    if "supersedes" in data:
        label(data["supersedes"], "supersedes")
        require(data["supersedes"] != data["report_id"], "supersedes")
    variants = data["variants"]
    require(isinstance(variants, list) and variants, "variants")
    for v in variants:
        validate_stats(v, data["task_class"])
        require(v["planned"] == variants[0]["planned"], "planned")
    configs = [{k: v[k] for k in VARIANT} for v in variants]
    validate_variants(dict(data, variants=configs))
    require(configs == sorted(configs, key=lambda v: v["id"]), "variant order")
    complete = all(v["planned"] == v["started"] and not v["unresolved"] for v in variants)
    require(data["complete"] is complete, "complete")
    if plan is not None:
        validate_plan(plan)
        require(all(plan[k] == data[k] for k in IDENTITY), "plan identity")
        require(configs == sorted(plan["variants"], key=lambda v: v["id"]), "plan variants")
        require(len(plan["slots"]) == variants[0]["planned"] * len(variants), "plan slots")
        for v in variants:
            require(v["attempts"] <= v["started"] * plan["budget"]["max_attempts"], "attempts")
            for key, limit in (("work_s", "wall_s"), ("work_usd", "usd")):
                if v[key] is not None and plan["budget"][limit] is not None:
                    require(v[key] <= v["started"] * plan["budget"][limit], "budget")


@contextmanager
def database(path, write=False):
    if write and not path.exists():
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    try:
        mode = "rw" if write else "ro"
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode, uri=True)) as db:
            db.execute("PRAGMA trusted_schema = OFF")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                app_id = db.execute("PRAGMA application_id").fetchone()[0]
                if write and app_id == 0:
                    require(not db.execute("SELECT 1 FROM sqlite_master").fetchone(), "empty store")
                    db.execute("PRAGMA application_id = 0x57423100")
                    db.execute("PRAGMA user_version = 1")
                else:
                    require(
                        app_id == 0x57423100 and db.execute("PRAGMA user_version").fetchone()[0] == 1,
                        "Paarlauf store version",
                    )
                if write:
                    db.execute("""CREATE TABLE IF NOT EXISTS reports (
                        id TEXT PRIMARY KEY, study TEXT NOT NULL, content TEXT NOT NULL,
                        plan_hash TEXT, evidence_hash TEXT, usage_known INTEGER)""")
                yield db
    except sqlite3.Error:
        raise ValueError("cannot access Paarlauf store") from None


def identity(report):
    return (
        {k: report[k] for k in IDENTITY},
        [({k: v[k] for k in VARIANT}, v["planned"]) for v in report["variants"]],
    )


def insert(args):
    report = read_input(args.report, "report")
    plan = read_input(args.plan, "plan") if args.plan else None
    require(not args.plan or plan is not None, "plan")
    validate_report(report, plan)
    rid, study = report["report_id"], report["study_id"]
    plan_hash = evidence = known = None
    if plan:
        plan_hash = digest(
            dict(plan, **{k: sorted(plan[k], key=lambda v: v["id"]) for k in ("variants", "slots")})
        )
    if args.attempts:
        require(plan, "--plan for --attempts")
        attempts = read_input(args.attempts, "attempts")
        expected = build_report(plan, attempts, rid, report.get("supersedes"))
        require(report == expected, "derived report")
        evidence = digest(sorted(attempts, key=lambda r: r["attempt_id"]))
        known = all(
            r[k] is not None
            for r in attempts
            for k in ("elapsed_s", "tokens", "cost_usd", "judge_cost_usd")
        )
    row = (rid, study, canonical(report), plan_hash, evidence, known)
    with database(args.store, True) as db:
        existing = db.execute("SELECT * FROM reports WHERE id=?", (rid,)).fetchone()
        if existing:
            require(
                existing[:3] == row[:3]
                and (not plan_hash or existing[3] == plan_hash)
                and (not evidence or existing[4] == evidence),
                "report_id conflict",
            )
            return {"report_id": rid, "inserted": False}
        prior = db.execute(
            "SELECT id,content,plan_hash FROM reports WHERE study=? ORDER BY rowid DESC LIMIT 1", (study,)
        ).fetchone()
        require(report.get("supersedes") == (prior[0] if prior else None), "supersedes")
        if prior:
            require(identity(json.loads(prior[1])) == identity(report), "study identity")
            require(not prior[2] or prior[2] == plan_hash, "study plan")
        db.execute("INSERT INTO reports VALUES (?,?,?,?,?,?)", row)
    return {"report_id": rid, "inserted": True}


def latest(db):
    yield from db.execute("""SELECT content,plan_hash,evidence_hash,usage_known FROM reports
        WHERE rowid IN (SELECT MAX(rowid) FROM reports GROUP BY study) ORDER BY study""")


def export(args):
    with database(args.store) as db:
        if args.command == "show":
            row = db.execute("SELECT content FROM reports WHERE id=?", (args.report_id,)).fetchone()
            require(row, "report_id")
            return json.loads(row[0])
        return [json.loads(row[0]) for row in latest(db)]


def command(sub, name, help_text, run):
    parser = sub.add_parser(name, help=help_text)
    parser.add_argument("--store", required=True, type=Path, help="private SQLite file")
    parser.set_defaults(run=run)
    return parser


def commands(sub):
    p = command(sub, "import", "add an immutable report revision", insert)
    p.add_argument("report", type=Path)
    p.add_argument("--plan", type=Path)
    p.add_argument("--attempts", type=Path, help="recompute totals using --plan")
    command(sub, "list", "export the latest reports, one per study", export)
    command(sub, "show", "export one report revision", export).add_argument("report_id")
