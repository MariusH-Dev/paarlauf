"""Codex exec adapter. Keep usage in tokens, without fabricating a price or delivered model."""

import json
import os
import re
from pathlib import Path

from .process import cli_version, run_process
from .report import number, require


def models():
    """Only public selector IDs from the local CLI cache. Never contact an account."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    path = home / "models_cache.json"
    try:
        if not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
            return []
        rows = json.loads(path.read_bytes())["models"]
        if not isinstance(rows, list):
            return []
        ids = [
            row["slug"]
            for row in rows
            if isinstance(row, dict)
            and row.get("visibility") == "list"
            and isinstance(row.get("slug"), str)
            and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,127}", row["slug"])
        ]
        return list(dict.fromkeys(ids))[:100]
    except (OSError, ValueError, RecursionError, KeyError, TypeError):
        return []


def version():
    return cli_version("codex", "Codex")


def parse_events(output):
    message = usage = None
    for line in output.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        require(isinstance(event, dict) and usage is None, "Codex event")
        kind = event.get("type")
        if kind in ("thread.started", "turn.started"):
            continue
        if kind == "turn.completed":
            usage = event.get("usage")
            require(isinstance(usage, dict), "Codex usage")
            continue
        require(kind in ("item.started", "item.updated", "item.completed"), "Codex turn")
        item = event.get("item")
        require(
            isinstance(item, dict) and item.get("type") in ("agent_message", "reasoning"),
            "text-only Codex item",
        )
        if kind == "item.completed" and item["type"] == "agent_message":
            message = item.get("text")
    require(isinstance(message, str) and message.strip() and usage is not None, "Codex response")
    # Cache reads and reasoning are subsets of the input and output totals.
    counts = [usage.get(k) for k in ("input_tokens", "output_tokens")]
    for count in counts:
        number(count, "Codex tokens", integer=True)
    return message, sum(counts)


def invoke(prompt, system, model, effort, deadline, control):
    command = [
        "codex",
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "--json",
        "--model",
        model,
        "-c",
        'web_search="disabled"',
        "-c",
        "project_doc_max_bytes=0",
        "-c",
        "model_reasoning_effort=" + json.dumps(effort),
    ]
    for feature in (
        "shell_tool",
        "unified_exec",
        "apps",
        "plugins",
        "hooks",
        "multi_agent",
        "multi_agent_v2",
        "shell_snapshot",
        "memories",
    ):
        command.extend(["--disable", feature])
    payload = (system + "\n" + json.dumps(prompt, ensure_ascii=False)).encode()
    status, output = run_process(command + ["-"], payload, deadline, control, stream="codex")
    require(status == 0, "Codex exit")
    return parse_events(output)
