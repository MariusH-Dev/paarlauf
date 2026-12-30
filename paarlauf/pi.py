"""Pi print mode with explicit provider, no project context and no tools."""

import json
import re

from .process import cli_version, run_process
from .report import number, require


def valid_model(name):
    return (
        isinstance(name, str)
        and re.fullmatch(r"[a-zA-Z0-9][\w.-]{0,62}/[a-zA-Z0-9][\w./-]{0,190}", name, flags=re.ASCII)
        and ".." not in name
        and "//" not in name
    )


def version():
    return "pi " + cli_version("pi", "Pi")


def invoke(prompt, system, model, deadline, control):
    require(valid_model(model), "Pi model")
    provider, name = model.split("/", 1)
    command = [
        "pi",
        "--print",
        "--mode",
        "json",
        "--offline",
        "--no-session",
        "--no-tools",
        "--no-extensions",
        "--no-mcp",
        "--no-skills",
        "--no-prompt-templates",
        "--no-context-files",
        "--no-approve",
        "--provider",
        provider,
        "--model",
        name,
        "--system-prompt",
        system,
    ]
    status, output = run_process(
        command, json.dumps(prompt, ensure_ascii=False).encode(), deadline, control, stream="pi"
    )
    require(status == 0, "Pi exit")
    reply = None
    for line in output.splitlines():
        event = json.loads(line)
        require(
            isinstance(event, dict) and not str(event.get("type")).startswith("tool_execution"), "Pi event"
        )
        if event.get("type") == "message_end":
            message = event.get("message")
            require(
                isinstance(message, dict) and message.get("role") in ("user", "assistant"), "Pi message"
            )
            if message["role"] == "assistant":
                require(reply is None, "single Pi answer")
                reply = message
    require(
        reply
        and reply.get("stopReason") == "stop"
        and reply.get("provider") == provider
        and reply.get("model") == name,
        "Pi completion",
    )
    blocks = reply.get("content")
    require(
        isinstance(blocks, list)
        and all(isinstance(b, dict) and b.get("type") in ("text", "thinking") for b in blocks),
        "Pi text",
    )
    text = "".join(b["text"] for b in blocks if b["type"] == "text" and isinstance(b.get("text"), str))
    usage = reply.get("usage")
    require(text.strip() and isinstance(usage, dict), "Pi result")
    number(usage.get("totalTokens"), "Pi tokens", integer=True)
    return text, usage["totalTokens"]
