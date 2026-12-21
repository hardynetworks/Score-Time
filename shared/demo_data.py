"""
Offline demo data in ESPN's scoreboard JSON shape, so the whole pipeline
(normalizer -> selection -> LED renderer) runs with no network or hardware.
Scores tick forward a little every call so the simulator looks alive.
"""
from __future__ import annotations

import random
import time
from datetime import datetime, timedelta, timezone

_T0 = time.time()

# (league, away, home) with (id, abbr, displayName, color, alt)
_TEAMS = {
    "KC":  ("12", "KC", "Kansas City Chiefs", "e31837", "ffb612"),
    "BUF": ("2", "BUF", "Buffalo Bills", "00338d", "d50a0a"),
    "DAL": ("6", "DAL", "Dallas Cowboys", "002a5c", "b0b7bc"),
    "PHI": ("21", "PHI", "Philadelphia Eagles", "06424d", "a5acaf"),
    "GB":  ("9", "GB", "Green Bay Packers", "204e32", "ffb612"),
    "CHI": ("3", "CHI", "Chicago Bears", "0b1c3a", "e64100"),
    "BOS": ("2", "BOS", "Boston Celtics", "008348", "ffffff"),
    "LAL": ("13", "LAL", "Los Angeles Lakers", "552583", "fdb927"),
    "GSW": ("9", "GS", "Golden State Warriors", "1d428a", "fdb927"),
    "DEN": ("7", "DEN", "Denver Nuggets", "0e2240", "fec524"),
    "NYY": ("10", "NYY", "New York Yankees", "132448", "c4ced4"),
    "LAD": ("19", "LAD", "Los Angeles Dodgers", "005a9c", "ffffff"),
    "TOR": ("21", "TOR", "Toronto Maple Leafs", "003e7e", "ffffff"),
    "EDM": ("6", "EDM", "Edmonton Oilers", "00205b", "ff4c00"),
    "ARS": ("359", "ARS", "Arsenal", "ef0107", "ffffff"),
    "LIV": ("364", "LIV", "Liverpool", "c8102e", "ffffff"),
    "BAMA": ("333", "ALA", "Alabama Crimson Tide", "9e1b32", "ffffff"),
    "UGA": ("61", "UGA", "Georgia Bulldogs", "ba0c2f", "000000"),
}


def _comp(key, home_away, score, rec="10-4"):
    tid, abbr, name, color, alt = _TEAMS[key]
    return {
        "homeAway": home_away, "score": str(score),
        "team": {"id": tid, "abbreviation": abbr, "displayName": name,
                 "shortDisplayName": name.split()[-1], "color": color, "alternateColor": alt},
        "records": [{"type": "total", "summary": rec}],
    }


def _event(eid, away, home, a_sc, h_sc, state, period=0, clock="", short="", start_offset_h=0.0,
           name_status=None, situation=None, broadcast="ESPN"):
    start = datetime.now(timezone.utc) + timedelta(hours=start_offset_h)
    status = {
        "period": period, "displayClock": clock,
        "type": {"state": state, "shortDetail": short,
                 "name": name_status or {"pre": "STATUS_SCHEDULED", "in": "STATUS_IN_PROGRESS", "post": "STATUS_FINAL"}[state]},
    }
    comp = {"competitors": [_comp(home, "home", h_sc), _comp(away, "away", a_sc)],
            "status": status, "broadcasts": [{"names": [broadcast]}]}
    if situation:
        comp["situation"] = situation
    return {"id": eid, "date": start.isoformat().replace("+00:00", "Z"),
            "shortName": f"{_TEAMS[away][1]} @ {_TEAMS[home][1]}", "competitions": [comp]}


def _tick(base: int, every_s: float, amount=(0, 3)) -> int:
    """Deterministic-ish score growth based on wall time since import."""
    steps = int((time.time() - _T0) / every_s)
    rnd = random.Random(base)
    return base + sum(rnd.randint(*amount) for _ in range(steps))


def raw_scoreboard(league: str) -> dict:
    el = int(time.time() - _T0)
    if league == "nfl":
        clk = max(0, 312 - el)
        return {"events": [
            _event("401671801", "BUF", "KC", _tick(20, 45, (0, 7)), _tick(24, 50, (0, 7)), "in", 4,
                   f"{clk // 60}:{clk % 60:02d}", "4th", situation={"possession": "2", "shortDownDistanceText": "2nd & 6", "isRedZone": True,
                                                    "possessionText": "KC 14", "yardLine": 14, "down": 2, "distance": 6}),
            _event("401671802", "DAL", "PHI", 0, 0, "pre", start_offset_h=3.25, broadcast="NBC"),
            _event("401671803", "CHI", "GB", 17, 31, "post", 4, "0:00", "Final"),
        ]}
    if league == "ncaaf":
        return {"events": [_event("401628400", "UGA", "BAMA", 27, 30, "post", 5, "0:00", "Final/OT")]}
    if league == "nba":
        return {"events": [
            _event("401705001", "LAL", "BOS", _tick(88, 20), _tick(91, 20), "in", 3, "5:21", "5:21 - 3rd"),
            _event("401705002", "DEN", "GSW", 54, 49, "in", 2, "0.0", "Halftime", name_status="STATUS_HALFTIME"),
        ]}
    if league == "mlb":
        return {"events": [
            _event("401696001", "LAD", "NYY", 3, _tick(4, 90, (0, 1)), "in", 7, "", "Bot 7th",
                   situation={"onFirst": True, "onThird": True, "outs": 2, "balls": 1, "strikes": 2}),
        ]}
    if league == "nhl":
        return {"events": [_event("401687001", "EDM", "TOR", 2, 2, "in", 3, "8:44", "8:44 - 3rd")]}
    if league == "epl":
        return {"events": [_event("740901", "LIV", "ARS", 1, 2, "in", 2, f"{67 + el // 60}'", "67'")]}
    return {"events": []}


def raw_teams(league: str) -> dict:
    keys = {
        "nfl": ["KC", "BUF", "DAL", "PHI", "GB", "CHI"], "nba": ["BOS", "LAL", "GSW", "DEN"],
        "mlb": ["NYY", "LAD"], "nhl": ["TOR", "EDM"], "epl": ["ARS", "LIV"], "ncaaf": ["BAMA", "UGA"],
    }.get(league, [])
    teams = [{"team": {"id": _TEAMS[k][0], "abbreviation": _TEAMS[k][1], "displayName": _TEAMS[k][2],
                       "shortDisplayName": _TEAMS[k][2].split()[-1], "color": _TEAMS[k][3],
                       "alternateColor": _TEAMS[k][4]}} for k in keys]
    return {"sports": [{"leagues": [{"teams": teams}]}]}


_DEMO_PLAYS = {
    "football": ["P.Mahomes pass short right to T.Kelce for 12 yards", "I.Pacheco left guard for 4 yards",
                 "J.Allen scrambles right end for 9 yards", "H.Butker 41 yard field goal is GOOD"],
    "basketball": ["Jayson Tatum makes 26-foot three point jumper", "Nikola Jokic defensive rebound",
                   "LeBron James driving layup", "Stephen Curry makes free throw 1 of 2"],
    "hockey": ["Shot on goal by Connor McDavid saved by Ilya Sorokin", "Faceoff won by Auston Matthews",
               "Hit by Tom Wilson on Brad Marchand"],
    "soccer": ["Corner, Arsenal. Conceded by Ben White.", "Attempt saved. Bukayo Saka right footed shot."],
    "baseball": ["Judge singled to left.", "Soto walked.", "Ohtani struck out swinging."],
}


def extras(game: dict) -> dict:
    """Offline stand-in for espn.normalize_summary (demo mode)."""
    sport = game.get("sport", "football")
    tick = int(time.time() // 20)
    plays = _DEMO_PLAYS.get(sport, _DEMO_PLAYS["football"])
    rnd = random.Random(f"{game['id']}:{tick}")
    labels = {"football": ["YARDS", "PASS", "RUSH", "TURNOVERS"], "basketball": ["FG%", "REB", "AST", "TO"],
              "hockey": ["SHOTS", "HITS", "FACEOFF%"], "soccer": ["POSS%", "SHOTS", "CORNERS"],
              "baseball": ["HITS", "ERRORS", "K"]}.get(sport, ["YARDS"])
    stats = [[lbl, str(rnd.randint(3, 60)), str(rnd.randint(3, 60))] for lbl in labels]
    winprob = None if sport in ("hockey", "soccer") else round(rnd.uniform(0.2, 0.8), 3)
    return {"last_play": plays[tick % len(plays)], "stats": stats, "winprob": winprob}
