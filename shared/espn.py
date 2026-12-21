"""
ESPN scoreboard client + normalizer.

ESPN's site API is public but UNOFFICIAL and undocumented: no key, no SLA,
and it can change or rate-limit (403) without notice. Keep polling gentle
(the cloud server caches each league for ~5s while live no matter how many devices),
and keep the normalizer here as the ONLY place that knows ESPN's schema, so
swapping to another provider later only touches this file.
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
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


def _int(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _field_spot(sit: dict[str, Any], home_abbr: str, away_abbr: str) -> dict[str, Any]:
    """Where the ball is, for the mini field in game mode.
    ball: yards from the HOME team's goal line (0-100), as ESPN's yardLine counts.
    togo: yards to a first down; goal: it's "& Goal"; down_n: 1-4 (0 on kickoffs)."""
    ball = None
    m = re.match(r"^\s*([A-Za-z&.]+)?\s*(\d{1,2})\s*$", str(sit.get("possessionText") or ""))
    if m:
        side, n = (m.group(1) or "").upper()[:4], int(m.group(2))
        if n == 50:
            ball = 50
        elif side and side == home_abbr:
            ball = n
        elif side and side == away_abbr:
            ball = 100 - n
    if ball is None:
        yl = _int(sit.get("yardLine"))
        if yl is not None and 0 <= yl <= 100:
            ball = yl
    if ball is None:
        return {}
    text = str(sit.get("shortDownDistanceText") or sit.get("downDistanceText") or "")
    return {"ball": ball, "togo": _int(sit.get("distance")) or 0, "down_n": _int(sit.get("down")) or 0,
            "goal": "goal" in text.lower()}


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
                situation.update(_field_spot(sit, _team(home)["abbr"], _team(away)["abbr"]))
            elif sport == "baseball":
                situation = {
                    "on1": bool(sit.get("onFirst")), "on2": bool(sit.get("onSecond")),
                    "on3": bool(sit.get("onThird")), "outs": int(sit.get("outs") or 0),
                    "balls": int(sit.get("balls") or 0), "strikes": int(sit.get("strikes") or 0),
                    # tells a home run from other runs (for the animation)
                    "last_play": str((sit.get("lastPlay") or {}).get("text") or "")[:120],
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


# --------------------------------------------------------------------------- #
# Between games: next game for a team, division standings
# --------------------------------------------------------------------------- #
def fetch_team_schedule_raw(league: str, team_id: str) -> dict[str, Any]:
    return _get_json(f"{BASE}/{LEAGUES[league]['path']}/teams/{urllib.parse.quote(str(team_id))}/schedule")


def fetch_standings_raw(league: str, level: int = 3) -> dict[str, Any]:
    # standings live under /apis/v2/, not /apis/site/v2/. level 3 = divisions, 2 = conferences
    return _get_json(f"https://site.api.espn.com/apis/v2/sports/{LEAGUES[league]['path']}/standings?level={level}")


def next_game(league: str, raw: dict[str, Any], team_id: str, teams: list[dict] | None = None,
              now: datetime | None = None) -> dict[str, Any] | None:
    """The team's next game that hasn't started, shaped like a scoreboard game (state 'pre')."""
    now = now or datetime.now(timezone.utc)
    by_id = {t["id"]: t for t in teams or []}
    best = None
    for ev in raw.get("events") or []:
        comp = (ev.get("competitions") or [{}])[0]
        if ((comp.get("status") or ev.get("status") or {}).get("type") or {}).get("state", "pre") != "pre":
            continue
        try:
            start = datetime.fromisoformat(ev["date"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        if start < now - timedelta(hours=6) or (best and start >= best[0]):
            continue
        best = (start, ev, comp)
    if not best:
        return None
    start, ev, comp = best
    sides = {}
    for c in comp.get("competitors") or []:
        t = c.get("team") or {}
        tid = str(t.get("id", ""))
        known = by_id.get(tid, {})
        logos = t.get("logos") or []
        sides[c.get("homeAway", "home")] = {
            "id": tid, "abbr": (t.get("abbreviation") or known.get("abbr") or "?")[:4].upper(),
            "name": t.get("displayName") or known.get("name", ""), "short": t.get("shortDisplayName") or known.get("short", ""),
            "logo": known.get("logo") or (logos[0]["href"] if logos else ""),
            "color": known.get("color", "444444"), "alt_color": known.get("alt_color", "ffffff"),
            "score": "", "record": "", "rank": None,
        }
    if "home" not in sides or "away" not in sides:
        return None
    time_valid = comp.get("timeValid", ev.get("timeValid", True)) is not False
    bc = ", ".join((b.get("media") or {}).get("shortName", "") for b in comp.get("broadcasts") or [] if b.get("media"))
    return {
        "id": str(ev.get("id")), "league": league, "league_label": LEAGUES[league]["label"],
        "sport": LEAGUES[league]["sport"], "state": "pre", "status": ["", ""], "detail": "",
        "start": start.astimezone(timezone.utc).isoformat(), "time_valid": time_valid,
        "name": ev.get("shortName", ""), "broadcast": bc, "home": sides["home"], "away": sides["away"],
        "situation": {}, "for_team": str(team_id),
    }


def next_countdown(teams: list[tuple[str, str]], games: list[dict], next_game) -> dict | None:
    """The soonest game that hasn't started for any of `teams` (league, team id): today's
    scoreboard first, then each team's schedule (next_game(league, team_id))."""
    found = [g for g in games if g.get("state") == "pre"
             and any(lg == g.get("league") and t in (g["home"]["id"], g["away"]["id"]) for lg, t in teams)]
    for lg, t in teams[:8]:
        try:
            g = next_game(lg, t)
        except Exception:
            g = None
        if g:
            found.append(g)
    started = {g["id"] for g in games if g.get("state") != "pre"}     # the schedule is cached longer
    found = [g for g in found if g.get("time_valid") is not False and g["id"] not in started]
    return min(found, key=lambda g: g["start"]) if found else None


# --------------------------------------------------------------------------- #
# Favorite players: roster lists and one-line box score stats
# --------------------------------------------------------------------------- #
def fetch_roster_raw(league: str, team_id: str) -> dict[str, Any]:
    return _get_json(f"{BASE}/{LEAGUES[league]['path']}/teams/{urllib.parse.quote(str(team_id))}/roster")


def normalize_roster(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Football, hockey and baseball group players by position; basketball and soccer don't."""
    items = []
    for a in raw.get("athletes") or []:
        items += a["items"] if isinstance(a, dict) and "items" in a else [a]
    out = []
    for a in items:
        if not a.get("id"):
            continue
        name = a.get("displayName") or a.get("fullName") or ""
        out.append({"id": str(a["id"]), "name": name, "short": (a.get("shortName") or name)[:24],
                    "pos": ((a.get("position") or {}).get("abbreviation") or "")[:4], "jersey": str(a.get("jersey") or "")})
    return sorted(out, key=lambda p: p["name"].split(" ")[-1] + " " + p["name"])


def event_brief(ev: dict[str, Any], team_id: str) -> dict[str, Any]:
    """Schedule event -> {id, date, opp, home, result} from one team's point of view."""
    comp = (ev.get("competitions") or [{}])[0]
    me = opp = None
    for c in comp.get("competitors") or []:
        if str((c.get("team") or {}).get("id")) == str(team_id):
            me = c
        else:
            opp = c
    def score(c):
        sc = (c or {}).get("score")
        return str(sc.get("displayValue", sc.get("value", "")) if isinstance(sc, dict) else (sc or "")).split(".")[0]
    result = ""
    if me and opp and score(me) and score(opp):
        a, b = _num(score(me)), _num(score(opp))
        result = f"{'W' if a > b else 'L' if a < b else 'T'} {score(me)}-{score(opp)}"
    return {"id": str(ev.get("id")), "date": ev.get("date", ""), "home": (me or {}).get("homeAway") == "home",
            "opp": ((((opp or {}).get("team") or {}).get("abbreviation")) or "?")[:4].upper(), "result": result}


def last_completed(raw: dict[str, Any]) -> dict[str, Any] | None:
    """The most recent finished game in a team schedule response."""
    best = None
    for ev in raw.get("events") or []:
        comp = (ev.get("competitions") or [{}])[0]
        if ((comp.get("status") or ev.get("status") or {}).get("type") or {}).get("state") != "post":
            continue
        if best is None or ev.get("date", "") > best.get("date", ""):
            best = ev
    return best


def _num(v: Any) -> float:
    try:
        return float(str(v).replace("+", ""))
    except (TypeError, ValueError):
        return 0.0


def _n(v: Any) -> str:
    return str(v if v not in (None, "") else "0")


def stat_line(sport: str, groups: dict[str, dict[str, str]]) -> str:
    """One short line from a player's box score groups ({group: {label: value}})."""
    parts: list[str] = []
    if sport == "football":
        p, r, c = groups.get("passing"), groups.get("rushing"), groups.get("receiving")
        d, k = groups.get("defensive"), groups.get("kicking")
        if p:
            s = f"{_n(p.get('C/ATT'))} {_n(p.get('YDS'))} YDS"
            s += f" {p['TD']} TD" if _num(p.get("TD")) else ""
            s += f" {p['INT']} INT" if _num(p.get("INT")) else ""
            parts.append(s)
        if r and (_num(r.get("CAR")) or not p):
            parts.append(f"{_n(r.get('CAR'))} CAR {_n(r.get('YDS'))} YDS" + (f" {r['TD']} TD" if _num(r.get("TD")) else ""))
        if c:
            parts.append(f"{_n(c.get('REC'))} REC {_n(c.get('YDS'))} YDS" + (f" {c['TD']} TD" if _num(c.get("TD")) else ""))
        if d and not (p or r or c):
            s = f"{_n(d.get('TOT'))} TKL"
            s += f" {d['SACKS']} SACK" if _num(d.get("SACKS")) else ""
            ints = groups.get("interceptions") or {}
            s += f" {ints['INT']} INT" if _num(ints.get("INT")) else ""
            parts.append(s)
        if k:
            parts.append(f"FG {_n(k.get('FG'))} XP {_n(k.get('XP'))}")
        return ", ".join(parts[:2])
    if sport == "basketball":
        b = next(iter(groups.values()), {})
        if not b or not _num(b.get("MIN")) and not _num(b.get("PTS")):
            return "DID NOT PLAY"
        s = f"{_n(b.get('PTS'))} PTS {_n(b.get('REB'))} REB {_n(b.get('AST'))} AST"
        threes = str(b.get("3PT") or "0").split("-")[0]
        return s + (f" {threes} 3PM" if _num(threes) else "")
    if sport == "hockey":
        g = groups.get("goalies")
        if g:
            return f"{_n(g.get('SV'))} SV {_n(g.get('GA'))} GA" + (f" {g['SV%']}" if g.get("SV%") else "")
        sk = next((v for k, v in groups.items() if k != "goalies"), {})
        pm = str(sk.get("+/-") or "0")
        return f"{_n(sk.get('G'))} G {_n(sk.get('A'))} A {_n(sk.get('SOG') or sk.get('S'))} SOG {pm if pm.startswith('-') or pm == '0' else '+' + pm.lstrip('+')}"
    if sport == "baseball":
        bat, pit = groups.get("batting"), groups.get("pitching")
        if pit:
            parts.append(f"{_n(pit.get('IP'))} IP {_n(pit.get('K'))} K {_n(pit.get('ER'))} ER")
        if bat and (_num(bat.get("AB")) or _num(bat.get("BB")) or not pit):
            s = _n(bat.get("H-AB"))
            s += f" {bat['HR']} HR" if _num(bat.get("HR")) else ""
            s += f" {bat['RBI']} RBI" if _num(bat.get("RBI")) else ""
            s += f" {bat['BB']} BB" if _num(bat.get("BB")) else ""
            parts.append(s)
        return ", ".join(parts)
    if sport == "soccer":
        st = groups.get("soccer") or {}
        if not _num(st.get("APP")):
            return "DID NOT PLAY"
        if _num(st.get("SV")) or _num(st.get("SHF")):
            sv = _n(st.get("SV"))
            return f"{sv} SAVE{'' if sv == '1' else 'S'} {_n(st.get('GA'))} GA"
        sh = _n(st.get("SHOT"))
        s = f"{_n(st.get('G'))} G {_n(st.get('A'))} A {sh} SHOT{'' if sh == '1' else 'S'}"
        return s + (" YELLOW" if _num(st.get("YC")) else "") + (" RED" if _num(st.get("RC")) else "")
    return ""


def player_lines(league: str, raw: dict[str, Any]) -> dict[str, str]:
    """athlete id -> stat line, for every player in a game summary."""
    sport = LEAGUES[league]["sport"]
    groups: dict[str, dict[str, dict[str, str]]] = {}
    for team in (raw.get("boxscore") or {}).get("players") or []:
        for st in team.get("statistics") or []:
            labels = st.get("labels") or st.get("keys") or []
            gname = st.get("name") or st.get("type") or "stats"
            for a in st.get("athletes") or []:
                aid = str((a.get("athlete") or {}).get("id", ""))
                vals = a.get("stats") or []
                if aid and vals:
                    groups.setdefault(aid, {})[gname] = dict(zip(labels, vals))
    for side in raw.get("rosters") or []:                 # soccer keeps player stats here
        for p in side.get("roster") or []:
            aid = str((p.get("athlete") or {}).get("id", ""))
            if aid:
                groups.setdefault(aid, {})["soccer"] = {x.get("abbreviation"): x.get("displayValue") for x in p.get("stats") or []}
    return {aid: line for aid, g in groups.items() if (line := stat_line(sport, g))}


def _stat_map(entry: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for st in entry.get("stats") or []:
        out[st.get("name")] = st.get("value", st.get("displayValue"))
        out[str(st.get("name")) + "!"] = st.get("displayValue")
    return out


def normalize_standings(league: str, raw: dict[str, Any]) -> list[dict[str, Any]]:
    """[{name, teams: [{id, abbr, logo, record, extra}]}] per division/conference, best first."""
    sport = LEAGUES[league]["sport"]
    groups: list[dict] = []

    def walk(n):
        if (n.get("standings") or {}).get("entries"):
            groups.append(n)
        for ch in n.get("children") or []:
            walk(ch)
    walk(raw)
    out = []
    for g in groups:
        name = g.get("shortName") or g.get("name") or ""
        name = name.replace(" Division", "")
        if sport == "soccer":
            name = LEAGUES[league]["name"]
        rows = []
        for en in g["standings"]["entries"]:
            t, st = en.get("team") or {}, _stat_map(en)
            num = lambda k: float(st.get(k) or 0)
            w, l = int(num("wins")), int(num("losses"))
            if sport == "hockey":
                rec, extra = f"{w}-{l}-{int(num('otLosses'))}", f"{int(num('points'))} PTS"
                key = (-num("points"), -w)
            elif sport == "soccer":
                rec, extra = f"{w}-{int(num('ties'))}-{l}", f"{int(num('points'))} PTS"
                key = (num("rank") or 99, -num("points"))
            else:
                ties = int(num("ties"))
                rec = f"{w}-{l}" + (f"-{ties}" if ties else "")
                gb = st.get("gamesBehind!") or ""
                extra = "" if gb in ("", "-", "0", "0.0") else f"{gb} GB"
                key = (-num("winPercent"), -w)
            logos = t.get("logos") or []
            rows.append({"id": str(t.get("id", "")), "abbr": (t.get("abbreviation") or "?")[:4].upper(),
                         "logo": logos[0]["href"] if logos else "", "record": rec, "extra": extra, "_k": key})
        rows.sort(key=lambda r: r["_k"])
        for r in rows:
            r.pop("_k")
        out.append({"name": name.upper(), "teams": rows})
    return out


def standings_for_team(groups: list[dict], team_id: str, window: int = 5) -> dict[str, Any] | None:
    """The team's group, trimmed to `window` teams around it (big conferences / league tables)."""
    for g in groups:
        ids = [t["id"] for t in g["teams"]]
        if team_id in ids:
            i = ids.index(team_id)
            lo = max(0, min(i - window // 2, len(ids) - window))
            teams = [{**t, "rank": lo + k + 1} for k, t in enumerate(g["teams"][lo:lo + window])]
            return {"name": g["name"], "team_id": team_id, "teams": teams}
    return None


# --------------------------------------------------------------------------- #
# Playoffs: the playoff picture race in the regular season, the bracket after
# --------------------------------------------------------------------------- #
# Playoff spots per conference (per league for one_table). playin = last play-in seed.
# bracket_match: only postseason games whose note has this text (college bowls aren't playoffs).
PLAYOFFS: dict[str, dict[str, Any]] = {
    "nfl": {"in": 7},
    "nba": {"in": 6, "playin": 10},
    "wnba": {"in": 8, "one_table": True},
    "nhl": {"in": 8},
    "mlb": {"in": 6},
    "mls": {"in": 9},
    "ncaaf": {"bracket_match": "College Football Playoff"},
}
_CLINCHED = {"x", "y", "z", "*", "w", "p", "c"}


def _season_of(raw: dict[str, Any]) -> dict[str, Any]:
    """{'year': 2026, 'type': 2} from a scoreboard response (type 1 pre, 2 regular, 3 post, 4 off)."""
    s = ((raw.get("leagues") or [{}])[0]).get("season") or {}
    return {"year": int(s.get("year") or 0), "type": int((s.get("type") or {}).get("type") or 0)}


def _margin(sport: str, a: dict[str, float], b: dict[str, float]) -> str:
    """How far team a is ahead of team b: games for W-L sports, points for hockey and soccer."""
    if sport in ("hockey", "soccer"):
        d = a["points"] - b["points"]
        txt = f"{d:+.0f}"
    else:
        d = ((a["wins"] - b["wins"]) + (b["losses"] - a["losses"])) / 2
        txt = f"{d:+.1f}".replace(".0", "")
    return "EVEN" if d == 0 else txt


def normalize_playoff_race(league: str, raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Conference standings in playoff-seed order (from standings?level=2):
    [{name, cut, playin, teams: [{id, abbr, logo, record, seed, zone, note}]}].
    zone is in / playin / out; note is IN or OUT once clinched or eliminated, otherwise
    how far ahead of the first team out (or behind the last team in)."""
    cfg = PLAYOFFS.get(league) or {}
    if not cfg.get("in"):
        return []
    sport = LEAGUES[league]["sport"]
    groups: list[dict] = []

    def walk(n):
        if (n.get("standings") or {}).get("entries"):
            groups.append(n)
        for ch in n.get("children") or []:
            walk(ch)
    walk(raw)
    if cfg.get("one_table") and groups:
        groups = [{"name": LEAGUES[league]["name"],
                   "standings": {"entries": [e for g in groups for e in g["standings"]["entries"]]}}]
    out = []
    cut, playin = cfg["in"], cfg.get("playin") or cfg["in"]
    for g in groups:
        rows = []
        for en in g["standings"]["entries"]:
            t, st = en.get("team") or {}, _stat_map(en)
            seed = int(_num(st.get("playoffSeed")))
            if seed <= 0:
                continue
            nums = {k: _num(st.get(k)) for k in ("wins", "losses", "ties", "otLosses", "points")}
            w, l = int(nums["wins"]), int(nums["losses"])
            if sport == "hockey":
                rec = f"{w}-{l}-{int(nums['otLosses'])}"
            elif sport == "soccer":
                rec = f"{w}-{int(nums['ties'])}-{l}"
            else:
                rec = f"{w}-{l}" + (f"-{int(nums['ties'])}" if nums["ties"] else "")
            logos = t.get("logos") or []
            rows.append({"id": str(t.get("id", "")), "abbr": (t.get("abbreviation") or "?")[:4].upper(),
                         "logo": logos[0]["href"] if logos else "", "record": rec, "seed": seed,
                         "_n": nums, "_c": str(st.get("clincher!") or st.get("clincher") or "").lower()})
        if len(rows) <= cut:
            continue
        rows.sort(key=lambda r: r["seed"])
        for i, r in enumerate(rows):
            r["seed"] = i + 1                       # one_table merges conferences: renumber
        last_in, first_out = rows[cut - 1]["_n"], rows[cut]["_n"]
        for r in rows:
            r["zone"] = "in" if r["seed"] <= cut else "playin" if r["seed"] <= playin else "out"
            c = r.pop("_c")
            if c == "e":
                r["note"] = "OUT"
            elif c in _CLINCHED and r["seed"] <= cut:
                r["note"] = "IN"
            elif r["seed"] <= cut:
                r["note"] = _margin(sport, r["_n"], first_out)
            else:
                r["note"] = _margin(sport, r["_n"], last_in)
            r.pop("_n")
        name = (g.get("abbreviation") or g.get("shortName") or g.get("name") or "")
        name = re.sub(r"\s*Conference$", "", name).replace("American League", "AL").replace("National League", "NL")
        out.append({"name": name.upper(), "cut": cut, "playin": playin if playin > cut else None, "teams": rows})
    return out


def race_for_team(groups: list[dict], team_id: str, past_cut: int = 2) -> dict[str, Any] | None:
    """The team's conference: every playoff (and play-in) seed, a couple of teams chasing
    them, and the team itself if it's further down."""
    for g in groups:
        ids = [t["id"] for t in g["teams"]]
        if team_id not in ids:
            continue
        last = (g.get("playin") or g["cut"]) + past_cut
        teams = g["teams"][:last]
        if ids.index(team_id) >= last:
            teams = teams + [{**g["teams"][ids.index(team_id)], "gap": True}]
        return {"kind": "race", "name": g["name"], "cut": g["cut"], "playin": g.get("playin"),
                "team_id": team_id, "teams": teams}
    return None


def fetch_postseason_events(league: str, season: dict[str, Any], now: datetime | None = None) -> list[dict[str, Any]]:
    """Every postseason game so far (and scheduled). Football goes by playoff week;
    series sports by month (ESPN rejects long date ranges but takes dates=YYYYMM)."""
    url = f"{BASE}/{LEAGUES[league]['path']}/scoreboard"
    extra = "&groups=80" if league == "ncaaf" else ""
    events: dict[str, dict] = {}
    if LEAGUES[league]["sport"] == "football":
        weeks = range(1, 3) if league == "ncaaf" else range(1, 6)
        qs = [f"seasontype=3&dates={season['year']}&week={w}" for w in weeks]
    else:
        now = now or datetime.now(timezone.utc)
        months, y, m = [], now.year, now.month
        for _ in range(3):
            months.append(f"{y}{m:02d}")
            y, m = (y, m - 1) if m > 1 else (y - 1, 12)
        qs = [f"dates={ym}" for ym in reversed(months)]
    for q in qs:
        try:
            raw = _get_json(f"{url}?limit=400{extra}&{q}")
        except Exception:
            continue
        for ev in raw.get("events") or []:
            if (ev.get("season") or {}).get("type") == 3 and (ev.get("season") or {}).get("year") == season["year"]:
                events[str(ev.get("id"))] = ev
    return sorted(events.values(), key=lambda e: e.get("date", ""))


def _round_name(headline: str) -> str:
    h = re.split(r"\s+-\s+", headline)[0]
    h = re.sub(r"(?i)^college football playoff\s*", "", h)
    h = re.sub(r"(?i)\s+(at|presented by)\s+.*$", "", h)
    h = re.sub(r"(?i)\b(playoffs?|game)\b", "", h)
    return " ".join(h.split()).upper()


def normalize_bracket(league: str, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """[{name, matchups: [{teams: [away, home], state, series}]}] in the order rounds start.
    Each team is {id, abbr, logo, score, won}; for a best-of series score is series wins."""
    match = (PLAYOFFS.get(league) or {}).get("bracket_match")
    rounds: dict[str, dict] = {}
    for ev in events:
        comp = (ev.get("competitions") or [{}])[0]
        head = ((comp.get("notes") or [{}])[0]).get("headline") or ""
        if (match and match.lower() not in head.lower()) or re.search(r"(?i)pro bowl|all-star", head):
            continue
        name = _round_name(head) or "PLAYOFFS"
        comps = comp.get("competitors") or []
        comps = sorted(comps, key=lambda c: c.get("homeAway") != "away")
        teams = [_team(c) for c in comps][:2]
        if len(teams) < 2 or all(t["abbr"] in ("TBD", "?") for t in teams):
            continue
        state = ((comp.get("status") or ev.get("status") or {}).get("type") or {}).get("state", "pre")
        ser = comp.get("series") or {}
        r = rounds.setdefault(name, {"name": name, "start": ev.get("date", ""), "matchups": {}})
        if ser.get("type") == "playoff" and ser.get("competitors"):
            wins = {str(x.get("id")): int(x.get("wins") or 0) for x in ser["competitors"]}
            done = bool(ser.get("completed"))
            best = max(wins.values()) if wins else 0
            m = {"teams": [{"id": t["id"], "abbr": t["abbr"], "logo": t["logo"], "score": str(wins.get(t["id"], 0)),
                            "won": done and wins.get(t["id"], 0) == best} for t in teams],
                 "state": "post" if done else ("in" if state == "in" or best else "pre"), "series": True}
            key = "|".join(sorted(t["id"] for t in teams))
        else:
            m = {"teams": [{"id": t["id"], "abbr": t["abbr"], "logo": t["logo"],
                            "score": t["score"] if state != "pre" else "",
                            "won": state == "post" and bool(c.get("winner"))} for t, c in zip(teams, comps)],
                 "state": state, "series": False, "start": ev.get("date", "")}
            key = str(ev.get("id"))
        r["matchups"][key] = m                      # later games of a series replace earlier ones
    out = sorted(rounds.values(), key=lambda r: (r["start"], r["name"]))
    return [{"name": r["name"], "matchups": list(r["matchups"].values())} for r in out]


def _kicking_off(g: dict[str, Any], now: float) -> bool:
    """A game that starts within 10 minutes (or should have started): check often so the
    board switches to live and catches the first score right away."""
    if g.get("state") != "pre" or not g.get("start"):
        return False
    try:
        start = datetime.fromisoformat(g["start"]).timestamp()
    except (TypeError, ValueError):
        return False
    return start - 600 <= now <= start + 3600


class ScoreCache:
    """Tiny TTL cache so N devices/users cost 1 ESPN request per league per TTL."""

    # ESPN's own CDN caches the scoreboard for about 5 s, so asking more often gains nothing.
    # Live scores used to be cached for 20 s, which with the board's poll put it 20-35 s behind TV.
    def __init__(self, live_ttl: float = 5, idle_ttl: float = 120, teams_ttl: float = 86400,
                 extras_ttl: float = 10):
        self.live_ttl, self.idle_ttl, self.teams_ttl = live_ttl, idle_ttl, teams_ttl
        self.extras_ttl = extras_ttl     # game mode play-by-play and box scores (bigger responses)
        self._scores: dict[str, tuple[float, float, list]] = {}
        self._teams: dict[str, tuple[float, list]] = {}
        self._summaries: dict[str, tuple[float, float, dict]] = {}
        self._misc: dict[str, tuple[float, Any]] = {}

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
        ttl = self.live_ttl if any(g["state"] == "in" or _kicking_off(g, now) for g in games) else self.idle_ttl
        self._scores[league] = (now, ttl, games)
        return games

    def summary(self, league: str, game: dict[str, Any]) -> dict[str, Any]:
        """Game mode extras, cached like scores (live games refresh every extras_ttl)."""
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
        ttl = self.extras_ttl if game["state"] == "in" else self.idle_ttl * 5
        self._summaries[key] = (now, ttl, extras)
        if len(self._summaries) > 200:             # forget old games
            for k in sorted(self._summaries, key=lambda k: self._summaries[k][0])[:100]:
                del self._summaries[k]
        return extras

    def _ttl_get(self, key: str, ttl: float, make):
        now = time.time()
        hit = self._misc.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
        try:
            val = make()
        except Exception:
            if hit:
                return hit[1]
            raise
        self._misc[key] = (now, val)
        return val

    def next_game(self, league: str, team_id: str) -> dict[str, Any] | None:
        return self._ttl_get(f"next:{league}:{team_id}", 1800, lambda: next_game(
            league, fetch_team_schedule_raw(league, team_id), team_id, self.teams(league)))

    def roster(self, league: str, team_id: str) -> list[dict[str, Any]]:
        return self._ttl_get(f"roster:{league}:{team_id}", 43200, lambda: normalize_roster(fetch_roster_raw(league, team_id)))

    def last_game(self, league: str, team_id: str) -> dict[str, Any] | None:
        """Most recent finished game. In the off-season (or during playoffs) the default
        schedule can be empty, so fall back to the regular season, then last season."""
        def make():
            raw = fetch_team_schedule_raw(league, team_id)
            ev = last_completed(raw)
            if ev is None:
                base = f"{BASE}/{LEAGUES[league]['path']}/teams/{urllib.parse.quote(str(team_id))}/schedule"
                year = int(((raw.get("requestedSeason") or raw.get("season") or {}).get("year")) or 0)
                for q in ["seasontype=2"] + ([f"season={year - 1}"] if year else []):
                    ev = last_completed(_get_json(f"{base}?{q}"))
                    if ev:
                        break
            return ev
        return self._ttl_get(f"last:{league}:{team_id}", 1800, make)

    def box_lines(self, league: str, event_id: str, live: bool) -> dict[str, str]:
        return self._ttl_get(f"box:{league}:{event_id}:{live}", self.extras_ttl if live else 21600,
                             lambda: player_lines(league, fetch_summary_raw(league, event_id)))

    def season(self, league: str) -> dict[str, Any]:
        """{'year', 'type'} of the league's current season (3 = postseason)."""
        return self._ttl_get(f"season:{league}", 3600, lambda: _season_of(fetch_scoreboard_raw(league)))

    def playoffs(self, league: str, team_id: str | None = None) -> dict[str, Any] | None:
        """The playoff bracket during the postseason, otherwise the team's playoff picture race."""
        if league not in PLAYOFFS:
            return None
        season = self.season(league)
        if season["type"] == 3:
            rounds = self._ttl_get(f"bracket:{league}:{season['year']}", 300, lambda: normalize_bracket(
                league, fetch_postseason_events(league, season)))
            return {"kind": "bracket", "rounds": rounds, "team_id": team_id} if rounds else None
        if season["type"] != 2 or not team_id or not PLAYOFFS[league].get("in"):
            return None
        groups = self._ttl_get(f"race:{league}", 1800, lambda: normalize_playoff_race(
            league, fetch_standings_raw(league, level=2)))
        return race_for_team(groups, team_id)

    def standings(self, league: str) -> list[dict[str, Any]]:
        return self._ttl_get(f"standings:{league}", 1800, lambda: normalize_standings(league, fetch_standings_raw(league)))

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
