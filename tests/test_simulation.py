"""Reproduce the public examples without invoking a model, clock or worker."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from paarlauf.simulation import simulate


class SimulationTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.request = dict(id="0" * 32, case="minimum", pairs=3, seed=42, wall_s=60)

    def test_only_the_review_repairs_the_inclusive_boundary(self):
        _, attempts, report = simulate(self.root, self.request)
        self.assertEqual(report["origin"], "synthetic")
        direct, reviewed = report["variants"]
        self.assertEqual((direct["accepted"], direct["defects_total"], direct["work_s"]), (0, 3, 90))
        self.assertEqual((reviewed["accepted"], reviewed["defects_total"], reviewed["work_s"]), (3, 0, 180))
        for row in attempts:
            if row["variant"]["id"] == "B":
                self.assertEqual(
                    row["observations"]["steps"], ["implement", "review", "reproduce", "repair"]
                )
        self.assertEqual(simulate(self.root, self.request)[2], report)

    def test_timeout_preserves_elapsed_time_but_no_verdict(self):
        _, _, report = simulate(self.root, self.request | {"wall_s": 45})
        reviewed = report["variants"][1]
        self.assertEqual(reviewed["by_status"]["timeout"], 3)
        self.assertEqual(reviewed["work_s"], 135)
        self.assertIsNone(reviewed["defects_total"])
        self.assertIsNone(reviewed["work_usd_per_acceptance"])

    def test_review_has_overhead_even_when_both_variants_pass(self):
        _, _, report = simulate(self.root, self.request | {"case": "maximum"})
        self.assertEqual([(v["accepted"], v["work_s"]) for v in report["variants"]], [(3, 90), (3, 135)])
