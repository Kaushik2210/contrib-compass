import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock

from contrib_compass import cli
from contrib_compass.github import parse_issue_ref, parse_repo_ref


class FakeClient:
    def __init__(self, issue, comments=(), timeline=(), policy=None, issues=()):
        self._issue, self._comments, self._timeline = issue, list(comments), list(timeline)
        self._policy, self._issues = policy or {}, list(issues)

    def issue(self, o, r, n):
        return self._issue

    def comments(self, o, r, n):
        return self._comments

    def timeline(self, o, r, n):
        return self._timeline

    def policy_texts(self, o, r):
        return self._policy

    def open_issues(self, o, r, label, limit):
        return self._issues


OPEN = {"number": 7, "title": "Crash on empty input", "state": "open", "user": {"login": "a"},
        "assignees": [], "labels": [{"name": "good first issue"}], "updated_at": "2026-12-01T00:00:00Z"}


def run(argv, fake):
    out = io.StringIO()
    with mock.patch.object(cli, "_client", return_value=fake), redirect_stdout(out):
        code = cli.main(argv)
    return code, out.getvalue()


class RefTests(unittest.TestCase):
    def test_short_and_url_refs(self):
        self.assertEqual(parse_issue_ref("a/b#12"), ("a", "b", 12))
        self.assertEqual(parse_issue_ref("https://github.com/a/b/issues/12"), ("a", "b", 12))

    def test_bad_ref(self):
        with self.assertRaises(ValueError):
            parse_issue_ref("nonsense")

    def test_repo_refs(self):
        self.assertEqual(parse_repo_ref("a/b"), ("a", "b"))
        self.assertEqual(parse_repo_ref("https://github.com/a/b.git"), ("a", "b"))


class CheckTests(unittest.TestCase):
    def test_go_exit_zero(self):
        code, out = run(["check", "a/b#7"], FakeClient(OPEN))
        self.assertEqual(code, 0)
        self.assertIn("Verdict: GO", out)

    def test_skip_exit_two_when_claimed(self):
        claim = {"user": {"login": "x", "type": "User"}, "body": "I'll take this",
                 "created_at": "2099-01-01T00:00:00Z", "author_association": "NONE"}
        code, out = run(["check", "a/b#7"], FakeClient(OPEN, comments=[claim]))
        self.assertEqual(code, 2)
        self.assertIn("SKIP", out)

    def test_repo_policy_can_skip(self):
        fake = FakeClient(OPEN, policy={"README.md": "We are not accepting external contributions."})
        code, _ = run(["check", "a/b#7"], fake)
        self.assertEqual(code, 2)

    def test_json_output(self):
        code, out = run(["check", "a/b#7", "--json"], FakeClient(OPEN))
        self.assertEqual(json.loads(out)["verdict"], "GO")

    def test_bad_ref_returns_error_code(self):
        self.assertEqual(cli.main(["check", "nonsense"]), 3)


class ScanTests(unittest.TestCase):
    def test_scan_hides_skips_by_default(self):
        taken = dict(OPEN, number=8, title="Taken", assignees=[{"login": "z"}])
        code, out = run(["scan", "a/b"], FakeClient(OPEN, issues=[OPEN, taken]))
        self.assertEqual(code, 0)
        self.assertIn("#7", out)
        self.assertNotIn("#8", out)

    def test_scan_all_shows_skips(self):
        taken = dict(OPEN, number=8, title="Taken", assignees=[{"login": "z"}])
        _, out = run(["scan", "a/b", "--all"], FakeClient(OPEN, issues=[OPEN, taken]))
        self.assertIn("#8", out)

    def test_scan_stops_on_closed_project(self):
        fake = FakeClient(OPEN, policy={"README.md": "Not accepting pull requests."}, issues=[OPEN])
        code, out = run(["scan", "a/b"], fake)
        self.assertEqual(code, 2)
        self.assertIn("Stopping", out)


if __name__ == "__main__":
    unittest.main()
