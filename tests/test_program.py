"""Synthetic attempts. No worker, network, external account or host execution."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from paarlauf import artifacts, drafts, program, runner, ui
from paarlauf.ui_live import Live

EXAMPLE = dict(input="2\n", expected="4")
CHECKS = [
    dict(label="Negative", input="-3\n", expected="-6", weight=3),
    dict(label="Zero", input="0\n", expected="0", weight=1),
]
SPEC = dict(
    languages=["python", "c"],
    limits=dict(cpus=1, memory_mib=192, seconds=5),
    reference=dict(language="python", source="print(2 * int(input()))  # private"),
)
TASK = dict(
    repo=None,
    name="Double",
    task="Double one integer.",
    program=SPEC,
    source=json.dumps(EXAMPLE),
    checks=json.dumps(CHECKS),
    wall_s=20,
    contenders=[
        dict(cli="ollama", model=model, effort="server-default", workflow="direct")
        for model in ("small", "large")
    ],
)


def simulate(docker, control, language, source, stdin, limits):
    control()
    result = "wrong" if source == "partial" and stdin == "-3\n" else str(2 * int(stdin))
    return dict(status="ok", stdout=result + "\n", wall_ns=12, cpu_us=1, rss_kib=42, build_ns=0)


class ProgramTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.live = Live(Path(tmp.name), [], library=True)
        self.task = copy.deepcopy(TASK)

    def test_strict_design_is_reusable_offline_but_cannot_bypass_preview(self):
        self.live.enabled = False
        with patch("paarlauf.runner.Docker") as docker:
            self.live.request("save", self.task)
            self.assertEqual(self.live.library()["saved"], [self.task])
            for enabled, consent in ((False, True), (True, False), (True, 1)):
                self.live.enabled = enabled
                with self.assertRaises(ValueError):
                    self.preview(consent)
            with self.assertRaises(ValueError):
                self.live.preview(self.task)
            with self.assertRaises(ValueError):
                self.live.prepare(self.task, contenders=self.task["contenders"])
            docker.assert_not_called()
        for change in (
            dict(languages=["sh"]),
            dict(languages=[]),
            dict(languages=["js", "js"]),
            dict(image="custom"),
            dict(limits=dict(SPEC["limits"], cpus=True)),
            dict(limits=dict(SPEC["limits"], memory_mib=8192)),
            dict(limits=dict(SPEC["limits"], seconds=0)),
        ):
            with self.assertRaises(ValueError):
                self.live.prepare(dict(TASK, program=dict(SPEC, **change)))
        for change in (
            dict(weight=0),
            dict(weight=True),
            dict(label="Zero"),
            dict(input="0\n"),
            dict(expected="x" * 2049),
            EXAMPLE,
            dict(input=123),
            dict(command="ignored"),
        ):
            with self.assertRaises(ValueError):
                self.live.prepare(dict(TASK, checks=json.dumps([CHECKS[0] | change, CHECKS[1]])))

    def test_draft_is_data_only_and_conditions_pin_design(self):
        raw = dict(
            name=TASK["name"],
            task=TASK["task"],
            example=EXAMPLE,
            program=SPEC,
            checks=CHECKS,
            guidelines=["Readable names"],
        )
        self.assertEqual(drafts.parse("program", json.dumps(raw)), raw)
        for change in (
            dict(confirm=True),
            dict(program=dict(SPEC, image="untrusted")),
            dict(checks=[CHECKS[0], CHECKS[0]]),
        ):
            with self.assertRaises(ValueError):
                drafts.parse("program", json.dumps(raw | change))
        _, plan, prompt, _ = self.live.prepare(TASK)
        self.assertNotIn("private", json.dumps([plan, prompt]))
        self.assertNotIn("Negative", json.dumps([plan, prompt]))
        for change in (
            dict(languages=["python"]),
            dict(limits=dict(SPEC["limits"], seconds=2)),
            dict(reference=dict(SPEC["reference"], source="pass")),
        ):
            other = self.live.prepare(dict(TASK, program=dict(SPEC, **change)))[1]
            self.assertNotEqual(other["conditions"], plan["conditions"])
        checks = [dict(CHECKS[0], weight=9), CHECKS[1]]
        self.assertNotEqual(
            self.live.prepare(dict(TASK, checks=json.dumps(checks)))[1]["conditions"]["rubric"],
            plan["conditions"]["rubric"],
        )

    def preview(self, consent=True):
        return self.live.request("program-preview", dict(task=self.task, confirm=consent))

    @patch("paarlauf.runner.Docker")
    @patch("paarlauf.program_worker.verify")
    @patch("paarlauf.program_worker.run", side_effect=simulate)
    @patch("paarlauf.local_models.invoke")
    def test_failed_reference_never_reserves_or_calls_provider(self, ask, run, verify, docker):
        docker.return_value.verify.return_value = {"platform": "linux/arm64"}
        self.task["checks"] = json.dumps([CHECKS[0], dict(CHECKS[1], expected="private-value")])
        result = self.preview()
        self.assertEqual(result, dict(error="mismatch", case=2))
        self.assertFalse(self.live.pending or self.live.worker)
        verify.assert_called_once()
        ask.assert_not_called()
        self.assertEqual(run.call_count, 3)

    @patch("paarlauf.runner.Docker")
    @patch("paarlauf.program_worker.verify")
    @patch("paarlauf.program_worker.run", side_effect=simulate)
    @patch("paarlauf.local_models.models", return_value=["small", "large"])
    @patch("paarlauf.local_models.invoke")
    def test_pair_scores_and_keeps_private_data_out_of_requests(self, ask, models, run, verify, docker):
        docker.return_value.verify.return_value = {"platform": "linux/arm64"}
        self.task["code_review"] = dict(provider="ollama", model="grader", guidelines=["Readable names"])
        preview = self.preview()
        self.assertEqual(preview["checks"], 2)
        ask.assert_not_called()
        self.assertNotIn("private", json.dumps(preview))
        with self.assertRaises(ValueError):
            self.live.request("start", dict(id=preview["id"], confirm=False))
        ask.side_effect = [("language: python\npartial", 20), ("language: c\ncomplete", 20)]
        with patch(
            "paarlauf.quality.request", return_value='{"ratings":[{"id":1,"score":5,"reason":"OK"}]}'
        ) as grade:
            self.live.request("start", dict(id=preview["id"], confirm=True))
            self.live.worker.join(10)
        self.assertEqual(self.live.job["state"], "done")
        self.assertEqual((ask.call_count, grade.call_count), (2, 2))
        for call in ask.call_args_list + grade.call_args_list:
            self.assertNotIn("private", str(call.args))
            self.assertNotIn("Negative", str(call.args))
        directory = self.live.workspace / preview["id"]
        result = ui.owned(directory)
        rows = result["attempts"]
        self.assertEqual(
            [(r["accepted"], r["defects"], r["evaluation"]["program"]["score"]) for r in rows],
            [(False, 1, 25), (True, 0, 100)],
        )
        self.assertEqual(rows[0]["evaluation"]["program"]["cases"][0]["status"], "mismatch")
        self.assertEqual(rows[0]["quality"]["score"], 100)
        self.assertNotIn("private", json.dumps(result))
        self.assertEqual(
            artifacts.source(
                self.live.workspace, [], dict(id=preview["id"], study=0, slot=rows[0]["slot_id"])
            )["text"],
            "partial",
        )
        self.assertEqual(run.call_count, 7)
        with self.assertRaises(ValueError):
            self.live.request("start", dict(id=preview["id"], confirm=True))

    @patch("paarlauf.runner.Docker")
    @patch("paarlauf.program_worker.verify")
    @patch("paarlauf.program_worker.run", side_effect=simulate)
    @patch("paarlauf.local_models.invoke")
    def test_preview_freezes_inputs_and_rechecks_platform_before_dispatch(self, ask, run, verify, docker):
        docker.return_value.verify.side_effect = [{"platform": "linux/arm64"}, {"platform": "linux/amd64"}]
        self.task["program"]["languages"] = ["python"]
        preview = self.preview()
        self.task["program"]["limits"]["cpus"] = 2
        self.assertEqual(preview["program"]["limits"]["cpus"], 1)
        self.live.request("start", dict(id=preview["id"], confirm=True))
        self.live.worker.join(10)
        self.assertEqual(self.live.job["state"], "failed")
        self.assertEqual(verify.call_count, 1)
        ask.assert_not_called()

    @patch("paarlauf.runner.Docker")
    @patch("paarlauf.program_worker.verify")
    @patch("paarlauf.program_worker.run")
    def test_reference_error_or_worker_failure_cannot_create_preview(self, run, verify, docker):
        docker.return_value.verify.return_value = {"platform": "linux/arm64"}
        run.side_effect = [
            dict(status="timeout"),
            ValueError("private diagnostics"),
            runner.Stopped("cancelled"),
        ]
        for reason in ("timeout", "worker", "worker"):
            result = self.preview()
            self.assertEqual(result["error"], reason)
            self.assertFalse(self.live.pending or self.live.worker)
            self.assertNotIn("private", json.dumps(result))

    @patch("paarlauf.program_worker.run")
    def test_fixed_language_and_per_case_failures(self, run):
        run.side_effect = [dict(status="timeout"), dict(status="ok", stdout="0\r\n")]
        obs = {}
        verdict, source = program.evaluate(
            None,
            self.live.workspace,
            "plain source",
            dict(SPEC, languages=["python"]),
            CHECKS,
            lambda: None,
            obs,
        )
        self.assertEqual(source, "plain source")
        self.assertEqual(
            (verdict["status"], verdict["accepted"], verdict["defects"]), ("completed", False, 1)
        )
        self.assertEqual(obs["program"]["score"], 25)
        self.assertEqual(run.call_args.args[2], "python")
        self.assertNotIn("rss_kib", obs["program"]["cases"][1])
        self.assertNotIn("stdout", json.dumps(obs))
        obs["program"]["score"] = 100
        self.assertEqual(program.summary(obs["program"], 2)["score"], 25)
        obs["program"]["cases"][0]["stdout"] = "never project raw data"
        self.assertIsNone(program.summary(obs["program"], 2))

    @patch("paarlauf.program_worker.run")
    def test_disallowed_submission_has_no_worker_access(self, run):
        obs = {}
        verdict, source = program.evaluate(
            None, self.live.workspace, "language: sh\nunknown", SPEC, CHECKS, lambda: None, obs
        )
        self.assertEqual((verdict["accepted"], verdict["defects"], obs["program"]["score"]), (False, 2, 0))
        self.assertEqual(obs["program"]["cases"][0]["status"], "language")
        self.assertTrue(source)
        run.assert_not_called()

    @patch("paarlauf.runner.Docker")
    @patch("paarlauf.program_worker.verify")
    @patch("paarlauf.program_worker.run", side_effect=simulate)
    @patch("paarlauf.local_models.models", return_value=["small", "large"])
    @patch("paarlauf.local_models.invoke", return_value=("language: python\npartial", 20))
    def test_cancelled_evaluation_has_no_score_and_stops_pair(self, ask, models, run, verify, docker):
        docker.return_value.verify.return_value = {"platform": "linux/arm64"}
        preview = self.preview()
        run.side_effect = [dict(status="ok", stdout="-6"), runner.Stopped("cancelled")]
        self.live.request("start", dict(id=preview["id"], confirm=True))
        self.live.worker.join(10)
        self.assertEqual(ask.call_count, 1)
        result = ui.owned(self.live.workspace / preview["id"])
        self.assertFalse(result["report"]["complete"])
        (attempt,) = result["attempts"]
        self.assertEqual(attempt["status"], "cancelled")
        self.assertIsNone(attempt["accepted"])
        self.assertNotIn("program", attempt["evaluation"])
