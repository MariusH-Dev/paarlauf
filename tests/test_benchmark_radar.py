import io
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tools import benchmark_radar as radar

NOW = datetime(2026, 12, 14, 7, 17, tzinfo=UTC)


def repo(name, **changes):
    return {
        "full_name": name,
        "private": False,
        "archived": False,
        "fork": False,
        "pushed_at": "2026-12-10T12:00:00Z",
        **changes,
    }


def search(*items, incomplete=False):
    return {"total_count": len(items), "incomplete_results": incomplete, "items": list(items)}


class RadarTests(unittest.TestCase):
    def test_watchlist_and_discovery_are_distinct_and_deduplicated(self):
        requests = []

        def read(path):
            requests.append(path)
            if path.startswith("/repos/"):
                return repo(path[7:], pushed_at="2026-11-01T10:00:00Z")
            return search(
                repo(radar.WATCH[0].lower()),
                repo("new/Bench_1.2", description="INJECT", html_url="https://attacker.invalid/"),
            )

        summary, code = radar.report(NOW, read)
        self.assertEqual(code, 0)
        self.assertEqual(len(requests), len(radar.WATCH) + 2)
        self.assertIn("2026-11-01", summary)
        self.assertNotIn("INJECT", summary)
        self.assertNotIn("attacker", summary)
        for name in (*radar.WATCH, "new/Bench_1.2"):
            self.assertEqual(summary.lower().count(f"(https://github.com/{name.lower()})"), 1)

    def test_weekly_queries_cover_all_topics_in_six_weeks(self):
        terms = []

        def read(path):
            if path.startswith("/repos/"):
                return repo(path[7:])
            url = urlsplit(path)
            self.assertEqual(url.path, "/search/repositories")
            params = parse_qs(url.query)
            self.assertEqual(params["per_page"], ["10"])
            query = params["q"][0]
            self.assertIn("is:public", query)
            self.assertIn("archived:false", query)
            self.assertIn("pushed:>=", query)
            terms.append(query.split('"')[1])
            return search()

        for week in range(7):
            _, code = radar.report(NOW + timedelta(weeks=week), read)
            self.assertEqual(code, 0)
        self.assertEqual(len(set(terms[:12])), 12)
        self.assertEqual(terms[:2], terms[12:])

    def test_unavailable_or_unsafe_metadata_cannot_silently_pass(self):
        for bad in (
            search(repo("bad/newline\n# INJECT")),
            search(repo("../INJECT")),
            search(repo("bad/x](INJECT)")),
            search(repo("bad/INJECT", private=True)),
            search(repo("bad/INJECT", pushed_at="INJECT")),
            search(repo("bad/INJECT", fork=True)),
            search(repo("bad/INJECT", visibility="internal")),
            {},
            [],
            {"items": [], "total_count": 1, "incomplete_results": False},
        ):
            with self.subTest(bad=bad):
                summary, code = radar.report(
                    NOW, lambda path, bad=bad: repo(path[7:]) if path.startswith("/repos/") else bad
                )
                self.assertEqual(code, 1)
                self.assertNotIn("INJECT", summary)

    def test_failures_preserve_other_results_and_fail_the_step(self):
        def read(path):
            if path == "/repos/" + radar.WATCH[0]:
                raise TimeoutError("INJECT")
            if path == "/repos/" + radar.WATCH[1]:
                return repo("wrong/INJECT")
            if path.startswith("/repos/"):
                return repo(path[7:])
            return search(repo("valid/lead"), incomplete=True)

        summary, code = radar.report(NOW, read)
        self.assertEqual(code, 1)
        self.assertIn("Incomplete", summary)
        self.assertIn("valid/lead", summary)
        self.assertIn("recent", summary)
        self.assertNotIn("INJECT", summary)

    @patch.object(radar, "HTTPSConnection")
    def test_no_redirects_or_oversized_downloads(self, connect):
        connection = connect.return_value
        response = connection.getresponse.return_value
        for status, body in [(301, b"{}"), (403, b"{}"), (200, b" " * 2_000_000 + b"{}")]:
            response.status = status
            response.read.side_effect = io.BytesIO(body).read
            with self.assertRaises(ValueError):
                radar.fetch("/repos/example/test")
        self.assertEqual(connect.call_count, 3)
        self.assertEqual(connect.call_args.args[0], "api.github.com")
        self.assertEqual(connection.request.call_args.args[0], "GET")

    def test_actions_receives_summary_even_on_api_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "summary"
            with (
                patch.dict("os.environ", {"GITHUB_STEP_SUMMARY": str(path)}),
                patch.object(radar, "fetch", side_effect=OSError("INJECT")),
            ):
                self.assertEqual(radar.main(), 1)
            self.assertIn("Incomplete", path.read_text())
            self.assertNotIn("INJECT", path.read_text())
