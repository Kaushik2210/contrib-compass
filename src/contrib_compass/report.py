"""Turn findings into text or JSON. ASCII only so Windows consoles never choke."""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional

from .signals import BLOCK, GOOD, INFO, WARN, Finding, verdict

MARKS = {BLOCK: "[x]", WARN: "[!]", INFO: "[i]", GOOD: "[+]"}
COLOURS = {BLOCK: "31", WARN: "33", INFO: "36", GOOD: "32"}
VERDICT_COLOURS = {"SKIP": "31", "CAUTION": "33", "GO": "32"}
ORDER = {BLOCK: 0, WARN: 1, INFO: 2, GOOD: 3}


def use_colour(stream=None) -> bool:
    stream = stream or sys.stdout
    return stream.isatty() and "NO_COLOR" not in os.environ


def _paint(text: str, code: str, colour: bool) -> str:
    return f"\033[{code}m{text}\033[0m" if colour else text


def render_check(title: str, findings: List[Finding], colour: bool = False) -> str:
    result = verdict(findings)
    lines = [f"{title}", f"Verdict: {_paint(result, VERDICT_COLOURS[result], colour)}"]
    for f in sorted(findings, key=lambda f: ORDER[f.severity]):
        lines.append(f"  {_paint(MARKS[f.severity], COLOURS[f.severity], colour)} {f.message}")
    if not findings:
        lines.append("  [+] No red flags found.")
    return "\n".join(lines)


def check_as_json(title: str, findings: List[Finding]) -> Dict[str, Any]:
    return {"issue": title, "verdict": verdict(findings), "findings": [f.as_dict() for f in findings]}


def render_scan(rows: List[Dict[str, Any]], colour: bool = False) -> str:
    """rows: {'number', 'title', 'verdict', 'reasons': [str]}"""
    if not rows:
        return "No matching open, unassigned issues."
    lines = []
    for row in rows:
        tag = _paint(f"{row['verdict']:<7}", VERDICT_COLOURS[row["verdict"]], colour)
        lines.append(f"{tag} #{row['number']:<6} {row['title'][:70]}")
        for reason in row["reasons"][:2]:
            lines.append(f"          {reason}")
    return "\n".join(lines)


def dump_json(data: Any, stream: Optional[Any] = None) -> None:
    (stream or sys.stdout).write(json.dumps(data, indent=2) + "\n")


def render_status(rows: List[Dict[str, Any]], login: str) -> str:
    if not rows:
        return f"{login} has no open PRs or issues in other people's repositories."
    lines = [f"{login}: {len(rows)} open item(s) in other people's repositories"]
    current = None
    for row in rows:
        if row["repo"] != current:
            current = row["repo"]
            lines.append(f"\n{current}")
        flags = []
        if row["draft"]:
            flags.append("draft")
        if row["quiet_days"] >= 14:
            flags.append(f"quiet {row['quiet_days']}d: consider a polite nudge")
        extra = f"  [{'; '.join(flags)}]" if flags else ""
        lines.append(
            f"  {row['kind']:<5} #{row['number']:<6} {row['title'][:55]}  "
            f"({row['age_days']}d old, {row['comments']} comment(s)){extra}"
        )
    return "\n".join(lines)
