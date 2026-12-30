"""Synthetic Git inputs only. Opt in separately to local Docker integration."""

import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from test_repository import Fixture

from paarlauf import agent_replay as ar
from paarlauf import artifacts, project_worker, runner, ui, workcopy
from paarlauf.ui_live import Live

CONFIG = dict(
    schema_version=1,
    contenders=[dict(id=i, provider="codex", model="fixture", effort="medium") for i in "AB"],
)
LIMITS = dict(pairs=1, seed=42, wall_s=120, tokens=100000, max_steps=12, usd=1)
CHECKS = [
    dict(
        command="node -p 'require(\"./src/price\").total(100)'",
        expected="90",
        dimension="correctness",
        weight=3,
    ),
    dict(
        command="node -p 'require(\"./src/price\").total(1)'",
        expected="1",
        dimension="regression",
        weight=1,
    ),
]


class Copies(Fixture):
    def setUp(self):
        super().setUp()
        self.task = dict(
            schema_version=1,
            task_id="discount",
            base=self.base,
            scope="repository",
            prompt="Apply discounts at the threshold.",
        )

    def prepare(self, **kw):
        return ar.prepare(self.repo, self.task, CONFIG, CHECKS, dict(LIMITS, **kw))

    def test_preview_freezes_full_commit_without_checkout_or_model_call(self):
        before = self.git("status", "--porcelain")
        with patch("paarlauf.runner.Docker") as worker:
            a = ar.preview(self.prepare(wall_s=14400, max_steps=300))
            b = ar.preview(self.prepare(wall_s=14400, max_steps=300))
            worker.assert_not_called()
        self.assertEqual(a["freeze"], b["freeze"])
        self.assertEqual(set(a["files"]), {"src/price.js", "src/rates.js"})
        self.assertNotIn('90"', json.dumps(a["files"]))
        self.assertNotEqual(a["freeze"], ar.preview(self.prepare())["freeze"])
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.assertEqual((self.repo / "src/price.js").read_text(), "uncommitted\n")

    def test_full_snapshot_includes_dotfiles_modes_and_binary(self):
        (self.repo / ".editorconfig").write_text("root = true")
        path = self.repo / "big file.bin"
        path.write_bytes(b"\xff\0" * 150000)
        path.chmod(0o755)
        self.git("add", ".editorconfig", "big file.bin")
        self.git("commit", "-qm", "binary")
        self.task["base"] = self.git("rev-parse", "HEAD").strip()
        inputs = self.prepare()
        tree = workcopy.materialize(inputs)
        self.assertEqual(tree["big file.bin"], (True, path.read_bytes()))
        self.assertIn(".editorconfig", tree)
        self.assertFalse(any(f.startswith(".git/") for f in tree))

    def test_deny_ambiguous_sensitive_and_linked_inputs(self):
        self.task["files"] = ["src/price.js"]
        with self.assertRaises(ValueError):
            self.prepare()
        del self.task["files"]
        for name in (".env", "id_rsa", "pointer"):
            path = self.repo / name
            if name == "pointer":
                path.symlink_to("src/price.js")
            else:
                path.write_text("test")
            self.git("add", "-f", name)
            self.git("commit", "-qm", name)
            self.task["base"] = self.git("rev-parse", "HEAD").strip()
            with self.assertRaises(ValueError):
                self.prepare()
            self.git("rm", "-q", name)
        for path in ("../x", "/tmp/file", "a/.git/config", "a//b", ".npmrc"):
            with self.assertRaises(ValueError):
                workcopy.path(path)

    def test_tampering_blocks_start(self):
        inputs = self.prepare()
        inputs.checks[0]["expected"] = "0"
        with self.assertRaises(ValueError), patch("paarlauf.runner.Docker") as docker:
            ar.dispatch(self.root / "bad", inputs, lambda: None)
        docker.assert_not_called()
        self.assertFalse((self.root / "bad").exists())

    def test_ui_approval_needs_matching_digest_and_is_single_use(self):
        live = Live(self.root / "ui", [self.repo])
        data = dict(repo=0, task=self.task, checks=CHECKS, contenders=CONFIG, **LIMITS)

        def post(path, body):
            return ar.api(live, "POST", "/api/agent-replay/" + path, body)

        with patch("paarlauf.agent_replay.threading.Thread") as thread:
            for extra in ({}, dict(freeze="a" * 64)):
                preview = post("preview", data)
                self.assertEqual(preview["sources"], {})
                with self.assertRaises(ValueError):
                    post("start", dict(id=preview["id"], confirm=True, **extra))
            thread.assert_not_called()
            p = post("preview", data)
            start = dict(id=p["id"], confirm=True, freeze=p["freeze"])
            post("start", start)
            thread.return_value.start.assert_called_once()
            live.job = None
            with self.assertRaises(ValueError):
                post("start", start)

    @unittest.skipUnless(os.environ.get("PAARLAUF_DOCKER") == "1", "needs local Docker")
    def test_missing_dependency_fails_before_provider_or_study(self):
        self.task["preflight"] = "command -v missing_tool_981"
        inputs = self.prepare()
        folder = self.root / "missing"
        with patch("paarlauf.codex.invoke") as agent, self.assertRaisesRegex(ValueError, "dependencies"):
            ar.dispatch(folder, inputs, lambda: None)
        agent.assert_not_called()
        self.assertFalse(folder.exists())

    @unittest.skipUnless(os.environ.get("PAARLAUF_TEST_BROWSER_IMAGE"), "optional browser image")
    def test_offline_browser(self):
        image = os.environ["PAARLAUF_TEST_BROWSER_IMAGE"]
        self.assertRegex(image, r"^sha256:[a-f0-9]{64}$")
        page = b"""<button onclick="this.textContent='done'">Run</button>"""
        with tempfile.TemporaryDirectory() as config:
            docker = runner.Docker(config)
            with project_worker.session(
                docker,
                image,
                workcopy.encode({"index.html": (False, page)}),
                time.monotonic() + 60,
                lambda: None,
            ) as request:
                for script, expected in [
                    (
                        "() => {document.querySelector('button').click(); return document.body.innerText}",
                        "done",
                    ),
                    ("document.body.innerText", "Run"),
                ]:
                    reply = request(dict(action="browser", path="index.html", script=script))
                    self.assertEqual(reply, {"result": json.dumps(expected)})

    def test_guardrails_and_grade(self):
        self.task["protected"] = ["src/price.js"]
        inputs = self.prepare()
        inputs.tree = workcopy.materialize(inputs)
        obs = {"checkpoints": []}
        with patch("paarlauf.project_worker.session") as worker:
            self.assertEqual(workcopy.judge(inputs, None, {}, lambda: None, obs), 2)
            worker.assert_not_called()
        self.assertTrue(obs["protected_changed"])
        self.assertEqual(workcopy.summary(obs, 2)["earned"], 0)
        obs["assessment"] = workcopy.assessment(CHECKS, [True, False])
        self.assertEqual(workcopy.summary(obs, 2)["earned"], 3)
        obs["assessment"]["dimensions"]["unknown"] = dict(earned=1, total=1)
        self.assertNotIn("dimensions", workcopy.summary(obs, 2))
        for delta in [{"../x": None}, {"src": [False, ""]}, {"marker": [True, "%"]}]:
            with self.assertRaises(ValueError):
                workcopy.apply(inputs.tree, delta)

    @unittest.skipUnless(os.environ.get("PAARLAUF_DOCKER") == "1", "needs local Docker")
    def test_mcp_and_cancellation(self):
        server = """import json,sys
for line in sys.stdin:
    msg=json.loads(line)
    if "id" in msg:
        print(json.dumps(dict(jsonrpc="2.0",id=msg["id"],result=msg["params"])),flush=True)
"""
        with tempfile.TemporaryDirectory() as config:
            docker = runner.Docker(config)
            cancel = False

            def control():
                if cancel:
                    raise runner.Stopped("cancelled")

            with patch.object(docker, "clean", wraps=docker.clean) as clean:
                with self.assertRaisesRegex(runner.Stopped, "cancelled"):
                    with project_worker.session(
                        docker,
                        runner.IMAGE,
                        workcopy.encode({"server.py": (False, server.encode())}),
                        time.monotonic() + 30,
                        control,
                    ) as request:
                        reply = request(
                            dict(
                                action="mcp",
                                server="python3 server.py",
                                tool="echo",
                                arguments={"text": "canary"},
                            )
                        )
                        self.assertIn("canary", reply["reply"])
                        cancel = True
                        request(dict(action="run", command="echo unexpected"))
                clean.assert_called_once()

    @unittest.skipUnless(os.environ.get("PAARLAUF_DOCKER") == "1", "needs local Docker")
    def test_disposable_full_replay(self):
        before = self.git("status", "--porcelain")
        self.task["preflight"] = "node --version && touch marker"
        answered = []

        def answer(prompt, system, *args):
            self.assertNotIn("HIDDEN_CANARY", json.dumps(prompt))
            actions = [
                dict(
                    action="run",
                    command="test $(git rev-list --count HEAD) = 1 && test ! -e marker && grep 'amount > threshold' src/price.js && touch marker",
                ),
                dict(action="sql", database="demo.db", query="CREATE TABLE events(n INTEGER)"),
                dict(action="sql", database="demo.db", query="SELECT count(*) FROM events"),
                dict(
                    action="run",
                    command="test -f marker && sed -i 's/amount > threshold/amount >= threshold/' src/price.js",
                ),
                dict(action="finish"),
            ]
            if len(answered) % len(actions) in (1, 4):
                self.assertEqual(prompt["history"][-1]["result"]["exit"], 0)
            if len(answered) % len(actions) == 3:
                self.assertIn("0", str(prompt["history"][-1]["result"]))
            action = actions[len(answered) % len(actions)]
            answered.append(action)
            return json.dumps(action), 20

        inputs = ar.prepare(
            self.repo,
            self.task,
            CONFIG,
            CHECKS
            + [
                dict(
                    command="test ! -f changed && touch changed && echo HIDDEN_CANARY",
                    expected="HIDDEN_CANARY",
                ),
                dict(command="test ! -f changed && echo clean", expected="clean"),
            ],
            LIMITS,
        )
        folder = self.root / "experiment"
        with (
            patch("paarlauf.codex.invoke", side_effect=answer),
            patch("paarlauf.codex.version", return_value="fixture"),
        ):
            result = ar.dispatch(folder, inputs, lambda: None)
        rows = json.loads((folder / "attempts.json").read_text())
        self.assertEqual([r["accepted"] for r in rows], [True, True], rows)
        self.assertTrue(result["complete"])
        saved = json.loads((folder / "frozen.json").read_text())
        self.assertEqual(saved["freeze"], inputs.freeze)
        self.assertEqual(ar.digest(saved["manifest"]), inputs.freeze)
        view = ui.local_snapshot(folder, inputs.plan, rows, "live")
        self.assertEqual(view["attempts"][0]["evaluation"]["project"]["earned"], 6)
        self.assertNotIn("HIDDEN_CANARY", json.dumps(view))
        for row in rows:
            obs = row["observations"]
            self.assertIn("src/price.js", obs["files_changed"])
            self.assertGreaterEqual(len(obs["checkpoints"]), 2)
            self.assertIn("demo.db", artifacts._patch(folder, row)["patch"])
            self.assertEqual(obs["assessment"]["earned"], 6)
        self.assertFalse((self.repo / "marker").exists())
        self.assertEqual(before, self.git("status", "--porcelain"))
        self.assertEqual((self.repo / "src/price.js").read_text(), "uncommitted\n")
