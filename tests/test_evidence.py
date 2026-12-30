"""Private round and attempt selection. All contents below are synthetic text."""

import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from paarlauf import artifacts, ui
from paarlauf.exchange import digest


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.key = "a" * 32
        self.folder = self.root / self.key
        self.folder.mkdir()
        self.plan = json.loads(Path("examples/plan.v1.json").read_text())
        self.plan.update(origin="local", suite="agent-replay-v1", study_id=self.key)
        self.rows = json.loads(Path("examples/attempts.v1.json").read_text())
        for index, row in enumerate(self.rows):
            row.update(study_id=self.key, attempt_id=f"{index:032x}")
        self.diff = {
            "src/delete.py": {"before": "old", "after": None},
            "src/new.py": {"before": None, "after": "<script>private</script>"},
        }
        self.target = self.rows[-1]
        self.path = self.folder / (self.target["attempt_id"] + ".patch.json")
        self.save()

    def save(self):
        self.target["observations"] = dict(files_changed=sorted(self.diff), patch_sha256=digest(self.diff))
        self.path.write_text(json.dumps(self.diff))
        (self.folder / "plan.json").write_text(json.dumps(self.plan))
        (self.folder / "attempts.json").write_text(json.dumps(self.rows))
        self.request = dict(
            id=self.key,
            study=0,
            revision=digest([self.plan, self.rows]),
            round=1,
            slot="B1",
            variant="B",
            attempt=2,
            name="patch.json",
        )

    def get(self, **updates):
        return artifacts.evidence(self.root, [self.folder], dict(self.request, **updates))

    def test_patch_for_exact_attempt_only_with_or_without_cli_index(self):
        snap = ui.local_snapshot(self.folder, self.plan, self.rows, "CLI 1", 1)
        self.assertEqual(snap["studyIndex"], 1)
        for word in ("<script>", "src/delete", self.target["attempt_id"]):
            self.assertNotIn(word, json.dumps(snap))
        self.assertEqual(self.get(), {"patch": self.diff})
        self.assertEqual(self.get(study=1), self.get())
        for changes in (
            dict(id="b" * 32),
            dict(study=2),
            dict(variant="A"),
            dict(round=2),
            dict(slot="A1"),
            dict(attempt=1),
            dict(attempt=True),
            dict(round=True),
            dict(name="../plan.json"),
            dict(path="elsewhere"),
            dict(revision="old"),
        ):
            with self.subTest(changes=changes), self.assertRaises((ValueError, OSError)):
                self.get(**changes)

    def test_refuse_mutated_linked_or_invalid_patch(self):
        self.path.write_text("{}")
        with self.assertRaises(ValueError):
            self.get()
        self.path.unlink()
        self.path.symlink_to(self.folder / "attempts.json")
        with self.assertRaises((ValueError, OSError)):
            self.get()
        self.path.unlink()
        self.path.hardlink_to(self.folder / "plan.json")
        with self.assertRaises(ValueError):
            self.get()
        self.path.unlink()
        for bad in (
            {"../file": {"before": None, "after": "private"}},
            {"file": {"before": None, "after": []}},
            {"file": {"before": None, "after": None}},
        ):
            self.diff = bad
            self.save()
            with self.assertRaises(ValueError):
                self.get()
        self.diff = {}
        self.save()
        self.assertEqual(self.get(), {"patch": {}})

    def test_api_checks_authentication_and_errors_do_not_echo_data(self):
        body = json.dumps(self.request).encode()
        handler = Mock(path="/api/live/evidence", rfile=io.BytesIO(body))
        handler.headers.get.return_value = str(len(body))
        handler.headers.get_content_type.return_value = "application/json"
        handler.server.args.workspace, handler.server.args.study = self.root, []
        handler.is_tool.return_value = False
        handler.authorized.return_value = False
        ui.Handler.do_POST(handler)
        handler.reply.assert_called_once_with(403, {})
        handler.authorized.return_value = True
        ui.Handler.do_POST(handler)
        handler.reply.assert_called_with(200, {"patch": self.diff})
        handler.rfile.seek(0)
        self.path.write_text("invalid private material")
        ui.Handler.do_POST(handler)
        handler.reply.assert_called_with(400, {"error": "Kein eindeutiges Artefakt für diesen Versuch"})

    def test_recording_and_javascript_source_are_bound_to_ram_hashes(self):
        self.plan["suite"] = "ram-av-v1"
        folder = self.folder / "A1"
        folder.mkdir()
        source, capture = b"example source", b"sample recording"
        ram = dict(
            source_sha256=hashlib.sha256(source).hexdigest(), sha256=hashlib.sha256(capture).hexdigest()
        )
        self.rows[0]["observations"] = {"ram": ram}
        (folder / "solution.js").write_bytes(source)
        (folder / "capture.bin").write_bytes(capture)
        (folder / "judgment.json").write_text(json.dumps({"evidence": ram}))
        self.save()
        data = dict(slot="A1", variant="A", attempt=1)
        self.assertEqual(self.get(**data, name="solution.js")["text"], source.decode())
        with patch("paarlauf.ram.SIZE", len(capture)):
            self.assertEqual(self.get(**data, name="capture.bin"), capture)
            (folder / "capture.bin").write_bytes(capture[::-1])
            with self.assertRaises(ValueError):
                self.get(**data, name="capture.bin")
        (folder / "solution.js").write_bytes(source[::-1])
        with self.assertRaises(ValueError):
            self.get(**data, name="solution.js")

    def test_slot_only_files_cannot_disambiguate_retries(self):
        self.plan["suite"] = "agent-function-v1"
        for slot in ("A1", "B1"):
            (self.folder / slot).mkdir()
            (self.folder / slot / "solution.js").write_text("answer")
        self.save()
        self.assertNotIn("B1", artifacts.available(self.folder, self.plan, self.rows))
        with self.assertRaises(ValueError):
            self.get(name="solution.js")
        with self.assertRaises(ValueError):
            artifacts.source(self.root, [], dict(id=self.key, slot="B1", study=0))
        data = dict(slot="A1", variant="A", attempt=1, name="solution.js")
        judgment = dict(
            inputs=dict(
                solution_sha256=hashlib.sha256(b"answer").hexdigest(),
                hidden_checks=self.plan["conditions"]["hidden_checks"],
            )
        )
        (self.folder / "A1" / "judgment.json").write_text(json.dumps(judgment))
        self.assertEqual(self.get(**data), {"text": "answer", "name": "solution.js"})
        (self.folder / "A1" / "solution.js").write_text("changed")
        with self.assertRaises(ValueError):
            self.get(**data)

    def test_round_two_resolves_its_own_solution_and_excludes_other_suites(self):
        self.plan["suite"] = "agent-function-v1"
        self.plan["slots"].extend(
            [
                dict(id="A2", variant_id="A", repetition=2, position=4),
                dict(id="B2", variant_id="B", repetition=2, position=3),
            ]
        )
        self.rows.append(dict(self.rows[0], slot_id="A2", attempt_id="r2"))
        for slot in ("A1", "A2"):
            (self.folder / slot).mkdir()
            (self.folder / slot / "solution.js").write_text(slot)
            (self.folder / slot / "solution.cpp").write_text("wrong suite")
        self.save()
        data = dict(slot="A2", round=2, variant="A", attempt=1)
        self.assertEqual(self.get(**data, name="solution.js")["text"], "A2")
        with self.assertRaises(ValueError):
            self.get(**data, name="solution.cpp")
        with self.assertRaises(ValueError):
            self.get(**dict(data, round=1), name="solution.js")
        (self.folder / "A2" / "solution.js").unlink()
        with self.assertRaises(ValueError):
            self.get(**data, name="solution.js")

    def test_demo_has_two_disclosed_synthetic_files_only(self):
        demo = ui.example()
        self.assertEqual(set(demo["demoEvidence"]), {"A2", "B2"})
        for slot, sample in demo["demoEvidence"].items():
            (row,) = [r for r in demo["attempts"] if r["slot_id"] == slot]
            self.assertEqual(row["attempt_no"], sample["attempt_no"])
            self.assertEqual(row["accepted"], ">=" in sample["files"]["solution.js"])
        self.assertNotIn("discount", json.dumps(demo["report"]))
