import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from paarlauf import experiment, native, ram, runner
from paarlauf.ui import snapshot
from paarlauf.ui_live import Live


class RamDemo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.live = Live(Path(tmp.name), [], True)
        self.entries = [
            e["settings"] for e in self.live.library()["builtins"] if "ram_kib" in e["settings"]
        ]

    def test_sizes_and_contract(self):
        self.assertEqual([x["ram_kib"] for x in self.entries], [4, 16, 64])
        hashes = set()
        for data in self.entries:
            _, plan, _, checks = self.live.prepare(data)
            self.assertEqual(plan["suite"], "ram-native-v1")
            self.assertEqual(data["renderer"], native.SUITE)
            self.assertEqual(checks[0], "object-size")
            hashes.add(plan["conditions"]["prompt"])
        self.assertEqual(len(hashes), 3)
        for override in (dict(ram_kib=2), dict(checks="[]"), dict(a="test-review", b="test-review")):
            with self.assertRaises(ValueError):
                self.live.prepare(dict(self.entries[0], **override))

    def test_language_selection_is_bounded_and_reproducible(self):
        data = self.entries[0]
        instructions = native.instructions(data["ram_kib"])
        self.assertIn("Independently choose C17, C++17 or GNU assembly", instructions)
        for override in (dict(renderer="node"), dict(renderer=None), dict(technology="gcc -v")):
            with self.assertRaises(ValueError):
                self.live.prepare(dict(data, **override))
        cmd = runner.create_args("job", "native", 30)
        for flag in ("--network=none", "--read-only", "--cap-drop=ALL", "--user=65534:65534"):
            self.assertIn(flag, cmd)
        self.assertIn("/usr/bin/python3", cmd)
        self.assertNotIn("/usr/local/bin/node", cmd)

    def test_assembly_uses_worker_target_and_fixed_driver(self):
        for platform, target in (("linux/amd64", "x86-64"), ("linux/arm64", "AArch64")):
            self.assertIn(target, native.target(platform))
        with self.assertRaises(ValueError):
            native.target("linux/unknown")
        docker = Mock()
        docker.run.return_value = self.envelope(status="oversize", bytes=4097)
        obs = {"limit": 4096}
        native.render(docker, "// language: asm\r\n.text", obs, 0, lambda: None)
        self.assertEqual(obs["language"], "asm")
        self.assertEqual(obs["status"], "oversize")
        self.assertEqual(docker.run.call_args.args[2], dict(language="asm", source=".text\n", limit=4096))
        docker.run.reset_mock()
        native.render(docker, "// language: asm -v\n.text", obs, 0, lambda: None)
        docker.run.assert_not_called()

    def test_capture_is_data_only_and_bounded(self):
        with self.assertRaises(ValueError):
            ram.metrics(b"short")
        self.assertEqual(ram.metrics(bytes(ram.SIZE)), (False, False))
        video = (bytes(ram.FRAME) + b"\x30" * ram.FRAME) * (ram.FRAMES // 2)
        audio = b"\x00\x01\x00\xff" * (ram.SAMPLES // 2)
        self.assertEqual(ram.metrics(video + audio), (True, True))
        self.assertEqual(ram.metrics(video + bytes(len(audio))), (True, False))
        self.assertEqual(ram.metrics(bytes(len(video)) + audio), (False, True))

    @staticmethod
    def envelope(**data):
        return json.dumps(dict(build_ns=5000, **data)).encode().ljust(native.HEADER)

    def test_unknown_language_and_invalid_results(self):
        docker = Mock()
        obs = {"limit": 4096}
        native.render(docker, "// language: python", obs, 0, lambda: None)
        self.assertEqual(obs["status"], "language")
        docker.run.assert_not_called()
        for result in (
            b"bad",
            self.envelope(status="ok", bytes=4097, render_ns=5),
            self.envelope(status="runtime", bytes=100) + b"oops",
            self.envelope(status="ok", bytes=100, samples_ns=[999, True, 12]),
            self.envelope(status="ok", bytes=100, samples_ns=[21]),
        ):
            docker.run.return_value = result
            with self.assertRaises(ValueError):
                native.render(docker, "// language: c", {"limit": 4096}, 0, lambda: None)
        for status in ("build", "runtime"):
            docker.run.return_value = self.envelope(status=status, bytes=1200)
            self.assertIsNone(native.render(docker, "// language: c", obs, 0, lambda: None))
            self.assertEqual(obs["status"], status)

    def test_native_executable_size_cpu_and_peak_resident_memory(self):
        docker = Mock()
        readings = dict(
            status="ok",
            bytes=1440,
            binary_bytes=71000,
            samples_ns=[90000, 11000, 20000],
            cpu_us=[32, 11, 19],
            rss_kib=[1980, 2048, 2016],
        )
        docker.run.return_value = self.envelope(**readings)
        obs = {"limit": 4096}
        native.render(docker, "// language: c", obs, 0, lambda: None)
        self.assertEqual(obs["binary_bytes"], 71000)
        self.assertEqual(obs["cpu_us"], 19)
        self.assertEqual(obs["cpu_samples_us"], readings["cpu_us"])
        self.assertEqual(obs["peak_rss_kib"], 2048)
        self.assertEqual(obs["rss_samples_kib"], readings["rss_kib"])
        docker.run.return_value = self.envelope(**(readings | dict(rss_kib=[1980, 0, 2016])))
        missing = {"limit": 4096}
        native.render(docker, "// language: c", missing, 0, lambda: None)
        self.assertNotIn("peak_rss_kib", missing)
        for bad in (dict(cpu_us=[1, 2]), dict(rss_kib=[-1, 2, 3]), dict(binary_bytes=True)):
            docker.run.return_value = self.envelope(**(readings | bad))
            with self.assertRaises(ValueError):
                native.render(docker, "// language: c", {"limit": 4096}, 0, lambda: None)

    def test_native_selection_with_one_or_two_agents_and_legacy_templates(self):
        pair = dict(self.entries[0])
        del pair["codex_model"], pair["codex_effort"]
        pair["b"] = "self-check"
        self.assertEqual(self.live.prepare(pair)[1]["factor"], "workflow")
        legacy = dict(self.entries[0], checks=json.dumps(ram.CHECKS), source=ram.STARTER)
        del legacy["renderer"]
        self.assertEqual(self.live.prepare(legacy)[1]["suite"], ram.SUITE)

    def test_toolchain_preflight_blocks_both_providers(self):
        preview = self.live.preview(self.entries[0])
        _, args, plan, prompt, checks = self.live.pending[preview["id"]]
        with (
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.invoke") as claude,
            patch("paarlauf.codex.invoke") as codex,
        ):
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}
            docker.return_value.run.return_value = b"unsupported"
            with self.assertRaisesRegex(ValueError, "toolchain"):
                experiment.dispatch(args, plan, prompt, checks, lambda: None)
            claude.assert_not_called()
            codex.assert_not_called()
            self.assertFalse(args.directory.exists())

    def test_ram_source_stays_private_and_finder_is_scoped_to_the_slot(self):
        preview = self.live.preview(self.entries[0])
        key = preview["id"]
        _, args, plan, prompt, checks = self.live.pending[key]
        source = "// language: asm\n.text /* private */"
        response = dict(
            result=source,
            is_error=False,
            total_cost_usd=0.1,
            modelUsage={"sonnet": {}},
            usage=dict(
                input_tokens=2, output_tokens=3, cache_creation_input_tokens=0, cache_read_input_tokens=0
            ),
        )
        with (
            patch("paarlauf.runner.Docker") as docker,
            patch("paarlauf.experiment.version", return_value="Claude"),
            patch("paarlauf.codex.version", return_value="Codex"),
            patch("paarlauf.experiment.invoke", return_value=response) as claude,
            patch("paarlauf.codex.invoke", return_value=("// language: cpp\n" + "x" * 4097, 42)) as codex,
        ):
            docker.return_value.verify.return_value = {"platform": "linux/arm64"}

            def worker(job, program, data, *args):
                self.assertEqual(program, "native")
                if data.get("probe"):
                    return b"ready\n"
                if data["language"] == "cpp":
                    return self.envelope(status="oversize", bytes=4097)
                return self.envelope(
                    status="ok",
                    bytes=4096,
                    binary_bytes=16384,
                    cpu_us=[32, 11, 19],
                    rss_kib=[1980, 2048, 2016],
                    samples_ns=[90000, 11000, 20000],
                ) + bytes(ram.SIZE)

            docker.return_value.run.side_effect = worker
            report = experiment.dispatch(args, plan, prompt, checks, lambda: None)
            for agent in (claude, codex):
                self.assertIn("AArch64", agent.call_args.args[0]["worker_target"])
                self.assertIn("// language: asm", agent.call_args.args[0]["instructions"])
            self.assertEqual(docker.return_value.run.call_count, 3)
            self.assertEqual([v["accepted"] for v in report["variants"]], [0, 0])
        attempts = json.loads((args.directory / "attempts.json").read_text())
        results = {r["slot_id"]: r["evaluation"]["ram"] for r in snapshot(plan, attempts)["attempts"]}
        self.assertEqual(results["A1"]["language"], "asm")
        self.assertEqual(results["A1"]["render_ns"], 20000)
        self.assertEqual(results["A1"]["min_ns"], 11000)
        self.assertEqual(results["A1"]["max_ns"], 90000)
        self.assertEqual(results["A1"]["binary_bytes"], 16384)
        self.assertEqual(results["A1"]["cpu_us"], 19)
        self.assertEqual(results["A1"]["peak_rss_kib"], 2048)
        self.assertNotIn("cpu_samples_us", results["A1"])
        self.assertNotIn("peak_rss_kib", results["B1"])
        self.assertEqual(results["B1"]["failure"], "oversize")
        self.assertNotIn("render_ns", results["B1"])
        saved = args.directory / "A1" / "solution.s"
        self.assertEqual(saved.read_text(), source)
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertEqual(
            (args.directory / "B1" / "solution.cpp").read_text(), "// language: cpp\n" + "x" * 4097
        )
        self.assertNotIn("private", json.dumps(snapshot(plan, attempts)))
        for path in args.directory.rglob("*"):
            if path.is_file() and path.suffix != ".bin" and path != saved:
                self.assertNotIn("private", path.read_text())
        from paarlauf import artifacts
        from paarlauf.ui import owned

        data = dict(id=key, slot="A1", study=0)
        with patch.object(artifacts.sys, "platform", "linux"):
            item = owned(args.directory)
            self.assertFalse(item["finder"])
            self.assertCountEqual(item["sourceSlots"], ["A1", "B1"])
            self.assertEqual(
                artifacts.source(self.live.workspace, [args.directory], data | dict(study=1)),
                {"name": "solution.s", "text": source},
            )
            self.assertEqual(
                artifacts.source(self.live.workspace, [], data | dict(slot="B1"))["name"], "solution.cpp"
            )
            with self.assertRaises(ValueError):
                artifacts.reveal(self.live.workspace, [], data)
        with patch.object(artifacts, "MAX_SOURCE", 8), self.assertRaises(ValueError):
            artifacts.source(self.live.workspace, [], data)
        with (
            patch.object(artifacts.sys, "platform", "darwin"),
            patch.object(artifacts.subprocess, "run") as show,
        ):
            self.assertEqual(owned(args.directory)["artifacts"]["A1"], "solution.s")
            artifacts.reveal(self.live.workspace, [], data)
            self.assertEqual(show.call_args.args[0], ["/usr/bin/open", "-R", str(saved)])
            show.reset_mock()
            for change in (
                dict(id="../test"),
                dict(slot="../A1"),
                dict(slot="C1"),
                dict(study=-1),
                dict(study=True),
                dict(study=1),
                dict(path="/tmp"),
                dict(id="0" * 32, study=1),
            ):
                with self.assertRaises((ValueError, OSError)):
                    artifacts.reveal(
                        self.live.workspace, [args.directory] if "id" in change else [], data | change
                    )
            show.assert_not_called()
            saved.unlink()
            self.assertEqual(owned(args.directory)["artifacts"]["A1"], "capture.bin")
            self.assertNotIn("A1", owned(args.directory)["sourceSlots"])
            with self.assertRaises(ValueError):
                artifacts.source(self.live.workspace, [], data)
            artifacts.reveal(self.live.workspace, [args.directory], data | dict(study=1))
            self.assertEqual(show.call_args.args[0][-1], str(saved.parent / "capture.bin"))
            saved.symlink_to(args.directory / "plan.json")
            self.assertEqual(owned(args.directory)["artifacts"]["A1"], "capture.bin")
            with self.assertRaises(ValueError):
                artifacts.source(self.live.workspace, [], data)
            saved.parent.rename(args.directory / "moved")
            saved.parent.symlink_to(args.directory / "moved")
            with self.assertRaises(ValueError):
                artifacts.reveal(self.live.workspace, [], data)
            saved.parent.unlink()
            (args.directory / "moved").rename(saved.parent)
        self.assertEqual(len(self.live.capture(dict(id=key, slot="A1"))), ram.SIZE)
        for slot in ("B1", "../A1", "unknown"):
            with self.assertRaises((ValueError, OSError)):
                self.live.capture(dict(id=key, slot=slot))
        (args.directory / "A1" / "capture.bin").write_bytes(b"altered")
        with self.assertRaises(ValueError):
            self.live.capture(dict(id=key, slot="A1"))

    def test_sources_survive_build_failure_and_invalid_language(self):
        docker = Mock()
        docker.run.return_value = self.envelope(status="build")
        for name, source in [
            ("solution.c", "// language: c\ninvalid"),
            ("solution.txt", "// language: ../x"),
            ("solution.js", "x" * 4097),
        ]:
            folder = self.live.workspace / name
            folder.mkdir()
            ram.evaluate(docker, folder, source, 4, lambda: None, {}, compiled=name != "solution.js")
            self.assertEqual((folder / name).read_text(), source)
        docker.run.assert_called_once()
