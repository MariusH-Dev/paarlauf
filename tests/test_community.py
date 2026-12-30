"""Public practice data only. Mock all GitHub traffic."""

import argparse
import copy
import json
from pathlib import Path
from unittest.mock import patch

from test_exchange import CLI

from paarlauf import community as c
from paarlauf import exchange
from paarlauf.report import build_report
from paarlauf.simulation import simulate
from paarlauf.ui_live import Live

TASK = dict(
    format="paarlauf-template-v1",
    name="Identity",
    function="solve",
    task="Return input",
    source="function solve(input) {}",
    checks='[{"input":true,"expected":true}]',
)
MANIFEST = dict(id="identity", version="1.0.0", title="Identity challenge", license="MIT")
PIN = "a" * 40
URL = f"https://github.com/org/demo/blob/{PIN}/packs/tasks.json"


def command(*args):
    parser = argparse.ArgumentParser()
    c.commands(parser.add_subparsers(dest="command"))
    args = parser.parse_args(list(map(str, args)))
    return args.run(args)


class Sharing(CLI):
    def setUp(self):
        super().setUp()
        self.workspace = self.root / "private"
        self.live = Live(self.workspace, [])
        self.pack = self.root / "pack"
        self.pack.mkdir()
        self.save(TASK, "pack/identity.json")
        self.save(MANIFEST, "pack/manifest.json")
        self.bundle = self.root / "bundle.json"
        self.report = json.loads(Path("docs/report.example.json").read_text())

    def post(self, action, data):
        return c.api(self.live, "POST", "/api/community/" + action, data)

    def test_public_download_fixture_matches_its_source(self):
        command("collection", "pack", "examples/community", "-o", self.bundle)
        self.assertEqual(self.bundle.read_bytes(), Path("examples/practice.collection.json").read_bytes())

    def test_collection_ops_are_offline_and_idempotent(self):
        with patch("paarlauf.runner.Docker") as docker, patch("paarlauf.claude.invoke") as ask:
            result = command("collection", "pack", self.pack, "-o", self.bundle)
            self.assertEqual(result, command("collection", "verify", self.bundle))
            doc = json.loads(self.bundle.read_text())
            self.assertEqual(doc["format"], "paarlauf-collection-v1")
            self.assertEqual(doc["tasks"][0]["sha256"], exchange.digest(TASK))
            self.assertEqual(doc["sha256"], result["sha256"])
            self.assertFalse(self.workspace.exists())
            for count in (1, 0):
                saved = command("collection", "import", self.bundle, "--workspace", self.workspace)
                self.assertEqual(saved["added"], count)
            (settings,) = self.live.library()["saved"]
            self.assertEqual(settings["task"], TASK["task"])
            self.assertIsNone(settings["repo"])
            self.assertEqual(len(list((self.workspace / "collections").glob("*.json"))), 1)
            self.assertEqual(len(list(self.live.templates.glob("*.json"))), 1)
            docker.assert_not_called()
            ask.assert_not_called()

    def test_preview_confirms_exact_content_and_checks_every_task_before_import(self):
        data = {"manifest": MANIFEST, "tasks": [json.dumps(TASK)]}
        doc = self.post("pack", data)
        self.assertEqual(self.post("verify", {"text": json.dumps(doc)}), doc)
        self.assertFalse(self.workspace.exists())
        for field in ("sha256", "title", "id"):
            with self.assertRaises(ValueError):
                self.post("verify", dict(text=json.dumps(dict(doc, **{field: "changed"}))))
        body = dict(text=json.dumps(doc), confirm=True, sha256=doc["sha256"])
        for change in (dict(confirm=False), dict(sha256="0" * 64)):
            with self.assertRaises(ValueError):
                self.post("import", body | change)
        altered = copy.deepcopy(doc)
        altered["tasks"][0]["template"]["task"] = "changed"
        with self.assertRaises(ValueError):
            self.post("import", dict(body, text=json.dumps(altered)))
        self.assertFalse(self.workspace.exists())
        self.post("import", body)
        changed = self.post("pack", dict(data, tasks=[json.dumps(dict(TASK, task="different"))]))
        with self.assertRaises(ValueError):
            self.post("import", dict(body, text=json.dumps(changed), sha256=changed["sha256"]))

    def test_rejects_malformed_portable_templates_and_metadata(self):
        for field, value in (
            ("id", "../outside"),
            ("title", "bad\nname"),
            ("version", "next"),
            ("version", "1.02.0"),
            ("author", "@private@example.com"),
        ):
            with self.assertRaises(ValueError):
                c.pack(dict(MANIFEST, **{field: value}), [TASK])
        for extra in (
            dict(repo="/private"),
            dict(model="model"),
            dict(name=""),
            dict(task="x" * 4100),
            dict(source="x" * 16385),
            dict(checks="[0]"),
            dict(checks="NaN"),
            dict(function="x;bad"),
            dict(ram_kib=True),
            dict(renderer="native"),
            dict(checks='[{"input":1,"input":2,"expected":1}]'),
        ):
            with self.assertRaises(ValueError, msg=extra):
                c.pack(MANIFEST, [dict(TASK, **extra)])
        with self.assertRaises(ValueError):
            c.pack(MANIFEST, [TASK, TASK])
        with self.assertRaises(ValueError):
            self.post("verify", {"text": '{"id":1,"id":2}'})

    def test_native_task_round_trip_has_no_private_provider_settings(self):
        source = self.live.library()["builtins"][0]["settings"]
        task = {
            k: source[k] for k in ("name", "source", "checks", "task", "function", "renderer", "ram_kib")
        }
        task["format"] = "paarlauf-template-v1"
        doc = c.pack(MANIFEST, [task])
        self.assertNotIn("codex_model", json.dumps(doc))
        c.install(self.workspace, doc)
        (settings,) = self.live.library()["saved"]
        self.assertEqual(settings["ram_kib"], task["ram_kib"])
        self.assertEqual(settings["renderer"], task["renderer"])

    def test_dashboard_export_uses_verified_workspace_journal_and_rejects_stale_values(self):
        _, _, report = simulate(
            self.workspace, dict(id="1" * 32, case="minimum", pairs=2, seed=2, wall_s=60)
        )
        data = self.post("export", dict(reports=[dict(report, report_id="snapshot")]))
        public = json.loads(data["json"])["studies"][0]
        self.assertTrue(public["reproducible"])
        self.assertEqual(public["report_sha256"], exchange.digest(report))
        self.assertEqual([v["id"] for v in public["variants"]], ["B", "A"])
        report["variants"][0]["work_s"] = 0
        with self.assertRaises(ValueError):
            self.post("export", dict(reports=[report]))

    def test_refuses_symlinks_and_output_replacement(self):
        extra = self.pack / "link.json"
        extra.symlink_to(self.pack / "identity.json")
        with self.assertRaises(ValueError):
            command("collection", "pack", self.pack, "-o", self.bundle)
        extra.unlink()
        command("collection", "pack", self.pack, "-o", self.bundle)
        with self.assertRaises((ValueError, FileExistsError)):
            command("collection", "pack", self.pack, "-o", self.bundle)
        self.workspace.mkdir()
        self.live.templates.symlink_to(self.pack, target_is_directory=True)
        with self.assertRaises(ValueError):
            command("collection", "import", self.bundle, "--workspace", self.workspace)
        self.assertEqual(len(list(self.pack.glob("*"))), 2)

    @patch("paarlauf.community.HTTPSConnection")
    def test_only_fixed_github_host_and_pinned_commit(self, connection):
        for url in (
            URL.replace(PIN, "main"),
            URL.replace(PIN, "v1.0"),
            URL + "?token=abc",
            URL.replace("github.com", "github.com.evil.test"),
            URL.replace("/org", "/.."),
            URL.replace("packs", "%2e%2e"),
            URL.replace("https", "http"),
            URL.replace("github.com", "x:password@github.com"),
            URL + "#fragment",
        ):
            with self.assertRaises(ValueError, msg=url):
                self.post("fetch", dict(url=url))
        connection.assert_not_called()
        response = connection.return_value.getresponse.return_value
        response.status = 302
        with self.assertRaises(ValueError):
            self.post("fetch", dict(url=URL))
        response.status = 200
        response.read.return_value = b"x" * (c.MAX_SIZE + 1)
        with self.assertRaises(ValueError):
            self.post("fetch", dict(url=URL))
        doc = c.pack(MANIFEST, [TASK])
        response.read.return_value = json.dumps(doc).encode()
        self.assertEqual(self.post("fetch", dict(url=URL)), doc)
        connection.assert_called_with("raw.githubusercontent.com", timeout=10)
        connection.return_value.request.assert_called_with("GET", f"/org/demo/{PIN}/packs/tasks.json")
        self.assertFalse(self.workspace.exists())
        command("collection", "fetch", URL, "-o", self.bundle)
        self.assertEqual(json.loads(self.bundle.read_text()), doc)

    def test_free_text_cannot_leak_into_html_or_json(self):
        secret = "sensitive-host /Users/private/person <script>alert('example')</script>"
        for key in ("study_id", "task_id", "report_id", "base", "suite", "task_class"):
            self.report[key] = secret
        for v in self.report["variants"]:
            v.update(model=secret, cli=secret, config=secret, workflow=secret)
        self.report["variants"][1]["work_usd"] = None
        self.report["variants"][1]["work_usd_per_acceptance"] = None
        report = self.save(self.report)
        command("share-report", report, "-o", self.root / "report.html")
        content = (self.root / "report.html").read_text()
        self.assertIn("unbekannt", content)
        self.assertIn("95", content)
        self.assertIn("synthetisch", content)
        body = self.post("export", dict(reports=[self.report]))
        self.assertEqual(content, body["html"])
        self.assertFalse(body["board"]["studies"][0]["reproducible"])
        for forbidden in ("sensitive-host", "private", "person", "script>", "alert(", "https://"):
            self.assertNotIn(forbidden, json.dumps(body))

    def test_verified_public_board_recomputes_complete_journals(self):
        study = self.root / "study"
        study.mkdir()
        self.save(self.plan, "study/plan.json")
        self.save(self.rows, "study/attempts.json")
        self.save(self.report, "study/report.json")
        out = self.root / "site"
        command("publish-leaderboard", "--studies", study, "-o", out)
        board = json.loads((out / "leaderboard.json").read_text())
        self.assertTrue((out / "index.html").is_file())
        item = board["studies"][0]
        self.assertTrue(item["reproducible"])
        self.assertEqual(item["report_sha256"], exchange.digest(self.report))
        self.assertEqual([v["rank"] for v in item["variants"]], [1, 1])
        check = command("verify-leaderboard", out / "leaderboard.json", "--studies", study)
        self.assertTrue(check["verified"])
        self.rows[0]["tokens"] += 1
        self.save(self.rows, "study/attempts.json")
        with self.assertRaises(ValueError):
            command("verify-leaderboard", out / "leaderboard.json", "--studies", study)
        self.rows[0]["elapsed_s"] += 1
        self.save(self.rows, "study/attempts.json")
        with self.assertRaises(ValueError):
            command("publish-leaderboard", "--studies", study, "-o", self.root / "bad")

    def test_incomplete_aggregate_has_no_ranks_and_store_cannot_prove_reproduction(self):
        self.report = build_report(self.plan, self.rows[:1], "partial")
        report = self.save(self.report)
        self.cli("import", report, "--store", self.db)
        for option, source in (("--store", self.db), ("--reports", report)):
            out = self.root / option
            command("publish-leaderboard", option, source, "-o", out)
            item = json.loads((out / "leaderboard.json").read_text())["studies"][0]
            self.assertFalse(item["reproducible"])
            self.assertTrue(all(v["rank"] is None for v in item["variants"]))
