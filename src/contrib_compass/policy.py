"""Read a repository's contribution rules out of its docs."""

from __future__ import annotations

import re
from typing import Dict, List

from .signals import BLOCK, INFO, WARN, Finding

# Files worth fetching, in priority order.
POLICY_FILES = (
    "CONTRIBUTING.md",
    ".github/CONTRIBUTING.md",
    "docs/CONTRIBUTING.md",
    "AI_POLICY.md",
    "docs/AI_POLICY.md",
    "AGENTS.md",
    "README.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
)

CLOSED_RE = re.compile(
    r"(?:not (?:currently )?(?:open (?:for|to)|accepting) (?:external |outside )?(?:contributions?|pull requests?|prs?)"
    r"|(?:no longer|not) accept(?:ing)? (?:external |outside )?(?:contributions?|pull requests?|prs?)"
    r"|closed (?:to|for) (?:external )?contributions?"
    r"|contributions? (?:are )?(?:currently )?closed)",
    re.IGNORECASE,
)
AI_BAN_RE = re.compile(
    r"(?:(?:do not|don't|will not|won't|not) (?:accept|allow|permit|take)\b[^.\n]{0,60}"
    r"(?:ai|llm)[- ](?:generated|written|assisted)"
    r"|(?:ai|llm)[- ]generated (?:code|contributions?|prs?|pull requests?)[^.\n]{0,40}(?:are |is )?(?:not (?:allowed|accepted|permitted)|prohibited|banned))",
    re.IGNORECASE,
)
AI_RULES_RE = re.compile(
    r"(?:\b(?:ai|llm|copilot|chatgpt|claude|generative)\b[^.\n]{0,80}\b(?:polic|disclos|declar|assist|generat|attribut)\w*"
    r"|\b(?:disclos|declar)\w*[^.\n]{0,60}\b(?:ai|llm)\b)",
    re.IGNORECASE,
)
DCO_RE = re.compile(r"(?:signed-off-by|\bdco\b|git commit (?:-s|--signoff)|developer certificate of origin)", re.IGNORECASE)
CLA_RE = re.compile(r"(?:contributor licen[sc]e agreement|\bcla\b)", re.IGNORECASE)
ISSUE_FIRST_RE = re.compile(
    r"(?:(?:open|file|create|raise) (?:an )?issue (?:first|before)|discuss[^.\n]{0,50}before (?:sending|opening|submitting|you (?:open|send|submit))"
    r"|(?:talk|check) (?:to|with) (?:us|the maintainers) before)",
    re.IGNORECASE,
)
ASSIGN_FIRST_RE = re.compile(
    r"(?:wait (?:to be|for) assign|(?:ask|comment)[^.\n]{0,40}(?:to be )?assigned|do not start (?:work|working)[^.\n]{0,40}assign)",
    re.IGNORECASE,
)
PR_LIMIT_RE = re.compile(
    r"\b(\d+|one|two|three|a single)\s+(?:open\s+)?(?:pull requests?|prs?)\b[^.\n]{0,40}\b(?:at a time|open at once|open at the same time|per (?:new )?contributor)",
    re.IGNORECASE,
)
PR_LIMIT_ALT_RE = re.compile(
    r"\b(?:limit|cap|maximum|max)\b[^.\n]{0,60}\b(?:open )?(?:pull requests?|prs?)\b[^.\n]{0,60}\bnew contributors?\b",
    re.IGNORECASE,
)


def _first_match_file(texts: Dict[str, str], regex: "re.Pattern[str]") -> str:
    for name, body in texts.items():
        if regex.search(body):
            return name
    return ""


def scan_policy(texts: Dict[str, str]) -> List[Finding]:
    """texts maps a repository file name to its content."""
    out: List[Finding] = []

    where = _first_match_file(texts, CLOSED_RE)
    if where:
        out.append(Finding("repo-closed", BLOCK, f"{where} says the project is not open to outside contributions."))

    where = _first_match_file(texts, AI_BAN_RE)
    if where:
        out.append(Finding("ai-banned", BLOCK, f"{where} prohibits AI-generated contributions."))
    else:
        # Skip the README: product blurbs such as "AI-native" are not contribution rules.
        ai_file = _first_match_file({n: b for n, b in texts.items() if n != "README.md"}, AI_RULES_RE)
        if ai_file or any("ai_policy" in n.lower() for n in texts):
            ai_file = ai_file or next(n for n in texts if "ai_policy" in n.lower())
            out.append(Finding(
                "ai-rules", WARN,
                f"{ai_file} has rules about AI-assisted work (usually: disclose it and understand every line). Read it first.",
            ))

    where = _first_match_file(texts, PR_LIMIT_RE) or _first_match_file(texts, PR_LIMIT_ALT_RE)
    if where:
        out.append(Finding("pr-limit", WARN, f"{where} limits how many PRs a new contributor can have open."))

    where = _first_match_file(texts, ASSIGN_FIRST_RE)
    if where:
        out.append(Finding("assign-first", WARN, f"{where} asks you to get assigned before starting."))

    where = _first_match_file(texts, ISSUE_FIRST_RE)
    if where:
        out.append(Finding("issue-first", INFO, f"{where} asks for an issue or discussion before a PR."))

    where = _first_match_file(texts, DCO_RE)
    if where:
        out.append(Finding("dco", INFO, f"{where} mentions sign-off (DCO): commit with `git commit -s`."))

    where = _first_match_file(texts, CLA_RE)
    if where:
        out.append(Finding("cla", INFO, f"{where} mentions a Contributor License Agreement; expect a bot to ask you to sign."))

    return out
