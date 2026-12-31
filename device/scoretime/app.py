"""
Main display service.

  python -m scoretime --sim               # terminal simulator, offline demo data
  python -m scoretime --sim --source espn # simulator with real ESPN scores
  python -m scoretime --sim --source cloud --server http://localhost:8000
  sudo python -m scoretime                # real panels, settings from config.json

A data thread fetches games; the render loop scrolls them at a fixed FPS.
"""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
import re
import logging
import os
import platform
import secrets
import threading
import time
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import demo_data  # from shared/
import espn       # from shared/
import logos as logos_mod  # from shared/
from PIL import Image

from . import anims
from . import alerts as alerts_mod
from . import countdown as countdown_mod
from . import golf as golf_mod
from . import render
from . import splash
from . import tuning
from . import updater as updater_mod

log = logging.getLogger("scoretime")

DEFAULT_CONFIG = {
    "source": "cloud",                         # cloud | espn | demo
    "server_url": "https://score.hardynetworks.net",
    "state_file": "/var/lib/scoretime/device.json",
    "wifi_state_file": "/run/scoretime/wifi_state",
    "timezone": None,                          # None = system tz
    "fps": 40,
    "scroll_px_per_frame": 1,
    "poll_seconds": 15,
    # used only for source = espn | demo (cloud mode gets this from the app)
    "selection": {
        "leagues": {"nfl": {"mode": "all"}, "nba": {"mode": "all"}, "mlb": {"mode": "all"},
                    "nhl": {"mode": "all"}, "epl": {"mode": "all"}, "ncaaf": {"mode": "all"}},
        "pinned": [], "hide_final": False,
    },
    "hardware": {
        "rows": 32, "cols": 64, "chain_length": 3, "parallel": 1,
        "hardware_mapping": "regular", "gpio_slowdown": 4, "brightness": 70,
        "pwm_lsb_nanoseconds": 130, "panel_type": "", "rgb_sequence": "RGB",
    },
}


def load_config(path: str | None) -> dict[str, Any]:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if path and os.path.exists(path):
        with open(path) as f:
            text = f.read()
        try:
            user = json.loads(text)
        except json.JSONDecodeError:
            # most hand-edit mistakes are a trailing comma before } or ]
            try:
                user = json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
                log.warning("%s has a trailing comma; ignoring it", path)
            except json.JSONDecodeError as e:
                log.error("%s is not valid JSON (line %d: %s); using default settings", path, e.lineno, e.msg)
                cfg["config_error"] = f"LINE {e.lineno}"
                user = {}
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    return cfg


TOKEN_ALPHABET = "ACDEFHJKLMNPQRTUVWXY34679"


def new_claim_token() -> str:
    return "".join(secrets.choice(TOKEN_ALPHABET) for _ in range(12))


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def hardware_id() -> str:
    """Stable per-board id (Pi CPU serial), falls back to MAC."""
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("Serial"):
                return "pi-" + line.split(":")[1].strip()
    except OSError:
        pass
    return "mac-%012x" % uuid.getnode()


# --------------------------------------------------------------------------- #
# Shared state between data thread and render loop
# --------------------------------------------------------------------------- #
COLOR_TEST_SECONDS = 20


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.games: list[dict] = []
        self.mode = "loading"            # loading | games | pair | wifi_setup | error
        self.pair_code = ""
        self.link_url = ""
        self.message = ""
        self.settings: dict[str, Any] = {"brightness": None, "speed": 1, "timezone": None}
        self.version = 0                 # bumps whenever the strip must be rebuilt
        self.alert_queue: list[dict] = []
        self.idle: dict[str, Any] | None = None   # between-games cards (next games, standings, weather)
        self.messages: list[dict] = []   # saved custom messages (scroll with the games)
        self.players: list[dict] = []    # favorite player stat lines
        self.ticker: list[dict] = []     # stock / crypto quotes
        self.fantasy: dict | None = None # Sleeper league matchups
        self.countdown: dict | None = None  # game day countdown: next game of a team you follow
        self.golf: dict | None = None       # golf simulator: yards to the pin and the last shot, while playing
        self.golf_at = 0.0                  # when we last heard, so a lost connection doesn't freeze the screen
        self.test_countdown: dict | None = None  # --test-countdown: wins over the server's
        self._kicked_off: set[str] = set()  # games whose kickoff animation already played
        self.color_test_until = 0.0      # show the color test pattern after the color order changes
        self.flicker_test_until = 0.0    # show the flicker test pattern (after a display change or on request)
        self._settings_seen = False
        self._snapshot: dict[str, tuple] = {}
        self._shown_msgs: set[str] = set()

    def take_messages(self, msgs: list[dict]) -> list[dict]:
        """Queue each "show now" message once; return the ones that stay in the scroll."""
        fresh = [m for m in msgs if not m.get("repeat") and m.get("id") not in self._shown_msgs and m.get("text")]
        with self.lock:
            for m in fresh[:3]:
                self._shown_msgs.add(m["id"])
                self.alert_queue.append({"kind": "msg", "text": m["text"], "color": m.get("color"),
                                         "seconds": render.announce_seconds(m["text"])})
        return [m for m in msgs if m.get("repeat")]

    def set_games(self, games: list[dict], **kw):
        """Update games and queue alerts for scoring plays since the last poll."""
        new_settings = kw.get("settings") or self.settings
        found, snap = alerts_mod.detect(self._snapshot, games, new_settings.get("alert_scope") or alerts_mod.DEFAULT_SCOPE)
        self._snapshot = snap
        enabled = new_settings.get("alerts", True) is not False
        with self.lock:
            if enabled:
                self.alert_queue.extend(found[:3])
            # changed in the app (not at boot): show the color test so the user can check it
            if self._settings_seen and new_settings.get("color_order") != self.settings.get("color_order"):
                self.color_test_until = time.time() + COLOR_TEST_SECONDS
            # "Show test pattern" in the app
            new_test = (new_settings.get("display") or {}).get("test")
            if self._settings_seen and new_test and new_test != (self.settings.get("display") or {}).get("test"):
                self.flicker_test_until = time.time() + tuning.TEST_SECONDS
            self._settings_seen = True
        self.update(mode="games", games=games, **kw)

    def set_golf(self, golf: dict | None) -> None:
        """Not part of `version`: golf draws every frame and never rebuilds the scores."""
        with self.lock:
            # the slower feed can come in with news from before what golf_tick already brought
            if golf and self.golf and golf.get("seq", 0) < self.golf.get("seq", 0):
                return
            self.golf, self.golf_at = golf, time.time()

    def update(self, **kw):
        with self.lock:
            changed = False
            for k, v in kw.items():
                if getattr(self, k) != v:
                    setattr(self, k, v)
                    changed = True
            if changed:
                self.version += 1


def _http_json(url: str, method="GET", body: dict | None = None, headers: dict | None = None, timeout=10):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


class CloudSource:
    """Registers with the backend, shows a pair code, then pulls the user's feed."""

    def __init__(self, cfg, state: State):
        self.cfg, self.state = cfg, state
        self.server = cfg["server_url"].rstrip("/")
        self.creds_path = Path(cfg["state_file"])
        self.creds = json.loads(self.creds_path.read_text()) if self.creds_path.exists() else None
        self.updater = updater_mod.Updater(self._post_status)
        self.delay = DelayBuffer()
        self._latest: dict | None = None      # newest feed from the server
        self._shown: dict | None = None       # the (delayed) feed the board is showing
        self._next_fetch = 0.0
        self.golf_on = threading.Event()      # somebody is playing: golf_loop asks every second

    def _headers(self) -> dict:
        return {"X-Device-Id": self.creds["device_id"], "X-Device-Secret": self.creds["device_secret"]}

    def _post_status(self, body: dict) -> None:
        _http_json(f"{self.server}/api/device/status", "POST", body, headers=self._headers())

    def _local_now(self, settings: dict) -> datetime:
        name = settings.get("timezone") or self.cfg.get("timezone")
        try:
            return datetime.now(ZoneInfo(name)) if name else datetime.now()
        except Exception:
            return datetime.now()

    def _save(self):
        self.creds_path.parent.mkdir(parents=True, exist_ok=True)
        self.creds_path.write_text(json.dumps(self.creds))
        os.chmod(self.creds_path, 0o600)

    def _register(self):
        # The claim token is what the QR code carries; the server only ever gets its hash.
        token = new_claim_token()
        r = _http_json(f"{self.server}/api/device/register", "POST",
                       {"hardware_id": hardware_id(), "model": platform.machine(), "claim_hash": sha256(token)})
        self.creds = {"device_id": r["device_id"], "device_secret": r["device_secret"], "claim_token": token}
        self._save()

    def poll(self) -> float:
        if not self.creds:
            self._register()
        try:
            feed = _http_json(f"{self.server}/api/device/feed", headers={
                "X-Device-Id": self.creds["device_id"], "X-Device-Secret": self.creds["device_secret"]})
        except urllib.error.HTTPError as e:
            if e.code == 401:              # server forgot us (e.g. wiped DB) -> re-register
                self.creds = None
                return 1
            raise
        if not feed.get("paired"):
            if not feed.get("has_claim") or not self.creds.get("claim_token"):
                # e.g. removed from an account: make a fresh QR token
                self.creds["claim_token"] = new_claim_token()
                _http_json(f"{self.server}/api/device/claim-hash", "POST", {"claim_hash": sha256(self.creds["claim_token"])},
                           headers={"X-Device-Id": self.creds["device_id"], "X-Device-Secret": self.creds["device_secret"]})
                self._save()
            link = (feed.get("link_base") or self.server + "/L/") + self.creds["claim_token"]
            self.state.update(mode="pair", pair_code=feed.get("pair_code", ""), link_url=link)
        else:
            settings = feed.get("settings") or {}
            shown = self.delay.push(feed, stream_delay(settings))
            self._latest = feed
            self._golf(feed.get("golf"))
            if shown is not None:
                self._apply(shown, feed)
            elif self._shown is not None:
                # nothing new is due yet: keep the delayed scores, but settings and messages go live now
                self._apply(self._shown, feed)
            else:
                self.state.update(settings=settings)     # first poll with a delay: logo stays up meanwhile
            try:
                live = any(g.get("state") == "in" for g in feed.get("games", []))
                self.updater.tick(settings, live, self._local_now(settings))
            except Exception as e:
                log.warning("update check skipped: %s", e)
        self._next_fetch = time.time() + float(feed.get("poll_seconds", self.cfg["poll_seconds"]))
        return self._wait()

    def _golf(self, golf: dict | None) -> None:
        self.state.set_golf(golf)
        self.golf_on.set() if golf else self.golf_on.clear()

    def golf_tick(self) -> float:
        """Shots should show right away, so golf skips the stream delay and the slower feed. The
        server answers when something changes. Returns the seconds to wait before asking again."""
        seq = (self.state.golf or {}).get("seq", 0)
        golf = _http_json(f"{self.server}/api/device/golf?since={seq}&wait={GOLF_WAIT_SECONDS}",
                          headers=self._headers(), timeout=GOLF_WAIT_SECONDS + 5).get("golf")
        self._golf(golf)
        return 0.05 if golf and "seq" in golf else GOLF_POLL_SECONDS

    def _apply(self, shown: dict, latest: dict) -> None:
        """Scores and everything that comes with them (alerts, player stats, fantasy points, between-games
        cards, market ticker) from the delayed feed; settings and messages from the latest one."""
        self._shown = shown
        self.state.set_games(shown.get("games", []), settings=latest.get("settings", self.state.settings),
                             idle=shown.get("idle"), messages=self.state.take_messages(latest.get("messages") or []),
                             players=shown.get("players") or [], ticker=shown.get("ticker") or [], fantasy=shown.get("fantasy"),
                             # a start time can't spoil anything: the countdown runs on the real clock
                             countdown=latest.get("countdown"))

    def _wait(self) -> float:
        """Seconds until the next thing to do: fetch the feed, or show a delayed one."""
        until = self._next_fetch - time.time()
        due = self.delay.next_due()
        if due is not None:
            until = min(until, due - time.time())
        return max(0.2, until)

    def tick(self) -> float:
        """Called by the data loop: fetch when it's time, otherwise show delayed scores that are due."""
        if time.time() >= self._next_fetch or self._latest is None:
            return self.poll()
        shown = self.delay.due(stream_delay(self._latest.get("settings") or {}))
        if shown is not None:
            self._apply(shown, self._latest)
        return self._wait()


def stream_delay(settings: dict) -> float:
    """"Stream delay" in the app: hold scores and alerts back so the board doesn't spoil a stream."""
    v = settings.get("stream_delay")
    if v is None:
        v = DEFAULT_STREAM_DELAY
    try:
        return max(0.0, min(float(v), MAX_STREAM_DELAY))
    except (TypeError, ValueError):
        return 0.0


MAX_STREAM_DELAY = 240
DEFAULT_STREAM_DELAY = 15     # TV streams usually run 15-30 s behind ESPN's live data


class DelayBuffer:
    """Keeps each poll's feed with the time it arrived and hands it out `delay` seconds later.
    Everything game related (scores, alerts and animations, last play, win probability, player
    stats, fantasy points) comes from it, so it all runs the same time behind."""

    def __init__(self):
        self._q: deque[tuple[float, Any]] = deque()
        self._delay = 0.0

    def push(self, item: Any, delay: float, now: float | None = None) -> Any:
        now = time.time() if now is None else now
        self._q.append((now, item))
        return self.due(delay, now)

    def due(self, delay: float, now: float | None = None) -> Any:
        """The newest item at least `delay` old (dropping older ones), or None if none are due yet."""
        now = time.time() if now is None else now
        self._delay = delay
        out = None
        while self._q and now - self._q[0][0] >= delay - 0.05:
            out = self._q.popleft()[1]
        if len(self._q) > 400:                       # never grow without limit
            self._q = deque(list(self._q)[-400:])
        return out

    def next_due(self) -> float | None:
        return self._q[0][0] + self._delay if self._q else None


class LocalSource:
    """Fetches ESPN directly (or demo data) using the selection in config.json."""

    def __init__(self, cfg, state: State, demo: bool):
        self.cfg, self.state, self.demo = cfg, state, demo
        self.cache = espn.ScoreCache()

    def poll(self) -> float:
        sel = self.cfg["selection"]
        leagues = [k for k, v in sel.get("leagues", {}).items() if v.get("mode", "off") != "off"]
        fl = (sel.get("focus") or {}).get("league")
        if fl in espn.LEAGUES and fl not in leagues:
            leagues.append(fl)
        all_games = {}
        for lg in leagues:
            try:
                if self.demo:
                    all_games[lg] = espn.normalize_scoreboard(lg, demo_data.raw_scoreboard(lg))
                else:
                    all_games[lg] = self.cache.games(lg)
            except Exception as e:  # one bad league shouldn't blank the board
                log.warning("fetch %s failed: %s", lg, e)
        games = espn.select_games(all_games, sel)
        if len(games) == 1 and "focus_team" in games[0] and games[0]["state"] != "pre":
            try:
                ex = demo_data.extras(games[0]) if self.demo else self.cache.summary(games[0]["league"], games[0])
                games[0] = {**games[0], "extras": ex}
            except Exception as e:
                log.warning("game summary failed: %s", e)
        self.state.set_games(games, countdown=self._countdown(sel, games))
        live = any(g["state"] == "in" for g in games)
        return 5 if self.demo or live else self.cfg["poll_seconds"]

    def _countdown(self, sel: dict, games: list[dict]) -> dict | None:
        """Next game of a followed team (from ESPN; demo data has no schedules)."""
        if self.demo or self.cfg.get("countdown", True) is False:
            return None
        teams = [(lg, str(t)) for lg, v in (sel.get("leagues") or {}).items()
                 if lg in espn.LEAGUES and v.get("mode") == "teams" for t in v.get("teams") or []]
        return espn.next_countdown(teams, games, self.cache.next_game)


def data_loop(source, state: State, stop: threading.Event):
    backoff = 5
    while not stop.is_set():
        try:
            wait = source.tick() if hasattr(source, "tick") else source.poll()
            backoff = 5
        except Exception as e:
            log.warning("poll failed: %s", e)
            if not state.games:
                state.update(mode="error", message="CAN'T REACH SERVER")
            wait = backoff
            backoff = min(backoff * 2, 120)
        stop.wait(wait)


GOLF_POLL_SECONDS = 1.0         # when the server answers right away (one that's older than this board)
GOLF_WAIT_SECONDS = 10          # how long the server may hold the question until something changes
GOLF_STALE_SECONDS = 30


def golf_loop(source: CloudSource, stop: threading.Event):
    while not stop.is_set():
        if not source.golf_on.wait(1.0):
            continue
        try:
            stop.wait(source.golf_tick())
        except Exception as e:
            log.warning("golf update failed: %s", e)
            stop.wait(3)


def read_wifi_state(path: str) -> tuple[str, str, str, str]:
    """Written by setup_portal.py: '<STATE> [ssid] [hotspot password] [note]'."""
    try:
        parts = Path(path).read_text().split() + ["", "", ""]
        return parts[0], parts[1], parts[2], parts[3]
    except (OSError, IndexError):
        return "CONNECTED", "", "", ""


# --------------------------------------------------------------------------- #
# Render loop
# --------------------------------------------------------------------------- #
class Scroller:
    def __init__(self, width: int):
        self.width = width
        self.strip: Image.Image | None = None
        self.offset = 0.0
        self.key = None

    def set_strip(self, strip, key):
        """strip: an image, or a function that makes one (only called when key changes)."""
        if key != self.key:
            self.strip = strip() if callable(strip) else strip
            self.key = key
            if self.strip.width > self.width:
                self.offset %= self.strip.width
            else:
                self.offset = 0

    def frame(self, step: float) -> Image.Image:
        s = self.strip
        out = Image.new("RGB", (self.width, 32))
        if s is None:
            return out
        if s.width <= self.width:            # fits: center it, no scrolling
            out.paste(s, ((self.width - s.width) // 2, 0))
            return out
        x = -int(self.offset)
        while x < self.width:                # tile for seamless wrap-around
            out.paste(s, (x, 0))
            x += s.width
        self.offset = (self.offset + step) % s.width
        return out


def _minutes(hhmm: str) -> int:
    h, m = (hhmm or "0:0").split(":")[:2]
    return int(h) * 60 + int(m)


def night_mode(settings: dict, now: datetime) -> str | None:
    """'dim' or 'blank' while inside the night window from the app, else None."""
    n = settings.get("night") or {}
    if n.get("mode") not in ("dim", "blank"):
        return None
    try:
        start, end, cur = _minutes(n.get("start", "23:00")), _minutes(n.get("end", "07:00")), now.hour * 60 + now.minute
    except ValueError:
        return None
    inside = start <= cur < end if start < end else (cur >= start or cur < end)   # window may cross midnight
    return n["mode"] if inside else None


def effective_brightness(settings: dict, now: datetime) -> int:
    mode = night_mode(settings, now)
    if mode == "blank":
        return 0
    if mode == "dim":
        return int((settings.get("night") or {}).get("brightness") or 15)
    return int(settings.get("brightness") or 70)


SCROLL_PPS_MIN, SCROLL_PPS_MAX = 4, 160


def scroll_px_per_s(settings: dict, cfg: dict) -> float:
    """Scroll speed in LED pixels per second. `scroll_pps` comes from the app's
    slider; older boards only have `speed` (1-4 pixels per frame at 40 fps)."""
    pps = settings.get("scroll_pps")
    if pps is None:
        pps = float(settings.get("speed") or cfg["scroll_px_per_frame"]) * 40
    return max(SCROLL_PPS_MIN, min(SCROLL_PPS_MAX, float(pps)))


COLOR_ORDERS = {"RGB", "RBG", "GRB", "GBR", "BRG", "BGR"}


def apply_color_order(img: Image.Image, order: str | None) -> Image.Image:
    """Rearrange channels for panels wired in another color order. order[i] says
    which source color the panel's i-th channel shows, e.g. "RBG" swaps green and blue."""
    if not order or order == "RGB" or order not in COLOR_ORDERS:
        return img
    ch = dict(zip("RGB", img.split()))
    return Image.merge("RGB", [ch[c] for c in order])


ROTATIONS = {0, 180}


def apply_rotation(img: Image.Image, rotate) -> Image.Image:
    """Turn the picture for boards mounted upside down (settings.rotate = 180)."""
    try:
        rotate = int(rotate or 0) % 360
    except (TypeError, ValueError):
        return img
    return img.transpose(Image.Transpose.ROTATE_180) if rotate == 180 else img


def board_rotation(state: State, saved: int, default=0) -> int:
    """The app's rotation once settings have arrived (config.json "rotate" when the
    app hasn't set one); until then the last one we saw, so the boot logo and
    setup screens are already the right way up."""
    if "rotate" in state.settings or state._settings_seen:
        try:
            r = int(state.settings.get("rotate", default) or 0) % 360
        except (TypeError, ValueError):
            r = 0
        return r if r in ROTATIONS else 0
    return saved


def _read_rotation(path: Path) -> int:
    try:
        v = int(path.read_text().strip()) % 360
        return v if v in ROTATIONS else 0
    except (OSError, ValueError):
        return 0


def _save_rotation(path: Path, rotate: int) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(rotate))
    except OSError as e:
        log.warning("couldn't save rotation: %s", e)


def board_color_order(state: State, saved: str | None) -> str | None:
    """The app's color order once settings have arrived; until then the last one
    we saw, so the boot logo already shows in the right colors."""
    if "color_order" in state.settings or state._settings_seen:
        return state.settings.get("color_order")
    return saved


def _read_color_order(path: Path) -> str | None:
    try:
        v = path.read_text().strip()
        return v if v in COLOR_ORDERS else None
    except OSError:
        return None


def _save_color_order(path: Path, order: str | None) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(order or "RGB")
    except OSError as e:
        log.warning("couldn't save color order: %s", e)


def build_frame_source(state: State, cfg, width: int, clock=time.time):
    scroller = Scroller(width)
    league_colors = {k: v["color"] for k, v in espn.LEAGUES.items()}
    logo_cache = logos_mod.LogoCache(Path(cfg["state_file"]).parent / "logos")
    focus_cache: dict[str, Any] = {}
    countdown_cache: dict[str, Any] = {}
    golf_clock, hole_clock = golf_mod.ShotClock(), golf_mod.ShotClock()

    def tz():
        name = state.settings.get("timezone") or cfg.get("timezone")
        try:
            return ZoneInfo(name) if name else datetime.now().astimezone().tzinfo
        except Exception:
            return datetime.now().astimezone().tzinfo

    boot_t0 = clock()

    def next_frame() -> Image.Image:
        if cfg.get("splash", True) and clock() - boot_t0 < splash.SPLASH_SECONDS:
            return splash.splash_frame(clock() - boot_t0, width=width)   # boot logo
        if cfg.get("config_error") and clock() - boot_t0 < 15:
            return render.message_screen("CONFIG FILE ERROR", cfg["config_error"] + " - USING DEFAULTS", color=render.RED)
        wifi, ap, psk, note = read_wifi_state(cfg["wifi_state_file"])
        step = scroll_px_per_s(state.settings, cfg) / cfg["fps"]
        if wifi == "HOTSPOT":
            if note == "RETRY" and int(time.time()) % 8 < 3:
                return render.message_screen("COULDN'T JOIN YOUR WIFI", "JOIN SETUP WIFI AND TRY AGAIN", color=render.RED)
            if int(time.time()) % 12 >= 8:       # every 12 s: how to reach the setup page
                return render.message_screen("THEN OPEN 10.42.0.1", "TURN MOBILE DATA OFF")
            return render.message_screen(f"JOIN WIFI: {ap}", f"PASSWORD: {psk}")
        if wifi == "WIFI_ERROR":
            if int(time.time()) % 10 < 5:
                return render.message_screen("WIFI SETUP PROBLEM", "RETRYING...", color=render.RED)
            return render.message_screen("DETAILS ON SD CARD:", "SCORETIME-WIFI-LOG.TXT", color=render.RED)
        if wifi == "CONNECTING":
            return render.message_screen("CONNECTING TO WIFI...", ap.replace("_", " "))
        if state.flicker_test_until > time.time():
            label = DISPLAY_MODE_LABELS.get((state.settings.get("display") or {}).get("mode") or "board", "")
            return render.flicker_test_screen(clock() - boot_t0, label, width)
        if mode_now := night_mode(state.settings, datetime.now(tz())):
            if mode_now == "blank":
                with state.lock:
                    state.alert_queue.clear()        # don't replay old alerts in the morning
                return Image.new("RGB", (width, 32))
        # game day countdown: next game of a team you follow; kickoff animation when it hits zero
        cd_game = state.test_countdown or state.countdown
        cd_secs = None
        if state.mode == "games" and state.settings.get("countdown", True) is not False:
            cd_secs = countdown_mod.seconds_left(cd_game, time.time())
        if countdown_mod.due_kickoff(cd_secs) and cd_game["id"] not in state._kicked_off:
            with state.lock:
                state._kicked_off.add(cd_game["id"])
                q = state.alert_queue
                q.insert(1 if q and "_t0" in q[0] else 0,      # right after the alert that's playing
                         {"kind": "kickoff", "game": cd_game, "seconds": countdown_mod.HYPE_SECONDS})
        with state.lock:
            mode, games, version, code, msg = state.mode, state.games, state.version, state.pair_code, state.message
            link, idle, msgs, players, ticker = state.link_url, state.idle, state.messages, state.players, state.ticker
            fantasy = state.fantasy
            alert = state.alert_queue[0] if state.alert_queue and mode == "games" else None
            golf = state.golf if mode == "games" and time.time() - state.golf_at < GOLF_STALE_SECONDS else None
        now = time.time()
        # a shot plays right away; score alerts wait their turn and show between shots
        if golf and not (alert and "_t0" in alert):
            shot, hole = golf.get("shot"), golf.get("hole_result")
            playing = golf_clock.playing(shot, now)
            if hole_clock.playing(hole, now, golf_mod.HOLE_SECONDS) or playing:
                return golf_mod.screen(golf, golf_clock.elapsed(shot, now), now, width, hole_clock.elapsed(hole, now))
        if alert is not None:
            started = alert.setdefault("_t0", time.time())
            t = time.time() - started
            if t < alert.get("seconds", alerts_mod.ALERT_SECONDS):
                return render.alert_frame(alert, t, tz(), logos=logo_cache.get if state.settings.get("logos", True) is not False else None)
            with state.lock:
                state.alert_queue.pop(0)
        if mode == "pair":
            return render.pair_screen(link, code)
        if state.color_test_until > time.time():
            return render.color_test_screen(width)
        if mode == "loading":
            # keep the logo up while the first scores load
            return splash.splash_frame(clock() - boot_t0, "LOADING SCORES...", width)
        if mode == "error" and not games:
            return render.message_screen(msg or "ERROR", "RETRYING...", color=render.RED)
        if golf:
            return golf_mod.screen(golf, None, now, width)
        show_logos = state.settings.get("logos", True) is not False
        logo_fn = logo_cache.get if show_logos else None
        if countdown_mod.in_window(cd_secs):
            held = len(games) == 1 and "focus_team" in games[0] and games[0]["id"] == cd_game["id"]
            if countdown_mod.showing(cd_secs, time.time(), held):
                key = (cd_game["id"], int(cd_secs * 4), show_logos, logo_cache.version)
                if countdown_cache.get("key") != key:
                    countdown_cache["key"] = key
                    countdown_cache["img"] = countdown_mod.screen(cd_game, cd_secs, tz(), logo_fn, width)
                return countdown_cache["img"]
        live = any(g["state"] == "in" for g in games)
        between = None if live else idle       # between games: next games, standings, clock + weather
        if not games and not render.has_idle(between) and not msgs and not players and not ticker and not fantasy:
            minute = int(time.time() // 60)
            scroller.set_strip(lambda: render.clock_screen(tz(), width=width), ("clock", minute))
            return scroller.frame(step)
        if len(games) == 1 and "focus_team" in games[0]:
            # game mode: hold the one game still (alerts above still flash over it)
            st = state.settings
            show = {k: st.get("gm_" + k, True) is not False for k in ("play", "stats", "winprob", "field")}
            key = (version, int(time.time() // 60), show_logos, logo_cache.version, tuple(show.values()))
            if focus_cache.get("key") != key:
                focus_cache["key"] = key
                focus_cache["img"] = render.focus_base(games[0], tz(), logo_cache.get if show_logos else None,
                                                       width, show)
            row = render.focus_ticker(games[0], time.time(), show, width)
            if row is None:
                return focus_cache["img"]
            img = focus_cache["img"].copy()
            img.paste(row, (render.FOCUS_LOGO + 4, 23))
            return img
        # rebuild when data changes, and once a minute so times and the clock stay right
        scroller.set_strip(lambda: render.build_strip(games, tz(), league_colors, logo_fn, between, msgs, players, ticker, fantasy),
                           (version, int(time.time() // 60), show_logos, logo_cache.version))
        return scroller.frame(step)

    return next_frame


DISPLAY_MODE_LABELS = {"board": "STANDARD", "steady": "STEADY", "extra_steady": "EXTRA STEADY",
                       "camera": "CAMERA", "custom": "CUSTOM"}


def wanted_tuning(state: State) -> dict | None:
    """Driver options the app asks for, or None until the app's settings have arrived."""
    with state.lock:
        if state.mode != "games":        # mode and settings change together, under the lock
            return None
        return tuning.overrides(state.settings.get("display"))


def inject_test_alert(state: State) -> None:
    """Queue a fake scoring play on the first game shown (for --test-alert / demos)."""
    with state.lock:
        g = next((g for g in state.games if g["state"] != "pre"), state.games[0] if state.games else None)
        if g:
            label = {"football": "TOUCHDOWN", "baseball": "RUN SCORES", "basketball": "3 POINTER"}.get(g["sport"], "GOAL")
            alert = {"game": g, "side": "home", "team": g["home"], "label": label, "points": 3 if label == "3 POINTER" else 1}
            anim = alerts_mod.anim_for(g["sport"], label, g)
            if anim:
                alert.update(anim=anim, seconds=anims.ANIMATIONS[anim][1] + alerts_mod.HOLD_SECONDS)
            state.alert_queue.append(alert)


def test_countdown_game(seconds: float) -> dict:
    """A pretend game starting `seconds` from now (--test-countdown), from the demo data."""
    g = espn.normalize_scoreboard("nfl", demo_data.raw_scoreboard("nfl"))[0]
    start = datetime.fromtimestamp(time.time() + seconds).astimezone()
    return {**g, "id": f"test-{int(time.time())}", "state": "pre", "status": ["", ""],
            "start": start.isoformat(), "time_valid": True}


def run(cfg, backend, frames: int | None = None, on_frame=None, test_alert=False,
        tuning_path: Path | None = None, running_tuning: dict | None = None, flicker_test=False,
        test_countdown: float | None = None):
    """Returns "restart" when the app changed the flicker settings: the LED driver only
    takes those when it starts, so the caller exits and systemd starts us again."""
    state = State()
    if flicker_test:
        state.flicker_test_until = time.time() + tuning.TEST_SECONDS
    src = cfg["source"]
    source = CloudSource(cfg, state) if src == "cloud" else LocalSource(cfg, state, demo=(src == "demo"))
    stop = threading.Event()
    if frames is not None:
        try:
            source.poll()              # synchronous first fetch for tests / GIF export
        except Exception as e:
            log.warning("initial poll failed: %s", e)
    if test_alert:
        if frames is None:
            try:
                source.poll()
            except Exception as e:
                log.warning("initial poll failed: %s", e)
        inject_test_alert(state)
    if test_countdown is not None:
        state.test_countdown = test_countdown_game(test_countdown)
    t = threading.Thread(target=data_loop, args=(source, state, stop), daemon=True)
    t.start()
    if hasattr(source, "golf_tick"):
        threading.Thread(target=golf_loop, args=(source, stop), daemon=True).start()
    n = 0
    dt = 1.0 / cfg["fps"]
    # tests and GIF export render as fast as they can, so they run on frame time
    clock = time.time if frames is None else (lambda: n * dt)
    next_frame = build_frame_source(state, cfg, backend.width, clock)
    order_path = Path(cfg["state_file"]).parent / "color_order"
    saved_order = _read_color_order(order_path)
    rotate_path = Path(cfg["state_file"]).parent / "rotate"
    saved_rotate = _read_rotation(rotate_path)
    default_rotate = cfg.get("rotate", 0)
    def to_panel(img):
        return apply_rotation(apply_color_order(img, board_color_order(state, saved_order)),
                              board_rotation(state, saved_rotate, default_rotate))
    def tz_now():
        name = state.settings.get("timezone") or cfg.get("timezone")
        try:
            return datetime.now(ZoneInfo(name)) if name else datetime.now()
        except Exception:
            return datetime.now()
    last_brightness = None
    try:
        while frames is None or n < frames:
            t0 = time.time()
            if n % 40 == 0 or last_brightness is None:      # about once a second
                b = effective_brightness(state.settings, tz_now())
                if b and b != last_brightness:            # 0 = night "screen off": frames are black instead
                    backend.set_brightness(b)
                    last_brightness = b
            if tuning_path is not None and n % 40 == 20 and src == "cloud":
                want = wanted_tuning(state)
                if want is not None and want != (running_tuning or {}):
                    log.info("display settings changed to %s; restarting the LED driver", want or "config.json")
                    if not tuning.save(tuning_path, want):
                        tuning_path = None           # can't keep them: stay on the current ones
                        continue
                    tuning.mark_test(tuning_path)
                    img = render.message_screen("APPLYING DISPLAY SETTINGS", "BACK IN A FEW SECONDS")
                    backend.show(to_panel(img))
                    time.sleep(1.5)
                    return "restart"
            img = next_frame()
            order = board_color_order(state, saved_order)
            if order != saved_order:
                _save_color_order(order_path, order)
                saved_order = order
            rot = board_rotation(state, saved_rotate, default_rotate)
            if rot != saved_rotate:
                _save_rotation(rotate_path, rot)
                saved_rotate = rot
            backend.show(to_panel(img))
            if on_frame:
                on_frame(img)
            n += 1
            if frames is None:
                time.sleep(max(0, dt - (time.time() - t0)))
    finally:
        stop.set()


def main(argv=None):
    p = argparse.ArgumentParser(description="Score Time LED score display")
    p.add_argument("--config", default=os.environ.get("SCORETIME_CONFIG", "/etc/scoretime/config.json"))
    p.add_argument("--sim", action="store_true", help="terminal simulator instead of LED panels")
    p.add_argument("--png", help="also write an LED-look PNG preview to this path every second")
    p.add_argument("--source", choices=["cloud", "espn", "demo"], help="override config source")
    p.add_argument("--server", help="override server_url")
    p.add_argument("--gif", help="render N frames to an animated GIF and exit (no display)")
    p.add_argument("--frames", type=int, default=400)
    p.add_argument("--splash", action="store_true", help="include the boot logo in --gif output")
    p.add_argument("--test-alert", action="store_true", help="play a score alert right away")
    p.add_argument("--test-countdown", type=float, metavar="SECONDS",
                   help="count down to a pretend game starting in SECONDS, then play the kickoff animation")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    cfg = load_config(args.config)
    if args.source:
        cfg["source"] = args.source
    elif args.sim and not os.path.exists(args.config):
        cfg["source"] = "demo"
    if args.server:
        cfg["server_url"] = args.server
    if args.sim or args.gif:
        # keep simulator state out of /var/lib and /run
        cfg["state_file"] = os.path.expanduser("~/.scoretime/device.json")
        if not os.path.exists(cfg["wifi_state_file"]):
            cfg["wifi_state_file"] = os.path.expanduser("~/.scoretime/wifi_state")

    from . import display
    if args.gif:
        cfg["splash"] = args.splash
        frames: list[Image.Image] = []
        dummy = type("Null", (), {"width": 192, "height": 32, "show": lambda s, i: None,
                                  "set_brightness": lambda s, b: None})()
        run(cfg, dummy, frames=args.frames, on_frame=lambda im: frames.append(display.led_look(im, 4)),
            test_alert=args.test_alert, test_countdown=args.test_countdown)
        frames[0].save(args.gif, save_all=True, append_images=frames[1::2], duration=50, loop=0)
        print(f"wrote {args.gif} ({len(frames[::2])} frames)")
        return
    tuning_path = running = None
    flicker_test = False
    if args.sim:
        backend = display.TerminalBackend()
    else:
        # flicker settings from the app go on top of config.json's "hardware"
        tuning_path = Path(cfg["state_file"]).parent / "display_tuning.json"
        running = tuning.load(tuning_path)
        flicker_test = tuning.take_test_mark(tuning_path)
        if flicker_test:
            cfg["splash"] = False            # restarted for new settings: go straight to the test pattern
        if running:
            log.info("display settings from the app: %s", running)
        backend = display.MatrixBackend({**cfg["hardware"], **running})
    if args.png:
        backend = display.MultiBackend(backend, display.PngBackend(args.png))
    result = None
    try:
        result = run(cfg, backend, test_alert=args.test_alert, test_countdown=args.test_countdown, tuning_path=tuning_path,
                     running_tuning=running, flicker_test=flicker_test)
    except KeyboardInterrupt:
        pass
    finally:
        if args.sim:
            print("\x1b[0m\x1b[?25h")
    if result == "restart":
        log.info("exiting so the service restarts with the new display settings")
        raise SystemExit(0)
