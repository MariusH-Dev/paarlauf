"""Claude Code text-only adapter."""

import json

from . import analyzer, terminal
from .process import cli_version, run_process
from .report import number, require


def version():
    return cli_version("claude", "Claude Code")


def invoke(prompt, system, model, effort, remaining, deadline, control):
    command = [
        "claude",
        "--setting-sources",
        "",
        "--print",
        "--tools",
        "",
        "--strict-mcp-config",
        "--mcp-config",
        '{"mcpServers":{}}',
        "--no-session-persistence",
        "--disable-slash-commands",
        "--permission-mode",
        "dontAsk",
        "--system-prompt",
        system,
        "--output-format",
        "json",
        "--model",
        model,
        "--effort",
        effort,
    ]
    if remaining is not None:
        command.extend(["--max-budget-usd", str(remaining)])
    payload = json.dumps(prompt, ensure_ascii=False).encode()
    if terminal.active():
        command[command.index("json")] = "stream-json"
        command.extend(["--verbose", "--include-partial-messages"])
        with analyzer.endpoint() as url:
            status, output = run_process(
                command, payload, deadline, control, stream="claude", claude_url=url
            )
        events = (json.loads(line) for line in output.splitlines() if line.strip())
        results = [e for e in events if isinstance(e, dict) and e.get("type") == "result"]
        require(len(results) == 1, "Claude result")
        result = results[0]
    else:
        with analyzer.endpoint() as url:
            status, output = run_process(command, payload, deadline, control, claude_url=url)
        result = json.loads(output)
    require(isinstance(result, dict), "Claude response")
    if status:
        result["is_error"] = True
    return result


def measure(response, call):
    cost = response.get("total_cost_usd")
    number(cost, "Claude cost")
    call["cost_usd"] = cost
    usage = response.get("usage")
    require(isinstance(usage, dict), "Claude usage")
    counts = [
        usage.get(k)
        for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    ]
    for count in counts:
        number(count, "Claude tokens", integer=True)
    call["tokens"] = sum(counts)
    models = response.get("modelUsage")
    require(isinstance(models, dict) and len(models) == 1, "single model")
    model = next(iter(models))
    require(isinstance(model, str) and model.strip(), "delivered model")
    call["model"] = model
