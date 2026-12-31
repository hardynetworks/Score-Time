"""
Which Score Time version is installed, and what's the newest one on GitHub.

There are no version numbers to bump: a version is a commit on `main`, shown as
its date and title. One GitHub request (the newest 100 commits) names both the
newest version and older installed ones, and is cached for every user.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("scoretime.versions")

REPO, BRANCH = "hardynetworks/score-time", "main"
UA = "ScoreTime"
SHA = re.compile(r"^[0-9a-f]{40}$")
CACHE_SECONDS = 300
FRESH_SECONDS = 90         # "check now" can skip the cache this often (GitHub allows 60 requests an hour)
MAX_CHANGES = 8


def git_head(git_dir: Path) -> str:
    """The commit a .git folder has checked out, without needing git ("" = unknown)."""
    try:
        head = (git_dir / "HEAD").read_text().strip()
        if head.startswith("ref: "):
            ref = head[5:]
            if (git_dir / ref).is_file():
                head = (git_dir / ref).read_text().strip()
            else:
                head = next((ln.split()[0] for ln in (git_dir / "packed-refs").read_text().splitlines()
                             if ln.endswith(" " + ref)), "")
        return head if SHA.match(head) else ""
    except (OSError, UnicodeDecodeError):
        return ""


def _title(message: str) -> str:
    """A merge commit's title is the pull request's, on the line after "Merge pull request #44 ..."."""
    lines = [ln.strip() for ln in message.splitlines() if ln.strip()] or [""]
    if lines[0].startswith("Merge pull request ") and len(lines) > 1:
        return lines[1][:120]
    return lines[0][:120]


def fetch_commits() -> list[dict[str, Any]]:
    """Newest first: [{sha, date, title, parent}]"""
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/commits?sha={BRANCH}&per_page=100",
                                 headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        raw = json.loads(r.read().decode())
    return [{"sha": c["sha"], "date": c["commit"]["committer"]["date"], "title": _title(c["commit"]["message"]),
             "parent": c["parents"][0]["sha"] if c["parents"] else ""} for c in raw]


class Versions:
    def __init__(self, fetch: Callable[[], list[dict[str, Any]]] = fetch_commits):
        self.fetch = fetch
        self._lock = threading.Lock()
        self._commits: list[dict[str, Any]] = []
        self._tried = 0.0
        self.checked: float | None = None      # last time GitHub answered
        self.ok = False                        # whether the last try worked

    def refresh(self, fresh: bool = False) -> None:
        with self._lock:
            now = time.time()
            if now - self._tried < (FRESH_SECONDS if fresh else CACHE_SECONDS):
                return
            self._tried = now
            try:
                self._commits = self.fetch() or self._commits
                self.checked, self.ok = now, True
            except Exception as e:
                log.warning("couldn't get the newest version from GitHub: %s", e)
                self.ok = False

    def latest(self) -> dict[str, Any] | None:
        return self._out(self._commits[0]) if self._commits else None

    @staticmethod
    def _out(c: dict[str, Any]) -> dict[str, Any]:
        return {k: c[k] for k in ("sha", "date", "title")}

    def describe(self, sha: str) -> dict[str, Any] | None:
        """An installed version: its date and title if known, whether it's the newest, and what it's missing.

        is_latest is None when GitHub hasn't answered, so nothing claims to be up to date on a guess.
        """
        if not SHA.match(sha or ""):
            return None
        by_sha = {c["sha"]: c for c in self._commits}
        out = self._out(by_sha[sha]) if sha in by_sha else {"sha": sha, "date": None, "title": ""}
        out["is_latest"] = sha == self._commits[0]["sha"] if self._commits else None
        # Walk main from the newest version back to this one. None = not found, so it's old or from a test branch.
        missing, cur = [], self._commits[0] if self._commits else None
        while cur and cur["sha"] != sha:
            missing.append(cur["title"])
            cur = by_sha.get(cur["parent"])
        out["behind"] = len(missing) if cur else None
        out["missing"] = missing[:MAX_CHANGES] if cur else []
        return out
