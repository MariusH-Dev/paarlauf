"""Small independent oracles for the engineering practice cases. No JS execution."""

import fnmatch
import json
import math
import re
import unittest
import zlib
from itertools import combinations, groupby
from pathlib import Path
from statistics import median


def midpoint(values):
    if values:
        value = median(values)
        return int(value) if int(value) == value else value


def utc(value):
    hour, minute, offset = value
    day, time = divmod(hour * 60 + minute - offset, 1440)
    return [day, time // 60, time % 60]


def viewport(value):
    count, row, scroll, height = value
    return [i for i in range(count) if height and i * row < scroll + height and (i + 1) * row > scroll]


def limiter(value):
    size, limit, times = value
    accepted = []
    for i, t in enumerate(times):
        if sum(times[j] > t - size for j in accepted) < limit:
            accepted.append(i)
    return accepted


def streak(values):
    return sum(len(list(run)) ** 2 for hit, run in groupby(values) if hit)


def water(values):
    return sum(min(max(values[: i + 1]), max(values[i:])) - h for i, h in enumerate(values))


def rectangle(rows):
    if not rows:
        return 0
    return max(
        (
            (right - left) * (bottom - top)
            for top, bottom in combinations(range(len(rows) + 1), 2)
            for left, right in combinations(range(len(rows[0]) + 1), 2)
            if all("0" not in row[left:right] for row in rows[top:bottom])
        ),
        default=0,
    )


def increasing(values):
    for k in range(len(values), 0, -1):
        count = sum(all(a < b for a, b in zip(xs, xs[1:], strict=False)) for xs in combinations(values, k))
        if count:
            return [k, count]
    return [0, 0]


def partition(values):
    return min(
        abs(sum(values) - 2 * sum(xs)) for k in range(len(values) + 1) for xs in combinations(values, k)
    )


def min_width(value):
    xs, goal = value
    return min((j - i for i, j in combinations(range(len(xs) + 1), 2) if sum(xs[i:j]) >= goal), default=-1)


def sparse(value):
    size, cells, vector = value
    return [sum(weight * vector[col] for row, col, weight in cells if row == i) for i in range(size)]


def spool(value):
    rate, batches = value
    queue = peak = 0
    for incoming in batches:
        queue = max(0, queue - rate) + incoming
        peak = max(peak, queue)
    return [peak, max(0, queue - rate)]


def ternary(n):
    if -1 <= n <= 1:
        return {-1: "-", 0: "0", 1: "+"}[n]
    return ternary((n + 1) // 3) + ternary((n + 1) % 3 - 1)


def column(n):
    return column((n - 1) // 26) + chr(65 + (n - 1) % 26) if n else ""


def pivot(rows):
    keys = sorted({key for key, *_ in rows})
    cols = sorted({col for _, col, _ in rows})
    return [[key, *[sum(v for k, c, v in rows if (k, c) == (key, col)) for col in cols]] for key in keys]


def join(value):
    left, right = value
    return [[k, a, b] for k, a in left for b in ([b for j, b in right if j == k] or [None])]


def sessions(times):
    result = []
    for t in sorted(times):
        if not result or t - result[-1][1] > 30:
            result.append([t, t, 1])
        else:
            result[-1][1] = t
            result[-1][2] += 1
    return result


def quota(value):
    seats, votes = value
    total = sum(votes)
    numbers = [divmod(seats * n, total) for n in votes]
    order = sorted(range(len(votes)), key=lambda i: -numbers[i][1])
    extra = seats - sum(a for a, _ in numbers)
    return [a + int(i in order[:extra]) for i, (a, _) in enumerate(numbers)]


def rgba(s):
    if re.fullmatch(r"#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})", s, re.I):
        raw = "".join(c * 2 for c in s[1:]) if len(s) <= 5 else s[1:]
        return list(bytes.fromhex(raw.ljust(8, "f")))


def arithmetic(s):
    if re.fullmatch(r"[0-9]+(?:[+*][0-9]+)*", s):
        return sum(math.prod(map(int, term.split("*"))) for term in s.split("+"))


def size_bytes(s):
    m = re.fullmatch(r"([0-9]+)(B|kB|MB|KiB|MiB)", s)
    if m:
        return int(m[1]) * {"B": 1, "kB": 1000, "MB": 10**6, "KiB": 1024, "MiB": 2**20}[m[2]]


def roman(n):
    answer = ""
    for unit, digit in [
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    ]:
        count, n = divmod(n, unit)
        answer += digit * count
    return answer


def priority(value):
    plan, severity, outage = value
    if outage:
        return 0
    if severity == "kritisch":
        return 1
    if plan == "Plus":
        return 2
    return 3


def region(value):
    region, tag = value
    if tag == "Vorschau":
        return "P"
    return {"Nord": "B", "Süd": "C", "West": "B", "Ost": "D"}.get(region, "A")


def features(value):
    role, active = value
    flags = {"Gast": "L", "Autor": "LS", "Admin": "LSX"}
    return flags[role] if active else ""


ORACLES = {
    "median": midpoint,
    "utc": utc,
    "viewport": viewport,
    "limiter": limiter,
    "log-filter": lambda x: [m for level, m in x[1] if level >= x[0] and m.strip()],
    "thermostat": lambda x: x[0] if 18 <= x[1] <= 22 else x[1] < 18,
    "streak": streak,
    "water": water,
    "rectangle": rectangle,
    "increasing": increasing,
    "polygon": lambda ps: abs(
        sum(x * b - y * a for (x, y), (a, b) in zip(ps, ps[1:] + ps[:1], strict=True))
    ),
    "partition": partition,
    "min-width": min_width,
    "crc": lambda chunks: zlib.crc32(bytes(x for chunk in chunks for x in chunk)),
    "chunk-search": lambda x: "".join(x[0]).find(x[1]),
    "window-max": lambda x: [max(x[0][i : i + x[1]]) for i in range(len(x[0]) - x[1] + 1)],
    "sparse": sparse,
    "missing": lambda xs: next(iter(set(range(len(xs) + 1)) - set(xs))),
    "spool": spool,
    "priority": priority,
    "region": region,
    "features": features,
    "ternary": ternary,
    "bit-reverse": lambda n: int(f"{n:08b}"[::-1], 2),
    "column": column,
    "pivot": pivot,
    "join": join,
    "sessions": sessions,
    "quota": quota,
    "rgba": rgba,
    "wildcard": lambda pair: fnmatch.fnmatchcase(pair[0], pair[1]),
    "arithmetic": arithmetic,
    "size-bytes": size_bytes,
    "roman": lambda s: next((n for n in range(1, 4000) if roman(n) == s), None),
    "line-endings": lambda s: re.split(r"\r\n|\n|\r", s),
}


class EngineeringTasks(unittest.TestCase):
    def test_examples(self):
        path = Path(__file__).parents[1] / "paarlauf" / "web" / "library" / "part-a.json"
        tasks = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual({t["id"] for t in tasks}, ORACLES.keys())
        for task in tasks:
            with self.subTest(task=task["id"]):
                for case in task["checks"]:
                    result = ORACLES[task["id"]](case["input"])
                    self.assertEqual(json.dumps(result), json.dumps(case["expected"]), case)

    def test_examples_expose_each_debugging_bug(self):
        # Port only the faulty decisions, never run starters or submissions on the host.
        def faulty_median(values):
            xs = sorted(values, key=str)
            if xs:
                return (xs[(len(xs) - 1) // 2] + xs[len(xs) // 2]) / 2

        def faulty_viewport(value):
            count, row, scroll, height = value
            return [i for i in range(count) if scroll // row <= i <= (scroll + height) // row]

        faulty = {
            "median": faulty_median,
            "utc": lambda x: [math.trunc((60 * x[0] + x[1] - x[2]) / 1440), *utc(x)[1:]],
            "viewport": faulty_viewport,
            "limiter": lambda x: limiter([x[0] + 1, *x[1:]]),
        }
        path = Path(__file__).parents[1] / "paarlauf" / "web" / "library" / "part-a.json"
        for task in json.loads(path.read_text(encoding="utf-8")):
            if task["category"] == "Debugging":
                buggy = faulty[task["id"]]
                self.assertTrue(any(buggy(c["input"]) != c["expected"] for c in task["checks"]), task["id"])
