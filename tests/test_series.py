import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from paarlauf.ui_live import Live


class SeriesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.live = Live(self.root, [], True)
        self.addCleanup(self.live.close)
        tasks = [e["settings"] for e in self.live.library()["builtins"][3:5]]
        contenders = [
            dict(cli="codex", model="test", effort=e, workflow="direct") for e in ("low", "medium", "high")
        ]
        self.data = dict(
            name="Test",
            tasks=tasks,
            contenders=contenders,
            repeats=2,
            seed=10,
            wall_s=20,
            tokens=300000,
            usd=None,
            total_usd=None,
        )

    def call(self, action, **data):
        return self.live.request("series-" + action, data)

    def start(self, preview):
        return self.call("start", id=preview["id"], confirm=True)

    def test_manual_series_accepts_an_empty_model_time_limit(self):
        preview = self.call("preview", **dict(self.data, wall_s=None))
        self.assertEqual(preview["runs"], 12)

    def test_preview_frozen_matrix_with_no_side_effects(self):
        result = self.call("preview", **self.data)
        self.assertEqual(len(result["conditions"]), 2)
        for conditions in result["conditions"]:
            self.assertEqual(set(conditions), {"environment", "rubric", "hidden_checks"})
            self.assertTrue(conditions["environment"])
        self.assertEqual(result["runs"], 12)
        self.assertEqual(result["max_calls"], 12)
        self.assertEqual(len(result["queue"]), 4)
        self.assertEqual(len({x["id"] for x in result["queue"]}), 4)
        for job in result["queue"]:
            self.assertCountEqual(job["order"], "ABC")
        self.assertFalse(list(self.root.iterdir()))
        with self.assertRaises(ValueError):
            self.call("start", id=result["id"], confirm=False)
        for invalid in [
            dict(repeats=True),
            dict(tasks=[]),
            dict(repeats=101),
            dict(total_usd=100),
            dict(contenders=self.data["contenders"][:1]),
        ]:
            with self.assertRaises(ValueError):
                self.call("preview", **(self.data | invalid))
        with self.assertRaises(ValueError):
            Live(self.root, []).request("series-preview", self.data)

    def test_reserve_spend_and_hidden_grading(self):
        for candidate in self.data["contenders"]:
            candidate.update(cli="claude-code", model="sonnet")
        self.data.update(usd=25.5, total_usd=306)
        summary = self.call("preview", **self.data)
        self.assertEqual(summary["claude_usd"], 306)
        self.data["tasks"][0]["code_review"] = dict(
            provider="claude-code", model="sonnet", guidelines=["Tests"]
        )
        with self.assertRaises(ValueError):
            self.call("preview", **self.data)
        self.data["total_usd"] = 312
        self.assertEqual(self.call("preview", **self.data)["max_calls"], 18)

    def test_pause_resume_after_restart_never_repeats_a_study(self):
        arrived, release = threading.Event(), threading.Event()
        ids = []

        def dispatch(args, plan, prompt, checks, control):
            ids.append(plan["study_id"])
            arrived.set()
            release.wait(5)
            control()
            return dict(complete=True, variants=[dict(by_status=dict(completed=1))] * 3)

        with patch("paarlauf.experiment.dispatch", side_effect=dispatch):
            preview = self.call("preview", **self.data)
            key = self.start(preview)["id"]
            self.assertTrue(arrived.wait(3))
            with self.assertRaises(ValueError):
                self.start(preview)
            self.call("pause", id=key)
            release.set()
            self.live.worker.join(5)
            self.assertEqual(self.live.status()["job"]["state"], "paused")
            self.live.close()
            self.live = Live(self.root, [], True)
            history = self.call("history")["series"]
            self.assertEqual(len(history), 1)
            self.assertNotIn(self.data["tasks"][0]["task"], json.dumps(history, ensure_ascii=False))
            resume = self.call("resume", id=key)
            self.assertEqual(resume["runs"], 9)
            self.start(resume)
            self.live.worker.join(5)
            self.assertEqual(self.live.status()["job"]["state"], "done")
            self.assertEqual(ids, [row["id"] for row in preview["queue"]])
            with self.assertRaises(ValueError):
                self.call("resume", id=key)

    def history(self):
        return self.call("history")["series"][0]

    def test_preflight_error_keeps_task_pending_without_replaying_started_work(self):
        with patch("paarlauf.experiment.dispatch", side_effect=ValueError("preflight")):
            key = self.start(self.call("preview", **self.data))["id"]
            self.live.worker.join(5)
        self.assertEqual(self.history()["state"], "failed")
        self.assertEqual(self.history()["remaining"], 4)
        self.assertEqual(self.call("resume", id=key)["runs"], 12)

    def test_cancel_during_final_report_wins_over_pending_pause(self):
        writing, release = threading.Event(), threading.Event()

        def finish(args, plan, prompt, checks, control):
            args.directory.mkdir()
            control()
            writing.set()
            release.wait(5)
            return dict(complete=False, variants=[])

        with patch("paarlauf.experiment.dispatch", side_effect=finish):
            key = self.start(self.call("preview", **self.data))["id"]
            self.assertTrue(writing.wait(3))
            self.call("pause", id=key)
            self.live.request("cancel", {"id": key})
            with self.assertRaises(ValueError):
                self.call("resume", id=key)
            release.set()
            self.live.worker.join(5)
        self.assertEqual(self.live.status()["job"]["state"], "cancelled")
        self.assertEqual(self.history()["state"], "cancelled")
        self.assertEqual(self.call("resume", id=key)["runs"], 9)

    def test_preview_mutation_cannot_change_frozen_inputs(self):
        preview = self.call("preview", **self.data)
        preview["queue"][0]["state"] = "done"
        preview["config"]["name"] = "changed"
        with patch("paarlauf.experiment.dispatch", side_effect=ValueError("preflight")):
            self.start(preview)
            self.live.worker.join(5)
        self.assertEqual(self.history()["name"], "Test")
        self.assertEqual(self.history()["remaining"], 4)

    def test_bad_journal_is_excluded_and_cannot_resume(self):
        with patch("paarlauf.experiment.dispatch", side_effect=ValueError("preflight")):
            key = self.start(self.call("preview", **self.data))["id"]
            self.live.worker.join(5)
        path = self.root / "series" / key / "series.json"
        original = json.loads(path.read_text())
        for corrupt in [dict(state="oops"), dict(order=["secret"]), dict(extra="secret"), dict(seed=True)]:
            doc = json.loads(json.dumps(original))
            doc["queue"][0].update(corrupt)
            path.write_text(json.dumps(doc))
            self.assertEqual(self.call("history")["series"], [])
            with self.assertRaises(ValueError):
                self.call("resume", id=key)

    def synthetic_work(self, *, charge=0.1, review=0.1, repeats=1):
        for v in self.data["contenders"]:
            v.update(cli="claude-code", model="sonnet")
        task = self.data["tasks"][0]
        task["code_review"] = dict(provider="claude-code", model="sonnet", guidelines=["Readable"])
        self.data.update(usd=1, total_usd=6 * repeats, tasks=[task], repeats=repeats)

        def answer(result, price):
            return dict(
                result=result,
                is_error=False,
                total_cost_usd=price,
                modelUsage={"claude-test": {}},
                usage=dict(
                    input_tokens=2,
                    output_tokens=3,
                    cache_creation_input_tokens=0,
                    cache_read_input_tokens=0,
                ),
            )

        grade = '{"ratings":[{"id":1,"score":5,"reason":"OK"}]}'
        with (
            patch("paarlauf.experiment.version", return_value="test"),
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.invoke", return_value=answer("function solve(){return 1}", charge)),
            patch("paarlauf.claude.invoke", return_value=answer(grade, review)),
        ):
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}
            docker.return_value.run.return_value = None
            key = self.start(self.call("preview", **self.data))["id"]
            self.live.worker.join(5)
        return key

    def test_review_overspend_blocks_remaining_queue_and_resume(self):
        key = self.synthetic_work(review=1.1, repeats=2)
        item = self.history()
        self.assertTrue(item["budget_blocked"])
        self.assertEqual(item["state"], "failed")
        self.assertEqual(item["remaining"], 1)
        with self.assertRaises(ValueError):
            self.call("resume", id=key)

    def test_unmeasured_work_blocks_queue_and_resume(self):
        key = self.synthetic_work(charge=None, repeats=2)
        self.assertTrue(self.history()["budget_blocked"])
        self.assertEqual(self.history()["remaining"], 1)
        with self.assertRaises(ValueError):
            self.call("resume", id=key)

    def test_recovery_rechecks_individual_call_charges(self):
        key = self.synthetic_work()
        path = self.root / "series" / key / "series.json"
        doc = json.loads(path.read_text())
        doc["state"] = "running"
        path.write_text(json.dumps(doc))
        attempts = self.root / doc["queue"][0]["id"] / "attempts.json"
        rows = json.loads(attempts.read_text())
        del rows[0]["observations"]["calls"][0]["cost_usd"]
        attempts.write_text(json.dumps(rows))
        self.assertTrue(self.history()["budget_blocked"])

    def test_recover_complete_final_report_after_crash_before_queue_update(self):
        key = self.synthetic_work()
        self.assertEqual(self.history()["state"], "done")
        path = self.root / "series" / key / "series.json"
        doc = json.loads(path.read_text())
        doc["state"] = doc["queue"][0]["state"] = "running"
        path.write_text(json.dumps(doc))
        self.assertEqual(self.history()["state"], "done")
        self.assertEqual(self.history()["queue"][0]["state"], "done")
        with self.assertRaises(ValueError):
            self.call("resume", id=key)
        result = self.root / doc["queue"][0]["id"] / "report.json"
        result.write_text("{}")
        self.assertEqual(self.history()["state"], "failed")
