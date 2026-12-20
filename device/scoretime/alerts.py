"""Spot scoring plays between two polls and turn them into on-board alerts."""
from __future__ import annotations

from typing import Any

ALERT_SECONDS = 14.0          # flash + banner + hold the game card
QUICK_SECONDS = 1.8           # game-mode basketball: just the flash (baskets come fast)


def label_for(sport: str, delta: int) -> str | None:
    if delta <= 0:
        return None
    if sport == "football":
        if delta >= 6:
            return "TOUCHDOWN"
        return {3: "FIELD GOAL", 2: "SAFETY"}.get(delta)      # 1 = extra point: not worth a flash
    if sport in ("hockey", "soccer"):
        return "GOAL"
    if sport == "baseball":
        return "RUN SCORES" if delta == 1 else f"{delta} RUNS SCORE"
    return None                                              # basketball scores too often


def focus_label(sport: str, delta: int) -> str | None:
    """Game mode flashes every score of your team, baskets included."""
    if sport == "basketball" and delta > 0:
        return {1: "FREE THROW", 2: "2 POINTS", 3: "3 POINTER"}.get(delta, f"+{delta}")
    return label_for(sport, delta)


def _score(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


SCOPES = ("all", "games", "mine")
DEFAULT_SCOPE = "games"


def alert_sides(g: dict[str, Any], scope: str) -> set[str]:
    """Team ids whose scores flash.
    all   = both teams of every game on the board
    games = both teams of games with a team you follow (or a pinned game)
    mine  = only the teams you follow (and both teams of pinned games)"""
    mine = set(g.get("alert_teams") or [])
    both = {g["away"]["id"], g["home"]["id"]}
    if scope == "mine":
        return mine
    if scope == "games":
        return both if mine else set()
    return both


HOLD_SECONDS = 8.0            # after a football animation: hold the game card (not in game mode)
FOOTBALL_ANIMS = {"TOUCHDOWN": "touchdown", "FIELD GOAL": "field_goal"}


def _anim_seconds(name: str) -> float:
    from .anims import ANIMATIONS
    return ANIMATIONS[name][1]


def _situation(g: dict[str, Any]) -> tuple[str, str, str]:
    sit = g.get("situation") or {}
    return str(sit.get("possession") or ""), str(sit.get("down") or ""), str(sit.get("spot") or "")


def first_down(g: dict[str, Any], before: tuple, scored: bool) -> bool:
    """Game mode only: your team just picked up a first down (from ESPN's down and distance).
    1st & 10 again from a new spot counts too (a big play between two polls); a new
    drive (possession changed) or a score doesn't."""
    if g.get("sport") != "football" or "focus_team" not in g or scored or len(before) < 5:
        return False
    poss, down, spot = _situation(g)
    was_poss, was_down, was_spot = before[2], before[3], before[4]
    if not poss or poss != g.get("focus_team") or poss != was_poss or not down.lower().startswith("1st"):
        return False
    if not was_down.lower().startswith("1st"):
        return bool(was_down)
    return down.lower().startswith("1st & 10") and bool(spot) and spot != was_spot


def detect(prev: dict[str, tuple], games: list[dict[str, Any]],
           scope: str = DEFAULT_SCOPE) -> tuple[list[dict], dict[str, tuple]]:
    """Compare with the previous poll. Returns (alerts, new snapshot)."""
    if scope not in SCOPES:
        scope = DEFAULT_SCOPE
    alerts, snap = [], {}
    for g in games:
        a, h = _score(g["away"].get("score")), _score(g["home"].get("score"))
        snap[g["id"]] = (a, h, *_situation(g))
        before = prev.get(g["id"])
        if before is None or g["state"] == "pre":
            continue
        flash = alert_sides(g, scope)
        held = "focus_team" in g
        scored = False
        for side, now, was in (("away", a, before[0]), ("home", h, before[1])):
            team = g[side]
            if now is not None and was is not None and now != was:
                scored = True
            if now is None or was is None or team["id"] not in flash:
                continue
            # game mode: your team flashes every score (baskets too); the other team only the big ones
            focus = held and team["id"] == g.get("focus_team")
            label = (focus_label if focus else label_for)(g["sport"], now - was)
            if not label:
                continue
            alert = {"game": g, "side": side, "team": team, "label": label}
            anim = FOOTBALL_ANIMS.get(label) if g["sport"] == "football" else None
            if anim:
                alert["anim"] = anim
                # game mode skips the "hold the card" part: the game is already on screen
                alert["seconds"] = _anim_seconds(anim) + (0 if held else HOLD_SECONDS)
            else:
                quick = focus and g["sport"] == "basketball"
                alert["seconds"] = QUICK_SECONDS if quick else (6.0 if held else ALERT_SECONDS)
            alerts.append(alert)
        if first_down(g, before, scored):
            side = "home" if g["home"]["id"] == g["focus_team"] else "away"
            alerts.append({"game": g, "side": side, "team": g[side], "label": "1ST DOWN",
                           "anim": "first_down", "seconds": _anim_seconds("first_down")})
    return alerts, snap
