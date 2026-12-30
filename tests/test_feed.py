import json
from pathlib import Path

from test_exchange import CLI


class Feed(CLI):
    def test_external_approval_and_revision_deduplication(self):
        ref = json.loads(Path("examples/publication.v1.json").read_text())
        self.store("publication", self.save(ref), error=True)
        for key in ("revision", "model", "config", "suite"):
            self.store("publication", self.save(ref), "--approve")
            ref["retrieved_at"] = "2026-12-16T00:00:00Z"
            self.assertFalse(self.store("publication", self.save(ref), "--approve")["inserted"])
            ref[key] += "-next"
        self.store("publication", self.save(dict(ref, url="file:///private")), "--approve", error=True)
        feed = self.store("feed")
        self.assertEqual(len(feed["candidates"]), 4)
        self.assertFalse(feed["studies"])
        self.assertFalse(feed["activation_allowed"])

    def test_guidance_requires_full_evidence_and_passed_quality(self):
        for i, reason in enumerate(("unverified", "incomplete", "unknown_usage", "quality", None)):
            self.plan["study_id"] = str(i)
            for row in self.rows:
                row["study_id"] = str(i)
            if reason == "quality":
                self.rows[0]["accepted"] = False
            if reason == "unknown_usage":
                self.rows[0]["tokens"] = None
            p = self.save(self.plan, "plan")
            a = self.save([] if reason == "incomplete" else self.rows, "rows")
            report = self.cli("report", p, a, "--report-id", f"r{i}")
            evidence = [] if i == 0 else ["--plan", p, "--attempts", a]
            self.store("import", self.save(report), *evidence)
            study = self.store("feed")["studies"][-1]
            self.assertEqual(study["withheld"], reason)
            self.assertEqual(bool(study["next_experiment"]), reason is None)
            self.assertIn("uncertainty", study)
            self.assertEqual(study["report"]["baseline_id"], "A")
            self.assertEqual(study["report"]["task_class"], "bugfix")
            self.rows = json.loads(Path("examples/attempts.v1.json").read_text())

    def test_task_specific_deltas_preserve_unknown_defects(self):
        self.store(
            "import",
            "docs/report.example.json",
            "--plan",
            "examples/plan.v1.json",
            "--attempts",
            "examples/attempts.v1.json",
        )
        delta = self.store("feed")["studies"][0]["tradeoffs"][0]
        self.assertEqual(delta["candidate"], "B")
        self.assertEqual(delta["work_usd"], 0.2)
        self.assertEqual(delta["work_s"], 30)
        self.assertIsNone(delta["defects_total"])
