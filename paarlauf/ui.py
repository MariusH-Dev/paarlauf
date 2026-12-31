"""Private loopback UI. Serve a fixed asset list and scoped study snapshots."""

import json
import re
import secrets
import sys
import uuid
import webbrowser
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from . import (
    agent_replay,
    artifacts,
    community,
    hardware,
    metal,
    native,
    nights,
    program,
    quality,
    ram,
    setup,
    workcopy,
)
from .exchange import database, digest, latest, validate_report
from .experiment import LIVE_SUITES
from .local import persist, schedule
from .report import (
    MEASUREMENTS,
    build_report,
    number,
    read_float,
    record,
    require,
    unique_fields,
    validate_plan,
    validate_variant,
)
from .simulation import SECONDS, SUITE, TASKS, simulate
from .study import append, read
from .ui_live import Live

TOOLS = {
    "community": community,
    "hardware": hardware,
    "nights": nights,
    "agent-replay": agent_replay,
    "setup": setup,
}
ASSETS = {
    "/metal.js": ("metal.js", "text/javascript"),
    "/metal.css": ("metal.css", "text/css"),
    "/community.js": ("community.js", "text/javascript"),
    "/community.css": ("community.css", "text/css"),
    "/hardware.js": ("hardware.js", "text/javascript"),
    "/hardware.css": ("hardware.css", "text/css"),
    "/nights.js": ("nights.js", "text/javascript"),
    "/nights.css": ("nights.css", "text/css"),
    "/agent_replay.js": ("agent_replay.js", "text/javascript"),
    "/agent_replay.css": ("agent_replay.css", "text/css"),
    "/creation.css": ("creation.css", "text/css"),
    "/drafts.js": ("drafts.js", "text/javascript"),
    "/creation.js": ("creation.js", "text/javascript"),
    "/shell.css": ("shell.css", "text/css"),
    "/shell.js": ("shell.js", "text/javascript"),
    "/library.css": ("library.css", "text/css"),
    "/runs.css": ("runs.css", "text/css"),
    "/runs.js": ("runs.js", "text/javascript"),
    "/evidence.css": ("evidence.css", "text/css"),
    "/evidence.js": ("evidence.js", "text/javascript"),
    "/tools.js": ("tools.js", "text/javascript"),
    "/tools.css": ("tools.css", "text/css"),
    "/setup.js": ("setup.js", "text/javascript"),
    "/": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/arena.css": ("arena.css", "text/css"),
    "/arena.js": ("arena.js", "text/javascript"),
    "/series.css": ("series.css", "text/css"),
    "/series.js": ("series.js", "text/javascript"),
    "/leaderboard.css": ("leaderboard.css", "text/css"),
    "/leaderboard.js": ("leaderboard.js", "text/javascript"),
    "/diff.js": ("diff.js", "text/javascript"),
    "/explorer.js": ("explorer.js", "text/javascript"),
    "/playback.js": ("playback.js", "text/javascript"),
    "/library.js": ("library.js", "text/javascript"),
    "/program.js": ("program.js", "text/javascript"),
    "/live.js": ("live.js", "text/javascript"),
    "/app.js": ("app.js", "text/javascript"),
}


def inference(calls, provider):
    """Whitelist timing fields. Imported observations need not be well-formed."""
    result = []
    for call in calls:
        timing = call.get("timing") if isinstance(call, dict) else None
        if not isinstance(timing, dict) or provider not in ("lmstudio", "ollama"):
            timing = {}
        fields = {}
        for key in ("load_s", "ttft_s", "tokens_s", "overall_tokens_s"):
            value = timing.get(key)
            fields[key] = value if type(value) in (float, int) and 0 <= value < 1e20 else None
        result.append(fields)
    return result


def snapshot(plan, attempts):
    report = build_report(plan, attempts, digest([plan, attempts]))
    safe = [
        {
            key: row[key]
            for key in (
                "slot_id",
                "attempt_no",
                "accepted",
                "status",
                "started_at",
                "ended_at",
                *MEASUREMENTS,
            )
        }
        for row in attempts
    ]
    if plan["suite"] in LIVE_SUITES:
        for row, view in zip(attempts, safe, strict=True):
            obs = row.get("observations", {})
            if assessment := quality.summary(obs.get("quality")):
                view["quality"] = assessment
            checks, calls = obs.get("checks"), obs.get("calls")
            if type(checks) is not int or not 1 <= checks <= 16 or not isinstance(calls, list):
                continue
            stages = [
                c["stage"]
                for c in calls
                if isinstance(c, dict) and c.get("stage") in ("implement", "review", "repair")
            ]
            reproduced = obs.get("reproduced")
            view["evaluation"] = dict(
                stages=stages, checks=checks, reproduced=reproduced if type(reproduced) is bool else None
            )
            if plan["suite"] == agent_replay.SUITE and (project := workcopy.summary(obs, checks)):
                view["evaluation"]["project"] = project
            if obs.get("provider") in ("claude-code", "codex", "pi", "lmstudio", "ollama"):
                view["evaluation"]["provider"] = obs["provider"]
                view["evaluation"]["inference"] = inference(calls, obs["provider"])
            if type(obs.get("judge_s")) in (float, int) and 0 <= obs["judge_s"] < 1e20:
                view["evaluation"]["judge_s"] = obs["judge_s"]
            models = [
                c["model"]
                for c in calls
                if isinstance(c, dict)
                and isinstance(c.get("model"), str)
                and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./:@+-]{0,255}", c["model"])
            ]
            if plan["suite"] == program.SUITE and row["status"] == "completed":
                if result := program.summary(obs.get("program"), checks):
                    view["evaluation"]["program"] = result
            evidence = obs.get("ram")
            if plan["suite"] in (ram.SUITE, native.SUITE, metal.SUITE) and isinstance(evidence, dict):
                view["evaluation"]["ram"] = {
                    "capture": isinstance(evidence.get("sha256"), str),
                    "seconds": obs.get("judge_s") if type(obs.get("judge_s")) in (float, int) else None,
                    **{
                        k: evidence.get(k)
                        for k in (
                            "bytes",
                            "limit",
                            "build_ns",
                            "render_ns",
                            "min_ns",
                            "max_ns",
                            "binary_bytes",
                            "cpu_us",
                            "peak_rss_kib",
                        )
                        if type(evidence.get(k)) is int
                    },
                    **{k: evidence.get(k) for k in ("movement", "sound") if type(evidence.get(k)) is bool},
                }
                if plan["suite"] == metal.SUITE:
                    gpu = view["evaluation"]["ram"]
                    gpu["language"] = "metal"
                    for key in ("gpu_ns", "buffer_bytes", "error_line"):
                        if type(evidence.get(key)) is int and 0 < evidence[key] <= 10**12:
                            gpu[key] = evidence[key]
                    device = evidence.get("device")
                    if isinstance(device, str) and re.fullmatch(r"Apple [A-Za-z0-9 .()-]{1,120}", device):
                        gpu["device"] = device
                    if evidence.get("status") == "formula":
                        gpu["failure"] = "formula"
                elif evidence.get("language") in tuple(native.LANGUAGES):
                    view["evaluation"]["ram"]["language"] = evidence["language"]
                if evidence.get("status") in native.FAILURES:
                    view["evaluation"]["ram"]["failure"] = evidence["status"]
            if models:
                view["evaluation"]["models"] = list(dict.fromkeys(models))
            if obs.get("error") == "invalid or missing model consistency":
                view["evaluation"]["model_conflict"] = True
    return {"plan": plan, "report": report, "attempts": safe}


def example():
    variants = [
        dict(id=key, model="Demo", config="Standard", workflow=name, cli="Demo")
        for key, name in (("A", "Ohne Review"), ("B", "Mit Review"))
    ]
    conditions = {name: digest(name) for name in ("prompt", "fixtures", "rubric", "hidden_checks")}
    conditions.update(environment="Demo", seed=42, tools="Demo", accounting="Demo")
    plan = dict(
        schema_version=1,
        study_id="demo-review",
        origin="synthetic",
        suite="demo-v1",
        task_class="Feature",
        task_id="Rabattfunktion im Warenkorb",
        base="shop-v1",
        baseline_id="A",
        factor="workflow",
        conditions=conditions,
        variants=variants,
        slots=schedule(10, 42),
        budget=dict(wall_s=600, usd=10, tokens=20000, max_attempts=1),
    )
    # Synthetic values in cents, seconds and remaining defects for each pair.
    samples = {
        "A": (
            [350, 470, 390, 510, 420, 325, 455, 390, 480, 410],
            [150, 210, 170, 230, 160, 140, 190, 160, 220, 170],
            [1, 3, 0, 1, 2, 1, 0, 1, 4, 1],
        ),
        "B": (
            [440, 565, 475, 590, 490, 455, 525, 460, 615, 485],
            [210, 260, 230, 285, 250, 195, 270, 225, 300, 225],
            [0, 1, 0, 0, 1, 0, 0, 0, 3, 0],
        ),
    }
    start = datetime(2026, 12, 1, 9, tzinfo=UTC)
    rows = []
    for slot in plan["slots"]:
        key, index = slot["variant_id"], slot["repetition"] - 1
        price, seconds, defects = (series[index] for series in samples[key])
        end = start + timedelta(seconds=seconds)
        rows.append(
            dict(
                schema_version=1,
                study_id=plan["study_id"],
                slot_id=slot["id"],
                attempt_id=slot["id"],
                attempt_no=1,
                status="completed",
                accepted=defects < 2,
                defects=defects,
                recall=None,
                elapsed_s=seconds,
                tokens=price * 20,
                cost_usd=price / 100,
                judge_cost_usd=0.1,
                started_at=start.isoformat(),
                ended_at=end.isoformat(),
                conditions=conditions,
                variant=variants[int(key == "B")],
            )
        )
        start = end
    # One illustrative boundary case, never included in the exported report.
    examples = {}
    for slot in plan["slots"]:
        if slot["repetition"] == 2:
            passed = slot["variant_id"] == "B"
            operator = ">=" if passed else ">"
            code = f"function discount(total) {{\n  return total {operator} 100 ? 10 : 0\n}}"
            examples[slot["id"]] = dict(
                attempt_no=1,
                files={"solution.js": code},
                check="Exakt 100 € · erwartet 10 € · erhalten " + ("10 €" if passed else "0 €"),
            )
    return dict(snapshot(plan, rows), source="demo", demoEvidence=examples)


def parse(text):
    return json.loads(text, object_pairs_hook=unique_fields, parse_float=read_float)


def open_files(files):
    require(
        isinstance(files, list) and 1 <= len(files) <= 2 and all(isinstance(s, str) for s in files),
        "JSON files",
    )
    docs = [parse(s) for s in files]
    if len(docs) == 2:
        if isinstance(docs[0], list):
            docs.reverse()
        return snapshot(*docs)
    data = docs[0]
    if isinstance(data, dict) and "runs" in data and "schema_version" not in data:
        from .completed import compare

        return {"legacy": compare(data)}
    validate_report(data)
    return {"report": data}


def simulated(plan, rows, saved):
    case = next((key for key, title in TASKS.items() if plan["task_id"] == title), None)
    require(case and plan["suite"] == SUITE and plan["origin"] == "synthetic", "simulation")
    steps = {}
    for row in rows:
        names = row.get("observations", {}).get("steps")
        require(
            isinstance(names, list) and all(isinstance(s, str) and s in SECONDS for s in names),
            "simulation steps",
        )
        steps[row["slot_id"]] = names
    return dict(
        snapshot(plan, rows), source="simulation", simulation=dict(case=case, steps=steps, saved=saved)
    )


def local_snapshot(folder, plan, rows, source, index=0):
    item = dict(snapshot(plan, rows), source=source)
    if plan["origin"] == "local" and plan["suite"] == agent_replay.SUITE:
        item["studyIndex"] = index
        for row, view in zip(rows, item["attempts"], strict=True):
            if isinstance(row.get("observations", {}).get("patch_sha256"), str):
                view["patch"] = True
    inventory = artifacts.available(folder, plan, rows)
    files = {slot: names[0] for slot, names in inventory.items()}
    if files:
        captures = [slot for slot, names in inventory.items() if "capture.bin" in names]
        if captures:
            item["captureSlots"] = captures
        item.update(
            artifacts=files,
            studyIndex=index,
            finder=sys.platform == "darwin",
            artifactFiles={
                slot: [f for f in names if f in artifacts.TEXT_FILES] for slot, names in inventory.items()
            },
            sourceSlots=[slot for slot, name in files.items() if name in artifacts.SOURCES],
        )
    return item


def owned(folder):
    require(
        not folder.is_symlink()
        and folder.is_dir()
        and all(not (folder / f).is_symlink() for f in ("plan.json", "attempts.json", ".lock")),
        "study folder",
    )
    plan, rows, _ = read(folder)
    require(plan["study_id"] == folder.name, "study")
    if folder.name.startswith("sim-"):
        return simulated(plan, rows, (folder / "report.json").is_file())
    require(plan["origin"] == "local", "study")
    if plan["suite"] in LIVE_SUITES:
        return local_snapshot(folder, plan, rows, "live")
    return dict(snapshot(plan, rows), editable=folder.name, source="workspace")


def create(root, data):
    require(
        isinstance(data, dict) and data.get("origin") == "local" and data.get("suite") == "review-v1",
        "study",
    )
    pairs = data.pop("pairs", None)
    number(pairs, "pairs", integer=True, minimum=1)
    require(
        pairs <= 1000 and isinstance(data.get("variants"), list) and len(data["variants"]) == 2, "variants"
    )
    for v in data["variants"]:
        validate_variant(v)
    require(
        [v["id"] for v in data["variants"]] == ["A", "B"]
        and data.get("factor") == "workflow"
        and data.get("baseline_id") == "A"
        and data["variants"][0]["workflow"] != data["variants"][1]["workflow"]
        and isinstance(data.get("conditions"), dict),
        "plan",
    )
    seed = data["conditions"].get("seed")
    number(seed, "seed", integer=True)
    data.update(study_id=uuid.uuid4().hex, slots=schedule(pairs, seed))
    validate_plan(data)
    directory = root / data["study_id"]
    directory.mkdir(mode=0o700, parents=True)
    persist(directory / "attempts.json", [])
    persist(directory / "plan.json", data)
    return owned(directory)


def add_attempt(root, data):
    record(data, "entry", ("id", "revision", "slot", "outcome", "started_at", "ended_at", *MEASUREMENTS))
    key = data.pop("id")
    require(isinstance(key, str) and re.fullmatch("[a-f0-9]{32}", key), "study")
    require(isinstance(data["slot"], str), "slot")
    require(data["outcome"] in ("pass", "reject", "failed", "timeout", "cancelled"), "outcome")
    revision = data.pop("revision")
    directory = root / key
    owned(directory)

    def check(plan, rows):
        require(plan["study_id"] == key and digest([plan, rows]) == revision, "revision")

    append(
        SimpleNamespace(directory=directory, judgment=None, observations=None, **data), check_revision=check
    )
    return owned(directory)


def studies(args):
    entries = []
    for index, folder in enumerate(args.study, 1):
        plan, attempts, _ = read(folder)
        entries.append(local_snapshot(folder, plan, attempts, f"CLI {index}", index))
    if args.workspace.exists():
        folders = [
            p
            for p in args.workspace.iterdir()
            if re.fullmatch("(?:sim-)?[a-f0-9]{32}", p.name)
            and not p.is_symlink()
            and (p / "plan.json").is_file()
        ]
        entries.extend(owned(p) for p in sorted(folders, key=lambda p: p.stat().st_mtime, reverse=True))
    if args.store:
        with database(args.store) as db:
            for row in latest(db):
                report = parse(row[0])
                validate_report(report)
                entries.append(dict(report=report, source="store"))
    return entries + [example()]


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def reply(self, status, payload, mime="application/json"):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime if mime.startswith("image/") else mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; "
            "style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(payload)

    def authorized(self):
        origin = self.headers.get("Origin")
        return (
            self.headers.get("Host") == self.server.host
            and (origin == "http://" + self.server.host or (origin is None and self.command == "GET"))
            and secrets.compare_digest(
                self.headers.get("Authorization", "").encode(), ("Bearer " + self.server.token).encode()
            )
        )

    def tool(self, data):
        name = self.path.split("/")[2]
        try:
            result = TOOLS[name].api(self.server.live, self.command, self.path, data)
        except (ValueError, RecursionError, OverflowError, OSError, TypeError, KeyError):
            return self.reply(
                400, {"error": "Anfrage abgelehnt. Prüfe Eingaben, Berechtigungen und laufende Aufträge."}
            )
        return self.reply(200, result)

    def is_tool(self):
        parts = self.path.split("/")
        return len(parts) == 4 and parts[1] == "api" and parts[2] in TOOLS

    def do_GET(self):
        if self.path in ASSETS:
            name, mime = ASSETS[self.path]
            return self.reply(200, (Path(__file__).parent / "web" / name).read_bytes(), mime)
        if not self.authorized():
            return self.reply(403, {})
        if self.is_tool():
            return self.tool({})
        if self.path == "/api/live":
            return self.reply(200, self.server.live.status())
        if self.path == "/api/studies":
            try:
                return self.reply(200, studies(self.server.args))
            except (OSError, ValueError, RecursionError, OverflowError):
                return self.reply(400, {"error": "Studie oder Datenbank nicht lesbar."})
        return self.reply(404, {})

    def do_POST(self):
        if not self.authorized():
            return self.reply(403, {})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            live = self.path.startswith("/api/live/")
            limit = 128 * 1024 if live else 16 * 1024 * 1024
            if self.path == "/api/live/series-preview":
                limit = 2 * 1024**2
            require(
                self.headers.get_content_type() == "application/json" and 0 < length <= limit, "request"
            )
            data = parse(self.rfile.read(length).decode("utf-8"))
            if self.is_tool():
                require(isinstance(data, dict), "tool request")
                return self.tool(data)
            if self.path == "/api/live/evidence":
                args = self.server.args
                result = artifacts.evidence(args.workspace, args.study, data)
                if isinstance(result, bytes):
                    return self.reply(200, result, "application/octet-stream")
                return self.reply(200, result)
            if self.path in ("/api/live/source", "/api/live/file"):
                args = self.server.args
                return self.reply(
                    200,
                    artifacts.source(args.workspace, args.study, data, named=self.path == "/api/live/file"),
                )
            if self.path == "/api/live/reveal":
                args = self.server.args
                return self.reply(200, artifacts.reveal(args.workspace, args.study, data))
            if self.path == "/api/live/capture":
                return self.reply(200, self.server.live.capture(data), "application/octet-stream")
            if live:
                return self.reply(200, self.server.live.request(self.path.removeprefix("/api/live/"), data))
            if self.path == "/api/open":
                return self.reply(200, open_files(data))
            if self.path == "/api/create":
                return self.reply(200, create(self.server.args.workspace, data))
            if self.path == "/api/simulate":
                plan, rows, _ = simulate(self.server.args.workspace, data)
                return self.reply(200, simulated(plan, rows, True))
            if self.path == "/api/record":
                return self.reply(200, add_attempt(self.server.args.workspace, data))
            return self.reply(404, {})
        except (ValueError, RecursionError, OverflowError, OSError):
            messages = {
                "/api/live/series-preview": "Vorschau nicht möglich. Prüfe Varianten, Aufgaben, Workflow und Gesamtbudget.",
                "/api/live/series-start": "Start nicht möglich. Prüfe laufende Aufträge und öffne die Vorschau erneut.",
                "/api/live/series-resume": "Keine offenen Aufgaben oder geänderte Konfiguration. Erstelle eine neue Serie.",
                "/api/live/evidence": "Kein eindeutiges Artefakt für diesen Versuch",
                "/api/live/source": "Quelltext fehlt, ist größer als 2 MiB oder kann nicht gelesen werden.",
                "/api/live/file": "Datei fehlt, ist größer als 2 MiB oder kann nicht als Text gelesen werden.",
                "/api/live/reveal": "Datei fehlt oder der Finder konnte sie nicht anzeigen.",
                "/api/live/save": "Speichern fehlgeschlagen. Prüfe Startcode, Einstellungen und Tests.",
                "/api/live/files": "Kein lesbarer Git-Stand. Prüfe Repository und HEAD.",
                "/api/live/program-preview": "Vorschau nicht möglich. Prüfe Programm, Varianten und Testdaten. Warte gegebenenfalls auf den laufenden Auftrag.",
                "/api/live/preview": "Vorschau fehlgeschlagen. Prüfe Datei, Funktion und Testdaten.",
                "/api/live/start": "Start nicht möglich. Prüfe laufende Aufträge und öffne die Vorschau erneut.",
                "/api/live/cancel": "Der Lauf ist bereits beendet oder wurde gestoppt.",
            }
            return self.reply(
                400, {"error": messages.get(self.path, "Bitte Format, Felder und Messwerte prüfen.")}
            )


def serve(args):
    require(0 <= args.port <= 65535, "port")
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.host = f"127.0.0.1:{server.server_port}"
        server.token = secrets.token_urlsafe(32)
        server.args = args
        server.live = Live(args.workspace, args.repo, args.library)
        nights.watch(server.live)
        url = f"http://{server.host}/#{server.token}"
        print(url, flush=True)
        if not args.no_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            nights.stop(server.live)
            server.live.close()


def commands(sub):
    p = sub.add_parser("ui", help="open the local experiment dashboard")
    p.add_argument("--port", type=int, default=8765, help="use 0 for an available port")
    p.add_argument("--no-open", action="store_true", help="only print the private URL")
    p.add_argument("--workspace", type=Path, default=Path("runs/ui"))
    p.add_argument("--library", action="store_true", help="allow live template runs without a Git checkout")
    p.add_argument(
        "--repo",
        type=Path,
        action="append",
        default=[],
        help="allow a trusted local Git repository for live agent and template runs (repeatable)",
    )
    p.add_argument("--study", type=Path, action="append", default=[], help="watch a CLI study")
    p.add_argument("--store", type=Path, help="read the latest reports from a local store")
