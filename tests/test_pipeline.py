"""Run: pip install fastapi httpx pillow pytest && pytest -q"""
import os
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "shared"), os.path.join(ROOT, "device"), os.path.join(ROOT, "server")]
os.environ["SCORETIME_DEMO"] = "1"
os.environ["SCORETIME_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")

import demo_data  # noqa: E402
import espn  # noqa: E402
from scoretime import render  # noqa: E402


def _games(league):
    return espn.normalize_scoreboard(league, demo_data.raw_scoreboard(league))


def test_normalize_status_lines():
    nfl = {g["name"]: g for g in _games("nfl")}
    assert nfl["BUF @ KC"]["state"] == "in" and nfl["BUF @ KC"]["status"][0] == "Q4"
    assert nfl["CHI @ GB"]["status"] == ["FINAL", ""]
    assert _games("ncaaf")[0]["status"] == ["FINAL", "OT"]
    assert _games("mlb")[0]["status"][0] == "BOT"
    assert _games("nba")[1]["status"][0] == "HALF"


def test_select_games_modes():
    allg = {"nfl": _games("nfl"), "nba": _games("nba")}
    sel = {"leagues": {"nfl": {"mode": "teams", "teams": ["12"]}, "nba": {"mode": "off"}}, "pinned": ["401705002"]}
    names = [g["name"] for g in espn.select_games(allg, sel)]
    assert names == ["BUF @ KC", "DEN @ GS"]


def test_strip_renders_full_height():
    tz = datetime.now().astimezone().tzinfo
    games = _games("nfl") + _games("mlb")
    strip = render.build_strip(games, tz, {k: v["color"] for k, v in espn.LEAGUES.items()})
    assert strip.height == 32 and strip.width > 192


def test_pairing_flow():
    from fastapi.testclient import TestClient
    import app as server
    c = TestClient(server.app)
    dev = c.post("/api/device/register", json={"hardware_id": "pi-x"}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    feed = c.get("/api/device/feed", headers=h).json()
    assert feed["paired"] is False and len(feed["pair_code"]) == 6
    tok = c.post("/api/auth/anon").json()["token"]
    auth = {"Authorization": "Bearer " + tok}
    assert c.post("/api/me/devices/claim", json={"code": "nope00"}, headers=auth).status_code == 404
    d = c.post("/api/me/devices/claim", json={"code": feed["pair_code"].lower()}, headers=auth).json()
    c.put(f"/api/me/devices/{d['id']}/selection", json={"leagues": {"nba": {"mode": "all"}}}, headers=auth)
    feed = c.get("/api/device/feed", headers=h).json()
    assert feed["paired"] and {g["league"] for g in feed["games"]} == {"nba"}
    assert c.get("/api/device/feed", headers={**h, "X-Device-Secret": "bad"}).status_code == 401


def test_real_espn_fixtures_parse():
    """Captured ESPN responses (Dec 2026) still normalize and render."""
    import json
    tz = datetime.now().astimezone().tzinfo
    for lg in ("nfl", "nba"):
        raw = json.load(open(os.path.join(ROOT, "tests", "fixtures", f"espn_{lg}_scoreboard.json")))
        games = espn.normalize_scoreboard(lg, raw, tz)
        assert games and all(g["home"]["abbr"] and g["away"]["abbr"] for g in games)
        assert render.build_strip(games, tz, {}).height == 32
