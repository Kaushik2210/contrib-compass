import unittest

from contrib_compass.policy import scan_policy
from contrib_compass.signals import verdict


def codes(texts):
    return {f.code for f in scan_policy(texts)}


class PolicyTests(unittest.TestCase):
    def test_empty_docs_have_no_findings(self):
        self.assertEqual(scan_policy({"README.md": "A nice library."}), [])

    def test_closed_to_contributions_blocks(self):
        f = scan_policy({"README.md": "This project is not currently accepting external contributions."})
        self.assertEqual(verdict(f), "SKIP")

    def test_do_not_open_prs_for_features_is_not_a_closed_project(self):
        text = "Please do not open pull requests for new features without prior discussion."
        self.assertNotIn("repo-closed", codes({"CONTRIBUTING.md": text}))

    def test_not_open_to_contributions_variants_still_block(self):
        for text in ("We are not open to outside contributions.", "This repo is not open for contributions."):
            self.assertIn("repo-closed", codes({"README.md": text}), text)

    def test_ai_ban_blocks(self):
        f = scan_policy({"CONTRIBUTING.md": "We do not accept AI-generated pull requests."})
        self.assertIn("ai-banned", {x.code for x in f})
        self.assertEqual(verdict(f), "SKIP")

    def test_ai_disclosure_rules_warn(self):
        text = "If you used an AI assistant you must disclose it in the PR description."
        f = scan_policy({"CONTRIBUTING.md": text})
        self.assertIn("ai-rules", {x.code for x in f})
        self.assertEqual(verdict(f), "CAUTION")

    def test_readme_marketing_is_not_an_ai_rule(self):
        self.assertNotIn("ai-rules", codes({"README.md": "An AI-native notebook that can generate code."}))

    def test_ai_policy_file_alone_warns(self):
        self.assertIn("ai-rules", codes({"AI_POLICY.md": "Please read carefully."}))

    def test_dco_and_cla_are_informational(self):
        f = scan_policy({"CONTRIBUTING.md": "Sign off with git commit -s. Also sign the CLA."})
        self.assertTrue({"dco", "cla"} <= {x.code for x in f})
        self.assertEqual(verdict(f), "GO")

    def test_new_contributor_pr_limit(self):
        text = "New contributors may have one open pull request at a time."
        self.assertIn("pr-limit", codes({"CONTRIBUTING.md": text}))

    def test_assign_first(self):
        self.assertIn("assign-first", codes({"CONTRIBUTING.md": "Please wait to be assigned before you start."}))

    def test_issue_first(self):
        self.assertIn("issue-first", codes({"CONTRIBUTING.md": "Open an issue first for anything non-trivial."}))


if __name__ == "__main__":
    unittest.main()
