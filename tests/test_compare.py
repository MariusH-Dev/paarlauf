import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from paarlauf.cli import main
from paarlauf.completed import compare

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/completed.json"


class CompareTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(EXAMPLE.read_text(encoding="utf-8"))

    def test_synthetic_results(self):
        report = compare(self.data)["workflows"]
        self.assertEqual(
            report["direct"],
            dict(runs=3, defects_total=4, recall_median=0.75, cost_usd_median=1.5),
        )
        self.assertEqual(
            report["review"],
            dict(runs=3, defects_total=1, recall_median=0.9, cost_usd_median=2.1),
        )

    def test_json_cli(self):
        output = io.StringIO()
        with redirect_stdout(output):
            main(["compare", str(EXAMPLE), "--json"])
        self.assertEqual(json.loads(output.getvalue()), compare(self.data))

    def test_contrasting_cases(self):
        for key, value in (
            ("id", "direct-2"),
            ("workflow", ""),
            ("cost_usd", -1),
            ("cost_usd", float("inf")),
            ("defects", False),
            ("defects", 2.5),
            ("recall", 2),
            ("recall", float("nan")),
            ("recall", None),
        ):
            with self.subTest(key=key, value=value):
                row = {**self.data["runs"][0], key: value}
                with self.assertRaises(ValueError):
                    compare({**self.data, "runs": [row, *self.data["runs"][1:]]})

    def test_unbalanced(self):
        self.data["runs"].pop()
        with self.assertRaisesRegex(ValueError, "unequal"):
            compare(self.data)

    def test_single_workflow(self):
        with self.assertRaisesRegex(ValueError, "two workflows"):
            compare({**self.data, "runs": self.data["runs"][:3]})

    def test_missing_cost_is_not_free(self):
        del self.data["runs"][1]["cost_usd"]
        with self.assertRaisesRegex(ValueError, "cost_usd"):
            compare(self.data)
