"""Sleeper fantasy football: your league's matchups, live on game days.

Uses Sleeper's free public read-only API (api.sleeper.app/v1). No key or login:
league data is readable by anyone with the league id, which we find from the
user's Sleeper username. Sleeper asks clients to stay under 1000 calls a minute;
one server fetches each league at most once a minute for every board.
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from typing import Any

API = "https://api.sleeper.app/v1"
ID_RE = re.compile(r"^[0-9]{1,24}$")
USER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")


def _get_json(url: str, timeout: float = 10) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "ScoreTime/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "null")


def team_names(rosters: list[dict], users: list[dict]) -> list[dict[str, Any]]:
    """roster_id -> team name (the owner's team name, else their display name) and record."""
    by_user = {u.get("user_id"): u for u in users or []}
    out = []
    for r in rosters or []:
        u = by_user.get(r.get("owner_id")) or {}
        name = ((u.get("metadata") or {}).get("team_name") or u.get("display_name") or f"TEAM {r.get('roster_id')}").strip()
        st = r.get("settings") or {}
        rec = f"{st.get('wins', 0)}-{st.get('losses', 0)}" + (f"-{st['ties']}" if st.get("ties") else "")
        out.append({"roster_id": int(r.get("roster_id", 0)), "name": name, "owner": u.get("display_name", ""), "record": rec})
    return sorted(out, key=lambda t: t["roster_id"])


def pair_matchups(matchups: list[dict], teams: list[dict], my_roster: int | None) -> list[list[dict[str, Any]]]:
    """Group the week's matchups into head-to-head pairs; yours first, you on top."""
    names = {t["roster_id"]: t for t in teams}
    groups: dict[Any, list] = {}
    for m in matchups or []:
        if m.get("matchup_id") is None:          # bye / not playing this week
            continue
        rid = int(m.get("roster_id", 0))
        t = names.get(rid, {"name": f"TEAM {rid}", "record": ""})
        groups.setdefault(m["matchup_id"], []).append(
            {"roster_id": rid, "name": t["name"], "record": t.get("record", ""),
             "points": round(float(m.get("custom_points") or m.get("points") or 0), 2), "me": rid == my_roster})
    pairs = []
    for mid in sorted(groups, key=lambda k: (str(type(k)), k)):
        p = sorted(groups[mid], key=lambda x: not x["me"])
        if len(p) == 2:
            pairs.append(p)
    pairs.sort(key=lambda p: not p[0]["me"])
    return pairs


class Sleeper:
    def __init__(self):
        self._c: dict[str, tuple[float, Any]] = {}

    def _cached(self, key: str, ttl: float, make):
        now = time.time()
        hit = self._c.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
        try:
            val = make()
        except Exception:
            if hit:
                return hit[1]
            raise
        self._c[key] = (now, val)
        if len(self._c) > 500:
            for k in sorted(self._c, key=lambda k: self._c[k][0])[:250]:
                del self._c[k]
        return val

    def state(self) -> dict[str, Any]:
        return self._cached("state", 600, lambda: _get_json(f"{API}/state/nfl") or {})

    def find_leagues(self, username: str) -> dict[str, Any]:
        """Username -> the user's NFL leagues this season (falls back to last season)."""
        if not USER_RE.match(username or ""):
            raise ValueError("That doesn't look like a Sleeper username.")
        user = _get_json(f"{API}/user/{urllib.parse.quote(username.lower())}")
        if not user or not user.get("user_id"):
            raise ValueError("No Sleeper user with that username.")
        st = self.state()
        leagues = []
        for season in [st.get("league_season") or st.get("season"), st.get("previous_season")]:
            if season:
                leagues = _get_json(f"{API}/user/{user['user_id']}/leagues/nfl/{season}") or []
                if leagues:
                    break
        return {"user": {"user_id": user["user_id"], "name": user.get("display_name", username)},
                "leagues": [{"league_id": l["league_id"], "name": l.get("name", "League"), "season": l.get("season"),
                             "teams": l.get("total_rosters"), "status": l.get("status")} for l in leagues]}

    def league(self, league_id: str) -> dict[str, Any]:
        return self._cached(f"league:{league_id}", 1800, lambda: _get_json(f"{API}/league/{league_id}") or {})

    def teams(self, league_id: str) -> list[dict[str, Any]]:
        return self._cached(f"teams:{league_id}", 600, lambda: team_names(
            _get_json(f"{API}/league/{league_id}/rosters") or [], _get_json(f"{API}/league/{league_id}/users") or []))

    def week_for(self, league: dict[str, Any]) -> int:
        """This NFL week during the league's season; its last scored week once it's over."""
        st, s = self.state(), league.get("settings") or {}
        if league.get("status") == "complete" or str(league.get("season")) != str(st.get("season")):
            return int(s.get("last_scored_leg") or s.get("leg") or 17)
        return int(st.get("display_week") or st.get("week") or 1)

    def board(self, league_id: str, my_roster: int | None, show: str = "mine") -> dict[str, Any] | None:
        if not ID_RE.match(str(league_id)):
            return None
        lg = self.league(league_id)
        if not lg:
            return None
        week = self.week_for(lg)
        matchups = self._cached(f"m:{league_id}:{week}", 60, lambda: _get_json(f"{API}/league/{league_id}/matchups/{week}") or [])
        pairs = pair_matchups(matchups, self.teams(league_id), my_roster)
        if show != "all":
            pairs = [p for p in pairs if p[0]["me"]][:1]
        if not pairs:
            return None
        return {"league": lg.get("name", "FANTASY"), "week": week, "pairs": pairs[:8],
                "final": lg.get("status") == "complete"}
