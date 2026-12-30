"""The optional source grader must not influence the technical outcome."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from paarlauf import experiment, quality, runner
from paarlauf.ui import snapshot
from paarlauf.ui_live import Live


class CodeQuality(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.live = Live(Path(tmp.name), [], True)
        template = self.live.library()["builtins"][3]["settings"]
        self.data = dict(template, task="Return true.", checks='[{"input":98765,"expected":true}]')
        self.spec = dict(provider="lmstudio", model="grader", guidelines=["Klare Namen", "Keine Duplikate"])
        self.answer = json.dumps(
            dict(
                ratings=[
                    dict(id=1, score=4, reason="Klare Namen."),
                    dict(id=2, score=3, reason="Ein Block doppelt."),
                ]
            )
        )
        self.code = "function solve(x) { return true }"

    def run_pair(self, spec, replies):
        config = dict(self.data, code_review=spec) if spec else self.data
        key = self.live.preview(config)["id"]
        _, args, plan, prompt, checks = self.live.pending[key]
        response = dict(
            result=self.code,
            is_error=False,
            total_cost_usd=0.1,
            modelUsage={"sonnet": {}},
            usage=dict(
                input_tokens=2, output_tokens=3, cache_creation_input_tokens=0, cache_read_input_tokens=0
            ),
        )
        with (
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.version", return_value="Claude"),
            patch("paarlauf.codex.version", return_value="Codex"),
            patch("paarlauf.experiment.invoke", return_value=response) as a,
            patch("paarlauf.codex.invoke", return_value=(self.code, 42)) as b,
            patch("paarlauf.local_models.models", return_value=["grader"]),
            patch("paarlauf.local_models.invoke", side_effect=replies) as grader,
        ):
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}
            docker.return_value.run.return_value = True
            report = experiment.dispatch(args, plan, prompt, checks, lambda: None)
            for agent in (a, b):
                self.assertNotIn("Klare Namen", str(agent.call_args))
            self.assertEqual([v["accepted"] for v in report["variants"]], [1, 1])
            self.assertEqual([v["work_usd"] for v in report["variants"]], [0.1, None])
        rows = json.loads((args.directory / "attempts.json").read_text())
        return plan, rows, grader

    def test_opt_in_and_blind_grading(self):
        baseline, original, off = self.run_pair(None, [])
        off.assert_not_called()
        self.assertNotIn("quality", original[0]["observations"])
        plan, rows, grader = self.run_pair(self.spec, [(self.answer, 64)] * 2)
        self.assertNotEqual(baseline["conditions"]["rubric"], plan["conditions"]["rubric"])
        self.assertEqual(baseline["conditions"]["prompt"], plan["conditions"]["prompt"])
        self.assertEqual(grader.call_count, 2)
        for call in grader.call_args_list:
            payload = call.args[0]
            self.assertEqual(
                payload, dict(task=self.data["task"], source=self.code, guidelines=self.spec["guidelines"])
            )
            self.assertNotIn("98765", str(call))
        for row in rows:
            self.assertIsNone(row["judge_cost_usd"])
            self.assertEqual(row["observations"]["quality"]["tokens"], 64)
            self.assertEqual(len(row["observations"]["calls"]), 1)
        result = snapshot(plan, rows)
        self.assertNotIn(self.code, json.dumps(result))
        self.assertEqual(result["attempts"][0]["quality"]["score"], 70)

    def test_invalid_or_timed_out_grader_keeps_technical_evidence(self):
        _, rows, _ = self.run_pair(
            self.spec, [(self.answer.replace('"score": 4', '"score": 6'), 18), runner.Stopped("timeout")]
        )
        self.assertEqual({r["observations"]["quality"]["status"] for r in rows}, {"invalid", "timeout"})
        self.assertTrue(all(r["defects"] == 0 for r in rows))

    def test_unassessable_and_zero_are_distinct(self):
        answer = self.answer.replace('"score": 4', '"score": null').replace('"score": 3', '"score": 0')
        plan, rows, _ = self.run_pair(self.spec, [(answer, 42)] * 2)
        grade = snapshot(plan, rows)["attempts"][0]["quality"]
        self.assertIsNone(grade["score"])
        self.assertEqual([r["score"] for r in grade["ratings"]], [None, 0])
        self.assertEqual(len(grade["source_sha256"]), 64)
        for invalid in ('"score": true', '"score": 4, "score": 5', '"score": -1'):
            with self.assertRaises(ValueError):
                quality.parse(answer.replace('"score": 0', invalid), 2)

    def test_cancellation_closes_remaining_reviews(self):
        with self.assertRaises(ValueError):
            self.run_pair(self.spec, [runner.Stopped("cancelled")])
        (journal,) = self.live.workspace.glob("*/attempts.json")
        rows = json.loads(journal.read_text())
        self.assertEqual([r["observations"]["quality"]["status"] for r in rows], ["cancelled"] * 2)
        self.assertTrue(all(r["accepted"] for r in rows))

    def test_reviewer_alias_drift_suppresses_scores_and_keeps_costs(self):
        def result(model):
            return dict(
                result=self.answer,
                is_error=False,
                total_cost_usd=0.03,
                modelUsage={model: {}},
                usage=dict(
                    input_tokens=2,
                    output_tokens=3,
                    cache_creation_input_tokens=0,
                    cache_read_input_tokens=0,
                ),
            )

        with patch("paarlauf.claude.invoke", side_effect=[result("first"), result("second")]):
            plan, rows, _ = self.run_pair(dict(self.spec, provider="claude-code", model="sonnet"), [])
        for row in snapshot(plan, rows)["attempts"]:
            self.assertEqual(row["judge_cost_usd"], 0.03)
            self.assertEqual(row["quality"]["status"], "conflict")
            self.assertIsNone(row["quality"]["score"])

    def test_freeze_validation_and_saved_template(self):
        for bad in (
            dict(guidelines=[]),
            dict(guidelines=[" ", "ok"]),
            dict(guidelines=["a", "A"]),
            dict(guidelines=["x" * 401]),
            dict(provider="url"),
            dict(model="x:cloud"),
            dict(port=100),
        ):
            with self.assertRaises(ValueError):
                self.live.preview(dict(self.data, code_review=self.spec | bad))
        data = dict(self.data, code_review=self.spec)
        self.live.request("save", data)
        self.assertEqual(self.live.library()["saved"][0]["code_review"], self.spec)
        preview = self.live.preview(data)
        self.assertEqual(preview["code_review"], self.spec)
        self.spec["guidelines"].append("Changed")
        self.assertEqual(len(self.live.pending[preview["id"]][1].code_review["guidelines"]), 2)
