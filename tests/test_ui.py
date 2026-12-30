"""Exercise the local UI through its CLI and HTTP interface."""

import http.client
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit


class WebUI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workspace = Path(tmp.name)
        self.start()

    def start(self, *sources):
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "paarlauf",
                "ui",
                "--no-open",
                "--port",
                "0",
                "--workspace",
                self.workspace,
                *sources,
            ],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.addCleanup(process.stderr.close)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait, 5)
        self.addCleanup(process.terminate)
        self.url = urlsplit(process.stdout.readline().strip())
        if not self.url.port:
            message = process.stderr.read()
            if "[Errno 1] Operation not permitted" in message:
                self.skipTest("loopback binding denied by sandbox")
            self.fail(message)
        self.origin = f"http://{self.url.netloc}"

    def request(self, path, body=None, code=200, **headers):
        client = http.client.HTTPConnection(self.url.hostname, self.url.port, timeout=5)
        try:
            client.request(
                "GET" if body is None else "POST",
                path,
                None if body is None else json.dumps(body),
                {
                    "Authorization": "Bearer " + self.url.fragment,
                    "Content-Type": "application/json",
                    "Origin": self.origin,
                    **headers,
                },
            )
            response = client.getresponse()
            result = response.read()
            self.assertEqual(response.status, code, result[:250])
            return json.loads(result) if path.startswith("/api/") and code == 200 else result
        finally:
            client.close()

    def test_demo_matches_example_and_is_local_only(self):
        self.assertEqual(self.url.hostname, "127.0.0.1")
        self.assertIn(b"Paarlauf", self.request("/"))
        self.assertIn(b"drawChart", self.request("/app.js"))
        self.assertIn(b".grid", self.request("/style.css"))
        self.assertTrue(self.url.fragment)
        self.request("/api/studies", code=403, Authorization="")
        self.request("/api/studies", code=403, Host="other.example")
        self.request("/api/studies", code=403, Origin="https://other.example")
        self.request("/../README.md", code=404)
        item = self.request("/api/studies")[0]
        self.assertEqual(item["report"]["origin"], "synthetic")
        a, b = item["report"]["variants"]
        self.assertEqual((a["accepted"], a["defects_total"], a["work_usd"]), (7, 14, 42))
        self.assertEqual((b["accepted"], b["defects_total"], b["work_usd"]), (9, 5, 51))
        self.assertEqual(len(item["attempts"]), 20)
        self.assertEqual(list(self.workspace.iterdir()), [])

    def test_dashboard_boots_the_full_ui_and_exposes_only_configured_permissions(self):
        index = self.request("/")
        for module in ("shell", "evidence", "runs", "library", "creation"):
            for suffix in ("js", "css"):
                asset = f"/{module}.{suffix}"
                self.assertIn(asset.encode(), index)
                self.assertTrue(self.request(asset))
        self.assertFalse(self.request("/api/live")["enabled"])
        self.start("--library")
        status = self.request("/api/live")
        self.assertTrue(status["enabled"])
        self.assertEqual(status["repos"], [])
        self.assertIsNone(status["job"])

    def test_offline_tools_require_a_local_session_and_keep_live_actions_disabled(self):
        index = self.request("/")
        for asset in ("tools", "setup", "drafts", "agent_replay", "hardware", "nights", "community"):
            script = "/" + asset + ".js"
            self.assertIn(script.encode(), index)
            self.assertTrue(self.request(script))
        for tool in ("setup", "agent-replay", "hardware", "nights", "community"):
            self.request(f"/api/{tool}/test", {}, 403, Authorization="")
            self.request(f"/api/{tool}/test", {}, 403, Origin="https://other.example")
            self.request(f"/api/{tool}/test", {}, 400)
        self.request("/api/setup/verify", dict(provider="codex", model="demo", confirm=True), 400)
        draft = dict(provider="codex", model="demo", kind="function", description="Double", confirm=True)
        self.request("/api/setup/draft", draft, 400)
        self.request("/api/setup/draft", draft, 403, Authorization="")
        self.request("/api/agent-replay/head", dict(repo=0), 400)
        self.request("/api/nights/approve", dict(id="a" * 32, fingerprint="b" * 64, confirm=True), 400)
        tasks = self.request("/api/nights/list", {})
        self.assertFalse(tasks["enabled"])
        self.assertEqual(len(tasks["tasks"]), 108)
        self.assertEqual(list(self.workspace.iterdir()), [])
        self.request("/api/hardware/settings", dict(eur_kwh=0.25))
        saved = self.workspace / "hardware" / "settings.json"
        self.assertEqual(json.loads(saved.read_text()), {"eur_kwh": 0.25})
        report = self.request("/api/studies")[0]["report"]
        result = self.request("/api/community/export", dict(reports=[report]))
        self.assertNotIn(report["task_id"], result["html"])
        self.assertFalse(result["board"]["studies"][0]["reproducible"])

    @unittest.skipUnless(os.name == "posix", "synthetic CLI fixture uses a POSIX executable")
    def test_ai_draft_through_isolated_cli_then_regular_preview(self):
        with tempfile.TemporaryDirectory() as binary:
            cli = Path(binary) / "codex"
            cli.write_text(
                f"#!{sys.executable}\n"
                + """import json, sys
assert '--ephemeral' in sys.argv and 'read-only' in sys.argv
assert json.loads(sys.stdin.read().splitlines()[-1]) == {'description': 'Double an integer'}
draft = dict(name='Double', function='twice', task='Double an integer.',
             checks=[dict(input=1, expected=2), dict(input=0, expected=0)], guidelines=['Pure function'])
print(json.dumps(dict(type='item.completed', item=dict(type='agent_message', text=json.dumps(draft)))))
print(json.dumps(dict(type='turn.completed', usage=dict(input_tokens=20, output_tokens=50))))
"""
            )
            cli.chmod(0o700)
            # Only the fixture can be found, including if it fails to start.
            with patch.dict(os.environ, PATH=binary, HOME=binary):
                self.start("--library")
            data = dict(kind="function", provider="codex", model="demo", description="Double an integer")
            self.request("/api/setup/draft", dict(data, confirm=False), 400)
            reply = self.request("/api/setup/draft", dict(data, confirm=True))
            self.assertEqual(reply["usage"]["tokens"], 70)
            self.assertEqual(list(self.workspace.iterdir()), [])
            task = reply["draft"]
            result = self.request(
                "/api/live/preview",
                dict(
                    repo=None,
                    source=task["starter"],
                    function=task["function"],
                    task=task["task"],
                    name=task["name"],
                    checks=json.dumps(task["checks"]),
                    a="direct",
                    b="self-check",
                    wall_s=60,
                ),
            )
            self.assertEqual(result["checks"], 2)
            self.assertIsNone(self.request("/api/live")["job"])

    def test_simulation_checks_both_workflows_and_exports_a_reproducible_report(self):
        request = dict(id="a" * 32, case="minimum", pairs=2, seed=42, wall_s=60)
        item = self.request("/api/simulate", request)
        self.assertNotIn("editable", item)
        report = item["report"]
        self.assertEqual(report["origin"], "synthetic")
        self.assertTrue(report["complete"])
        a, b = report["variants"]
        self.assertEqual((a["accepted"], a["defects_total"], a["work_s"]), (0, 2, 60))
        self.assertEqual((b["accepted"], b["defects_total"], b["work_s"]), (2, 0, 120))
        self.assertEqual(item["simulation"]["case"], "minimum")
        self.assertEqual(item["simulation"]["steps"]["B1"], ["implement", "review", "reproduce", "repair"])
        self.assertNotIn("observations", json.dumps(item))
        self.assertEqual([r["slot_id"] for r in item["attempts"]], [s["id"] for s in item["plan"]["slots"]])
        folder = self.workspace / report["study_id"]
        actual = subprocess.run(
            [
                sys.executable,
                "-m",
                "paarlauf",
                "report",
                folder / "plan.json",
                folder / "attempts.json",
                "--report-id",
                report["report_id"],
            ],
            check=True,
            capture_output=True,
        )
        self.assertEqual(json.loads(actual.stdout), report)
        self.assertEqual(json.loads((folder / "report.json").read_text()), report)
        self.assertEqual(self.request("/api/studies")[0], item)
        invocation = [
            sys.executable,
            "-m",
            "paarlauf",
            "record",
            folder,
            "pass",
            "--confirm-conditions",
            "--slot",
            "A1",
            "--started-at",
            "2026-01-01T10:00:00Z",
            "--ended-at",
            "2026-01-01T10:01:00Z",
        ]
        final = folder / "report.json"
        final.unlink()
        (folder / "attempts.json").write_text("[]")
        self.assertNotEqual(subprocess.run(invocation, capture_output=True).returncode, 0)

    def test_simulation_review_is_conditional_and_timeout_retains_partial_usage(self):
        request = dict(id="b" * 32, case="maximum", pairs=1, seed=3, wall_s=45)
        item = self.request("/api/simulate", request)
        a, b = item["report"]["variants"]
        self.assertEqual((a["accepted"], b["accepted"], b["work_s"]), (1, 1, 45))
        item = self.request("/api/simulate", dict(request, id="c" * 32, case="minimum"))
        a, b = item["report"]["variants"]
        self.assertEqual((a["defects_total"], b["defects_total"]), (1, None))
        self.assertEqual((b["by_status"]["timeout"], b["work_s"], b["work_usd"]), (1, 45, 0.9))
        self.assertEqual((a["judge_usd"], b["judge_usd"]), (0.1, 0))
        timed_out = next(r for r in item["attempts"] if r["status"] == "timeout")
        self.assertEqual(timed_out["tokens"], 900)
        self.assertIsNone(timed_out["accepted"])

    def test_simulation_resumes_once_and_refuses_changed_or_foreign_input(self):
        request = dict(id="d" * 32, case="minimum", pairs=2, seed=3, wall_s=60)
        item = self.request("/api/simulate", request)
        folder = self.workspace / item["report"]["study_id"]
        log, final = folder / "attempts.json", folder / "report.json"
        original = log.read_bytes()
        self.assertEqual(self.request("/api/simulate", request), item)
        self.request("/api/simulate", dict(request, seed=4), code=400)
        self.assertEqual(log.read_bytes(), original)
        # Reconstruct the persisted state just after the first slot.
        final.unlink()
        log.write_text(json.dumps(json.loads(original)[:1]))
        self.assertFalse(self.request("/api/studies")[0]["report"]["complete"])
        self.assertEqual(self.request("/api/simulate", request), item)
        self.assertEqual(len(json.loads(log.read_bytes())), 4)
        for change in (
            dict(id="../test"),
            dict(case="external"),
            dict(pairs=11),
            dict(wall_s=0),
            dict(seed=False),
            dict(command="ignored"),
        ):
            self.request("/api/simulate", dict(request, **change), code=400)
        occupied = self.workspace / ("sim-" + "e" * 32)
        occupied.mkdir()
        (occupied / "plan.json").write_text("{}")
        self.request("/api/simulate", dict(request, id="e" * 32), code=400)
        self.assertEqual((occupied / "plan.json").read_text(), "{}")

    def test_cli_simulation_appears_in_dashboard_and_round_trips_through_store(self):
        run = [sys.executable, "-m", "paarlauf"]
        report = json.loads(
            subprocess.run(
                [
                    *run,
                    "simulate",
                    "--workspace",
                    self.workspace,
                    "--case",
                    "maximum",
                    "--pairs",
                    "2",
                    "--wall-s",
                    "45",
                ],
                capture_output=True,
                check=True,
            ).stdout
        )
        item = self.request("/api/studies")[0]
        self.assertEqual(item["report"], report)
        self.assertEqual(report["variants"][1]["accepted"], 2)
        folder = self.workspace / report["study_id"]
        store = self.workspace / "results.db"
        command = [
            *run,
            "import",
            folder / "report.json",
            "--store",
            store,
            "--plan",
            folder / "plan.json",
            "--attempts",
            folder / "attempts.json",
        ]
        for expected in (True, False):
            output = subprocess.run(command, capture_output=True, check=True)
            self.assertIs(json.loads(output.stdout)["inserted"], expected)

    def test_watch_and_store_keep_separate_read_only_views_of_one_study(self):
        study = self.workspace / "external"
        study.mkdir()
        store = self.workspace / "reports.db"
        plan = Path("examples/plan.v1.json").read_bytes()
        (study / "plan.json").write_bytes(plan)
        (study / "attempts.json").write_text("[]")
        subprocess.run(
            [sys.executable, "-m", "paarlauf", "import", "docs/report.example.json", "--store", store],
            check=True,
            capture_output=True,
        )
        before = store.read_bytes()
        self.start("--study", study, "--store", store)
        watched, stored, demo = self.request("/api/studies")
        self.assertNotEqual(watched["source"], stored["source"])
        self.assertNotIn("editable", watched)
        self.assertNotIn("editable", stored)
        self.assertFalse(watched["report"]["complete"])
        self.assertTrue(stored["report"]["complete"])
        (study / "attempts.json").write_bytes(Path("examples/attempts.v1.json").read_bytes())
        self.assertTrue(self.request("/api/studies")[0]["report"]["complete"])
        self.assertEqual(store.read_bytes(), before)
        self.assertEqual((study / "plan.json").read_bytes(), plan)

    def test_open_cli_files_without_leaking_observations(self):
        plan = Path("examples/plan.v1.json").read_text()
        rows = json.loads(Path("examples/attempts.v1.json").read_text())
        rows[0]["observations"] = {"private": "do not send"}
        item = self.request("/api/open", [json.dumps(rows), plan])
        self.assertNotIn("do not send", json.dumps(item))
        self.assertEqual(item["report"]["variants"][1]["work_s"], 90)
        self.assertEqual(len(item["attempts"]), 3)
        report = Path("docs/report.example.json").read_text()
        self.assertEqual(self.request("/api/open", [report])["report"], json.loads(report))
        completed = Path("examples/completed.json").read_text()
        self.assertEqual(
            self.request("/api/open", [completed])["legacy"]["workflows"]["direct"]["defects_total"], 4
        )
        self.request("/api/open", ['{"x":0,"x":1}'], code=400)
        self.request("/api/open", [report], Origin="https://other.example", code=403)

    def test_create_and_record_with_revision_guard_and_reload(self):
        plan = json.loads(Path("examples/plan.v1.json").read_text())
        plan.update(origin="local")
        request = {k: v for k, v in plan.items() if k not in ("slots", "study_id")}
        request["pairs"] = 2
        item = self.request("/api/create", request)
        self.assertEqual(len(item["plan"]["slots"]), 4)
        attempt = {
            "id": item["editable"],
            "revision": item["report"]["report_id"],
            "slot": "A1",
            "outcome": "pass",
            "started_at": "2026-12-15T10:00:00Z",
            "ended_at": "2026-12-15T10:00:35Z",
            "tokens": 50,
            "cost_usd": 1,
            "elapsed_s": 35,
            "judge_cost_usd": None,
            "defects": 0,
            "recall": None,
        }
        self.request("/api/record", dict(attempt, id="../other"), code=400)
        self.request("/api/record", dict(attempt, slot=[]), code=400)
        self.request("/api/record", dict(attempt, cost_usd=7), code=400)
        updated = self.request("/api/record", attempt)
        self.request("/api/record", attempt, code=400)
        self.assertEqual(updated["report"]["variants"][0]["accepted"], 1)
        self.assertIsNone(updated["report"]["variants"][0]["judge_usd"])
        self.assertEqual(self.request("/api/studies")[0], updated)

    def example_repo(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)
        (repo / "examples").mkdir()
        source = repo / "examples" / "eligible.js"
        source.write_text("function solve(age) { return age >= 18 }")
        for args in (
            ["init", "-q"],
            ["add", "examples/eligible.js"],
            [
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.org",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "-qm",
                "example",
            ],
        ):
            subprocess.run(["git", "-C", repo, *args], check=True)
        source.write_text("local edits")
        return repo

    def test_catalog_requires_session_and_rejects_arbitrary_endpoints(self):
        import os
        from unittest.mock import patch

        route = "/api/live/models"
        (self.workspace / "models_cache.json").write_text(
            json.dumps({"models": [{"slug": "example", "visibility": "list", "private": "omit"}]})
        )
        with patch.dict(os.environ, CODEX_HOME=str(self.workspace)):
            self.start()
        self.request(route, {"provider": "ollama"}, Authorization="", code=403)
        self.request(route, {"provider": "http://example.com"}, code=400)
        self.request(route, {"provider": "ollama", "port": 1000}, code=400)
        self.assertEqual(self.request(route, {"provider": "codex"}), {"models": ["example"]})

    def test_live_preview_is_local_scoped_and_requires_a_confirmation(self):
        self.assertEqual(self.request("/api/live")["repos"], [])
        self.request("/api/live/files", {"repo": 0}, code=400)
        self.start("--repo", self.example_repo())
        self.request("/api/live", Authorization="", code=403)
        self.request("/api/live/files", {"repo": "../"}, code=400)
        files = self.request("/api/live/files", {"repo": 0})
        self.assertIn("examples/eligible.js", files["files"])
        options = dict(
            repo=0,
            source="examples/eligible.js",
            function="solve",
            name="Age",
            a="direct",
            b="test-review",
            wall_s=60,
            usd=1,
            task="Adults only",
            checks='[{"input": 41,"expected":true}]',
        )
        preview = self.request("/api/live/preview", options)
        self.assertIn("function solve", preview["source"])
        self.assertNotIn("local edits", preview["source"])
        self.assertEqual(preview["checks"], 1)
        self.assertNotIn("expected", json.dumps(preview))
        shared = dict(options, b="direct", model="opus", effort="medium")
        for change, expected in (
            (dict(model_b="sonnet"), ("sonnet", "effort-medium")),
            (dict(effort_b="xhigh"), ("opus", "effort-xhigh")),
        ):
            preview = self.request("/api/live/preview", dict(shared, **change))
            a, b = preview["variants"]
            self.assertEqual((a["model"], a["config"]), ("opus", "effort-medium"))
            self.assertEqual((b["model"], b["config"]), expected)
            self.assertEqual(a["workflow"], b["workflow"])
        for change in (
            dict(model_b="opus"),
            dict(model_b="sonnet", b="test-review"),
            dict(model_b="sonnet", effort_b="high"),
            dict(effort_b="unknown"),
            dict(model_b=None),
            dict(effort_b="medium"),
        ):
            self.request("/api/live/preview", dict(shared, **change), code=400)
        for change in (
            dict(source="../age.js"),
            dict(b="direct"),
            dict(a="shell"),
            dict(checks="[]"),
            dict(wall_s=True),
            dict(repo=-1),
        ):
            self.request("/api/live/preview", dict(options, **change), code=400)
        self.request("/api/live/start", {"id": preview["id"], "confirm": False}, code=400)
        missing = self.request("/api/live/start", {"id": "missing", "confirm": True}, code=400)
        self.assertIn("Vorschau", json.loads(missing)["error"])
        self.assertEqual(list(self.workspace.iterdir()), [])

    def test_live_start_uses_frozen_source_and_cannot_repeat_or_overlap(self):
        import threading
        import time
        from http.server import ThreadingHTTPServer
        from types import SimpleNamespace
        from unittest.mock import patch

        from paarlauf.ui import Handler
        from paarlauf.ui_live import Live

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        server.live = Live(self.workspace, [self.example_repo()])
        self.addCleanup(server.live.close)
        server.args = SimpleNamespace(study=[], workspace=self.workspace, store=None)
        server.host = f"127.0.0.1:{server.server_port}"
        server.token = "local-test"
        self.origin = "http://" + server.host
        self.url = urlsplit(self.origin + "/#local-test")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)

        options = dict(
            repo=0,
            source="examples/eligible.js",
            function="solve",
            name="Age",
            a="direct",
            b="self-check",
            wall_s=60,
            usd=1,
            task="Adults only",
            checks='[{"input": 41,"expected":true}]',
        )

        def prepare():
            return dict(id=self.request("/api/live/preview", options)["id"], confirm=True)

        def wait_for(phase):
            for _ in range(150):
                job = self.request("/api/live")["job"]
                if job["state"] == phase:
                    return
                time.sleep(0.02)
            self.fail(str(job))

        entered, release = threading.Event(), threading.Event()

        def answer(prompt, system, model, effort, remaining, deadline, control):
            entered.set()
            while not release.wait(0.01):
                control()
            return dict(
                result="function solve(x){return true}",
                is_error=False,
                total_cost_usd=0.01,
                modelUsage={"test": {}},
                usage=dict(
                    input_tokens=2,
                    output_tokens=1,
                    cache_creation_input_tokens=0,
                    cache_read_input_tokens=0,
                ),
            )

        first, second = prepare(), prepare()
        with (
            patch("paarlauf.experiment.invoke", side_effect=answer) as calls,
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.version", return_value="test"),
            patch("paarlauf.experiment.git", side_effect=AssertionError("unexpected Git reread")),
        ):
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}
            docker.return_value.run.return_value = True
            try:
                self.request("/api/live/start", dict(first, task="changed"), code=400)
                self.request("/api/live/start", first)
                self.assertTrue(entered.wait(2))
                self.request("/api/live/start", second, code=400)
                self.request("/api/live/cancel", {"id": second["id"]}, code=400)
                self.request("/api/live/cancel", {"id": first["id"]})
                wait_for("cancelled")
            finally:
                release.set()
            self.request("/api/live/start", first, code=400)
            self.request("/api/live/start", second)
            wait_for("done")
            self.request("/api/live/start", second, code=400)
            self.assertEqual(calls.call_count, 3)
            for call in calls.call_args_list:
                self.assertNotIn("expected", json.dumps(call.args[0]))
            studies = {s["report"]["study_id"]: s for s in self.request("/api/studies")}
            self.assertEqual(studies[first["id"]]["attempts"][0]["status"], "cancelled")
            self.assertNotIn("editable", studies[second["id"]])
            self.assertEqual([v["accepted"] for v in studies[second["id"]]["report"]["variants"]], [1, 1])
        target = dict(id=second["id"], study=0, slot="B1")
        route = "/api/live/reveal"
        with (
            patch("paarlauf.artifacts.sys.platform", "darwin"),
            patch("paarlauf.artifacts.subprocess.run") as show,
        ):
            self.request(route, target, Authorization="", code=403)
            self.request(route, target, Origin="http://other.example", code=403)
            self.request(route, dict(target, path="/tmp"), code=400)
            self.request(route, dict(target, id=first["id"]), code=400)
            show.assert_not_called()
            local = next(s for s in self.request("/api/studies") if s["report"]["study_id"] == second["id"])
            self.assertEqual(local["artifacts"], {"A1": "solution.js", "B1": "solution.js"})
            self.assertNotIn("function solve", json.dumps(local))
            source = "/api/live/source"
            self.request(source, target, Authorization="", code=403)
            self.request(source, target, Origin="http://other.example", code=403)
            self.request(source, dict(target, path="solution.js"), code=400)
            self.request(source, dict(target, slot="../A1"), code=400)
            self.assertEqual(
                self.request(source, target),
                {"name": "solution.js", "text": "function solve(x){return true}"},
            )
            self.assertEqual(local["artifactFiles"]["B1"], ["solution.js", "judgment.json"])
            file_route = "/api/live/file"
            request = dict(target, name="judgment.json")
            judgment = self.request(file_route, request)
            self.assertTrue(json.loads(judgment["text"])["accepted"])
            self.request(file_route, request, Authorization="", code=403)
            for name in ("../plan.json", "capture.bin", "review.json", "anything.js", "initial.js"):
                self.request(file_route, dict(target, name=name), code=400)
            self.request(source, request, code=400)
            show.assert_not_called()
            self.assertEqual(self.request(route, target), {"shown": True})
            selected = self.workspace / second["id"] / "B1" / "solution.js"
            self.assertEqual(show.call_args.args[0], ["/usr/bin/open", "-R", str(selected)])
            show.side_effect = subprocess.TimeoutExpired("open", 5)
            self.request(route, target, code=400)
        with patch("paarlauf.runner.Docker", side_effect=ValueError("private setup error")):
            self.request("/api/live/start", prepare())
            wait_for("failed")
            job = self.request("/api/live")["job"]
            self.assertIn("Docker", job["message"])
            self.assertNotIn("private setup error", json.dumps(job))

    def test_library_templates_edit_save_and_preview_without_git(self):
        library = self.request("/api/live/library", {})
        self.assertEqual(len(library["builtins"]), 108)
        self.assertFalse(library["enabled"])
        data = next(e["settings"] for e in library["builtins"] if "ram_kib" not in e["settings"])
        self.request("/api/live/preview", data, code=400)
        self.start("--library")
        for entry in library["builtins"]:
            config = entry["settings"]
            preview = self.request("/api/live/preview", config)
            self.assertTrue(preview["base"].startswith("inline-"))
            self.assertEqual(preview["checks"], len(json.loads(config["checks"])))
            self.assertEqual(preview["source"], config["source"])
        self.assertFalse(list(self.workspace.iterdir()))
        custom = dict(
            data,
            name="Custom",
            seed=9,
            tokens=9000,
            source="function solve(x) { return x }",
            task="Identity",
            checks='[{"input":0,"expected":0}]',
        )
        before = self.request("/api/live/preview", data)
        after = self.request("/api/live/preview", custom)
        self.assertNotEqual(before["base"], after["base"])
        self.assertEqual(after["variants"][1]["cli"], "codex")
        self.assertEqual(after["budget"]["tokens"], 9000)
        self.assertEqual(after["order"], ["B", "A"])
        for invalid in (
            dict(tokens=0),
            dict(tokens=True),
            dict(seed=-1),
            dict(tokens=1.5),
            dict(usd=0),
            dict(usd=-1),
            dict(usd=False),
            dict(usd="none"),
        ):
            self.request("/api/live/preview", dict(custom, **invalid), code=400)
        self.request("/api/live/save", custom)
        self.start("--library")
        updated = self.request("/api/live/library", {})
        self.assertEqual(updated["saved"], [custom])
        self.assertEqual(updated["builtins"], library["builtins"])
        self.request("/api/live/save", dict(custom, repo=0), code=400)
        self.request("/api/live/save", dict(custom, checks="[]"), code=400)
        self.request("/api/live/preview", dict(custom, repo=False), code=400)
        self.request("/api/live/preview", dict(custom, codex_effort="max"), code=400)
        self.request("/api/live/preview", dict(custom, source="x" * 16385), code=400)
        self.request("/api/live/library", {}, Authorization="", code=403)

    def test_series_preview_authentication_and_consent(self):
        self.assertIn(b"openSeries", self.request("/series.js"))
        self.assertIn(b"openLeaderboard", self.request("/leaderboard.js"))
        templates = self.request("/api/live/library", {})["builtins"]
        data = dict(
            name="Test",
            tasks=[row["settings"] for row in templates[3:5]],
            contenders=[
                dict(cli="codex", model="example", effort=e, workflow="direct")
                for e in ("low", "medium", "high")
            ],
            repeats=2,
            seed=2,
            wall_s=20,
            tokens=None,
            usd=None,
            total_usd=None,
        )
        url = "/api/live/series-preview"
        self.request(url, data, code=400)
        self.start("--library")
        self.request(url, data, code=403, Authorization="")
        preview = self.request(url, data)
        self.assertEqual(preview["runs"], 12)
        self.request("/api/live/series-start", dict(id=preview["id"], confirm=False), code=400)
        self.request("/api/live/series-start", dict(id="0" * 32, confirm=True), code=400)
        self.assertEqual(self.request("/api/live/series-history", {}), {"series": []})
        self.assertEqual(list(self.workspace.iterdir()), [])

    def test_optional_limits_in_preview_and_saved_templates(self):
        self.start("--library")
        base = self.request("/api/live/library", {})["builtins"][0]["settings"]
        for usd, tokens in ((25.50, 500000), (None, 500000), (25.50, None), (None, None)):
            data = dict(base, usd=usd, tokens=tokens)
            self.request("/api/live/save", data)
            saved = self.request("/api/live/library", {})["saved"]
            self.assertIn(data, saved)
            preview = self.request("/api/live/preview", data)
            self.assertEqual((preview["budget"]["usd"], preview["budget"]["tokens"]), (usd, tokens))
