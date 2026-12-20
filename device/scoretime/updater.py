"""
Software updates from GitHub.

The heavy lifting is /usr/local/bin/scoretime-update (device/setup/scoretime-update),
which runs as its own systemd unit (scoretime-update.service) so it can restart
this service when it's done. This module only decides *when* to start it and
reports the result to the server, so the app can show it under Settings:

  - "Check for updates now" in the app sets settings.update_request; the board
    starts a check (and installs anything new) on its next poll.
  - Automatic updates (settings.auto_update, on by default) check once a night
    between 2 and 5 AM when no game is live, or after 2 days without a check
    whenever no game is live (for boards that are unplugged at night).
"""
from __future__ import annotations

import json
import logging
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("scoretime.updater")

UPDATER = Path("/usr/local/bin/scoretime-update")
VERSION_FILE = Path("/opt/scoretime/VERSION")
STATUS_FILE = Path("/var/lib/scoretime/update-status.json")
HANDLED_FILE = Path("/var/lib/scoretime/update-request-handled")

NIGHT_HOURS = range(2, 5)            # 2:00-4:59 local time
NIGHTLY_GAP = 20 * 3600              # at most one automatic check per night
OVERDUE = 48 * 3600                  # no check for 2 days -> check whenever no game is live
REPORT_EVERY = 3600


def read_version(path: Path = VERSION_FILE) -> str:
    try:
        return path.read_text().split()[0][:40]
    except (OSError, IndexError):
        return ""


def read_status(path: Path = STATUS_FILE) -> dict[str, Any]:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def should_auto_check(settings: dict, status: dict, now: float, local: datetime, live: bool) -> bool:
    if settings.get("auto_update", True) is False or live:
        return False
    if status.get("state") in ("checking", "updating"):
        return False
    since = now - float(status.get("checked") or 0)
    if local.hour in NIGHT_HOURS and since > NIGHTLY_GAP:
        return True
    return since > OVERDUE


class Updater:
    def __init__(self, post_status: Callable[[dict], Any], *, updater: Path = UPDATER,
                 version_file: Path = VERSION_FILE, status_file: Path = STATUS_FILE,
                 handled_file: Path = HANDLED_FILE, start: Callable[[], None] | None = None):
        self.post_status = post_status
        self.updater, self.version_file = updater, version_file
        self.status_file, self.handled_file = status_file, handled_file
        self._start = start or self._start_unit
        self._last_report: tuple | None = None
        self._last_report_at = 0.0
        self._started_at = 0.0

    @property
    def available(self) -> bool:
        return self.updater.exists()

    def _handled(self) -> float:
        try:
            return float(self.handled_file.read_text().strip() or 0)
        except (OSError, ValueError):
            return 0.0

    def _start_unit(self) -> None:
        subprocess.run(["systemctl", "start", "--no-block", "scoretime-update.service"], check=False, timeout=15)

    def start(self, reason: str) -> None:
        log.info("starting software update check (%s)", reason)
        self._started_at = time.time()
        self._start()

    def tick(self, settings: dict, live: bool, local: datetime, now: float | None = None) -> None:
        """Called after each successful poll of a linked board."""
        now = time.time() if now is None else now
        status = read_status(self.status_file)
        if self.available and now - self._started_at > 600:
            req = float(settings.get("update_request") or 0)
            if req > self._handled():
                try:
                    self.handled_file.parent.mkdir(parents=True, exist_ok=True)
                    self.handled_file.write_text(f"{req}\n")
                except OSError as e:
                    log.warning("can't save update request: %s", e)
                self.start("requested in the app")
            elif should_auto_check(settings, status, now, local, live):
                self.start("automatic")
        self.report(status, now)

    def report(self, status: dict, now: float) -> None:
        body = {"version": read_version(self.version_file), "update_state": str(status.get("state", ""))[:20],
                "latest": str(status.get("latest", ""))[:40], "checked": status.get("checked"),
                "error": str(status.get("error", ""))[:200], "can_update": self.available}
        key = tuple(sorted(body.items(), key=lambda kv: kv[0]))
        if key == self._last_report and now - self._last_report_at < REPORT_EVERY:
            return
        try:
            self.post_status(body)
            self._last_report, self._last_report_at = key, now
        except Exception as e:          # older servers don't have the endpoint yet
            log.debug("status report failed: %s", e)
            self._last_report_at = now
            self._last_report = key
