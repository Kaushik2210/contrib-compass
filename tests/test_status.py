import io
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from unittest import mock

from contrib_compass import cli
from contrib_compass.report import render_status
from contrib_compass.signals import summarise_contributions

NOW = datetime(2026, 12, 9, tzinfo=timezone.utc)


def item(repo, number, pr=True, created="2026-12-01T00:00:00Z", updated="2026-12-05T00:00:00Z", **extra):
    base = {"repository_url": f"https://api.github.com/repos/{repo}", "number": number, "title": f"Title {number}",
            "created_at": created, "updated_at": updated, "comments": 1}
    if pr:
        base["pull_request"] = {"url": "x"}
    base.update(extra)
    return base


class SummariseTests(unittest.TestCase):
    def test_rows_are_sorted_and_labelled(self):
        rows = summarise_contributions([item("b/z", 2), item("a/y", 9, pr=False)], NOW)
        self.assertEqual([(r["repo"], r["kind"]) for r in rows], [("a/y", "issue"), ("b/z", "PR")])
        self.assertEqual(rows[1]["age_days"], 8)
        self.assertEqual(rows[1]["quiet_days"], 4)

    def test_empty(self):
        self.assertEqual(summarise_contributions([], NOW), [])


class RenderTests(unittest.TestCase):
    def test_quiet_item_gets_a_nudge_hint(self):
        rows = summarise_contributions([item("a/b", 1, updated="2026-10-01T00:00:00Z")], NOW)
        self.assertIn("polite nudge", render_status(rows, "me"))

    def test_fresh_item_has_no_hint(self):
        rows = summarise_contributions([item("a/b", 1)], NOW)
        self.assertNotIn("nudge", render_status(rows, "me"))

    def test_draft_is_flagged(self):
        rows = summarise_contributions([item("a/b", 1, draft=True)], NOW)
        self.assertIn("draft", render_status(rows, "me"))

    def test_nothing_open(self):
        self.assertIn("no open", render_status([], "me"))


class FakeClient:
    def login(self):
        return "me"

    def my_open_contributions(self, login):
        return [item("a/b", 3)]


class CliTests(unittest.TestCase):
    def test_status_uses_token_owner_by_default(self):
        out = io.StringIO()
        with mock.patch.object(cli, "_client", return_value=FakeClient()), redirect_stdout(out):
            code = cli.main(["status"])
        self.assertEqual(code, 0)
        self.assertIn("me: 1 open item", out.getvalue())
        self.assertIn("a/b", out.getvalue())


if __name__ == "__main__":
    unittest.main()
