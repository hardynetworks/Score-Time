"""Run: pip install fastapi httpx pillow pytest && pytest -q"""
import json
import os
import time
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
    assert c.get("/api/me/devices").status_code == 401
    assert c.post("/api/auth/signup", json={"email": "a@b.co", "password": "short"}).status_code == 422
    assert c.post("/api/auth/signup", json={"email": "Fan@Example.com", "password": "goteam1234"}).status_code == 200
    auth = {}
    assert c.post("/api/me/devices/claim", json={"code": "nope00"}).status_code == 404
    d = c.post("/api/me/devices/claim", json={"code": feed["pair_code"].lower()}).json()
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


def test_login_and_qr_link():
    import hashlib
    from fastapi.testclient import TestClient
    import app as server
    phone = TestClient(server.app)
    assert phone.post("/api/auth/signup", json={"email": "qr@example.com", "password": "goteam1234"}).status_code == 200
    assert phone.post("/api/auth/signup", json={"email": "QR@example.com", "password": "goteam1234"}).status_code == 409
    phone.post("/api/auth/logout")
    assert phone.get("/api/auth/me").status_code == 401
    assert phone.post("/api/auth/login", json={"email": "qr@example.com", "password": "wrongpass1"}).status_code == 401
    assert phone.post("/api/auth/login", json={"email": "qr@example.com", "password": "goteam1234"}).status_code == 200
    assert phone.get("/api/auth/me").json()["email"] == "qr@example.com"

    token = "K7QAP4XM9TRW"
    # phone gets there before the board is online -> 404, then board registers
    assert phone.post("/api/me/devices/link", json={"token": token}).status_code == 404
    board = TestClient(server.app)
    dev = board.post("/api/device/register", json={"hardware_id": "pi-qr",
                     "claim_hash": hashlib.sha256(token.encode()).hexdigest()}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    feed = board.get("/api/device/feed", headers=h).json()
    assert feed["has_claim"] and feed["link_base"].endswith("/L/")
    d = phone.post("/api/me/devices/link", json={"token": token.lower(), "name": "Den"}).json()
    assert d["name"] == "Den"
    assert board.get("/api/device/feed", headers=h).json()["paired"] is True
    # someone else can't steal it with the same token
    other = TestClient(server.app)
    other.post("/api/auth/signup", json={"email": "x@example.com", "password": "goteam1234"})
    assert other.post("/api/me/devices/link", json={"token": token}).status_code == 404
    # after removal the board can set a new claim token
    phone.delete(f"/api/me/devices/{d['id']}")
    assert board.post("/api/device/claim-hash", headers=h,
                      json={"claim_hash": hashlib.sha256(b"NEWTOKEN1234").hexdigest()}).status_code == 200


def test_web_app_is_installable():
    import re
    from fastapi.testclient import TestClient
    from PIL import Image
    import io
    import app as server
    c = TestClient(server.app)
    page = c.get("/").text
    r = c.get(re.search(r'rel="manifest" href="([^"]+)"', page).group(1))
    assert r.status_code == 200 and "json" in r.headers["content-type"]
    m = r.json()
    assert m["name"] and m["start_url"] == "/" and m["display"] == "standalone"
    assert {"192x192", "512x512"} <= {i["sizes"] for i in m["icons"]}   # what Chrome requires
    for i in m["icons"]:
        size = Image.open(io.BytesIO(c.get(i["src"]).content)).size
        assert "%dx%d" % size == i["sizes"]
    assert c.get(re.search(r'rel="apple-touch-icon" href="([^"]+)"', page).group(1)).status_code == 200


def test_pair_screen_shows_code_and_site():
    img = render.pair_screen("https://score.hardynetworks.net/L/K7QAP4XM9TRW", "4A7M49")
    assert img.size == (192, 32)
    # header row (site) and the big code below it both have lit pixels
    assert img.crop((0, 0, 192, 8)).getbbox() and img.crop((0, 11, 192, 32)).getbbox()


def test_setup_portal_pages():
    from scoretime import setup_portal as sp
    page = sp.portal_form([{"ssid": "Home <5G>", "signal": 70, "secure": True}], "bad")
    assert "Home &lt;5G&gt;" in page and 'role="alert"' in page
    assert "QR code" in sp.portal_connecting("Home")


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def test_score_alert_detection():
    from scoretime import alerts
    sel = {"leagues": {"nfl": {"mode": "teams", "teams": ["12"]}}, "pinned": []}
    g0 = espn.select_games({"nfl": _games("nfl")}, sel)
    assert g0[0]["alert_teams"] == ["12"]
    found, snap = alerts.detect({}, g0)
    assert found == []                                   # first poll is just a baseline
    g1 = [dict(g, home=dict(g["home"], score=str(int(g["home"]["score"]) + 7)),
               away=dict(g["away"], score=str(int(g["away"]["score"]) + 3))) for g in g0]
    found, _ = alerts.detect(snap, g1, "mine")
    assert [(a["team"]["abbr"], a["label"]) for a in found] == [("KC", "TOUCHDOWN")]   # BUF isn't followed
    found, _ = alerts.detect(snap, g1, "all")             # every game on the board, both teams
    assert sorted((a["team"]["abbr"], a["label"]) for a in found) == [("BUF", "FIELD GOAL"), ("KC", "TOUCHDOWN")]
    found, _ = alerts.detect(snap, g1)                    # default: both teams of games with your teams
    assert len(found) == 2
    # "all games" mode follows no teams: it used to never flash
    every = espn.select_games({"nfl": _games("nfl")}, {"leagues": {"nfl": {"mode": "all"}}})
    td = [dict(g, home=dict(g["home"], score=str(int(g["home"]["score"] or 0) + 6))) if i == 0 else g
          for i, g in enumerate(every)]
    base = {g["id"]: (_int(g["away"]["score"]), _int(g["home"]["score"])) for g in every}
    assert [a["label"] for a in alerts.detect(base, td, "all")[0]] == ["TOUCHDOWN"]
    assert alerts.detect(base, td)[0] == []
    assert alerts.label_for("baseball", 2) == "2 RUNS SCORE" and alerts.label_for("basketball", 3) is None
    tz = datetime.now().astimezone().tzinfo
    for t in (0.1, 0.4, 3, 8):
        assert render.alert_frame(found[0], t, tz).size == (192, 32)


def test_night_schedule():
    from scoretime.app import effective_brightness, night_mode
    s = {"brightness": 70, "night": {"mode": "dim", "start": "22:30", "end": "06:00", "brightness": 12}}
    assert effective_brightness(s, datetime(2026, 1, 1, 23, 0)) == 12
    assert effective_brightness(s, datetime(2026, 1, 1, 5, 59)) == 12
    assert effective_brightness(s, datetime(2026, 1, 1, 12, 0)) == 70
    assert night_mode({"night": {"mode": "blank", "start": "01:00", "end": "05:00"}}, datetime(2026, 1, 1, 2, 0)) == "blank"
    assert night_mode({"night": {"mode": "off"}}, datetime(2026, 1, 1, 2, 0)) is None


def test_settings_alerts_and_night_validation():
    from fastapi.testclient import TestClient
    import app as server
    c = TestClient(server.app)
    dev = c.post("/api/device/register", json={"hardware_id": "pi-n"}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    code = c.get("/api/device/feed", headers=h).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "night@example.com", "password": "goteam1234"})
    d = c.post("/api/me/devices/claim", json={"code": code}).json()
    url = f"/api/me/devices/{d['id']}/settings"
    assert c.put(url, json={"night": {"mode": "dim", "start": "25:00"}}).status_code == 422
    r = c.put(url, json={"alerts": False, "night": {"mode": "blank", "start": "23:30", "end": "06:15"}}).json()
    assert r["settings"]["alerts"] is False and r["settings"]["night"]["mode"] == "blank"
    s = c.get("/api/device/feed", headers=h).json()["settings"]
    assert s["night"]["end"] == "06:15"
    # stream delay: 0 to 240 seconds
    assert c.put(url, json={"stream_delay": 241}).status_code == 422
    assert c.put(url, json={"stream_delay": 240}).json()["settings"]["stream_delay"] == 240
    assert c.put(url, json={"stream_delay": 0}).json()["settings"]["stream_delay"] == 0


def _fake_logo_png() -> bytes:
    import io
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((100, 150, 400, 350), fill=(255, 40, 40, 255))  # wide red oval
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def test_led_logo_trims_and_fits():
    import logos
    img = logos.led_logo(_fake_logo_png(), 15)
    assert img.size == (15, 15) and img.mode == "RGB"
    # trimmed oval fills the width; top/bottom rows stay black
    assert img.getpixel((7, 7))[0] > 200 and img.getpixel((7, 0)) == (0, 0, 0)
    assert logos.candidate_urls("https://a.espncdn.com/i/teamlogos/nfl/500/scoreboard/kc.png")[0].endswith("/500-dark/scoreboard/kc.png")


def test_game_card_draws_logos(monkeypatch):
    import logos
    monkeypatch.setattr(logos, "download", lambda url, timeout=10.0: _fake_logo_png())
    cache = logos.LogoCache()
    tz = datetime.now().astimezone().tzinfo
    g = _games("nfl")[0]
    g["away"]["logo"] = g["home"]["logo"] = "https://a.espncdn.com/i/teamlogos/nfl/500/x.png"
    plain = render.game_card(g, tz)
    assert cache.get(g["away"]["logo"], render.LOGO, wait=True) is not None
    card = render.game_card(g, tz, cache.get)
    assert card.width == plain.width + render.LOGO + 1
    assert card.getpixel((7, 1 + 7))[0] > 200 and card.getpixel((7, 17 + 7))[0] > 200
    # only the CDN is allowed (the server endpoint proxies these URLs)
    assert cache.get("http://evil.example/x.png", 15) is None


def test_logo_endpoint_and_setting(monkeypatch):
    from fastapi.testclient import TestClient
    import logos
    import app as server
    monkeypatch.setattr(logos, "download", lambda url, timeout=10.0: _fake_logo_png())
    c = TestClient(server.app)
    assert c.get("/api/logo", params={"u": "http://169.254.169.254/x", "s": 15}).status_code == 400
    r = c.get("/api/logo", params={"u": "https://a.espncdn.com/i/teamlogos/nba/500/bos.png", "s": 15})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    dev = c.post("/api/device/register", json={"hardware_id": "pi-l"}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    code = c.get("/api/device/feed", headers=h).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "logo@example.com", "password": "goteam1234"})
    d = c.post("/api/me/devices/claim", json={"code": code}).json()
    assert c.put(f"/api/me/devices/{d['id']}/settings", json={"logos": False}).json()["settings"]["logos"] is False


def test_game_mode_focus():
    tz = datetime.now().astimezone().tzinfo
    games = _games("nfl")
    g = games[0]
    sel = {"leagues": {"nba": {"mode": "all"}},
           "focus": {"league": "nfl", "game_id": g["id"], "team_id": g["home"]["id"]}}
    out = espn.select_games({"nfl": games, "nba": _games("nba")}, sel)
    assert len(out) == 1 and out[0]["id"] == g["id"]
    assert out[0]["alert_teams"] == [g["home"]["id"]] and out[0]["focus_team"] == g["home"]["id"]
    img = render.focus_screen(out[0], tz)
    assert img.size == (192, 32)
    # a game that's gone from the scoreboard falls back to the normal selection
    sel["focus"]["game_id"] = "gone"
    assert {x["league"] for x in espn.select_games({"nfl": games, "nba": _games("nba")}, sel)} == {"nba"}
    # only the followed team's score flashes
    from scoretime import alerts
    _, snap = alerts.detect({}, out)
    bumped = {**out[0], "state": "in", "away": {**out[0]["away"], "score": str(int(out[0]["away"]["score"] or 0) + 7)},
              "home": {**out[0]["home"], "score": str(int(out[0]["home"]["score"] or 0) + 7)}}
    prev = {out[0]["id"]: (int(out[0]["away"]["score"] or 0), int(out[0]["home"]["score"] or 0))}
    found, _ = alerts.detect(prev, [bumped], "mine")
    assert [a["team"]["id"] for a in found] == [g["home"]["id"]]
    # by default the other team's touchdown flashes too (6 s, game mode keeps the game on screen)
    found, _ = alerts.detect(prev, [bumped])
    assert sorted(a["team"]["id"] for a in found) == sorted([g["home"]["id"], g["away"]["id"]])
    # football plays the touchdown animation; game mode skips the card hold afterwards
    assert all(a["anim"] == "touchdown" and a["seconds"] == 5.5 for a in found)


def test_football_animations():
    from scoretime import alerts, anims
    tz = datetime.now().astimezone().tzinfo
    g = dict(_games("nfl")[0], state="in")
    home = g["home"]["id"]
    focus = {**g, "alert_teams": [home], "focus_team": home}

    def at(score_h=None, poss=home, down="2nd & 4", spot="KC 40", game=focus):
        x = {**game, "situation": {"possession": poss, "down": down, "spot": spot}}
        if score_h is not None:
            x["home"] = {**x["home"], "score": str(score_h)}
        return x
    base = int(g["home"]["score"] or 0)
    _, snap = alerts.detect({}, [at(base)])
    # first down for your team in game mode
    found, snap2 = alerts.detect(snap, [at(base, down="1st & 10", spot="KC 46")])
    assert [(a["label"], a["anim"]) for a in found] == [("1ST DOWN", "first_down")]
    # big play: 1st & 10 again from a new spot counts; the same spot doesn't
    assert alerts.detect(snap2, [at(base, down="1st & 10", spot="BUF 30")])[0][0]["anim"] == "first_down"
    assert alerts.detect(snap2, [at(base, down="1st & 10", spot="KC 46")])[0] == []
    # new drive (other team had it) or a score: no first down
    other = g["away"]["id"]
    _, s3 = alerts.detect({}, [at(base, poss=other)])
    assert alerts.detect(s3, [at(base, down="1st & 10")])[0] == []
    found, _ = alerts.detect(snap, [at(base + 7, down="1st & 10")])
    assert [a["anim"] for a in found] == ["touchdown"]
    # not in the normal scroll (too many of them)
    plain = {**g, "alert_teams": [home]}
    _, s4 = alerts.detect({}, [at(base, game=plain)])
    assert alerts.detect(s4, [at(base, down="1st & 10", game=plain)])[0] == []
    # field goal in the scroll: animation + game card hold
    found, _ = alerts.detect(s4, [at(base + 3, game=plain)])
    assert found[0]["anim"] == "field_goal" and found[0]["seconds"] == anims.FIELD_GOAL_SECONDS + alerts.HOLD_SECONDS
    # every frame draws at board size, including after the animation (game card)
    for name, (_, length) in anims.ANIMATIONS.items():
        al = {"game": g, "side": "home", "team": g["home"], "label": name, "anim": name}
        frames = [render.alert_frame(al, t / 10, tz) for t in range(int(length * 10) + 20)]
        assert all(f.size == (192, 32) for f in frames)
        assert all(f.getbbox() for f in frames)
    # dark team colors are brightened, and the second color differs from the first
    main, alt = anims.team_colors({"color": "000000", "alt_color": "000000"})
    assert max(main) >= 120 and main != alt


def test_other_sport_animations():
    from scoretime import alerts, anims
    tz = datetime.now().astimezone().tzinfo
    g = dict(_games("nba")[0], state="in")
    home, away = g["home"]["id"], g["away"]["id"]

    def game(sport, h, a, state="in", play="", focus=False):
        x = {**g, "sport": sport, "state": state, "alert_teams": [home], "situation": {"last_play": play},
             "home": {**g["home"], "score": str(h)}, "away": {**g["away"], "score": str(a)}}
        if focus:
            x["focus_team"] = home
        return x
    _, snap = alerts.detect({}, [game("hockey", 1, 1)])
    found, _ = alerts.detect(snap, [game("hockey", 2, 1)])
    assert [(a["anim"], a["points"]) for a in found] == [("hockey_goal", 1)]
    assert found[0]["seconds"] == anims.HOCKEY_GOAL_SECONDS + alerts.HOLD_SECONDS
    assert alerts.detect(snap, [game("soccer", 2, 1)])[0][0]["anim"] == "soccer_goal"
    # baseball: a homer in the last play gets the home run, other runs the slide home
    assert alerts.detect(snap, [game("baseball", 3, 1, play="Judge homered to left (405 feet).")])[0][0]["anim"] == "home_run"
    assert alerts.detect(snap, [game("baseball", 2, 1, play="Soto singled to right.")])[0][0]["anim"] == "run_scores"
    # basketball: only your team's threes in game mode
    _, bs = alerts.detect({}, [game("basketball", 90, 90, focus=True)])
    assert [a.get("anim") for a in alerts.detect(bs, [game("basketball", 93, 90, focus=True)])[0]] == ["three_pointer"]
    assert [a.get("anim") for a in alerts.detect(bs, [game("basketball", 92, 90, focus=True)])[0]] == [None]
    # your team wins: live -> final; a loss, or a team you don't follow, doesn't
    _, live = alerts.detect({}, [game("hockey", 3, 2)])
    found, _ = alerts.detect(live, [game("hockey", 3, 2, "post")])
    assert [(a["anim"], a["team"]["id"]) for a in found] == [("win", home)]
    _, losing = alerts.detect({}, [game("hockey", 2, 3)])
    assert alerts.detect(losing, [game("hockey", 2, 3, "post")])[0] == []
    g_lost = game("hockey", 3, 2, "post")
    assert alerts.detect(live, [{**g_lost, "alert_teams": [away]}])[0] == []
    _, fin = alerts.detect({}, [game("hockey", 3, 2, "post")])
    assert alerts.detect(fin, [game("hockey", 3, 2, "post")])[0] == []          # already final: no replay
    # every frame draws at board size, then the game card holds
    for name in ("three_pointer", "home_run", "run_scores", "hockey_goal", "soccer_goal", "win"):
        length = anims.ANIMATIONS[name][1]
        al = {"game": g, "side": "home", "team": g["home"], "label": "2 RUNS SCORE", "anim": name, "points": 2}
        frames = [render.alert_frame(al, t / 10, tz) for t in range(int(length * 10) + 20)]
        assert all(f.size == (192, 32) and f.getbbox() for f in frames)


def test_game_mode_api():
    from fastapi.testclient import TestClient
    import app as server
    c = TestClient(server.app)
    dev = c.post("/api/device/register", json={"hardware_id": "pi-f"}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    code = c.get("/api/device/feed", headers=h).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "focus@example.com", "password": "goteam1234"})
    d = c.post("/api/me/devices/claim", json={"code": code}).json()
    g = server.league_games("nba")[0]
    r = c.put(f"/api/me/devices/{d['id']}/selection",
              json={"focus": {"league": "nba", "game_id": g["id"], "team_id": g["away"]["id"], "label": "x"}})
    assert r.status_code == 200 and r.json()["focus"]["game_id"] == g["id"]
    feed = c.get("/api/device/feed", headers=h).json()
    assert [x["id"] for x in feed["games"]] == [g["id"]] and feed["games"][0]["focus_team"] == g["away"]["id"]
    bad = c.put(f"/api/me/devices/{d['id']}/selection", json={"focus": {"league": "nba", "game_id": "../x"}})
    assert bad.status_code == 422


def _summary(name):
    import json
    with open(os.path.join(ROOT, "tests", "fixtures", f"espn_{name}_summary.json")) as f:
        raw = json.load(f)
    ids = {c["homeAway"]: c["team"]["id"] for c in raw["header"]["competitions"][0]["competitors"]}
    return raw, {"id": "1", "home": {"id": ids["home"]}, "away": {"id": ids["away"]}}


def test_game_summary_extras():
    raw, g = _summary("nba")
    ex = espn.normalize_summary("nba", raw, g)
    assert ex["last_play"] and "enters the game" not in ex["last_play"] and not ex["last_play"].startswith("End")
    labels = [r[0] for r in ex["stats"]]
    assert "FG%" in labels and "REB" in labels and all(len(r) == 3 for r in ex["stats"])
    assert 0 <= ex["winprob"] <= 1
    raw, g = _summary("nfl")
    ex = espn.normalize_summary("nfl", raw, g)
    assert ex["last_play"] and [r[0] for r in ex["stats"]][:3] == ["YARDS", "PASS", "RUSH"]


def test_focus_ticker_and_switches():
    tz = datetime.now().astimezone().tzinfo
    g = {**_games("nfl")[0], "state": "in", "focus_team": "", "status": ["Q2", "4:12"],
         "extras": {"last_play": "Pass complete, 12 yards", "stats": [["YARDS", "120", "98"]], "winprob": 0.7}}
    full = render.focus_screen(g, tz, t=0.5)
    assert full.size == (192, 32)
    # ticker row has lit pixels while scrolling; stats show after the play scrolls by
    row = render.focus_ticker(g, 0.5)
    assert row is not None and row.getbbox() is not None
    play_len = render._ticker_items(g, None, 124)[0][2]
    stat_row = render.focus_ticker(g, play_len + 0.1)
    assert stat_row.getbbox()[0] <= 1          # away value starts at the left edge
    # win probability bar on the last row of the inner area
    assert full.getpixel((40, 31)) != (0, 0, 0) and full.getpixel((150, 31)) != (0, 0, 0)
    # all switched off: no ticker, no bar
    off = {"play": False, "stats": False, "winprob": False}
    assert render.focus_ticker(g, 1.0, off) is None
    assert render.focus_screen(g, tz, show=off).getpixel((96, 31)) == (0, 0, 0)
def test_mini_field_spot_parsing():
    spot = espn._field_spot
    base = {"down": 3, "distance": 4, "shortDownDistanceText": "3rd & 4"}
    assert spot({**base, "possessionText": "KC 35"}, "KC", "BUF")["ball"] == 35      # home side
    assert spot({**base, "possessionText": "BUF 20"}, "KC", "BUF")["ball"] == 80     # away side
    assert spot({**base, "possessionText": "50"}, "KC", "BUF")["ball"] == 50
    assert spot({**base, "yardLine": 62}, "KC", "BUF")["ball"] == 62                 # fallback
    assert spot({**base, "shortDownDistanceText": "1st & Goal", "possessionText": "KC 3"}, "KC", "BUF")["goal"]
    assert spot({"possessionText": ""}, "KC", "BUF") == {}
    g = _games("nfl")[0]
    assert g["situation"]["ball"] == 14 and g["situation"]["togo"] == 6


def test_mini_field_in_game_mode():
    tz = datetime.now().astimezone().tzinfo
    for league in ("nfl", "mlb"):
        g = {**_games(league)[0], "focus_team": ""}
        assert render.field_kind(g) == g["sport"]
        assert render.field_kind(g, {"field": False}) is None
        on = render.focus_screen(g, tz, show={"play": False, "stats": False})
        off = render.focus_screen(g, tz, show={"play": False, "stats": False, "field": False})
        assert on.tobytes() != off.tobytes()
    g = {**_games("nfl")[0], "focus_team": ""}
    img = render.focus_screen(g, tz, show={"play": False, "stats": False})
    x0 = 96 - render.FIELD_W // 2
    # BUF (away) has it at the KC 14: ball near the right end zone, first-down line 6 yards closer
    bx = render._yard_x(x0, 86)
    assert img.getpixel((bx, 11 + 3)) == render.RED                       # red zone ball
    assert img.getpixel((render._yard_x(x0, 92), 11)) == render.FIRST_DOWN
    assert img.getpixel((x0 + 58, 12)) != (0, 0, 0)                      # home end zone in KC red
    # no ball spot (or not live): no field, the old text layout
    g2 = {**g, "situation": {"possession": g["away"]["id"], "down": "2nd & 6"}}
    assert render.field_kind(g2) is None


def test_qr_endpoint_and_setup_page():
    from fastapi.testclient import TestClient
    import app as server
    c = TestClient(server.app)
    link = "HTTPS://SCORES.HARDYNETWORKS.NET/L/ACDEFHJKLMNP"
    rows = c.get("/api/qr", params={"d": link}).json()["m"]
    assert len(rows) + 2 <= 32 and all(len(r) == len(rows) for r in rows)   # fits the 32-row board
    # same modules the Pi draws
    assert rows == ["".join("1" if x else "0" for x in r) for r in render.qr_matrix(link)]
    assert c.get("/api/qr", params={"d": "x" * 101}).status_code == 400
    page = c.get("/setup-demo")
    assert page.status_code == 200 and "Set up a new board" in page.text


def _fixture(name):
    import json
    with open(os.path.join(ROOT, "tests", "fixtures", name)) as f:
        return json.load(f)


def test_next_game_and_standings():
    from datetime import timezone as tzu
    raw = _fixture("espn_nfl_team_schedule.json")
    first = raw["events"][0]["date"]
    now = datetime.fromisoformat(first.replace("Z", "+00:00")).astimezone(tzu.utc)
    g = espn.next_game("nfl", raw, "12", [], now=now - __import__("datetime").timedelta(days=1))
    assert g and g["state"] == "pre" and "12" in (g["home"]["id"], g["away"]["id"])
    tbd = espn.next_game("nfl", raw, "12", [], now=datetime(2027, 1, 1, tzinfo=tzu.utc))
    assert tbd["time_valid"] is False
    tz = datetime.now().astimezone().tzinfo
    assert render.next_card(tbd, tz).height == 32 and render._status_lines(tbd, tz)[1] != ""
    groups = espn.normalize_standings("nfl", _fixture("espn_nfl_standings.json"))
    west = espn.standings_for_team(groups, "12")
    assert west["name"] == "AFC WEST" and len(west["teams"]) == 4
    pct = [t["record"] for t in west["teams"]]
    assert pct == sorted(pct, key=lambda r: -int(r.split("-")[0]) / max(1, sum(map(int, r.split("-")))))
    assert west["teams"][0]["extra"] == "" and any("GB" in t["extra"] for t in west["teams"])
    assert render.standings_card(west).height == 32


def test_playoff_race():
    groups = espn.normalize_playoff_race("nfl", _fixture("espn_nfl_conf_standings.json"))
    assert {g["name"] for g in groups} == {"AFC", "NFC"}
    afc = next(g for g in groups if g["name"] == "AFC")
    assert [t["seed"] for t in afc["teams"]] == list(range(1, 17))
    assert [t["zone"] for t in afc["teams"][:8]] == ["in"] * 7 + ["out"]
    assert all(t["note"] for t in afc["teams"])
    last = afc["teams"][-1]
    race = espn.race_for_team(groups, last["id"])
    assert len(race["teams"]) == 10 and race["teams"][-1]["gap"] and race["teams"][-1]["id"] == last["id"]
    assert espn.race_for_team(groups, "nope") is None
    tz = datetime.now().astimezone().tzinfo
    card = render.playoff_card({**race, "league_label": "NFL"}, tz)
    assert card.height == 32 and card.getpixel((0, 0)) == render.UPCOMING
    nba = espn.normalize_playoff_race("nba", _fixture("espn_nba_conf_standings.json"))
    east = espn.race_for_team(nba, nba[0]["teams"][0]["id"])
    assert east["playin"] == 10 and len(east["teams"]) == 12
    assert [t["zone"] for t in east["teams"]][5:11] == ["in", "playin", "playin", "playin", "playin", "out"]
    assert espn._margin("basketball", {"wins": 10, "losses": 4}, {"wins": 9, "losses": 6}) == "+1.5"
    assert espn._margin("hockey", {"points": 40}, {"points": 43}) == "-3"
    assert espn._margin("football", {"wins": 8, "losses": 6}, {"wins": 8, "losses": 6}) == "EVEN"


def test_playoff_bracket():
    cfp = espn.normalize_bracket("ncaaf", _fixture("espn_ncaaf_postseason.json")["events"])
    names = [r["name"] for r in cfp]
    assert names[:2] == ["FIRST ROUND", "QUARTERFINAL"] and not any("BOWL" in n for n in names)
    first = cfp[0]["matchups"]
    assert len(first) == 4 and all(m["state"] == "post" and sum(t["won"] for t in m["teams"]) == 1 for m in first)
    nba = espn.normalize_bracket("nba", _fixture("espn_nba_postseason.json")["events"])
    assert nba[-1]["name"] == "NBA FINALS" and len(nba[-1]["matchups"]) == 1
    r1 = next(r for r in nba if r["name"] == "EAST 1ST ROUND")
    assert len(r1["matchups"]) == 4 and all(m["series"] for m in r1["matchups"])
    assert all(max(int(t["score"]) for t in m["teams"]) == 4 for m in r1["matchups"])
    assert espn._round_name("College Football Playoff Quarterfinal at the Vrbo Fiesta Bowl") == "QUARTERFINAL"
    assert espn._round_name("AFC Wild Card Playoffs") == "AFC WILD CARD"
    assert espn._round_name("West 1st Round - Game 4") == "WEST 1ST ROUND"
    tz = datetime.now().astimezone().tzinfo
    me = first[0]["teams"][0]["id"]
    card = render.playoff_card({"kind": "bracket", "rounds": cfp, "team_id": me, "league_label": "NCAAF"}, tz)
    assert card.height == 32 and card.width > 192
    assert render.LIVE in {card.getpixel((x, y)) for x in range(60) for y in range(9, 16)}
    idle = {"next": [], "standings": [], "playoffs": [{"kind": "bracket", "rounds": nba, "team_id": None}],
            "weather": None, "clock": False}
    assert render.has_idle(idle) and render.build_strip([], tz, {}, None, idle).width > card.width


def test_idle_playoffs_feed(monkeypatch):
    from fastapi.testclient import TestClient
    import app as server
    groups = espn.normalize_playoff_race("nfl", _fixture("espn_nfl_conf_standings.json"))
    team = groups[0]["teams"][3]["id"]
    monkeypatch.setattr(server.cache, "playoffs", lambda lg, t=None: espn.race_for_team(groups, t) if lg == "nfl" and t else None)
    monkeypatch.setattr(server.cache, "next_game", lambda lg, t: None)
    monkeypatch.setattr(server.cache, "standings", lambda lg: [])
    monkeypatch.setattr(server, "DEMO", False)
    sel = {"leagues": {"nfl": {"mode": "teams", "teams": [team]}, "nba": {"mode": "all"}}}
    out = server.idle_for(sel, {})
    assert len(out["playoffs"]) == 1 and out["playoffs"][0]["league_label"] == "NFL"
    assert out["playoffs"][0]["team_id"] == team
    assert server.idle_for(sel, {"idle_playoffs": False})["playoffs"] == []
    c = TestClient(server.app)
    c.post("/api/auth/signup", json={"email": "po@example.com", "password": "goteam1234"})
    dev = c.post("/api/device/register", json={"hardware_id": "pi-po"}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    d = c.post("/api/me/devices/claim", json={"code": c.get("/api/device/feed", headers=h).json()["pair_code"]}).json()
    r = c.put(f"/api/me/devices/{d['id']}/settings", json={"idle_playoffs": False}).json()
    assert r["settings"]["idle_playoffs"] is False


def test_countdown_weather_and_idle_strip():
    from datetime import timedelta, timezone as tzu
    import weather
    now = datetime(2026, 12, 17, 12, 0, tzinfo=tzu.utc)
    assert render.countdown((now + timedelta(minutes=30)).isoformat(), now) == "IN 30 MIN"
    assert render.countdown((now + timedelta(hours=5)).isoformat(), now) == "IN 5 HRS"
    assert render.countdown((now + timedelta(days=2, hours=3)).isoformat(), now) == "IN 2 DAYS"
    assert weather.words(0) == "CLEAR" and weather.words(73) == "SNOW" and weather.words(1234) == ""
    tz = datetime.now().astimezone().tzinfo
    w = {"temp": 23, "hi": 52, "lo": 18, "words": "CLEAR", "units": "F"}
    assert render.weather_card(w, tz).width > render.weather_card(None, tz).width
    idle = {"next": [], "standings": [], "weather": w, "clock": True}
    strip = render.build_strip([], tz, {}, None, idle)
    assert strip.height == 32 and strip.getbbox() is not None
    assert render.has_idle(idle) and not render.has_idle({"next": [], "standings": [], "weather": None, "clock": False})


def test_idle_settings_and_feed(monkeypatch):
    from fastapi.testclient import TestClient
    import app as server
    import weather
    monkeypatch.setattr(weather, "current", lambda lat, lon, units="F": {"temp": 70, "hi": 75, "lo": 50, "words": "CLEAR", "units": units, "code": 0, "is_day": True})
    c = TestClient(server.app)
    dev = c.post("/api/device/register", json={"hardware_id": "pi-i"}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    code = c.get("/api/device/feed", headers=h).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "idle@example.com", "password": "goteam1234"})
    d = c.post("/api/me/devices/claim", json={"code": code}).json()
    url = f"/api/me/devices/{d['id']}/settings"
    assert c.put(url, json={"weather": {"place": "X", "lat": 200, "lon": 0}}).status_code == 422
    r = c.put(url, json={"idle_standings": False, "weather": {"place": "Denver, Colorado, US", "lat": 39.74, "lon": -104.98, "units": "C"}}).json()
    assert r["settings"]["idle_standings"] is False and r["settings"]["weather"]["units"] == "C"
    feed = c.get("/api/device/feed", headers=h).json()
    assert feed["idle"]["weather"]["temp"] == 70 and feed["idle"]["weather"]["place"].startswith("Denver")
    assert feed["idle"]["standings"] == [] and feed["idle"]["clock"] is True
    assert c.get(f"/api/me/devices/{d['id']}/idle").json()["weather"]["units"] == "C"
    r = c.put(url, json={"weather": {"lat": None, "lon": None}}).json()
    assert r["settings"]["weather"] == {}


def test_render_loop_runs_demo(tmp_path):
    """Drive the real frame loop for a few hundred frames (scrolling strip, wrap-around)."""
    from scoretime import app as dev_app
    cfg = dev_app.load_config(None)
    cfg.update(source="demo", state_file=str(tmp_path / "device.json"),
               wifi_state_file=str(tmp_path / "wifi_state"))
    shown = []
    dummy = type("Null", (), {"width": 192, "height": 32, "show": lambda s, i: None,
                              "set_brightness": lambda s, b: None})()
    dev_app.run(cfg, dummy, frames=300, on_frame=shown.append)
    assert len(shown) == 300 and all(im.size == (192, 32) for im in shown)
    assert any(im.getbbox() for im in shown)


def test_custom_messages_api_and_feed():
    from fastapi.testclient import TestClient
    import app as server
    c = TestClient(server.app)
    dev = c.post("/api/device/register", json={"hardware_id": "pi-msg"}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    code = c.get("/api/device/feed", headers=h).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "msg@example.com", "password": "goteam1234"})
    d = c.post("/api/me/devices/claim", json={"code": code}).json()
    url = f"/api/me/devices/{d['id']}/messages"
    assert server.clean_message("  Dinner\u2019s   ready \u2014 now!\U0001F355 ") == "DINNER'S READY - NOW!"
    assert c.post(url, json={"text": "\U0001F355\U0001F355"}).status_code == 400
    assert c.post(url, json={"text": "hi", "color": "red"}).status_code == 422
    keep = c.post(url, json={"text": "Happy birthday Mom!", "color": "ff64c8", "repeat": True}).json()["message"]
    once = c.post(url, json={"text": "Dinner's ready", "repeat": False}).json()["message"]
    assert keep["text"] == "HAPPY BIRTHDAY MOM!" and keep["color"] == "FF64C8" and "expires" in once
    feed = c.get("/api/device/feed", headers=h).json()
    assert [m["id"] for m in feed["messages"]] == [keep["id"], once["id"]]
    assert "messages" not in feed["settings"] and feed["poll_seconds"] == 5
    # an unplayed "show now" message drops out after ONCE_SECONDS
    with server.db() as db:
        s = json.loads(db.execute("SELECT settings FROM devices WHERE id=?", (d["id"],)).fetchone()[0])
    assert [m["id"] for m in server.active_messages(s, now=time.time() + server.ONCE_SECONDS + 1)] == [keep["id"]]
    r = c.delete(f"{url}/{keep['id']}").json()
    assert [m["id"] for m in r["settings"]["messages"]] == [once["id"]]
    for i in range(server.MSG_MAX):
        assert c.post(url, json={"text": f"M{i}", "repeat": True}).status_code == 200
    assert c.post(url, json={"text": "ONE TOO MANY", "repeat": True}).status_code == 400


def test_message_rendering_and_queue():
    from scoretime import app as dev_app
    card = render.message_card({"text": "GO TEAM", "color": "FFC800"})
    assert card.size[1] == 32 and card.getbbox()
    strip = render.build_strip([], None, {}, messages=[{"text": "GO TEAM", "color": "FFC800", "repeat": True}])
    assert strip.width >= card.width
    f0 = render.alert_frame({"kind": "msg", "text": "HI", "color": "00BEFF"}, 2.0, None)
    assert f0.size == (192, 32) and f0.getpixel((5, 1)) != (0, 0, 0)   # rails on
    st = dev_app.State()
    msgs = [{"id": "a", "text": "NOW", "repeat": False}, {"id": "b", "text": "KEEP", "repeat": True}]
    assert st.take_messages(msgs) == [msgs[1]]
    assert len(st.alert_queue) == 1 and st.alert_queue[0]["kind"] == "msg" and st.alert_queue[0]["seconds"] > 5
    st.take_messages(msgs)
    assert len(st.alert_queue) == 1          # each "show now" message plays once


def _fixture(name):
    with open(os.path.join(ROOT, "tests", "fixtures", name)) as f:
        return json.load(f)


def test_player_stat_lines():
    nfl = espn.player_lines("nfl", _fixture("espn_nfl_summary_box.json"))
    assert nfl["3139477"] == "19/34 243 YDS 2 TD 2 INT, 4 CAR 22 YDS"          # QB: passing + rushing
    assert nfl["15847"] == "7 REC 100 YDS 1 TD"
    epl = espn.player_lines("epl", _fixture("espn_epl_summary_box.json"))
    assert epl["196176"] == "1 SAVE 0 GA" and epl["231182"].startswith("1 G 0 A")
    assert espn.stat_line("basketball", {"x": {"MIN": "0", "PTS": "0"}}) == "DID NOT PLAY"
    assert espn.stat_line("basketball", {"x": {"MIN": "36", "PTS": "31", "REB": "9", "AST": "7", "3PT": "4-9"}}) == "31 PTS 9 REB 7 AST 4 3PM"
    assert espn.stat_line("hockey", {"forwards": {"G": "1", "A": "2", "SOG": "4", "+/-": "2"}}) == "1 G 2 A 4 SOG +2"
    assert espn.stat_line("hockey", {"goalies": {"SV": "30", "GA": "2", "SV%": ".938"}}) == "30 SV 2 GA .938"
    assert espn.stat_line("baseball", {"batting": {"H-AB": "2-4", "AB": "4", "HR": "1", "RBI": "3", "BB": "0"}}) == "2-4 1 HR 3 RBI"
    assert espn.stat_line("baseball", {"pitching": {"IP": "6.0", "K": "8", "ER": "1"}}) == "6.0 IP 8 K 1 ER"
    roster = espn.normalize_roster(_fixture("espn_nfl_roster.json"))
    assert len(roster) > 40 and all(p["id"] and p["name"] for p in roster)
    assert any(p["pos"] == "QB" for p in roster)


def test_player_cards_feed(monkeypatch):
    from fastapi.testclient import TestClient
    import app as server
    monkeypatch.setattr(server, "DEMO", False)
    nfl = espn.normalize_scoreboard("nfl", demo_data.raw_scoreboard("nfl"))
    live = next(g for g in nfl if g["state"] == "in")
    monkeypatch.setattr(server, "league_games", lambda lg: nfl if lg == "nfl" else [])
    monkeypatch.setattr(server, "league_teams", lambda lg: [live["home"], live["away"]])
    monkeypatch.setattr(server.cache, "box_lines", lambda lg, ev, is_live: {"p1": "20/30 250 YDS 2 TD"} if ev == live["id"] else {"p2": "5 REC 80 YDS"})
    monkeypatch.setattr(server.cache, "last_game", lambda lg, tid: {"id": "999", "date": "2026-12-13T18:00Z", "competitions": [{"competitors": [
        {"homeAway": "away", "team": {"id": "77", "abbreviation": "KC"}, "score": "20"},
        {"homeAway": "home", "team": {"id": "88", "abbreviation": "CIN"}, "score": "30"}]}]})
    sel = {"players": [{"league": "nfl", "team_id": live["home"]["id"], "id": "p1", "short": "J. Doe", "pos": "QB"},
                       {"league": "nfl", "team_id": "77", "id": "p2", "short": "T. Kelce", "pos": "TE"},
                       {"league": "nfl", "team_id": "77", "id": "p3", "short": "A. Bench", "pos": "WR"}]}
    cards = server.player_cards(sel, {"timezone": "America/Chicago"})
    assert cards[0]["live"] and cards[0]["line"] == "20/30 250 YDS 2 TD" and cards[0]["when"].startswith("LIVE")
    assert cards[1]["when"] == "DEC 13 @ CIN L 20-30" and cards[1]["line"] == "5 REC 80 YDS"
    assert cards[2]["line"] == "DID NOT PLAY"
    img = render.build_strip([], None, {}, players=cards)
    assert img.height == 32 and img.width > 150
    # saved with the selection, deduped and capped
    c = TestClient(server.app)
    dev = c.post("/api/device/register", json={"hardware_id": "pi-pl"}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    code = c.get("/api/device/feed", headers=h).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "pl@example.com", "password": "goteam1234"})
    d = c.post("/api/me/devices/claim", json={"code": code}).json()
    many = [{"league": "nfl", "team_id": "77", "id": f"x{i}"} for i in range(9)] + [{"league": "nfl", "team_id": "77", "id": "x0"}]
    r = c.put(f"/api/me/devices/{d['id']}/selection", json={"leagues": {}, "players": many}).json()
    assert len(r["players"]) == server.MAX_PLAYERS
    assert c.put(f"/api/me/devices/{d['id']}/selection", json={"players": [{"league": "nfl", "team_id": "../x", "id": "1"}]}).status_code == 422
    feed = c.get("/api/device/feed", headers=h).json()
    assert len(feed["players"]) == server.MAX_PLAYERS


def test_market_ticker(monkeypatch):
    from fastapi.testclient import TestClient
    import app as server
    import markets
    chart = {"chart": {"result": [{"meta": {"symbol": "^GSPC", "regularMarketPrice": 6974.08},
                                   "indicators": {"quote": [{"close": [6984.58, 6893.46, 6974.08]}]}}]}}
    q = markets.parse_chart(chart)
    assert q["label"] == "S&P 500" and q["change_pct"] == 1.17          # from the previous daily close
    assert markets.fmt_price(44895.2) == "$44,895" and markets.fmt_price(0.04561) == "$0.0456"
    m = markets.Markets()
    calls = []
    def fake(url, timeout=10):
        calls.append(url)
        if "simple/price" in url:
            return {"bitcoin": {"usd": 44895, "usd_24h_change": -2.5}}
        return {"chart": {"result": [{"meta": {"symbol": "AAPL", "regularMarketPrice": 326.57, "regularMarketChangePercent": 0.42}}]}}
    monkeypatch.setattr(markets, "_get_json", fake)
    items = [{"kind": "crypto", "id": "bitcoin", "symbol": "BTC"}, {"kind": "stock", "id": "AAPL"}]
    out = m.quotes(items)
    assert [(x["label"], x["price_text"], x["change_pct"]) for x in out] == [("BTC", "$44,895", -2.5), ("AAPL", "$326.57", 0.42)]
    m.quotes(items)
    assert len(calls) == 2                       # cached: one call per source per TTL
    img = render.ticker_card(out)
    assert img.height == 32 and img.getpixel((0, 0)) == (0, 0, 0)
    # settings + feed rules
    monkeypatch.setattr(server, "DEMO", False)
    monkeypatch.setattr(server, "MARKETS", m)
    s = {"ticker": {"items": items, "when": "idle"}}
    assert len(server.ticker_for(s, live=False)) == 2 and server.ticker_for(s, live=True) == []
    assert len(server.ticker_for({"ticker": {"items": items, "when": "always"}}, live=True)) == 2
    monkeypatch.setattr(server, "DEMO", True)
    c = TestClient(server.app)
    dev = c.post("/api/device/register", json={"hardware_id": "pi-tk"}).json()
    code = c.get("/api/device/feed", headers={"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "tk@example.com", "password": "goteam1234"})
    d = c.post("/api/me/devices/claim", json={"code": code}).json()
    url = f"/api/me/devices/{d['id']}/settings"
    r = c.put(url, json={"ticker": {"items": items + items, "when": "always"}}).json()
    assert len(r["settings"]["ticker"]["items"]) == 2 and r["settings"]["ticker"]["when"] == "always"
    assert c.put(url, json={"ticker": {"items": [{"kind": "bond", "id": "X"}]}}).status_code == 422
    assert c.put(url, json={"ticker": {"items": [{"kind": "stock", "id": "../etc"}]}}).status_code == 422


def test_sleeper_fantasy(monkeypatch):
    from fastapi.testclient import TestClient
    import app as server
    import sleeper
    fx = _fixture("sleeper_league.json")
    teams = sleeper.team_names(fx["rosters"], fx["users"])
    assert teams[1] == {"roster_id": 2, "name": "Giant Dolphins", "owner": "2KSports", "record": "6-7"}
    pairs = sleeper.pair_matchups(fx["matchups"], teams, 2)
    assert len(pairs) == 6 and pairs[0][0]["me"] and pairs[0][0]["name"] == "Giant Dolphins"
    assert all(len(p) == 2 for p in pairs)
    # the board: live week from Sleeper's state while the league's season is on
    s = sleeper.Sleeper()
    def fake(url, timeout=10):
        if url.endswith("/state/nfl"):
            return {"season": "2026", "display_week": 15, "week": 15}
        if url.endswith("/league/123"):
            return {"name": "Hardy Family League \U0001F3C8", "season": "2026", "status": "in_season", "settings": {}}
        if url.endswith("/rosters"):
            return fx["rosters"]
        if url.endswith("/users"):
            return fx["users"]
        if url.endswith("/matchups/15"):
            return fx["matchups"]
        raise AssertionError(url)
    monkeypatch.setattr(sleeper, "_get_json", fake)
    b = s.board("123", 2, "mine")
    assert b["week"] == 15 and len(b["pairs"]) == 1
    assert len(s.board("123", 2, "all")["pairs"]) == 6
    assert s.board("../x", 2) is None
    monkeypatch.setattr(server, "DEMO", False)
    monkeypatch.setattr(server, "SLEEPER", s)
    f = server.fantasy_for({"fantasy": {"league_id": "123", "roster_id": 3, "show": "mine"}})
    assert f["league"] == "HARDY FAMILY LEAGUE" and f["pairs"][0][0]["name"] == "GORDON X GORDON"   # emoji dropped
    img = render.fantasy_card(f)
    assert img.height == 32 and img.width > 100
    assert server.fantasy_for({"fantasy": {"league_id": "123", "enabled": False}}) is None
    # settings round trip
    monkeypatch.setattr(server, "DEMO", True)
    c = TestClient(server.app)
    dev = c.post("/api/device/register", json={"hardware_id": "pi-fx"}).json()
    code = c.get("/api/device/feed", headers={"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "fx@example.com", "password": "goteam1234"})
    d = c.post("/api/me/devices/claim", json={"code": code}).json()
    url = f"/api/me/devices/{d['id']}/settings"
    r = c.put(url, json={"fantasy": {"league_id": "123", "league_name": "Hardy", "roster_id": 2, "show": "all"}}).json()
    assert r["settings"]["fantasy"]["roster_id"] == 2 and r["settings"]["fantasy"]["show"] == "all"
    assert c.put(url, json={"fantasy": {"league_id": "12a"}}).status_code == 422
    assert c.put(url, json={"fantasy": {"league_id": ""}}).json()["settings"]["fantasy"] == {}
    assert c.get("/api/fantasy/sleeper/leagues", params={"username": "bad name!"}).status_code == 400


def test_scroll_speed_and_color_order():
    from fastapi.testclient import TestClient
    from PIL import Image
    import app as server
    from scoretime import app as dev_app
    cfg = dev_app.load_config(None)
    # old 1-3 setting still maps to 40 px/s per step; new setting wins and is clamped
    assert dev_app.scroll_px_per_s({"speed": 1}, cfg) == 40
    assert dev_app.scroll_px_per_s({"speed": 3, "scroll_pps": 8}, cfg) == 8
    assert dev_app.scroll_px_per_s({"scroll_pps": 1}, cfg) == dev_app.SCROLL_PPS_MIN
    # fractional steps: 8 px/s at 40 fps moves 8 px in one second
    sc = dev_app.Scroller(192)
    sc.set_strip(Image.new("RGB", (500, 32)), "k")
    for _ in range(40):
        sc.frame(8 / 40)
    assert round(sc.offset) == 8
    # channel order: RBG swaps green and blue
    px = Image.new("RGB", (1, 1), (255, 120, 10))
    assert dev_app.apply_color_order(px, "RBG").getpixel((0, 0)) == (255, 10, 120)
    assert dev_app.apply_color_order(px, "RGB").getpixel((0, 0)) == (255, 120, 10)
    assert dev_app.apply_color_order(px, "XYZ").getpixel((0, 0)) == (255, 120, 10)
    # a color order change shows the test pattern, the first feed after boot doesn't
    st = dev_app.State()
    st.set_games([], settings={"color_order": "RGB"})
    assert st.color_test_until == 0
    st.set_games([], settings={"color_order": "RBG"})
    assert st.color_test_until > time.time()
    assert render.color_test_screen().size == (192, 32)
    # server validation
    c = TestClient(server.app)
    d = c.post("/api/device/register", json={"hardware_id": "pi-speed"}).json()
    h = {"X-Device-Id": d["device_id"], "X-Device-Secret": d["device_secret"]}
    code = c.get("/api/device/feed", headers=h).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "speed@example.com", "password": "goteam1234"})
    dv = c.post("/api/me/devices/claim", json={"code": code}).json()
    url = f"/api/me/devices/{dv['id']}/settings"
    assert c.put(url, json={"scroll_pps": 500}).status_code == 422
    assert c.put(url, json={"color_order": "RRB"}).status_code == 422
    r = c.put(url, json={"scroll_pps": 6, "color_order": "RBG"}).json()["settings"]
    assert r["scroll_pps"] == 6 and r["color_order"] == "RBG"
    s = c.get("/api/device/feed", headers=h).json()["settings"]
    assert s["scroll_pps"] == 6 and s["color_order"] == "RBG"


def test_boot_splash_and_saved_color_order(tmp_path):
    """Boot logo animates for its first seconds, then the board moves on; the last
    color order is remembered so the logo shows in the right colors on the next boot."""
    from scoretime import app as dev_app, splash
    frames = [splash.splash_frame(t / 10) for t in range(1, 70)]
    assert all(im.size == (192, 32) and im.getbbox() for im in frames)
    assert len({im.tobytes() for im in frames}) > 50
    assert splash.splash_frame(1.5).tobytes() == splash.splash_frame(1.5).tobytes()

    cfg = dev_app.load_config(None)
    cfg.update(source="demo", state_file=str(tmp_path / "device.json"),
               wifi_state_file=str(tmp_path / "wifi_state"))
    shown = []
    dummy = type("Null", (), {"width": 192, "height": 32, "show": lambda s, i: None,
                              "set_brightness": lambda s, b: None})()
    dev_app.run(cfg, dummy, frames=260, on_frame=shown.append)
    assert shown[10].tobytes() == splash.splash_frame(10 / cfg["fps"]).tobytes()
    assert shown[-1].tobytes() != splash.splash_frame(259 / cfg["fps"]).tobytes()

    order = tmp_path / "color_order"
    order.write_text("RBG")
    st = dev_app.State()
    assert dev_app.board_color_order(st, dev_app._read_color_order(order)) == "RBG"
    st.set_games([], settings={"color_order": "GRB"})
    assert dev_app.board_color_order(st, "RBG") == "GRB"


def test_hotspot_settings_and_idle_retry(monkeypatch, tmp_path):
    from scoretime import setup_portal as sp

    class Rec(sp.NM):
        def __init__(self):
            self.calls = []

        def run(self, *args, timeout=60):
            self.calls.append(args)
            import subprocess
            return subprocess.CompletedProcess(args, 0, "", "")

    nm = Rec()
    nm.start_ap("ScoreTime-1234", "pw12345678")
    add = next(c for c in nm.calls if c[:2] == ("con", "add"))
    joined = " ".join(add)
    assert "wifi-sec.pmf disable" in joined and "wifi-sec.proto rsn" in joined and "802-11-wireless.channel 6" in joined

    # an idle hotspot with a saved Wi-Fi drops back to try home Wi-Fi again
    class Fake(sp.FakeNM):
        retried = 0
        def has_saved_wifi(self): return True
        def retry_saved(self):
            Fake.retried += 1
            raise SystemExit  # stop the endless loop
    monkeypatch.setattr(sp, "SETUP_AFTER", 0)
    monkeypatch.setattr(sp, "RETRY_HOME_AFTER", 0)
    monkeypatch.setattr(sp, "STATE_FILE", str(tmp_path / "wifi_state"), raising=False)
    monkeypatch.setattr(sp, "write_state", lambda *a, **k: None)
    monkeypatch.setattr(sp, "board_identity", lambda: ("ScoreTime-1234", "pw12345678"))
    monkeypatch.setattr(sp.time, "sleep", lambda s: None)
    f = Fake()
    try:
        sp.run(f, 0, "127.0.0.1")
    except SystemExit:
        pass
    assert Fake.retried == 1 and f.ap is False


def test_config_tolerates_hand_edits(tmp_path):
    from scoretime import app as dev_app
    p = tmp_path / "config.json"
    p.write_text('{"hardware": {"gpio_slowdown": 2, "limit_refresh_rate_hz": 120,}, }')
    cfg = dev_app.load_config(str(p))
    assert cfg["hardware"]["limit_refresh_rate_hz"] == 120 and "config_error" not in cfg
    p.write_text('{"hardware": {"gpio_slowdown": 2 "brightness": 50}}')
    cfg = dev_app.load_config(str(p))
    assert cfg["config_error"] == "LINE 1" and cfg["hardware"]["gpio_slowdown"] == 4
    img = dev_app.build_frame_source(dev_app.State(), {**cfg, "state_file": str(tmp_path / "d.json"),
                                                      "wifi_state_file": str(tmp_path / "w")}, 192)()
    assert img.getbbox() is not None


def test_captive_dns_check_and_led_hint(monkeypatch):
    import socket
    import struct
    import threading
    from scoretime import setup_portal as sp
    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    srv.bind(("127.0.0.1", 0))

    def serve():
        d, a = srv.recvfrom(512)
        srv.sendto(d[:2] + b"\x81\x80" + d[4:6] + b"\x00\x01\x00\x00\x00\x00" + d[12:] + b"\xc0\x0c"
                   + struct.pack(">HHIH", 1, 1, 60, 4) + bytes([10, 42, 0, 1]), a)
    threading.Thread(target=serve, daemon=True).start()
    assert sp.dns_lookup("connectivitycheck.gstatic.com", "127.0.0.1", port=srv.getsockname()[1]) == "10.42.0.1"
    srv.close()
    # the hotspot screen alternates with the "open 10.42.0.1" hint
    assert render.message_screen("THEN OPEN 10.42.0.1", "TURN MOBILE DATA OFF").getbbox()


def test_software_update_settings_and_status():
    from fastapi.testclient import TestClient
    import app as server
    c = TestClient(server.app)
    dev = c.post("/api/device/register", json={"hardware_id": "pi-up"}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    code = c.get("/api/device/feed", headers=h).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "updates@example.com", "password": "goteam1234"})
    d = c.post("/api/me/devices/claim", json={"code": code}).json()
    assert d["status"] == {}
    r = c.put(f"/api/me/devices/{d['id']}/settings", json={"auto_update": False}).json()
    assert r["settings"]["auto_update"] is False
    r = c.post(f"/api/me/devices/{d['id']}/update-check").json()
    req = r["settings"]["update_request"]
    assert req > 0 and c.get("/api/device/feed", headers=h).json()["settings"]["update_request"] == req
    assert c.post("/api/device/status", json={"version": "a" * 40, "update_state": "up_to_date", "can_update": True}).status_code == 422
    assert c.post("/api/device/status", headers=h, json={"version": "a" * 41}).status_code == 422
    assert c.post("/api/device/status", headers=h, json={"version": "a" * 40, "update_state": "up_to_date",
                                                          "checked": 123.0, "can_update": True}).json() == {"ok": True}
    st = next(x for x in c.get("/api/me/devices").json() if x["id"] == d["id"])["status"]
    assert st["version"] == "a" * 40 and st["update_state"] == "up_to_date" and st["reported"] > 0


def test_git_head(tmp_path):
    import versions
    sha, g = "a" * 40, tmp_path / ".git"
    assert versions.git_head(g) == ""
    g.mkdir()
    (g / "HEAD").write_text(sha + "\n")
    assert versions.git_head(g) == sha
    (g / "HEAD").write_text("ref: refs/heads/main\n")
    assert versions.git_head(g) == ""
    (g / "packed-refs").write_text(f"# pack-refs with: peeled\n{'b' * 40} refs/remotes/origin/main\n{sha} refs/heads/main\n")
    assert versions.git_head(g) == sha
    (g / "refs" / "heads").mkdir(parents=True)
    (g / "refs" / "heads" / "main").write_text("c" * 40 + "\n")      # a loose ref wins
    assert versions.git_head(g) == "c" * 40


def test_versions_shown_in_the_app(monkeypatch, tmp_path):
    import app as server
    import versions
    from fastapi.testclient import TestClient
    sha = lambda ch: ch * 40  # noqa: E731
    # d = merge of pull request branch commit c onto b; b on a
    commits = [{"sha": sha("d"), "date": "2026-12-31T00:04:21Z", "title": versions._title("Merge pull request #44 from x/y\n\nMuni screen"), "parent": sha("b")},
               {"sha": sha("c"), "date": "2026-12-30T23:47:47Z", "title": "work in progress", "parent": sha("b")},
               {"sha": sha("b"), "date": "2026-12-30T22:46:56Z", "title": "Golf mode", "parent": sha("a")},
               {"sha": sha("a"), "date": "2026-12-22T23:25:09Z", "title": "Install as app", "parent": sha("0")}]
    calls, fail = [], []

    def fetch():
        calls.append(1)
        if fail:
            raise OSError("no network")
        return commits
    monkeypatch.setattr(server, "DEMO", False)
    monkeypatch.setattr(server, "releases", versions.Versions(fetch))
    monkeypatch.setattr(server, "SERVER_VERSION", sha("d"))
    exe = tmp_path / "ScoreTimeGolf.exe"
    exe.write_bytes(b"MZ")
    (tmp_path / "golf-helper-version.txt").write_text("1.2\n")
    monkeypatch.setattr(server, "GOLF_HELPER", exe)

    c = TestClient(server.app)
    assert c.get("/api/me/versions").status_code == 401
    c.post("/api/auth/signup", json={"email": "versions@b.co", "password": "goteam1234"})
    dev = c.post("/api/device/register", json={"hardware_id": "pi-ver"}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    code = c.get("/api/device/feed", headers=h).json()["pair_code"]
    did = c.post("/api/me/devices/claim", json={"code": code}).json()["id"]
    v = c.get("/api/me/versions").json()
    assert v["latest"] == {"sha": sha("d"), "date": "2026-12-31T00:04:21Z", "title": "Muni screen"}
    assert v["server"]["is_latest"] is True and v["server"]["behind"] == 0
    assert v["boards"] == {did: None} and v["golf_helper"] is None

    # the board's own last check said "up to date", but something newer came out since
    c.post("/api/device/status", json={"version": sha("a"), "update_state": "up_to_date", "can_update": True}, headers=h)
    b = c.get("/api/me/versions").json()["boards"][did]
    assert b["is_latest"] is False and b["behind"] == 2 and b["missing"] == ["Muni screen", "Golf mode"]
    c.post("/api/device/status", json={"version": sha("9"), "can_update": True}, headers=h)
    b = c.get("/api/me/versions").json()["boards"][did]
    assert b["is_latest"] is False and b["behind"] is None and b["date"] is None

    # golf helper: compared with the one this server hands out
    c.put("/api/me/golf", json={"sim": "muni"})
    assert c.get("/api/me/versions").json()["golf_helper"] == {"version": "", "offered": "1.2", "is_latest": None}
    tok = c.post("/api/golf/link", json={"code": c.post("/api/me/golf/code").json()["code"]}).json()["token"]
    for have, latest in (("1.1", False), ("1.2", True)):
        c.post("/api/golf/state", json={"version": have}, headers={"X-Golf-Token": tok})
        assert c.get("/api/me/versions").json()["golf_helper"]["is_latest"] is latest

    # cached; "check now" soon after doesn't hammer GitHub; an outage keeps the last answer and says so
    assert len(calls) == 1
    c.get("/api/me/versions?fresh=1")
    assert len(calls) == 1
    fail.append(1)
    server.releases._tried -= versions.FRESH_SECONDS + 1
    v = c.get("/api/me/versions?fresh=1").json()
    assert len(calls) == 2 and v["ok"] is False and v["latest"]["sha"] == sha("d")

    # GitHub never answered: nothing is called up to date
    monkeypatch.setattr(server, "releases", versions.Versions(fetch))
    v = c.get("/api/me/versions").json()
    assert v["latest"] is None and v["server"]["is_latest"] is None


def test_updater_decides_when_to_check(tmp_path):
    from scoretime import updater
    night, day = datetime(2026, 12, 20, 3, 0), datetime(2026, 12, 20, 15, 0)
    now = 1_000_000.0
    fresh, stale, old = {"checked": now - 3600}, {"checked": now - 21 * 3600}, {"checked": now - 49 * 3600}
    assert updater.should_auto_check({}, stale, now, night, live=False)
    assert not updater.should_auto_check({}, fresh, now, night, live=False)
    assert not updater.should_auto_check({}, stale, now, night, live=True)
    assert not updater.should_auto_check({"auto_update": False}, old, now, night, live=False)
    assert not updater.should_auto_check({}, stale, now, day, live=False)
    assert updater.should_auto_check({}, old, now, day, live=False)
    assert not updater.should_auto_check({}, {**old, "state": "updating"}, now, day, live=False)

    script = tmp_path / "scoretime-update"
    script.write_text("#!/bin/sh\n")
    (tmp_path / "VERSION").write_text("b" * 40 + "\n")
    started, posted = [], []
    u = updater.Updater(posted.append, updater=script, version_file=tmp_path / "VERSION",
                        status_file=tmp_path / "status.json", handled_file=tmp_path / "handled",
                        start=lambda: started.append(1))
    (tmp_path / "status.json").write_text(json.dumps({"state": "up_to_date", "checked": now - 3600}))
    u.tick({"update_request": now - 10}, live=False, local=day, now=now)
    assert started == [1] and posted[-1]["version"] == "b" * 40 and posted[-1]["can_update"] is True
    u._started_at = 0
    u.tick({"update_request": now - 10}, live=False, local=day, now=now + 5)    # same request: not again
    assert started == [1] and len(posted) == 1                                  # unchanged status: not re-sent
    u.tick({"update_request": now + 100}, live=False, local=day, now=now + 200)  # new press
    assert started == [1, 1]
    u2 = updater.Updater(posted.append, updater=tmp_path / "missing", start=lambda: started.append(2),
                         version_file=tmp_path / "VERSION", status_file=tmp_path / "status.json",
                         handled_file=tmp_path / "handled2")
    u2.tick({"update_request": now + 500}, live=False, local=night, now=now + 600)
    assert 2 not in started and posted[-1]["can_update"] is False


def test_update_script_installs_and_rolls_back(tmp_path):
    """Runs device/setup/scoretime-update against a fake board: fake GitHub, fake installer."""
    import shutil
    import subprocess
    import tarfile
    if not shutil.which("rsync"):
        import pytest
        pytest.skip("rsync not installed")
    src = os.path.join(ROOT, "device", "setup", "scoretime-update")
    text = open(src).read()
    root = tmp_path / "root"
    for d in ("opt/scoretime", "etc/scoretime", "var/lib/scoretime", "var/log", "boot/firmware", "bin"):
        (root / d).mkdir(parents=True)
    (root / "opt/scoretime/VERSION").write_text("a" * 40 + "\n")
    (root / "opt/scoretime/old.txt").write_text("old")
    (root / "boot/firmware/config.txt").write_text("x\n")
    (root / "boot/firmware/cmdline.txt").write_text("y\n")
    # the "new version" on GitHub: its installer copies itself in and writes VERSION
    new = tmp_path / "pkg" / "score-time-x"
    (new / "device/setup").mkdir(parents=True)
    (new / "device/setup/install.sh").write_text(
        f'set -e\n[ -f "{tmp_path}/fail" ] && exit 1\n'
        f'rsync -a --delete "$(dirname "$0")/../../" "{root}/opt/scoretime/"\n'
        f'echo "$SCORETIME_VERSION" > "{root}/opt/scoretime/VERSION"\n')
    with tarfile.open(tmp_path / "new.tgz", "w:gz") as tf:
        tf.add(new, arcname="score-time-x")
    latest = "c" * 40
    fake = root / "bin"
    (fake / "curl").write_text(f'#!/bin/sh\ncase "$*" in *api.github.com*) echo {latest};; *codeload*) cat "{tmp_path}/new.tgz";; esac\n')
    (fake / "systemctl").write_text(f'#!/bin/sh\necho "$*" >> "{tmp_path}/systemctl.log"\n')
    (fake / "id").write_text("#!/bin/sh\necho 0\n")
    for f in fake.iterdir():
        f.chmod(0o755)
    for a, b in (("/opt/scoretime", f"{root}/opt/scoretime"), ("/etc/scoretime", f"{root}/etc/scoretime"),
                 ("/var/lib/scoretime", f"{root}/var/lib/scoretime"), ("/var/log/", f"{root}/var/log/"),
                 ("/boot/firmware", f"{root}/boot/firmware"), ("BOOT=/boot;", f"BOOT={root}/boot;")):
        text = text.replace(a, b)
    script = tmp_path / "upd.sh"
    script.write_text(text)
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    status = root / "var/lib/scoretime/update-status.json"

    r = subprocess.run(["bash", str(script), "--check"], env=env, capture_output=True, text=True)
    assert r.returncode == 0 and "Update available" in r.stdout
    assert json.loads(status.read_text())["state"] == "update_available"

    (tmp_path / "fail").write_text("1")
    r = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
    assert r.returncode == 1, r.stdout + r.stderr
    assert (root / "opt/scoretime/VERSION").read_text().startswith("a" * 40)       # old version kept
    assert json.loads(status.read_text())["state"] == "failed"

    (tmp_path / "fail").unlink()
    r = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (root / "opt/scoretime/VERSION").read_text().strip() == latest
    assert not (root / "opt/scoretime/old.txt").exists()
    st = json.loads(status.read_text())
    assert st["state"] == "updated" and st["latest"] == latest and st["checked"] > 0
    assert "restart scoretime.service" in (tmp_path / "systemctl.log").read_text()

    r = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
    assert r.returncode == 0 and "Up to date" in r.stdout


def test_boot_partition_wifi_file_and_log(tmp_path, monkeypatch):
    from scoretime import setup_portal as sp
    assert sp.read_boot_wifi(tmp_path) is None
    (tmp_path / "scoretime-wifi.txt").write_text("ssid = Hardy Home 5G\npassword=pa=ss word\n")
    assert sp.read_boot_wifi(tmp_path) == ("Hardy Home 5G", "pa=ss word")
    monkeypatch.setattr(sp, "BOOT_DIR", tmp_path)
    sp.boot_log("hotspot failed (try 1): radio off", sp.FakeNM())
    text = (tmp_path / "scoretime-wifi-log.txt").read_text()
    assert "radio off" in text and "(dry run)" in text


def test_flicker_settings(tmp_path):
    """App flicker presets become LED driver options; a change saves them and restarts the driver."""
    from fastapi.testclient import TestClient
    import app as server
    from scoretime import app as dev_app
    from scoretime import tuning
    assert tuning.overrides(None) == {} and tuning.overrides({"mode": "board"}) == {}
    assert tuning.overrides({"mode": "steady"})["limit_refresh_rate_hz"] == 120
    assert tuning.overrides({"mode": "custom", "pwm_bits": 40, "gpio_slowdown": 2, "test": 5}) == {"pwm_bits": 11, "gpio_slowdown": 2}
    assert tuning.overrides({"mode": "nonsense"}) == {}
    p = tmp_path / "display_tuning.json"
    assert tuning.load(p) == {}
    assert tuning.save(p, {"pwm_bits": 9})
    assert tuning.load(p) == {"pwm_bits": 9}
    tuning.mark_test(p)
    assert tuning.take_test_mark(p) and not tuning.take_test_mark(p)
    assert render.flicker_test_screen(3.0, "STEADY").size == (192, 32)

    # render loop: nothing happens until the app's settings arrive, then a change restarts
    cfg = dev_app.load_config(None)
    cfg["state_file"] = str(tmp_path / "device.json")
    cfg["wifi_state_file"] = str(tmp_path / "wifi")
    cfg["splash"] = False

    class Src:
        def __init__(self, cfg, state):
            self.state = state

        def poll(self):
            self.state.set_games([], settings={"display": {"mode": "steady"}})
            return 60

    dummy = type("Null", (), {"width": 192, "height": 32, "show": lambda s, i: None,
                              "set_brightness": lambda s, b: None})()
    orig, orig_sleep = dev_app.CloudSource, dev_app.time.sleep
    dev_app.CloudSource = Src
    dev_app.time.sleep = lambda s: None
    try:
        assert dev_app.run(cfg, dummy, frames=100, tuning_path=p, running_tuning={"pwm_bits": 9}) == "restart"
        assert tuning.load(p) == tuning.PRESETS["steady"] and tuning.take_test_mark(p)
        # already running those: no restart
        assert dev_app.run(cfg, dummy, frames=100, tuning_path=p, running_tuning=tuning.PRESETS["steady"]) is None
    finally:
        dev_app.CloudSource, dev_app.time.sleep = orig, orig_sleep

    # "Show test pattern" shows it, without a restart
    st = dev_app.State()
    st.set_games([], settings={"display": {"mode": "steady"}})
    st.set_games([], settings={"display": {"mode": "steady", "test": 1.0}})
    assert st.flicker_test_until > time.time()

    # server validation
    c = TestClient(server.app)
    d = c.post("/api/device/register", json={"hardware_id": "pi-flicker"}).json()
    h = {"X-Device-Id": d["device_id"], "X-Device-Secret": d["device_secret"]}
    code = c.get("/api/device/feed", headers=h).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "flicker@example.com", "password": "goteam1234"})
    dv = c.post("/api/me/devices/claim", json={"code": code}).json()
    url = f"/api/me/devices/{dv['id']}/settings"
    assert c.put(url, json={"display": {"mode": "wobbly"}}).status_code == 422
    assert c.put(url, json={"display": {"mode": "custom", "pwm_bits": 12}}).status_code == 422
    r = c.put(url, json={"display": {"mode": "custom", "pwm_bits": 9, "limit_refresh_rate_hz": 100}}).json()["settings"]
    assert r["display"] == {"mode": "custom", "pwm_bits": 9, "limit_refresh_rate_hz": 100}
    s = c.get("/api/device/feed", headers=h).json()["settings"]
    assert s["display"]["pwm_bits"] == 9


def test_screen_rotate(tmp_path):
    """settings.rotate = 180 flips the picture for boards mounted upside down; the
    last value is kept on disk so the boot logo is the right way up too."""
    from fastapi.testclient import TestClient
    from PIL import Image
    import app as server
    from scoretime import app as dev_app
    img = Image.new("RGB", (192, 32))
    img.putpixel((0, 0), (255, 0, 0))
    flipped = dev_app.apply_rotation(img, 180)
    assert flipped.size == (192, 32) and flipped.getpixel((191, 31)) == (255, 0, 0)
    assert dev_app.apply_rotation(img, 0).getpixel((0, 0)) == (255, 0, 0)
    assert dev_app.apply_rotation(img, "junk").getpixel((0, 0)) == (255, 0, 0)
    path = tmp_path / "rotate"
    assert dev_app._read_rotation(path) == 0
    dev_app._save_rotation(path, 180)
    st = dev_app.State()
    assert dev_app.board_rotation(st, dev_app._read_rotation(path)) == 180   # before settings arrive
    st.set_games([], settings={"rotate": 0})
    assert dev_app.board_rotation(st, 180) == 0
    st.set_games([], settings={"rotate": 180})
    assert dev_app.board_rotation(st, 0) == 180
    # whole frame loop: the panel gets the flipped picture
    shown = []
    class Rec:
        width, height = 192, 32
        def set_brightness(self, b): pass
        def show(self, im): shown.append(im)
    cfg = dev_app.load_config(None)
    cfg.update(source="demo", splash=False, rotate=180, state_file=str(tmp_path / "state.json"))
    rendered = []
    dev_app.run(cfg, Rec(), frames=2, on_frame=rendered.append)
    assert shown[-1].tobytes() == rendered[-1].transpose(Image.Transpose.ROTATE_180).tobytes()
    assert dev_app._read_rotation(tmp_path / "rotate") == 180
    # server validation
    c = TestClient(server.app)
    d = c.post("/api/device/register", json={"hardware_id": "pi-rotate"}).json()
    h = {"X-Device-Id": d["device_id"], "X-Device-Secret": d["device_secret"]}
    code = c.get("/api/device/feed", headers=h).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "rotate@example.com", "password": "goteam1234"})
    dv = c.post("/api/me/devices/claim", json={"code": code}).json()
    url = f"/api/me/devices/{dv['id']}/settings"
    assert c.put(url, json={"rotate": 90}).status_code == 422
    assert c.put(url, json={"rotate": 180}).json()["settings"]["rotate"] == 180
    assert c.get("/api/device/feed", headers=h).json()["settings"]["rotate"] == 180


def test_stream_delay_holds_scores_back(monkeypatch):
    """The board shows each poll's games `stream_delay` seconds after they arrive, so it doesn't spoil a stream."""
    from scoretime import app as dev_app
    buf = dev_app.DelayBuffer()
    assert buf.push(["a"], 20, now=100) is None              # nothing is old enough yet
    assert buf.push(["b"], 20, now=105) is None
    assert buf.next_due() == 120
    assert buf.due(20, now=119) is None
    assert buf.due(20, now=120) == ["a"]
    assert buf.due(20, now=126) == ["b"]
    assert buf.push(["c"], 0, now=130) == ["c"]               # delay off: live
    assert dev_app.stream_delay({}) == dev_app.DEFAULT_STREAM_DELAY
    assert dev_app.stream_delay({"stream_delay": 0}) == 0
    assert dev_app.stream_delay({"stream_delay": 999}) == dev_app.MAX_STREAM_DELAY == 240
    assert dev_app.DEFAULT_STREAM_DELAY == 15

    # the whole device flow: scores (and so alerts) arrive late, settings arrive right away
    clock = [1000.0]
    monkeypatch.setattr(dev_app.time, "time", lambda: clock[0])
    feeds = []

    def fake_http(url, method="GET", body=None, headers=None, timeout=10):
        return feeds[-1]
    monkeypatch.setattr(dev_app, "_http_json", fake_http)
    state = dev_app.State()
    cfg = dev_app.load_config(None)
    src = dev_app.CloudSource(cfg, state)
    src.creds = {"device_id": "d", "device_secret": "s", "claim_token": "t"}
    src.updater.tick = lambda *a, **k: None
    game = {"id": "1", "sport": "football", "state": "in", "away": {"id": "2", "abbr": "BUF", "score": "20"},
            "home": {"id": "12", "abbr": "KC", "score": "24"}, "alert_teams": ["12"]}
    feeds.append({"paired": True, "games": [game], "settings": {"stream_delay": 20, "brightness": 50}, "poll_seconds": 5})
    wait = src.tick()
    assert state.mode == "loading" and state.settings["brightness"] == 50 and 0 < wait <= 5
    clock[0] += 20
    feeds.append({**feeds[-1], "games": [{**game, "home": {**game["home"], "score": "31"}}],
                  "players": [{"name": "MAHOMES", "line": "2 TD"}], "settings": {"stream_delay": 20, "brightness": 80}})
    src.tick()                                                # fetch the touchdown, show the 20 s old score
    assert state.mode == "games" and state.games[0]["home"]["score"] == "24" and not state.alert_queue
    assert state.players == [] and state.settings["brightness"] == 80   # stats wait too; settings don't
    clock[0] += 10
    src.tick()
    assert state.games[0]["home"]["score"] == "24"            # touchdown still held back
    clock[0] += 10
    src.tick()
    assert state.games[0]["home"]["score"] == "31"
    assert [a["label"] for a in state.alert_queue] == ["TOUCHDOWN"] and state.players[0]["line"] == "2 TD"


def test_game_day_countdown(tmp_path):
    """Countdown to a followed team's next game on game day, then the kickoff animation."""
    from datetime import timedelta, timezone as tzu
    from scoretime import app as dev_app, countdown as cd
    g = espn.normalize_scoreboard("nfl", demo_data.raw_scoreboard("nfl"))[0]
    now = 1_000_000.0
    game = {**g, "id": "g1", "state": "pre", "status": ["", ""], "time_valid": True,
            "start": datetime.fromtimestamp(now + 2 * 3600, tzu.utc).isoformat()}
    assert cd.seconds_left(game, now) == 7200 and cd.in_window(7200)
    assert not cd.in_window(cd.seconds_left(game, now - 11 * 3600))       # 13 h out: not game day yet
    assert cd.seconds_left({**game, "time_valid": False}, now) is None    # kickoff time not set
    assert cd.clock_text(7200) == "2:00:00" and cd.clock_text(65.2) == "1:06" and cd.clock_text(9) == "0:09"
    # takes turns with the board, stays up in the last 5 minutes or when that game is held
    shown = [cd.showing(7200, t) for t in range(0, 80)]
    assert sum(shown) == 2 * cd.SHOW_SECONDS
    assert all(cd.showing(200, t) for t in range(80)) and all(cd.showing(7200, t, hold=True) for t in range(80))
    assert cd.due_kickoff(0) and cd.due_kickoff(-60) and not cd.due_kickoff(5) and not cd.due_kickoff(-3600)
    assert cd.start_word({"sport": "basketball"}) == "TIP-OFF" and cd.start_word({"sport": "hockey"}) == "PUCK DROP"
    tz = datetime.now().astimezone().tzinfo
    for secs in (7200, 59.4, 4.3):
        img = cd.screen(game, secs, tz)
        assert img.size == (192, 32) and img.getbbox()
    frames = [render.alert_frame({"kind": "kickoff", "game": game, "seconds": cd.HYPE_SECONDS}, t / 10, tz)
              for t in range(int(cd.HYPE_SECONDS * 10))]
    assert all(f.size == (192, 32) and f.getbbox() for f in frames)
    assert len({f.tobytes() for f in frames}) > 20                         # it moves

    # next game for followed teams: today's scoreboard first, then the schedule, soonest wins
    later = {**game, "id": "g2", "start": datetime.fromtimestamp(now + 9 * 3600, tzu.utc).isoformat()}
    teams = [("nfl", game["home"]["id"])]
    assert espn.next_countdown(teams, [game], lambda lg, t: later)["id"] == "g1"
    started = {**game, "state": "in"}
    assert espn.next_countdown(teams, [started], lambda lg, t: game) is None     # schedule cache is behind
    assert espn.next_countdown([("nfl", "nope")], [game], lambda lg, t: None) is None

    # the frame loop: countdown screen in the last minutes, kickoff animation once at zero
    cfg = dev_app.load_config(None)
    cfg.update(source="demo", splash=False, state_file=str(tmp_path / "device.json"),
               wifi_state_file=str(tmp_path / "wifi_state"))
    dummy = type("Null", (), {"width": 192, "height": 32, "show": lambda s, i: None,
                              "set_brightness": lambda s, b: None})()
    shown = []
    dev_app.run(cfg, dummy, frames=5, on_frame=shown.append, test_countdown=200)
    tops = {cd.screen(dev_app.test_countdown_game(200), s, tz).crop((32, 0, 160, 8)).tobytes() for s in (199.5, 196.5)}
    assert all(im.crop((32, 0, 160, 8)).tobytes() in tops for im in shown)   # "KICKOFF IN" / "GAME DAY"
    state = dev_app.State()
    state.update(mode="games", games=[g])
    state.test_countdown = dev_app.test_countdown_game(-1)
    nxt = dev_app.build_frame_source(state, {**cfg, "fps": 40}, 192)
    nxt()
    assert [a.get("kind") for a in state.alert_queue] == ["kickoff"]
    nxt()
    assert len(state.alert_queue) == 1                                      # only once per game
    state.alert_queue.clear()
    state.settings = {"countdown": False}
    state.test_countdown = {**dev_app.test_countdown_game(-1), "id": "other"}
    nxt()
    assert not state.alert_queue                                            # switched off in the app


def test_countdown_setting_and_feed(monkeypatch):
    from fastapi.testclient import TestClient
    import app as server
    c = TestClient(server.app)
    dev = c.post("/api/device/register", json={"hardware_id": "pi-cd"}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    code = c.get("/api/device/feed", headers=h).json()["pair_code"]
    c.post("/api/auth/signup", json={"email": "cd@example.com", "password": "goteam1234"})
    d = c.post("/api/me/devices/claim", json={"code": code}).json()
    nxt = {"id": "777", "league": "nfl", "sport": "football", "state": "pre", "status": ["", ""], "time_valid": True,
           "start": "2030-01-01T18:00:00+00:00", "home": {"id": "12", "abbr": "KC"}, "away": {"id": "2", "abbr": "BUF"}}
    monkeypatch.setattr(server, "DEMO", False)
    monkeypatch.setattr(server, "games_for_selection", lambda sel: [])
    monkeypatch.setattr(server, "idle_for", lambda sel, s, g=None: {"next": [], "standings": [], "weather": None, "clock": True})
    monkeypatch.setattr(server.cache, "next_game", lambda lg, t: nxt if t == "12" else None)
    sel = {"leagues": {"nfl": {"mode": "teams", "teams": ["12"]}}, "pinned": []}
    assert c.put(f"/api/me/devices/{d['id']}/selection", json=sel).status_code == 200
    assert c.get("/api/device/feed", headers=h).json()["countdown"]["id"] == "777"
    assert c.get(f"/api/me/devices/{d['id']}/idle").json()["countdown"]["id"] == "777"
    r = c.put(f"/api/me/devices/{d['id']}/settings", json={"countdown": False}).json()
    assert r["settings"]["countdown"] is False
    assert c.get("/api/device/feed", headers=h).json()["countdown"] is None


# --------------------------------------------------------------------------- #
# Golf simulator mode
# --------------------------------------------------------------------------- #
def _golf_shot(**kw):
    return {"n": 1, "at": 1000, "club": "DR", "carry": 264, "total": 287, "speed": 158, "offline": 6,
            "putt": False, "from": 412, **kw}


def test_golf_link_and_feed(monkeypatch):
    from fastapi.testclient import TestClient
    import app as server
    phone, pc, board = (TestClient(server.app) for _ in range(3))
    phone.post("/api/auth/signup", json={"email": "golf@example.com", "password": "goteam1234"})
    dev = board.post("/api/device/register", json={"hardware_id": "pi-golf"}).json()
    h = {"X-Device-Id": dev["device_id"], "X-Device-Secret": dev["device_secret"]}
    code = board.get("/api/device/feed", headers=h).json()["pair_code"]
    did = phone.post("/api/me/devices/claim", json={"code": code}).json()["id"]
    golf = lambda: board.get("/api/device/golf", headers=h).json()["golf"]

    assert pc.get("/api/me/golf").status_code == 401
    assert phone.get("/api/me/golf").json()["linked"] is False
    assert phone.put("/api/me/golf", json={"sim": "gspro"}).status_code == 422
    assert phone.put("/api/me/golf", json={"sim": "infinite_tees"}).json()["sim"] == "infinite_tees"
    link = phone.post("/api/me/golf/code").json()["code"]
    assert pc.post("/api/golf/link", json={"code": "WRONGONE"}).status_code == 404
    t = {"X-Golf-Token": pc.post("/api/golf/link", json={"code": link.lower()}).json()["token"]}
    assert pc.post("/api/golf/link", json={"code": link}).status_code == 404        # one use only
    assert pc.post("/api/golf/state", json={}, headers={"X-Golf-Token": "nope"}).status_code == 401

    # helper running but no simulator yet: scores stay up, and the board checks back sooner
    assert pc.post("/api/golf/state", json={"monitor": True}, headers=t).json() == {"sim": "infinite_tees", "port": 0}
    feed = board.get("/api/device/feed", headers=h).json()
    assert feed["golf"] is None and feed["poll_seconds"] <= 5
    st = {"monitor": True, "sim": True, "club": "DR", "to_pin": 412, "hole_yds": 412, "stroke": 1}
    pc.post("/api/golf/state", json=st, headers=t)
    assert golf()["to_pin"] == 412 and golf()["shot"] is None and golf()["layout"] == "split"
    assert golf()["hole"] == 0 and golf()["hole_result"] is None
    st.update(pin_wait=True, stroke=2, last_shot=_golf_shot(offline=None), hole=1, par=4, hole_result={"id": "x", "diff": -1})
    pc.post("/api/golf/state", json=st, headers=t)
    g = board.get("/api/device/feed", headers=h).json()["golf"]
    assert g["shot"]["total"] == 287 and g["shot"]["from"] == 412 and g["shot"]["age"] < 2 and g["pin_wait"]
    assert (g["hole"], g["par"], g["hole_result"]["diff"]) == (1, 4, -1) and g["hole_result"]["age"] < 2
    assert phone.get("/api/me/golf").json()["helper"]["sim"] is True
    # the board's question is held until something changes, and answered right away then
    import threading
    t0 = time.monotonic()
    assert board.get(f"/api/device/golf?since={g['seq']}&wait=0.3", headers=h).json()["golf"]["seq"] == g["seq"]
    assert time.monotonic() - t0 >= 0.3
    threading.Timer(0.3, lambda: pc.post("/api/golf/state", json={**st, "to_pin": 125}, headers=t)).start()
    t0 = time.monotonic()
    new = board.get(f"/api/device/golf?since={g['seq']}&wait=10", headers=h).json()["golf"]
    assert new["to_pin"] == 125 and new["seq"] > g["seq"] and time.monotonic() - t0 < 2
    assert board.get("/api/device/golf?since=1&wait=10", headers=h).json()["golf"]["to_pin"] == 125
    # the same report again doesn't restart the shot
    pc.post("/api/golf/state", json=st, headers=t)
    assert golf()["shot"]["id"] == g["shot"]["id"] and golf()["shot"]["age"] >= g["shot"]["age"]

    phone.put(f"/api/me/devices/{did}/settings", json={"golf": {"show": True, "layout": "map"}})
    assert golf()["layout"] == "map"
    phone.put(f"/api/me/devices/{did}/settings", json={"golf": {"show": False, "layout": "map"}})
    assert golf() is None
    phone.put(f"/api/me/devices/{did}/settings", json={"golf": {"show": True, "layout": "split"}})
    real = time.time
    monkeypatch.setattr(server.time, "time", lambda: real() + server.GOLF_HELPER_SECONDS + 1)
    assert golf() is None                                                            # helper closed
    pc.post("/api/golf/state", json=st, headers=t)
    assert golf()
    monkeypatch.setattr(server.time, "time", lambda: real() + server.GOLF_IDLE_SECONDS + 60)
    pc.post("/api/golf/state", json=st, headers=t)
    assert golf() is None                                                            # left running, nobody playing
    monkeypatch.undo()
    phone.delete("/api/me/golf/link")
    assert pc.post("/api/golf/state", json=st, headers=t).status_code == 401
    # after a server restart the last shot on record isn't news
    server._golf_live.clear()


def test_golf_download(monkeypatch, tmp_path):
    from pathlib import Path
    from fastapi.testclient import TestClient
    import app as server
    c = TestClient(server.app)
    monkeypatch.setattr(server, "GOLF_HELPER", tmp_path / "g.exe")
    assert c.get("/download/ScoreTimeGolf.exe").status_code == 404
    Path(tmp_path / "g.exe").write_bytes(b"MZ")
    assert c.get("/download/ScoreTimeGolf.exe").content == b"MZ"


GOLF_STATES = [
    {"club": "DR", "to_pin": 412, "hole_yds": 412, "stroke": 1, "pin_wait": False, "shot": None},
    {"club": "I9", "to_pin": 125, "hole_yds": 412, "stroke": 2, "pin_wait": False, "shot": _golf_shot(id="a", age=0)},
    {"club": "I9", "to_pin": 125, "hole_yds": 412, "stroke": 3, "pin_wait": True,
     "shot": _golf_shot(id="b", age=0, club="I9", carry=30.4, total=33.5, offline=-2.4, **{"from": 125})},
    {"club": "PT", "to_pin": 4.7, "hole_yds": 412, "stroke": 3, "pin_wait": False,
     "shot": _golf_shot(id="c", age=0, club="PT", carry=5, total=5, speed=5.2, putt=True, **{"from": 4.7})},
    {"club": "", "to_pin": 0, "hole_yds": 0, "stroke": 0, "pin_wait": False, "shot": None},
    {"club": "I7", "to_pin": 165, "hole_yds": 165, "stroke": 1, "pin_wait": False, "hole": 14, "par": 3,
     "shot": _golf_shot(id="f", age=0, offline=None), "hole_result": {"id": "h", "age": 0, "diff": -1}},
    {"club": "W3", "to_pin": 0, "hole_yds": 0, "stroke": 0, "pin_wait": False,
     "shot": _golf_shot(id="g", age=0, offline=None), "hole_result": {"id": "h", "age": 0, "diff": -3}},
    {"club": "W3", "to_pin": 0, "hole_yds": 0, "stroke": 0, "pin_wait": False,
     "shot": _golf_shot(id="d", age=0, club="W3", offline=0.2, **{"from": 0})},
    {"club": "PT", "to_pin": 0, "hole_yds": 0, "stroke": 0, "pin_wait": False,
     "shot": _golf_shot(id="e", age=0, club="PT", carry=0, total=0, speed=0.4, putt=True, **{"from": 0})},
]


def cases_with_result():
    return [dict(g, layout="split", hole_result={"id": "h", "age": 0, "diff": d})
            for g in GOLF_STATES if g.get("hole_result") for d in (-1, -2, -3)]


def test_golf_screens_match_browser():
    """Every golf screen draws, and the browser draws the same pixels as the board."""
    import base64
    import shutil
    import subprocess
    from scoretime import golf
    cases = [(dict(g, layout=lay), t, now) for g in GOLF_STATES for lay in ("split", "map", "both")
             for t in (None, 0, 0.7, 1.3, 1.55, 1.8, 3.0, 4.5) for now in (3, 11)]
    cases += [(g, None, 3, t) for g in cases_with_result() for t in (0, 0.4, 1.3, 2.6, 3.5)]
    cases = [(*c, None)[:4] for c in cases]
    imgs = [golf.screen(g, t, now, hole_t=ht) for g, t, now, ht in cases]
    assert all(i.size == (192, 32) and i.getbbox() for i in imgs)
    node = shutil.which("node")
    if not node:
        return
    js = os.path.join(ROOT, "server", "static", "led.js")
    code = ("const vm=require('vm'),fs=require('fs');vm.runInThisContext(fs.readFileSync(%s,'utf8'));"
            "const c=JSON.parse(fs.readFileSync(0,'utf8'));vm.runInThisContext('globalThis.G=golfBuf');"
            "console.log(JSON.stringify(c.map(([g,t,n,h])=>Buffer.from(G(g,t,n,h).px).toString('base64'))))" % json.dumps(js))
    out = subprocess.run([node, "-e", code], input=json.dumps(cases), capture_output=True, text=True, check=True).stdout
    for case, img, px in zip(cases, imgs, json.loads(out)):
        assert base64.b64decode(px) == img.tobytes(), case


def test_golf_on_the_board(tmp_path):
    from PIL import ImageChops
    from scoretime import app as dev, golf
    cfg = dev.load_config(None)
    cfg.update(splash=False, state_file=str(tmp_path / "d.json"), wifi_state_file=str(tmp_path / "w"))
    state = dev.State()
    frame = dev.build_frame_source(state, cfg, 192)
    state.set_games(_games("nfl"), settings={"timezone": "UTC"})
    g = dict(GOLF_STATES[1], layout="split")
    same = lambda a, b: ImageChops.difference(a, b).getbbox() is None
    state.set_golf(g)
    assert not same(frame(), golf.screen(g, None, 0))         # the shot animation plays first
    old = dict(g, shot=dict(g["shot"], id="z", age=99))
    state.set_golf(old)
    assert same(frame(), golf.screen(old, None, 0))           # an old shot doesn't replay
    done = dict(old, hole_result={"id": "h", "age": 0, "diff": -1})
    state.set_golf(done)
    assert not same(frame(), golf.screen(done, None, 0))      # birdie animation
    state.set_golf(old)
    state.golf_at -= dev.GOLF_STALE_SECONDS + 1               # lost the server: back to scores
    assert not same(frame(), golf.screen(old, None, 0))
