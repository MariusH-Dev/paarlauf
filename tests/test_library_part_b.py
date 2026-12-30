"""Oracles for visual, interactive and data-processing tasks, using only Python."""

import csv
import io
import itertools
import json
import math
import statistics
import unittest
from collections import Counter
from pathlib import Path


def clear(rows):
    rest = [r for r in rows if "0" in r]
    count = len(rows) - len(rest)
    return [count, ["0" * len(rows[0]) for _ in range(count)] + rest]


def overlap(value):
    (x, y, w, h), (a, b, u, v) = value
    return max(0, min(x + w, a + u) - max(x, a)) * max(0, min(y + h, b + v) - max(y, b))


def winner(board):
    lines = board + ["".join(col) for col in zip(*board, strict=True)]
    lines += ["".join(row[i] for i, row in enumerate(b)) for b in (board, board[::-1])]
    winners = [c for c in "XO" if c * len(board) in lines]
    return "".join(winners) or "-"


def maze(rows):
    cells = {(x, y): c for y, row in enumerate(rows) for x, c in enumerate(row)}
    current = {(p, False) for p, c in cells.items() if c == "S"}
    for step in range(2 * len(cells)):
        if any(cells[p] == "Z" for p, _ in current):
            return step
        previous = current.copy()
        for (x, y), key in previous:
            for p in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                cell = cells.get(p, "#")
                if cell != "#" and (cell != "T" or key):
                    current.add((p, key or cell == "K"))
        if current == previous:
            break
    return -1


def push(value):
    line, moves = value
    pos = line.index("@")
    grid = list(line.replace("@", "."))
    for cmd in moves:
        d = 1 if cmd == "R" else -1
        new = pos + d
        if grid[new] == "o" and grid[new + d] == ".":
            grid[new + d], grid[new] = "o", "."
        if grid[new] == ".":
            pos = new
    grid[pos] = "@"
    return "".join(grid)


def dice(value):
    count, sides, total = value
    rolls = itertools.product(range(1, sides + 1), repeat=count)
    return sum(sum(row) == total for row in rolls)


def palette(value):
    colors, indices, offset = value
    return [colors[(i + offset) % len(colors)] if i else None for i in indices]


def plasma(value):
    width, height, t = value
    wave = [0, 1, 2, 1, 0, -1, -2, -1]
    return [[4 + wave[(x + t) % 8] + wave[(2 * y - t) % 8] for x in range(width)] for y in range(height)]


def sine(value):
    length, amplitude = value
    return [math.floor(amplitude * math.sin(math.tau * i / length) + 0.5) for i in range(length)]


def bounce(value):
    edge, time = value
    position, direction = 0, 1
    for _ in range(time):
        position += direction
        if position in (0, edge):
            direction *= -1
    return [position, direction]


def planes(pixels):
    return [sum((pixel >> bit & 1) << (7 - i) for i, pixel in enumerate(pixels)) for bit in (0, 1)]


def wrap(value):
    width, gap, items = value
    lines = []
    for item in items:
        if not lines or sum(lines[-1]) + gap * len(lines[-1]) + item > width:
            lines.append([])
        lines[-1].append(item)
    return lines


def truncate(value):
    text, limit = value
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…" if limit else ""


def focus(rows):
    visible = [
        i for i, (tab, hidden, disabled) in enumerate(rows) if tab >= 0 and not hidden and not disabled
    ]
    return sorted(visible, key=lambda i: rows[i][0] or math.inf)


def contrast(value):
    def luminance(rgb):
        srgb = [c / 255 for c in rgb]
        linear = [n / 12.92 if n <= 0.04045 else ((n + 0.055) / 1.055) ** 2.4 for n in srgb]
        return sum(a * b for a, b in zip(linear, [0.2126, 0.7152, 0.0722], strict=True))

    a, b = sorted(map(luminance, value))
    return math.floor(100 * (b + 0.05) / (a + 0.05) + 0.5)


def tabs(value):
    order, moves = value
    order = order[:]
    for name, pos in moves:
        if name in order:
            order.remove(name)
            order.insert(max(pos, 0), name)
    return order


def hit(value):
    (x, y), boxes = value
    return max(
        ((layer, i) for i, (a, b, w, h, layer) in enumerate(boxes) if a <= x < a + w and b <= y < b + h),
        default=(0, -1),
    )[1]


def denoise(rows):
    return [
        [
            statistics.median_low(
                [
                    v
                    for j, r in enumerate(rows)
                    for i, v in enumerate(r)
                    if abs(x - i) <= 1 and abs(y - j) <= 1
                ]
            )
            for x in range(len(row))
        ]
        for y, row in enumerate(rows)
    ]


def histogram(pixels):
    counts = Counter(p // 64 for p in pixels)
    return [counts[i] for i in range(4)]


def composite(value):
    (r, g, b, alpha), bg = value
    return [(x * alpha + y * (255 - alpha) + 127) // 255 for x, y in zip([r, g, b], bg, strict=True)]


def edges(rows):
    return [
        [abs(row[x + 1] - p) + abs(rows[y + 1][x] - p) for x, p in enumerate(row[:-1])]
        for y, row in enumerate(rows[:-1])
    ]


def dither(rows):
    matrix = [[0, 2], [3, 1]]
    return [
        "".join("1" if p >= matrix[y % 2][x % 2] * 64 + 32 else "0" for x, p in enumerate(row))
        for y, row in enumerate(rows)
    ]


def resample(samples):
    result = []
    for x, y in zip(samples, samples[1:], strict=False):
        result.extend([x, (x + y) // 2])
    return result + samples[-1:]


def levels(samples):
    if not samples:
        return [0, 0]
    return [max(map(abs, samples)), math.isqrt(sum(x * x for x in samples) // len(samples))]


def crossings(samples):
    nonzero = list(filter(bool, samples))
    return sum(a * b < 0 for a, b in zip(nonzero, nonzero[1:], strict=False))


def attacks(value):
    threshold, distance, samples = value
    found = []
    previous = 0
    for i, x in enumerate(samples):
        if previous < threshold <= abs(x) and (not found or i - found[-1] >= distance):
            found.append(i)
        previous = abs(x)
    return found


def echo(value):
    samples, lag = value
    if not samples:
        return []
    return [
        max(-128, min(127, a + b // 2))
        for a, b in zip(samples + [0] * lag, [0] * lag + samples, strict=True)
    ]


def encode(fields):
    out = io.StringIO()
    csv.writer(out).writerow(fields)
    return out.getvalue()[:-2]


def diff(value):
    left, right = value
    return sorted(
        k
        for k in left.keys() | right.keys()
        if k not in left
        or k not in right
        or json.dumps(left[k], sort_keys=True) != json.dumps(right[k], sort_keys=True)
    )


def schema(values):
    types = {
        str: "string",
        int: "number",
        float: "number",
        bool: "boolean",
        list: "array",
        dict: "object",
        type(None): "null",
    }
    return sorted({types[type(v)] for v in values})


def group(rows):
    return [
        [key, list(dict.fromkeys(val for k, val in rows if k == key))]
        for key in dict.fromkeys(k for k, _ in rows)
    ]


def fill(rows):
    seen = {}
    result = []
    for row in rows:
        seen.update((i, value) for i, value in enumerate(row) if value is not None)
        result.append([seen.get(i) for i in range(len(row))])
    return result


def trace(events):
    seen = set()
    pending = set()
    for cmd, key in events:
        if cmd == "call":
            if key in seen:
                return False
            seen.add(key)
            pending.add(key)
        elif key in pending:
            pending.remove(key)
        else:
            return False
    return not pending


def critical(jobs):
    finished = []
    for length, dependencies in jobs:
        finished.append(length + max((finished[i] for i in dependencies), default=0))
    return max(finished, default=0)


def retry(value):
    initial, cap, attempts, results = value
    times = []
    elapsed = 0
    for i, status in enumerate(results[:attempts]):
        times.append(elapsed)
        if status != "infra":
            break
        elapsed += min(cap, initial * 2**i)
    return times


def context(value):
    limit, lengths = value
    if sum(lengths[:1]) > limit:
        return None
    return next(
        [0] + list(range(i, len(lengths)))
        for i in range(1, len(lengths) + 1)
        if lengths[0] + sum(lengths[i:]) <= limit
    )


def approvals(events):
    allowed = set()
    accepted = []
    for i, (cmd, ref) in enumerate(events):
        if cmd == "allow":
            allowed.add(ref)
        elif cmd == "cancel":
            allowed.discard(ref)
        elif ref in allowed:
            accepted.append(i)
            allowed.remove(ref)
    return accepted


def batch(value):
    cap, sizes = value
    if max(sizes, default=0) > cap:
        return None
    for count in range(len(sizes) + 1):
        for assignment in itertools.product(range(count), repeat=len(sizes)):
            totals = [0] * count
            for i, size in zip(assignment, sizes, strict=True):
                totals[i] += size
            if max(totals, default=0) <= cap:
                return count


def links(value):
    start, entries = value
    mapping = dict(entries)
    seen = set()
    while start in mapping:
        if start in seen:
            return None
        seen.add(start)
        start = mapping[start]
    return start


def lookup(value):
    name, lang, lines = value
    for language in [lang, "*"]:
        for key, locale, text in reversed(lines):
            if key == name and locale == language:
                return text


ORACLES = {
    "clear": clear,
    "overlap": overlap,
    "winner": winner,
    "maze": maze,
    "push": push,
    "dice": dice,
    "palette": palette,
    "plasma": plasma,
    "sine": sine,
    "bounce": bounce,
    "planes": planes,
    "wrap": wrap,
    "truncate": truncate,
    "focus": focus,
    "contrast": contrast,
    "tabs": tabs,
    "hit": hit,
    "denoise": denoise,
    "histogram": histogram,
    "composite": composite,
    "edges": edges,
    "dither": dither,
    "resample": resample,
    "levels": levels,
    "crossings": crossings,
    "attacks": attacks,
    "echo": echo,
    "csv": encode,
    "diff": diff,
    "schema": schema,
    "group": group,
    "fill": fill,
    "trace": trace,
    "critical": critical,
    "retry": retry,
    "context": context,
    "approvals": approvals,
    "batch": batch,
    "links": links,
    "lookup": lookup,
}


class InteractiveTasks(unittest.TestCase):
    def test_examples(self):
        path = Path(__file__).parents[1] / "paarlauf" / "web" / "library" / "part-b.json"
        tasks = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual({t["id"] for t in tasks}, {"b-" + key for key in ORACLES})
        for task in tasks:
            with self.subTest(task=task["id"]):
                for case in task["checks"]:
                    result = ORACLES[task["id"][2:]](case["input"])
                    self.assertEqual(json.dumps(result), json.dumps(case["expected"]), case)
