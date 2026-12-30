"""Local provider inventory, fixed synthetic probes and editable series defaults."""

import json
import re
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from . import claude, codex, drafts, experiment, local_models, process, runner
from .local import persist
from .report import record, require

PROBE = {"task": "Reply with OK only."}
SYSTEM = "Return only the requested text. No tools."
PROVIDERS = ("claude-code", "codex", *local_models.ENDPOINTS)


def command(*args):
    with tempfile.TemporaryDirectory() as work:
        try:
            return subprocess.check_output(
                args,
                cwd=work,
                env=process.environment(),
                timeout=6,
                stderr=subprocess.STDOUT if args[:2] == ("codex", "login") else subprocess.DEVNULL,
                text=True,
            ).strip()
        except (OSError, UnicodeError, subprocess.SubprocessError):
            return None


def inspect(name):
    if name in local_models.ENDPOINTS:
        try:
            models = local_models.models(name)
        except (ValueError, OSError):
            return dict(status="unknown", models=[], hint="Lokalen Server starten und Katalog prüfen.")
        return dict(
            status="ok" if models else "unknown",
            models=models,
            hint="Lokaler Katalog erreichbar." if models else "Kein lokales Sprachmodell gefunden.",
        )
    binary = "claude" if name == "claude-code" else name
    output = command(binary, "--version")
    version = re.search(r"\b\d+\.\d+[.\d]*", (output or "").lstrip("v"))
    result = dict(
        status="ok" if output else "missing",
        version=version[0] if version else None,
        hint="Installiert." if output else "Installation und PATH prüfen.",
        models=[],
    )
    if name == "codex":
        result["models"] = codex.models()
    if name == "claude-code":
        result.update(models=["haiku", "sonnet", "opus"], aliases=True)
    if output and name == "docker":
        if not command("docker", "version", "--format", "{{.Server.Version}}"):
            result.update(status="unknown", hint="Docker-Daemon prüfen.")
        else:
            result["hint"] = "Daemon erreichbar. Isolation mit paarlauf doctor prüfen."
    if output and name in ("claude-code", "codex", "pi"):
        authenticated = False
        if name == "claude-code":
            try:
                status = json.loads(command("claude", "auth", "status", "--json") or "{}")
                authenticated = isinstance(status, dict) and status.get("loggedIn") is True
            except (ValueError, RecursionError):
                pass
        elif name == "codex":
            authenticated = any(
                line.lower().startswith("logged in")
                for line in (command("codex", "login", "status") or "").splitlines()
            )
        result.update(
            auth="ok" if authenticated else "unknown",
            hint="Angemeldet." if authenticated else "Anmeldung im Terminal prüfen.",
        )
    return result


def detect():
    keys = (*PROVIDERS, "pi", "docker", "node")
    with ThreadPoolExecutor(max_workers=5) as pool:
        return dict(zip(keys, pool.map(inspect, keys), strict=True))


def contender(provider, model, workflow="direct"):
    return dict(
        cli=provider,
        model=model,
        workflow=workflow,
        effort="low" if provider in ("codex", "claude-code") else "server-default",
    )


def verify(provider, model, repeats=2, *, live=False, control=lambda: None):
    require(provider in PROVIDERS and type(repeats) is int and 1 <= repeats <= 3, "probe options")
    experiment.comparison(
        SimpleNamespace(contenders=[contender(provider, model, w) for w in ("direct", "self-check")])
    )
    if provider == "claude-code":
        require(model in ("haiku", "sonnet", "opus"), "Claude alias")
    report = dict(provider=provider, model=model, repeats=repeats, live=live, probe=PROBE)
    if not live:
        return report
    if provider in local_models.ENDPOINTS:
        require(model in local_models.models(provider), "installed model")
        report["version"] = None
    else:
        version = (claude if provider == "claude-code" else codex).version()
        match = re.search(r"\d+\.\d+[.\d]*", version)
        report["version"] = match[0] if match else None
    results = []
    for _ in range(repeats):
        start = time.monotonic()
        deadline = start + 60
        row = dict(status="failed", tokens=None, cost_usd=None)
        try:
            if provider == "claude-code":
                result = claude.invoke(PROBE, SYSTEM, model, "low", 0.15, deadline, control)
                usage = {}
                claude.measure(result, usage)
                row.update(tokens=usage["tokens"], cost_usd=usage["cost_usd"])
                require(result.get("is_error") is False, "response")
                text = result.get("result")
            elif provider == "codex":
                text, row["tokens"] = codex.invoke(PROBE, SYSTEM, model, "low", deadline, control)
            else:
                row["timing"] = {}
                text, row["tokens"] = local_models.invoke(
                    PROBE, SYSTEM, provider, model, deadline, control, timing=row["timing"]
                )
            row["status"] = "ok" if isinstance(text, str) and text.strip() == "OK" else "unexpected"
        except runner.Stopped as exc:
            if str(exc) != "timeout":
                raise ValueError("cancelled") from None
            row["status"] = "timeout"
        except (ValueError, RecursionError, OverflowError, OSError):
            pass
        row["elapsed_s"] = round(time.monotonic() - start, 3)
        results.append(row)
    return dict(report, results=results, passed=sum(r["status"] == "ok" for r in results))


def defaults(root):
    path = root / "settings.json"
    if path.is_file() and not path.is_symlink() and path.stat().st_size <= 16384:
        try:
            value = json.loads(path.read_bytes())
            record(value, "settings", ("schema_version", "contenders"))
            require(value["schema_version"] == 1, "settings version")
            experiment.comparison(SimpleNamespace(contenders=value["contenders"]))
            return value["contenders"]
        except (OSError, ValueError, RecursionError):
            pass
    return None


def save(root, contenders):
    experiment.comparison(SimpleNamespace(contenders=contenders))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / "settings.json"
    require(not path.is_symlink() and (not path.exists() or defaults(root)), "existing settings")
    persist(path, dict(schema_version=1, contenders=contenders))
    return dict(saved=True)


def api(live, method, path, data):
    require(method == "POST", "method")
    if path == "/api/setup/defaults":
        return dict(contenders=defaults(live.workspace))
    if path == "/api/setup/detect":
        return dict(items=detect(), enabled=live.enabled, contenders=defaults(live.workspace))
    if path == "/api/setup/save":
        record(data, "settings", ("contenders",))
        return save(live.workspace, data["contenders"])
    drafting = path == "/api/setup/draft"
    if drafting:
        drafts.validate_request(data)
    else:
        require(path == "/api/setup/verify", "probe")
        record(data, "probe", ("provider", "model", "confirm"))
    require(live.enabled and data["confirm"] is True, "live consent")
    with live.lock:
        require(not live.closed and not (live.worker and live.worker.is_alive()), "busy")
        live.worker = threading.current_thread()
        live.stop = threading.Event()

    def control():
        if live.stop.is_set():
            raise runner.Stopped("cancelled")

    try:
        if drafting:
            return drafts.generate(data, control)
        return verify(data["provider"], data["model"], live=True, control=control)
    finally:
        with live.lock:
            live.worker = None


def commands(sub):
    actions = sub.add_parser("setup", help="inspect and test provider setup").add_subparsers(required=True)
    actions.add_parser("detect").set_defaults(run=lambda a: detect())
    p = actions.add_parser("verify")
    p.add_argument("--provider", choices=PROVIDERS, required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--live", action="store_true")
    p.set_defaults(run=lambda a: verify(a.provider, a.model, a.repeats, live=a.live))
    p = actions.add_parser("wizard", help="inspect providers and save two default series contenders")
    p.add_argument("--workspace", type=Path, default=Path("runs/ui"))
    for name in ("a", "b"):
        p.add_argument("--" + name, nargs=2, metavar=("PROVIDER", "MODEL"), required=True)
    p.set_defaults(
        run=lambda a: dict(items=detect(), **save(a.workspace, [contender(*a.a), contender(*a.b)]))
    )
