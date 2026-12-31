import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from paarlauf import claude, codex, local_models, loopback, pi, process, terminal


class Providers(unittest.TestCase):
    def test_codex_catalog_only_shows_visible_ids(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, CODEX_HOME=home):
            self.assertEqual(codex.models(), [])
            path = Path(home) / "models_cache.json"
            path.write_text(
                json.dumps(
                    {
                        "models": [
                            {"slug": "test-1", "visibility": "list", "secret": "private"},
                            {"slug": "test-2", "visibility": "hide"},
                            {"slug": "invalid value", "visibility": "list"},
                        ]
                    }
                )
            )
            self.assertEqual(codex.models(), ["test-1"])

    def test_catalog_filtering_and_local_answer(self):
        for provider in ("lmstudio", "ollama"):
            model = "org/model_3:7b"
            catalog = {
                "models": [
                    {"name": model, "key": model, "type": "llm"},
                    {"key": "embed", "type": "embedding"},
                    {"name": "abc:cloud"},
                    {"name": "proxy", "remote_host": "remote"},
                ]
            }
            with patch("paarlauf.local_models.query", return_value=catalog):
                self.assertEqual(local_models.models(provider), [model])
            msg = {"role": "assistant", "content": "public"}
            answer = dict(
                model=model,
                choices=[dict(message=msg, finish_reason="stop")],
                usage=dict(prompt_tokens=5, completion_tokens=2),
                done=True,
                message=msg,
                prompt_eval_count=5,
                eval_count=2,
            )
            with patch("paarlauf.local_models.query", return_value=answer) as query:
                self.assertEqual(local_models.invoke({}, "system", provider, model, 0, None), ("public", 7))
                self.assertNotIn("tools", query.call_args.args[1])
                msg["tool_calls"] = [{}]
                with self.assertRaises(ValueError):
                    local_models.invoke({}, "system", provider, model, 0, None)

    def test_pi_plain_text_and_no_tool_calls(self):
        msg = dict(
            role="assistant",
            provider="example",
            model="model",
            stopReason="stop",
            content=[dict(type="text", text="answer")],
            usage=dict(totalTokens=34),
        )

        def payload():
            return 0, json.dumps(dict(type="message_end", message=msg)).encode()

        with patch("paarlauf.pi.run_process", return_value=payload()) as run:
            self.assertEqual(pi.invoke({}, "", "example/model", 0, None), ("answer", 34))
            self.assertIn("--no-tools", run.call_args.args[0])
            self.assertIn("--no-mcp", run.call_args.args[0])
            msg["content"].append(dict(type="toolCall"))
            run.return_value = payload()
            with self.assertRaises(ValueError):
                pi.invoke({}, "", "example/model", 0, None)

    def test_terminal_streams_before_exit_without_raw_content(self):
        from paarlauf.terminal import listen

        lines = []
        program = """import time
print('{"type":"thread.started","secret":"private"}', flush=True)
print('{"type":"item.completed","item":{"type":"reasoning","text":"private"}}', flush=True)
time.sleep(.35)
"""
        seen = []
        with listen(lambda *entry: lines.append(entry)):
            status, data = process.run_process(
                [sys.executable, "-c", program],
                b"",
                time.monotonic() + 3,
                lambda: seen.append(len(lines)),
                stream="codex",
            )
        self.assertIn(b"private", data)
        self.assertEqual(status, 0)
        self.assertGreater(sum(n > 0 for n in seen), 1)
        self.assertNotIn("private", str(lines))
        self.assertIn("thread.started", str(lines))

    def test_ui_claude_reads_one_streamed_result_and_counts_only_visible_text(self):
        events = [
            dict(type="system", subtype="init", cwd="private"),
            dict(type="stream_event", event=dict(delta=dict(type="thinking_delta", thinking="private"))),
            dict(type="stream_event", event=dict(delta=dict(type="text_delta", text="private"))),
            dict(type="result", result="private", usage=dict(output_tokens=9)),
        ]
        lines = []
        output = b"\n".join(json.dumps(e).encode() for e in events)
        with (
            terminal.listen(lambda *entry: lines.append(entry)),
            patch("paarlauf.claude.run_process", return_value=(0, output)) as process_mock,
        ):
            reply = claude.invoke({}, "system", "test", "low", 1, 0, None)
            self.assertEqual(reply, events[-1])
            self.assertIn("stream-json", process_mock.call_args.args[0])
            observer = terminal.Stream("claude")
            for line in output.splitlines():
                observer.line(line)
            self.assertEqual(observer.count, 7)
        self.assertNotIn("private", str(lines))
        self.assertIn("7 Zeichen", str(lines))

    def test_unlimited_local_model_wait_does_not_change_catalog_or_bounded_queries(self):
        with patch.object(local_models, "run_process", return_value=(0, b"{}")) as run:
            for body, deadline, unlimited in (
                (None, 3, False),
                ({"model": "test"}, 300, False),
                ({"model": "test"}, float("inf"), True),
            ):
                local_models.query("ollama", body, deadline, None)
                self.assertEqual("--no-timeout" in run.call_args.args[0], unlimited)
        with patch("paarlauf.loopback.http.client.HTTPConnection") as factory:
            response = factory.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b"{}"
            loopback.request("lmstudio", {"model": "test"}, timeout=None)
            factory.assert_called_once_with("127.0.0.1", 1234, timeout=None)

    def test_local_client_only_uses_fixed_loopback_paths_and_rejects_redirects(self):
        with patch("paarlauf.loopback.http.client.HTTPConnection") as factory:
            connection = factory.return_value
            response = connection.getresponse.return_value
            response.status = 302
            with self.assertRaises(ValueError):
                loopback.request("lmstudio", None)
            factory.assert_called_once_with("127.0.0.1", 1234, timeout=300)
            connection.request.assert_called_once_with("GET", "/api/v1/models")
            connection.close.assert_called_once()
            response.status = 200
            response.read.return_value = b"{}"
            self.assertEqual(loopback.request("ollama", {"model": "test"}), b"{}")
            factory.assert_called_with("127.0.0.1", 11434, timeout=300)
            self.assertEqual(connection.request.call_args.args[:2], ("POST", "/api/chat"))
