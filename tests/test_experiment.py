"""CLI integration with deterministic substitutes for Claude and the Docker daemon."""

import json
import subprocess
from unittest.mock import patch

from test_exchange import CLI


class Experiment(CLI):
    def setUp(self):
        super().setUp()
        self.study = self.root / "live-example"
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "--quiet")
        (self.repo / "calc.js").write_text("function calc(x) { return x }")
        self.git("add", "calc.js")
        self.git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "base",
        )
        self.base = self.git("rev-parse", "HEAD")
        (self.repo / "calc.js").write_text("uncommitted")
        task = self.root / "task"
        task.write_text("Add one.")
        checks = self.save([{"input": 41, "expected": 42}], "checks")
        self.args = [
            "experiment",
            self.study,
            "--repo",
            self.repo,
            "--source",
            "calc.js",
            "--function",
            "calc",
            "--task",
            task,
            "--checks",
            checks,
            "--name",
            "Add",
            "--control",
            "examples/control.json",
            "--wall-s",
            "60",
        ]

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.repo, *args], text=True).strip()

    def test_preview_freezes_committed_input_without_model_or_docker(self):
        preview = self.cli(*self.args)
        self.assertEqual(preview["base"], self.base)
        self.assertEqual(preview["origin"], "local")
        self.assertEqual([v["workflow"] for v in preview["variants"]], ["direct", "test-review"])
        self.assertFalse(self.study.exists())
        self.cli(*self.args, "--source", "../task", error=True)
        self.cli(*self.args, "--b", "direct", error=True)
        self.cli(*self.args, "--function", "bad()", error=True)
        self.cli(*self.args, "--checks", self.save([]), error=True)

    def test_optional_code_review_file(self):
        path = self.save(dict(provider="codex", model="grader", guidelines=["Readable names"]), "rubric")
        original = self.cli(*self.args)["conditions"]
        graded = self.cli(*self.args, "--code-review", path)["conditions"]
        self.assertNotEqual(original["rubric"], graded["rubric"])
        self.assertEqual(original["prompt"], graded["prompt"])
        path.write_text("null")
        self.cli(*self.args, "--code-review", path, error=True)

    @staticmethod
    def response(result):
        return {
            "result": result,
            "is_error": False,
            "total_cost_usd": 0.02,
            "modelUsage": {"claude-test": {}},
            "usage": {
                "input_tokens": 23,
                "output_tokens": 15,
                "cache_creation_input_tokens": 2,
                "cache_read_input_tokens": 10,
            },
        }

    def test_live_pair_counts_review_and_repairs_only_after_reproduction(self):
        def answer(prompt, *args):
            self.assertNotIn("41", json.dumps(prompt))
            if "candidate" in prompt:
                return self.response('{"input":0,"expected":1}')
            self.assertIn("return x", prompt["source"])
            self.assertNotIn("uncommitted", prompt["source"])
            code = "x+1" if "failure" in prompt else "x"
            return self.response("function calc(x) { return " + code + " }")

        with (
            patch("paarlauf.experiment.invoke", side_effect=answer, create=True) as calls,
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.version", return_value="test", create=True),
        ):
            worker = docker.return_value
            worker.verify.return_value = {"platform": "linux/arm64"}
            worker.run.side_effect = lambda *a: a[2]["value"] + int("x+1" in a[2]["source"])
            report = self.cli(*self.args, "--live")
            a, b = report["variants"]
            self.assertEqual((a["accepted"], a["work_usd"]), (0, 0.02))
            self.assertEqual((b["accepted"], b["work_usd"]), (1, 0.06))
            self.assertEqual(calls.call_count, 4)
            rows = json.loads((self.study / "attempts.json").read_text())
            self.assertEqual(sorted(r["tokens"] for r in rows), [50, 150])
            self.assertTrue(all(set(c.args[2]) == {"source", "value"} for c in worker.run.call_args_list))
            self.cli(*self.args, "--live", error=True)
            self.assertEqual(calls.call_count, 4)

    def test_long_slot_bounds_reproduction_and_passing_review_needs_no_repair(self):
        import time

        def run(job, program, data, deadline, control):
            self.assertLessEqual(deadline - time.monotonic(), 60)
            return data["value"] + 1

        def answer(prompt, *args):
            result = '{"input":0,"expected":1}' if "candidate" in prompt else "function calc(x){return x+1}"
            return self.response(result)

        with (
            patch("paarlauf.experiment.invoke", side_effect=answer) as calls,
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.version", return_value="test"),
        ):
            docker.return_value.run.side_effect = run
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}
            policy = dict(authorized=True, cancel=False, foreground=False, low_battery=False, locked=False)
            report = self.cli(
                *self.args,
                "--live",
                "--wall-s",
                "120",
                "--control",
                self.save(dict(policy, wall_s=300), "policy"),
            )
            self.assertEqual(calls.call_count, 3)
            self.assertEqual([v["accepted"] for v in report["variants"]], [1, 1])

    def test_ui_exposes_model_and_evaluation_without_raw_observations(self):
        from paarlauf.ui import snapshot

        self.plan["suite"] = "claude-function-v1"
        self.rows[0]["observations"] = {
            "calls": [{"stage": "implement", "raw": "private"}],
            "checks": 7,
            "reproduced": False,
            "test": "private",
        }
        view = snapshot(self.plan, self.rows)
        self.assertNotIn("private", json.dumps(view))
        self.assertEqual(
            view["attempts"][0]["evaluation"], {"stages": ["implement"], "checks": 7, "reproduced": False}
        )
        obs = self.rows[0]["observations"]
        obs["calls"][0]["model"] = "claude-sonnet-5-5"
        obs["error"] = "invalid or missing model consistency"
        view = snapshot(self.plan, self.rows)
        details = view["attempts"][0]["evaluation"]
        self.assertTrue(details["model_conflict"])
        self.assertEqual(details["models"], ["claude-sonnet-5-5"])
        self.assertNotIn("private", json.dumps(view))

    def test_cancelled_and_missing_usage_never_redispatch(self):
        from paarlauf.runner import Stopped

        with (
            patch("paarlauf.experiment.invoke", side_effect=Stopped("cancelled")) as calls,
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.version", return_value="test"),
        ):
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}
            self.cli(*self.args, "--live", error=True)
            rows = json.loads((self.study / "attempts.json").read_text())
            self.assertEqual(rows[0]["status"], "cancelled")
            self.assertIsNone(rows[0]["tokens"])
            self.assertFalse((self.study / "report.json").exists())
            self.assertEqual(calls.call_count, 1)
            self.args[1] = self.root / "other"
            calls.side_effect = None
            calls.return_value = {"is_error": True}
            report = self.cli(*self.args, "--live")
            self.assertFalse(report["complete"])
            self.assertIsNone(report["variants"][0]["work_usd"])
            self.assertEqual(calls.call_count, 2)

    def test_denied_control_and_empty_tasks_do_not_start_anything(self):
        with patch("paarlauf.experiment.invoke") as calls, patch("paarlauf.runner.Docker") as docker:
            self.cli(*self.args, "--live", "--wall-s", "120", error=True)
            policy = dict(
                authorized=False,
                cancel=False,
                foreground=False,
                low_battery=False,
                locked=False,
                wall_s=300,
            )
            self.cli(*self.args, "--live", "--control", self.save(policy), error=True)
            (self.root / "task").write_text("   \n")
            self.cli(*self.args, "--live", error=True)
            calls.assert_not_called()
            docker.assert_not_called()
            self.assertFalse(self.study.exists())

    def test_overrun_keeps_observed_usage_and_stops_before_another_call(self):
        response = self.response("function calc(x){return x+1}")
        with (
            patch("paarlauf.experiment.invoke", return_value=response) as calls,
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.version", return_value="test"),
        ):
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}
            report = self.cli(*self.args, "--live", "--usd", "0.01")
            self.assertFalse(report["complete"])
            self.assertEqual(report["variants"][0]["by_status"]["failed"], 1)
            self.assertIsNone(report["variants"][0]["work_usd"])
            rows = json.loads((self.study / "attempts.json").read_text())
            self.assertEqual(rows[0]["observations"]["calls"][0]["cost_usd"], 0.02)
            self.assertEqual(calls.call_count, 1)
            docker.return_value.run.assert_not_called()

    def test_optional_limits_preserve_usage_and_claude_arguments(self):
        response = self.response("function calc(x){return x+1}")
        response["total_cost_usd"] = 15.25
        response["usage"]["input_tokens"] = 200000
        defaults = self.cli(*self.args)["budget"]
        self.assertEqual((defaults["usd"], defaults["tokens"]), (1, 100000))
        for i, (usd, tokens) in enumerate(((None, None), (25.5, None), (None, 500000), (25.5, 500000))):
            folder = self.root / str(i)
            flags = [
                *self.args[2:],
                "--b",
                "self-check",
                "--usd",
                usd or "none",
                "--tokens",
                tokens or "none",
            ]
            with (
                self.subTest(usd=usd, tokens=tokens),
                patch("paarlauf.runner.Docker") as docker,
                patch("paarlauf.experiment.version", return_value="test"),
                patch(
                    "paarlauf.claude.run_process", return_value=(0, json.dumps(response).encode())
                ) as proc,
            ):
                docker.return_value.verify.return_value = {"platform": "linux/arm64"}
                docker.return_value.run.return_value = 42
                report = self.cli("experiment", folder, *flags, "--live")
                budget = json.loads((folder / "plan.json").read_text())["budget"]
                self.assertEqual((budget["usd"], budget["tokens"]), (usd, tokens))
                self.assertEqual([v["work_usd"] for v in report["variants"]], [15.25, 15.25])
                rows = json.loads((folder / "attempts.json").read_text())
                self.assertEqual([r["tokens"] for r in rows], [200027, 200027])
                self.assertEqual(proc.call_count, 2)
                for call in proc.call_args_list:
                    command = call.args[0]
                    if usd is None:
                        self.assertNotIn("--max-budget-usd", command)
                    else:
                        self.assertEqual(float(command[command.index("--max-budget-usd") + 1]), usd)

    def test_token_limit_remains_active_without_dollar_limit(self):
        response = self.response("function calc(x){return x+1}")
        with (
            patch("paarlauf.experiment.invoke", return_value=response) as calls,
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.version", return_value="test"),
        ):
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}
            report = self.cli(*self.args, "--live", "--usd", "none", "--tokens", "49")
            self.assertFalse(report["complete"])
            self.assertEqual(calls.call_count, 1)
            (row,) = json.loads((self.study / "attempts.json").read_text())
            self.assertEqual(row["status"], "failed")
            self.assertEqual(row["cost_usd"], 0.02)
            self.assertIsNone(row["tokens"])
            self.assertEqual(row["observations"]["calls"][0]["tokens"], 50)

    def test_compare_models_or_effort_changes_exactly_one_setting(self):
        plan = self.cli(*self.args, "--model", "sonnet", "--model-b", "opus", "--effort", "medium")
        self.assertEqual(plan["factor"], "model")
        self.assertEqual(
            [(v["workflow"], v["model"], v["config"]) for v in plan["variants"]],
            [("direct", "sonnet", "effort-medium"), ("direct", "opus", "effort-medium")],
        )
        plan = self.cli(*self.args, "--a", "test-review", "--effort-b", "high")
        self.assertEqual(plan["factor"], "model")
        self.assertEqual(
            [(v["workflow"], v["model"], v["config"]) for v in plan["variants"]],
            [("test-review", "sonnet", "effort-low"), ("test-review", "sonnet", "effort-high")],
        )
        for flags in (
            ["--model-b", "sonnet"],
            ["--model-b", "SONNET"],
            ["--effort-b", "low"],
            ["--effort-b", "invalid"],
            ["--model-b", "-bad"],
            ["--model-b", "bad name"],
            ["--effort-b", "high", "--b", "test-review"],
            ["--model-b", "opus", "--effort-b", "high"],
        ):
            self.cli(*self.args, *flags, error=True)

    def test_model_and_effort_flags_apply_to_every_review_call(self):
        def answer(prompt, system, model, effort, remaining, deadline, control):
            text = '{"input":0,"expected":1}' if "candidate" in prompt else "function calc(x){return x+1}"
            return dict(self.response(text), modelUsage={"claude-" + model: {}})

        with (
            patch("paarlauf.experiment.invoke", side_effect=answer) as calls,
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.version", return_value="test"),
        ):
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}
            docker.return_value.run.side_effect = lambda *a: a[2]["value"] + 1
            report = self.cli(
                *self.args, "--live", "--a", "test-review", "--model-b", "opus", "--effort", "high"
            )
            self.assertEqual([v["accepted"] for v in report["variants"]], [1, 1])
            self.assertEqual(
                [c.args[2:4] for c in calls.call_args_list],
                [("sonnet", "high")] * 2 + [("opus", "high")] * 2,
            )
            self.args[1] = self.root / "effort-pair"
            calls.reset_mock()
            report = self.cli(*self.args, "--live", "--model", "opus", "--effort-b", "max")
            self.assertEqual([v["accepted"] for v in report["variants"]], [1, 1])
            self.assertEqual(
                [c.args[2:4] for c in calls.call_args_list], [("opus", "low"), ("opus", "max")]
            )

    def test_model_alias_collision_or_drift_fails_with_cost_preserved(self):
        for option, observed in (("--model-b", "claude-test"), ("--effort-b", "claude-other")):
            self.args[1] = self.root / option[2:]
            response = self.response("function calc(x){return x+1}")
            with (
                patch(
                    "paarlauf.experiment.invoke",
                    side_effect=[response, dict(response, modelUsage={observed: {}})],
                ),
                patch("paarlauf.runner.Docker") as docker,
                patch("paarlauf.experiment.version", return_value="test"),
            ):
                docker.return_value.verify.return_value = {"platform": "linux/arm64"}
                docker.return_value.run.return_value = 42
                report = self.cli(*self.args, "--live", option, "opus" if option == "--model-b" else "high")
                a, b = report["variants"]
                self.assertEqual(a["accepted"], 1)
                self.assertEqual(b["by_status"]["failed"], 1)
                self.assertEqual(b["work_usd"], 0.02)
                self.assertIsNone(b["defects_total"])

    def test_codex_bundle_keeps_unknown_spend_and_counts_cached_input_once(self):
        flags = ["--codex-model", "gpt-6-sol", "--codex-effort", "high"]
        plan = self.cli(*self.args, *flags)
        self.assertEqual(plan["factor"], "bundle")
        self.assertEqual(plan["variants"][1]["config"], "effort-high")
        for extra in (["--model-b", "opus"], ["--b", "test-review"], ["--codex-effort", "max"]):
            self.cli(*self.args, *flags, *extra, error=True)
        self.cli(*self.args, "--codex-effort", "high", error=True)
        code = "function calc(x){return x+1}"
        events = [
            {"type": "item.completed", "item": {"type": "agent_message", "text": code}},
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": 40,
                    "cached_input_tokens": 30,
                    "output_tokens": 12,
                    "reasoning_output_tokens": 4,
                },
            },
        ]
        with (
            patch("paarlauf.experiment.invoke", return_value=self.response(code)),
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.version", return_value="Claude"),
            patch("paarlauf.codex.version", return_value="codex-cli 1"),
            patch(
                "paarlauf.codex.run_process",
                return_value=(0, b"\n".join(json.dumps(e).encode() for e in events)),
            ) as proc,
        ):
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}
            docker.return_value.run.return_value = 42
            report = self.cli(*self.args, *flags, "--live")
            a, b = report["variants"]
            self.assertEqual((a["accepted"], b["accepted"]), (1, 1))
            self.assertIsNone(b["work_usd"])
            self.assertEqual(b["cli"], "codex-cli 1")
            rows = json.loads((self.study / "attempts.json").read_text())
            row = next(r for r in rows if r["variant"]["id"] == "B")
            self.assertEqual(row["tokens"], 52)
            argv, payload = proc.call_args.args[:2]
            self.assertNotIn(b"41", payload)
            for arg in ("--ignore-user-config", "--ephemeral", "read-only", "shell_tool", "gpt-6-sol"):
                self.assertIn(arg, argv)

    def test_codex_rejects_tools_failures_or_missing_usage(self):
        from paarlauf.codex import parse_events

        message = {"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}}
        end = {"type": "turn.completed", "usage": {"input_tokens": 12, "output_tokens": 3}}
        for events in (
            [message],
            [end],
            [message, end, end],
            [message, {"type": "turn.failed"}, end],
            [{"type": "item.started", "item": {"type": "command_execution"}}, message, end],
        ):
            with self.assertRaises(ValueError):
                parse_events(b"\n".join(json.dumps(e).encode() for e in events))

    def test_codex_local_pair_never_calls_claude(self):
        flags = [
            "--codex-model",
            "gpt-test",
            "--local-provider",
            "lmstudio",
            "--local-model",
            "org/local_1",
        ]
        plan = self.cli(*self.args, *flags)
        self.assertEqual([v["cli"] for v in plan["variants"]], ["codex", "lmstudio"])
        self.assertEqual(plan["variants"][1]["config"], "server-default")
        self.assertEqual(plan["budget"]["usd"], 0)
        code = "function calc(x){return x+1}"
        with (
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.version") as version,
            patch("paarlauf.experiment.invoke") as claude,
            patch("paarlauf.codex.version", return_value="codex-cli 1"),
            patch("paarlauf.codex.invoke", return_value=(code, 99)) as codex,
            patch("paarlauf.local_models.models", return_value=["org/local_1"]),
            patch("paarlauf.local_models.invoke", return_value=(code, 53)) as local,
        ):
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}
            docker.return_value.run.return_value = 42
            report = self.cli(*self.args, *flags, "--live")
            version.assert_not_called()
            claude.assert_not_called()
            self.assertEqual(codex.call_args.args[0], local.call_args.args[0])
            self.assertNotIn("41", json.dumps(local.call_args.args[0]))
            for variant in report["variants"]:
                self.assertEqual(variant["accepted"], 1)
                self.assertIsNone(variant["work_usd"])

    def test_local_preflight_and_invalid_pairings(self):
        flags = ["--local-provider", "ollama", "--local-model", "test:7b"]
        plan = self.cli(*self.args, *flags)
        self.assertEqual([v["cli"] for v in plan["variants"]], ["claude-code", "ollama"])
        for extra in (
            flags[:2],
            flags[2:],
            flags + ["--model-b", "opus"],
            flags + ["--local-model", "foo:cloud"],
            flags + ["--local-model", "https://example.com"],
        ):
            self.cli(*self.args, *extra, error=True)
        with (
            patch("paarlauf.runner.Docker"),
            patch("paarlauf.local_models.models", return_value=[]),
            patch("paarlauf.experiment.invoke") as claude,
            patch("paarlauf.codex.invoke") as codex,
        ):
            self.cli(*self.args, *flags, "--live", error=True)
            claude.assert_not_called()
            codex.assert_not_called()
