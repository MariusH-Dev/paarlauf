"""Offline v1 contract at the CLI boundary."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from paarlauf.cli import main

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "examples/plan.v1.json"
ATTEMPTS = ROOT / "examples/attempts.v1.json"
EXPECTED = ROOT / "docs/report.example.json"


def render(plan, attempts):
    output = io.StringIO()
    with redirect_stdout(output):
        main(["report", str(plan), str(attempts), "--report-id", "demo-report-1"])
    return output.getvalue()


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(PLAN.read_text(encoding="utf-8"))
        self.rows = json.loads(ATTEMPTS.read_text(encoding="utf-8"))
        self.directory = Path(self.enterContext(TemporaryDirectory()))

    def output(self):
        plan = self.directory / "plan.json"
        attempts = self.directory / "attempts.json"
        plan.write_text(json.dumps(self.plan), encoding="utf-8")
        attempts.write_text(json.dumps(self.rows), encoding="utf-8")
        return render(plan, attempts)

    def invalid(self, field):
        errors = io.StringIO()
        with redirect_stderr(errors), self.assertRaises(SystemExit) as caught:
            self.output()
        self.assertEqual(caught.exception.code, 2)
        self.assertIn(field, errors.getvalue())
        self.assertNotIn("PRIVATE", errors.getvalue())

    def test_timeout_and_retry_match_published_report(self):
        actual = json.loads(render(PLAN, ATTEMPTS))
        self.assertEqual(actual, json.loads(EXPECTED.read_text(encoding="utf-8")))

    def test_unknown_components_stay_unknown_and_free_is_zero(self):
        self.rows[0].update(cost_usd=0, judge_cost_usd=None)
        self.rows[1].update(cost_usd=None, elapsed_s=None)
        a, b = json.loads(self.output())["variants"]
        self.assertEqual(a["work_usd_per_acceptance"], 0)
        self.assertIsNone(a["judge_usd"])
        self.assertIsNone(b["work_usd"])
        self.assertIsNone(b["work_usd_per_acceptance"])
        self.assertIsNone(b["work_s"])
        self.assertEqual(b["judge_usd"], 0.1)

    def test_unstarted_slot_is_incomplete_but_closed_failures_are_complete(self):
        retry = self.rows[1]
        self.rows = self.rows[:1]
        report = json.loads(self.output())
        self.assertFalse(report["complete"])
        b = report["variants"][1]
        self.assertEqual((b["planned"], b["started"], b["attempts"]), (1, 0, 0))
        self.assertIsNone(b["work_usd_per_acceptance"])
        self.rows.append(retry)
        for status in ("failed", "timeout", "cancelled"):
            retry["status"] = status
            report = json.loads(self.output())
            self.assertTrue(report["complete"])
            b = report["variants"][1]
            self.assertEqual(b["by_status"][status], 1)
            self.assertEqual((b["started"], b["accepted"], b["work_usd"]), (1, 0, 1.2))

    def test_reordered_records_give_identical_json(self):
        original = self.output()
        self.plan["variants"].reverse()
        self.plan["slots"].reverse()
        self.rows.reverse()
        self.assertEqual(self.output(), original)

    def test_quality_uses_last_evaluation_even_if_retry_fails_to_finish(self):
        self.plan["task_class"] = "handoff"
        self.rows[1].update(status="completed", accepted=False, defects=3, recall=0.4)
        self.rows[2].update(defects=0, recall=0.8)
        self.rows.reverse()
        b = json.loads(self.output())["variants"][1]
        self.assertEqual((b["defects_total"], b["defects_samples"]), (0, 1))
        self.assertEqual((b["recall_median"], b["recall_samples"]), (0.8, 1))
        self.rows[0].update(status="failed", accepted=None, defects=None, recall=None)
        b = json.loads(self.output())["variants"][1]
        self.assertEqual((b["accepted"], b["defects_total"], b["recall_median"]), (0, 3, 0.4))

    def test_plan_requires_versioned_identity_balanced_pairs_and_fixed_conditions(self):
        for target, key, value in (
            (self.plan, "schema_version", True),
            (self.plan, "schema_version", 2),
            (self.plan, "origin", "PRIVATE"),
            (self.plan, "origin", "external"),
            (self.plan, "task_id", "PRIVATE\n"),
            (self.plan, "study_id", " "),
            (self.plan, "factor", "PRIVATE"),
            (self.plan, "baseline_id", "PRIVATE"),
            (self.plan, "variants", []),
            (self.plan, "slots", self.plan["slots"][:1]),
            (self.plan, "conditions", None),
            (self.plan["budget"], "tokens", False),
            (self.plan["budget"], "max_attempts", 0),
            (self.plan["budget"], "wall_s", -10),
            (self.plan["budget"], "usd", 1e309),
            (self.plan["conditions"], "seed", False),
            (self.plan["conditions"], "hidden_checks", "PRIVATE"),
            (self.plan["conditions"], "environment", ""),
            (self.plan["variants"][1], "id", "A"),
            (self.plan["variants"][1], "model", "PRIVATE"),
            (self.plan["slots"][1], "id", "A1"),
            (self.plan["slots"][1], "variant_id", "PRIVATE"),
            (self.plan["slots"][1], "position", 2),
            (self.plan["slots"][1], "repetition", 2),
        ):
            with self.subTest(key=key, value=value):
                original = target[key]
                target[key] = value
                try:
                    self.invalid(key)
                finally:
                    target[key] = original

    def test_attempt_must_match_study_slot_variant_and_conditions(self):
        row = self.rows[0]
        for target, key, value in (
            (row, "schema_version", 1.0),
            (row, "study_id", "PRIVATE"),
            (row, "attempt_id", "B1-1"),
            (row, "slot_id", "PRIVATE"),
            (row, "attempt_id", ""),
            (row, "variant", None),
            (row["variant"], "config", "PRIVATE"),
            (row["variant"], "cli", "PRIVATE"),
            (row["variant"], "id", "B"),
            (row["variant"], "workflow", "PRIVATE"),
            (row["conditions"], "environment", "PRIVATE"),
            (row["conditions"], "seed", 3),
            (row["conditions"], "prompt", "0" * 64),
        ):
            with self.subTest(key=key):
                original = target[key]
                target[key] = value
                try:
                    self.invalid(key)
                finally:
                    target[key] = original

    def test_only_valid_terminal_results_and_measurements(self):
        for key, value in (
            ("status", "PRIVATE"),
            ("accepted", None),
            ("accepted", 1),
            ("cost_usd", False),
            ("judge_cost_usd", -1),
            ("elapsed_s", float("inf")),
            ("tokens", 1.5),
            ("tokens", True),
            ("defects", -1),
            ("defects", 2.5),
            ("recall", 0.9),
            ("cost_usd", float("nan")),
            ("observations", []),
            ("started_at", "2026-12-15T10:00:00"),
            ("ended_at", "PRIVATE"),
            ("ended_at", "2026-12-15T09:00:00Z"),
        ):
            with self.subTest(key=key):
                self.rows[0][key] = value
                try:
                    self.invalid(key)
                finally:
                    self.rows[0] = json.loads(ATTEMPTS.read_text(encoding="utf-8"))[0]
        self.plan["task_class"] = "handoff"
        self.rows[0]["recall"] = 1.1
        self.invalid("recall")
        self.rows[0]["recall"] = None
        self.rows[1]["accepted"] = False
        self.invalid("accepted")

    def test_retry_sequence_and_shared_limits(self):
        for key, value in (
            ("attempt_no", 1),
            ("attempt_no", True),
            ("attempt_no", 3),
            ("started_at", "2026-12-15T10:00:20Z"),
        ):
            with self.subTest(key=key):
                original = self.rows[2][key]
                self.rows[2][key] = value
                try:
                    self.invalid(key)
                finally:
                    self.rows[2][key] = original
        for key, value in (("max_attempts", 1), ("usd", 2.1), ("wall_s", 80), ("tokens", 800)):
            with self.subTest(key=key):
                original = self.plan["budget"][key]
                self.plan["budget"][key] = value
                try:
                    self.invalid(key)
                finally:
                    self.plan["budget"][key] = original
        self.rows[1].update(status="completed", accepted=True)
        self.invalid("accepted")

    def test_unresolved_attempt_is_visible_and_blocks_retry(self):
        self.rows[1].update(status=None, ended_at=None, cost_usd=None)
        self.invalid("unresolved")
        self.rows.pop()
        report = json.loads(self.output())
        self.assertFalse(report["complete"])
        b = report["variants"][1]
        self.assertEqual((b["started"], b["attempts"], b["unresolved"]), (1, 1, 1))
        self.assertEqual(sum(b["by_status"].values()), 0)
        self.assertIsNone(b["work_usd"])
        self.assertEqual(b["work_s"], 50)

    def test_bad_input_never_leaks_data_or_prints_partial_report(self):
        path = self.directory / "PRIVATE.json"
        for data in (None, b'{"PRIVATE":}', b"\xff", b'{"PRIVATE":1,"PRIVATE":2}'):
            if data is not None:
                path.write_bytes(data)
            errors, output = io.StringIO(), io.StringIO()
            with self.subTest(data=data), redirect_stderr(errors), redirect_stdout(output):
                with self.assertRaises(SystemExit) as caught:
                    main(["report", str(PLAN), str(path), "--report-id", "demo"])
                self.assertEqual(caught.exception.code, 2)
                self.assertEqual(output.getvalue(), "")
                self.assertIn("attempts", errors.getvalue())
                self.assertNotIn("PRIVATE", errors.getvalue())
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["report", str(PLAN), str(ATTEMPTS), "--report-id", " "])

    def test_multiple_pairs_count_failed_acceptance_and_charge_every_attempt(self):
        for slot in list(self.plan["slots"]):
            self.plan["slots"].append(
                dict(slot, id=slot["variant_id"] + "2", position=slot["position"] + 2, repetition=2)
            )
        self.rows.append(
            dict(self.rows[0], attempt_id="A2-1", slot_id="A2", accepted=False, cost_usd=0.1, defects=4)
        )
        self.rows.append(dict(self.rows[2], attempt_id="B2-1", slot_id="B2", attempt_no=1, cost_usd=0.2))
        report = json.loads(self.output())
        a, b = report["variants"]
        self.assertTrue(report["complete"])
        self.assertEqual((a["planned"], a["started"], a["accepted"]), (2, 2, 1))
        self.assertEqual((a["defects_total"], a["defects_samples"]), (4, 1))
        self.assertEqual(a["work_usd_per_acceptance"], 2.1)
        self.assertEqual((b["attempts"], b["accepted"], b["work_usd"]), (3, 2, 2.4))
        self.assertEqual((b["work_usd_per_acceptance"], b["judge_usd"]), (1.2, 0.2))

    def test_model_study_preserves_model_configuration(self):
        self.plan["factor"] = "model"
        b = self.plan["variants"][1]
        b.update(workflow="baseline-v1", config="high-v1")
        for row in self.rows[1:]:
            row["variant"] = b
        result = json.loads(self.output())["variants"][1]
        self.assertEqual(result["config"], "high-v1")
        b["workflow"] = "different"
        self.invalid("workflow")

    def test_numeric_extremes_cannot_crash_or_create_invalid_json(self):
        for price in (10**400, 1e308):
            with self.subTest(price=price):
                for row in self.rows:
                    row["judge_cost_usd"] = price
                self.invalid("judge_cost_usd")

    def test_missing_fields_and_ambiguous_prices_fail_closed(self):
        del self.rows[0]["cost_usd"]
        self.invalid("cost_usd")
        duplicate = self.directory / "duplicate.json"
        data = ATTEMPTS.read_text(encoding="utf-8").replace('"cost_usd":', '"cost_usd": 0, "cost_usd":', 1)
        duplicate.write_text(data, encoding="utf-8")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            render(PLAN, duplicate)

    def test_empty_study_and_unavailable_metrics(self):
        self.rows = []
        report = json.loads(self.output())
        self.assertFalse(report["complete"])
        for variant in report["variants"]:
            self.assertEqual((variant["started"], variant["accepted"], variant["attempts"]), (0, 0, 0))
            self.assertEqual(variant["work_usd"], 0)
            self.assertIsNone(variant["defects_total"])
            self.assertIsNone(variant["recall_median"])

    def test_invalid_observations_and_unrepresentable_price_are_not_silently_accepted(self):
        self.rows[0]["observations"] = {"PRIVATE": [float("inf")]}
        self.invalid("observations")
        path = self.directory / "tiny.json"
        path.write_text(
            ATTEMPTS.read_text(encoding="utf-8").replace('"cost_usd": 1.2', '"cost_usd": -1e-500'),
            encoding="utf-8",
        )
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            render(PLAN, path)
