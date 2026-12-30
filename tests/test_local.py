"""A failed write leaves exactly the previous study on disk."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from paarlauf.local import persist


class JournalTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.folder / "attempts.json"
        persist(self.path, {"state": "previous"})

    def assert_previous_only(self):
        self.assertEqual(list(self.folder.iterdir()), [self.path])
        self.assertEqual(json.loads(self.path.read_text()), {"state": "previous"})

    def test_invalid_measurement_leaves_no_partial_file(self):
        with self.assertRaises(ValueError):
            persist(self.path, {"prompt": "private", "cost": float("nan")})
        self.assert_previous_only()

    def test_failed_rename_leaves_no_second_copy(self):
        with patch("paarlauf.local.os.replace", side_effect=OSError("test")), self.assertRaises(OSError):
            persist(self.path, {"state": "new"})
        self.assert_previous_only()
