"""Single-user dashboard bridge to the existing, explicitly authorized experiment runner."""

import copy
import hashlib
import json
import re
import tempfile
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

from . import (
    analyzer,
    codex,
    experiment,
    hardware,
    local_models,
    metal,
    native,
    program,
    ram,
    runner,
    terminal,
)
from .local import persist
from .report import number, record, require
from .series import Series
from .study import read

FIELDS = ("repo", "source", "function", "name", "a", "b", "wall_s", "task", "checks")


class Live:
    def __init__(self, workspace, repos, library=False):
        self.enabled = bool(library or repos)
        self.templates = workspace / "templates"
        self.workspace = workspace
        self.repos = [p.resolve(strict=True) for p in repos]
        self.lock = threading.Lock()
        self.pending = {}
        self.job = None
        self.worker = None
        self.closed = False
        self.series = Series(self)

    def status(self):
        with self.lock:
            self.prune(time.monotonic())
            names = [p.name for p in self.repos]
            job = self.job
            if job and job["state"] in ("running", "stopping"):
                job = dict(job, elapsed_s=int(time.monotonic() - self.started))
            return dict(
                enabled=self.enabled,
                repos=[str(p) if names.count(p.name) > 1 else p.name for p in self.repos],
                job=job,
            )

    def prune(self, now):
        self.pending = {k: v for k, v in self.pending.items() if v[0] > now}

    def repo(self, index):
        require(type(index) is int and 0 <= index < len(self.repos), "repo")
        return self.repos[index]

    def files(self, data):
        record(data, "selection", ("repo",))
        repo = self.repo(data["repo"])
        entries = experiment.git(repo, "ls-tree", "-rlz", "HEAD")
        files = []
        for entry in entries.split(b"\0"):
            if not entry.endswith((b".js", b".mjs", b".cjs")):
                continue
            meta, path = entry.split(b"\t", 1)
            mode, kind, _, size = meta.split()
            if mode in (b"100644", b"100755") and kind == b"blob" and 0 < int(size) <= 16384:
                try:
                    files.append(path.decode())
                except UnicodeDecodeError:
                    continue
        return dict(files=files)

    def library(self):
        web = Path(__file__).parent / "web"
        builtins = []
        for path in [web / "library.json", *sorted((web / "library").glob("*.json"))]:
            tasks = json.loads(path.read_text(encoding="utf-8"))
            require(isinstance(tasks, list), "task collection")
            builtins.extend(tasks)
        for entry in builtins:
            record(
                entry,
                "library task",
                (
                    "name",
                    "category",
                    "level",
                    "topic",
                    "summary",
                    "task",
                    "workflow",
                    "wall_s",
                    "checks",
                    "id",
                    "difficulty",
                    "criteria",
                    "requires",
                    "runtime_s",
                ),
                ("url", "source"),
            )
            workflow = entry.pop("workflow")
            checks = ",\n  ".join(json.dumps(case, ensure_ascii=False) for case in entry.pop("checks"))
            source = entry.pop("source", "function solve(input) {\n  // TODO\n}")
            entry["settings"] = dict(
                repo=None,
                function="solve",
                source=source,
                task=entry.pop("task"),
                name=entry.pop("name"),
                wall_s=entry.pop("wall_s"),
                a=workflow,
                b=workflow,
                model="sonnet",
                codex_model="gpt-6-sol",
                effort="medium",
                codex_effort="medium",
                usd=1,
                checks="[\n  " + checks + "\n]",
            )
        demos = []
        for kib, brief in zip(
            ram.LIMITS,
            (
                "Entwickle aus verstreuten Lichtpunkten eine pulsierende geometrische Figur mit Bass und Melodie.",
                "Forme aus einem Partikelnebel eine leuchtende Stadt. Lass die Musik mit der Skyline wachsen.",
                "Gestalte eine Reise vom chaotischen Sternenstaub zu einem mechanischen Planetensystem mit mehrstimmiger Musik.",
            ),
            strict=True,
        ):
            task = (
                brief + " Erzeuge in 60 Sekunden drei klar unterscheidbare Phasen vom Chaos zur Ordnung "
                "mit fließenden Übergängen. Zeige einmal das Wort MORPH. Synchronisiere Bewegung und "
                "Musik. Vermeide Stroboskope und abrupte Lautstärkesprünge."
            )
            config = dict(
                repo=None,
                function="render",
                source=native.STARTER,
                renderer=native.SUITE,
                name=f"MorphDemo · {kib} KiB",
                ram_kib=kib,
                task=task,
                checks=json.dumps(native.CHECKS),
                wall_s=300,
                usd=2,
                a="direct",
                b="direct",
                model="sonnet",
                codex_model="gpt-6-sol",
                effort="high",
                codex_effort="high",
            )
            demos.append(
                dict(
                    settings=config,
                    category="Bild & Musik",
                    level="C · C++ · Assembler",
                    id=f"morph-demo-{kib}",
                    difficulty=5,
                    runtime_s=240,
                    criteria=[f"Objektdatei bis {kib} KiB", "Bildwechsel", "Tonvariation"],
                    requires=["Docker mit nativem Linux-Runner", "Modellzugang"],
                    topic="MorphDemo",
                    summary=brief,
                    url="https://github.com/TheMorpheus407/morphdemo-benchmark/blob/main/SPEC.md",
                )
            )
        catalog = demos + builtins
        ids, names = set(), set()
        for entry in catalog:
            key, name = entry["id"], entry["settings"]["name"]
            require(
                isinstance(key, str) and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", key) and key not in ids,
                "unique library id",
            )
            require(isinstance(name, str) and name.strip() and name not in names, "unique library name")
            ids.add(key)
            names.add(name)
            require(type(entry["difficulty"]) is int and 1 <= entry["difficulty"] <= 5, "difficulty")
            require(
                type(entry["runtime_s"]) is int and 0 < entry["runtime_s"] <= entry["settings"]["wall_s"],
                "runtime estimate",
            )
            for field in ("criteria", "requires"):
                require(
                    isinstance(entry[field], list)
                    and all(isinstance(s, str) and s.strip() for s in entry[field]),
                    field,
                )
            require(entry["criteria"], "criteria")
        saved = []
        if not self.templates.is_symlink() and self.templates.is_dir():
            for path in sorted(
                self.templates.glob("*.json"), key=lambda p: p.lstat().st_mtime, reverse=True
            ):
                if path.is_symlink() or not path.is_file() or path.stat().st_size > 512 * 1024:
                    continue
                try:
                    data = json.loads(path.read_text())
                    if isinstance(data, dict) and data.get("repo") is None:
                        self.prepare(data)
                        saved.append(data)
                except (ValueError, RecursionError, OSError, OverflowError):
                    continue
        return dict(
            enabled=self.enabled,
            builtins=catalog,
            saved=saved,
            metal=metal.library(),
            metal_available=metal.supported(),
        )

    def prepare(self, data, *, contenders=None):
        settings = (
            "model",
            "effort",
            "model_b",
            "effort_b",
            "codex_model",
            "codex_effort",
            "local_model",
            "local_provider",
            "pi_model",
        )
        if isinstance(data, dict) and data.get("renderer") == metal.SUITE:
            record(
                data,
                "Metal demo",
                (*FIELDS, "ram_kib", "renderer", "contenders"),
                ("usd", "tokens", "seed"),
            )
            require(
                data["repo"] is None and contenders is None and data["a"] == data["b"] == "direct",
                "standalone Metal demo",
            )
        elif isinstance(data, dict) and "program" in data:
            record(
                data,
                "program",
                ("repo", "name", "task", "source", "checks", "wall_s", "program", "contenders"),
                ("usd", "tokens", "seed", "code_review"),
            )
            require(
                data["repo"] is None
                and isinstance(data["program"], dict)
                and contenders is None
                and isinstance(data["contenders"], list)
                and len(data["contenders"]) == 2,
                "program pair",
            )
            data = dict(copy.deepcopy(data), function="main", a="direct", b="direct")
        else:
            record(
                data,
                "experiment",
                FIELDS,
                (*settings, "code_review", "ram_kib", "usd", "tokens", "seed", "renderer"),
            )
        if "code_review" in data:
            require(isinstance(data["code_review"], dict), "code review")
        if "renderer" in data:
            require(data["renderer"] in (native.SUITE, metal.SUITE) and "ram_kib" in data, "renderer")
        if "ram_kib" in data:
            require(type(data["ram_kib"]) is int, "RAM size")
        require(all(isinstance(data[k], str) for k in settings if k in data), "model settings")
        repo = None if data["repo"] is None else self.repo(data["repo"])
        if data["wall_s"] is not None:
            number(data["wall_s"], "seconds", integer=True, minimum=1)
        require(all(isinstance(data[k], str) for k in FIELDS if k not in ("repo", "wall_s")), "text fields")
        require(all(data[k] in experiment.WORKFLOWS for k in ("a", "b")), "workflows")
        require(
            len(data["name"]) <= 120 and len(data["source"]) <= (16384 if repo is None else 4096),
            "name or path",
        )
        defaults = dict(
            model="sonnet",
            effort="low",
            model_b=None,
            effort_b=None,
            codex_model=None,
            codex_effort=None,
            local_provider=None,
            local_model=None,
            pi_model=None,
        )
        args = SimpleNamespace(**(defaults | data))
        if contenders is not None:
            args.contenders = contenders
        args.repo, args.revision = repo, "HEAD"
        args.seed = data.get("seed", 42)
        args.usd = data.get("usd", 1)
        args.tokens = data.get("tokens", experiment.DEFAULT_TOKENS)
        number(args.seed, "seed", integer=True)
        require(args.seed <= 4294967295, "seed")
        with tempfile.TemporaryDirectory() as tmp:
            args.task, args.checks = Path(tmp) / "task", Path(tmp) / "checks"
            args.task.write_text(data["task"], encoding="utf-8")
            args.checks.write_text(data["checks"], encoding="utf-8")
            plan, prompt, checks = experiment.prepare(args)
        hardware.bind_profile(self.workspace, plan)
        return args, plan, prompt, checks

    def program_preview(self, payload):
        record(payload, "program preview", ("task", "confirm"))
        require(self.enabled and payload["confirm"] is True, "local reference authorization")
        require(isinstance(payload["task"], dict) and "program" in payload["task"], "program task")
        args, plan, prompt, checks = self.prepare(payload["task"])
        with self.lock:
            require(not self.closed and not (self.worker and self.worker.is_alive()), "busy")
            self.worker = threading.current_thread()
            self.stop = threading.Event()

        def control():
            if self.stop.is_set():
                raise runner.Stopped("cancelled")

        try:
            with tempfile.TemporaryDirectory() as config:
                proof = program.prove(runner.Docker(config), control, args, checks)
            if "error" in proof:
                return proof
            return dict(self.reserve(args, plan, prompt, checks), program=proof)
        except (runner.Stopped, ValueError, OSError):
            return dict(error="worker")
        finally:
            with self.lock:
                self.worker = None

    def preview(self, data):
        require(self.enabled and isinstance(data, dict) and "program" not in data, "live access")
        return self.reserve(*self.prepare(data))

    def reserve(self, args, plan, prompt, checks):
        key = plan["study_id"]
        args.directory = self.workspace / key
        now = time.monotonic()
        with self.lock:
            self.prune(now)
            if len(self.pending) >= 8:
                self.pending.pop(next(iter(self.pending)))
            self.pending[key] = (now + 600, args, plan, prompt, checks)
        return dict(
            analyzer=analyzer.available(),
            id=key,
            environment=plan["conditions"]["environment"],
            base=plan["base"],
            source=prompt["source"],
            checks=len(checks),
            budget=plan["budget"],
            variants=plan["variants"],
            code_review=args.code_review,
            order=[s["variant_id"] for s in plan["slots"]],
        )

    def capture(self, data):
        record(data, "capture", ("id", "slot"))
        key, slot = data["id"], data["slot"]
        require(
            isinstance(key, str)
            and re.fullmatch("[a-f0-9]{32}", key)
            and isinstance(slot, str)
            and re.fullmatch("[A-H]1", slot),
            "capture identity",
        )
        folder = self.workspace / key
        path = folder / slot / "capture.bin"
        require(
            not any(
                p.is_symlink()
                for p in (folder, path.parent, path, folder / "plan.json", folder / "attempts.json")
            ),
            "capture path",
        )
        plan, rows, _ = read(folder)
        require(
            plan["study_id"] == key and plan["suite"] in (ram.SUITE, native.SUITE, metal.SUITE), "RAM study"
        )
        hashes = [
            r["observations"]["ram"]["sha256"]
            for r in rows
            if r["slot_id"] == slot
            and isinstance(r.get("observations", {}).get("ram"), dict)
            and "sha256" in r["observations"]["ram"]
        ]
        require(path.is_file() and path.stat().st_size == ram.SIZE, "capture file")
        with path.open("rb") as stream:
            raw = stream.read(ram.SIZE + 1)
        require(len(raw) == ram.SIZE and hashes == [hashlib.sha256(raw).hexdigest()], "capture hash")
        return raw

    def request(self, action, data):
        if action.startswith("series-"):
            return self.series.request(action[7:], data)
        if action == "models":
            record(data, "models", ("provider",))
            provider = data["provider"]
            if provider == "codex":
                return dict(models=codex.models())
            require(isinstance(provider, str) and provider in local_models.ENDPOINTS, "local provider")
            return dict(models=local_models.models(provider))
        if action == "library":
            record(data, "library", ())
            return self.library()
        if action == "save":
            require(isinstance(data, dict) and data.get("repo") is None, "inline template")
            require(data.get("renderer") != metal.SUITE, "standalone Metal demo")
            self.prepare(data)
            self.templates.mkdir(mode=0o700, parents=True, exist_ok=True)
            require(not self.templates.is_symlink(), "template directory")
            persist(self.templates / (uuid.uuid4().hex + ".json"), data)
            return dict(saved=True)
        if action == "files":
            return self.files(data)
        if action == "program-preview":
            return self.program_preview(data)
        if action == "preview":
            return self.preview(data)
        if action == "start":
            capture = analyzer.approve(data)
            return self.start(data["id"], capture)
        if action == "cancel":
            record(data, "cancel", ("id",))
            with self.lock:
                require(
                    self.job and self.job["id"] == data["id"] and self.job["state"] == "running",
                    "active run",
                )
                self.stop.set()
                self.job = dict(self.job, state="stopping")
                return self.job
        raise ValueError("invalid action")

    def start(self, key, capture=None):
        with self.lock:
            require(not self.closed and not (self.worker and self.worker.is_alive()), "busy")
            pending = self.pending.pop(key, None)
            require(pending and pending[0] > time.monotonic(), "preview")
            self.stop = threading.Event()
            self.started = time.monotonic()
            self.job = dict(id=key, state="running", name=pending[2]["task_id"], events=[])
            if pending[2]["suite"] == metal.SUITE:
                self.job.update(suite=metal.SUITE, solo=len(pending[2]["variants"]) == 1)
            worker = analyzer.bind(self.job, capture, self.run)
            self.worker = threading.Thread(target=worker, args=pending[1:], daemon=False)
            self.worker.start()
            return self.job

    def run(self, args, plan, prompt, checks):
        def control():
            if self.stop.is_set():
                raise runner.Stopped("cancelled")

        def log(source, message):
            event = dict(at=round(time.monotonic() - self.started, 1), source=source, message=message)
            with self.lock:
                self.job = dict(self.job, events=self.job["events"][-159:] + [event])

        state = "failed"
        message = None
        try:
            with terminal.listen(log):
                report = experiment.dispatch(args, plan, prompt, checks, control)
            if report["complete"] and all(v["by_status"]["completed"] for v in report["variants"]):
                state = "done"
            elif any(v["by_status"]["timeout"] for v in report["variants"]):
                message = "Zeitlimit erreicht. Unter „Durchläufe“ siehst du die betroffene Variante."
            else:
                message = "Ausführung fehlgeschlagen. Prüfe Modell, Effort, Anmeldung und die Durchläufe."
        except (ValueError, OSError, RecursionError, OverflowError) as exc:
            if self.stop.is_set():
                state = "cancelled"
            elif str(exc) in ("local model unavailable", "local server unavailable"):
                message = "Lokales Modell nicht verfügbar. Prüfe Server, Modell-ID und Port. Kein Agent gestartet."
            elif str(exc) == "Pi unavailable":
                message = "Pi fehlt oder lässt sich nicht starten. Prüfe pi --version."
            elif str(exc) == "Codex unavailable":
                message = "Codex fehlt oder lässt sich nicht starten. Prüfe codex --version."
            elif str(exc) == "Claude Code unavailable":
                message = "Claude Code fehlt oder lässt sich nicht starten. Prüfe claude --version."
            elif not args.directory.exists() and plan["suite"] == metal.SUITE:
                message = (
                    "Metal-Start fehlgeschlagen. Prüfe Apple Silicon und die Xcode Command Line Tools "
                    "mit python3 -m paarlauf metal-check. Es gab keinen Modellaufruf."
                )
            elif not args.directory.exists() and isinstance(exc, ValueError):
                message = "Docker-Prüfung fehlgeschlagen. Prüfe Image und Isolation mit python3 -m paarlauf doctor."
            else:
                message = "Lokaler Lauf fehlgeschlagen. Prüfe das Laufverzeichnis und die Schreibrechte."
        finally:
            log(
                "PL",
                {
                    "cancelled": "Abgebrochen",
                    "done": "Einzellauf abgeschlossen"
                    if plan["factor"] == "solo"
                    else "Vergleich abgeschlossen",
                    "failed": message or "Vergleich fehlgeschlagen",
                }[state],
            )
            with self.lock:
                self.job = dict(self.job, state=state, message=message)

    def close(self):
        with self.lock:
            self.closed = True
            worker = self.worker
            if worker:
                self.stop.set()
        if worker:
            worker.join()
