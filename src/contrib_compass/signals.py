"""Pure analysis of one issue: no network, so everything here is unit-testable."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

BLOCK, WARN, INFO, GOOD = "block", "warn", "info", "good"

STALE_CLAIM_DAYS = 21
STALE_ISSUE_DAYS = 365
CROWDED_PR_COUNT = 3


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    message: str

    def as_dict(self) -> Dict[str, str]:
        return {"code": self.code, "severity": self.severity, "message": self.message}


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _days_between(then: datetime, now: datetime) -> int:
    return max(0, (now - then).days)


def _login(user: Optional[Dict[str, Any]]) -> str:
    return (user or {}).get("login") or "ghost"


def _is_bot(user: Optional[Dict[str, Any]]) -> bool:
    user = user or {}
    return user.get("type") == "Bot" or _login(user).endswith("[bot]")


# "I'll take a look" is not a claim; "I'll take this" is.
CLAIM_RE = re.compile(
    r"(?:\bi(?:'ll| will| would like to| want to| can)\s+(?:take|work on|pick up|tackle|fix|do|handle)\b(?!\s+a\s+look)"
    r"|\bcan i (?:work on|take|be assigned|have|pick)\b"
    r"|\bmay i (?:work on|take)\b"
    r"|\bworking on (?:this|it|a fix|a pr)\b"
    r"|\bassign (?:this )?(?:issue )?to me\b"
    r"|^/assign\b"
    r"|\bi'?m on it\b"
    r"|\bi am working on\b"
    r"|\bi(?:'d| would) (?:like|love) to (?:contribute|work on|take|implement|submit|fix|tackle|pick up)\b"
    r"|\bi(?:'ve| have) (?:submitted|opened|created|made|sent|raised) (?:a |the |an )?(?:fix|pr|pull request|patch)\b)",
    re.IGNORECASE | re.MULTILINE,
)

WELCOME_RE = re.compile(
    r"(?:\bprs? (?:are |is )?welcome\b|\bfeel free to (?:open|send|submit|take|work)\b"
    r"|\bhappy to (?:review|accept) (?:a |your )?pr\b|\bgo ahead\b|\bcontributions? welcome\b"
    r"|\bwould (?:gladly |happily )?accept a (?:pr|pull request)\b)",
    re.IGNORECASE,
)

MAINTAINER_ROLES = {"OWNER", "MEMBER", "COLLABORATOR"}

BLOCKING_LABELS = (
    "wontfix", "won't fix", "invalid", "duplicate", "blocked",
    "maintainer only", "maintainers only", "core team", "internal",
    "not open for contribution", "no external",
)
WARNING_LABELS = (
    "needs triage", "needs-triage", "needs info", "needs-info", "needs more info",
    "needs discussion", "needs design", "waiting for author", "question",
    "rfc", "proposal", "on hold", "stale",
)
GOOD_LABELS = ("good first issue", "good-first-issue", "help wanted", "help-wanted", "up for grabs")


def _label_names(issue: Dict[str, Any]) -> List[str]:
    return [(l.get("name") if isinstance(l, dict) else str(l)).lower() for l in issue.get("labels", [])]


def _label_match(names: Iterable[str], needles: Iterable[str]) -> List[str]:
    hits = []
    for name in names:
        normal = name.replace("_", " ").replace("-", " ")
        for needle in needles:
            if needle.replace("-", " ") in normal:
                hits.append(name)
                break
    return hits


def state_findings(issue: Dict[str, Any]) -> List[Finding]:
    out: List[Finding] = []
    if issue.get("pull_request"):
        out.append(Finding("is-pr", BLOCK, "This is a pull request, not an issue."))
    if issue.get("state") == "closed":
        out.append(Finding("closed", BLOCK, "The issue is closed."))
    if issue.get("locked"):
        out.append(Finding("locked", BLOCK, "The conversation is locked."))
    assignees = [_login(a) for a in issue.get("assignees", [])]
    if assignees:
        out.append(Finding("assigned", BLOCK, "Already assigned to " + ", ".join(assignees) + "."))
    return out


def label_findings(issue: Dict[str, Any]) -> List[Finding]:
    names = _label_names(issue)
    out: List[Finding] = []
    for hit in _label_match(names, BLOCKING_LABELS):
        out.append(Finding("label-blocked", BLOCK, f"Label '{hit}' says this is not for outside contributors."))
    for hit in _label_match(names, WARNING_LABELS):
        out.append(Finding("label-unready", WARN, f"Label '{hit}': maintainers may not be ready for a PR yet."))
    for hit in _label_match(names, GOOD_LABELS):
        out.append(Finding("label-welcome", GOOD, f"Label '{hit}'."))
    return out


def claim_findings(issue: Dict[str, Any], comments: List[Dict[str, Any]], now: datetime) -> List[Finding]:
    """Detect people who already said they are working on it."""
    author = _login(issue.get("user"))
    seen: Dict[str, datetime] = {}
    for c in comments:
        user = c.get("user")
        if _is_bot(user) or not CLAIM_RE.search(c.get("body") or ""):
            continue
        who = _login(user)
        when = parse_time(c["created_at"])
        if who not in seen or when > seen[who]:
            seen[who] = when
    out: List[Finding] = []
    for who, when in sorted(seen.items(), key=lambda kv: kv[1], reverse=True):
        age = _days_between(when, now)
        who_label = f"{who} (the issue author)" if who == author else who
        if age <= STALE_CLAIM_DAYS:
            out.append(Finding("claimed", BLOCK, f"{who_label} said they are working on it {age} day(s) ago."))
        else:
            out.append(Finding(
                "stale-claim", WARN,
                f"{who_label} claimed it {age} days ago with no assignee; ask before starting.",
            ))
    return out


def linked_pr_findings(timeline: List[Dict[str, Any]]) -> List[Finding]:
    """Look at pull requests that reference the issue (cross-referenced timeline events)."""
    out: List[Finding] = []
    seen = set()
    for event in timeline:
        if event.get("event") != "cross-referenced":
            continue
        source = (event.get("source") or {}).get("issue") or {}
        pr = source.get("pull_request")
        if not pr:
            continue
        number = source.get("number")
        if number in seen:
            continue
        seen.add(number)
        author = _login(source.get("user"))
        merged = bool(pr.get("merged_at"))
        if merged:
            # The issue is still open (closed ones are blocked elsewhere), so the merged PR
            # probably fixed part of it. Worth reading, not worth skipping.
            out.append(Finding("pr-merged", WARN, f"PR #{number} by {author} that references it was merged, but the issue is still open; it may be partly done."))
        elif source.get("state") == "open":
            out.append(Finding("pr-open", BLOCK, f"PR #{number} by {author} that references it is still open."))
        else:
            out.append(Finding("pr-closed", INFO, f"PR #{number} by {author} was closed without merging; check why."))
    abandoned = sum(1 for f in out if f.code == "pr-closed")
    if abandoned >= CROWDED_PR_COUNT:
        out.append(Finding(
            "crowded", WARN,
            f"{abandoned} PRs for this were already closed unmerged; the real problem is probably harder than it looks or undecided.",
        ))
    return out


def maintainer_findings(comments: List[Dict[str, Any]]) -> List[Finding]:
    for c in comments:
        if c.get("author_association") in MAINTAINER_ROLES and WELCOME_RE.search(c.get("body") or ""):
            return [Finding("maintainer-welcome", GOOD, f"{_login(c.get('user'))} (maintainer) invited a PR.")]
    return []


def freshness_findings(issue: Dict[str, Any], now: datetime) -> List[Finding]:
    updated = issue.get("updated_at")
    if not updated:
        return []
    age = _days_between(parse_time(updated), now)
    if age > STALE_ISSUE_DAYS:
        return [Finding("stale", INFO, f"No activity for {age} days; the problem may have changed.")]
    return []


def analyse_issue(
    issue: Dict[str, Any],
    comments: List[Dict[str, Any]],
    timeline: List[Dict[str, Any]],
    now: Optional[datetime] = None,
) -> List[Finding]:
    now = now or datetime.now(timezone.utc)
    findings: List[Finding] = []
    findings += state_findings(issue)
    findings += label_findings(issue)
    findings += claim_findings(issue, comments, now)
    findings += linked_pr_findings(timeline)
    findings += maintainer_findings(comments)
    findings += freshness_findings(issue, now)
    return findings


def verdict(findings: Iterable[Finding]) -> str:
    """SKIP if anything blocks, CAUTION if anything warns, otherwise GO."""
    severities = {f.severity for f in findings}
    if BLOCK in severities:
        return "SKIP"
    if WARN in severities:
        return "CAUTION"
    return "GO"


def summarise_contributions(items: Iterable[Dict[str, Any]], now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Turn search results (your open PRs/issues elsewhere) into one row each.

    `quiet_days` is how long nobody has touched the thread; a PR that is quiet
    for weeks usually needs a polite nudge or a rebase.
    """
    now = now or datetime.now(timezone.utc)
    rows: List[Dict[str, Any]] = []
    for item in items:
        url = item.get("repository_url", "")
        repo = "/".join(url.rstrip("/").split("/")[-2:]) if url else "?"
        rows.append({
            "repo": repo,
            "number": item.get("number"),
            "kind": "PR" if item.get("pull_request") else "issue",
            "title": item.get("title", ""),
            "draft": bool(item.get("draft")),
            "comments": item.get("comments", 0),
            "age_days": _days_between(parse_time(item["created_at"]), now),
            "quiet_days": _days_between(parse_time(item["updated_at"]), now),
        })
    rows.sort(key=lambda r: (r["repo"], r["number"] or 0))
    return rows
