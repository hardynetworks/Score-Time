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


def detect(prev: dict[str, tuple], games: list[dict[str, Any]]) -> tuple[list[dict], dict[str, tuple]]:
    """Compare with the previous poll. Returns (alerts, new snapshot)."""
    alerts, snap = [], {}
    for g in games:
        a, h = _score(g["away"].get("score")), _score(g["home"].get("score"))
        snap[g["id"]] = (a, h)
        before = prev.get(g["id"])
        if before is None or g["state"] == "pre":
            continue
        for side, now, was in (("away", a, before[0]), ("home", h, before[1])):
            team = g[side]
            if now is None or was is None or team["id"] not in g.get("alert_teams", []):
                continue
            focus = "focus_team" in g
            label = (focus_label if focus else label_for)(g["sport"], now - was)
            if label:
                quick = focus and g["sport"] == "basketball"
                alerts.append({"game": g, "side": side, "team": team, "label": label,
                               # game mode skips the "hold the card" part: the game is already on screen
                               "seconds": QUICK_SECONDS if quick else (6.0 if focus else ALERT_SECONDS)})
    return alerts, snap
