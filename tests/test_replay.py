import json
from unittest.mock import patch

from test_exchange import CLI


class Replay(CLI):
    def setUp(self):
        super().setUp()
        self.policy = {
            "authorized": True,
            "foreground": False,
            "low_battery": False,
            "locked": False,
            "cancel": False,
            "wall_s": 180,
        }
        self.job = self.root / "job"
        self.args = ["replay", self.job, "--control", self.save(self.policy), "--pairs", "2"]

    def test_denies_unsafe_conditions_and_insufficient_reservation(self):
        with patch("paarlauf.runner.Docker.verify") as verify:
            for field in self.policy:
                self.save(dict(self.policy, **{field: 10 if field == "wall_s" else not self.policy[field]}))
                self.cli(*self.args, error=True)
            verify.assert_not_called()

    def test_crash_reconciles_once_and_does_not_repeat_or_rebill(self):
        with patch("paarlauf.replay.Docker") as docker:
            worker = docker.return_value
            worker.verify.return_value = {"platform": "linux/arm64"}
            worker.run.side_effect = KeyboardInterrupt
            with self.assertRaises(KeyboardInterrupt):
                self.cli(*self.args)
            rows = json.loads((self.job / "attempts.json").read_text())
            self.assertEqual(len(rows), 1)
            self.assertIsNone(rows[0]["status"])
            worker.run.side_effect = ValueError("fixture failure")
            report = self.cli(*self.args)
            self.assertEqual(worker.run.call_count, 4)
            self.assertEqual(report, self.cli(*self.args))
            self.assertEqual(worker.run.call_count, 4)
            self.assertEqual(sum(v["by_status"]["failed"] for v in report["variants"]), 4)
            self.assertEqual(sum(v["work_usd"] for v in report["variants"]), 0)
            self.assertTrue(worker.clean.called)
            self.cli(*self.args, "--seed", "99", error=True)

    def test_revocation_stops_dispatch_and_export(self):
        with patch("paarlauf.replay.Docker") as docker:
            worker = docker.return_value
            worker.verify.return_value = {"platform": "linux/arm64"}

            def revoke(*args):
                self.save(dict(self.policy, authorized=False))
                args[-1]()

            worker.run.side_effect = revoke
            self.cli(*self.args, error=True)
            self.assertEqual(worker.run.call_count, 1)
            self.assertFalse((self.job / "report.json").exists())
            rows = json.loads((self.job / "attempts.json").read_text())
            self.assertEqual(rows[0]["status"], "cancelled")

    def test_replay_never_reconciles_a_foreign_study(self):
        self.job.mkdir()
        (self.job / "plan.json").write_text(json.dumps(self.plan))
        self.rows[0].update(status=None, ended_at=None, accepted=None)
        before = json.dumps(self.rows)
        (self.job / "attempts.json").write_text(before)
        with patch("paarlauf.replay.Docker") as docker:
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}
            self.cli(*self.args, error=True)
            docker.return_value.clean.assert_not_called()
        self.assertEqual((self.job / "attempts.json").read_text(), before)
