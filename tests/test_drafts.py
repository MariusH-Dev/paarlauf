import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from paarlauf import runner, setup
from paarlauf.ui_live import Live

FUNCTION = dict(
    name="Double",
    function="twice",
    task="Return twice the given integer.",
    checks=[dict(input=0, expected=0), dict(input=-2, expected=-4)],
    guidelines=["Avoid side effects."],
)
REPO = dict(
    task_id="double",
    files=["calc.py"],
    task="Double each input.",
    visible="",
    checks=[dict(command="python3 calc.py -1", expected="-2")],
)
STUDY = dict(
    task_id="Review",
    task_class="bugfix",
    a="Direct",
    b="Review",
    prompt="Fix the example.",
    fixtures="2",
    rubric="Check output.",
    hidden_checks="4",
)


class DraftTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.live = Live(Path(tmp.name), [], library=True)
        self.data = dict(
            kind="function", description="Double an integer", provider="codex", model="demo", confirm=True
        )

    def draft(self, **changes):
        return setup.api(self.live, "POST", "/api/setup/draft", self.data | changes)

    def test_description_only_and_no_launch_or_stored_data(self):
        with patch("paarlauf.codex.invoke", return_value=(json.dumps(FUNCTION), 31)) as ask:
            reply = self.draft()
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(ask.call_args.args[0], {"description": "Double an integer"})
        self.assertEqual(reply["usage"], {"tokens": 31})
        self.assertEqual(reply["draft"]["starter"], "function twice(input) {\n  // TODO\n}")
        self.assertEqual(reply["draft"]["checks"], FUNCTION["checks"])
        self.assertFalse(self.live.pending or self.live.job or self.live.worker)
        self.assertFalse(list(self.live.workspace.iterdir()))

    def test_approval_scope_and_single_worker(self):
        with patch("paarlauf.codex.invoke") as ask:
            for changes in (
                dict(confirm=False),
                dict(confirm=1),
                dict(files=["private"]),
                dict(kind="unknown"),
                dict(description="   "),
                dict(description="x" * 9000),
                dict(provider="other"),
                dict(model="--help"),
            ):
                with self.assertRaises(ValueError):
                    self.draft(**changes)
            self.live.enabled = False
            with self.assertRaises(ValueError):
                self.draft()
            self.live.enabled = True
            self.live.worker = threading.current_thread()
            with self.assertRaises(ValueError):
                self.draft()
            ask.assert_not_called()

    def test_bad_output_is_never_applied_or_retried(self):
        for bad in (
            dict(FUNCTION, checks=[]),
            dict(FUNCTION, confirm=True),
            dict(FUNCTION, function="a.b"),
            dict(FUNCTION, checks=[{"input": 1}]),
            dict(FUNCTION, usd=20),
            dict(FUNCTION, checks=[dict(input=0, expected=9), dict(input=0, expected=8)]),
        ):
            with patch("paarlauf.codex.invoke", return_value=(json.dumps(bad), 5)) as ask:
                self.assertEqual(self.draft()["error"], "format")
                self.assertIsNone(self.live.worker)
                self.assertEqual(ask.call_count, 1)
        for error in (ValueError("private"), runner.Stopped("timeout")):
            with patch("paarlauf.codex.invoke", side_effect=error):
                reply = self.draft()
                self.assertIn(reply["error"], ("provider", "timeout"))
                self.assertNotIn("private", json.dumps(reply))
                self.assertIsNone(self.live.worker)

    def test_local_inventory_and_scoped_git_task(self):
        with (
            patch("paarlauf.local_models.models", return_value=["small"]),
            patch("paarlauf.local_models.invoke", return_value=(json.dumps(FUNCTION), 20)) as call,
        ):
            for provider in ("lmstudio", "ollama"):
                self.assertEqual(
                    self.draft(kind="git", provider=provider, model="missing")["error"], "provider"
                )
                with self.assertRaises(ValueError):
                    self.draft(provider=provider, model="tiny:cloud")
                self.assertEqual(
                    self.draft(kind="git", provider=provider, model="small")["draft"], FUNCTION
                )
            self.assertEqual(call.call_count, 2)

    def test_repository_commands_are_only_data(self):
        with patch("paarlauf.pi.invoke", return_value=(json.dumps(REPO), 22)):
            self.assertEqual(
                self.draft(kind="repository", provider="pi", model="example/model")["draft"], REPO
            )
        for bad in (
            dict(REPO, files=["../secret"]),
            dict(REPO, base="a" * 40),
            dict(REPO, checks=[dict(command="ok", expected=7)]),
        ):
            with patch("paarlauf.codex.invoke", return_value=(json.dumps(bad), 2)):
                self.assertEqual(self.draft(kind="repository")["error"], "format")

    def test_manual_study_and_claude_usage(self):
        response = dict(
            result=json.dumps(STUDY),
            is_error=False,
            total_cost_usd=0.1,
            usage=dict(
                input_tokens=2, output_tokens=7, cache_creation_input_tokens=0, cache_read_input_tokens=0
            ),
            modelUsage={"demo": {}},
        )
        with patch("paarlauf.claude.invoke", return_value=response) as ask:
            reply = self.draft(kind="study", provider="claude-code")
            self.assertEqual(reply["draft"], STUDY)
            self.assertEqual(reply["usage"]["cost_usd"], 0.1)
            self.assertEqual(ask.call_args.args[4], 1)
