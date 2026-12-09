"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
import time
from typing import List, Optional

from . import __version__
from .github import Client, GitHubError, RateLimited, find_token, parse_issue_ref, parse_repo_ref
from .policy import scan_policy
from .report import check_as_json, dump_json, render_check, render_scan, render_status, use_colour
from .signals import BLOCK, Finding, analyse_issue, summarise_contributions, verdict

EXIT = {"GO": 0, "CAUTION": 1, "SKIP": 2}
ERROR = 3


def _client() -> Client:
    return Client(find_token())


def _rate_limit_message(err: RateLimited) -> str:
    when = ""
    if err.reset_at:
        minutes = max(1, int((err.reset_at - time.time()) / 60))
        when = f" It resets in about {minutes} minute(s)."
    return f"{err}{when}"


def cmd_check(args: argparse.Namespace) -> int:
    owner, repo, number = parse_issue_ref(args.issue)
    client = _client()
    issue = client.issue(owner, repo, number)
    findings = analyse_issue(issue, client.comments(owner, repo, number), client.timeline(owner, repo, number))
    findings += scan_policy(client.policy_texts(owner, repo))
    title = f"{owner}/{repo}#{number}: {issue.get('title', '')}"
    if args.json:
        dump_json(check_as_json(title, findings))
    else:
        print(render_check(title, findings, use_colour()))
    return EXIT[verdict(findings)]


def cmd_policy(args: argparse.Namespace) -> int:
    owner, repo = parse_repo_ref(args.repo)
    findings = scan_policy(_client().policy_texts(owner, repo))
    if args.json:
        dump_json(check_as_json(f"{owner}/{repo}", findings))
    else:
        print(render_check(f"{owner}/{repo} contribution rules", findings, use_colour()))
    return EXIT[verdict(findings)]


def cmd_scan(args: argparse.Namespace) -> int:
    owner, repo = parse_repo_ref(args.repo)
    client = _client()
    policy: List[Finding] = scan_policy(client.policy_texts(owner, repo))
    closed = [f for f in policy if f.severity == BLOCK]
    if closed and not args.all:
        print(render_check(f"{owner}/{repo} contribution rules", policy, use_colour()))
        print("\nStopping: this project blocks outside contributions. Use --all to scan anyway.")
        return EXIT["SKIP"]

    rows = []
    for issue in client.open_issues(owner, repo, args.label, args.limit):
        number = issue["number"]
        findings = analyse_issue(issue, client.comments(owner, repo, number), client.timeline(owner, repo, number))
        result = verdict(findings + policy)
        if result == "SKIP" and not args.all:
            continue
        reasons = [f.message for f in findings if f.severity in ("block", "warn")]
        rows.append({"number": number, "title": issue.get("title", ""), "verdict": result, "reasons": reasons})
    rows.sort(key=lambda r: {"GO": 0, "CAUTION": 1, "SKIP": 2}[r["verdict"]])

    if args.json:
        dump_json({"repo": f"{owner}/{repo}", "policy": [f.as_dict() for f in policy], "issues": rows})
    else:
        if policy:
            print(render_check(f"{owner}/{repo} contribution rules", policy, use_colour()))
            print()
        print(render_scan(rows, use_colour()))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    client = _client()
    login = args.login or client.login()
    rows = summarise_contributions(client.my_open_contributions(login))
    if args.json:
        dump_json({"login": login, "open": rows})
    else:
        print(render_status(rows, login))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="contrib-compass",
        description="Check whether a GitHub issue is really open for you before you start on it.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="judge one issue (owner/repo#123 or URL)")
    check.add_argument("issue")
    check.add_argument("--json", action="store_true")
    check.set_defaults(func=cmd_check)

    policy = sub.add_parser("policy", help="show a repository's contribution rules")
    policy.add_argument("repo")
    policy.add_argument("--json", action="store_true")
    policy.set_defaults(func=cmd_policy)

    scan = sub.add_parser("scan", help="rank open, unassigned issues in a repository")
    scan.add_argument("repo")
    scan.add_argument("--label", default="good first issue", help="label to filter by (default: good first issue)")
    scan.add_argument("--limit", type=int, default=10, help="how many issues to inspect (default: 10)")
    scan.add_argument("--all", action="store_true", help="also show issues that would be skipped")
    scan.add_argument("--json", action="store_true")
    scan.set_defaults(func=cmd_scan)
    status = sub.add_parser("status", help="list your open PRs and issues in other people's repositories")
    status.add_argument("login", nargs="?", help="GitHub user (default: whoever your token belongs to)")
    status.add_argument("--json", action="store_true")
    status.set_defaults(func=cmd_status)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ValueError as err:
        print(f"error: {err}", file=sys.stderr)
    except RateLimited as err:
        print(f"error: {_rate_limit_message(err)}", file=sys.stderr)
    except GitHubError as err:
        print(f"error: {err}", file=sys.stderr)
    return ERROR
