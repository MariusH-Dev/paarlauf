"""Approved, one-shot series windows. No second dispatcher or separate study format."""

import copy
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError

from . import experiment, series, terminal
from .exchange import digest
from .local import locked, persist
from .report import label, number, read_input, record, require, utc
from .ui_live import Live

LIMITS = ("total_tokens", "total_usd", "max_unpriced", "max_retries")
WINDOW = ("start", "end", "weekdays", "notify")
CONFIG = ("name", "seed", "repeats", "wall_s", "tokens", "usd")
ERRORS = (ValueError, KeyError, TypeError, RecursionError, OverflowError, OSError)
FINISHED = ("cancelled", "done", "failed", "expired", "invalid")


def now_utc():
    return datetime.now(UTC)


def validate_profile(name, contender):
    label(name, "profile")
    require(len(name) <= 64, "profile name")
    # Use the same validation as the series editor, including local model and Pi IDs.
    require(isinstance(contender, dict), "contender")
    other = "self-check" if contender.get("workflow") == "direct" else "direct"
    experiment.comparison(SimpleNamespace(contenders=[contender, dict(contender, workflow=other)]))


def window(spec, now):
    start, end = (utc(spec, field) for field in ("start", "end"))
    days = spec["weekdays"]
    require(
        start < end
        and isinstance(days, list)
        and 1 <= len(days) <= 7
        and all(type(day) is int and 1 <= day <= 7 for day in days)
        and len(set(days)) == len(days),
        "schedule",
    )
    if now >= end:
        return "expired"
    if now < start or now.isoweekday() not in days:
        return "waiting"
    return "due"


def reserve(spec):
    """Reserve every slot up front. Never turn unpriced work into zero USD."""
    doc = spec["series"]
    config = doc["config"]
    series.validate_journal(doc, doc["id"])
    require(
        doc.get("night")
        and doc["state"] == "paused"
        and all(row["state"] == "pending" for row in doc["queue"]),
        "fresh series",
    )
    require(not any("code_review" in t for t in config["tasks"]), "unmetered source grading")
    number(config["wall_s"], "scheduled wall time", integer=True, minimum=1)
    require(config["wall_s"] <= 300, "scheduled wall time")
    number(config["tokens"], "tokens", integer=True, minimum=1)
    number(config["usd"], "usd")
    require(config["usd"] > 0 and config["total_usd"] is None, "USD allowance")
    for field in LIMITS:
        number(spec[field], field, integer=field != "total_usd")
    require(spec["max_retries"] <= 3 and type(spec["notify"]) is bool, "retry or notification")
    estimate = series.estimate(config, doc["queue"])
    priced = len(doc["queue"]) * sum(v["cli"] == "claude-code" for v in config["contenders"])
    unpriced = estimate["runs"] - priced
    tokens = estimate["runs"] * config["tokens"]
    require(
        tokens <= spec["total_tokens"]
        and unpriced <= spec["max_unpriced"]
        and priced * Decimal(str(config["usd"])) <= Decimal(str(spec["total_usd"])),
        "night budget",
    )
    return dict(**estimate, tokens=tokens, unpriced_runs=unpriced)


def transient(exc):
    # Only failures *before* dispatch are eligible. No matching on provider output.
    return (
        isinstance(exc, TimeoutError)
        or isinstance(exc, HTTPError)
        and 500 <= exc.code < 600
        or isinstance(exc, ValueError)
        and str(exc)
        in (
            "invalid or missing Docker CLI",
            "Docker command failed; check the local daemon and pinned image",
            "local server unavailable",
        )
    )


def backoff(attempt, control):
    deadline = time.monotonic() + 2**attempt
    while time.monotonic() < deadline:
        control()
        time.sleep(0.2)


class Guard:
    def __init__(self, queue, entry):
        self.queue = queue
        self.entry = entry
        self.spec = entry["spec"]
        self.cancel = queue.path("cancelled", self.spec["series"]["id"])

    def cancelled(self):
        stop = getattr(self.queue.live, "night_stop", None)
        return (
            self.cancel.is_symlink()
            or self.cancel.exists()
            or (stop and stop.is_set())
            or window(self.spec, self.queue.now()) != "due"
        )

    def dispatch(self, args, plan, prompt, checks, control):
        args.total_usd = self.spec["total_usd"]
        args.reserve_tokens = True
        while True:
            control()
            try:
                # The preflight annotates the plan with observed versions and platform.
                return experiment.dispatch(args, copy.deepcopy(plan), prompt, checks, control)
            except (ValueError, OSError) as exc:
                control()
                if (
                    args.directory.exists()
                    or args.directory.is_symlink()
                    or not transient(exc)
                    or self.entry["retries"] >= self.spec["max_retries"]
                ):
                    raise
                self.entry["retries"] += 1
                self.queue.save(self.entry)
                terminal.emit(
                    "PL", "Infrastruktur vor dem Start nicht verfügbar. Erneute Prüfung nach Wartezeit."
                )
                backoff(self.entry["retries"], control)


def notification(state):
    if sys.platform != "darwin":
        return False
    # Fixed local text only. Never interpolate a title, task, path or command.
    text = "Benchmark-Nacht abgeschlossen" if state == "done" else "Benchmark-Nacht gestoppt"
    try:
        subprocess.run(
            ["/usr/bin/osascript", "-e", f'display notification "{text}" with title "Paarlauf"'],
            check=True,
            timeout=5,
            capture_output=True,
        )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def totals(workspace, doc):
    tokens = accepted = unpriced = 0
    usd = Decimal(0)
    unknown_tokens = unknown_cost = False
    for row in doc["queue"]:
        folder = workspace / series.identifier(row["id"])
        if not folder.exists() and not folder.is_symlink():
            if row["state"] != "pending":
                unknown_tokens = unknown_cost = True
            continue
        try:
            _, attempts = series.evidence(folder)
            for attempt in attempts:
                accepted += int(attempt["accepted"] is True)
                unknown_tokens |= attempt["tokens"] is None
                tokens += attempt["tokens"] or 0
                if attempt["observations"]["provider"] == "claude-code":
                    unknown_cost |= attempt["cost_usd"] is None
                    usd += Decimal(str(attempt["cost_usd"] or 0))
                else:
                    unpriced += 1
        except ERRORS:
            unknown_tokens = unknown_cost = True
    return dict(
        tokens=None if unknown_tokens else tokens,
        accepted=accepted,
        priced_usd=None if unknown_cost else float(usd),
        unpriced_runs=unpriced,
        work_usd=None if unknown_cost or unpriced else float(usd),
    )


class Queue:
    def __init__(self, live, *, now=now_utc):
        self.live, self.now = live, now
        self.root = live.workspace / "nights"

    def path(self, folder, key):
        directory = self.root / folder
        path = directory / (series.identifier(key) + ".json")
        require(not any(p.is_symlink() for p in (self.root, directory, path)), "night path")
        return path

    @contextmanager
    def writing(self):
        # Serialize only short state changes. A different lock covers the full queue drain.
        import fcntl

        require(not self.root.is_symlink(), "night folder")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        for name in ("entries", "summaries", "cancelled"):
            directory = self.root / name
            require(not directory.is_symlink(), "night folder")
            directory.mkdir(mode=0o700, exist_ok=True)
        mutex = self.root / ".lock"
        require(not mutex.is_symlink(), "night lock")
        with mutex.open("a") as out:
            fcntl.flock(out, fcntl.LOCK_EX)
            yield

    def profiles(self):
        path = self.root / "profiles.json"
        require(not self.root.is_symlink() and not path.is_symlink(), "profile folder")
        if not path.exists():
            return {}
        require(path.is_file() and path.stat().st_size <= 1024**2, "profiles")
        profiles = read_input(path, "profiles")
        require(isinstance(profiles, dict), "profiles")
        for name, contender in profiles.items():
            validate_profile(name, contender)
        return profiles

    def profile(self, name, contender):
        validate_profile(name, contender)
        with self.writing():
            profiles = self.profiles()
            profiles[name] = contender
            require(len(profiles) <= 256, "profile count")
            persist(self.root / "profiles.json", profiles)
        return dict(profiles=profiles)

    def tasks(self):
        library = self.live.library()
        result = {e["id"]: e["settings"] for e in library["builtins"] if "id" in e}
        for task in library["saved"]:
            if "code_review" not in task and "program" not in task:
                result["saved-" + digest(task)] = task
        return result

    def read(self, key):
        path = self.path("entries", key)
        require(path.is_file() and path.stat().st_size <= 16 * 1024**2, "night entry")
        entry = read_input(path, "night")
        record(entry, "night", ("version", "spec", "state", "approval", "retries", "resume"))
        require(entry["version"] == 1 and entry["spec"]["series"]["id"] == key, "night identity")
        number(entry["retries"], "retries", integer=True)
        return entry

    def save(self, entry):
        persist(self.path("entries", entry["spec"]["series"]["id"]), entry)

    def plan(self, data):
        record(data, "night", (*CONFIG, *WINDOW, *LIMITS, "profiles", "tasks"))
        profiles, tasks = self.profiles(), self.tasks()
        for field, pool in (("profiles", profiles), ("tasks", tasks)):
            values = data[field]
            require(
                isinstance(values, list)
                and all(isinstance(v, str) and v in pool for v in values)
                and len(values) == len(set(values)),
                field,
            )
        config = dict(
            {k: data[k] for k in CONFIG},
            contenders=[profiles[k] for k in data["profiles"]],
            tasks=[tasks[k] for k in data["tasks"]],
            total_usd=None,
        )
        _, signature = series.prepare(self.live, config)
        key = uuid.uuid4().hex
        doc = dict(
            id=key,
            config=config,
            signature=signature,
            version=1,
            night=True,
            queue=series.make_queue(config),
            created=self.now().isoformat(),
            state="paused",
        )
        spec = dict({k: data[k] for k in (*WINDOW, *LIMITS)}, series=doc)
        window(spec, self.now())
        reserve(spec)
        with self.writing():
            require(not self.path("entries", key).exists(), "new night")
            self.save(dict(version=1, spec=spec, state="draft", approval=None, retries=0, resume=None))
        return self.preview(key)

    def preview(self, key, *, detail=True):
        entry = self.read(key)
        spec = entry["spec"]
        doc = spec["series"]
        result = dict(
            id=key,
            name=doc["config"]["name"],
            state=entry["state"],
            retries=entry["retries"],
            start=spec["start"],
            end=spec["end"],
            created=doc["created"],
        )
        if detail:
            result.update(
                config=doc["config"],
                queue=doc["queue"],
                fingerprint=digest([spec, entry["resume"]]),
                reservation=reserve(spec),
                **{k: spec[k] for k in (*LIMITS, "weekdays", "notify")},
            )
        path = self.path("summaries", key)
        if path.is_file() and path.stat().st_size < 4096 and entry["state"] not in ("approved", "running"):
            result["summary"] = read_input(path, "summary")
        if self.path("cancelled", key).exists() and result["state"] == "running":
            result["state"] = "stopping"
        return result

    def entries(self):
        directory = self.root / "entries"
        require(not self.root.is_symlink() and not directory.is_symlink(), "night folder")
        items = []
        for path in directory.glob("*.json"):
            try:
                items.append(self.preview(path.stem, detail=False))
            except ERRORS:
                continue
        return sorted(items, key=lambda x: (x["start"], x["created"], x["id"]))

    def approve(self, key, fingerprint):
        require(self.live.enabled, "live access")
        with self.writing():
            entry = self.read(key)
            spec = entry["spec"]
            require(
                entry["state"] in ("draft", "paused") and fingerprint == digest([spec, entry["resume"]]),
                "night confirmation",
            )
            require(window(spec, self.now()) != "expired", "expired window")
            reserve(spec)
            entry.update(state="approved", approval=fingerprint)
            self.save(entry)
        return self.preview(key, detail=False)

    def cancel(self, key):
        with self.writing():
            entry = self.read(key)
            require(entry["state"] not in FINISHED, "closed night")
            if entry["state"] == "running":
                persist(self.path("cancelled", key), True)
            else:
                self.finish(entry, "cancelled")
        return self.preview(key, detail=False)

    def finish(self, entry, state, doc=None):
        doc = doc or entry["spec"]["series"]
        key = doc["id"]
        if self.path("cancelled", key).exists():
            state = "cancelled"
        entry.update(state=state, approval=None)
        self.save(entry)
        amounts = (
            totals(self.live.workspace, doc)
            if state != "invalid"
            else dict(tokens=None, accepted=None, priced_usd=None, unpriced_runs=None, work_usd=None)
        )
        summary = dict(id=key, state=state, at=self.now().isoformat(), retries=entry["retries"], **amounts)
        persist(self.path("summaries", key), summary)
        if state != "invalid" and entry["spec"]["notify"]:
            notification(state)

    def due(self, now):
        result = []
        for item in self.entries():
            if item["state"] != "approved":
                continue
            entry = self.read(item["id"])
            if (
                entry["approval"] == digest([entry["spec"], entry["resume"]])
                and window(entry["spec"], now) == "due"
            ):
                result.append(item["id"])
        return result

    def _settle(self, key):
        """A lost process can leave a running marker. Never reissue its study."""
        entry = self.read(key)
        doc = None
        try:
            doc = self.live.series.read(key)
            self.live.series.recover(doc)
            state = doc["state"]
            if state in ("interrupted", "paused"):
                state = (
                    "paused" if all(r["state"] in ("done", "pending") for r in doc["queue"]) else "failed"
                )
                entry["resume"] = digest(self.live.series.read(key))
            if window(entry["spec"], self.now()) == "expired" and state != "done":
                state = "expired"
        except ERRORS:
            state = "failed"
        self.finish(entry, state, doc)

    def _start(self, key):
        entry = self.read(key)
        if entry["state"] == "running":
            self._settle(key)
            return False
        if entry["state"] != "approved":
            return False
        spec = entry["spec"]
        if entry["approval"] != digest([spec, entry["resume"]]):
            self.finish(entry, "invalid")
            return False
        timing = window(spec, self.now())
        if timing == "expired":
            self.finish(entry, timing)
            return False
        with self.live.lock:
            if timing != "due" or self.live.closed or self.live.worker and self.live.worker.is_alive():
                return False
        try:
            reserve(spec)
            doc = copy.deepcopy(spec["series"])
            inputs, signature = series.prepare(self.live, doc["config"])
            require(signature == doc["signature"], "changed runner")
            manager = self.live.series
            if entry["resume"] is not None:
                saved = manager.read(key)
                require(digest(saved) == entry["resume"], "changed series")
                manager.recover(saved)
                require(
                    saved["config"] == doc["config"]
                    and saved["signature"] == signature
                    and [dict(r, state="pending") for r in saved["queue"]] == doc["queue"],
                    "changed plan",
                )
                doc = saved
            for row in doc["queue"]:
                directory = self.live.workspace / row["id"]
                if row["state"] == "pending":
                    require(not directory.exists() and not directory.is_symlink(), "started study")
                else:
                    require(
                        row["state"] == "done" and series.finalized(directory) == "done", "unfinished study"
                    )
            preview = manager.preview(doc, inputs, entry["resume"])
            entry["state"] = "running"
            self.save(entry)
            return manager.start(preview["id"], night=Guard(self, entry))
        except ERRORS as exc:
            if str(exc) == "invalid or missing busy":
                entry["state"] = "approved"
                self.save(entry)
            else:
                self.finish(entry, "failed")
            return False

    def run_due(self):
        require(self.live.enabled, "live access")
        started = []
        directory = self.root / "entries"
        if not directory.exists():
            return dict(started=[])
        require(not any(p.is_symlink() for p in (self.root, directory, directory / ".lock")), "drain lock")
        try:
            with locked(directory):
                for item in self.entries():
                    if hasattr(self.live, "night_stop") and self.live.night_stop.is_set():
                        break
                    if item["state"] not in ("running", "stopping", "approved"):
                        continue
                    key = item["id"]
                    with self.writing():
                        worker = self._start(key)
                        if not worker:
                            continue
                        started.append(key)
                    worker.join()
                    with self.writing():
                        self._settle(key)
        except BlockingIOError:
            return dict(started=started, busy=True)
        return dict(started=started)


def watch(live):
    """Only live-enabled servers advance the durable queue."""
    if not live.enabled:
        return
    live.night_stop = threading.Event()

    def poll():
        queue = Queue(live)
        while not live.night_stop.wait(15):
            try:
                queue.run_due()
            except ERRORS:
                continue

    live.night_worker = threading.Thread(target=poll, name="night-scheduler", daemon=True)
    live.night_worker.start()


def stop(live):
    if hasattr(live, "night_stop"):
        live.night_stop.set()
        live.night_worker.join()


def api(live, method, path, data):
    require(method == "POST" and path.startswith("/api/nights/"), "night request")
    queue = Queue(live)
    action = path.removeprefix("/api/nights/")
    if action == "status":
        record(data, action, ())
        return dict(entries=queue.entries())
    if action == "list":
        record(data, action, ())
        return dict(
            enabled=live.enabled,
            macos=sys.platform == "darwin",
            entries=queue.entries(),
            profiles=queue.profiles(),
            tasks=[dict(id=k, name=v["name"]) for k, v in queue.tasks().items()],
        )
    if action == "profile":
        record(data, action, ("name", "contender"))
        return queue.profile(**data)
    if action == "plan":
        return queue.plan(data)
    if action == "approve":
        record(data, action, ("id", "fingerprint", "confirm"))
        require(data["confirm"] is True, "confirmation")
        return queue.approve(data["id"], data["fingerprint"])
    record(data, action, ("id",))
    if action == "preview":
        return queue.preview(data["id"])
    require(action == "cancel", "night action")
    return queue.cancel(data["id"])


def run(args):
    live = Live(args.workspace, [], True)
    queue = Queue(live)
    try:
        if args.action == "run-due":
            return queue.run_due()
        if args.action == "profile":
            return queue.profile(
                args.name,
                dict(cli=args.provider, model=args.model, effort=args.effort, workflow=args.workflow),
            )
        if args.action == "plan":
            require(args.file.is_file() and args.file.stat().st_size <= 1024**2, "plan file")
            return queue.plan(read_input(args.file, "night"))
        if args.action == "approve":
            return queue.approve(args.id, args.fingerprint)
        if args.action == "cancel":
            return queue.cancel(args.id)
        if args.action == "preview":
            return queue.preview(args.id)
        return api(live, "POST", "/api/nights/list", {})
    finally:
        live.close()


def commands(sub):
    parser = sub.add_parser("night", help="plan, approve and run scheduled series")
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "profile", "plan", "preview", "approve", "cancel", "run-due"):
        p = actions.add_parser(action)
        p.set_defaults(run=run)
        p.add_argument("--workspace", type=Path, default=Path("runs/ui"))
        if action == "profile":
            p.add_argument("name")
            for flag in ("provider", "model", "effort"):
                p.add_argument("--" + flag, required=True)
            p.add_argument("--workflow", choices=experiment.WORKFLOWS, default="direct")
        if action == "plan":
            p.add_argument("file", type=Path)
        if action in ("preview", "approve", "cancel"):
            p.add_argument("id")
        if action == "approve":
            p.add_argument("--fingerprint", required=True)
