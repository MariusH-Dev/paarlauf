import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from paarlauf import setup
from paarlauf.ui_live import Live


class SetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.live = Live(Path(tmp.name), [])

    def test_preview_and_offline_server_cannot_spend(self):
        with patch.object(setup.codex, "invoke") as call:
            plan = setup.verify("codex", "demo")
            self.assertEqual(plan["repeats"], 2)
            with self.assertRaises(ValueError):
                setup.api(
                    self.live,
                    "POST",
                    "/api/setup/verify",
                    dict(provider="codex", model="demo", confirm=True),
                )
            call.assert_not_called()

    def test_fixed_probe_bounded_and_redacted(self):
        with (
            patch.object(
                setup.codex, "invoke", side_effect=[("OK", 15), ValueError("secret"), ("wrong secret", 1)]
            ) as call,
            patch.object(setup.codex, "version", return_value="Codex 1"),
        ):
            report = setup.verify("codex", "demo", 3, live=True)
            self.assertEqual(report["passed"], 1)
            self.assertEqual(report["results"][0]["tokens"], 15)
            self.assertNotIn("secret", json.dumps(report))
            self.assertEqual(call.call_count, 3)
            for args in call.call_args_list:
                self.assertEqual(args.args[0], setup.PROBE)
            for count in (0, True, 4):
                with self.assertRaises(ValueError):
                    setup.verify("codex", "demo", count, live=True)

    def test_local_probe_only_uses_installed_models(self):
        with (
            patch.object(setup.local_models, "models", return_value=["tiny"]),
            patch.object(setup.local_models, "invoke", return_value=("OK", 10)) as call,
        ):
            with self.assertRaises(ValueError):
                setup.verify("lmstudio", "unknown", live=True)
            self.assertEqual(setup.verify("lmstudio", "tiny", live=True)["passed"], 2)
            self.assertEqual(call.call_count, 2)
            self.assertIn("timing", call.call_args.kwargs)

    def test_shutdown_keeps_the_reserved_worker_until_join(self):
        from unittest.mock import Mock

        worker = Mock()
        self.live.worker = worker
        self.live.stop = Mock()
        self.live.stop.set.side_effect = lambda: setattr(self.live, "worker", None)
        self.live.close()
        worker.join.assert_called_once()

    def test_settings_validate_and_never_approve(self):
        root = self.live.workspace
        defaults = [
            dict(cli="codex", model="demo", effort="low", workflow="direct"),
            dict(cli="ollama", model="tiny", effort="server-default", workflow="direct"),
        ]
        with self.assertRaises(ValueError):
            setup.save(root, [dict(defaults[0], confirm=True), defaults[1]])
        setup.save(root, defaults)
        self.assertEqual(setup.defaults(root), defaults)
        self.assertFalse(self.live.enabled)
        self.assertEqual([x.name for x in root.iterdir()], ["settings.json"])

    def test_web_probe_rejects_edited_prompt_and_needs_live_consent(self):
        self.live.enabled = True
        data = dict(provider="codex", model="demo", confirm=True)
        with patch.object(setup, "verify", return_value={"passed": 2}) as probe:
            for bad in (dict(data, prompt="private"), dict(data, confirm=False)):
                with self.assertRaises(ValueError):
                    setup.api(self.live, "POST", "/api/setup/verify", bad)
            probe.assert_not_called()
            self.assertEqual(setup.api(self.live, "POST", "/api/setup/verify", data), {"passed": 2})
            self.assertIsNone(self.live.worker)

    def test_detection_without_network_or_accounts(self):
        with (
            patch.object(setup, "command", return_value=None),
            patch.object(setup.codex, "models", return_value=["demo"]),
            patch.object(setup.local_models, "models", side_effect=ValueError),
        ):
            result = setup.detect()
        self.assertEqual(result["codex"]["models"], ["demo"])
        self.assertEqual(result["claude-code"]["status"], "missing")
        self.assertEqual(result["ollama"]["status"], "unknown")
