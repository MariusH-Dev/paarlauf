"""Synthetic fixtures. Only a disposable Linux worker may run submitted programs."""

import os
import tempfile
import unittest
from unittest.mock import Mock

from paarlauf import program_worker as worker
from paarlauf import runner

LIMITS = dict(cpus=1, memory_mib=192, seconds=2)


class ProgramWorker(unittest.TestCase):
    def test_isolation_and_per_task_limits(self):
        args = runner.create_args("job", "program", 30, dict(LIMITS, cpus=2, memory_mib=256))
        for flag in (
            "--cpus=2",
            "--memory=256m",
            "--memory-swap=256m",
            "--network=none",
            "--user=65534:65534",
            "--pids-limit=32",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pull=never",
            runner.IMAGE,
        ):
            self.assertIn(flag, args)
        self.assertFalse({"--mount", "--volume", "-v", "--privileged", "--env"} & set(args))
        with self.assertRaises(ValueError):
            runner.create_args("job", "native", 30, LIMITS)

    def test_invalid_inputs_are_rejected_before_dispatch(self):
        docker = Mock()
        for change in (
            dict(seconds=0),
            dict(seconds=True),
            dict(memory_mib=1024),
            dict(cpus=3),
            dict(cpus=1.0),
            dict(image="other"),
        ):
            with self.assertRaises(ValueError):
                worker.run(docker, lambda: None, "js", "a", "", LIMITS | change)
        for args in (
            ("bad", "text", ""),
            ("python", "", ""),
            ("c", "a" * 16385, ""),
            ("js", "x", "é" * 1025),
            ("cpp", "x", None),
        ):
            with self.assertRaises(ValueError):
                worker.run(docker, lambda: None, *args, LIMITS)
        docker.run.assert_not_called()

    def test_only_one_input_in_payload_and_strict_result(self):
        docker = Mock()
        docker.run.return_value = b"ok 1234 12 4900 0 0\nanswer\n"
        row = worker.run(docker, lambda: None, "python", "print('answer')", "one", LIMITS)
        self.assertEqual(
            row, dict(status="ok", stdout="answer\n", wall_ns=1234, cpu_us=12, rss_kib=4900, build_ns=0)
        )
        data = docker.run.call_args.args[2]
        self.assertEqual(set(data), {"language", "source", "stdin", "limits"})
        for raw in (
            b"ok 1 1 1 0 0",
            b"no\n",
            b"build\nanything",
            b"ok -1 1 1 0 0\n",
            b"ok 1 1 1 0 0\n" + b"x" * 2049,
            b"ok 1 1 1 0 10\n",
        ):
            docker.run.return_value = raw
            with self.assertRaises(ValueError):
                worker.run(docker, lambda: None, "python", "pass", "", LIMITS)
        docker.run.return_value = b"ok 5 0 0 0 0\n"
        tiny = worker.run(docker, lambda: None, "python", "pass", "", LIMITS)
        self.assertNotIn("rss_kib", tiny)
        docker.run.return_value = b"ok 5 1 123 0 0\n\xff"
        self.assertEqual(worker.run(docker, lambda: None, "python", "pass", "", LIMITS)["status"], "output")

    @unittest.skipUnless(os.environ.get("PAARLAUF_DOCKER") == "1", "opt-in Docker checks")
    def test_real_languages_and_negative_controls(self):
        with tempfile.TemporaryDirectory() as config:
            docker = runner.Docker(config)
            docker.verify()
            worker.verify(docker, lambda: None, list(worker.LANGUAGES), LIMITS)
            echoed = "é" * 1024
            native = worker.run(docker, lambda: None, "c", worker.PROBES["c"], echoed, LIMITS)
            self.assertEqual(native["stdout"], echoed)
            self.assertGreater(native["binary_bytes"], 0)
            self.assertGreater(native["build_ns"], 0)
            for language, code, status in (
                ("python", "print(input().upper())", "ok"),
                ("c", "broken source", "build"),
                ("cpp", "int main(){return 1;}", "runtime"),
                ("js", "process.stdout.write('a'.repeat(2049))", "output"),
                ("python", "import time; time.sleep(10)", "timeout"),
            ):
                with self.subTest(language=language):
                    result = worker.run(
                        docker,
                        lambda: None,
                        language,
                        code,
                        "test\n",
                        dict(cpus=2, memory_mib=256, seconds=1),
                    )
                    self.assertEqual(result["status"], status)
                    if status == "ok":
                        self.assertEqual(result["stdout"], "TEST\n")
                        self.assertGreater(result["rss_kib"], 0)
                        self.assertGreater(result["cpu_us"], 0)
