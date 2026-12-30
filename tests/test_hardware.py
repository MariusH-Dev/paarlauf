"""Synthetic host telemetry only. No platform, sensor or permission dependency."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from paarlauf import hardware


def value(result, field):
    return result["fields"][field]["value"]


class HardwareTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.live = SimpleNamespace(workspace=self.root)
        self.proc, self.power = self.root / "proc", self.root / "powercap"
        self.proc.mkdir()
        self.power.mkdir()
        self.enterContext(patch.object(hardware, "PROC", self.proc))
        self.enterContext(patch.object(hardware, "POWER", self.power))
        self.enterContext(patch("paarlauf.hardware.platform.machine", return_value="arm64"))
        self.enterContext(patch("paarlauf.hardware.platform.release", return_value="6.9.4-private"))
        self.enterContext(patch("paarlauf.hardware.platform.mac_ver", return_value=("15.6", (), "")))
        self.os = self.enterContext(patch("paarlauf.hardware.platform.system", return_value="Linux"))
        self.enterContext(patch("paarlauf.hardware.os.cpu_count", return_value=8))
        self.sleep = self.enterContext(patch("paarlauf.hardware.time.sleep"))
        self.cmd = self.enterContext(patch("paarlauf.hardware.command", return_value=None))

    def api(self, action, **data):
        return hardware.api(self.live, "POST", "/api/hardware/" + action, data)

    def test_profile_is_stable_and_omits_host_identity(self):
        (self.proc / "meminfo").write_text("MemTotal: 1048576 kB\nMemAvailable: 100 kB")
        (self.proc / "cpuinfo").write_text("model name : Synthetic CPU\nSerial : private\n")

        def command(*args, **kwargs):
            return {
                "node": "v24.11.0",
                "docker": "Docker version 29.0.4, build private",
                "nvidia-smi": "Test GPU, 2048\nOther, 4096",
            }[args[0]]

        self.cmd.side_effect = command
        result = self.api("profile")["profile"]
        self.assertEqual(value(result, "cpu"), "Synthetic CPU")
        self.assertEqual(value(result, "cores"), 8)
        self.assertEqual(value(result, "gpu"), "Test GPU")
        self.assertEqual(value(result, "ram_bytes"), 2**30)
        self.assertEqual(value(result, "vram_bytes"), 2**31)
        self.assertEqual(value(result, "docker"), "29.0.4")
        self.assertEqual(value(result, "node"), "24.11.0")
        self.assertNotIn("private", json.dumps(result))
        self.assertTrue(all(v["source"] for v in result["fields"].values()))
        self.assertEqual(hardware.cached_profile(self.root), result)
        self.assertEqual(hardware.profile()["fingerprint"], result["fingerprint"])
        (self.proc / "cpuinfo").write_text("model name : Another CPU")
        self.assertNotEqual(hardware.profile()["fingerprint"], result["fingerprint"])

    def test_mac_unified_memory_and_second_cpu_sample(self):
        self.os.return_value = "Darwin"

        def command(*args, **kwargs):
            return {
                "machdep.cpu.brand_string": "Apple M0",
                "hw.memsize": "17179869184",
                "-json": json.dumps(
                    {
                        "SPDisplaysDataType": [
                            dict(
                                sppci_model="Apple M0",
                                spdisplays_serial="private",
                                spdisplays_vram_shared="16 GB",
                            )
                        ]
                    }
                ),
                "1": "KB/t tps MB/s us sy id 1m 5m 15m\n0 0 0 1 4 95 0 0 0\n0 0 0 24 6 70 0 0 0",
                "/usr/bin/vm_stat": "Statistics: (page size of 16384 bytes)\nPages active: 10.\n"
                "Pages wired down: 2.\nPages occupied by compressor: 3.\n",
            }.get(args[-1])

        self.cmd.side_effect = command
        profile = hardware.profile()
        self.assertEqual(value(profile, "cpu"), "Apple M0")
        self.assertEqual(value(profile, "ram_bytes"), 2**34)
        self.assertTrue(value(profile, "unified"))
        self.assertIsNone(value(profile, "vram_bytes"))
        self.assertNotIn("private", json.dumps(profile))
        sample = self.api("monitor", seconds=1)
        self.assertEqual(value(sample, "cpu_pct"), 30)
        self.assertEqual(value(sample, "ram_used_bytes"), 15 * 16384)
        for key in ("gpu_pct", "energy_j", "cost_eur"):
            self.assertIsNone(value(sample, key))

    def test_linux_cpu_gpu_and_package_energy_tariff(self):
        (self.proc / "stat").write_text("cpu  10 0 10 80 0 0 0 0 10 0")
        (self.proc / "meminfo").write_text("MemTotal: 4096 kB\nMemAvailable: 512 kB")
        package = self.power / "intel-rapl:0"
        package.mkdir()
        (package / "name").write_text("package-0")
        (package / "energy_uj").write_text("80000000")
        (package / "max_energy_range_uj").write_text("100000000")
        core = self.power / "intel-rapl:0:1"
        core.mkdir()
        (core / "name").write_text("core")
        (core / "energy_uj").write_text("3")

        def advance(_):
            (self.proc / "stat").write_text("cpu  20 0 20 150 10 0 0 0 20 0")
            (package / "energy_uj").write_text("16000000")
            (core / "energy_uj").write_text("400000")

        self.sleep.side_effect = advance
        self.cmd.return_value = "85, 1000"
        self.api("settings", eur_kwh=0.25)
        sample = self.api("monitor", seconds=1)
        self.assertEqual(value(sample, "cpu_pct"), 20)
        self.assertEqual(value(sample, "gpu_pct"), 85)
        self.assertEqual(value(sample, "ram_used_bytes"), 3584 * 1024)
        self.assertEqual(value(sample, "vram_used_bytes"), 1000 * 1024**2)
        self.assertEqual(value(sample, "energy_j"), 36)
        self.assertAlmostEqual(value(sample, "cost_eur"), 0.0000025)
        self.api("settings", eur_kwh=None)
        self.assertIsNone(value(self.api("monitor", seconds=1), "cost_eur"))

    def test_missing_values_are_not_zero(self):
        self.cmd.return_value = "[N/A], [Not Supported]"
        (self.proc / "stat").write_text("cpu 1 2 3")
        (self.proc / "meminfo").write_text("MemTotal: 1024 kB")
        self.api("settings", eur_kwh=0)
        sample = self.api("monitor", seconds=1)
        self.assertTrue(all(row["value"] is None and row["source"] for row in sample["fields"].values()))
        self.assertIsNone(value(hardware.profile(), "node"))

    def test_inputs_and_cached_profiles_fail_closed(self):
        self.assertIsNone(hardware.cached_profile(self.root))
        for seconds in (11, True, 0, 1.5):
            self.assertRaises(ValueError, self.api, "monitor", seconds=seconds)
        for rate in (-1, True, float("nan"), "0"):
            self.assertRaises(ValueError, self.api, "settings", eur_kwh=rate)
        self.assertRaises(ValueError, self.api, "settings", eur_kwh=0.1, path="../escape")
        profile = self.api("profile")["profile"]
        path = self.root / "hardware" / "profile.json"
        profile["fields"]["cpu"]["value"] = "changed"
        path.write_text(json.dumps(profile))
        self.assertIsNone(hardware.cached_profile(self.root))
        path.unlink()
        path.symlink_to(self.root / "secret")
        self.assertIsNone(hardware.cached_profile(self.root))
        self.assertRaises(ValueError, self.api, "profile")
        self.assertFalse((self.root / "secret").exists())

    def test_only_the_cached_fingerprint_binds_new_dashboard_plans(self):
        from paarlauf.ui_live import Live

        live = Live(self.root, [], True)
        task = live.library()["builtins"][3]["settings"]

        def environment():
            _, plan, _, _ = live.prepare(task)
            return plan["conditions"]["environment"]

        original = environment()
        self.assertNotIn("host-", original)
        (self.proc / "cpuinfo").write_text("model name : Synthetic CPU")
        first = self.api("profile")["profile"]
        self.assertEqual(environment(), original + " host-" + first["fingerprint"])
        self.api("settings", eur_kwh=0.1)
        self.assertEqual(environment(), original + " host-" + first["fingerprint"])
        (self.proc / "cpuinfo").write_text("model name : Other CPU")
        self.api("profile")
        self.assertNotEqual(environment(), original + " host-" + first["fingerprint"])

    def test_sensor_changes_and_missing_wrap_ranges_cannot_prove_energy(self):
        baseline = {"package-0": (1234, None)}
        self.assertIsNone(hardware.joules(baseline, {"package-0": (1233, None)}))
        self.assertIsNone(hardware.joules(baseline, {"package-1": (1255, None)}))
        self.assertIsNone(hardware.joules(baseline, {"package-0": (1255, 4000)}))
        self.assertEqual(hardware.joules(baseline, baseline), 0)
