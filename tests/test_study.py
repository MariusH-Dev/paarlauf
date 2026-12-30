import hashlib
import json

from test_exchange import CLI


class Study(CLI):
    def setUp(self):
        super().setUp()
        self.study = self.root / "study"
        self.template = self.save(self.plan, "template")
        self.prepare = [
            "plan",
            self.study,
            "--template",
            self.template,
            "--pairs",
            "2",
            "--prompt",
            self.template,
            "--fixtures",
            self.template,
            "--rubric",
            self.template,
            "--hidden-checks",
            self.template,
        ]
        self.record = [
            "record",
            self.study,
            "--confirm-conditions",
            "--started-at",
            "2026-12-15T10:01:00Z",
            "--ended-at",
            "2026-12-15T10:02:00Z",
            "--tokens",
            "123",
            "--elapsed-s",
            "60",
            "--judge-cost-usd",
            "0",
        ]

    def test_hashes_inputs_and_never_overwrites(self):
        plan = self.cli(*self.prepare)
        self.assertEqual(len(plan["slots"]), 4)
        self.assertEqual(
            plan["conditions"]["prompt"], hashlib.sha256(self.template.read_bytes()).hexdigest()
        )
        self.assertNotEqual(plan["study_id"], self.plan["study_id"])
        self.cli(*self.prepare, error=True)
        self.assertEqual(json.loads((self.study / "attempts.json").read_text()), [])

    def test_record_failures_and_compare_within_pairs(self):
        self.cli(*self.prepare)
        self.cli(*self.record, "timeout", "--slot", "A1", "--cost-usd", "1")
        self.cli(*self.record, "pass", "--slot", "A1", "--cost-usd", "3", error=True)
        retry = self.record.copy()
        retry[retry.index("2026-12-15T10:02:00Z")] = "2026-12-15T10:03:00Z"
        retry[retry.index("2026-12-15T10:01:00Z")] = "2026-12-15T10:02:00Z"
        self.cli(*retry, "pass", "--slot", "A1", "--cost-usd", "2")
        self.cli(*self.record, "reject", "--slot", "B1", "--defects", "1")
        result = self.cli("status", self.study)
        self.assertEqual(result["pairs"][0]["baseline_only"], 1)
        self.assertEqual(result["pairs"][0]["unresolved"], 1)
        self.assertEqual(result["variants"][0]["work_usd"], 3)
        self.assertIsNone(result["variants"][1]["work_usd"])
        self.assertEqual(len(result["unstarted"]), 2)
        self.assertFalse(result["complete"])
        self.assertEqual(len(json.loads((self.study / "attempts.json").read_text())), 3)

    def test_judgment_matches_frozen_checks(self):
        plan = self.cli(*self.prepare)
        result = {
            "schema_version": 1,
            "attempt_id": "trial",
            "status": "completed",
            "accepted": True,
            "defects": 0,
            "judge_cost_usd": 0,
            "judge_s": 1,
            "checks": 2,
            "platform": "linux/arm64",
            "inputs": {
                "hidden_checks": "0" * 64,
                "solution_sha256": "1" * 64,
                "image": "image",
                "evaluator": "js-function-v1",
            },
        }
        args = [*self.record[:-2], "judged", "--slot", "A1", "--judgment"]
        self.cli(*args, self.save(result), error=True)
        result["inputs"]["hidden_checks"] = plan["conditions"]["hidden_checks"]
        self.assertTrue(self.cli(*args, self.save(result))["accepted"])
        self.assertEqual(self.cli("status", self.study)["variants"][0]["accepted"], 1)
