"""Small HTTP client run in a cancellable child process. No proxies or redirects."""

import http.client
import json
import sys
import time

ENDPOINTS = {
    "lmstudio": (1234, "/api/v1/models", "/v1/chat/completions"),
    "ollama": (11434, "/api/tags", "/api/chat"),
}
LIMIT = 2 * 1024 * 1024
STREAM_LIMIT = 32 * 1024 * 1024  # Includes per-token event framing.


def collect(response, provider, start):
    """Read bounded SSE or NDJSON without forwarding reasoning or tool requests."""
    chunks = []
    remaining = STREAM_LIMIT
    answer_left = LIMIT
    model = ttft = usage = finish = final = None
    while True:
        line = response.readline(min(remaining, LIMIT) + 1)
        if not line:
            break
        remaining -= len(line)
        if remaining < 0 or len(line) > LIMIT:
            raise ValueError("stream size")
        line = line.strip()
        if not line or line.startswith(b":"):
            continue
        if provider == "lmstudio":
            if not line.startswith(b"data:"):
                raise ValueError("event")
            line = line[5:].strip()
            if line == b"[DONE]":
                break
        row = json.loads(line)
        if not isinstance(row, dict) or "error" in row or final is not None:
            raise ValueError("stream event")
        if model is None:
            model = row.get("model")
        if not model or model != row.get("model"):
            raise ValueError("stream model")
        if provider == "lmstudio":
            if row.get("usage") is not None:
                usage = row["usage"]
            choices = row.get("choices")
            if choices == [] and usage is not None:
                continue
            if (
                not isinstance(choices, list)
                or len(choices) != 1
                or not isinstance(choices[0], dict)
                or finish is not None
            ):
                raise ValueError("stream choices")
            delta = choices[0].get("delta", {})
            finish = choices[0].get("finish_reason")
        else:
            delta = row.get("message", {})
            if row.get("done") is True:
                final = {
                    k: row.get(k)
                    for k in ("done", "eval_duration", "load_duration", "eval_count", "prompt_eval_count")
                }
                final["done_reason"] = row.get("done_reason", "stop")
        if (
            not isinstance(delta, dict)
            or delta.get("role", "assistant") != "assistant"
            or delta.get("tool_calls")
            or delta.get("function_call")
        ):
            raise ValueError("stream message")
        content = delta.get("content")
        if content is not None and not isinstance(content, str):
            raise ValueError("stream text")
        if content:
            answer_left -= len(content.encode())
            if answer_left < 0:
                raise ValueError("response size")
            if ttft is None:
                ttft = time.monotonic() - start
            chunks.append(content)
    metrics = dict(ttft_s=ttft, stream_bytes=STREAM_LIMIT - remaining)
    message = dict(role="assistant", content="".join(chunks))
    if provider == "lmstudio":
        return dict(
            model=model, choices=[dict(message=message, finish_reason=finish)], usage=usage, **metrics
        )
    if final is None:
        raise ValueError("incomplete stream")
    return dict(final, model=model, message=message, **metrics)


def request(provider, payload, *, timeout=300):
    port, listing, chat = ENDPOINTS[provider]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        start = time.monotonic()
        if payload is None:
            conn.request("GET", listing)
        else:
            conn.request("POST", chat, json.dumps(payload).encode(), {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("local server")
        if payload and payload.get("stream"):
            return json.dumps(collect(response, provider, start), allow_nan=False).encode()
        data = response.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError("response size")
        return data
    finally:
        conn.close()


if __name__ == "__main__":
    # The parent still polls for cancellation while the model is working.
    timeout = None if sys.argv[2:] == ["--no-timeout"] else 300
    sys.stdout.buffer.write(request(sys.argv[1], json.load(sys.stdin), timeout=timeout))
