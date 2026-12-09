"""A small, polite GitHub REST client built on the standard library."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

API = "https://api.github.com"
MAX_SECONDARY_WAIT = 90


class GitHubError(Exception):
    pass


class RateLimited(GitHubError):
    def __init__(self, reset_at: Optional[int], message: str):
        super().__init__(message)
        self.reset_at = reset_at


def find_token() -> Optional[str]:
    """GH_TOKEN / GITHUB_TOKEN, else whatever the `gh` CLI is logged in with."""
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    gh = shutil.which("gh")
    if gh:
        try:
            done = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return None
        token = done.stdout.strip()
        if done.returncode == 0 and token:
            return token
    return None


_REF_URL = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)/issues/(\d+)")
_REF_SHORT = re.compile(r"^([\w.-]+)/([\w.-]+)#(\d+)$")


def parse_issue_ref(ref: str) -> Tuple[str, str, int]:
    """Accept https://github.com/o/r/issues/N or o/r#N."""
    ref = ref.strip()
    match = _REF_URL.search(ref) or _REF_SHORT.match(ref)
    if not match:
        raise ValueError(f"Not an issue reference: {ref!r} (use owner/repo#123 or an issue URL)")
    return match.group(1), match.group(2), int(match.group(3))


def parse_repo_ref(ref: str) -> Tuple[str, str]:
    match = re.search(r"(?:github\.com/)?([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", ref.strip())
    if not match:
        raise ValueError(f"Not a repository reference: {ref!r} (use owner/repo)")
    return match.group(1), match.group(2)


class Client:
    def __init__(self, token: Optional[str] = None, sleep=time.sleep):
        self.token = token
        self._sleep = sleep

    def _request(self, url: str, accept: str = "application/vnd.github+json") -> Tuple[bytes, Dict[str, str]]:
        headers = {"Accept": accept, "User-Agent": "contrib-compass", "X-GitHub-Api-Version": "2022-11-28"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        retried = False
        while True:
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as resp:
                    return resp.read(), {k.lower(): v for k, v in resp.headers.items()}
            except urllib.error.HTTPError as err:
                low = {k.lower(): v for k, v in err.headers.items()}
                body = err.read().decode("utf-8", "replace")
                if err.code in (403, 429):
                    wait = self._secondary_wait(low)
                    if wait is not None and not retried and wait <= MAX_SECONDARY_WAIT:
                        retried = True
                        self._sleep(wait)
                        continue
                    if low.get("x-ratelimit-remaining") == "0" or "rate limit" in body.lower():
                        reset = int(low["x-ratelimit-reset"]) if low.get("x-ratelimit-reset") else None
                        raise RateLimited(reset, "GitHub rate limit reached." + (
                            "" if self.token else " Log in with `gh auth login` or set GH_TOKEN for a much higher limit."))
                if err.code == 404:
                    raise GitHubError("404") from err
                raise GitHubError(f"GitHub returned HTTP {err.code}: {body[:200]}") from err
            except urllib.error.URLError as err:
                raise GitHubError(f"Network error: {err.reason}") from err

    @staticmethod
    def _secondary_wait(headers: Dict[str, str]) -> Optional[int]:
        if headers.get("retry-after", "").isdigit():
            return int(headers["retry-after"])
        return None

    def get_json(self, path: str) -> Any:
        body, _ = self._request(API + path)
        return json.loads(body)

    def get_paged(self, path: str, limit: int = 100) -> List[Any]:
        """Follow Link: rel=next until `limit` items are collected."""
        out: List[Any] = []
        url = API + path + ("&" if "?" in path else "?") + "per_page=100"
        while url and len(out) < limit:
            body, headers = self._request(url)
            out.extend(json.loads(body))
            match = re.search(r'<([^>]+)>;\s*rel="next"', headers.get("link", ""))
            url = match.group(1) if match else ""
        return out[:limit]

    def get_text_file(self, owner: str, repo: str, path: str) -> Optional[str]:
        try:
            body, _ = self._request(
                f"{API}/repos/{owner}/{repo}/contents/{path}", accept="application/vnd.github.raw+json")
        except GitHubError as err:
            if str(err) == "404":
                return None
            raise
        return body.decode("utf-8", "replace")

    def login(self) -> str:
        return self.get_json("/user")["login"]

    def my_open_contributions(self, login: str) -> List[Dict[str, Any]]:
        """Open PRs and issues by `login` in repositories they do not own."""
        from urllib.parse import quote

        query = quote(f"author:{login} state:open -user:{login}")
        return self.get_json(f"/search/issues?q={query}&per_page=100&sort=updated")["items"]

    # Convenience wrappers -------------------------------------------------

    def issue(self, owner: str, repo: str, number: int) -> Dict[str, Any]:
        return self.get_json(f"/repos/{owner}/{repo}/issues/{number}")

    def comments(self, owner: str, repo: str, number: int) -> List[Dict[str, Any]]:
        return self.get_paged(f"/repos/{owner}/{repo}/issues/{number}/comments", limit=300)

    def timeline(self, owner: str, repo: str, number: int) -> List[Dict[str, Any]]:
        return self.get_paged(f"/repos/{owner}/{repo}/issues/{number}/timeline", limit=300)

    def open_issues(self, owner: str, repo: str, label: Optional[str], limit: int) -> List[Dict[str, Any]]:
        from urllib.parse import quote

        query = "state=open&assignee=none&sort=updated"
        if label:
            query += "&labels=" + quote(label)
        items = self.get_paged(f"/repos/{owner}/{repo}/issues?{query}", limit=limit * 3)
        return [i for i in items if "pull_request" not in i][:limit]

    def policy_texts(self, owner: str, repo: str) -> Dict[str, str]:
        from .policy import POLICY_FILES

        texts: Dict[str, str] = {}
        for path in POLICY_FILES:
            text = self.get_text_file(owner, repo, path)
            if text:
                texts[path] = text
        return texts
