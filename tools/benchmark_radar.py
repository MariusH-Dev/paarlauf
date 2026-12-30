"""Read public GitHub repository metadata for human review."""

import json
import os
import re
from datetime import UTC, datetime, timedelta
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode

WATCH = (
    "SWE-bench/SWE-bench",
    "harbor-framework/terminal-bench-2",
    "harbor-framework/harbor",
    "eval-sys/mcpmark",
    "scaleapi/SWE-bench_Pro-os",
    "SWE-Perf/SWE-Perf",
    "openai/mle-bench",
    "StonyBrookNLP/appworld",
    "sierra-research/tau2-bench",
    "scaleapi/mcp-atlas",
    "web-arena-x/webarena",
    "web-arena-x/visualwebarena",
    "xlang-ai/OSWorld-V2",
    "texttron/BrowseComp-Plus",
    "NVIDIA/RULER",
    "openai/simple-evals",
)
TOPICS = (
    ("MCP", "tool use"),
    ("multi-turn", "browser agent"),
    ("SWE", "terminal agent"),
    ("multimodal", "computer use"),
    ("long context", "deep research"),
    ("code efficiency", "coding agent"),
)
LIMIT = 10
MAX_BYTES = 1_000_000
ERRORS = (OSError, HTTPException, ValueError, RecursionError)


def fetch(path):
    headers = {
        "User-Agent": "benchmark-radar",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2026-03-10",
    }
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    # One fixed origin. Do not follow redirects, pagination or links in returned metadata.
    connection = HTTPSConnection("api.github.com", timeout=10)
    try:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("unexpected HTTP status")
        body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError("metadata exceeds size limit")
        return json.loads(body)
    finally:
        connection.close()


def repository(data, now, expected=None):
    if (
        not isinstance(data, dict)
        or data.get("private") is not False
        or data.get("visibility", "public") != "public"
        or not isinstance(data.get("archived"), bool)
    ):
        raise ValueError("expected public repository")
    name = data.get("full_name")
    if (
        not isinstance(name, str)
        or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_.-]{1,100}", name)
        or name.endswith(("/.", "/.."))
    ):
        raise ValueError("invalid repository name")
    if expected and name.lower() != expected.lower():
        raise ValueError("unexpected repository")
    if not expected and (data["archived"] or data.get("fork") is not False):
        raise ValueError("unexpected search result")
    stamp = data.get("pushed_at")
    if not isinstance(stamp, str):
        raise ValueError("missing push date")
    pushed = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    if pushed > now + timedelta(minutes=5):
        raise ValueError("future push date")
    marker = " · recent" if pushed >= now - timedelta(days=8) else ""
    if data["archived"]:
        marker += " · archived"
    # Render only the validated slug and a freshly formatted date.
    return name.lower(), f"- [`{name}`](https://github.com/{name}) · {pushed:%Y-%m-%d %H:%M} UTC{marker}"


def report(now, read):
    lines = ["## Watched repositories", "", "Last push (recent = past eight days).", ""]
    errors = []
    seen = {name.lower() for name in WATCH}
    for name in WATCH:
        try:
            _, row = repository(read("/repos/" + name), now, name)
            lines.append(row)
        except ERRORS:
            errors.append(f"{name} · unavailable or invalid metadata")

    # Date ordinal 1 was a Monday. The cycle continues across year boundaries.
    week = (now.date().toordinal() - 1) // 7
    since = now.date() - timedelta(days=49)
    lines.extend(
        [
            "",
            "## Unreviewed search leads",
            "",
            f"First {LIMIT} by update per topic, pushed since {since}. "
            "Known repositories and duplicates omitted. No quality assessment.",
        ]
    )
    for topic in TOPICS[week % len(TOPICS)]:
        lines.extend(["", f"### {topic}", ""])
        query = f'"{topic}" benchmark is:public archived:false pushed:>={since}'
        params = urlencode(dict(q=query, sort="updated", order="desc", per_page=LIMIT))
        try:
            result = read("/search/repositories?" + params)
            if not isinstance(result, dict) or not isinstance(result.get("items"), list):
                raise ValueError("invalid result")
        except ERRORS:
            errors.append(f"{topic} · search unavailable")
            continue
        items = result["items"]
        total = result.get("total_count")
        if (
            result.get("incomplete_results") is not False
            or type(total) is not int
            or total < 0
            or len(items) != min(total, LIMIT)
        ):
            errors.append(f"{topic} · incomplete search response")
        count = 0
        for item in items[:LIMIT]:
            try:
                key, row = repository(item, now)
            except ValueError:
                errors.append(f"{topic} · invalid search entry")
                continue
            if key not in seen:
                seen.add(key)
                lines.append(row)
                count += 1
        if not count:
            lines.append("No additional valid entries in this sample.")

    heading = [f"# Benchmark radar · {now:%Y-%m-%d} UTC", ""]
    if errors:
        heading.extend(["**Incomplete. Review failed checks before using these results.**", ""])
        heading.extend(f"- {error}" for error in errors)
        heading.append("")
    return "\n".join(heading + lines) + "\n", int(bool(errors))


def main():
    summary, code = report(datetime.now(UTC), fetch)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as output:
            output.write(summary)
    else:
        print(summary, end="")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
