"""Synthetic, independent provider selections in a live-format study."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from paarlauf import experiment, native
from paarlauf.local import schedule


def contender(cli, model, effort="server-default", workflow="direct"):
    return dict(cli=cli, model=model, effort=effort, workflow=workflow)


class Contenders(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.args = SimpleNamespace(
            repo=None,
            source="function solve(x) {}",
            task=root / "task",
            checks=root / "checks",
            name="Synthetic increment",
            function="solve",
            directory=root / "study",
            usd=2,
            seed=3,
            wall_s=60,
            a="direct",
            b="direct",
        )
        self.args.task.write_text("Add one.")
        self.args.checks.write_text('[{"input":41,"expected":42}]')
        self.codex = contender("codex", "test", "low")
        self.claude = contender("claude-code", "sonnet", "medium")
        self.pi = contender("pi", "vendor/example")
        self.local = contender("ollama", "local:7b")
        self.studio = contender("lmstudio", "org/name")

    def prepare(self, *values):
        self.args.contenders = list(values)
        return experiment.prepare(self.args)

    def test_one_axis_or_a_bundle(self):
        for first, change, factor in (
            (self.codex, dict(workflow="self-check"), "workflow"),
            (self.codex, dict(effort="xhigh"), "model"),
            (self.local, dict(model="local:1b"), "model"),
            (self.pi, dict(model="vendor/another"), "model"),
            (self.local, dict(cli="lmstudio"), "bundle"),
            (self.claude, dict(model="opus", effort="max"), "bundle"),
            (self.codex, dict(model="other", workflow="test-review"), "bundle"),
        ):
            with self.subTest(first=first, change=change):
                plan, _, _ = self.prepare(first, first | change)
                self.assertEqual(plan["factor"], factor)
                self.assertEqual(
                    plan["suite"], experiment.SUITE if first == self.claude else experiment.AGENT_SUITE
                )
                if first != self.claude:
                    self.assertEqual(plan["budget"]["usd"], 0)
                    self.assertEqual(plan["conditions"]["accounting"], "tokens-only-unpriced-v1")

    def test_strict_selections_and_duplicate_detection(self):
        for invalid in (
            None,
            {},
            [],
            [self.codex],
            [self.codex, self.claude, self.codex],
            [dict(self.codex, model=f"m{i}") for i in range(9)],
            [self.codex, dict(self.codex, model="TEST")],
        ):
            self.args.contenders = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                experiment.prepare(self.args)
        for bad in (
            None,
            {},
            dict(self.codex, extra="x"),
            dict(self.codex, cli=[]),
            dict(self.codex, cli="unknown"),
            dict(self.codex, model="-bad"),
            dict(self.codex, effort="max"),
            dict(self.claude, effort="server-default"),
            dict(self.local, effort="low"),
            dict(self.local, model="remote:cloud"),
            dict(self.pi, model="invalid"),
            dict(self.pi, workflow="unsupported"),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.prepare(self.codex, bad)

    def test_claude_budget_in_later_slot_and_no_stale_provider_flags(self):
        self.args.local_provider, self.args.pi_model = "ollama", "vendor/example"
        for amount, accounting in (
            (17, "claude-only-usd-cap-codex-unpriced-tokens-v1"),
            (None, "claude-uncapped-other-unpriced-v1"),
        ):
            self.args.usd = amount
            plan, _, _ = self.prepare(self.codex, self.claude)
            self.assertEqual(plan["budget"]["usd"], amount)
            self.assertEqual(plan["conditions"]["accounting"], accounting)
            self.assertEqual([v["cli"] for v in plan["variants"]], ["codex", "claude-code"])

    def test_native_rejects_test_review_in_any_position(self):
        self.args.function = "render"
        self.args.ram_kib, self.args.renderer = 4, native.SUITE
        self.args.checks.write_text(json.dumps(native.CHECKS))
        plan, _, _ = self.prepare(self.codex, self.local, self.pi)
        self.assertEqual(plan["suite"], native.SUITE)
        with self.assertRaises(ValueError):
            self.prepare(self.codex, self.local, dict(self.pi, workflow="test-review"))

    def test_preflight_checks_every_local_model_before_any_agent(self):
        selection = self.prepare(self.codex, self.local, self.studio, dict(self.local, model="unavailable"))
        with (
            patch("paarlauf.runner.Docker") as worker,
            patch("paarlauf.codex.invoke") as codex,
            patch("paarlauf.local_models.invoke") as local,
            patch("paarlauf.codex.version", return_value="codex"),
            patch("paarlauf.local_models.models", return_value=["local:7b", "org/name"]),
        ):
            worker.return_value.verify.return_value = {"platform": "linux/arm64"}
            with self.assertRaisesRegex(ValueError, "local model unavailable"):
                experiment.dispatch(self.args, *selection, lambda: None)
            codex.assert_not_called()
            local.assert_not_called()
            self.assertFalse(self.args.directory.exists())

    def test_codex_failure_with_known_usage_does_not_skip_other_contenders(self):
        selection = self.prepare(
            self.codex, dict(self.codex, effort="high"), dict(self.codex, effort="medium")
        )
        with (
            patch("paarlauf.runner.Docker") as worker,
            patch("paarlauf.codex.version", return_value="codex"),
            patch(
                "paarlauf.codex.invoke",
                side_effect=[
                    ("x" * 3801, 900),
                    ("function solve(x){return x+1}", 14),
                    ("function solve(x){return x+1}", 18),
                ],
            ) as codex,
        ):
            worker.return_value.verify.return_value = {"platform": "linux/arm64"}
            worker.return_value.run.return_value = 42
            report = experiment.dispatch(self.args, *selection, lambda: None)
            self.assertEqual(codex.call_count, 3)
            self.assertTrue(report["complete"])
            self.assertEqual(sum(v["accepted"] for v in report["variants"]), 2)
            self.assertTrue(all(v["work_usd"] is None for v in report["variants"]))
            rows = json.loads((self.args.directory / "attempts.json").read_text())
            self.assertEqual(
                [(r["status"], r["tokens"]) for r in rows],
                [("failed", 900), ("completed", 14), ("completed", 18)],
            )

    def test_token_overrun_preserves_evidence_and_stops_before_next_slot(self):
        self.args.tokens = 15
        selection = self.prepare(
            self.codex, dict(self.codex, effort="high"), dict(self.codex, effort="medium")
        )
        with (
            patch("paarlauf.runner.Docker") as worker,
            patch("paarlauf.codex.version", return_value="codex"),
            patch("paarlauf.codex.invoke", return_value=("function solve(x){return x+1}", 16)) as codex,
        ):
            worker.return_value.verify.return_value = {"platform": "linux/arm64"}
            report = experiment.dispatch(self.args, *selection, lambda: None)
            self.assertFalse(report["complete"])
            codex.assert_called_once()
            worker.return_value.run.assert_not_called()
        (row,) = json.loads((self.args.directory / "attempts.json").read_text())
        self.assertEqual(row["observations"]["calls"][0]["tokens"], 16)
        self.assertIsNone(row["tokens"])

    def test_eight_distinct_slots_with_seeded_order_and_independent_grades(self):
        group = [
            self.codex,
            self.claude,
            self.pi,
            self.studio,
            self.local,
            dict(self.codex, effort="high"),
            dict(self.claude, workflow="self-check"),
            dict(self.local, model="local:1b"),
        ]
        self.args.code_review = dict(provider="pi", model="vendor/grade", guidelines=["Readable"])
        plan, prompt, checks = self.prepare(*group)
        self.assertEqual(plan["slots"], schedule(1, self.args.seed, ids="ABCDEFGH"))
        self.assertEqual(plan["conditions"]["accounting"], "claude-only-usd-cap-other-unpriced-v1")
        code = "function solve(x) { return x+1 }"
        reply = dict(
            result=code,
            is_error=False,
            total_cost_usd=0.1,
            modelUsage={"sonnet": {}},
            usage=dict(
                input_tokens=2, output_tokens=3, cache_creation_input_tokens=0, cache_read_input_tokens=0
            ),
        )
        grades = '{"ratings":[{"id":1,"score":4,"reason":"Good"}]}'
        with (
            patch("paarlauf.runner.Docker") as worker,
            patch("paarlauf.experiment.version", return_value="Claude"),
            patch("paarlauf.pi.version", return_value="pi 1"),
            patch("paarlauf.pi.invoke", return_value=(code, 4)),
            patch("paarlauf.codex.version", return_value="codex 1") as version,
            patch("paarlauf.codex.invoke", return_value=(code, 3)) as codex,
            patch("paarlauf.experiment.invoke", return_value=reply) as claude,
            patch(
                "paarlauf.local_models.models", return_value=["local:7b", "local:1b", "org/name"]
            ) as catalog,
            patch("paarlauf.local_models.invoke", return_value=(code, 2)) as local,
            patch("paarlauf.quality.request", return_value=grades) as grader,
        ):
            worker.return_value.verify.return_value = {"platform": "linux/arm64"}
            worker.return_value.run.return_value = 42
            report = experiment.dispatch(self.args, plan, prompt, checks, lambda: None)
            version.assert_called_once()
            self.assertCountEqual([c.args[0] for c in catalog.call_args_list], ["ollama", "lmstudio"])
            self.assertCountEqual(
                [c.args[3] for c in local.call_args_list], ["local:7b", "local:1b", "org/name"]
            )
            self.assertCountEqual([c.args[3] for c in codex.call_args_list], ["low", "high"])
            self.assertEqual([c.args[4] for c in claude.call_args_list], [2, 2])
            self.assertEqual(grader.call_count, 8)
        self.assertTrue(report["complete"])
        self.assertEqual([v["accepted"] for v in report["variants"]], [1] * 8)
        self.assertEqual(
            [v["work_usd"] for v in report["variants"]], [None, 0.1, None, None, None, None, 0.1, None]
        )
        rows = json.loads((self.args.directory / "attempts.json").read_text())
        self.assertEqual([r["slot_id"] for r in rows], [slot["id"] for slot in plan["slots"]])
        for row in rows:
            requested = group[experiment.CONTENDER_IDS.index(row["variant"]["id"])]
            self.assertEqual(row["observations"]["provider"], requested["cli"])
            self.assertEqual(row["observations"]["quality"]["status"], "done")
            self.assertTrue((self.args.directory / row["slot_id"] / "solution.js").is_file())

    def test_reserved_budget_stops_after_unpriced_work_or_overpriced_grading(self):
        from paarlauf.runner import Stopped

        self.args.total_usd = 6
        self.args.code_review = dict(provider="claude-code", model="sonnet", guidelines=["Readable"])
        selection = self.prepare(self.claude, dict(self.claude, effort="low"))
        with (
            patch("paarlauf.runner.Docker") as worker,
            patch("paarlauf.experiment.version", return_value="Claude"),
            patch("paarlauf.experiment.invoke", side_effect=Stopped("timeout")) as invoke,
        ):
            worker.return_value.verify.return_value = {"platform": "linux/arm64"}
            with self.assertRaises(ValueError):
                experiment.dispatch(self.args, *selection, lambda: None)
            self.assertEqual(invoke.call_count, 1)
        self.args.directory = self.args.directory.parent / "another"
        selection = self.prepare(self.claude, dict(self.claude, effort="low"))
        result = dict(
            result="function solve(x) { return x+1 }",
            is_error=False,
            total_cost_usd=0.1,
            modelUsage={"sonnet": {}},
            usage=dict(
                input_tokens=2, output_tokens=3, cache_creation_input_tokens=0, cache_read_input_tokens=0
            ),
        )
        with (
            patch("paarlauf.runner.Docker") as worker,
            patch("paarlauf.experiment.version", return_value="Claude"),
            patch("paarlauf.experiment.invoke", return_value=result),
            patch("paarlauf.claude.invoke", return_value=dict(result, total_cost_usd=1.5)) as grade,
        ):
            worker.return_value.verify.return_value = {"platform": "linux/arm64"}
            worker.return_value.run.return_value = 42
            with self.assertRaises(ValueError):
                experiment.dispatch(self.args, *selection, lambda: None)
            self.assertEqual(grade.call_count, 1)
            rows = json.loads((self.args.directory / "attempts.json").read_text())
            self.assertEqual(rows[0]["judge_cost_usd"], 1.5)
            self.assertEqual(rows[1]["observations"]["quality"]["status"], "cancelled")
