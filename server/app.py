"""
Score Time cloud backend (FastAPI + SQLite).

  uvicorn app:app --host 0.0.0.0 --port 8000          # real ESPN data
  SCORETIME_DEMO=1 uvicorn app:app --port 8000      # offline demo data

Two kinds of clients:
  * the phone web app (static/index.html)  -> /api/me/...   (Bearer user token)
  * LED devices                            -> /api/device/... (X-Device-Id/Secret)

Accounts: email + password (scrypt-hashed), session in an HttpOnly cookie.
Boards link to an account either by typing the 6-character pair code, or by
scanning the QR the board shows, which opens /L/<claim token> in the app.
The board only ever sends the SHA-256 of that token, and never sees a password.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import secrets
import sqlite3
import sys
import re
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "shared"))
import demo_data  # noqa: E402
import espn       # noqa: E402
import logos as logos_mod  # noqa: E402
import markets as markets_mod  # noqa: E402
import sleeper as sleeper_mod  # noqa: E402
import versions as versions_mod  # noqa: E402
import weather    # noqa: E402

DB_PATH = os.environ.get("SCORETIME_DB", str(HERE / "scoretime.db"))
DEMO = os.environ.get("SCORETIME_DEMO") == "1"
PUBLIC_URL = os.environ.get("SCORETIME_PUBLIC_URL", "https://score.hardynetworks.net").rstrip("/")
PAIR_ALPHABET = "ACDEFHJKLMNPQRTUVWXY34679"   # no 0/O, 1/I, 5/S, 8/B, 2/Z lookalikes

app = FastAPI(title="Score Time API", version="0.1")
cache = espn.ScoreCache()
releases = versions_mod.Versions()
SERVER_VERSION = versions_mod.git_head(HERE.parent / ".git")    # read once: the version this process runs


# --------------------------------------------------------------------------- #
# DB
# --------------------------------------------------------------------------- #
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL COLLATE NOCASE,
  pw_hash TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created REAL NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS devices (
  id TEXT PRIMARY KEY, secret_hash TEXT NOT NULL, hardware_id TEXT, model TEXT,
  pair_code TEXT UNIQUE, claim_hash TEXT UNIQUE, user_id INTEGER REFERENCES users(id),
  name TEXT DEFAULT 'My Score Time',
  selection TEXT NOT NULL DEFAULT '{"leagues":{},"pinned":[],"hide_final":false}',
  settings TEXT NOT NULL DEFAULT '{"brightness":70,"speed":1,"timezone":null}',
  last_seen REAL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS golf (
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  sim TEXT NOT NULL DEFAULT '', port INTEGER NOT NULL DEFAULT 0,
  token_hash TEXT UNIQUE, code_hash TEXT UNIQUE, code_expires REAL);
"""


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


with db() as _c:
    _c.executescript(SCHEMA)
    if "status" not in [r["name"] for r in _c.execute("PRAGMA table_info(devices)")]:
        _c.execute("ALTER TABLE devices ADD COLUMN status TEXT")   # software version + update state the board reports


def _h(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _new_pair_code(conn) -> str:
    while True:
        code = "".join(secrets.choice(PAIR_ALPHABET) for _ in range(6))
        if not conn.execute("SELECT 1 FROM devices WHERE pair_code=?", (code,)).fetchone():
            return code


# --------------------------------------------------------------------------- #
# Scores (cached; demo mode bypasses the network)
# --------------------------------------------------------------------------- #
def league_games(league: str) -> list[dict[str, Any]]:
    if DEMO:
        return espn.normalize_scoreboard(league, demo_data.raw_scoreboard(league))
    return cache.games(league)


def league_teams(league: str) -> list[dict[str, Any]]:
    if DEMO:
        return espn.normalize_teams(league, demo_data.raw_teams(league))
    return cache.teams(league)


def games_for_selection(sel: dict[str, Any]) -> list[dict[str, Any]]:
    leagues = {k for k, v in sel.get("leagues", {}).items() if v.get("mode", "off") != "off"}
    pinned = set(sel.get("pinned", []))
    # a pinned game can be from a league that is otherwise "off"
    leagues |= {p.split(":")[0] for p in sel.get("pinned_leagues", [])}
    if (sel.get("focus") or {}).get("league"):
        leagues.add(sel["focus"]["league"])
    all_games: dict[str, list] = {}
    for lg in leagues:
        if lg not in espn.LEAGUES:
            continue
        try:
            all_games[lg] = league_games(lg)
        except Exception:
            all_games[lg] = []
    sel = dict(sel)
    sel["pinned"] = list(pinned)
    out = espn.select_games(all_games, sel)
    if len(out) == 1 and "focus_team" in out[0]:
        out[0] = {**out[0], "extras": game_extras(out[0])}
    return out


def game_extras(g: dict[str, Any]) -> dict[str, Any]:
    """Game mode extras (last play, team stats, win probability); empty before kickoff."""
    empty = {"last_play": "", "stats": [], "winprob": None}
    if g["state"] == "pre":
        return empty
    if DEMO:
        return demo_data.extras(g)
    try:
        return cache.summary(g["league"], g)
    except Exception:
        return empty


def _check_league(league: str):
    if league not in espn.LEAGUES:
        raise HTTPException(404, "unknown league")


# --------------------------------------------------------------------------- #
# Device API
# --------------------------------------------------------------------------- #
HEX64 = r"^[0-9a-f]{64}$"


class RegisterIn(BaseModel):
    hardware_id: str = Field(max_length=64)
    model: str = Field(default="", max_length=64)
    claim_hash: str | None = Field(default=None, pattern=HEX64)   # sha256 of the QR claim token


@app.post("/api/device/register")
def device_register(body: RegisterIn):
    """Called by a new/reset Pi. Returns credentials; the device then shows its pair code."""
    device_id = "dev_" + secrets.token_hex(8)
    secret = secrets.token_urlsafe(32)
    with db() as c:
        code = _new_pair_code(c)
        if body.claim_hash and c.execute("SELECT 1 FROM devices WHERE claim_hash=?", (body.claim_hash,)).fetchone():
            raise HTTPException(409, "claim token already used")
        c.execute("INSERT INTO devices (id, secret_hash, hardware_id, model, pair_code, claim_hash, created) "
                  "VALUES (?,?,?,?,?,?,?)",
                  (device_id, _h(secret), body.hardware_id, body.model, code, body.claim_hash, time.time()))
    return {"device_id": device_id, "device_secret": secret}


def current_device(x_device_id: str = Header(...), x_device_secret: str = Header(...)) -> sqlite3.Row:
    with db() as c:
        row = c.execute("SELECT * FROM devices WHERE id=?", (x_device_id,)).fetchone()
        if not row or not secrets.compare_digest(row["secret_hash"], _h(x_device_secret)):
            raise HTTPException(401, "bad device credentials")
        c.execute("UPDATE devices SET last_seen=? WHERE id=?", (time.time(), x_device_id))
        return row


class ClaimHashIn(BaseModel):
    claim_hash: str = Field(pattern=HEX64)


@app.post("/api/device/claim-hash")
def device_set_claim_hash(body: ClaimHashIn, dev: sqlite3.Row = Depends(current_device)):
    """An unpaired board sets a fresh QR claim token (e.g. after being removed from an account)."""
    if dev["user_id"] is not None:
        raise HTTPException(409, "already linked")
    with db() as c:
        try:
            c.execute("UPDATE devices SET claim_hash=? WHERE id=?", (body.claim_hash, dev["id"]))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "claim token already used")
    return {"ok": True}


class DeviceStatusIn(BaseModel):
    version: str = Field(default="", max_length=40)          # git commit the board runs ("" = unknown)
    update_state: str = Field(default="", max_length=20)     # idle | checking | updating | up_to_date | updated | failed
    latest: str = Field(default="", max_length=40)           # newest commit seen on GitHub
    checked: float | None = None                             # unix time of the last check
    error: str = Field(default="", max_length=200)
    can_update: bool = False                                 # the updater is installed on this board


@app.post("/api/device/status")
def device_status(body: DeviceStatusIn, dev: sqlite3.Row = Depends(current_device)):
    """The board reports which software it runs and how its last update check went."""
    st = body.model_dump()
    st["reported"] = time.time()
    with db() as c:
        c.execute("UPDATE devices SET status=? WHERE id=?", (json.dumps(st), dev["id"]))
    return {"ok": True}


LIVE_POLL_SECONDS = 5


@app.get("/api/device/feed")
def device_feed(dev: sqlite3.Row = Depends(current_device)):
    if dev["user_id"] is None:
        return {"paired": False, "pair_code": dev["pair_code"], "has_claim": bool(dev["claim_hash"]),
                "link_base": PUBLIC_URL + "/L/", "poll_seconds": 5}
    sel, settings = json.loads(dev["selection"]), json.loads(dev["settings"])
    games = games_for_selection(sel)
    live = any(g["state"] == "in" for g in games)
    msgs = active_messages(settings)
    settings = {k: v for k, v in settings.items() if k != "messages"}
    out = {"paired": True, "games": games, "settings": settings, "messages": msgs,
           "players": player_cards(sel, settings), "ticker": ticker_for(settings, live),
           "fantasy": fantasy_for(settings),
           # live: ask every 5 s (the score cache refreshes from ESPN every 5 s), so the board
           # trails ESPN by about 5-10 s instead of 20-35 s
           "poll_seconds": LIVE_POLL_SECONDS if live else 30}
    if any(not m["repeat"] for m in msgs):
        out["poll_seconds"] = 5          # a "show now" message should appear quickly
    if not live:
        out["idle"] = idle_for(sel, settings, games)
    out["countdown"] = countdown_for(sel, settings, games)
    out["golf"] = golf_for(dev["user_id"], settings)
    if out["golf"] is None and golf_helper_open(dev["user_id"]):
        out["poll_seconds"] = min(out["poll_seconds"], 5)     # about to play: notice it quickly
    return out


@app.get("/api/device/golf")
async def device_golf(since: int = 0, wait: float = Query(default=0, ge=0, le=20),
                      dev: sqlite3.Row = Depends(current_device)):
    """Just the golf state, asked for all the time while someone is playing. With `wait`, the
    answer is held until there is something newer than `since`, so a shot shows right away."""
    uid = dev["user_id"]
    if uid is None:
        return {"golf": None}
    settings, until = json.loads(dev["settings"]), time.monotonic() + wait
    while (golf := golf_for(uid, settings)) and golf["seq"] == since and time.monotonic() < until:
        await asyncio.sleep(0.05)
    return {"golf": golf}


def followed_teams(sel: dict[str, Any]) -> list[tuple[str, str]]:
    """(league, team id) for every team you follow, plus the game mode team."""
    followed: list[tuple[str, str]] = []
    for lg, v in (sel.get("leagues") or {}).items():
        if lg in espn.LEAGUES and v.get("mode") == "teams":
            followed += [(lg, str(t)) for t in v.get("teams") or []]
    f = sel.get("focus") or {}
    if f.get("team_id") and f.get("league") in espn.LEAGUES:
        followed.append((f["league"], str(f["team_id"])))
    return list(dict.fromkeys(followed))[:8]


def countdown_for(sel: dict[str, Any], settings: dict[str, Any], games: list[dict]) -> dict[str, Any] | None:
    """Game day countdown: the next game of a team you follow (the board decides when to show it)."""
    if settings.get("countdown", True) is False or DEMO:
        return None
    teams = followed_teams(sel)
    if not teams:
        return None
    return espn.next_countdown(teams, games, cache.next_game)


MAX_PLAYERS = 6
MARKETS = markets_mod.Markets()
MAX_TICKER = 12
SLEEPER = sleeper_mod.Sleeper()


def fantasy_for(settings: dict[str, Any]) -> dict[str, Any] | None:
    """The board's Sleeper league: your matchup (or every matchup) this week, names cleaned for the LEDs."""
    f = settings.get("fantasy") or {}
    if not f.get("league_id") or f.get("enabled") is False or DEMO:
        return None
    try:
        b = SLEEPER.board(f["league_id"], f.get("roster_id"), f.get("show", "mine"))
    except Exception:
        return None
    if not b:
        return None
    for pair in b["pairs"]:
        for t in pair:
            t["name"] = clean_message(t["name"])[:16] or f"TEAM {t['roster_id']}"
    b["league"] = clean_message(b["league"])[:24]
    return b


def ticker_for(settings: dict[str, Any], live: bool) -> list[dict[str, Any]]:
    """Stock and crypto quotes, between games only unless the board is set to 'always'."""
    t = settings.get("ticker") or {}
    items = (t.get("items") or [])[:MAX_TICKER]
    if not items or DEMO or (live and t.get("when", "idle") != "always"):
        return []
    try:
        return MARKETS.quotes(items)
    except Exception:
        return []


def _board_tz(settings: dict[str, Any]):
    try:
        return ZoneInfo(settings.get("timezone") or "America/Chicago")
    except Exception:
        return timezone.utc


def player_cards(sel: dict[str, Any], settings: dict[str, Any]) -> list[dict[str, Any]]:
    """Each favorite player's line from their team's live game, today's final, or last game."""
    out = []
    for p in (sel.get("players") or [])[:MAX_PLAYERS]:
        lg, tid, pid = p.get("league"), str(p.get("team_id", "")), str(p.get("id", ""))
        if lg not in espn.LEAGUES or DEMO:          # demo mode has no box scores
            continue
        try:
            team = next((t for t in league_teams(lg) if t["id"] == tid), {})
            g = next((g for g in league_games(lg) if g["state"] != "pre" and tid in (g["home"]["id"], g["away"]["id"])), None)
            if g:
                live = g["state"] == "in"
                home = g["home"]["id"] == tid
                opp = g["away" if home else "home"]["abbr"]
                event_id = g["id"]
                when = ("LIVE " + " ".join(x for x in g["status"] if x)).strip() if live else \
                    f"FINAL {'VS' if home else '@'} {opp}"
            else:
                ev = cache.last_game(lg, tid)
                if not ev:
                    continue
                b, live = espn.event_brief(ev, tid), False
                event_id = b["id"]
                try:
                    day = datetime.fromisoformat(b["date"].replace("Z", "+00:00")).astimezone(_board_tz(settings))
                    day_s = day.strftime("%b %-d").upper()
                except ValueError:
                    day_s = ""
                when = f"{day_s} {'VS' if b['home'] else '@'} {b['opp']} {b['result']}".strip()
            line = cache.box_lines(lg, event_id, live).get(pid, "DID NOT PLAY")
        except Exception:
            continue
        out.append({"id": pid, "name": (p.get("short") or p.get("name") or "").upper(), "pos": p.get("pos", ""),
                    "league": lg, "line": line, "when": when, "live": live,
                    "team": {"id": tid, "abbr": team.get("abbr", ""), "logo": team.get("logo", ""),
                             "color": team.get("color", "444444")}})
    return out


def idle_for(sel: dict[str, Any], settings: dict[str, Any], games: list[dict] | None = None) -> dict[str, Any]:
    """What the board shows between games: your teams' next games, their standings,
    and the clock with local weather. Each part can be switched off in settings."""
    followed = followed_teams(sel)
    out: dict[str, Any] = {"next": [], "standings": [], "playoffs": [], "weather": None,
                           "clock": settings.get("idle_weather", True) is not False}
    shown = {g["id"] for g in games or []}
    if settings.get("idle_next", True) is not False and not DEMO:
        for lg, t in followed:
            try:
                g = cache.next_game(lg, t)
            except Exception:
                g = None
            if g and g["id"] not in shown and all(g["id"] != x["id"] for x in out["next"]):
                out["next"].append(g)
        out["next"].sort(key=lambda g: g["start"])
        out["next"] = out["next"][:4]
    if settings.get("idle_standings", True) is not False and not DEMO:
        for lg, t in followed:
            try:
                g = espn.standings_for_team(cache.standings(lg), t)
            except Exception:
                g = None
            if g and all((lg, g["name"]) != (x["league"], x["name"]) for x in out["standings"]):
                out["standings"].append({**g, "league": lg, "league_label": espn.LEAGUES[lg]["label"]})
        out["standings"] = out["standings"][:4]
    if settings.get("idle_playoffs", True) is not False and not DEMO:
        # your team's playoff race; once the playoffs start, the league's bracket (also for
        # leagues you follow as "all games")
        wanted = followed + [(lg, None) for lg, v in (sel.get("leagues") or {}).items()
                             if lg in espn.PLAYOFFS and v.get("mode") == "all"]
        for lg, t in wanted:
            try:
                p = cache.playoffs(lg, t)
            except Exception:
                p = None
            if not p:
                continue
            key = (lg, p.get("name", "bracket"))
            if any(key == (x["league"], x.get("name", "bracket")) for x in out["playoffs"]):
                continue
            out["playoffs"].append({**p, "league": lg, "league_label": espn.LEAGUES[lg]["label"]})
        out["playoffs"] = out["playoffs"][:3]
    w = settings.get("weather") or {}
    if settings.get("idle_weather", True) is not False and w.get("lat") is not None:
        cur = weather.current(float(w["lat"]), float(w["lon"]), w.get("units", "F"))
        if cur:
            out["weather"] = {**cur, "place": w.get("place", "")}
    return out


# --------------------------------------------------------------------------- #
# User API (phone web app)
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# Accounts
# --------------------------------------------------------------------------- #
SESSION_COOKIE = "st_session"
SESSION_DAYS = 60
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
_fails: dict[str, deque] = defaultdict(deque)   # brute-force guard, per IP and per email


def _hash_pw(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${dk.hex()}"


def _check_pw(pw: str, stored: str) -> bool:
    try:
        _, salt, dk = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32)
        return secrets.compare_digest(got.hex(), dk)
    except ValueError:
        return False


def _throttled(*keys: str, limit=8, window=600) -> bool:
    now = time.time()
    for k in keys:
        q = _fails[k]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return True
    return False


def _fail(*keys: str):
    for k in keys:
        _fails[k].append(time.time())


def _start_session(resp: Response, request: Request, user_id: int):
    token = secrets.token_urlsafe(32)
    now = time.time()
    with db() as c:
        c.execute("DELETE FROM sessions WHERE expires < ?", (now,))
        c.execute("INSERT INTO sessions VALUES (?,?,?,?)", (_h(token), user_id, now, now + SESSION_DAYS * 86400))
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    resp.set_cookie(SESSION_COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True,
                    secure=https, samesite="lax", path="/")


class CredsIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=200)


@app.post("/api/auth/signup")
def signup(body: CredsIn, request: Request, response: Response):
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address.")
    ip = request.client.host if request.client else "?"
    if _throttled("signup:" + ip, limit=20, window=3600):
        raise HTTPException(429, "Too many sign-ups from here. Try again later.")
    _fail("signup:" + ip)
    with db() as c:
        try:
            cur = c.execute("INSERT INTO users (email, pw_hash, created) VALUES (?,?,?)",
                            (email, _hash_pw(body.password), time.time()))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "That email already has an account. Log in instead.")
        uid = cur.lastrowid
    _start_session(response, request, uid)
    return {"email": email}


@app.post("/api/auth/login")
def login(body: CredsIn, request: Request, response: Response):
    email = body.email.strip().lower()
    ip = request.client.host if request.client else "?"
    keys = ("ip:" + ip, "email:" + email)
    if _throttled(*keys):
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    with db() as c:
        row = c.execute("SELECT id, pw_hash FROM users WHERE email=?", (email,)).fetchone()
    if not row or not _check_pw(body.password, row["pw_hash"]):
        _fail(*keys)
        raise HTTPException(401, "Wrong email or password.")
    _start_session(response, request, row["id"])
    return {"email": email}


@app.post("/api/auth/logout")
def logout(response: Response, st_session: str | None = Cookie(default=None)):
    if st_session:
        with db() as c:
            c.execute("DELETE FROM sessions WHERE token_hash=?", (_h(st_session),))
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


def current_user(st_session: str | None = Cookie(default=None),
                 authorization: str | None = Header(default=None)) -> int:
    token = st_session or (authorization or "").removeprefix("Bearer ").strip()
    if token:
        with db() as c:
            row = c.execute("SELECT user_id FROM sessions WHERE token_hash=? AND expires>?",
                            (_h(token), time.time())).fetchone()
        if row:
            return row["user_id"]
    raise HTTPException(401, "Please log in.")


@app.get("/api/auth/me")
def me(uid: int = Depends(current_user)):
    with db() as c:
        return {"email": c.execute("SELECT email FROM users WHERE id=?", (uid,)).fetchone()["email"]}


def _own_device(c, user_id: int, device_id: str) -> sqlite3.Row:
    row = c.execute("SELECT * FROM devices WHERE id=? AND user_id=?", (device_id, user_id)).fetchone()
    if not row:
        raise HTTPException(404, "display not found")
    return row


def _device_out(row) -> dict[str, Any]:
    online = row["last_seen"] is not None and time.time() - row["last_seen"] < 180
    settings = json.loads(row["settings"])
    settings["messages"] = active_messages(settings)
    status = json.loads(row["status"]) if "status" in row.keys() and row["status"] else {}
    return {"id": row["id"], "name": row["name"], "online": online, "last_seen": row["last_seen"],
            "selection": json.loads(row["selection"]), "settings": settings, "status": status}


@app.get("/api/leagues")
def leagues():
    return [{"key": k, "label": v["label"], "name": v["name"], "sport": v["sport"], "color": v["color"]}
            for k, v in espn.LEAGUES.items()]


def _provider_error(e: Exception) -> HTTPException:
    msg = f"score provider error: {e}"
    if "403" in str(e):
        msg += (" (ESPN is refusing this server's IP address. Set SCORETIME_FETCH_PROXY"
                " in .env to fetch through another machine; see deploy/ESPN-BLOCKED.md.)")
    return HTTPException(502, msg)


@app.get("/api/leagues/{league}/games")
def games(league: str):
    _check_league(league)
    try:
        return league_games(league)
    except Exception as e:
        raise _provider_error(e)


@app.get("/api/leagues/{league}/teams")
def teams(league: str):
    _check_league(league)
    try:
        return league_teams(league)
    except Exception as e:
        raise _provider_error(e)


LOGOS = logos_mod.LogoCache(Path(os.environ.get("SCORETIME_DB", str(HERE / "scoretime.db"))).parent / "logos")


@app.get("/api/logo")
def logo(u: str, s: int = 15):
    """A team logo shrunk for the LED preview (same pixels the Pi draws)."""
    if s not in (15, 30) or not u.startswith(logos_mod.ALLOWED_PREFIX) or len(u) > 300:
        raise HTTPException(400, "bad logo request")
    img = LOGOS.get(u, s, wait=True)
    if img is None:
        raise HTTPException(404, "logo not available")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=604800"})


class ClaimIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)
    name: str = Field(default="My Score Time", max_length=40)
    timezone: str | None = Field(default=None, max_length=64)


@app.get("/api/me/devices")
def my_devices(uid: int = Depends(current_user)):
    with db() as c:
        rows = c.execute("SELECT * FROM devices WHERE user_id=? ORDER BY created", (uid,)).fetchall()
    return [_device_out(r) for r in rows]


@app.post("/api/me/devices/claim")
def claim(body: ClaimIn, request: Request, uid: int = Depends(current_user)):
    code = body.code.strip().upper()
    ip = request.client.host if request.client else "?"
    if _throttled("claim:" + ip, limit=15):
        raise HTTPException(429, "Too many wrong codes. Wait a few minutes.")
    with db() as c:
        row = c.execute("SELECT * FROM devices WHERE pair_code=? AND user_id IS NULL", (code,)).fetchone()
        if not row:
            _fail("claim:" + ip)
            raise HTTPException(404, "That code didn't match a display. Check the code on the LED screen.")
        settings = json.loads(row["settings"])
        settings["timezone"] = body.timezone
        c.execute("UPDATE devices SET user_id=?, pair_code=NULL, claim_hash=NULL, name=?, settings=? WHERE id=?",
                  (uid, body.name, json.dumps(settings), row["id"]))
        row = c.execute("SELECT * FROM devices WHERE id=?", (row["id"],)).fetchone()
    return _device_out(row)


class LinkIn(BaseModel):
    token: str = Field(min_length=8, max_length=64)
    name: str = Field(default="My Score Time", max_length=40)
    timezone: str | None = Field(default=None, max_length=64)


@app.post("/api/me/devices/link")
def link(body: LinkIn, request: Request, uid: int = Depends(current_user)):
    """Claim a board from the QR it shows (/L/<token>). 404 until the board has come online."""
    ip = request.client.host if request.client else "?"
    if _throttled("link:" + ip, limit=30):
        raise HTTPException(429, "Too many attempts. Wait a few minutes.")
    with db() as c:
        row = c.execute("SELECT * FROM devices WHERE claim_hash=?", (_h(body.token.strip().upper()),)).fetchone()
        if not row:
            _fail("link:" + ip)
            raise HTTPException(404, "Your board isn't online yet. Leave this page open and it will link as soon as it connects.")
        if row["user_id"] is not None:
            if row["user_id"] == uid:
                return _device_out(row)
            raise HTTPException(409, "This board is already linked to another account.")
        settings = json.loads(row["settings"])
        settings["timezone"] = body.timezone
        c.execute("UPDATE devices SET user_id=?, pair_code=NULL, claim_hash=NULL, name=?, settings=? WHERE id=?",
                  (uid, body.name, json.dumps(settings), row["id"]))
        row = c.execute("SELECT * FROM devices WHERE id=?", (row["id"],)).fetchone()
    return _device_out(row)


class FocusIn(BaseModel):
    league: str = Field(max_length=10)
    game_id: str = Field(max_length=20, pattern=r"^[0-9A-Za-z_-]+$")
    team_id: str = Field(default="", max_length=20)
    label: str = Field(default="", max_length=60)


class PlayerIn(BaseModel):
    league: str = Field(max_length=10)
    team_id: str = Field(max_length=20, pattern=r"^[0-9A-Za-z_-]+$")
    id: str = Field(max_length=20, pattern=r"^[0-9A-Za-z_-]+$")
    name: str = Field(default="", max_length=60)
    short: str = Field(default="", max_length=30)
    pos: str = Field(default="", max_length=6)


class SelectionIn(BaseModel):
    leagues: dict[str, dict[str, Any]] = {}
    pinned: list[str] = []
    pinned_leagues: list[str] = []     # "nfl:401671801" so the server knows where to look
    hide_final: bool = False
    focus: FocusIn | None = None       # game mode: hold one game on the board
    players: list[PlayerIn] = []       # favorite players: stat line from their latest game


@app.put("/api/me/devices/{device_id}/selection")
def set_selection(device_id: str, body: SelectionIn, uid: int = Depends(current_user)):
    clean = {k: {"mode": v.get("mode", "off") if v.get("mode") in ("all", "teams", "off") else "off",
                 "teams": [str(t) for t in v.get("teams", [])][:100]}
             for k, v in body.leagues.items() if k in espn.LEAGUES}
    sel = {"leagues": clean, "pinned": body.pinned[:50], "pinned_leagues": body.pinned_leagues[:50],
           "hide_final": body.hide_final}
    if body.focus and body.focus.league in espn.LEAGUES:
        sel["focus"] = body.focus.model_dump()
    players = [p.model_dump() for p in body.players if p.league in espn.LEAGUES]
    sel["players"] = list({(p["league"], p["id"]): p for p in players}.values())[:MAX_PLAYERS]
    with db() as c:
        _own_device(c, uid, device_id)
        c.execute("UPDATE devices SET selection=? WHERE id=?", (json.dumps(sel), device_id))
    return sel


HHMM = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"


class NightIn(BaseModel):
    mode: str = Field(default="off", pattern=r"^(off|dim|blank)$")   # blank = screen off
    start: str = Field(default="23:00", pattern=HHMM)
    end: str = Field(default="07:00", pattern=HHMM)
    brightness: int = Field(default=15, ge=1, le=100)


class WeatherIn(BaseModel):
    place: str = Field(default="", max_length=80)
    lat: float | None = Field(default=None, ge=-90, le=90)     # None clears the location
    lon: float | None = Field(default=None, ge=-180, le=180)
    units: str = Field(default="F", pattern=r"^[FC]$")


class TickerItem(BaseModel):
    kind: str = Field(pattern=r"^(stock|crypto)$")
    id: str = Field(max_length=60, pattern=r"^[A-Za-z0-9^.=-]+$")
    symbol: str = Field(default="", max_length=15)
    name: str = Field(default="", max_length=80)


class TickerIn(BaseModel):
    items: list[TickerItem] = Field(default=[], max_length=MAX_TICKER)
    when: str = Field(default="idle", pattern=r"^(idle|always)$")


class FantasyIn(BaseModel):
    league_id: str = Field(default="", max_length=24, pattern=r"^[0-9]*$")    # "" turns it off
    league_name: str = Field(default="", max_length=80)
    roster_id: int | None = Field(default=None, ge=1, le=64)
    team_name: str = Field(default="", max_length=80)
    username: str = Field(default="", max_length=40)
    show: str = Field(default="mine", pattern=r"^(mine|all)$")
    enabled: bool = True


class DisplayIn(BaseModel):
    """Flicker fix settings. The board restarts its LED driver when these change."""
    mode: str = Field(default="board", pattern=r"^(board|steady|extra_steady|camera|custom)$")
    gpio_slowdown: int | None = Field(default=None, ge=0, le=5)
    pwm_bits: int | None = Field(default=None, ge=1, le=11)
    pwm_lsb_nanoseconds: int | None = Field(default=None, ge=50, le=300)
    limit_refresh_rate_hz: int | None = Field(default=None, ge=0, le=500)
    pwm_dither_bits: int | None = Field(default=None, ge=0, le=2)
    test: float | None = None          # "Show test pattern": the board shows it when this changes


class GolfShowIn(BaseModel):
    show: bool = True                  # switch to the golf screens while you play
    layout: str = Field(default="split", pattern=r"^(split|map|both)$")


class SettingsIn(BaseModel):
    name: str | None = Field(default=None, max_length=40)
    brightness: int | None = Field(default=None, ge=5, le=100)
    speed: int | None = Field(default=None, ge=1, le=4)              # old 3-step setting (pixels per frame)
    scroll_pps: int | None = Field(default=None, ge=4, le=160)       # scroll speed, LED pixels per second
    color_order: str | None = Field(default=None, pattern=r"^(RGB|RBG|GRB|GBR|BRG|BGR)$")  # panel channel order
    rotate: int | None = Field(default=None, ge=0, le=180, multiple_of=180)  # 180 = board mounted upside down
    timezone: str | None = Field(default=None, max_length=64)
    alerts: bool | None = None
    stream_delay: int | None = Field(default=None, ge=0, le=240)  # hold scores back so they don't spoil a stream
    alert_scope: str | None = Field(default=None, pattern=r"^(all|games|mine)$")  # whose scores flash
    logos: bool | None = None
    gm_play: bool | None = None        # game mode: last play ticker
    gm_stats: bool | None = None       # game mode: team stat rows
    gm_winprob: bool | None = None     # game mode: win probability bar
    gm_field: bool | None = None       # game mode: live mini field / diamond
    idle_next: bool | None = None      # between games: next game countdown
    countdown: bool | None = None      # game day: full-screen countdown to your team's game + kickoff animation
    idle_standings: bool | None = None # between games: standings
    idle_playoffs: bool | None = None  # between games: playoff picture race / bracket
    idle_weather: bool | None = None   # between games: clock and weather
    weather: WeatherIn | None = None
    ticker: TickerIn | None = None
    fantasy: FantasyIn | None = None
    night: NightIn | None = None
    display: DisplayIn | None = None   # flicker fix settings
    golf: GolfShowIn | None = None     # golf simulator mode
    auto_update: bool | None = None    # install new Score Time software from GitHub automatically (overnight)


@app.put("/api/me/devices/{device_id}/settings")
def set_settings(device_id: str, body: SettingsIn, uid: int = Depends(current_user)):
    with db() as c:
        row = _own_device(c, uid, device_id)
        s = json.loads(row["settings"])
        for k in ("brightness", "speed", "scroll_pps", "color_order", "rotate", "timezone", "alerts", "alert_scope", "stream_delay", "logos", "gm_play", "gm_stats", "gm_winprob", "gm_field",
                  "idle_next", "idle_standings", "idle_playoffs", "idle_weather", "countdown", "auto_update"):
            v = getattr(body, k)
            if v is not None:
                s[k] = v
        if body.display is not None:
            s["display"] = body.display.model_dump(exclude_none=True)
        if body.golf is not None:
            s["golf"] = body.golf.model_dump()
        if body.night is not None:
            s["night"] = body.night.model_dump()
        if body.weather is not None:
            s["weather"] = body.weather.model_dump() if body.weather.lat is not None else {}
        if body.fantasy is not None:
            s["fantasy"] = body.fantasy.model_dump() if body.fantasy.league_id else {}
        if body.ticker is not None:
            t = body.ticker.model_dump()
            t["items"] = list({(i["kind"], i["id"]): i for i in t["items"]}.values())
            s["ticker"] = t
        c.execute("UPDATE devices SET settings=?, name=COALESCE(?, name) WHERE id=?",
                  (json.dumps(s), body.name, device_id))
        row = c.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    return _device_out(row)


@app.post("/api/me/devices/{device_id}/update-check")
def request_update_check(device_id: str, uid: int = Depends(current_user)):
    """"Check for updates now": the board sees this on its next poll, checks GitHub and installs anything new."""
    with db() as c:
        row = _own_device(c, uid, device_id)
        s = json.loads(row["settings"])
        s["update_request"] = time.time()
        c.execute("UPDATE devices SET settings=? WHERE id=?", (json.dumps(s), device_id))
        row = c.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    return _device_out(row)


def _helper_offered() -> str:
    """Version of the golf helper this server hands out (written by server/Dockerfile)."""
    try:
        return GOLF_HELPER.with_name("golf-helper-version.txt").read_text().strip()[:20] if GOLF_HELPER.is_file() else ""
    except OSError:
        return ""


@app.get("/api/me/versions")
def my_versions(fresh: bool = False, uid: int = Depends(current_user)):
    """Installed versions of the boards, this server and the golf helper, next to the newest on GitHub."""
    if not DEMO:
        releases.refresh(fresh)
    with db() as c:
        boards = c.execute("SELECT id, status FROM devices WHERE user_id=?", (uid,)).fetchall()
        golf = c.execute("SELECT sim, token_hash FROM golf WHERE user_id=?", (uid,)).fetchone()
    helper = None
    if golf and (golf["sim"] or golf["token_hash"]):
        have, offered = ((_golf_live.get(uid) or {}).get("state") or {}).get("version") or "", _helper_offered()
        helper = {"version": have, "offered": offered, "is_latest": have == offered if have and offered else None}
    return {"latest": releases.latest(), "checked": releases.checked, "ok": releases.ok,
            "server": releases.describe(SERVER_VERSION),
            "boards": {b["id"]: releases.describe(json.loads(b["status"] or "{}").get("version", "")) for b in boards},
            "golf_helper": helper}


@app.get("/api/me/devices/{device_id}/preview")
def preview(device_id: str, uid: int = Depends(current_user)):
    """Exactly what the LED will show (same filter as /api/device/feed)."""
    with db() as c:
        row = _own_device(c, uid, device_id)
    return games_for_selection(json.loads(row["selection"]))


@app.get("/api/me/devices/{device_id}/idle")
def idle_preview(device_id: str, uid: int = Depends(current_user)):
    """What the board shows between games (for the app's preview)."""
    with db() as c:
        row = _own_device(c, uid, device_id)
    sel, settings = json.loads(row["selection"]), json.loads(row["settings"])
    games = games_for_selection(sel)
    return {**idle_for(sel, settings, games), "countdown": countdown_for(sel, settings, games)}


# --------------------------------------------------------------------------- #
# Custom messages ("HAPPY BIRTHDAY MOM", "DINNER'S READY")
# --------------------------------------------------------------------------- #
MSG_CHARS = set(" !\"#$%&'()*+,-./0123456789:=?@ABCDEFGHIJKLMNOPQRSTUVWXYZ")
MSG_MAX = 10              # saved messages per board
ONCE_SECONDS = 600        # a "show now" message is dropped if the board hasn't picked it up by then
_SMART = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-",
                        "\u2014": "-", "\u2026": "...", "\n": " ", "\t": " "})


def clean_message(text: str) -> str:
    """Upper-case and keep only what the LED font can draw (phone keyboards send curly quotes)."""
    t = "".join(ch for ch in text.translate(_SMART).upper() if ch in MSG_CHARS)
    return re.sub(r" {2,}", " ", t).strip()


def active_messages(settings: dict[str, Any], now: float | None = None) -> list[dict[str, Any]]:
    now = time.time() if now is None else now
    return [m for m in settings.get("messages") or [] if m.get("repeat") or m.get("expires", 0) > now]


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=120)
    color: str = Field(default="FFFFFF", pattern=r"^[0-9A-Fa-f]{6}$")
    repeat: bool = False      # True = keep it in the scroll; False = show it once, right now


@app.post("/api/me/devices/{device_id}/messages")
def add_message(device_id: str, body: MessageIn, uid: int = Depends(current_user)):
    text = clean_message(body.text)[:80]
    if not text:
        raise HTTPException(400, "Type a message with letters or numbers.")
    with db() as c:
        row = _own_device(c, uid, device_id)
        s = json.loads(row["settings"])
        msgs = active_messages(s)
        if body.repeat and sum(1 for m in msgs if m["repeat"]) >= MSG_MAX:
            raise HTTPException(400, f"A board can keep {MSG_MAX} messages. Delete one first.")
        now = time.time()
        m = {"id": secrets.token_hex(4), "text": text, "color": body.color.upper(), "repeat": body.repeat,
             "created": now}
        if not body.repeat:
            m["expires"] = now + ONCE_SECONDS
        s["messages"] = (msgs + [m])[-(MSG_MAX + 5):]
        c.execute("UPDATE devices SET settings=? WHERE id=?", (json.dumps(s), device_id))
        row = c.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    return {"message": m, "device": _device_out(row)}


@app.delete("/api/me/devices/{device_id}/messages/{msg_id}")
def delete_message(device_id: str, msg_id: str, uid: int = Depends(current_user)):
    with db() as c:
        row = _own_device(c, uid, device_id)
        s = json.loads(row["settings"])
        s["messages"] = [m for m in active_messages(s) if m["id"] != msg_id]
        c.execute("UPDATE devices SET settings=? WHERE id=?", (json.dumps(s), device_id))
        row = c.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    return _device_out(row)


@app.get("/api/leagues/{league}/teams/{team_id}/roster")
def roster(league: str, team_id: str, uid: int = Depends(current_user)):
    """Players on a team, for picking favorites."""
    _check_league(league)
    if not re.fullmatch(r"[0-9A-Za-z_-]{1,20}", team_id):
        raise HTTPException(400, "bad team id")
    if DEMO:
        return []
    try:
        return cache.roster(league, team_id)
    except Exception as e:
        raise _provider_error(e)


@app.get("/api/me/devices/{device_id}/players")
def players_preview(device_id: str, uid: int = Depends(current_user)):
    """Favorite player cards, as the board shows them (for the app's preview)."""
    with db() as c:
        row = _own_device(c, uid, device_id)
    return player_cards(json.loads(row["selection"]), json.loads(row["settings"]))


@app.get("/api/markets/search")
def markets_search(q: str, uid: int = Depends(current_user)):
    """Stocks, ETFs, indexes and coins matching a name or symbol (for the ticker setting)."""
    if DEMO:
        return []
    return MARKETS.search(q)


@app.get("/api/me/devices/{device_id}/ticker")
def ticker_preview(device_id: str, uid: int = Depends(current_user)):
    with db() as c:
        row = _own_device(c, uid, device_id)
    return ticker_for(json.loads(row["settings"]), False)


@app.get("/api/fantasy/sleeper/leagues")
def sleeper_leagues(username: str, uid: int = Depends(current_user)):
    """Sleeper username -> their NFL leagues (Sleeper's public API, no login needed)."""
    try:
        return SLEEPER.find_leagues(username.strip())
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(502, "Couldn't reach Sleeper right now. Try again in a minute.")


@app.get("/api/fantasy/sleeper/leagues/{league_id}/teams")
def sleeper_teams(league_id: str, uid: int = Depends(current_user)):
    if not sleeper_mod.ID_RE.match(league_id):
        raise HTTPException(400, "bad league id")
    try:
        return SLEEPER.teams(league_id)
    except Exception:
        raise HTTPException(502, "Couldn't reach Sleeper right now. Try again in a minute.")


@app.get("/api/me/devices/{device_id}/fantasy")
def fantasy_preview(device_id: str, uid: int = Depends(current_user)):
    with db() as c:
        row = _own_device(c, uid, device_id)
    return fantasy_for(json.loads(row["settings"]))


# --------------------------------------------------------------------------- #
# Golf simulator: a small helper on the sim PC (golf-helper/) sends each shot and
# the yards to the pin; every board on the account shows them while you play.
# --------------------------------------------------------------------------- #
GOLF_SIMS = {"infinite_tees": "Infinite Tees", "muni": "Muni Golf"}
GOLF_HELPER = Path(os.environ.get("SCORETIME_GOLF_HELPER", str(HERE / "downloads" / "ScoreTimeGolf.exe")))
GOLF_CODE_SECONDS = 900
GOLF_HELPER_SECONDS = 20      # the helper reports at least every 5 s
GOLF_IDLE_SECONDS = 900       # no shot, club or distance change for this long: back to scores
_golf_live: dict[int, dict[str, Any]] = {}    # user id -> latest report; only matters while playing


class GolfShotIn(BaseModel):
    n: int = Field(ge=1, le=1_000_000)
    at: int = Field(ge=0, le=10 ** 14)
    club: str = Field(default="", max_length=12)
    carry: float = Field(ge=0, le=999, allow_inf_nan=False)
    total: float = Field(ge=0, le=999, allow_inf_nan=False)
    speed: float = Field(ge=0, le=400, allow_inf_nan=False)
    offline: float | None = Field(default=None, ge=-999, le=999, allow_inf_nan=False)
    putt: bool = False
    from_: float = Field(default=0, ge=0, le=2000, alias="from", allow_inf_nan=False)


class GolfHoleIn(BaseModel):
    id: str = Field(max_length=40)
    diff: int = Field(ge=-4, le=-1)     # under par: -1 birdie, -2 eagle


class GolfStateIn(BaseModel):
    version: str = Field(default="", max_length=20)
    monitor: bool = False
    sim: bool = False
    problem: str = Field(default="", max_length=300)
    club: str = Field(default="", max_length=12)
    to_pin: float = Field(default=0, ge=0, le=2000, allow_inf_nan=False)
    pin_wait: bool = False
    hole_yds: float = Field(default=0, ge=0, le=2000, allow_inf_nan=False)
    stroke: int = Field(default=0, ge=0, le=99)
    hole: int = Field(default=0, ge=0, le=36)          # 0 = the simulator didn't say
    par: int = Field(default=0, ge=0, le=9)
    last_shot: GolfShotIn | None = None
    hole_result: GolfHoleIn | None = None


def _golf_row(c, uid: int) -> sqlite3.Row:
    c.execute("INSERT OR IGNORE INTO golf (user_id) VALUES (?)", (uid,))
    return c.execute("SELECT * FROM golf WHERE user_id=?", (uid,)).fetchone()


def golf_helper_open(uid: int) -> bool:
    live = _golf_live.get(uid)
    return bool(live) and time.time() - live["seen"] < GOLF_HELPER_SECONDS


def golf_for(uid: int, settings: dict[str, Any]) -> dict[str, Any] | None:
    """What a board shows for golf, or None when nobody is playing."""
    cfg = settings.get("golf") or {}
    now = time.time()
    if cfg.get("show") is False or not golf_helper_open(uid):
        return None
    live = _golf_live[uid]
    st = live["state"]
    if not st["sim"] or now - live["active"] > GOLF_IDLE_SECONDS:
        return None
    out = {k: st[k] for k in ("club", "to_pin", "pin_wait", "hole_yds", "stroke", "hole", "par")}
    out["layout"] = cfg.get("layout", "split")
    out["seq"] = live["seq"]
    out["shot"] = None
    if st["last_shot"]:
        sh = st["last_shot"]
        # its age by this server's clock, so the sim PC's and the board's clocks don't matter
        out["shot"] = {**sh, "id": f"{sh['at']}-{sh['n']}", "age": round(now - live["shot_seen"], 2)}
    out["hole_result"] = None
    if st["hole_result"]:
        out["hole_result"] = {**st["hole_result"], "age": round(now - live["hole_seen"], 2)}
    return out


def _golf_out(uid: int) -> dict[str, Any]:
    with db() as c:
        row = _golf_row(c, uid)
    live = _golf_live.get(uid) or {}
    st = live.get("state") or {}
    return {"sim": row["sim"], "port": row["port"], "linked": row["token_hash"] is not None,
            "download": GOLF_HELPER.is_file(),
            "helper": {"open": golf_helper_open(uid), "seen": live.get("seen"),
                       **{k: st.get(k) for k in ("monitor", "sim", "problem", "to_pin", "version", "last_shot")}}}


class GolfIn(BaseModel):
    sim: str = Field(pattern=r"^(infinite_tees|muni)$")
    port: int = Field(default=0, ge=0, le=65535)       # 0 = the simulator's usual port


@app.get("/api/me/golf")
def my_golf(uid: int = Depends(current_user)):
    return _golf_out(uid)


@app.put("/api/me/golf")
def set_golf(body: GolfIn, uid: int = Depends(current_user)):
    with db() as c:
        _golf_row(c, uid)
        c.execute("UPDATE golf SET sim=?, port=? WHERE user_id=?", (body.sim, body.port, uid))
    return _golf_out(uid)


@app.post("/api/me/golf/code")
def golf_code(uid: int = Depends(current_user)):
    """A one-time code to type into the helper. Using it replaces a PC linked earlier."""
    code = "".join(secrets.choice(PAIR_ALPHABET) for _ in range(8))
    with db() as c:
        _golf_row(c, uid)
        c.execute("UPDATE golf SET code_hash=?, code_expires=? WHERE user_id=?",
                  (_h(code), time.time() + GOLF_CODE_SECONDS, uid))
    return {"code": code, "minutes": GOLF_CODE_SECONDS // 60}


@app.delete("/api/me/golf/link")
def golf_unlink(uid: int = Depends(current_user)):
    with db() as c:
        c.execute("UPDATE golf SET token_hash=NULL, code_hash=NULL WHERE user_id=?", (uid,))
    _golf_live.pop(uid, None)
    return _golf_out(uid)


class GolfLinkIn(BaseModel):
    code: str = Field(min_length=4, max_length=16)


@app.post("/api/golf/link")
def golf_link(body: GolfLinkIn, request: Request):
    """The helper trades the code for a token that can only send golf shots."""
    ip = request.client.host if request.client else "?"
    if _throttled("golf:" + ip, limit=15):
        raise HTTPException(429, "Too many wrong codes. Wait a few minutes.")
    token = secrets.token_urlsafe(32)
    code = re.sub(r"[\s-]", "", body.code).upper()
    with db() as c:
        cur = c.execute("UPDATE golf SET token_hash=?, code_hash=NULL, code_expires=NULL "
                        "WHERE code_hash=? AND code_expires>?", (_h(token), _h(code), time.time()))
        if cur.rowcount != 1:
            _fail("golf:" + ip)
            raise HTTPException(404, "That code didn't match. Get a new one in the app and try again.")
    return {"token": token}


@app.post("/api/golf/state")
def golf_state(body: GolfStateIn, x_golf_token: str = Header(...)):
    with db() as c:
        row = c.execute("SELECT * FROM golf WHERE token_hash=?", (_h(x_golf_token),)).fetchone()
    if not row:
        raise HTTPException(401, "This PC isn't linked.")
    now, st = time.time(), body.model_dump(by_alias=True)
    was = _golf_live.get(row["user_id"]) or {"state": {}, "active": now, "shot_seen": 0.0, "hole_seen": 0.0, "seq": 0}
    old = was["state"]
    changed = any(st[k] != old.get(k) for k in ("sim", "club", "to_pin", "last_shot", "hole"))
    # a shot already on record when this server (re)starts isn't new
    shot_id = lambda s: s and (s["at"], s["n"])
    new_shot = bool(old) and st["last_shot"] is not None and shot_id(st["last_shot"]) != shot_id(old.get("last_shot"))
    new_hole = bool(old) and st["hole_result"] is not None and st["hole_result"] != old.get("hole_result")
    # goes up with every change, also across restarts of this server
    seq = was["seq"] if {**st, "activity": 0} == {**old, "activity": 0} else max(was["seq"] + 1, int(now * 1000))
    _golf_live[row["user_id"]] = {"state": st, "seen": now, "seq": seq, "active": now if changed else was["active"],
                                  "shot_seen": now if new_shot else was["shot_seen"],
                                  "hole_seen": now if new_hole else was["hole_seen"]}
    return {"sim": row["sim"], "port": row["port"]}


@app.get("/download/ScoreTimeGolf.exe")
def golf_download():
    if not GOLF_HELPER.is_file():
        raise HTTPException(404, "The golf helper isn't on this server yet. Update the server with deploy/install-server.sh.")
    return FileResponse(GOLF_HELPER, media_type="application/octet-stream", filename="ScoreTimeGolf.exe")


@app.get("/api/geocode")
def geocode(q: str, uid: int = Depends(current_user)):
    """City or ZIP -> places, for the weather location setting."""
    try:
        return weather.geocode(q)
    except Exception:
        raise HTTPException(502, "Couldn't look up that place right now.")


@app.delete("/api/me/devices/{device_id}")
def unpair(device_id: str, uid: int = Depends(current_user)):
    """Release the display; it shows a fresh pair code on its next poll."""
    with db() as c:
        _own_device(c, uid, device_id)
        c.execute("UPDATE devices SET user_id=NULL, pair_code=? WHERE id=?", (_new_pair_code(c), device_id))
    return {"ok": True}


@app.get("/healthz")
def healthz():
    return {"ok": True, "demo": DEMO}


app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(HERE / "static" / "index.html")


@app.get("/L/{token}")
@app.get("/l/{token}")
def link_page(token: str):
    """Target of the QR code a board shows; the app reads the token from the path."""
    return FileResponse(HERE / "static" / "index.html")


@app.get("/login")
@app.get("/signup")
def auth_pages():
    return FileResponse(HERE / "static" / "index.html")


@app.get("/api/qr")
def qr(d: str):
    """QR modules for the virtual board's pair screen (same encoding as the Pi:
    upper-case link, alphanumeric mode, low error correction, no border)."""
    if not d or len(d) > 100:
        raise HTTPException(400, "bad QR request")
    import qrcode
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, border=0, box_size=1)
    q.add_data(d)
    q.make(fit=True)
    m = q.get_matrix()
    return {"m": ["".join("1" if x else "0" for x in row) for row in m]}


@app.get("/setup-demo")
def setup_demo():
    """Walk-through of setting up a new board: setup Wi-Fi, the phone's setup page, then a real QR to link."""
    return FileResponse(HERE / "static" / "setup.html")


@app.get("/demo")
def demo():
    """Virtual LED board in the browser: acts exactly like a Pi (pair code, feed polling)."""
    return FileResponse(HERE / "static" / "demo.html")
