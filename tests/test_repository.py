import json
import os
import subprocess
import unittest
from unittest.mock import patch

from test_exchange import CLI

# Anonymized synthetic fixture: a two-module price calculator. The base commit has an
# off-by-one discount boundary. A later commit and an uncommitted edit must not leak
# into the pinned snapshot.
RATES = "module.exports = { rate: 0.1, threshold: 100 }\n"
PRICE = """const { rate, threshold } = require('./rates')
exports.total = (amount) => amount > threshold ? amount * (1 - rate) : amount
"""
FIXED = PRICE.replace("amount > threshold", "amount >= threshold")
CHECKS = [
    {"module": "src/price.js", "export": "total", "args": [50], "expected": 50},
    {"module": "src/price.js", "export": "total", "args": [100], "expected": 90},
    {"module": "src/price.js", "export": "total", "args": [200], "expected": 180},
]
ENV = {
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_AUTHOR_NAME": "fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_NAME": "fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
}


class Fixture(CLI):
    """Temporary Git repository with a pinned base, a later commit and a dirty file."""

    def setUp(self):
        super().setUp()
        self.repo = self.root / "repo"
        (self.repo / "src").mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        (self.repo / "src" / "rates.js").write_text(RATES)
        (self.repo / "src" / "price.js").write_text(PRICE)
        self.git("add", "src")
        self.git("commit", "-q", "-m", "base")
        self.base = self.git("rev-parse", "HEAD").strip()
        (self.repo / "src" / "rates.js").write_text(RATES.replace("0.1", "0.5"))
        self.git("commit", "-q", "-am", "later")
        (self.repo / "src" / "price.js").write_text("uncommitted\n")
        self.task = {
            "schema_version": 1,
            "task_id": "price-boundary",
            "base": self.base,
            "files": ["src/price.js", "src/rates.js"],
        }
        self.candidates = {
            "schema_version": 1,
            "variants": [{"id": "A", "files": {}}, {"id": "B", "files": {"src/price.js": FIXED}}],
        }
        self.control = self.save(
            {
                "authorized": True,
                "foreground": False,
                "low_battery": False,
                "locked": False,
                "cancel": False,
                "wall_s": 600,
            },
            "control.json",
        )

    def git(self, *args):
        return subprocess.run(
            ["git", "-C", str(self.repo), *args],
            env={**os.environ, **ENV},
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    def args(self, task=None, candidates=None, checks=None):
        return [
            "repo-replay",
            self.root / "out",
            "--control",
            self.control,
            "--repo",
            self.repo,
            "--task",
            self.save(task or self.task, "task.json"),
            "--candidates",
            self.save(candidates or self.candidates, "candidates.json"),
            "--checks",
            self.save(checks or CHECKS, "checks.json"),
        ]

    def mocked(self, outputs):
        worker = patch("paarlauf.repository.Worker").start()
        self.addCleanup(patch.stopall)
        worker.return_value.verify.return_value = {"platform": "linux/arm64"}
        worker.return_value.run_modules.side_effect = outputs
        return worker.return_value


class RepositoryReplay(Fixture):
    def test_pinned_snapshot_hidden_checks_and_unchanged_repository(self):
        status = self.git("status", "--porcelain")
        worker = self.mocked(
            [
                [{"value": 50}, {"value": 100}, {"value": 180}],
                [{"value": 50}, {"value": 90}, {"value": 180}],
            ]
        )
        result = self.cli(*self.args())
        self.assertEqual(
            [(v["id"], v["defects"], v["accepted"]) for v in result["variants"]],
            [("A", 1, False), ("B", 0, True)],
        )
        self.assertEqual(result["variants"][1]["files_changed"], ["src/price.js"])
        self.assertTrue(result["repo_unchanged"])
        self.assertEqual(status, self.git("status", "--porcelain"))
        sent = [call.args[1] for call in worker.run_modules.call_args_list]
        self.assertEqual(sent[0]["files"], {"src/price.js": PRICE, "src/rates.js": RATES})
        self.assertEqual(sent[1]["files"]["src/price.js"], FIXED)
        for payload in sent:
            self.assertNotIn("expected", json.dumps(payload["calls"]))
        # Cached verdict: no second worker run, and changed hidden checks are refused.
        self.assertEqual(result, self.cli(*self.args()))
        self.assertEqual(worker.run_modules.call_count, 2)
        self.cli(*self.args(checks=CHECKS[:2]), error=True)

    def test_errors_and_missing_exports_count_as_defects(self):
        self.mocked(
            [
                [{"error": "throw"}, {"error": "export"}, {"value": 180}],
                [{"value": 50}, {"value": 90.0}, {"value": 180}],
            ]
        )
        # 90.0 equals 90 in JSON, but a boolean never equals a number.
        result = self.cli(*self.args())
        self.assertEqual([v["defects"] for v in result["variants"]], [2, 0])

    def test_rejects_paths_outside_the_task_and_unsafe_trees(self):
        self.mocked([])
        bad_candidates = {
            "schema_version": 1,
            "variants": [{"id": "A", "files": {}}, {"id": "B", "files": {"src/other.js": "x"}}],
        }
        self.assertIn("variant file path", self.cli(*self.args(candidates=bad_candidates), error=True))
        # Unhashable or non-string entries fail validation instead of crashing in set().
        for files in ([["src/price.js"]], [{"a": 1}], ["src/price.js", "src/price.js"]):
            self.cli(*self.args(task={**self.task, "files": files}), error=True)
        for path in ("../secret.js", "/etc/passwd.js", "src/../x.js", "src/price.ts"):
            task = {**self.task, "files": [path]}
            self.assertIn("task file path", self.cli(*self.args(task=task), error=True))
        os.symlink("price.js", self.repo / "src" / "link.js")
        self.git("add", "src/link.js")
        self.git("commit", "-q", "-m", "link")
        task = {**self.task, "base": self.git("rev-parse", "HEAD").strip(), "files": ["src/link.js"]}
        checks = [{**CHECKS[0], "module": "src/link.js"}]
        empty = {"schema_version": 1, "variants": [{"id": "A", "files": {}}, {"id": "B", "files": {}}]}
        self.assertIn("regular file", self.cli(*self.args(task, empty, checks), error=True))
        for base in ("HEAD", "0" * 40, self.base[:12]):
            self.cli(*self.args(task={**self.task, "base": base}), error=True)

    def test_interrupted_variant_is_recorded_as_failed_and_not_rerun(self):
        worker = self.mocked([[{"value": 50}, {"value": 100}, {"value": 180}], KeyboardInterrupt()])
        with self.assertRaises(KeyboardInterrupt):
            self.cli(*self.args())
        worker.run_modules.side_effect = [[{"value": 50}, {"value": 90}, {"value": 180}]]
        result = self.cli(*self.args())
        b = result["variants"][1]
        self.assertEqual((b["status"], b.get("interrupted")), ("failed", True))
        worker.clean.assert_any_call(b["attempt_id"])
        self.assertEqual(worker.run_modules.call_count, 2)

    def test_cancel_stops_before_the_next_variant(self):
        def cancel_after_first(*_):
            self.save(
                {
                    "authorized": True,
                    "foreground": False,
                    "low_battery": False,
                    "locked": False,
                    "cancel": True,
                    "wall_s": 600,
                },
                "control.json",
            )
            return [{"value": 50}, {"value": 90}, {"value": 180}]

        worker = self.mocked(cancel_after_first)
        self.assertIn("cancelled", self.cli(*self.args(), error=True))
        self.assertEqual(worker.run_modules.call_count, 1)
        saved = json.loads((self.root / "out" / "repository.json").read_text())
        self.assertEqual([v["status"] for v in saved["variants"]], ["cancelled"])

    def test_git_runs_without_transport_replacements_or_user_config(self):
        from paarlauf.repository import Repository

        with patch("paarlauf.repository.subprocess.run", wraps=subprocess.run) as run:
            Repository(self.repo).commit(self.base)
        for call in run.call_args_list:
            cmd, env = call.args[0], call.kwargs["env"]
            self.assertIn("--no-replace-objects", cmd)
            self.assertEqual((env["GIT_ALLOW_PROTOCOL"], env["GIT_NO_LAZY_FETCH"]), ("", "1"))
            self.assertEqual(env["GIT_CONFIG_GLOBAL"], os.devnull)
            self.assertNotIn("HOME", env)

    def test_worker_keeps_hardened_flags_and_swaps_only_the_program(self):
        from paarlauf.repository import worker_args
        from paarlauf.runner import create_args

        ours, theirs = worker_args("job", 5), create_args("job", "runtime", 5)
        self.assertEqual(ours[:-1], theirs[:-1])
        self.assertIn("input.calls", ours[-1])

    @unittest.skipUnless(os.environ.get("PAARLAUF_DOCKER") == "1", "needs local Docker")
    def test_live_docker_worker(self):
        result = self.cli(*self.args())
        self.assertEqual([v["defects"] for v in result["variants"]], [1, 0])
        self.assertTrue(result["repo_unchanged"])


if __name__ == "__main__":
    unittest.main()
