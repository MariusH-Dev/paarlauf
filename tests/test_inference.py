"""Recorded loopback responses only, including incomplete and malformed streams."""

import io
import json
import unittest
from unittest.mock import patch

from paarlauf import local_models, loopback


class InferenceTests(unittest.TestCase):
    def stream(self, provider, rows):
        def line(row):
            payload = json.dumps(row)
            return ("data: " + payload if provider == "lmstudio" else payload) + "\n"

        data = "".join(map(line, rows))
        if provider == "lmstudio":
            data += "data: [DONE]\n"
        with patch.object(loopback.time, "monotonic", return_value=2.5):
            return loopback.collect(io.BytesIO(data.encode()), provider, 2)

    def test_ollama_observations(self):
        rows = [
            dict(model="m", message=dict(role="assistant", content="ok"), done=False),
            dict(
                model="m",
                message=dict(role="assistant", content=""),
                done=True,
                load_duration=123000000,
                eval_count=8,
                prompt_eval_count=9,
                eval_duration=500000000,
            ),
        ]
        result = self.stream("ollama", rows)
        with patch.object(local_models, "query", return_value=result) as call:
            timing = {}
            self.assertEqual(local_models.invoke({}, "", "ollama", "m", 0, None, timing=timing), ("ok", 17))
            self.assertTrue(call.call_args.args[1]["stream"])
            self.assertGreater(timing.pop("overall_tokens_s"), 0)
            self.assertGreater(timing.pop("stream_bytes"), 0)
            self.assertEqual(timing, dict(ttft_s=0.5, load_s=0.123, tokens_s=16))

    def test_sse_text_and_usage_separate_from_private_reasoning(self):
        rows = [
            dict(model="m", choices=[dict(delta=dict(role="assistant", reasoning_content="omit"))]),
            dict(model="m", choices=[dict(delta=dict(content="OK"), finish_reason="stop")]),
            dict(model="m", choices=[], usage=dict(prompt_tokens=5, completion_tokens=1)),
        ]
        result = self.stream("lmstudio", rows)
        self.assertNotIn("omit", json.dumps(result))
        with patch.object(local_models, "query", return_value=result):
            metrics = {}
            self.assertEqual(
                local_models.invoke({}, "", "lmstudio", "m", 0, None, timing=metrics), ("OK", 6)
            )
            self.assertGreater(metrics.pop("overall_tokens_s"), 0)
            self.assertGreater(metrics.pop("stream_bytes"), 0)
            self.assertEqual(metrics, dict(ttft_s=0.5, load_s=None, tokens_s=None))

    def test_long_stream_short_answer(self):
        # A long run can emit megabytes of event envelopes before its first text.
        event = dict(
            model="m",
            choices=[dict(delta=dict(reasoning_content="omit"))],
            id="x" * 60,
            object="chat.completion.chunk",
            created=12345678,
            fingerprint="f" * 40,
        )
        rows = [event] * 8192 + [
            dict(
                model="m", choices=[dict(delta=dict(content='{"action":"finish"}'), finish_reason="stop")]
            ),
            dict(model="m", choices=[], usage=dict(prompt_tokens=5000, completion_tokens=8193)),
        ]
        result = self.stream("lmstudio", rows)
        self.assertNotIn("omit", json.dumps(result))
        with patch.object(local_models, "query", return_value=result):
            answer, tokens = local_models.invoke({}, "", "lmstudio", "m", 0, None, timing={})
        self.assertEqual((answer, tokens), ('{"action":"finish"}', 13193))
        self.assertGreater(result["stream_bytes"], 2 * 1024 * 1024)

    def test_limit_each_line_total_stream_and_assembled_text(self):
        def event(content):
            return dict(model="m", message=dict(content=content), done=False)

        with patch.object(loopback, "LIMIT", 256), patch.object(loopback, "STREAM_LIMIT", 1024):
            with self.assertRaisesRegex(ValueError, "stream size"):
                self.stream("ollama", [event("x" * 256)])
            with self.assertRaisesRegex(ValueError, "stream size"):
                self.stream("ollama", [event("")] * 24)
            with self.assertRaisesRegex(ValueError, "response size"):
                self.stream("ollama", [event("x" * 140)] * 2)

    def test_reject_cross_model_tool_calls_and_incomplete_streams(self):
        for rows in (
            [dict(model="m", done=False, message={})],
            [dict(model="m", message={"tool_calls": [1]}, done=True)],
            [dict(model="a", message={}), dict(model="b", done=True, message={})],
        ):
            with self.assertRaises(ValueError):
                self.stream("ollama", rows)

    def test_only_known_timing_fields_reach_the_browser(self):
        from paarlauf.ui import inference

        calls = [
            {"timing": {"load_s": -1, "ttft_s": 0.3, "tokens_s": True, "content": "secret"}},
            {"timing": "secret"},
        ]
        observed = inference(calls, "ollama")
        self.assertEqual(len(observed), 2)
        self.assertIsNone(observed[0]["tokens_s"])
        self.assertEqual(observed[0]["ttft_s"], 0.3)
        self.assertIsNone(observed[0]["load_s"])
        self.assertNotIn("secret", json.dumps(observed))
        self.assertIsNone(inference(calls, "codex")[0]["ttft_s"])
