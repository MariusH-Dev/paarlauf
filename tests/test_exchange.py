import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from paarlauf.cli import main


class CLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "store.db"
        self.plan = json.loads(Path("examples/plan.v1.json").read_text())
        self.rows = json.loads(Path("examples/attempts.v1.json").read_text())

    def save(self, data, name="input"):
        path = self.root / name
        path.write_text(json.dumps(data))
        return path

    def cli(self, *args, error=False):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            if error:
                with self.assertRaises(SystemExit) as exc:
                    main(list(map(str, args)))
                self.assertEqual(exc.exception.code, 2)
                self.assertFalse(out.getvalue())
                return err.getvalue()
            main(list(map(str, args)))
        return json.loads(out.getvalue())

    def store(self, *args, **kwargs):
        return self.cli(*args, "--store", self.db, **kwargs)


class Exchange(CLI):
    def test_import_with_optional_limits_still_checks_other_budgets(self):
        self.plan["budget"].update(usd=None, tokens=None)
        path = self.save(self.plan, "plan")
        args = [
            "import",
            "docs/report.example.json",
            "--plan",
            path,
            "--attempts",
            "examples/attempts.v1.json",
        ]
        self.assertTrue(self.store(*args)["inserted"])
        for field in ("tokens", "usd", "wall_s"):
            altered = self.plan | dict(budget=self.plan["budget"] | {field: 0})
            error = self.cli(
                "report",
                self.save(altered),
                "examples/attempts.v1.json",
                "--report-id",
                "overrun",
                error=True,
            )
            self.assertIn("budget." + field, error)

    def test_import_history_and_incomplete(self):
        source = "docs/report.example.json"
        report = json.loads(Path(source).read_text())
        self.assertTrue(self.store("import", source)["inserted"])
        self.assertFalse(self.store("import", source)["inserted"])
        self.assertEqual(self.store("show", report["report_id"]), report)
        changed = dict(report, task_id="other")
        self.assertIn("report_id", self.store("import", self.save(changed), error=True))
        revised = self.cli(
            "report",
            "examples/plan.v1.json",
            self.save([]),
            "--report-id",
            "next",
            "--supersedes",
            report["report_id"],
        )
        self.store("import", self.save(revised))
        self.assertEqual([r["report_id"] for r in self.store("list")], ["next"])
        self.assertFalse(self.store("list")[0]["complete"])
        self.assertEqual(self.store("show", report["report_id"]), report)
        self.store("import", self.save(dict(revised, report_id="stale")), error=True)

    def test_bind_plan_and_split_incompatible_revisions(self):
        self.store(
            "import",
            "docs/report.example.json",
            "--plan",
            "examples/plan.v1.json",
            "--attempts",
            "examples/attempts.v1.json",
        )
        for field in ("environment", "rubric", "wall_s", "base"):
            plan = json.loads(Path("examples/plan.v1.json").read_text())
            if field == "base":
                plan[field] = "later"
            elif field == "wall_s":
                plan["budget"][field] = 100
            else:
                plan["conditions"][field] = "a" * 64
            for new in (False, True):
                if new:
                    plan["study_id"] = field
                p = self.save(plan, "plan")
                args = [] if new else ["--supersedes", "demo-report-1"]
                report = self.cli("report", p, self.save([]), "--report-id", field, *args)
                self.store("import", self.save(report), "--plan", p, error=not new)
        self.assertEqual(len(self.store("list")), 5)

    def test_reject_bad_stats_unknown_versions_and_unverified_aggregates(self):
        for key, value in (
            ("schema_version", 2),
            ("schema_version", True),
            ("complete", False),
            ("accepted", 2),
            ("work_s", float("nan")),
            ("started", False),
            ("attempts", 4),
            ("recording", "file"),
        ):
            report = json.loads(Path("docs/report.example.json").read_text())
            (report if key in report else report["variants"][0])[key] = value
            self.store("import", self.save(report), error=True)
        self.assertFalse(self.db.exists())
        self.rows[0]["accepted"] = False
        self.store(
            "import",
            "docs/report.example.json",
            "--plan",
            "examples/plan.v1.json",
            "--attempts",
            self.save(self.rows),
            error=True,
        )
        self.assertFalse(self.db.exists())

    def test_foreign_database_is_not_modified(self):
        import sqlite3
        from contextlib import closing

        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
        before = self.db.read_bytes()
        self.store("import", "docs/report.example.json", error=True)
        self.assertEqual(self.db.read_bytes(), before)
