"""Public CLI contracts for shell users and report consumers."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from paarlauf.cli import main


class CommandLineTest(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory()))

    def simulate(self, *args):
        with redirect_stdout(io.StringIO()) as output:
            main(["simulate", "--workspace", str(self.workspace), "--pairs", "3", *args])
        return output.getvalue()

    def test_summary_is_opt_in_and_keeps_stored_report_intact(self):
        report = json.loads(self.simulate())
        stored = self.workspace / report["study_id"] / "report.json"
        summary = self.simulate("--summary", "--study-id", report["study_id"])
        self.assertIn("Synthetic", summary)
        self.assertIn("Mindestalter", summary)
        self.assertIn("0/3", summary)
        self.assertIn("3/3", summary)
        self.assertIn("3.60", summary)
        self.assertEqual(json.loads(stored.read_text()), report)

    def test_timeout_keeps_unknown_defect_count_visible(self):
        text = self.simulate("--wall-s", "45", "--summary")
        row = next(line for line in text.splitlines() if line.startswith("B "))
        self.assertEqual(row.split()[-5:], ["0/3", "3", "?", "135", "2.70"])

    def test_duplicate_json_keys_are_rejected_in_completed_studies(self):
        file = self.workspace / "completed.json"
        value = Path("examples/completed.json").read_text()
        file.write_text('{"task":"private",' + value[1:])
        with redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit) as caught:
            main(["compare", str(file), "--json"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("unique fields", errors.getvalue())
        self.assertNotIn("private", errors.getvalue())
