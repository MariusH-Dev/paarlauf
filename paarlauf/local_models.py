"""Text-only LM Studio and Ollama adapters for trusted local inference servers."""

import json
import math
import re
import sys
import time
from pathlib import Path

from .loopback import ENDPOINTS
from .process import run_process
from .report import number, require
from .runner import Stopped


def valid_model(name):
    return (
        isinstance(name, str)
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./:@+-]{0,255}", name)
        and ".." not in name
        and "//" not in name
        and not name.lower().endswith((":cloud", "-cloud"))
    )


def query(provider, payload, deadline, control):
    require(isinstance(provider, str) and provider in ENDPOINTS, "local provider")
    command = [sys.executable, "-I", str(Path(__file__).with_name("loopback.py")), provider]
    if deadline == math.inf and payload is not None:
        command.append("--no-timeout")
    status, output = run_process(command, json.dumps(payload).encode(), deadline, control)
    require(status == 0, "local server")
    response = json.loads(output)
    require(isinstance(response, dict) and "error" not in response, "local response")
    return response


def models(provider, control=lambda: None):
    try:
        rows = query(provider, None, time.monotonic() + 3, control).get("models")
        require(isinstance(rows, list), "local catalog")
        names = []
        for row in rows:
            if not isinstance(row, dict) or row.get("remote_host") or row.get("remote_model"):
                continue
            if provider == "lmstudio" and row.get("type") != "llm":
                continue
            name = row.get("key" if provider == "lmstudio" else "name")
            if valid_model(name):
                names.append(name)
        return sorted(set(names))[:500]
    except Stopped as exc:
        if str(exc) != "timeout":
            raise
        raise ValueError("local server unavailable") from None
    except (OSError, ValueError, RecursionError):
        raise ValueError("local server unavailable") from None


def invoke(prompt, system, provider, model, deadline, control, *, timing=None):
    require(valid_model(model), "local model")
    payload = dict(
        model=model,
        stream=timing is not None,
        messages=[
            dict(role="system", content=system),
            dict(role="user", content=json.dumps(prompt, ensure_ascii=False)),
        ],
    )
    if timing is not None and provider == "lmstudio":
        payload["stream_options"] = {"include_usage": True}
    started = time.monotonic()
    data = query(provider, payload, deadline, control)
    elapsed = time.monotonic() - started
    require(data.get("model") == model, "local model identity")
    if provider == "lmstudio":
        choices = data.get("choices")
        require(
            isinstance(choices, list)
            and len(choices) == 1
            and isinstance(choices[0], dict)
            and choices[0].get("finish_reason") == "stop",
            "local completion",
        )
        message, usage = choices[0].get("message"), data.get("usage")
        require(isinstance(usage, dict), "local usage")
        counts = (usage.get("prompt_tokens"), usage.get("completion_tokens"))
    else:
        require(data.get("done") is True and data.get("done_reason", "stop") == "stop", "local completion")
        message = data.get("message")
        counts = (data.get("prompt_eval_count"), data.get("eval_count"))
    require(
        isinstance(message, dict)
        and message.get("role") == "assistant"
        and not message.get("tool_calls")
        and not message.get("function_call")
        and isinstance(message.get("content"), str)
        and message["content"].strip(),
        "local answer",
    )
    for count in counts:
        number(count, "local tokens", integer=True)
    if timing is not None:

        def reading(key):
            value = data.get(key)
            if type(value) in (float, int) and 0 <= value < 1e20 and math.isfinite(value):
                return value
            return None

        if type(data.get("stream_bytes")) is int and data["stream_bytes"] >= 0:
            timing["stream_bytes"] = data["stream_bytes"]
        load = reading("load_duration")
        duration = reading("eval_duration")
        timing.update(
            overall_tokens_s=counts[1] / elapsed if elapsed > 0 else None,
            ttft_s=reading("ttft_s"),
            load_s=load / 1e9 if load is not None else None,
            tokens_s=counts[1] * 1e9 / duration if duration and duration >= 1 else None,
        )
    return message["content"], sum(counts)
