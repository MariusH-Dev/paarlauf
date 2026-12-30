import json
import unittest
from unittest.mock import patch

from test_repository import CHECKS, FIXED, PRICE, Fixture

from paarlauf import repo_experiment

# A distinctive hidden check: its argument must never reach an agent.
HIDDEN = CHECKS + [{"module": "src/price.js", "export": "total", "args": [7351], "expected": 6615.9}]
GOOD = [{"value": 50}, {"value": 90}, {"value": 180}, {"value": 6615.9}]
BOUNDARY = [{"value": 50}, {"value": 100}, {"value": 180}, {"value": 6615.9}]
CONTENDERS = {
    "schema_version": 1,
    "contenders": [
        {"id": "A", "provider": "claude-code", "model": "sonnet", "effort": "low", "rules": "Be brief."},
        {
            "id": "B",
            "provider": "codex",
            "model": "gpt-test",
            "effort": "low",
            "rules": "Write a failing case first, then fix.",
        },
    ],
}


def claude_reply(files):
    return {
        "result": json.dumps({"files": files}),
        "is_error": False,
        "total_cost_usd": 0.02,
        "usage": {
            "input_tokens": 10,
            "output_tokens": 5,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        },
        "modelUsage": {"claude-sonnet-test": {}},
    }


class RepoExperiment(Fixture):
    def setUp(self):
        super().setUp()
        self.task["prompt"] = "Customers at exactly the threshold must get the discount."
        self.claude = patch("paarlauf.claude.invoke").start()
        self.codex = patch("paarlauf.codex.invoke").start()
        self.addCleanup(patch.stopall)

    def args(self, *extra, contenders=None, task=None):
        return [
            "repo-experiment",
            self.root / "out",
            "--control",
            self.control,
            "--repo",
            self.repo,
            "--task",
            self.save(task or self.task, "task.json"),
            "--contenders",
            self.save(contenders or CONTENDERS, "contenders.json"),
            "--checks",
            self.save(HIDDEN, "checks.json"),
            *extra,
        ]

    def sent(self):
        return [
            json.dumps(c.args[:2], ensure_ascii=False)
            for c in self.claude.call_args_list + self.codex.call_args_list
        ]

    def test_preview_calls_no_provider_and_no_worker(self):
        worker = self.mocked([])
        preview = self.cli(*self.args())
        self.assertTrue(preview["preview"])
        self.assertEqual([c["provider"] for c in preview["contenders"]], ["claude-code", "codex"])
        self.assertEqual(preview["hidden_checks"], 4)
        self.assertNotIn("7351", json.dumps(preview))
        self.claude.assert_not_called()
        self.codex.assert_not_called()
        worker.verify.assert_not_called()
        self.assertFalse((self.root / "out").exists())

    def test_unavailable_worker_blocks_provider_dispatch(self):
        worker = self.mocked([])
        worker.verify.side_effect = ValueError("unavailable worker")
        self.claude.return_value = claude_reply({"src/price.js": PRICE})
        self.codex.return_value = (json.dumps({"files": {"src/price.js": FIXED}}), 40)
        self.assertIn("unavailable worker", self.cli(*self.args("--live"), error=True))
        self.claude.assert_not_called()
        self.codex.assert_not_called()
        self.assertFalse((self.root / "out" / "agents.json").exists())

    def test_live_pair_judges_patches_without_sharing_hidden_checks(self):
        worker = self.mocked([BOUNDARY, GOOD])
        self.claude.return_value = claude_reply({"src/price.js": PRICE})
        self.codex.return_value = (
            "```json\n" + json.dumps({"files": {"src/price.js": FIXED}}) + "\n```",
            40,
        )
        result = self.cli(*self.args("--live"))
        self.assertEqual([a["status"] for a in result["agents"]], ["answered", "answered"])
        judged = result["judged"]["variants"]
        self.assertEqual([(v["id"], v["defects"]) for v in judged], [("A", 1), ("B", 0)])
        self.assertEqual(judged[0]["files_changed"], [])
        self.assertTrue(result["repo_unchanged"])
        for payload in self.sent():
            self.assertNotIn("7351", payload)
            self.assertNotIn("expected", payload)
            self.assertIn("exactly the threshold", payload)
            self.assertNotIn("uncommitted", payload)
        # Each contender gets its own rules; both see the same committed files.
        self.assertIn("Be brief.", self.claude.call_args.args[1])
        self.assertIn("failing case first", self.codex.call_args.args[1])
        self.assertEqual(self.claude.call_args.args[0], self.codex.call_args.args[0])
        # Rerunning reuses the recorded answers and verdicts.
        self.assertEqual(result, self.cli(*self.args("--live")))
        self.assertEqual((self.claude.call_count, self.codex.call_count), (1, 1))
        self.assertEqual(worker.run_modules.call_count, 2)
        self.cli(*self.args("--live", "--tokens", "500"), error=True)

    def test_invalid_patch_keeps_an_outcome_and_is_not_judged(self):
        worker = self.mocked([GOOD])
        self.claude.return_value = claude_reply({"src/price.js": FIXED})
        self.codex.return_value = (json.dumps({"files": {"src/other.js": "x"}}), 40)
        result = self.cli(*self.args("--live"))
        b = result["agents"][1]
        self.assertEqual((b["status"], b["error"]), ("failed", "invalid or missing variant file path"))
        self.assertEqual([v["id"] for v in result["judged"]["variants"]], ["A"])
        self.assertEqual(worker.run_modules.call_count, 1)

    def test_patch_format_is_strict(self):
        files = ["src/price.js", "src/rates.js"]
        self.assertEqual(
            repo_experiment.parse_patch('{"files": {"src/price.js": "x"}}', files), {"src/price.js": "x"}
        )
        for text in (
            "not json",
            "[]",
            '{"files": {}}',
            '{"files": {"src/price.js": 1}}',
            '{"files": {"../x.js": "x"}}',
            '{"files": {"src/price.js": "x"}, "note": "y"}',
            '{"files": {"src/price.js": "x", "src/price.js": "y"}}',
            '{"files": ["src/price.js"]}',
            '{"files": {"src/price.js": "' + "x" * 70000 + '"}}',
        ):
            with self.assertRaises(ValueError, msg=text[:60]):
                repo_experiment.parse_patch(text, files)

    def test_cancel_stops_before_the_next_agent_and_resume_never_repeats_a_call(self):
        worker = self.mocked([GOOD, GOOD])

        def cancel(*_):
            self.save(
                {
                    "authorized": True,
                    "foreground": False,
                    "low_battery": False,
                    "locked": False,
                    "cancel": True,
                    "wall_s": 600,
                },
                "control.json",
            )
            return claude_reply({"src/price.js": FIXED})

        self.claude.side_effect = cancel
        self.assertIn("cancelled", self.cli(*self.args("--live"), error=True))
        self.codex.assert_not_called()
        worker.run_modules.assert_not_called()
        self.save(
            {
                "authorized": True,
                "foreground": False,
                "low_battery": False,
                "locked": False,
                "cancel": False,
                "wall_s": 600,
            },
            "control.json",
        )
        self.codex.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.cli(*self.args("--live"))
        result = self.cli(*self.args("--live"))
        self.assertEqual([a["status"] for a in result["agents"]], ["answered", "failed"])
        self.assertTrue(result["agents"][1]["interrupted"])
        self.assertEqual((self.claude.call_count, self.codex.call_count), (1, 1))
        self.assertEqual([v["id"] for v in result["judged"]["variants"]], ["A"])

    def test_rejects_invalid_contenders_and_tasks_without_prompt(self):
        self.mocked([])
        same = {
            "schema_version": 1,
            "contenders": [
                {
                    "id": "A",
                    "provider": "codex",
                    "model": "gpt-test",
                    "effort": "low",
                    "rules": "Plan first.",
                },
                {
                    "id": "B",
                    "provider": "codex",
                    "model": "gpt-test",
                    "effort": "low",
                    "rules": "Test first.",
                },
            ],
        }
        self.assertEqual(len(self.cli(*self.args(contenders=same))["contenders"]), 2)
        one = {**CONTENDERS, "contenders": CONTENDERS["contenders"][:1]}
        pi_effort = {
            **CONTENDERS,
            "contenders": [
                CONTENDERS["contenders"][0],
                {"id": "B", "provider": "pi", "model": "example/model", "effort": "low"},
            ],
        }
        unknown = {
            **CONTENDERS,
            "contenders": [CONTENDERS["contenders"][0], {"id": "B", "provider": "shell", "model": "bash"}],
        }
        tools = {
            **CONTENDERS,
            "contenders": [
                CONTENDERS["contenders"][0],
                {**CONTENDERS["contenders"][1], "tools": ["shell"]},
            ],
        }
        for config in (one, pi_effort, unknown, tools):
            self.cli(*self.args(contenders=config), error=True)
        task = {k: v for k, v in self.task.items() if k != "prompt"}
        self.assertIn("task prompt", self.cli(*self.args(task=task), error=True))
        self.claude.assert_not_called()
        self.codex.assert_not_called()


if __name__ == "__main__":
    unittest.main()
