from test_exchange import CLI


class AV(CLI):
    def setUp(self):
        super().setUp()
        self.plan["suite"] = "cpu-av-mac-v1"
        self.plan["task_class"] = "audiovisual"
        self.rows = self.rows[:1]
        self.av = self.rows[0]["observations"] = {
            "host": {
                "os": "macOS",
                "arch": "arm64",
                "gpu": "integrated",
                "environment": self.plan["conditions"]["environment"],
                "exclusive": True,
            },
            "artifacts": [
                {
                    "class": "cpu",
                    "bytes": 42,
                    "built": True,
                    "status": "completed",
                    "duration_s": 60,
                    "movement": True,
                    "audible": True,
                    "standalone": True,
                    "cpu_only": True,
                    "frames": 1800,
                    "sample_pairs": 2880000,
                    "init_ms": 3,
                    "peak_bytes": 1000,
                    "cpu_s": 7,
                    "median_ms": 4,
                    "p95_ms": 9,
                    "missed": 0,
                    "underruns": 0,
                    "clipped": 0,
                    "drift_ms": 0,
                    "timed_live": True,
                }
            ],
            "reviews": [],
            "recordings": [],
        }
        self.art = self.av["artifacts"][0]

    def inspect(self):
        result = self.cli("av", self.save(self.plan, "plan"), self.save(self.rows))
        return result["assessments"][0]

    def test_cpu_technical_evidence_separate_from_human_scores(self):
        self.assertEqual(self.inspect()["technical"], "passed")
        self.av["reviews"] = [
            {"reviewer": str(i), "movement": i, "music": 4, "sync": 3, "coherence": 5} for i in (1, 5)
        ]
        self.art.update(frames=1799, audible=False, sample_pairs=8)
        self.av["host"]["arch"] = "amd64"
        result = self.inspect()
        self.assertEqual(result["disagreements"], ["movement"])
        self.assertEqual(result["technical"], "failed")
        for issue in ("cpu.frames", "cpu.audible", "cpu.sample_pairs", "host"):
            self.assertIn(issue, result["failed"])
        self.cli(
            "report",
            self.save(self.plan, "plan"),
            self.save(self.rows),
            "--report-id",
            "forged-pass",
            error=True,
        )

    def test_unknown_cpu_enforcement_and_timeout(self):
        self.art["cpu_only"] = None
        self.assertEqual(self.inspect()["technical"], "unknown")
        self.art["status"] = "timeout"
        self.assertIn("cpu.timeout", self.inspect()["failed"])

    def test_morph_sizes_missing_class_and_adaptation(self):
        self.plan["suite"] = "morphdemo-v1.1"
        self.av["host"].update(os="NixOS", arch="x86_64", gpu="RTX 5090")
        self.av["artifacts"] = [
            {
                "class": str(n),
                "bytes": n,
                "built": True,
                "status": "completed",
                "standalone": True,
                "duration_s": 55,
                "movement": True,
                "audible": True,
                "auto_exit": True,
                "escape": True,
                "realtime": True,
                "spec_passed": True,
            }
            for n in (65536, 16384, 4096)
        ]
        self.assertEqual(self.inspect()["technical"], "passed")
        self.assertTrue(self.inspect()["adaptation"])
        self.av["artifacts"].pop()
        self.av["artifacts"][0].update(bytes=65535, duration_s=71)
        self.assertEqual(set(self.inspect()["failed"]), {"4096.missing", "65536.bytes", "65536.duration_s"})

    def test_no_path_or_foreign_reference_resolution(self):
        self.av["recordings"] = [
            {
                "id": "../media",
                "sha256": "a" * 64,
                "width": 640,
                "height": 360,
                "duration_s": 60,
                "evidence_id": "e1",
            }
        ]
        self.cli("av", self.save(self.plan, "plan"), self.save(self.rows), error=True)

    def test_stream_detects_short_rgba_and_silent_audio(self):
        import io

        from paarlauf.av import scan

        raw = bytes(640 * 360 * 4)
        metrics = scan(io.BytesIO(raw + b"x"), io.BytesIO(bytes(1600 * 8)))
        self.assertFalse(metrics["audible"])
        self.assertFalse(metrics["movement"])
        self.assertEqual(metrics["frames"], 1)
        self.assertEqual(metrics["sample_pairs"], 1600)
        self.assertTrue(metrics["partial"])

    def test_synthetic_ticks_and_device_exclusion(self):
        from paarlauf.capture import reserve, tick

        rgba, pcm = tick(0)
        self.assertEqual(len(rgba), 640 * 360 * 4)
        self.assertEqual(len(pcm), 1600 * 8)
        self.assertNotEqual(tick(1)[0], rgba)
        self.assertNotEqual(set(pcm), {0})
        with reserve(self.root / "device"):
            with self.assertRaises(BlockingIOError):
                with reserve(self.root / "device"):
                    self.fail("overlapping measurement")

    def test_timeout_before_capture_has_no_artifacts(self):
        self.rows[0].pop("observations")
        self.rows[0].update(status="timeout", accepted=None)
        result = self.inspect()
        self.assertIn("timeout", result["failed"])
        self.assertIn("observations", result["unknown"])
