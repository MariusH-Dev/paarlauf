from unittest.mock import patch

from test_exchange import CLI


class Isolation(CLI):
    def test_denies_missing_isolation(self):
        with patch("shutil.which", return_value=None):
            self.assertIn("Docker", self.cli("doctor", error=True))

    def test_security_limits_and_no_host_mounts(self):
        from paarlauf.runner import IMAGE, create_args

        cmd = create_args("test", "probe", 5)
        for flag in (
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--pids-limit=32",
            "--memory=192m",
            "--memory-swap=192m",
            "--user=65534:65534",
            "--security-opt=no-new-privileges",
            "--cpus=1",
            "--pull=never",
        ):
            self.assertIn(flag, cmd)
        self.assertIn(IMAGE, cmd)
        self.assertFalse({"--mount", "--volume", "-v", "--privileged", "--env"} & set(cmd))
        with self.assertRaises(ValueError):
            create_args("test", "bad", 10)
        with self.assertRaises(ValueError):
            create_args("test", "probe", 0)

    def test_judge_keeps_expected_answers_outside_worker_and_caches_verdict(self):
        import json

        with patch("paarlauf.judge.Docker") as docker:
            worker = docker.return_value
            worker.verify.return_value = {"platform": "linux/arm64"}
            worker.run.side_effect = [False, False]
            args = [
                "judge",
                self.root / "trial",
                "--control",
                "examples/control.json",
                "--solution",
                "examples/eligible.js",
                "--checks",
                "examples/checks.json",
            ]
            result = self.cli(*args)
            self.assertEqual(result["defects"], 1)
            self.assertFalse(result["accepted"])
            for call in worker.run.call_args_list:
                self.assertEqual(set(call.args[2]), {"source", "value"})
            self.assertEqual(result, self.cli(*args))
            self.assertEqual(worker.run.call_count, 2)
            altered = self.save([{"input": 1, "expected": True}])
            self.cli(*args[:-1], altered, error=True)
            self.assertNotIn("source", json.dumps(result))
