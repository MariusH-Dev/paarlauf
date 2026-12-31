"""Offline schedules and real series journals with synthetic providers and Docker."""

import json
import tempfile
import threading
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from paarlauf import nights
from paarlauf.ui_live import Live


def answer(price=0.25, tokens=4):
    return dict(
        result="function solve(){return 0}",
        is_error=False,
        total_cost_usd=price,
        modelUsage={"test": {}},
        usage=dict(
            input_tokens=1,
            output_tokens=tokens - 1,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
        ),
    )


class NightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.live = Live(self.root, [], True)
        self.addCleanup(self.live.close)
        self.now = datetime(2026, 12, 16, 20, tzinfo=UTC)
        self.queue = nights.Queue(self.live, now=lambda: self.now)
        entry = self.live.library()["builtins"][3]
        entry["id"] = "case"
        self.live.library = lambda: dict(builtins=[entry], saved=[])
        self.low = dict(cli="claude-code", model="test", effort="low", workflow="direct")
        for effort in ("low", "medium"):
            self.queue.profile(effort, dict(self.low, effort=effort))
        self.config = dict(
            name="Test",
            profiles=["low", "medium"],
            tasks=["case"],
            start="2026-12-16T20:00:00Z",
            end="2026-12-17T04:00:00Z",
            weekdays=[3, 4],
            wall_s=30,
            tokens=10,
            usd=1,
            total_tokens=40,
            total_usd=4,
            max_unpriced=0,
            repeats=2,
            seed=40,
            max_retries=1,
            notify=False,
        )
        self.enterContext(patch("paarlauf.experiment.version", return_value="test"))
        self.enterContext(patch("paarlauf.codex.version", return_value="test"))
        self.codex = self.enterContext(
            patch("paarlauf.codex.invoke", return_value=("function solve(){}", 8))
        )
        self.docker = self.enterContext(patch("paarlauf.runner.Docker")).return_value
        self.docker.verify.return_value = dict(platform="linux/arm64")
        self.docker.run.return_value = None
        self.invoke = self.enterContext(patch("paarlauf.experiment.invoke", return_value=answer()))
        self.wait = self.enterContext(patch("paarlauf.nights.backoff"))

    def approve(self, **changes):
        item = self.queue.plan(self.config | changes)
        self.queue.approve(item["id"], item["fingerprint"])
        return item["id"]

    def state(self, key):
        return self.queue.preview(key)["state"]

    def test_unattended_series_still_requires_finite_wall_time(self):
        with self.assertRaises(ValueError):
            self.queue.plan(dict(self.config, wall_s=None))

    def test_only_approved_due_entries_run_and_all_rejections_are_final(self):
        draft = self.queue.plan(self.config)
        self.assertEqual(self.queue.due(self.now), [])
        self.queue.run_due()
        self.invoke.assert_not_called()
        key = self.approve()
        self.assertEqual(self.queue.due(self.now - timedelta(seconds=1)), [])
        self.assertEqual(self.queue.due(self.now), [key])
        self.assertEqual(self.queue.due(self.now + timedelta(hours=8)), [])
        self.queue.run_due()
        self.queue.run_due()
        self.assertEqual(self.state(key), "done")
        self.assertEqual(self.state(draft["id"]), "draft")
        self.assertEqual(self.invoke.call_count, 4)
        self.wait.assert_not_called()
        result = json.loads((self.root / "nights" / "summaries" / (key + ".json")).read_text())
        self.assertEqual((result["tokens"], result["priced_usd"]), (16, 1))
        self.assertEqual(result["accepted"], 0)
        self.assertNotIn("function solve", json.dumps(result))
        series = self.live.series.request("history", {})["series"]
        self.assertEqual([(s["id"], s["state"]) for s in series], [(key, "done")])

    def test_reject_bad_plan_limits_profiles_and_offline_approval(self):
        for change in (
            dict(total_tokens=39),
            dict(total_usd=3.99),
            dict(tokens=None),
            dict(usd=None),
            dict(weekdays=[]),
            dict(start=self.config["end"]),
            dict(weekdays=[True]),
            dict(max_retries=4),
            dict(max_retries=True),
            dict(profiles=["low", "low"]),
            dict(tasks=["nope"]),
            dict(tasks=["case", "case"]),
            dict(notify=1),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.queue.plan(self.config | change)
        with self.assertRaises(ValueError):
            self.queue.profile("invalid", dict(self.low, cli="pi"))
        item = self.queue.plan(self.config)
        key = item["id"]
        with self.assertRaises(ValueError):
            self.queue.approve(key, "wrong")
        self.live.enabled = False
        with self.assertRaises(ValueError):
            self.queue.approve(key, item["fingerprint"])
        with self.assertRaises(ValueError):
            nights.api(
                self.live, "POST", "/api/nights/approve", dict(id=key, fingerprint=item["fingerprint"])
            )
        self.assertEqual(self.state(key), "draft")
        self.invoke.assert_not_called()

    def test_mixed_reservations_fail_closed_until_unpriced_runs_are_bounded(self):
        self.queue.profile("other", dict(self.low, cli="codex"))
        self.config.update(profiles=["low", "other"], total_usd=2)
        with self.assertRaises(ValueError):
            self.queue.plan(self.config)
        with self.assertRaises(ValueError):
            self.queue.plan(dict(self.config, max_unpriced=2, total_usd=1.99))
        key = self.approve(max_unpriced=2)
        self.queue.run_due()
        self.assertEqual(self.state(key), "done")
        self.assertEqual((self.codex.call_count, self.invoke.call_count), (2, 2))
        summary = self.queue.preview(key)["summary"]
        self.assertEqual((summary["tokens"], summary["priced_usd"], summary["unpriced_runs"]), (24, 0.5, 2))
        self.assertIsNone(summary["work_usd"])

    def test_tampering_invalidates_approval_but_profile_updates_cannot_redirect(self):
        key = self.approve()
        self.queue.profile("low", dict(self.low, cli="codex"))
        path = self.root / "nights" / "entries" / (key + ".json")
        entry = json.loads(path.read_text())
        entry["spec"]["end"] = "2026-12-17T04:01:00Z"
        path.write_text(json.dumps(entry))
        self.queue.run_due()
        self.invoke.assert_not_called()
        self.codex.assert_not_called()
        self.assertEqual(self.state(key), "invalid")
        self.assertEqual(self.queue.preview(key)["config"]["contenders"][0]["cli"], "claude-code")

    def test_retry_only_before_first_call_and_with_bounded_backoff(self):
        unavailable = HTTPError("", 503, "", None, None)
        self.addCleanup(unavailable.close)
        self.docker.verify.side_effect = [unavailable, *[dict(platform="linux/arm64")] * 3]
        key = self.approve(repeats=1)
        self.queue.run_due()
        self.assertEqual(self.state(key), "done")
        self.wait.assert_called_once()
        self.assertEqual(self.invoke.call_count, 2)
        self.docker.verify.reset_mock()
        self.docker.verify.side_effect = TimeoutError()
        key = self.approve()
        self.queue.run_due()
        self.assertEqual(self.state(key), "failed")
        self.assertEqual(self.docker.verify.call_count, 2)
        self.assertEqual(self.invoke.call_count, 2)
        self.docker.verify.side_effect = ValueError("isolation")
        self.approve()
        self.queue.run_due()
        self.assertEqual(self.docker.verify.call_count, 3)

    def test_unknown_cost_or_token_overrun_stops_even_mid_study(self):
        self.invoke.side_effect = [answer(None), answer(tokens=11), TimeoutError()]
        for count in range(1, 4):
            key = self.approve()
            self.queue.run_due()
            self.assertEqual(self.state(key), "failed")
            self.assertEqual(self.invoke.call_count, count)
            with self.assertRaises(ValueError):
                self.live.series.request("resume", {"id": key})
        self.wait.assert_not_called()

    def test_cancel_before_or_during_dispatch_and_exclusive_scheduler(self):
        early, key = self.approve(), self.approve()
        self.queue.cancel(early)
        arrived, release = threading.Event(), threading.Event()

        def respond(*args):
            arrived.set()
            release.wait(5)
            args[-1]()
            return answer()

        self.invoke.side_effect = respond
        thread = threading.Thread(target=self.queue.run_due)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(release.set)
        self.assertTrue(arrived.wait(3))
        other = nights.Queue(Live(self.root, [], True), now=lambda: self.now)
        other.run_due()
        other.cancel(key)
        release.set()
        thread.join(5)
        self.queue.run_due()
        self.assertEqual(self.invoke.call_count, 1)
        self.assertEqual(self.state(key), "cancelled")
        self.assertEqual(self.state(early), "cancelled")

    def test_weekday_and_expiry(self):
        key = self.approve(weekdays=[4])
        self.queue.run_due()
        self.assertEqual(self.state(key), "approved")
        self.now += timedelta(hours=8)
        self.queue.run_due()
        self.assertEqual(self.state(key), "expired")
        self.invoke.assert_not_called()

    def test_pause_fresh_approval_resumes_only_untouched_studies(self):
        key = self.approve()
        paused = False

        def pause(*args):
            nonlocal paused
            if not paused:
                self.live.series.request("pause", {"id": key})
                paused = True
            return answer()

        self.invoke.side_effect = pause
        self.queue.run_due()
        self.assertEqual(self.state(key), "paused")
        self.assertEqual(self.invoke.call_count, 2)
        original = self.live.series.read(key)
        self.assertEqual([r["state"] for r in original["queue"]], ["done", "pending"])
        self.assertRaises(ValueError, self.live.series.request, "resume", {"id": key})
        restarted = nights.Queue(Live(self.root, [], True), now=lambda: self.now)
        self.addCleanup(restarted.live.close)
        restarted.run_due()
        self.assertEqual(self.invoke.call_count, 2)
        restarted.approve(key, restarted.preview(key)["fingerprint"])
        restarted.run_due()
        self.assertEqual(self.state(key), "done")
        self.assertEqual(self.invoke.call_count, 4)
        self.assertEqual(self.live.series.read(key)["queue"][0], original["queue"][0])

    def test_crash_after_report_does_not_repeat_or_reapprove(self):
        key = self.approve(repeats=1)
        self.queue.run_due()
        path = self.root / "series" / key / "series.json"
        doc = json.loads(path.read_text())
        doc["state"] = doc["queue"][0]["state"] = "running"
        path.write_text(json.dumps(doc))
        entry = self.queue.read(key)
        entry["state"] = "running"
        self.queue.save(entry)
        self.queue.run_due()
        self.assertEqual(self.state(key), "done")
        self.assertEqual(self.invoke.call_count, 2)

    def test_deadline_and_notification(self):
        key = self.approve(notify=True)

        def expire(*args):
            self.now += timedelta(hours=8)
            args[-1]()

        self.invoke.side_effect = expire
        with patch("paarlauf.nights.notification") as notify:
            self.queue.run_due()
            notify.assert_called_once_with("expired")
        self.assertEqual(self.state(key), "expired")
        self.assertEqual(self.invoke.call_count, 1)
        self.wait.assert_not_called()

    def test_live_busy_defers_and_dashboard_needs_explicit_confirmation(self):
        draft = nights.api(self.live, "POST", "/api/nights/plan", self.config)
        key = draft["id"]
        payload = dict(id=key, fingerprint=draft["fingerprint"], confirm=False)
        with self.assertRaises(ValueError):
            nights.api(self.live, "POST", "/api/nights/approve", payload)
        self.queue.approve(key, draft["fingerprint"])
        with patch.object(self.live, "worker", threading.current_thread()):
            self.queue.run_due()
        self.assertEqual(self.state(key), "approved")
        self.invoke.assert_not_called()

    def test_scheduler_ignores_disabled_live_access_and_symlinked_queue(self):
        self.live.enabled = False
        nights.watch(self.live)
        self.assertFalse(hasattr(self.live, "night_worker"))
        other = self.root / "other"
        other.mkdir()
        (other / "nights").symlink_to(self.root / "nights")
        q = nights.Queue(Live(other, [], True))
        self.assertRaises(ValueError, q.profile, "no", self.low)
        self.assertRaises(ValueError, q.run_due)
        self.assertRaises(ValueError, q.preview, "../nights")
