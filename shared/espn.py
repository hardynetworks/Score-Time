"""
ESPN scoreboard client + normalizer.

ESPN's site API is public but UNOFFICIAL and undocumented: no key, no SLA,
and it can change or rate-limit (403) without notice. Keep polling gentle
(the cloud server caches each league for ~20s no matter how many devices),
and keep the normalizer here as the ONLY place that knows ESPN's schema, so
swapping to another provider later only touches this file.
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

BASE = "https://site.api.espn.com/apis/site/v2/sports"

# key -> (espn path, short label, sport family, label color)
LEAGUES: dict[str, dict[str, str]] = {
    "nfl":   {"path": "football/nfl", "label": "NFL", "sport": "football", "name": "NFL", "color": "013369"},
    "ncaaf": {"path": "football/college-football", "label": "NCAAF", "sport": "football", "name": "College Football", "color": "1f6f3a"},
    "nba":   {"path": "basketball/nba", "label": "NBA", "sport": "basketball", "name": "NBA", "color": "c9082a"},
    "wnba":  {"path": "basketball/wnba", "label": "WNBA", "sport": "basketball", "name": "WNBA", "color": "ff6f00"},
    "ncaam": {"path": "basketball/mens-college-basketball", "label": "NCAAM", "sport": "basketball", "name": "Men's College Basketball", "color": "0b3d91"},
    "ncaaw": {"path": "basketball/womens-college-basketball", "label": "NCAAW", "sport": "basketball", "name": "Women's College Basketball", "color": "7b2cbf"},
    "mlb":   {"path": "baseball/mlb", "label": "MLB", "sport": "baseball", "name": "MLB", "color": "002d72"},
    "nhl":   {"path": "hockey/nhl", "label": "NHL", "sport": "hockey", "name": "NHL", "color": "555555"},
    "epl":   {"path": "soccer/eng.1", "label": "EPL", "sport": "soccer", "name": "Premier League", "color": "3d195b"},
    "mls":   {"path": "soccer/usa.1", "label": "MLS", "sport": "soccer", "name": "MLS", "color": "1a1a1a"},
    "ucl":   {"path": "soccer/uefa.champions", "label": "UCL", "sport": "soccer", "name": "Champions League", "color": "0e1e5b"},
    "laliga": {"path": "soccer/esp.1", "label": "LIGA", "sport": "soccer", "name": "La Liga", "color": "ee8707"},
}

UA = "Mozilla/5.0 (X11; Linux) ScoreTime/0.1"


def _get_json(url: str, timeout: float = 10.0) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_scoreboard_raw(league: str, date: str | None = None) -> dict[str, Any]:
    """date = 'YYYYMMDD' (optional; ESPN defaults to the current 'sports day')."""
    url = f"{BASE}/{LEAGUES[league]['path']}/scoreboard"
    q = ["limit=200"]
    if date:
        q.append(f"dates={date}")
    if league == "ncaaf":
        q.append("groups=80")   # all FBS games, not just ranked
    elif league in ("ncaam", "ncaaw"):
        q.append("groups=50")   # all D-I games
    return _get_json(url + "?" + "&".join(q))


def fetch_teams_raw(league: str) -> dict[str, Any]:
    return _get_json(f"{BASE}/{LEAGUES[league]['path']}/teams?limit=1000")


# --------------------------------------------------------------------------- #
# Normalization: everything downstream (server, UI, LED renderer) uses this.
# --------------------------------------------------------------------------- #

def _ordinal_period(sport: str, period: int) -> str:
    if sport in ("football", "basketball"):
        return f"Q{period}" if period <= 4 else ("OT" if period == 5 else f"{period - 4}OT")
    if sport == "hockey":
        return f"P{period}" if period <= 3 else ("OT" if period == 4 else "SO")
    return str(period)


def _status_text(sport: str, comp: dict[str, Any], status: dict[str, Any], start: datetime, tz) -> tuple[str, str]:
    """Return (line1, line2) short status for a 2-line LED status column."""
    st = status.get("type", {})
    state = st.get("state", "pre")
    short = (st.get("shortDetail") or st.get("detail") or "").upper()
    if state == "pre":
        if st.get("name") == "STATUS_POSTPONED":
            return ("PPD", "")
        local = start.astimezone(tz)
        h = local.strftime("%I:%M").lstrip("0")
        return (h, local.strftime("%p"))
    if state == "post":
        if "OT" in short or "SO" in short:
            return ("FINAL", short.split("/")[-1].strip() if "/" in short else "OT")
        if sport == "baseball" and "/" in short:      # "FINAL/10"
            return ("FINAL", short.split("/")[-1].strip())
        return ("FINAL", "")
    # in progress
    period = int(status.get("period") or 0)
    clock = status.get("displayClock") or ""
    if st.get("name") == "STATUS_HALFTIME":
        return ("HALF", "")
    if st.get("name") == "STATUS_END_PERIOD":
        return ("END", _ordinal_period(sport, period))
    if sport == "baseball":
        # shortDetail like "Bot 7th" / "Top 3rd" / "Mid 5th"
        parts = short.split()
        half = parts[0][:3] if parts else ""
        return (half, str(period))
    if sport == "soccer":
        return (clock or short, "2H" if period >= 2 else "1H")
    return (_ordinal_period(sport, period), clock)


def _team(c: dict[str, Any]) -> dict[str, Any]:
    t = c.get("team", {})
    rec = ""
    for r in c.get("records", []) or []:
        if r.get("type") in ("total", None) or r.get("name") == "overall":
            rec = r.get("summary", "")
            break
    return {
        "id": str(t.get("id", "")),
        "abbr": (t.get("abbreviation") or t.get("shortDisplayName") or "?")[:4].upper(),
        "name": t.get("displayName") or t.get("name") or "",
        "short": t.get("shortDisplayName") or t.get("name") or "",
        "logo": t.get("logo", ""),
        "color": (t.get("color") or "444444").lower(),
        "alt_color": (t.get("alternateColor") or "ffffff").lower(),
        "score": c.get("score", ""),
        "record": rec,
        "rank": (c.get("curatedRank") or {}).get("current") if (c.get("curatedRank") or {}).get("current", 99) <= 25 else None,
    }


def normalize_scoreboard(league: str, raw: dict[str, Any], tz=None) -> list[dict[str, Any]]:
    tz = tz or datetime.now().astimezone().tzinfo
    sport = LEAGUES[league]["sport"]
    games: list[dict[str, Any]] = []
    for ev in raw.get("events", []):
        comp = (ev.get("competitions") or [{}])[0]
        status = comp.get("status") or ev.get("status") or {}
        start = datetime.fromisoformat(ev["date"].replace("Z", "+00:00"))
        comps = comp.get("competitors", [])
        home = next((c for c in comps if c.get("homeAway") == "home"), comps[0] if comps else {})
        away = next((c for c in comps if c.get("homeAway") == "away"), comps[-1] if comps else {})
        state = status.get("type", {}).get("state", "pre")
        l1, l2 = _status_text(sport, comp, status, start, tz)
        sit = comp.get("situation") or {}
        situation: dict[str, Any] = {}
        if state == "in" and sit:
            if sport == "football":
                situation = {
                    "possession": str(sit.get("possession", "")),
                    "down": sit.get("shortDownDistanceText", ""),
                    "spot": sit.get("possessionText", ""),
                    "redzone": bool(sit.get("isRedZone")),
                }
            elif sport == "baseball":
                situation = {
                    "on1": bool(sit.get("onFirst")), "on2": bool(sit.get("onSecond")),
                    "on3": bool(sit.get("onThird")), "outs": int(sit.get("outs") or 0),
                    "balls": int(sit.get("balls") or 0), "strikes": int(sit.get("strikes") or 0),
                }
        games.append({
            "id": str(ev.get("id")),
            "league": league,
            "league_label": LEAGUES[league]["label"],
            "sport": sport,
            "state": state,
            "status": [l1, l2],
            "detail": status.get("type", {}).get("shortDetail", ""),
            "start": start.astimezone(timezone.utc).isoformat(),
            "name": ev.get("shortName") or ev.get("name", ""),
            "broadcast": ", ".join(b for x in comp.get("broadcasts", []) or [] for b in x.get("names", [])),
            "home": _team(home),
            "away": _team(away),
            "situation": situation,
        })
    # live first, then upcoming by start, then finals
    order = {"in": 0, "pre": 1, "post": 2}
    games.sort(key=lambda g: (order.get(g["state"], 3), g["start"]))
    return games


def normalize_teams(league: str, raw: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for sp in raw.get("sports", []):
        for lg in sp.get("leagues", []):
            for item in lg.get("teams", []):
                t = item.get("team", item)
                logos = t.get("logos") or []
                out.append({
                    "id": str(t.get("id")),
                    "abbr": (t.get("abbreviation") or "")[:4].upper(),
                    "name": t.get("displayName", ""),
                    "short": t.get("shortDisplayName", ""),
                    "color": (t.get("color") or "444444").lower(),
                    "alt_color": (t.get("alternateColor") or "ffffff").lower(),
                    "logo": logos[0]["href"] if logos else "",
                })
    out.sort(key=lambda t: t["name"])
    return out


# --------------------------------------------------------------------------- #
# Game summary (game mode extras): last play, team stats, win probability
# --------------------------------------------------------------------------- #
# (ESPN stat name, board label). Baseball stats are grouped: "group.name".
SUMMARY_STATS: dict[str, list[tuple[str, str]]] = {
    "football": [("totalYards", "YARDS"), ("netPassingYards", "PASS"), ("rushingYards", "RUSH"),
                 ("turnovers", "TURNOVERS"), ("thirdDownEff", "3RD DOWN"), ("possessionTime", "POSS")],
    "basketball": [("fieldGoalPct", "FG%"), ("threePointFieldGoalsMade-threePointFieldGoalsAttempted", "3PT"),
                   ("totalRebounds", "REB"), ("assists", "AST"), ("turnovers", "TO")],
    "hockey": [("shotsTotal", "SHOTS"), ("hits", "HITS"), ("powerPlayGoals", "PP GOALS"),
               ("faceoffPercent", "FACEOFF%"), ("penaltyMinutes", "PIM")],
    "soccer": [("possessionPct", "POSS%"), ("totalShots", "SHOTS"), ("shotsOnTarget", "ON TARGET"),
               ("wonCorners", "CORNERS"), ("foulsCommitted", "FOULS")],
    "baseball": [("batting.hits", "HITS"), ("fielding.errors", "ERRORS"), ("batting.strikeouts", "K"),
                 ("batting.walks", "WALKS")],
}
_SKIP_PLAY = re.compile(r"enters the game|^pitch \d+ ?:|pitches to|timeout|^end of|^start of|^game end", re.I)


def fetch_summary_raw(league: str, event_id: str) -> dict[str, Any]:
    return _get_json(f"{BASE}/{LEAGUES[league]['path']}/summary?event={urllib.parse.quote(event_id)}")


def _last_play(sport: str, raw: dict[str, Any]) -> str:
    texts: list[str] = []
    if sport == "football":
        drives = raw.get("drives") or {}
        cur = drives.get("current") or {}
        plays = (cur.get("plays") or []) or ((drives.get("previous") or [{}])[-1].get("plays") or [])
        texts = [p.get("text", "") for p in plays]
    elif sport == "soccer":
        texts = [c.get("text", "") for c in (raw.get("commentary") or raw.get("keyEvents") or [])]
    else:
        plays = raw.get("plays") or []
        if sport == "baseball":   # the result of each at-bat, not every pitch
            plays = [p for p in plays if (p.get("type") or {}).get("type") == "play-result"] or plays
        texts = [p.get("text") or "" for p in plays]
    for t in reversed(texts):
        t = " ".join((t or "").split())
        if t and not _SKIP_PLAY.search(t) and t.upper() != "END GAME":
            return t[:160]
    return ""


def _team_stats(team: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for st in team.get("statistics") or []:
        if "stats" in st:                          # baseball: grouped
            for x in st.get("stats") or []:
                out[f"{st.get('name')}.{x.get('name')}"] = str(x.get("displayValue", ""))
        else:
            out[str(st.get("name"))] = str(st.get("displayValue", ""))
    return out


def normalize_summary(league: str, raw: dict[str, Any], game: dict[str, Any]) -> dict[str, Any]:
    """Extras for game mode: {"last_play": str, "stats": [[label, away, home]], "winprob": home 0-1 | None}."""
    sport = LEAGUES[league]["sport"]
    by_side: dict[str, dict[str, str]] = {}
    for t in (raw.get("boxscore") or {}).get("teams") or []:
        tid = str((t.get("team") or {}).get("id", ""))
        side = t.get("homeAway") or ("home" if tid == game["home"]["id"] else "away")
        by_side[side] = _team_stats(t)
    stats = []
    if "away" in by_side and "home" in by_side:
        for key, label in SUMMARY_STATS.get(sport, []):
            a, h = by_side["away"].get(key), by_side["home"].get(key)
            if a not in (None, "") and h not in (None, ""):
                stats.append([label, a, h])
    wp = raw.get("winprobability") or []
    winprob = None
    if wp and isinstance(wp[-1].get("homeWinPercentage"), (int, float)):
        winprob = round(float(wp[-1]["homeWinPercentage"]), 3)
    return {"last_play": _last_play(sport, raw), "stats": stats, "winprob": winprob}


class ScoreCache:
    """Tiny TTL cache so N devices/users cost 1 ESPN request per league per TTL."""

    def __init__(self, live_ttl: float = 20, idle_ttl: float = 120, teams_ttl: float = 86400):
        self.live_ttl, self.idle_ttl, self.teams_ttl = live_ttl, idle_ttl, teams_ttl
        self._scores: dict[str, tuple[float, float, list]] = {}
        self._teams: dict[str, tuple[float, list]] = {}
        self._summaries: dict[str, tuple[float, float, dict]] = {}

    def games(self, league: str, tz=None) -> list[dict[str, Any]]:
        now = time.time()
        hit = self._scores.get(league)
        if hit and now - hit[0] < hit[1]:
            return hit[2]
        try:
            games = normalize_scoreboard(league, fetch_scoreboard_raw(league), tz)
        except Exception:
            if hit:                      # serve stale data rather than nothing
                return hit[2]
            raise
        ttl = self.live_ttl if any(g["state"] == "in" for g in games) else self.idle_ttl
        self._scores[league] = (now, ttl, games)
        return games

    def summary(self, league: str, game: dict[str, Any]) -> dict[str, Any]:
        """Game mode extras, cached like scores (live games refresh every live_ttl)."""
        key, now = f"{league}:{game['id']}", time.time()
        hit = self._summaries.get(key)
        if hit and now - hit[0] < hit[1]:
            return hit[2]
        try:
            extras = normalize_summary(league, fetch_summary_raw(league, game["id"]), game)
        except Exception:
            if hit:
                return hit[2]
            raise
        ttl = self.live_ttl if game["state"] == "in" else self.idle_ttl * 5
        self._summaries[key] = (now, ttl, extras)
        if len(self._summaries) > 200:             # forget old games
            for k in sorted(self._summaries, key=lambda k: self._summaries[k][0])[:100]:
                del self._summaries[k]
        return extras

    def teams(self, league: str) -> list[dict[str, Any]]:
        now = time.time()
        hit = self._teams.get(league)
        if hit and now - hit[0] < self.teams_ttl:
            return hit[1]
        teams = normalize_teams(league, fetch_teams_raw(league))
        self._teams[league] = (now, teams)
        return teams


def select_games(all_games: dict[str, list[dict]], selection: dict[str, Any]) -> list[dict[str, Any]]:
    """
    selection = {
      "leagues": {"nfl": {"mode": "all"|"teams"|"off", "teams": ["12","25"]}, ...},
      "pinned": ["401547xxx", ...],          # specific game ids (always shown)
      "hide_final": false
    }
    """
    focus = selection.get("focus") or {}
    if focus.get("game_id"):
        # Game mode: one game held on the board; only the chosen team's scores flash.
        for g in all_games.get(focus.get("league", ""), []):
            if g["id"] == focus["game_id"]:
                team = str(focus.get("team_id") or "")
                return [{**g, "alert_teams": [team] if team else [], "focus_team": team}]
        # game no longer on ESPN's scoreboard (e.g. the next day): back to normal
    pinned = set(selection.get("pinned", []))
    out = []
    for league, games in all_games.items():
        cfg = selection.get("leagues", {}).get(league, {"mode": "off"})
        teams = set(cfg.get("teams", []))
        for g in games:
            show = (
                g["id"] in pinned
                or cfg.get("mode") == "all"
                or (cfg.get("mode") == "teams" and (g["home"]["id"] in teams or g["away"]["id"] in teams))
            )
            if show and selection.get("hide_final") and g["state"] == "post" and g["id"] not in pinned:
                show = False
            if show:
                # Which teams' scores should trigger an on-board alert: your teams,
                # and both teams of a pinned game ("all games" mode alone would be too noisy).
                alert = {g["home"]["id"], g["away"]["id"]} if g["id"] in pinned else \
                    {t for t in (g["home"]["id"], g["away"]["id"]) if cfg.get("mode") == "teams" and t in teams}
                out.append({**g, "alert_teams": sorted(alert)})
    return out
