import unittest
from datetime import datetime, timezone

from contrib_compass.signals import analyse_issue, verdict

NOW = datetime(2026, 12, 9, tzinfo=timezone.utc)


def issue(**over):
    base = {"state": "open", "user": {"login": "reporter"}, "assignees": [], "labels": [],
            "updated_at": "2026-12-01T00:00:00Z"}
    base.update(over)
    return base


def comment(body, user="someone", when="2026-12-05T00:00:00Z", assoc="NONE", kind="User"):
    return {"user": {"login": user, "type": kind}, "body": body, "created_at": when, "author_association": assoc}


def pr_event(number, state="open", merged=False, user="dev"):
    return {"event": "cross-referenced", "source": {"issue": {
        "number": number, "state": state, "user": {"login": user},
        "pull_request": {"merged_at": "2026-12-02T00:00:00Z" if merged else None}}}}


def codes(findings):
    return {f.code for f in findings}


class StateTests(unittest.TestCase):
    def test_clean_issue_is_go(self):
        self.assertEqual(verdict(analyse_issue(issue(), [], [], NOW)), "GO")

    def test_closed_assigned_locked_and_pr_all_block(self):
        f = analyse_issue(issue(state="closed", locked=True, assignees=[{"login": "x"}],
                                pull_request={"url": "x"}), [], [], NOW)
        self.assertTrue({"closed", "locked", "assigned", "is-pr"} <= codes(f))
        self.assertEqual(verdict(f), "SKIP")


class LabelTests(unittest.TestCase):
    def test_good_first_issue_is_positive(self):
        f = analyse_issue(issue(labels=[{"name": "good first issue"}]), [], [], NOW)
        self.assertIn("label-welcome", codes(f))
        self.assertEqual(verdict(f), "GO")

    def test_needs_triage_warns(self):
        f = analyse_issue(issue(labels=[{"name": "needs-triage"}]), [], [], NOW)
        self.assertEqual(verdict(f), "CAUTION")

    def test_maintainer_only_blocks(self):
        f = analyse_issue(issue(labels=[{"name": "maintainer-only"}]), [], [], NOW)
        self.assertEqual(verdict(f), "SKIP")


class ClaimTests(unittest.TestCase):
    def test_recent_claim_blocks(self):
        f = analyse_issue(issue(), [comment("I'll take this one!")], [], NOW)
        self.assertIn("claimed", codes(f))
        self.assertEqual(verdict(f), "SKIP")

    def test_can_i_work_on_it_counts(self):
        f = analyse_issue(issue(), [comment("Can I work on this?")], [], NOW)
        self.assertIn("claimed", codes(f))

    def test_announcing_a_pr_counts(self):
        f = analyse_issue(issue(), [comment("I've submitted a fix for this: #9907")], [], NOW)
        self.assertIn("claimed", codes(f))

    def test_offering_to_implement_counts(self):
        f = analyse_issue(issue(), [comment("Hi! I'd like to contribute an implementation for this issue.")], [], NOW)
        self.assertIn("claimed", codes(f))

    def test_take_a_look_is_not_a_claim(self):
        f = analyse_issue(issue(), [comment("I'll take a look at the logs tomorrow.")], [], NOW)
        self.assertNotIn("claimed", codes(f))

    def test_old_claim_only_warns(self):
        f = analyse_issue(issue(), [comment("I'm working on this", when="2026-09-01T00:00:00Z")], [], NOW)
        self.assertIn("stale-claim", codes(f))
        self.assertEqual(verdict(f), "CAUTION")

    def test_bot_comments_are_ignored(self):
        f = analyse_issue(issue(), [comment("I'll take this", user="helper[bot]", kind="Bot")], [], NOW)
        self.assertNotIn("claimed", codes(f))


class LinkedPrTests(unittest.TestCase):
    def test_open_pr_blocks(self):
        f = analyse_issue(issue(), [], [pr_event(12)], NOW)
        self.assertIn("pr-open", codes(f))
        self.assertEqual(verdict(f), "SKIP")

    def test_merged_pr_on_open_issue_only_warns(self):
        f = analyse_issue(issue(), [], [pr_event(12, state="closed", merged=True)], NOW)
        self.assertIn("pr-merged", codes(f))
        self.assertEqual(verdict(f), "CAUTION")

    def test_abandoned_pr_is_only_info(self):
        f = analyse_issue(issue(), [], [pr_event(12, state="closed")], NOW)
        self.assertIn("pr-closed", codes(f))
        self.assertEqual(verdict(f), "GO")

    def test_many_abandoned_prs_mark_issue_crowded(self):
        events = [pr_event(n, state="closed") for n in (1, 2, 3)]
        f = analyse_issue(issue(), [], events, NOW)
        self.assertIn("crowded", codes(f))
        self.assertEqual(verdict(f), "CAUTION")

    def test_two_abandoned_prs_are_not_crowded(self):
        f = analyse_issue(issue(), [], [pr_event(1, state="closed"), pr_event(2, state="closed")], NOW)
        self.assertNotIn("crowded", codes(f))

    def test_same_pr_counted_once(self):
        f = analyse_issue(issue(), [], [pr_event(12), pr_event(12)], NOW)
        self.assertEqual(sum(1 for x in f if x.code == "pr-open"), 1)


class MaintainerTests(unittest.TestCase):
    def test_maintainer_invitation_is_positive(self):
        f = analyse_issue(issue(), [comment("PRs are welcome here.", user="maint", assoc="MEMBER")], [], NOW)
        self.assertIn("maintainer-welcome", codes(f))

    def test_random_user_invitation_does_not_count(self):
        f = analyse_issue(issue(), [comment("PRs are welcome", assoc="NONE")], [], NOW)
        self.assertNotIn("maintainer-welcome", codes(f))


class FreshnessTests(unittest.TestCase):
    def test_year_old_issue_gets_note(self):
        f = analyse_issue(issue(updated_at="2025-01-01T00:00:00Z"), [], [], NOW)
        self.assertIn("stale", codes(f))
        self.assertEqual(verdict(f), "GO")


if __name__ == "__main__":
    unittest.main()
