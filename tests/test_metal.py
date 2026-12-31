"""Lichtspur planning and end-to-end rendering with offline model responses."""

import json
import math
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from paarlauf import exchange, experiment, metal, ram, score, ui
from paarlauf.ui_live import Live

MODEL = dict(cli="codex", model="fixture-a", effort="low", workflow="direct")
SAMPLE = score.STARTER.replace("a = 0", "a = 0.02 * sin(2*pi*220*t)")


class LichtspurTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.live = Live(self.root, [], True)
        self.addCleanup(self.live.close)
        self.settings = dict(metal.library()[0]["settings"], contenders=[MODEL], wall_s=None)
        self.enterContext(patch.object(experiment.codex, "version", return_value="codex fixture"))
        self.invoke = self.enterContext(patch.object(experiment.codex, "invoke", return_value=(SAMPLE, 42)))
        self.docker = self.enterContext(patch.object(experiment.runner, "Docker"))

    def start(self, settings):
        preview = self.live.request("preview", settings)
        self.live.request("start", dict(id=preview["id"], confirm=True))
        return self.root / preview["id"]

    def finish(self, expected):
        self.live.worker.join(60)
        job = self.live.status()["job"]
        self.assertEqual(job["state"], expected, job)
        self.docker.assert_not_called()
        return job

    def test_solo_and_pair_previews_require_distinct_direct_contenders(self):
        for item, kib in zip(metal.library(), (4, 16, 64), strict=True):
            settings = dict(item["settings"], contenders=[MODEL])
            self.assertEqual(settings["ram_kib"], kib)
            self.assertEqual(self.live.preview(settings)["order"], ["A"])
            settings["contenders"] = [MODEL, dict(MODEL, model="fixture-b")]
            self.assertCountEqual(self.live.preview(settings)["order"], ["A", "B"])
        for invalid in (
            [],
            [MODEL, MODEL],
            [dict(MODEL, workflow="self-check")],
            [dict(MODEL, effort=e) for e in ("low", "medium", "high")],
        ):
            with self.assertRaises(ValueError):
                self.live.preview(dict(self.settings, contenders=invalid))
        other = self.live.library()["builtins"][3]["settings"]
        with self.assertRaises(ValueError):
            self.live.prepare(other, contenders=[MODEL])
        self.assertIsNone(self.live.preview(dict(other, wall_s=None))["budget"]["wall_s"])
        self.invoke.assert_not_called()

    def test_unavailable_gpu_stops_before_provider(self):
        with patch.object(metal, "supported", return_value=False):
            folder = self.start(self.settings)
            job = self.finish("failed")
        self.assertIn("metal-check", job["message"])
        self.assertFalse(folder.exists())
        self.invoke.assert_not_called()

    def test_unlimited_slot_can_still_be_cancelled(self):
        entered = threading.Event()

        def wait_for_cancel(prompt, system, model, effort, deadline, control):
            entered.set()
            self.live.stop.wait(5)
            control()
            raise AssertionError("missed cancellation")

        self.invoke.side_effect = wait_for_cancel
        renderer = self.enterContext(patch.object(metal, "Renderer")).return_value
        renderer.device = "Apple Test"
        folder = self.start(self.settings)
        self.assertTrue(entered.wait(5))
        self.live.request("cancel", {"id": folder.name})
        self.finish("cancelled")
        renderer.render.assert_not_called()
        self.assertEqual(self.invoke.call_args.args[-2], math.inf)
        self.assertEqual(ui.owned(folder)["attempts"][0]["status"], "cancelled")

    def test_invalid_budget_values_cannot_silently_remove_limits(self):
        for value in (False, 0, -1, 1.5, 301, ""):
            with self.assertRaises(ValueError):
                self.live.preview(dict(self.settings, wall_s=value))

    def test_solo_capture_and_shareable_report(self):
        renderer = self.enterContext(patch.object(metal, "Renderer")).return_value
        renderer.device = "Apple Test"

        def render(source, evidence, control):
            evidence.update(
                language="metal",
                device=renderer.device,
                status="ok",
                gpu_ns=5,
                bytes=len(source.encode()),
                buffer_bytes=ram.SIZE,
            )
            return bytes(ram.SIZE)

        renderer.render.side_effect = render
        with patch.object(ram, "metrics", return_value=(True, True)):
            folder = self.start(self.settings)
            self.assertTrue(self.finish("done")["solo"])
        self.invoke.assert_called_once()
        self.assertEqual(self.invoke.call_args.args[-2], math.inf)
        view = ui.owned(folder)
        self.assertEqual(view["plan"]["factor"], "solo")
        self.assertIsNone(view["plan"]["budget"]["wall_s"])
        self.assertEqual(view["sourceSlots"], ["A1"])
        self.assertEqual(view["captureSlots"], ["A1"])
        self.assertEqual(view["attempts"][0]["evaluation"]["ram"]["gpu_ns"], 5)
        self.assertEqual(len(view["report"]["variants"]), 1)
        exchange.validate_report(json.loads((folder / "report.json").read_text()), view["plan"])
        self.assertEqual(len(self.live.capture(dict(id=folder.name, slot="A1"))), ram.SIZE)
        with self.assertRaises(ValueError):
            self.live.capture(dict(id=folder.name, slot="B1"))
        with self.assertRaises(ValueError):
            exchange.validate_report(dict(view["report"], suite=ram.SUITE))

    @unittest.skipUnless(os.environ.get("PAARLAUF_TEST_METAL") == "1", "opt-in Apple GPU test")
    def test_real_metal_pair_with_offline_provider(self):
        settings = dict(self.settings, contenders=[MODEL, dict(MODEL, model="fixture-b")], wall_s=60)
        folder = self.start(settings)
        self.assertFalse(self.finish("done")["solo"])
        self.assertEqual(self.invoke.call_count, 2)
        self.assertTrue(all(math.isfinite(call.args[-2]) for call in self.invoke.call_args_list))
        view = ui.owned(folder)
        self.assertCountEqual(view["captureSlots"], ["A1", "B1"])
        for attempt in view["attempts"]:
            self.assertTrue(attempt["accepted"])
            result = attempt["evaluation"]["ram"]
            self.assertTrue(result["device"].startswith("Apple "))
            self.assertGreater(result["gpu_ns"], 0)
            self.assertGreaterEqual(result["buffer_bytes"], ram.SIZE)
