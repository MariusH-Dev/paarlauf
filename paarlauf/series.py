"""One private, immutable configuration and a journal of disposable live studies."""

import copy
import math
import re
import threading
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

from . import analyzer, experiment, quality, runner, study, terminal
from .exchange import digest
from .local import locked, persist, schedule
from .report import build_report, label, number, read_input, record, require


def identifier(value):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{32}", value), "series id")
    return value


def validate_config(data):
    record(
        data,
        "series",
        ("name", "tasks", "contenders", "repeats", "seed", "wall_s", "usd", "tokens", "total_usd"),
    )
    label(data["name"], "series name")
    require(len(data["name"]) <= 100, "series name")
    tasks, variants = data["tasks"], data["contenders"]
    require(isinstance(tasks, list) and 1 <= len(tasks) <= 64, "tasks")
    _, validated = experiment.comparison(SimpleNamespace(contenders=variants))
    number(data["repeats"], "repeats", integer=True, minimum=1)
    number(data["seed"], "seed", integer=True)
    require(data["repeats"] <= 100 and data["repeats"] * len(tasks) <= 500, "series size")
    for task in tasks:
        require(isinstance(task, dict) and task.get("repo") is None, "inline task")
        label(task.get("name"), "task name")
    return validated


def prepare(live, data):
    validated = validate_config(data)
    tasks, variants = data["tasks"], data["contenders"]
    inputs, signatures = [], []
    for task in tasks:
        source = {
            **task,
            **{k: data[k] for k in ("seed", "wall_s", "usd", "tokens")},
            "a": variants[0]["workflow"],
            "b": variants[1]["workflow"],
        }
        args, plan, prompt, checks = live.prepare(source, contenders=variants)
        signature = digest([plan["conditions"], plan["suite"], plan["budget"], validated])
        require(signature not in signatures, "duplicate task")
        signatures.append(signature)
        inputs.append((args, plan, prompt, checks))
    return inputs, digest([signatures, data["repeats"], data["total_usd"]])


def make_queue(data, *, allocate_ids=True):
    ids = list("ABCDEFGH"[: len(data["contenders"])])
    queue = []
    for rep in range(1, data["repeats"] + 1):
        for index in range(len(data["tasks"])):
            seed = (data["seed"] + len(queue)) % 2**32
            queue.append(
                dict(
                    id=uuid.uuid4().hex if allocate_ids else None,
                    task=index,
                    round=rep,
                    state="pending",
                    seed=seed,
                    order=[s["variant_id"] for s in schedule(1, seed, ids)],
                )
            )
    return queue


def estimate(config, queue):
    variants = config["contenders"]
    reviews = [
        config["tasks"][row["task"]]["code_review"]
        for row in queue
        if "code_review" in config["tasks"][row["task"]]
    ]
    reviews_usd = sum(r["provider"] == "claude-code" for r in reviews) * len(variants) * quality.CLAUDE_USD
    claude = sum(v["cli"] == "claude-code" for v in variants) * len(queue)
    runs = len(queue) * len(variants)
    unpriced = runs != claude or any(r["provider"] != "claude-code" for r in reviews)
    allowance = (
        None
        if claude and config["usd"] is None
        else (Decimal(str(config["usd"] or 0)) * claude + reviews_usd)
    )
    require(allowance is None or math.isfinite(float(allowance)), "series budget")
    if config["total_usd"] is not None:
        number(config["total_usd"], "total USD", minimum=0)
        require(
            not unpriced and allowance is not None and 0 < allowance <= Decimal(str(config["total_usd"])),
            "series budget",
        )
    return dict(
        runs=runs,
        claude_usd=float(allowance) if allowance is not None else None,
        unpriced=unpriced,
        review_calls=len(reviews) * len(variants),
        max_calls=len(queue) * sum(3 if v["workflow"] == "test-review" else 1 for v in variants)
        + len(reviews) * len(variants),
    )


def summary(doc):
    config = doc["config"]
    return dict(
        id=doc["id"],
        created=doc["created"],
        state=doc["state"],
        queue=doc["queue"],
        name=config["name"],
        contenders=config["contenders"],
        repeats=config["repeats"],
        tasks=[task["name"] for task in config["tasks"]],
        signature=doc["signature"],
        budget_blocked=doc.get("budget_blocked", False),
        night=doc.get("night", False),
        remaining=sum(row["state"] == "pending" for row in doc["queue"]),
    )


def validate_journal(doc, key):
    record(
        doc,
        "series",
        ("version", "id", "state", "created", "config", "queue", "signature"),
        ("budget_blocked", "night"),
    )
    require(type(doc.get("night", False)) is bool, "night marker")
    require(type(doc["version"]) is int and doc["version"] == 1 and doc["id"] == key, "series")
    require(doc["state"] in ("running", "paused", "failed", "cancelled", "done"), "series state")
    require(type(doc.get("budget_blocked", False)) is bool, "budget status")
    label(doc["created"], "created")
    datetime.fromisoformat(doc["created"])
    require(
        isinstance(doc["signature"], str) and re.fullmatch("[a-f0-9]{64}", doc["signature"]), "signature"
    )
    validate_config(doc["config"])
    expected = make_queue(doc["config"], allocate_ids=False)
    require(isinstance(doc["queue"], list) and len(expected) == len(doc["queue"]), "queue size")
    seen = set()
    waiting = False
    for row, original in zip(doc["queue"], expected, strict=True):
        record(row, "queued task", tuple(original))
        job = identifier(row["id"])
        require(
            job not in seen
            and all(
                type(row[k]) is type(original[k]) and row[k] == original[k]
                for k in ("order", "task", "round", "seed")
            ),
            "schedule",
        )
        seen.add(job)
        require(row["state"] in ("pending", "running", "done", "cancelled", "failed"), "row state")
        require(row["state"] != "running" or doc["state"] == "running", "running study")
        require(not waiting or row["state"] == "pending", "queue order")
        waiting = row["state"] in ("running", "pending")
    require(doc["state"] != "done" or all(r["state"] == "done" for r in doc["queue"]), "completion")


def evidence(directory):
    require(
        not directory.is_symlink()
        and all(
            (directory / f).is_file() and not (directory / f).is_symlink()
            for f in ("plan.json", "attempts.json")
        ),
        "study files",
    )
    plan, rows, _ = study.read(directory)
    require(plan["study_id"] == directory.name, "study identity")
    return plan, rows


def within_reservation(directory, config):
    """The full series is reserved up front. Every spent slot must fit its reservation."""
    if config["total_usd"] is None:
        return True
    try:
        plan, rows = evidence(directory)
        require(plan["budget"]["usd"] == config["usd"] and len(rows) <= len(config["contenders"]), "budget")
        for row in rows:
            obs = row["observations"]
            require(obs["provider"] == "claude-code" and isinstance(obs["calls"], list), "priced provider")
            if obs["calls"]:
                for call in obs["calls"]:
                    number(call["cost_usd"], "call cost")
                number(row["cost_usd"], "work cost")
                require(
                    experiment.total(obs["calls"], "cost_usd") == row["cost_usd"] <= config["usd"],
                    "work budget",
                )
            else:
                require(row["cost_usd"] in (None, 0), "unstarted work")
            review = obs.get("quality")
            if review and (
                "source_sha256" in review or review["status"] not in ("waiting", "missing", "cancelled")
            ):
                number(row["judge_cost_usd"], "review cost")
                number(review["cost_usd"], "review call cost")
                require(review["cost_usd"] == row["judge_cost_usd"] <= quality.CLAUDE_USD, "review budget")
        return True
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError, OSError):
        return False


def finalized(directory):
    """Recover a crash after the end report was committed but before the queue update."""
    try:
        path = directory / "report.json"
        plan, rows = evidence(directory)
        require(path.is_file() and not path.is_symlink(), "end report")
        report = build_report(plan, rows, directory.name + "-final")
        require(report == read_input(path, "end report"), "report mismatch")
        return "done" if report["complete"] and all(r["status"] == "completed" for r in rows) else "failed"
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError, OSError):
        return "cancelled"


class Series:
    def __init__(self, live):
        self.live = live
        self.root = live.workspace / "series"
        self.pending = {}

    def read(self, key):
        folder = self.root / identifier(key)
        path = folder / "series.json"
        require(
            not any(p.is_symlink() for p in (self.root, folder, path, folder / ".lock"))
            and path.is_file()
            and path.stat().st_size <= 16 * 1024**2,
            "series path",
        )
        doc = read_input(path, "series")
        validate_journal(doc, key)
        return doc

    def active(self, key):
        with self.live.lock:
            return (
                self.live.job
                and self.live.job["id"] == key
                and self.live.worker
                and self.live.worker.is_alive()
            )

    def recover(self, doc):
        # Inspect a snapshot only. A resume rechecks the on-disk fingerprint under lock.
        for row in doc["queue"]:
            folder = self.live.workspace / row["id"]
            if row["state"] == "running":
                row["state"] = finalized(folder)
            if row["state"] != "pending" and not within_reservation(folder, doc["config"]):
                doc["budget_blocked"] = True
        if doc.get("budget_blocked"):
            doc["state"] = "failed"
        elif doc["state"] == "running":
            doc["state"] = (
                "interrupted"
                if any(r["state"] == "pending" for r in doc["queue"])
                else "done"
                if all(r["state"] == "done" for r in doc["queue"])
                else "failed"
            )

    def request(self, action, data):
        live = self.live
        if action == "history":
            record(data, action, ())
            entries = []
            if self.root.is_dir() and not self.root.is_symlink():
                for path in self.root.iterdir():
                    try:
                        doc = self.read(path.name)
                        if doc["state"] == "running" and not self.active(doc["id"]):
                            self.recover(doc)
                        entries.append(summary(doc))
                    except (KeyError, TypeError, ValueError, OSError, RecursionError, OverflowError):
                        continue
            return dict(series=sorted(entries, key=lambda x: x["created"], reverse=True))
        require(live.enabled, "live access")
        if action == "preview":
            config = copy.deepcopy(data)
            inputs, signature = prepare(live, config)
            doc = dict(
                id=uuid.uuid4().hex,
                version=1,
                config=config,
                state="pending",
                created=datetime.now(UTC).isoformat(),
                signature=signature,
                queue=make_queue(config),
            )
            return self.preview(doc, inputs)
        if action == "start":
            capture = analyzer.approve(data)
            return self.start(identifier(data["id"]), capture=capture)
        record(data, action, ("id",))
        key = identifier(data["id"])
        if action == "pause":
            with live.lock:
                require(
                    live.job
                    and live.job["id"] == key
                    and live.job.get("series")
                    and live.job["state"] == "running",
                    "running series",
                )
                self.pause.set()
                live.job = dict(
                    live.job, pausing=True, message="Pause nach der aktuellen Aufgabe angefordert."
                )
                return live.job
        doc = self.read(key)
        if action == "config":
            return doc["config"]
        require(
            action == "resume"
            and not doc.get("night")
            and doc["state"] in ("paused", "running", "failed", "cancelled"),
            "resume",
        )
        require(not self.active(key), "series active")
        fingerprint = digest(doc)
        inputs, signature = prepare(live, doc["config"])
        require(signature == doc["signature"], "changed runner")
        estimate(doc["config"], doc["queue"])
        self.recover(doc)
        require(not doc.get("budget_blocked"), "series budget unknown or exceeded")
        for row in doc["queue"]:
            if row["state"] == "pending":
                directory = live.workspace / row["id"]
                require(not directory.exists() and not directory.is_symlink(), "started study")
        return self.preview(doc, inputs, fingerprint)

    def preview(self, doc, inputs, fingerprint=None):
        queue = [r for r in doc["queue"] if r["state"] == "pending"]
        require(queue, "no pending studies")
        key, now = uuid.uuid4().hex, time.monotonic()
        result = estimate(doc["config"], queue)
        with self.live.lock:
            self.pending = {k: v for k, v in self.pending.items() if v[0] > now}
            if len(self.pending) >= 4:
                self.pending.pop(next(iter(self.pending)))
            self.pending[key] = (now + 600, doc, inputs, fingerprint)
        conditions = [
            {k: plan["conditions"][k] for k in ("environment", "rubric", "hidden_checks")}
            for _, plan, _, _ in inputs
        ]
        return copy.deepcopy(
            dict(
                analyzer=analyzer.available(),
                id=key,
                queue=queue,
                config=doc["config"],
                conditions=conditions,
                **result,
            )
        )

    def start(self, key, *, night=None, capture=None):
        live = self.live
        with live.lock:
            require(not live.closed and not (live.worker and live.worker.is_alive()), "busy")
            pending = self.pending.pop(key, None)
            require(pending and pending[0] > time.monotonic(), "preview")
            _, doc, inputs, fingerprint = pending
            require(doc.get("night", False) == (night is not None), "scheduled series")
            folder = self.root / doc["id"]
            require(not self.root.is_symlink(), "series folder")
            if fingerprint is None:
                folder.mkdir(parents=True, mode=0o700)
            else:
                require(digest(self.read(doc["id"])) == fingerprint, "stale queue")
            live.started = time.monotonic()
            self.pause, live.stop = threading.Event(), threading.Event()
            live.job = dict(
                id=doc["id"],
                state="running",
                name=doc["config"]["name"],
                series=True,
                total=len(doc["queue"]),
                events=[],
                message="Serie wird vorbereitet …",
            )
            worker = analyzer.bind(live.job, capture, self.run)
            live.worker = threading.Thread(
                target=worker, args=(folder, doc, inputs, fingerprint, night), daemon=False
            )
            live.worker.start()
            return live.worker if night else live.job

    def run(self, folder, doc, inputs, fingerprint, night=None):
        live = self.live
        dispatch = night.dispatch if night else experiment.dispatch

        def control():
            if night and night.cancelled():
                live.stop.set()
            if live.stop.is_set():
                raise runner.Stopped("cancelled")

        def log(source, message):
            event = dict(at=round(time.monotonic() - live.started, 1), source=source, message=message)
            with live.lock:
                live.job = dict(live.job, events=live.job["events"][-159:] + [event])

        state = "failed"
        try:
            with locked(folder), terminal.listen(log):
                if fingerprint is not None:
                    require(digest(self.read(doc["id"])) == fingerprint, "changed queue")
                    self.recover(doc)
                    require(not doc.get("budget_blocked"), "series budget unknown or exceeded")
                doc["state"] = "running"
                for index, row in enumerate(doc["queue"], 1):
                    if row["state"] != "pending":
                        continue
                    if live.stop.is_set() or self.pause.is_set():
                        state = "cancelled" if live.stop.is_set() else "paused"
                        break
                    args, plan, prompt, checks = copy.deepcopy(inputs[row["task"]])
                    args.directory = live.workspace / row["id"]
                    args.total_usd = doc["config"]["total_usd"]
                    args.seed = plan["conditions"]["seed"] = row["seed"]
                    plan.update(study_id=row["id"], slots=schedule(1, row["seed"], sorted(row["order"])))
                    text = f"{index} / {len(doc['queue'])} · {plan['task_id']} · Runde {row['round']}"
                    with live.lock:
                        if live.stop.is_set() or self.pause.is_set():
                            state = "cancelled" if live.stop.is_set() else "paused"
                            break
                        live.job = dict(live.job, message=text, active=row["id"], index=index)
                    log("PL", text)
                    row["state"] = "running"
                    persist(folder / "series.json", doc)
                    try:
                        report = dispatch(args, plan, prompt, checks, control)
                        valid = report["complete"] and all(
                            v["by_status"]["completed"] for v in report["variants"]
                        )
                        row["state"] = "done" if valid else "failed"
                    except (ValueError, RecursionError, OverflowError, OSError, runner.Stopped):
                        state = "cancelled" if live.stop.is_set() else "failed"
                        # Dispatch creates a fresh directory before the first provider call.
                        # A known preflight failure is safe to retry after explicit confirmation.
                        if not args.directory.exists() and not args.directory.is_symlink():
                            row["state"] = "pending"
                        else:
                            row["state"] = state
                            doc["budget_blocked"] = not within_reservation(args.directory, doc["config"])
                        break
                    if not within_reservation(args.directory, doc["config"]):
                        doc["budget_blocked"] = True
                        row["state"] = "failed"
                        break
                    persist(folder / "series.json", doc)
                    if not report["complete"] or any(
                        v["by_status"].get("failed") for v in report["variants"]
                    ):
                        break
                else:
                    state = "done" if all(r["state"] == "done" for r in doc["queue"]) else "failed"
                # Resolve stop vs. pause under the same lock used by both controls.
                with live.lock:
                    if live.stop.is_set() and not doc.get("budget_blocked"):
                        state = "cancelled"
                    doc["state"] = state
                    persist(folder / "series.json", doc)
                    live.job = dict(live.job, state=state, pausing=False)
        except (ValueError, OSError, RecursionError, OverflowError):
            state = "failed"
        finally:
            message = {
                "done": "Serie abgeschlossen.",
                "paused": "Serie pausiert. Fortsetzen im Leaderboard.",
                "cancelled": "Serie abgebrochen. Gestartete Aufgaben bleiben gespeichert.",
                "failed": "Serie mit Fehlern. Prüfe Docker, Modelle und die einzelnen Durchläufe.",
            }[state]
            if night and state == "paused":
                message = "Serie pausiert. Unter „Benchmark-Nächte“ erneut freigeben."
            if doc.get("budget_blocked"):
                message = "Kosten unbekannt oder über dem reservierten Budget. Fortsetzen ist gesperrt."
            log("PL", message)
            with live.lock:
                live.job = dict(live.job, state=state, message=message, pausing=False)
