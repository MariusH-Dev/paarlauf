"""Portable collections, explicit pinned GitHub reads and local, static public exports."""

import json
import math
import os
import re
import tempfile
from html import escape
from http.client import HTTPException, HTTPSConnection
from pathlib import Path

from . import exchange, experiment, native
from .exchange import canonical, digest, validate_report
from .local import locked
from .report import build_report, label, read_float, record, require, unique_fields

COLLECTION = "paarlauf-collection-v1"
BOARD = "paarlauf-leaderboard-v1"
MAX_SIZE = 4 * 1024**2
TASK_LIMIT = 256 * 1024
FIELDS = ("id", "version", "title", "license")
TEMPLATE = ("format", "name", "source", "task", "function", "checks")
PUBLIC_SUITES = (*experiment.LIVE_SUITES, "review-v1", "demo-v1", "boundary-v1", "simulated-review-v1")


def parse(raw, limit=MAX_SIZE):
    if isinstance(raw, str):
        raw = raw.encode()
    require(isinstance(raw, bytes) and 0 < len(raw) <= limit, "JSON size")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields, parse_float=read_float)
    json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    return value


def read(path, limit=MAX_SIZE):
    require(not path.is_symlink() and path.is_file(), "regular input file")
    with path.open("rb") as f:
        return parse(f.read(limit + 1), limit)


def write_new(path, text):
    """Install a complete, private file without following or replacing an existing entry."""
    require(not path.parent.is_symlink(), "output directory")
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(text.encode())
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, path)


def match(value, pattern, field):
    require(isinstance(value, str) and re.fullmatch(pattern, value), field)


def settings(task):
    """Allow only portable fields. Run the exact same draft validator as the dashboard."""
    from .ui_live import Live

    record(task, "template", TEMPLATE, ("ram_kib", "renderer"))
    require(task["format"] == "paarlauf-template-v1", "template format")
    label(task["name"], "name")
    require(len(task["name"]) <= 120 and len(canonical(task)) <= TASK_LIMIT, "template size")
    for field in ("task", "source", "checks"):
        value = task[field]
        require(isinstance(value, str) and value.strip() and "\0" not in value, field)
    require(len(task["checks"].encode()) <= 16384, "checks")
    if "renderer" in task:
        require(task["renderer"] == native.SUITE and "ram_kib" in task, "renderer")
    config = {k: v for k, v in task.items() if k != "format"}
    config.update(
        repo=None,
        a="direct",
        b="direct",
        model="sonnet",
        codex_model="gpt-6-sol",
        effort="medium",
        codex_effort="medium",
        usd=1,
        wall_s=300 if "ram_kib" in task else 120,
    )
    Live(Path("."), []).prepare(config)
    return config


def pack(manifest, tasks):
    record(manifest, "manifest", FIELDS, ("author",))
    match(manifest["id"], r"[a-z0-9][a-z0-9-]{0,62}", "collection id")
    match(manifest["version"], r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}", "version")
    label(manifest["title"], "title")
    require(len(manifest["title"]) <= 120, "title")
    match(manifest["license"], r"[A-Za-z0-9][A-Za-z0-9._+-]{0,62}", "license")
    if "author" in manifest:
        match(manifest["author"], r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}", "author handle")
    require(isinstance(tasks, list) and 1 <= len(tasks) <= 100, "1 to 100 templates")
    names = set()
    entries = []
    for task in tasks:
        settings(task)
        name = task["name"].casefold()
        require(name not in names, "unique task names")
        names.add(name)
        entries.append(dict(template=task, sha256=digest(task)))
    body = dict(manifest, format=COLLECTION, tasks=entries)
    doc = dict(body, sha256=digest(body))
    require(len(canonical(doc)) <= MAX_SIZE, "collection size")
    return doc


def verify(doc):
    record(doc, "collection", (*FIELDS, "format", "tasks", "sha256"), ("author",))
    require(
        doc["format"] == COLLECTION and isinstance(doc["tasks"], list) and 1 <= len(doc["tasks"]) <= 100,
        "collection format",
    )
    for entry in doc["tasks"]:
        record(entry, "entry", ("template", "sha256"))
    manifest = {k: v for k, v in doc.items() if k in (*FIELDS, "author")}
    rebuilt = pack(manifest, [v["template"] for v in doc["tasks"]])
    require(rebuilt == doc, "collection or template digest")
    return doc


def summary(doc):
    return {k: (len(v) if k == "tasks" else v) for k, v in doc.items()}


def install(workspace, doc):
    """Use only checked digests to name files. A manifest is the final import receipt."""
    verify(doc)
    templates, receipts = workspace / "templates", workspace / "collections"
    for folder in (workspace, templates, receipts):
        require(not folder.is_symlink(), "workspace directory")
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    require(not (receipts / ".lock").is_symlink(), "collection lock")
    receipt = receipts / (digest([doc["id"], doc["version"]]) + ".json")
    provenance = dict(summary(doc), templates=[t["sha256"] for t in doc["tasks"]])
    with locked(receipts):
        require(not receipt.is_symlink(), "collection receipt")
        if receipt.exists():
            require(read(receipt) == provenance, "conflicting collection version")
        pending = []
        for entry in doc["tasks"]:
            path = templates / ("community-" + entry["sha256"] + ".json")
            config = settings(entry["template"])
            require(not path.is_symlink(), "template path")
            if path.exists():
                require(read(path) == config, "conflicting local template")
            else:
                pending.append((path, config))
        for path, config in pending:
            write_new(path, canonical(config))
        if not receipt.exists():
            write_new(receipt, canonical(provenance))
    return dict(summary(doc), added=len(pending))


def github_path(url):
    require(isinstance(url, str) and len(url) <= 2048, "GitHub URL")
    if url.startswith("https://github.com/"):
        parts = url.removeprefix("https://github.com/").split("/")
        require(len(parts) >= 5 and parts.pop(2) == "blob", "GitHub blob")
    else:
        require(url.startswith("https://raw.githubusercontent.com/"), "GitHub host")
        parts = url.removeprefix("https://raw.githubusercontent.com/").split("/")
    require(len(parts) >= 4 and parts[-1].endswith(".json"), "GitHub path")
    match(parts[2], r"[0-9a-f]{40}", "pinned GitHub commit")
    for part in parts:
        match(part, r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,254}", "GitHub path component")
    return "/" + "/".join(parts)


def fetch(url):
    """A fixed HTTPS endpoint. No redirects, cookies, ambient credentials or proxy settings."""
    path = github_path(url)
    connection = HTTPSConnection("raw.githubusercontent.com", timeout=10)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        require(response.status == 200, "GitHub response")
        raw = response.read(MAX_SIZE + 1)
    except (HTTPException, OSError):
        raise ValueError("GitHub download failed") from None
    finally:
        connection.close()
    return verify(parse(raw))


def collection(args):
    if args.action == "pack":
        folder = args.directory
        require(not folder.is_symlink() and folder.is_dir(), "collection directory")
        paths = sorted(p for p in folder.glob("*.json") if p.name != "manifest.json")
        require(
            1 <= len(paths) <= 100
            and all(not p.is_symlink() and p.is_file() for p in paths)
            and sum(p.stat().st_size for p in paths) <= MAX_SIZE,
            "portable task files",
        )
        doc = pack(read(folder / "manifest.json", 4096), [read(p, TASK_LIMIT) for p in paths])
    elif args.action == "fetch":
        doc = fetch(args.url)
    else:
        doc = verify(read(args.file))
    if args.action == "import":
        return install(args.workspace, doc)
    if args.action in ("pack", "fetch"):
        write_new(args.output, canonical(doc))
    return summary(doc)


def wilson(passed, n):
    z = 1.959963984540054
    p = passed / n
    center = p + z * z / (2 * n)
    radius = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)
    return [round(max(0, min(1, (center + sign * radius) / (1 + z * z / n))), 6) for sign in (-1, 1)]


def public_study(report, plan=None, attempts=None):
    """Construct an allowlist projection. Never include a free-text label from a study."""
    validate_report(report, plan)
    require(len(report["variants"]) <= 128, "variant count")
    verified = plan is not None
    if verified:
        derived = build_report(plan, attempts, report["report_id"], report.get("supersedes"))
        require(derived == report, "report does not match the journal")
        # Match the exchange store's order-independent evidence fingerprints.
        plan = dict(plan, **{k: sorted(plan[k], key=lambda v: v["id"]) for k in ("variants", "slots")})
        attempts = sorted(attempts, key=lambda a: a["attempt_id"])
    variants = []
    complete = report["complete"]
    for i, original in enumerate(report["variants"]):
        v = {field: original[field] for field in (*exchange.COUNTS, *exchange.METRICS, "by_status")}
        v["id"] = chr(65 + i) if i < 26 else "V" + str(i + 1)
        v["baseline"] = original["id"] == report["baseline_id"]
        v["provider"] = (
            original["cli"]
            if original["cli"] in ("codex", "claude-code", "ollama", "lmstudio", "pi")
            else None
        )
        v["workflow"] = (
            original["workflow"]
            if original["workflow"] in ("direct", "review", "self-check", "test-review")
            else None
        )
        v["rank"] = 1 + sum(r["accepted"] > v["accepted"] for r in report["variants"]) if complete else None
        v["acceptance_95"] = wilson(v["accepted"], v["planned"]) if complete else None
        variants.append(v)
    suite = report["suite"]
    return dict(
        task="T-" + digest([suite, report["task_id"], report["base"]])[:12],
        origin=report["origin"],
        suite=suite if suite in PUBLIC_SUITES else "S-" + digest(suite)[:12],
        report_version=report["schema_version"],
        report_sha256=digest(report),
        plan_version=plan["schema_version"] if verified else None,
        plan_sha256=digest(plan) if verified else None,
        attempts_sha256=digest(attempts) if verified else None,
        complete=complete,
        reproducible=verified and complete,
        variants=sorted(variants, key=lambda v: v["rank"] or 0),
    )


def journal(folder, selected=None):
    require(not folder.is_symlink() and folder.is_dir(), "study directory")
    plan = read(folder / "plan.json", 16 * 1024**2)
    attempts = read(folder / "attempts.json", 32 * 1024**2)
    report = read(folder / "report.json")
    if selected is not None:
        # The dashboard gives an otherwise identical snapshot a content-derived report ID.
        require(
            isinstance(report, dict) and dict(report, report_id=selected["report_id"]) == selected,
            "changed study snapshot",
        )
    return report, public_study(report, plan, attempts)


def leaderboard(reports):
    require(1 <= len(reports) <= 100, "1 to 100 reports")
    require(len({r["study_id"] for r, _ in reports}) == len(reports), "one revision per study")
    studies = sorted((item for _, item in reports), key=lambda item: item["report_sha256"])
    return dict(format=BOARD, studies=studies)


def from_sources(args):
    if args.studies:
        require(len(args.studies) <= 100, "study count")
        return leaderboard([journal(folder) for folder in args.studies])
    if args.store:
        require(not args.store.is_symlink(), "store")
        with exchange.database(args.store) as db:
            reports = []
            for row in exchange.latest(db):
                require(len(reports) < 100, "report count")
                reports.append(parse(row[0]))
    else:
        require(len(args.reports) <= 100, "report count")
        reports = [read(path) for path in args.reports]
    return leaderboard([(r, public_study(r)) for r in reports])


STYLE = """
body{margin:3rem auto;padding:0 5%;max-width:70rem;font:16px/1.5 system-ui;color:#192136}
h1,h2{line-height:1.2} section{margin:2rem 0;border-top:2px solid #404de5}
table{width:100%;border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums}
th,td{padding:.6rem;border-bottom:1px solid #dfe4ed} th:first-child{text-align:left}
thead{background:#edf1fb} div{overflow:auto} small{display:block;color:#495773;overflow-wrap:anywhere}
"""


def html(board):
    parts = [
        '<!doctype html><html lang="de"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" content="default-src \u0027none\u0027; style-src \u0027unsafe-inline\u0027">',
        "<title>Paarlauf · Ergebnisse</title><style>" + STYLE + "</style><body>",
        "<h1>Paarlauf · Ergebnisse</h1>",
        "<p>Ränge gelten je Studie nach bestandenen Versuchen. Gleiche Werte teilen sich einen Rang. "
        "Buchstaben bezeichnen Varianten nur innerhalb derselben Studie. "
        "Bei offenen Versuchen entfallen Rang und Wilson-Intervall.</p>",
    ]
    for item in board["studies"]:
        state = "vollständig" if item["complete"] else "unvollständig"
        origin = "synthetisch" if item["origin"] == "synthetic" else "lokal"
        evidence = (
            "aus Plan und Versuchen nachgerechnet" if item["reproducible"] else "Reproduktion nicht belegt"
        )
        parts.append(
            f"<section><h2>{item['task']} · {item['suite']}</h2><p>{origin} · {state} · {evidence}</p>"
        )
        headings = (
            "Variante",
            "Rang",
            "Gestartet",
            "Bestanden",
            "95 %",
            "Defekte (n)",
            "Arbeit (s)",
            "Arbeit (USD)",
            "Prüfung (USD)",
            "USD je Erfolg",
        )
        parts.append(
            "<div><table><thead><tr>" + "".join(f"<th>{h}</th>" for h in headings) + "</tr></thead><tbody>"
        )
        for v in item["variants"]:
            ci = v["acceptance_95"]
            interval = "–" if not ci else "–".join(f"{p:.1%}" for p in ci)
            defects = (
                None if v["defects_total"] is None else f"{v['defects_total']} ({v['defects_samples']})"
            )
            fields = (
                v["rank"] or "–",
                f"{v['started']}/{v['planned']}",
                f"{v['accepted']}/{v['planned']}",
                interval,
                defects,
                v["work_s"],
                v["work_usd"],
                v["judge_usd"],
                v["work_usd_per_acceptance"],
            )
            name = " · ".join(filter(None, (v["id"], v["provider"], v["workflow"])))
            name += " (Basis)" if v["baseline"] else ""
            parts.append(
                f"<tr><th>{name}</th>"
                + "".join("<td>" + ("unbekannt" if x is None else escape(str(x))) + "</td>" for x in fields)
                + "</tr>"
            )
        parts.append(
            f"</tbody></table></div><small>Bericht v1 · SHA-256 {item['report_sha256']}</small></section>"
        )
    parts.append(
        "<p>Die Nachrechnung bestätigt die Summen. Sie belegt weder Herkunft noch Übertragbarkeit.</p></body></html>"
    )
    return "\n".join(parts)


def share(args):
    report = read(args.report)
    board = leaderboard([(report, public_study(report))])
    write_new(args.output, html(board))
    return dict(report_sha256=digest(report))


def site(args):
    board = from_sources(args)
    if args.command == "verify-leaderboard":
        require(digest(read(args.board, 16 * 1024**2)) == digest(board), "leaderboard mismatch")
        return dict(verified=True, studies=len(board["studies"]))
    args.output.mkdir(mode=0o700, parents=True)
    write_new(args.output / "index.html", html(board))
    write_new(args.output / "leaderboard.json", canonical(board))
    return dict(studies=len(board["studies"]), sha256=digest(board))


def commands(sub):
    p = sub.add_parser("collection", help="prepare and inspect portable benchmark collections")
    actions = p.add_subparsers(dest="action", required=True)
    for action in ("pack", "verify", "import", "fetch"):
        cmd = actions.add_parser(action)
        if action == "fetch":
            cmd.add_argument("url")
        else:
            cmd.add_argument("directory" if action == "pack" else "file", type=Path)
        if action in ("pack", "fetch"):
            cmd.add_argument("-o", "--output", required=True, type=Path)
        if action == "import":
            cmd.add_argument("--workspace", type=Path, required=True)
        cmd.set_defaults(run=collection)
    p = sub.add_parser("share-report", help="write one data-minimized HTML file")
    p.add_argument("report", type=Path)
    p.add_argument("-o", "--output", required=True, type=Path)
    p.set_defaults(run=share)
    for cmd in ("publish-leaderboard", "verify-leaderboard"):
        p = sub.add_parser(cmd, help="write or verify static local leaderboard files")
        if cmd == "publish-leaderboard":
            p.add_argument("-o", "--output", type=Path, required=True, help="new local folder")
        else:
            p.add_argument("board", type=Path)
        source = p.add_mutually_exclusive_group(required=True)
        for flag in ("--reports", "--studies"):
            source.add_argument(flag, type=Path, nargs="+")
        source.add_argument("--store", type=Path)
        p.set_defaults(run=site)


def api(live, method, path, data):
    require(method == "POST", "method")
    if path == "/api/community/pack":
        record(data, "pack", ("manifest", "tasks"))
        tasks = data["tasks"]
        require(
            isinstance(tasks, list)
            and 1 <= len(tasks) <= 100
            and all(isinstance(s, str) for s in tasks)
            and sum(len(s.encode()) for s in tasks) <= MAX_SIZE,
            "task files",
        )
        return pack(data["manifest"], [parse(s, TASK_LIMIT) for s in tasks])
    if path == "/api/community/fetch":
        record(data, "download", ("url",))
        return fetch(data["url"])
    if path in ("/api/community/verify", "/api/community/import"):
        importing = path.endswith("/import")
        record(data, "collection", ("text", "confirm", "sha256") if importing else ("text",))
        doc = verify(parse(data["text"]))
        if importing:
            require(data["confirm"] is True and data["sha256"] == doc["sha256"], "confirmed digest")
            return install(live.workspace, doc)
        return doc
    if path == "/api/community/export":
        record(data, "export", ("reports",))
        reports = data["reports"]
        require(isinstance(reports, list) and 1 <= len(reports) <= 100, "reports")
        items = []
        for report in reports:
            item = public_study(report)
            key = report["study_id"]
            if re.fullmatch(r"(?:sim-)?[a-f0-9]{32}", key):
                folder = live.workspace / key
                if not folder.is_symlink() and (folder / "report.json").is_file():
                    report, item = journal(folder, report)
            items.append((report, item))
        board = leaderboard(items)
        return dict(board=board, html=html(board), json=canonical(board))
    raise ValueError("unknown community action")
