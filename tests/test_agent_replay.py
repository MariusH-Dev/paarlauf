"""Small pinned Python repository. No submitted program runs on the controller."""

import argparse
import copy
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from test_repository import Fixture

from paarlauf import agent_replay as ar
from paarlauf import runner, study
from paarlauf.ui_live import Live

BASE = "from config import AGE\ndef valid(age): return age > AGE\n"
FIXED = "from rules.age import valid\n"
RULE = "from config import AGE\ndef valid(age): return age >= AGE\n"
TEST = "python3 -c 'from policy import valid; assert valid(18)'"
CHECKS = [
    {
        "files": {"private.py": "from policy import valid\nprint(valid(7351), valid(18))\n"},
        "command": "python3 private.py",
        "expected": "True True",
    }
]
CONTENDER = {"id": "A", "provider": "codex", "model": "model-test", "effort": "low"}
CONFIG = {
    "schema_version": 1,
    "contenders": [
        CONTENDER,
        dict(CONTENDER, id="B", skills="check boundaries", rules="Keep it short.", review=True),
    ],
}
FINISH = {"action": "finish"}


def parse(*argv):
    parser = argparse.ArgumentParser()
    ar.commands(parser.add_subparsers())
    return parser.parse_args(["agent-replay", *map(str, argv)])


class Replay(Fixture):
    def setUp(self):
        super().setUp()
        (self.repo / "policy.py").write_text(BASE)
        (self.repo / "config.py").write_text("AGE = 18\n")
        (self.repo / "pointer").symlink_to("policy.py")
        self.git("add", "config.py", "policy.py", "pointer")
        self.git("commit", "-qm", "before")
        self.base = self.git("rev-parse", "HEAD").strip()
        (self.repo / "policy.py").write_text("later solution")
        self.git("commit", "-qam", "after")
        (self.repo / "config.py").write_text("uncommitted")
        self.task = dict(
            schema_version=1,
            task_id="ages",
            base=self.base,
            files=["policy.py", "config.py"],
            prompt="Include the minimum age.",
        )
        self.args = parse(
            self.root / "trial",
            "--repo",
            self.repo,
            "--task",
            self.save(self.task),
            "--control",
            self.control,
            "--checks",
            self.save(CHECKS, "checks.json"),
            "--contenders",
            self.save(CONFIG, "agents.json"),
            "--live",
        )
        self.worker = patch("paarlauf.runner.Docker").start().return_value
        self.worker.verify.return_value = {"platform": "linux/arm64"}
        self.worker.run.return_value = dict(exit=0, stdout="True True\n", stderr="", truncated=False)
        patch("paarlauf.codex.version", return_value="codex test").start()
        self.ask = patch("paarlauf.codex.invoke", return_value=(json.dumps(FINISH), 10)).start()
        self.addCleanup(patch.stopall)

    def test_preview_selects_only_allowed_blobs_and_never_dispatches(self):
        self.args.live = False
        result = self.args.run(self.args)
        self.assertTrue(result["preview"])
        self.assertEqual(result["base"], self.base)
        self.assertEqual(set(result["files"]), {"policy.py", "config.py"})
        self.assertNotIn("7351", json.dumps(result))
        self.assertFalse(self.args.directory.exists())
        self.worker.verify.assert_not_called()
        self.ask.assert_not_called()
        for path in ("../policy.py", "pointer", "AGENTS.md", ".git/config", "/etc/passwd"):
            self.args.task = self.save(dict(self.task, files=[path]))
            with self.assertRaises(ValueError):
                self.args.run(self.args)

    def test_repair_review_and_hidden_acceptance_are_separate(self):
        before = self.git("status", "--porcelain")
        sent = []

        def scripted(prompt, system, *_):
            sent.append(json.dumps([prompt, system]))
            if "diff" in prompt:
                self.assertIn("policy.py", json.dumps(prompt["diff"]))
                self.assertNotIn("history", prompt)
                answer = dict(
                    action="request_changes",
                    command="python3 -c 'print(42)'",
                    expected="41",
                    reason="Revisit this case.",
                )
            elif "Keep it short." in str(prompt):
                answer = (
                    FINISH
                    if "Revisit" in str(prompt)
                    else dict(action="write_file", path="policy.py", content=BASE + "# check\n")
                    if not prompt["history"]
                    else FINISH
                )
            else:
                answers = [
                    dict(action="read_file", path="policy.py"),
                    FINISH,
                    dict(action="create_file", path="rules/age.py", content=RULE),
                    dict(action="write_file", path="policy.py", content=FIXED),
                    FINISH,
                ]
                answer = answers[len(prompt["history"])]
            return json.dumps(answer), 10

        def run(job, kind, payload, *args):
            self.assertEqual(kind, "agent")
            self.assertNotIn("True True", json.dumps(payload))
            files = payload["files"]
            if payload["command"] == CHECKS[0]["command"]:
                self.assertIn("private.py", files)
                self.assertNotIn("AGENTS.md", files)
                return dict(
                    exit=0,
                    stdout="True True\n" if "rules/age.py" in files else "True False",
                    stderr="",
                    truncated=False,
                )
            self.assertNotIn("7351", json.dumps(files))
            failed = "AGENTS.md" not in files and "rules/age.py" not in files
            return dict(
                exit=int(failed), stdout="42", stderr="visible failure" if failed else "", truncated=False
            )

        self.ask.side_effect = scripted
        self.worker.run.side_effect = run
        self.args.task = self.save(dict(self.task, visible=TEST))
        result = self.args.run(self.args)
        plan, rows, _ = study.read(self.args.directory)
        self.assertTrue(result["complete"])
        self.assertEqual(plan["suite"], "agent-replay-v1")
        by_id = {r["variant"]["id"]: r for r in rows}
        self.assertTrue(by_id["A"]["accepted"])
        self.assertIsNone(by_id["A"]["cost_usd"])
        self.assertEqual(by_id["A"]["tokens"], 50)
        self.assertEqual(by_id["A"]["observations"]["files_changed"], ["policy.py", "rules/age.py"])
        self.assertFalse(by_id["B"]["accepted"])
        self.assertTrue(by_id["B"]["observations"]["reproduced"])
        self.assertIn("check boundaries", str(sent))
        self.assertIn("visible failure", str(sent))
        self.assertIn("age > AGE", str(sent))
        self.assertIn("Revisit this case.", str(sent))
        for hidden in ("7351", "later solution", "uncommitted", "private.py"):
            self.assertNotIn(hidden, str(sent))
        self.assertEqual(before, self.git("status", "--porcelain"))
        count = self.ask.call_count
        with self.assertRaises(ValueError):
            self.args.run(self.args)
        self.assertEqual(count, self.ask.call_count)

    def test_preflight_failure_and_revocation(self):
        self.worker.verify.side_effect = ValueError("unavailable")
        with self.assertRaises(ValueError):
            self.args.run(self.args)
        self.ask.assert_not_called()
        self.worker.verify.side_effect = None

        def cancel(*args):
            flags = json.loads(self.control.read_text())
            self.save(dict(flags, cancel=True), "control.json")
            return json.dumps(FINISH), 10

        self.ask.side_effect = cancel
        with self.assertRaises(ValueError):
            self.args.run(self.args)
        self.assertEqual(self.ask.call_count, 1)
        self.worker.run.assert_not_called()
        self.assertEqual(study.read(self.args.directory)[1][0]["status"], "cancelled")

    def test_step_and_token_limits_stop_before_judgment(self):
        self.ask.return_value = ('{"action":"list_dir","path":""}', 12)
        self.args.max_steps = 2
        self.args.run(self.args)
        _, rows, _ = study.read(self.args.directory)
        self.assertEqual([r["tokens"] for r in rows], [24, 24])
        self.assertTrue(all(r["status"] == "failed" for r in rows))
        self.args.tokens = 15
        self.args.directory = self.root / "overrun"
        self.args.run(self.args)
        row = study.read(self.args.directory)[1][0]
        self.assertEqual(row["status"], "failed")
        self.assertIsNone(row["tokens"])
        self.assertEqual(row["observations"]["calls"][-1]["tokens"], 12)
        self.worker.run.assert_not_called()

    def test_local_and_claude_calls_share_each_slots_allowance(self):
        config = dict(
            schema_version=1,
            contenders=[
                dict(id="A", provider="ollama", model="fixture:1"),
                dict(id="B", provider="claude-code", model="sonnet", effort="low", review=True),
            ],
        )
        self.args.contenders = self.save(config, "mixed.json")

        def response(action):
            return {
                "result": json.dumps({"action": action}),
                "is_error": False,
                "total_cost_usd": 0.12,
                "modelUsage": {"fixture": {}},
                "usage": {
                    "input_tokens": 10,
                    "output_tokens": 2,
                    "cache_read_input_tokens": 1,
                    "cache_creation_input_tokens": 0,
                },
            }

        with (
            patch("paarlauf.claude.version", return_value="claude fixture"),
            patch("paarlauf.local_models.models", return_value=["fixture:1"]),
            patch("paarlauf.local_models.invoke", return_value=(json.dumps(FINISH), 7)),
            patch("paarlauf.claude.invoke", side_effect=[response("finish"), response("approve")]) as ask,
        ):
            self.args.run(self.args)
        rows = {r["variant"]["id"]: r for r in study.read(self.args.directory)[1]}
        self.assertEqual(rows["A"]["tokens"], 7)
        self.assertIsNone(rows["A"]["cost_usd"])
        self.assertEqual(rows["B"]["cost_usd"], 0.24)
        self.assertEqual(rows["B"]["tokens"], 26)
        self.assertEqual(str(ask.call_args.args[4]), "0.88")

    def test_shell_is_a_data_payload_only_and_expected_output_requires_a_complete_match(self):
        cmd = runner.create_args("agent", "agent", 12)
        for flag in (
            "--read-only",
            "--network=none",
            "--cap-drop=ALL",
            "--pids-limit=32",
            "--user=65534:65534",
            "--memory=192m",
            "--pull=never",
        ):
            self.assertIn(flag, cmd)
        self.assertFalse({"--mount", "--volume", "-v", "--privileged", "--env"} & set(cmd))
        self.ask.side_effect = [
            (json.dumps(dict(action="run", command=TEST)), 10),
            (json.dumps(FINISH), 10),
            (json.dumps(FINISH), 10),
            ('{"action":"approve"}', 10),
        ]
        self.worker.run.return_value["truncated"] = True
        self.args.run(self.args)
        self.assertEqual(self.worker.run.call_args_list[0].args[2]["command"], TEST)
        self.assertTrue(all(r["accepted"] is False for r in study.read(self.args.directory)[1]))

    def test_scratch_tree_is_a_bounded_map(self):
        files = {"a/x": "hello", "b": "world"}
        for path in (
            "../x",
            "/tmp/file",
            "a/../x",
            "a//x",
            ".git/config",
            "a\\b",
            "b/c",
            "a",
            "AGENTS.md",
            "d/AGENTS.md",
            "./x",
            "a/x",
            1,
            None,
        ):
            with self.assertRaises(ValueError, msg=path):
                ar.file_action(files, dict(action="create_file", path=path, content="x"))
        self.assertEqual(files, {"a/x": "hello", "b": "world"})
        self.assertIn("a/x", str(ar.file_action(files, dict(action="search", query="hell"))))
        ar.file_action(files, dict(action="delete_file", path="a/x"))
        self.assertEqual(files, {"b": "world"})

    def test_web_preview_is_frozen_single_use_and_reuses_live_worker(self):
        live = Live(self.root / "ui", [self.repo])
        data = dict(
            repo=0,
            task=self.task,
            checks=CHECKS,
            contenders=copy.deepcopy(CONFIG),
            wall_s=60,
            tokens=3000,
            usd=1,
            max_steps=8,
            seed=42,
            pairs=1,
        )

        def post(path, body):
            return ar.api(live, "POST", "/api/agent-replay/" + path, body)

        self.assertEqual(post("head", dict(repo=0))["base"], self.git("rev-parse", "HEAD").strip())
        for repo in (-1, 1, True, str(self.repo)):
            with self.assertRaises(ValueError):
                post("preview", dict(data, repo=repo))
        with patch("paarlauf.hardware.cached_profile", return_value={"fingerprint": "a" * 64}):
            preview = post("preview", data)
        self.assertTrue(preview["conditions"]["environment"].endswith(" host-" + "a" * 64))
        self.assertIn(BASE, str(preview["sources"]["policy.py"]))
        self.assertNotIn("7351", json.dumps(preview))
        key = preview["id"]
        data["contenders"]["contenders"][0]["model"] = "changed"
        with self.assertRaises(ValueError):
            post("start", dict(id=key, confirm=False))
        self.ask.side_effect = [
            (json.dumps(FINISH), 10),
            (json.dumps(FINISH), 10),
            ('{"action":"approve"}', 10),
        ]
        post("start", dict(id=key, confirm=True))
        live.worker.join(10)
        self.assertFalse(live.worker.is_alive())
        self.assertEqual({c.args[2] for c in self.ask.call_args_list}, {"model-test"})
        self.assertEqual(live.job["state"], "done")
        with self.assertRaises(ValueError):
            post("start", dict(id=key, confirm=True))
        self.assertEqual(live.job["id"], key)
        self.assertEqual(post("results", dict(id=key))["attempts"][0]["tools"], ["finish"])
        self.assertTrue((live.workspace / key / "report.json").is_file())
        live.close()


@unittest.skipUnless(os.environ.get("PAARLAUF_DOCKER") == "1", "requires pinned Docker image")
class DockerReplay(Fixture):
    def test_dashboard_to_public_summary_with_scripted_agents(self):
        from test_repository import FIXED as correct_price

        from paarlauf import community, ui

        live = Live(self.root / "dashboard", [self.repo])
        self.addCleanup(live.close)
        task = dict(self.task, prompt="Apply the discount at the threshold.")
        command = """node -p "require('./src/price').total(100)" """
        checks = [dict(command=command, expected="90")]
        data = dict(
            repo=0,
            task=task,
            checks=checks,
            contenders=CONFIG,
            wall_s=60,
            tokens=3000,
            usd=1,
            max_steps=8,
            seed=42,
            pairs=1,
        )
        preview = ar.api(live, "POST", "/api/agent-replay/preview", data)
        before = self.git("status", "--porcelain")
        key = preview["id"]

        def scripted(prompt, system, *_):
            if "diff" in prompt:
                action = dict(action="approve")
            elif prompt["skills"]:
                history = prompt["history"]
                if len(history) == 1:
                    self.assertEqual(history[0]["result"]["stdout"].strip(), "100")
                action = [
                    dict(action="run", command=command),
                    dict(action="write_file", path="src/price.js", content=correct_price),
                    dict(action="create_file", path="tests/check.js", content="require('../src/price')"),
                    FINISH,
                ][len(history)]
            else:
                action = FINISH
            return json.dumps(action), 10

        with (
            patch.object(ar.codex, "version", return_value="scripted"),
            patch.object(ar.codex, "invoke", side_effect=scripted) as calls,
        ):
            ar.api(live, "POST", "/api/agent-replay/start", dict(id=key, confirm=True))
            live.worker.join(120)
            self.assertEqual(live.job["state"], "done", live.job)
            self.assertEqual(calls.call_count, 6)
        self.assertEqual(before, self.git("status", "--porcelain"))
        item = ui.owned(live.workspace / key)
        report = item["report"]
        self.assertEqual([v["accepted"] for v in report["variants"]], [0, 1])
        exported = community.api(live, "POST", "/api/community/export", dict(reports=[report]))
        self.assertTrue(exported["board"]["studies"][0]["reproducible"])
        self.assertNotIn("price.js", json.dumps(exported))

    def test_python_replay_in_fresh_workers(self):
        with tempfile.TemporaryDirectory() as config:
            docker = runner.Docker(config)
            docker.verify()
            files = {"config.py": "AGE = 18\n", "rules/age.py": RULE, "policy.py": FIXED}
            for code, expected in ((BASE, 1), (FIXED, 0)):
                actual = ar.judge(docker, dict(files, **{"policy.py": code}), CHECKS, lambda: None)
                self.assertEqual(actual, expected)
            result = ar.shell(docker, files, TEST, time.monotonic() + 15, lambda: None)
            self.assertEqual(result["exit"], 0)
