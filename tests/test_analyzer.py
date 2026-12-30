import http.client
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from paarlauf import analyzer, claude
from paarlauf.ui_live import Live


class AnalyzerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        home = patch.object(analyzer, "home", return_value=self.root / "private")
        home.start()
        self.addCleanup(home.stop)

    def test_explicit_approval_and_pinned_source(self):
        self.assertIsNone(analyzer.approve({"id": "test", "confirm": True}))
        for invalid in [True, 1, None, "yes", "http://localhost:5555"]:
            with self.assertRaises(ValueError):
                analyzer.approve({"id": "test", "confirm": True, "analyzer": invalid})
        with self.assertRaises(ValueError):
            analyzer.approve({"id": "test", "confirm": False, "analyzer": "private-v1"})
        with self.assertRaises(ValueError):
            analyzer.verify(b"changed")
        self.assertFalse(analyzer.available())
        self.assertFalse(analyzer.home().exists())

    def test_diagnostics_change_the_measured_environment_only_when_enabled(self):
        plan = {"conditions": {"environment": "image"}, "variants": [{"cli": "claude-code"}]}
        analyzer.mark(plan)
        self.assertEqual(plan["conditions"]["environment"], "image")
        with analyzer.scope(object()):
            analyzer.mark(plan)
        self.assertIn("claude-analyzer-v1", plan["conditions"]["environment"])

    def test_capture_is_off_without_approval(self):
        with patch("paarlauf.claude.run_process", return_value=(0, b"{}")) as run:
            claude.invoke({}, "test", "test", "medium", None, 100, lambda: None)
            self.assertIsNone(run.call_args.kwargs.get("claude_url"))
        self.assertFalse(analyzer.home().exists())

    @patch("paarlauf.analyzer.shutil.which", return_value="/test/node")
    def test_job_scoped_opt_in_and_no_leak_on_repeat(self, _node):
        live = Live(self.root / "workspace", [], True)
        self.addCleanup(live.close)
        task = live.library()["builtins"][3]["settings"]
        approved = dict(confirm=True, analyzer="private-v1")
        calls = []

        def dispatch(*args):
            calls.append(analyzer.current.get() is not None)
            return dict(complete=True, variants=[dict(by_status=dict(completed=1))] * 2)

        with (
            patch("paarlauf.experiment.dispatch", side_effect=dispatch),
            patch.object(analyzer, "program", return_value=""),
        ):
            for capture in [True, False]:
                preview = live.request("preview", task)
                payload = dict(id=preview["id"], confirm=True)
                live.request("start", payload | approved if capture else payload)
                live.worker.join(3)
                self.assertEqual("analyzer" in live.status()["job"], capture)
                self.assertIsNone(analyzer.current.get())
        self.assertEqual(calls, [True, False])

    @unittest.skipUnless(shutil.which("node"), "requires Node")
    def test_private_proxy_with_synthetic_upstream(self):
        # No network access beyond loopback. Replace the upstream with an in-memory stream.
        mock = """
import {Readable} from 'node:stream'
import {EventEmitter} from 'node:events'
https.request=(opts,callback)=>{
  if(opts.hostname!=='api.anthropic.com'||opts.headers.authorization!=='Bearer secret')
    throw Error('forwarding')
  const req = new EventEmitter()
  req.end=body=>callback(Object.assign(Readable.from([body]),{
      statusCode:200,headers:{'content-type':'application/json','x-secret':'private-header'}}))
  return req
}
function auditRequest(req){ return req.model }
function renderAudit(model){ return 'audit '+model }
"""
        with patch.object(analyzer, "program", return_value=mock + analyzer.bridge()):
            capture = analyzer.approve(dict(id="test", confirm=True, analyzer="private-v1"))
        with analyzer.scope(capture):
            with analyzer.endpoint() as url:
                import urllib.parse

                parsed = urllib.parse.urlsplit(url)
                self.assertEqual(parsed.hostname, "127.0.0.1")

                def send(path):
                    conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
                    try:
                        conn.request(
                            "POST",
                            path,
                            body,
                            {"Authorization": "Bearer secret", "Content-Type": "application/json"},
                        )
                        response = conn.getresponse()
                        return response.status, response.read()
                    finally:
                        conn.close()

                body = json.dumps(dict(model="demo", messages=["full payload"])).encode()
                self.assertEqual(send("/v1/messages")[0], 404)
                self.assertEqual(send(parsed.path + "/other")[0], 404)
                for suffix in ["", "?beta=true", "/count_tokens"]:
                    self.assertEqual(send(parsed.path + "/v1/messages" + suffix), (200, body))
        files = list(capture.folder.glob("*.request.json"))
        self.assertEqual(len(files), 3)
        self.assertEqual(capture.count, 3)
        for file in files:
            self.assertEqual(file.read_bytes(), body)
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(len(list(capture.folder.glob("*.md"))), 3)
        for file in capture.folder.iterdir():
            self.assertNotIn(b"secret", file.read_bytes())
            self.assertNotIn(b"private-header", file.read_bytes())
        self.assertEqual(capture.folder.stat().st_mode & 0o777, 0o700)
        with analyzer.endpoint() as url:
            self.assertIsNone(url)
