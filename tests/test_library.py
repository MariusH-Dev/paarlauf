"""Independent check oracles for the original Paarlauf tasks. No starter runs here."""

import csv
import json
import re
import tempfile
import unittest
from collections import Counter
from datetime import date
from decimal import Decimal
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from unittest.mock import patch

from paarlauf.ui_live import Live


def valid_date(value):
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def max_window(value):
    xs, width = value
    if 1 <= width <= len(xs):
        return max(sum(xs[i : i + width]) for i in range(len(xs) - width + 1))


def latest(values):
    return [
        max((row for row in reversed(values) if row[0] == key), key=lambda row: row[1])
        for key in sorted({row[0] for row in values})
    ]


def frequencies(values):
    return [
        [word, count]
        for word, count in Counter(s.strip().lower() for s in values if s.strip()).most_common()
    ]


def duration(value):
    match = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", value, re.ASCII)
    if match and value:
        return sum(
            int(number or 0) * unit for number, unit in zip(match.groups(), (3600, 60, 1), strict=True)
        )


def postfix(tokens):
    stack = []
    for token in tokens:
        if isinstance(token, int):
            stack.append(token)
        elif token in ("+", "-", "*") and len(stack) >= 2:
            right, left = stack.pop(), stack.pop()
            stack.append({"+": left + right, "-": left - right, "*": left * right}[token])
        else:
            return None
    return stack[0] if len(stack) == 1 else None


def route(value):
    n, edges, start, end = value
    distances = [float("inf")] * n
    distances[start] = 0
    for _ in range(n - 1):
        for a, b, cost in edges:
            distances[b] = min(distances[b], distances[a] + cost)
    return distances[end] if distances[end] != float("inf") else None


def build_order(value):
    n, edges = value
    result = []
    while len(result) < n:
        for i in range(n):
            if i not in result and all(a in result for a, b in edges if b == i):
                result.append(i)
                break
        else:
            return None
    return result


@lru_cache(None)
def edit_distance(a, b):
    if not a or not b:
        return len(a or b)
    return min(
        1 + edit_distance(a[1:], b),
        1 + edit_distance(a, b[1:]),
        (a[0] != b[0]) + edit_distance(a[1:], b[1:]),
    )


def min_coins(value):
    coins, total = value
    reachable = {0}
    for count in range(total + 1):
        if total in reachable:
            return count
        reachable = {s + c for s in reachable for c in coins if s + c <= total}


def best_income(entries):
    if not entries:
        return 0
    first, *rest = entries
    compatible = [r for r in rest if r[0] >= first[1] or r[1] <= first[0]]
    return max(best_income(rest), first[2] + best_income(compatible))


def cache(value):
    capacity, keys = value
    order, hits = [], 0
    for key in keys:
        if key in order:
            order.remove(key)
            hits += 1
        order.insert(0, key)
        del order[capacity:]
    return [hits, order]


def flatten(value, path=""):
    if not isinstance(value, (list, dict)):
        return [[path, value]]
    pairs = enumerate(value) if isinstance(value, list) else sorted(value.items())
    return [leaf for k, item in pairs for leaf in flatten(item, path + "/" + str(k))]


def spiral(rows):
    if not rows or not rows[0]:
        return []
    return rows[0] + spiral([list(col) for col in reversed(list(zip(*rows[1:], strict=True)))])


def life(rows):
    live = {(y, x) for y, row in enumerate(rows) for x, ch in enumerate(row) if ch == "1"}
    counts = Counter(
        (y + dy, x + dx) for y, x in live for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy
    )
    return [
        "".join(
            "1" if counts[y, x] == 3 or (counts[y, x] == 2 and (y, x) in live) else "0"
            for x in range(len(row))
        )
        for y, row in enumerate(rows)
    ]


def inventory(events):
    balances = Counter()
    rejected = []
    for i, (name, change) in enumerate(events):
        if balances[name] + change < 0:
            rejected.append(i)
        else:
            balances[name] += change
    return [sorted([k, v] for k, v in balances.items() if v), rejected]


def shopping(values):
    amounts = {}
    for label, amount, unit in values:
        normalized = {"kg": "g", "l": "ml", "EL": "ml"}.get(unit, unit)
        key = label.strip().lower(), normalized
        scale = {"kg": 1000, "l": 1000, "EL": 15}.get(unit, 1)
        amounts[key] = amounts.get(key, 0) + Decimal(str(amount)) * scale
    return [[label, round(value), unit] for (label, unit), value in amounts.items()]


def intervals(values):
    minutes = [any(a <= m < b for a, b in values) for m in range(1440)]
    spans = [len(list(run)) for active, run in groupby(minutes) if active]
    return [sum(spans), max(spans, default=0), len(spans)]


def pack(row):
    result = []
    for digit, run in groupby(row):
        length = len(list(run))
        for i in range(0, length, 127):
            result.append(128 * int(digit) + min(127, length - i))
    return result


def depths(parents):
    if parents.count(-1) != 1:
        return None
    result = []
    for node in range(len(parents)):
        seen = set()
        while node != -1:
            if type(node) is not int or not 0 <= node < len(parents) or node in seen:
                return None
            seen.add(node)
            node = parents[node]
        result.append(len(seen) - 1)
    return result


def timer(value):
    left, running, alarms = value["seconds"], False, 0
    for event in value["events"]:
        if event == "start":
            running = left > 0
        elif event == "pause":
            running = False
        elif event == "reset":
            left, running = value["seconds"], False
        elif running:
            left = max(0, left - event)
            if not left:
                running = False
                alarms += 1
    return [left, running, alarms]


def mix(tracks):
    samples = Counter()
    for start, values in tracks:
        for i, v in enumerate(values, start):
            samples[i] += v
    return [max(-128, min(127, samples[i])) for i in range(max(samples, default=-1) + 1)]


def hits(query):
    matches = [i for i, v in enumerate(query["values"]) if v == query["target"]]
    return [matches[0], matches[-1]] if matches else [-1, -1]


def recipes(query):
    return [
        i
        for i, (title, tags) in enumerate(query["recipes"])
        if all(word in title.lower() for word in query["query"].lower().split())
        and set(map(str.lower, query["tags"])).issubset(map(str.lower, tags))
    ]


SOLUTIONS = {
    "Einkaufsliste bündeln": shopping,
    "Aktivitätszeiten bereinigen": intervals,
    "Pixelbild komprimieren": lambda rows: list(map(pack, rows)),
    "Skelett auf Zyklen prüfen": depths,
    "Das k-größte Element": lambda obj: (
        sorted(obj["values"])[-obj["k"]]
        if type(obj["k"]) is int and 0 < obj["k"] <= len(obj["values"])
        else None
    ),
    "Trefferbereich suchen": hits,
    "Küchentimer abspielen": timer,
    "Tonspuren mischen": mix,
    "Rezeptsuche filtern": recipes,
    "Kalenderdatum reparieren": valid_date,
    "Bestes Zeitfenster finden": max_window,
    "Drehrichtung korrigieren": lambda pair: (
        [pair[0][(i - pair[1]) % len(pair[0])] for i in range(len(pair[0]))]
    ),
    "Versandkosten vereinfachen": lambda value: (
        (0 if value["member"] or value["cents"] >= 5000 else 490) + (300 if value["express"] else 0)
    ),
    "Versionsliste aufräumen": latest,
    "Worthäufigkeiten bündeln": frequencies,
    "CSV-Zeile lesen": lambda line: next(csv.reader([line])) if line else [""],
    "Dauer in Sekunden umrechnen": duration,
    "Postfix-Rechner bauen": postfix,
    "Releases sortieren": lambda versions: sorted(versions, key=lambda s: list(map(int, s.split(".")))),
    "Günstigste Route finden": route,
    "Build-Reihenfolge planen": build_order,
    "Bearbeitungsabstand messen": lambda pair: edit_distance(*pair),
    "Wechselgeld optimieren": min_coins,
    "Aufträge kombinieren": best_income,
    "Eindeutiges Zeichen finden": lambda word: next(
        (i for i, c in enumerate(word) if word.count(c) == 1), -1
    ),
    "LRU-Cache simulieren": cache,
    "JSON-Blätter auflisten": flatten,
    "Matrix spiralförmig lesen": spiral,
    "Zellautomat simulieren": life,
    "Lagerbewegungen prüfen": inventory,
}


class Library(unittest.TestCase):
    def test_function_catalog_has_distinct_prompts_and_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            tasks = Live(Path(tmp), []).library()["builtins"][3:]
            for field in ("task", "checks"):
                self.assertEqual(len({t["settings"][field] for t in tasks}), len(tasks))
            for task in tasks:
                with self.subTest(key=task["id"]):
                    config = task["settings"]
                    checks = json.loads(config["checks"])
                    self.assertGreaterEqual(len(checks), 6)
                    self.assertEqual(
                        len(checks), len({json.dumps(t["input"], sort_keys=True) for t in checks})
                    )
                    if task["category"] in ("Debugging", "Refactoring"):
                        self.assertNotIn("TODO", config["source"])
                        self.assertIn("return ", config["source"])

    def test_metadata_is_descriptive_and_kept_out_of_run_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            entries = Live(Path(tmp), []).library()["builtins"]
            self.assertEqual(len(entries), 108)
            self.assertEqual(len({entry["id"] for entry in entries}), len(entries))
            for entry in entries:
                self.assertRegex(entry["id"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
                self.assertIn(entry["difficulty"], range(1, 6))
                self.assertTrue(entry["criteria"])
                self.assertTrue(entry["requires"])
                self.assertGreater(entry["runtime_s"], 0)
                self.assertLessEqual(entry["runtime_s"], entry["settings"]["wall_s"])
                self.assertTrue(
                    {"id", "difficulty", "criteria", "requires", "runtime_s"}.isdisjoint(entry["settings"])
                )

    def test_catalog_rejects_duplicate_or_incomplete_descriptors(self):
        web = Path(__file__).parents[1] / "paarlauf" / "web"
        original = json.loads((web / "library.json").read_text())[0]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "web"
            (folder / "library").mkdir(parents=True)
            (folder / "library.json").write_text(json.dumps([original]))
            extra = dict(original, id="extra", name="Extra")
            for change in (
                {"id": original["id"]},
                {"name": original["name"]},
                {"id": "morph-demo-4"},
                {"id": "bad.path"},
                {"difficulty": True},
                {"criteria": []},
                {"runtime_s": 0},
                {"requires": "Node"},
            ):
                with self.subTest(change=change):
                    (folder / "library" / "extra.json").write_text(json.dumps([extra | change]))
                    with patch("paarlauf.ui_live.__file__", str(folder.parent / "ui_live.py")):
                        with self.assertRaises(ValueError):
                            Live(Path(tmp), []).library()

    def test_function_tasks_have_verified_cases_and_starters(self):
        with tempfile.TemporaryDirectory() as tmp:
            live = Live(Path(tmp), [])
            library = live.library()
            entries = library["builtins"]
            self.assertEqual([e["settings"]["ram_kib"] for e in entries[:3]], [4, 16, 64])
            self.assertEqual(len({e["settings"]["name"] for e in entries}), len(entries))
            originals = entries[3 : 3 + len(SOLUTIONS)]
            self.assertEqual({e["settings"]["name"] for e in originals}, set(SOLUTIONS))
            for entry in originals:
                self.assertEqual(entry["topic"] == "Paarlauf", "url" not in entry)
                data = entry["settings"]
                name = data["name"]
                with self.subTest(name=name):
                    _, _, _, checks = live.prepare(data)
                    for case in checks:
                        actual = SOLUTIONS[name](case["input"])
                        self.assertEqual(json.dumps(actual), json.dumps(case["expected"]), case)
