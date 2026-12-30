"""Offline gates on v1 plans and attempt journals, using synthetic examples only."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

from paarlauf.cli import main

ROOT = Path(__file__).resolve().parents[1]


class Regression(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.plan = json.loads((ROOT / "examples/plan.v1.json").read_text())
        self.rows = json.loads((ROOT / "examples/attempts.v1.json").read_text())

    def write(self, name, data):
        file = self.home / name
        file.write_text(json.dumps(data))
        return str(file)

    def cli(self, expected, *args, rules=None, invalid=False):
        plan = self.write("plan.json", self.plan)
        rows = self.write("attempts.json", self.rows)
        argv = ["check-regression", plan, rows, *args]
        if rules is not None:
            argv += ["--rules", self.write("rules.json", {"schema_version": 1, **rules})]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                main(argv)
            except SystemExit as exc:
                code = exc.code
            else:
                code = 0
        self.assertEqual(code, expected, err.getvalue())
        self.assertNotIn("PRIVATE", out.getvalue() + err.getvalue())
        if invalid:
            self.assertTrue(err.getvalue())
            self.assertFalse(out.getvalue())
            return
        result = json.loads(out.getvalue())
        self.assertEqual(result["status"], ("pass", "regression", "invalid", "unknown")[code])
        return result

    def previous(self):
        return [
            "--against",
            self.write("old-plan.json", dict(self.plan, study_id="old")),
            self.write("old-rows.json", [dict(r, study_id="old") for r in self.rows]),
        ]

    def test_quality_and_all_retry_costs_with_exact_thresholds(self):
        self.cli(0)
        rules = dict(max_work_s_increase_pct=50, max_work_usd_increase_pct=10)
        pair = self.cli(0, rules=rules)["comparisons"][0]
        self.assertEqual((pair["baseline_id"], pair["candidate_id"]), ("A", "B"))
        self.assertEqual(pair["checks"]["work_s"]["candidate"], 90)
        self.assertEqual(pair["checks"]["work_usd"]["candidate"], 2.2)
        self.cli(1, rules=rules | dict(max_work_s_increase_pct=49.99))
        self.cli(1, rules=rules | dict(max_work_usd_increase_pct=9.99))
        self.rows[2]["accepted"] = False
        self.cli(1)
        self.cli(0, rules=dict(max_accepted_drop=1))

    def test_missing_defects_or_costs_block_a_pass_and_never_erase_a_failure(self):
        rules = dict(max_defects_increase=0, max_work_usd_increase_pct=20)
        self.rows[1]["cost_usd"] = None
        checks = self.cli(3, rules=rules)["comparisons"][0]["checks"]
        self.assertEqual(checks["work_usd"]["status"], "unknown")
        self.assertEqual(checks["defects_total"]["status"], "unknown")
        self.rows[0]["defects"] = 0
        self.rows[2]["defects"] = 1
        self.cli(1, rules=rules)
        self.cli(3, rules=rules | dict(max_defects_increase=1))
        self.cli(0, rules=dict(max_defects_increase=1))

    def test_zero_reference_is_handled_without_division(self):
        self.rows[0]["cost_usd"] = 0
        self.cli(1, rules=dict(max_work_usd_increase_pct=100))
        self.rows[1]["cost_usd"] = self.rows[2]["cost_usd"] = 0
        self.cli(0, rules=dict(max_work_usd_increase_pct=0))

    def test_evidence_and_policy_are_validated(self):
        self.cli(3, rules=dict(min_repetitions=2))
        for rules in [
            dict(max_work_s_increase_pct=-1),
            dict(extra=1),
            dict(schema_version=2),
            dict(max_defects_increase=0.1),
            dict(max_accepted_drop=True),
            dict(min_repetitions=0),
        ]:
            self.cli(2, rules=rules, invalid=True)
        self.cli(2, "--candidate", "A", invalid=True)
        self.cli(2, "--candidate", "PRIVATE", invalid=True)
        self.rows[0]["conditions"]["tools"] = "PRIVATE"
        self.cli(2, invalid=True)

    def test_incomplete_execution_cannot_pass(self):
        self.rows = self.rows[:2]
        self.cli(3)
        self.rows[1].update(status=None, ended_at=None)
        self.cli(3)
        self.rows = []
        self.cli(3)

    def test_multiple_candidates_are_checked_independently(self):
        c = dict(self.plan["variants"][1], id="C", workflow="candidate-2")
        self.plan["variants"].append(c)
        self.plan["slots"].append(dict(id="C1", variant_id="C", position=3, repetition=1))
        self.rows.append(dict(self.rows[0], variant=c, accepted=False, slot_id="C1", attempt_id="C1-1"))
        result = self.cli(1)
        self.assertEqual([p["status"] for p in result["comparisons"]], ["pass", "regression"])
        self.cli(0, "--candidate", "B")

    def test_replay_preserves_task_coverage_and_roles(self):
        previous = self.previous()
        self.plan["variants"].reverse()
        self.plan["slots"].reverse()
        self.rows.reverse()
        self.assertEqual(len(self.cli(0, *previous)["comparisons"]), 2)
        self.rows[-1]["accepted"] = False
        self.cli(1, *previous)
        self.cli(0, *previous, "--candidate", "B")
        self.plan["budget"]["tokens"] = None
        result = self.cli(2, *previous)
        self.assertIn("budget", result["reasons"])
        self.assertFalse(result["comparisons"])

    def test_incompatible_replay_is_invalid_even_if_both_studies_pass(self):
        original = deepcopy(self.plan)
        for key in [
            "base",
            "task_id",
            "task_class",
            "suite",
            "origin",
            "environment",
            "prompt",
            "rubric",
            "hidden_checks",
            "model",
            "slots",
            "study_id",
        ]:
            with self.subTest(key=key):
                self.plan = deepcopy(original)
                previous = self.previous()
                if key in self.plan["conditions"]:
                    self.plan["conditions"][key] = "a" * 64
                elif key == "model":
                    for variant in self.plan["variants"]:
                        variant["model"] = "PRIVATE"
                elif key == "slots":
                    for slot in self.plan["slots"]:
                        slot["position"] = 3 - slot["position"]
                elif key == "study_id":
                    self.plan[key] = "old"
                else:
                    self.plan[key] = "local" if key == "origin" else "PRIVATE"
                variants = {v["id"]: v for v in self.plan["variants"]}
                for row in self.rows:
                    row.update(
                        study_id=self.plan["study_id"],
                        conditions=self.plan["conditions"],
                        variant=variants[row["variant"]["id"]],
                    )
                self.cli(2, *previous)
                self.rows = json.loads((ROOT / "examples/attempts.v1.json").read_text())

    def test_known_model_conflicts_are_invalid(self):
        self.rows[0]["observations"] = {"error": "invalid or missing model consistency"}
        self.cli(2)
        self.rows[0]["observations"] = {"calls": [{"model": "PRIVATE"}]}
        previous = self.previous()
        self.rows[0]["observations"] = {"calls": [{"model": "changed"}]}
        self.cli(2, *previous)
        del self.rows[0]["observations"]
        self.assertIn("missing_observed_models", self.cli(3, *previous)["reasons"])

    def test_distinct_model_aliases_must_have_distinct_responses(self):
        self.plan["factor"] = "model"
        self.plan["variants"][1] = dict(self.plan["variants"][0], id="B", model="alias")
        for row in self.rows:
            if row["variant"]["id"] == "B":
                row["variant"] = self.plan["variants"][1]
        self.rows[0]["observations"] = {"calls": [{"model": "one"}]}
        self.rows[2]["observations"] = {"calls": [{"model": "ONE"}]}
        self.assertIn("model_conflict", self.cli(2)["reasons"])
        self.rows[2]["observations"]["calls"][0]["model"] = "two"
        self.cli(0)

    def test_av_host_drift_and_missing_exclusivity_cannot_pass(self):
        self.plan = json.loads((ROOT / "examples/av-plan.json").read_text())
        self.rows = json.loads((ROOT / "examples/av-attempts.json").read_text())
        self.rows.append(
            dict(deepcopy(self.rows[0]), slot_id="B1", attempt_id="B1-1", variant=self.plan["variants"][1])
        )
        self.cli(0)
        host = self.rows[1]["observations"]["host"]
        host["exclusive"] = None
        self.assertIn("unknown_host", self.cli(3)["reasons"])
        host["exclusive"] = False
        self.assertIn("host", self.cli(2)["reasons"])
        host["exclusive"] = True
        prior = self.previous()
        host["gpu"] = "other"
        self.cli(2)
        self.rows[0]["observations"]["host"]["gpu"] = "other"
        self.cli(0)
        self.cli(2, *prior)
