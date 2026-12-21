"""
Turns normalized games into images for a 192x32 (3 x 64x32) LED wall.

Everything is drawn with the built-in 5x7 font so the same code produces
identical output on real panels, in the terminal simulator, and in PNG/GIF.
"""
from __future__ import annotations

import urllib.parse
from datetime import datetime
from typing import Any

from PIL import Image

from . import anims
from . import countdown as countdown_mod
from .font import HEIGHT as FH, draw_text, text_width

BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
DIM = (110, 110, 110)
LIVE = (255, 200, 0)
FINAL = (170, 170, 170)
UPCOMING = (0, 190, 255)
RED = (255, 40, 40)
DIVIDER = (40, 40, 40)

BOX_W = 27
ROW_H = 15
CARD_GAP = 6


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = (h or "444444").lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def led_safe(rgb: tuple[int, int, int], min_peak: int = 90) -> tuple[int, int, int]:
    """Very dark team colors (navy, black) disappear on LEDs; lift them."""
    peak = max(rgb)
    if peak >= min_peak:
        return rgb
    if peak == 0:
        return (60, 60, 60)
    k = min_peak / peak
    return tuple(min(255, int(c * k)) for c in rgb)  # type: ignore[return-value]


def text_on(rgb: tuple[int, int, int]):
    """Black text on light team colors (gold, sky blue), white otherwise."""
    r, g, b = rgb
    return BLACK if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else WHITE


def _fill(img: Image.Image, x0: int, y0: int, w: int, h: int, color) -> None:
    img.paste(color, (x0, y0, x0 + w, y0 + h))


def _pre_status(game: dict[str, Any], tz) -> tuple[str, str]:
    start = datetime.fromisoformat(game["start"]).astimezone(tz)
    today = datetime.now(tz).date()
    t = start.strftime("%I:%M").lstrip("0")
    if start.date() == today:
        return t, start.strftime("%p")
    return start.strftime("%a").upper(), t + start.strftime("%p")[0]


def _status_lines(game: dict[str, Any], tz) -> tuple[str, str, tuple]:
    if game["state"] == "pre":
        if game["status"][0] == "PPD":
            return "PPD", "", RED
        if game.get("time_valid") is False:       # date known, kickoff time not set yet
            start = datetime.fromisoformat(game["start"]).astimezone(tz)
            return start.strftime("%a").upper(), start.strftime("%b %d").upper().replace(" 0", " "), UPCOMING
        a, b = _pre_status(game, tz)
        return a, b, UPCOMING
    if game["state"] == "post":
        return game["status"][0], game["status"][1], FINAL
    return game["status"][0], game["status"][1], LIVE


def _draw_bases(img: Image.Image, x: int, y: int, sit: dict[str, Any]) -> int:
    """Tiny diamond (3 bases) + outs dots. Returns width used."""
    on = (255, 200, 0)
    off = (70, 70, 70)
    # each base is a 3x3 diamond-ish square
    def base(cx, cy, lit):
        for dx, dy in [(0, -1), (-1, 0), (0, 0), (1, 0), (0, 1)]:
            img.putpixel((cx + dx, cy + dy), on if lit else off)
    base(x + 5, y + 1, sit.get("on2"))
    base(x + 2, y + 4, sit.get("on3"))
    base(x + 8, y + 4, sit.get("on1"))
    for i in range(3):
        c = RED if i < sit.get("outs", 0) else off
        _fill(img, x + 12 + i * 3, y + 5, 2, 2, c)
    return 21


LOGO = 15  # logo square, same height as a team row


def game_card(game: dict[str, Any], tz, logos=None) -> Image.Image:
    """logos: optional callable(url, size) -> Image | None. When given, each team
    row starts with its logo (blank until it has downloaded)."""
    away, home = game["away"], game["home"]
    lw = LOGO + 1 if logos else 0
    s_a, s_h = str(away.get("score") or ""), str(home.get("score") or "")
    show_scores = game["state"] != "pre"
    score_w = max(text_width(s_a, 2), text_width(s_h, 2), 12) if show_scores else 0
    l1, l2, scol = _status_lines(game, tz)
    sit = game.get("situation") or {}
    bases = game["sport"] == "baseball" and game["state"] == "in" and sit
    status_w = max(text_width(l1), text_width(l2), 21 if bases else 0)

    pos_w = 4 if game["sport"] == "football" else 0
    width = lw + BOX_W + pos_w + (3 + score_w if show_scores else 0) + 5 + status_w + 2
    img = Image.new("RGB", (width, 32), BLACK)

    leader = None
    if show_scores and s_a.isdigit() and s_h.isdigit() and s_a != s_h:
        leader = "away" if int(s_a) > int(s_h) else "home"

    for side, team, y in (("away", away, 1), ("home", home, 17)):
        if logos:
            logo = logos(team.get("logo") or "", LOGO)
            if logo is not None:
                img.paste(logo, (0, y))
        color = led_safe(hex_rgb(team["color"]))
        _fill(img, lw, y, BOX_W, ROW_H, color)
        abbr = team["abbr"][:4]
        tw = text_width(abbr)
        draw_text(img, lw + (BOX_W - tw) // 2 + (BOX_W - tw) % 2, y + (ROW_H - FH) // 2, abbr, text_on(color))
        x = lw + BOX_W
        if pos_w:
            if sit.get("possession") and sit["possession"] == team["id"]:
                ball = RED if sit.get("redzone") else (200, 120, 40)
                _fill(img, x + 1, y + 6, 2, 3, ball)
            x += pos_w
        if show_scores:
            score = s_a if side == "away" else s_h
            sc = team_score_color(game, side, leader)
            draw_text(img, x + 3 + score_w - text_width(score, 2), y + 1, score, sc, scale=2)

    sx = width - status_w - 2
    if bases:
        draw_text(img, sx, 4, l1 or "", scol)
        _draw_bases(img, sx, 19, sit)
        # optional count text replaced by outs dots; inning number next to TOP/BOT
        draw_text(img, sx + text_width(l1 or "") + 2, 4, l2, scol)
    else:
        draw_text(img, sx, 5, l1, scol)
        draw_text(img, sx, 21, l2, scol)
    return img


FOCUS_LOGO = 30


def _focus_show(game: dict[str, Any], show: dict | None) -> tuple[str, list, float | None]:
    """What game mode extras to draw, after the board's on/off switches."""
    show = show or {}
    ex = game.get("extras") or {}
    play = (ex.get("last_play") or "") if show.get("play", True) else ""
    stats = (ex.get("stats") or []) if show.get("stats", True) else []
    wp = ex.get("winprob") if show.get("winprob", True) else None
    return play, stats, wp


# --------------------------------------------------------------------------- #
# Live mini field (game mode): football yard line + first-down marker, or the
# baseball diamond with runners, count and outs. Drawn from the same (stream
# delayed) situation the rest of the board shows.
# --------------------------------------------------------------------------- #
FIELD_W = 62           # 6 px end zones + 50 px of field (2 yards a pixel)
FIELD_H = 7
TURF = ((0, 62, 0), (0, 80, 0))          # alternating 10-yard stripes
YARD_LINE = (70, 120, 70)
SCRIMMAGE = (0, 130, 255)
FIRST_DOWN = (255, 210, 0)
BALL = (200, 120, 40)
DIRT = (120, 75, 30)
INFIELD = (0, 55, 0)
BASE_OFF = (90, 90, 90)
BASE_ON = (255, 200, 0)


def field_kind(game: dict[str, Any], show: dict | None = None) -> str | None:
    """"football" / "baseball" when game mode should draw the mini field."""
    if (show or {}).get("field", True) is False or game.get("state") != "in":
        return None
    sit = game.get("situation") or {}
    if game.get("sport") == "football" and isinstance(sit.get("ball"), int) \
            and sit.get("possession") in (game["away"]["id"], game["home"]["id"]):
        return "football"
    if game.get("sport") == "baseball" and "outs" in sit:
        return "baseball"
    return None


def _dim(rgb: tuple[int, int, int], peak: int = 120) -> tuple[int, int, int]:
    c = led_safe(rgb)
    p = max(c) or 1
    return tuple(min(255, v * peak // p) for v in c)


def _yard_x(x0: int, yards_from_away_goal: float) -> int:
    """Pixel column for a spot, counted from the away goal line (left)."""
    return x0 + 6 + max(0, min(49, int(yards_from_away_goal * 49 / 100 + 0.5)))  # round half up, like JS


def draw_football_field(img: Image.Image, x0: int, y0: int, game: dict[str, Any]) -> None:
    """Away end zone on the left (under the away logo), home on the right."""
    sit = game["situation"]
    _fill(img, x0, y0, 6, FIELD_H, _dim(hex_rgb(game["away"]["color"])))
    _fill(img, x0 + 56, y0, 6, FIELD_H, _dim(hex_rgb(game["home"]["color"])))
    for i in range(10):                                   # 10-yard stripes
        a, b = _yard_x(x0, i * 10), _yard_x(x0, (i + 1) * 10)
        _fill(img, a, y0, b - a + (i == 9), FIELD_H, TURF[i % 2])
    for yd in range(10, 100, 10):
        _fill(img, _yard_x(x0, yd), y0, 1, FIELD_H, YARD_LINE if yd != 50 else (120, 170, 120))
    pos = 100 - int(sit["ball"])                          # ball spot from the left goal line
    home_ball = sit["possession"] == game["home"]["id"]   # home drives left, away drives right
    togo = int(sit.get("togo") or 0)
    if sit.get("down_n") and togo and not sit.get("goal"):
        line = pos - togo if home_ball else pos + togo
        if 0 < line < 100:
            _fill(img, _yard_x(x0, line), y0, 1, FIELD_H, FIRST_DOWN)
    bx, by = _yard_x(x0, pos), y0 + FIELD_H // 2
    _fill(img, bx, y0, 1, FIELD_H, SCRIMMAGE)
    ball = RED if sit.get("redzone") else BALL
    _fill(img, bx - 1, by, 3, 1, ball)
    img.putpixel((bx, by - 1), ball)
    img.putpixel((bx, by + 1), ball)
    # which way they're going: a white tip on the front of the ball
    img.putpixel((bx - 2 if home_ball else bx + 2, by), WHITE)


DIAMOND_W = 15


def draw_diamond(img: Image.Image, cx: int, y0: int, sit: dict[str, Any]) -> None:
    """Infield 15 px wide, 2nd base at y0+1 and home plate at y0+13."""
    top, mid, bot = y0 + 1, y0 + 7, y0 + 13
    for dy in range(-5, 6):                               # infield grass inside the paths
        half = 5 - abs(dy)
        _fill(img, cx - half, mid + dy, 2 * half + 1, 1, INFIELD)
    for i in range(7):                                    # base paths
        for x, y in ((cx + i, bot - i), (cx + 6 - i, mid - i), (cx - i, top + i), (cx - 6 + i, mid + i)):
            img.putpixel((x, y), DIRT)
    img.putpixel((cx, mid), DIRT)                         # mound

    def base(x, y, lit):
        c = BASE_ON if lit else BASE_OFF
        for dx, dy in ((0, -1), (-1, 0), (0, 0), (1, 0), (0, 1)):
            img.putpixel((x + dx, y + dy), c)
    base(cx, top, sit.get("on2"))
    base(cx - 6, mid, sit.get("on3"))
    base(cx + 6, mid, sit.get("on1"))
    _fill(img, cx - 1, bot - 1, 3, 1, WHITE)              # home plate
    img.putpixel((cx, bot), WHITE)


def draw_baseball_field(img: Image.Image, cx: int, y0: int, sit: dict[str, Any]) -> None:
    """Count on the left, diamond in the middle, outs on the right."""
    count = f"{sit.get('balls', 0)}-{sit.get('strikes', 0)}"
    dx = cx - DIAMOND_W // 2
    draw_diamond(img, cx, y0, sit)
    draw_text(img, dx - 5 - text_width(count), y0 + 4, count, UPCOMING)
    outs = int(sit.get("outs") or 0)
    for i in range(3):
        _fill(img, dx + DIAMOND_W + 4 + i * 4, y0 + 6, 3, 3, RED if i < outs else (70, 70, 70))


def _situation_lines(game: dict[str, Any]) -> tuple[str, str]:
    sit = game.get("situation") or {}
    if game["state"] != "in" or not sit:
        return "", ""
    if game["sport"] == "football":
        return (sit.get("down") or "").upper(), (sit.get("spot") or "").upper()
    if game["sport"] == "baseball":
        outs = int(sit.get("outs") or 0)
        return f"{sit.get('balls', 0)}-{sit.get('strikes', 0)}", f"{outs} OUT" + ("" if outs == 1 else "S")
    return "", ""


def focus_base(game: dict[str, Any], tz, logos=None, width: int = 192, show: dict | None = None) -> Image.Image:
    """Game mode, the still part: big logos at both ends, big scores, status, a bar
    under the team you're following. With extras on, the bottom row is left free
    for focus_ticker() and a win-probability bar sits on the last row."""
    img = Image.new("RGB", (width, 32), BLACK)
    away, home = game["away"], game["home"]
    play, stats, wp = _focus_show(game, show)
    compact = bool(play or stats)
    show_scores = game["state"] != "pre"
    s_a, s_h = str(away.get("score") or ""), str(home.get("score") or "")
    leader = None
    if show_scores and s_a.isdigit() and s_h.isdigit() and s_a != s_h:
        leader = "away" if int(s_a) > int(s_h) else "home"
    L = FOCUS_LOGO
    for side, team, x in (("away", away, 1), ("home", home, width - L - 1)):
        logo = logos(team.get("logo") or "", L) if logos else None
        color = led_safe(hex_rgb(team["color"]))
        if logo is not None:
            img.paste(logo, (x, 0))
        else:
            _fill(img, x, 0, L, L, color)
            ab = team["abbr"][:4]
            draw_text(img, x + (L - text_width(ab)) // 2, (L - FH) // 2, ab, text_on(color))
        if game.get("focus_team") and game["focus_team"] == team["id"]:
            _fill(img, x + 3, 31, L - 6, 1, led_safe(hex_rgb(team["color"]), 160))
    left, right = L + 4, width - L - 4            # inner area
    cx = width // 2
    l1, l2, scol = _status_lines(game, tz)
    draw_text(img, left, 0, away["abbr"][:4], WHITE)
    draw_text(img, right - text_width(home["abbr"][:4]), 0, home["abbr"][:4], WHITE)
    sy = 8 if compact else 12                      # score row
    if show_scores:
        draw_text(img, left, sy, s_a, team_score_color(game, "away", leader), scale=2)
        draw_text(img, right - text_width(s_h, 2), sy, s_h, team_score_color(game, "home", leader), scale=2)
    sit = game.get("situation") or {}
    if game["sport"] == "football" and sit.get("possession") in (away["id"], home["id"]):
        ball = RED if sit.get("redzone") else (200, 120, 40)
        if sit["possession"] == away["id"]:
            _fill(img, left + text_width(s_a, 2) + 2, sy + 5, 2, 3, ball)
        else:
            _fill(img, right - text_width(s_h, 2) - 4, sy + 5, 2, 3, ball)
    field = field_kind(game, show)
    if field:
        status = " ".join(x for x in (l1, l2) if x)
        draw_text(img, cx - text_width(status) // 2, 0, status, scol)
        fy = 8 if compact else 11                  # leave the bottom row to the ticker
        if field == "football":
            draw_football_field(img, cx - FIELD_W // 2, fy, game)
            down = (sit.get("down") or "").upper()
            draw_text(img, cx - text_width(down) // 2, fy + 8, down, UPCOMING)
        else:
            draw_baseball_field(img, cx, fy, sit)
    elif compact:
        status = " ".join(x for x in (l1, l2) if x)
        draw_text(img, cx - text_width(status) // 2, 0, status, scol)
        s1, s2 = _situation_lines(game)
        draw_text(img, cx - text_width(s1) // 2, 8, s1, UPCOMING)
        draw_text(img, cx - text_width(s2) // 2, 15, s2, UPCOMING)
    else:
        draw_text(img, cx - text_width(l1) // 2, 9, l1, scol)
        draw_text(img, cx - text_width(l2) // 2, 19, l2, scol)
    if wp is not None:                             # win probability: away share | home share
        bw = right - left
        hw = max(0, min(bw, round(bw * float(wp))))
        _fill(img, left, 31, bw - hw, 1, led_safe(hex_rgb(away["color"]), 160))
        _fill(img, left + bw - hw, 31, hw, 1, led_safe(hex_rgb(home["color"]), 160))
    return img


TICKER_PX_PER_S = 40     # last-play scroll speed
STAT_SECONDS = 3.0       # each team-stat row stays this long


def _ticker_items(game: dict[str, Any], show: dict | None, inner_w: int) -> list[tuple[str, Any, float]]:
    play, stats, _ = _focus_show(game, show)
    items: list[tuple[str, Any, float]] = []
    if play:
        items.append(("play", play.upper(), (text_width(play.upper()) + inner_w) / TICKER_PX_PER_S))
    for row in stats:
        items.append(("stat", row, STAT_SECONDS))
    return items


def focus_ticker(game: dict[str, Any], t: float, show: dict | None = None, width: int = 192) -> Image.Image | None:
    """Bottom row of game mode at time t: the last play scrolling by, then team
    stats one row at a time (away value | label | home value). None if off."""
    L = FOCUS_LOGO
    inner_w = width - 2 * (L + 4)
    items = _ticker_items(game, show, inner_w)
    if not items:
        return None
    total = sum(d for *_, d in items)
    pos = t % total
    row = Image.new("RGB", (inner_w, FH), BLACK)
    for kind, val, d in items:
        if pos < d:
            if kind == "play":
                draw_text(row, inner_w - int(pos * TICKER_PX_PER_S), 0, val, WHITE)
            else:
                label, a, h = val
                draw_text(row, 0, 0, str(a), WHITE)
                draw_text(row, inner_w - text_width(str(h)), 0, str(h), WHITE)
                draw_text(row, (inner_w - text_width(label)) // 2, 0, label, LIVE)
            break
        pos -= d
    return row


def focus_screen(game: dict[str, Any], tz, logos=None, width: int = 192, t: float = 0.0,
                 show: dict | None = None) -> Image.Image:
    img = focus_base(game, tz, logos, width, show)
    row = focus_ticker(game, t, show, width)
    if row is not None:
        img.paste(row, (FOCUS_LOGO + 4, 23))
    return img


# --------------------------------------------------------------------------- #
# Between games: next game countdown, standings, clock + weather
# --------------------------------------------------------------------------- #
def countdown(start_iso: str, now: datetime | None = None) -> str:
    start = datetime.fromisoformat(start_iso)
    now = now or datetime.now(start.tzinfo)
    mins = int((start - now).total_seconds() // 60)
    if mins <= 0:
        return "STARTING"
    if mins < 60:
        return f"IN {mins} MIN"
    if mins < 24 * 60:
        h = mins // 60
        return f"IN {h} HR" + ("" if h == 1 else "S")
    d = round(mins / 1440)
    return f"IN {d} DAY" + ("" if d == 1 else "S")


def next_card(game: dict[str, Any], tz, logos=None) -> Image.Image:
    """'NEXT GAME / IN 2 DAYS' label, then the usual pre-game card."""
    label, when = "NEXT GAME", countdown(game["start"])
    lw = max(text_width(label), text_width(when)) + 6
    card = game_card(game, tz, logos)
    img = Image.new("RGB", (lw + card.width, 32), BLACK)
    draw_text(img, 0, 6, label, DIM)
    draw_text(img, 0, 19, when, LIVE)
    img.paste(card, (lw, 0))
    return img


def standings_card(group: dict[str, Any], logos=None) -> Image.Image:
    """Division / table header, then each team: logo, abbr, record, games back or points."""
    entries = []
    for t in group["teams"]:
        w = max(text_width(t["abbr"]), text_width(t["record"]), text_width(t.get("extra", "")))
        entries.append((t, (LOGO + 2 if logos else 0) + w))
    title = f"{group.get('league_label', '')} {group['name']}".strip()
    width = max(text_width(title), sum(w for _, w in entries) + 8 * (len(entries) - 1))
    img = Image.new("RGB", (width, 32), BLACK)
    draw_text(img, 0, 0, title, UPCOMING)
    x = 0
    for t, w in entries:
        tx = x
        if logos:
            logo = logos(t.get("logo") or "", LOGO)
            if logo is not None:
                img.paste(logo, (x, 9))
            tx += LOGO + 2
        mine = t["id"] == group.get("team_id")
        draw_text(img, tx, 9, t["abbr"], LIVE if mine else WHITE)
        draw_text(img, tx, 17, t["record"], WHITE if mine else DIM)
        draw_text(img, tx, 25, t.get("extra", ""), DIM)
        x += w + 8
    return img


# Playoffs: the playoff picture race (seeds, cut line) or the bracket
IN_C = (0, 220, 90)
PLAYIN_C = (255, 140, 0)
OUT_C = (200, 60, 60)


def _dashed(img: Image.Image, x: int, color, y0: int = 8, y1: int = 32) -> None:
    for y in range(y0, y1, 2):
        _fill(img, x, y, 1, 1, color)


def race_card(p: dict[str, Any], logos=None) -> Image.Image:
    """'NFL AFC PLAYOFF RACE': each seed with record and how far ahead of the cut (or
    behind it). A red dashed line marks the cut, orange the end of the play-in."""
    ents = []
    for t in p["teams"]:
        top = f"{t['seed']} {t['abbr']}"
        w = max(text_width(top), text_width(t["record"]), text_width(t.get("note", "")))
        ents.append((t, (LOGO + 2 if logos else 0) + w))
    title = f"{p.get('league_label', '')} {p['name']} PLAYOFF RACE".strip()
    gap = 9
    dots = text_width("...") + gap
    width = max(text_width(title), sum(w for _, w in ents) + gap * (len(ents) - 1)
                + sum(dots for t, _ in ents if t.get("gap")))
    img = Image.new("RGB", (width, 32), BLACK)
    draw_text(img, 0, 0, title, UPCOMING)
    x = 0
    for i, (t, w) in enumerate(ents):
        if t.get("gap"):
            draw_text(img, x, 17, "...", DIM)
            x += dots
        tx = x
        if logos:
            logo = logos(t.get("logo") or "", LOGO)
            if logo is not None:
                img.paste(logo, (x, 9))
            tx += LOGO + 2
        mine = t["id"] == p.get("team_id")
        zc = IN_C if t["zone"] == "in" else PLAYIN_C if t["zone"] == "playin" else DIM
        nx = draw_text(img, tx, 9, str(t["seed"]), zc)
        draw_text(img, nx + 5, 9, t["abbr"], LIVE if mine else WHITE)
        draw_text(img, tx, 17, t["record"], WHITE if mine else DIM)
        note = t.get("note", "")
        nc = IN_C if note == "IN" or note.startswith("+") else OUT_C if note == "OUT" or note.startswith("-") else DIM
        draw_text(img, tx, 25, note, nc)
        x += w
        nxt = ents[i + 1][0] if i + 1 < len(ents) else None
        if nxt and not nxt.get("gap"):
            if t["seed"] == p["cut"]:
                _dashed(img, x + gap // 2, OUT_C)
            elif p.get("playin") and t["seed"] == p["playin"]:
                _dashed(img, x + gap // 2, PLAYIN_C)
        x += gap
    return img


def _matchup_text(m: dict[str, Any], team_id: str | None, tz=None) -> list[tuple[str, tuple]]:
    """'BUF 27  JAX 24' as colored pieces: winner white, loser dim, your team yellow."""
    a, b = m["teams"]
    out: list[tuple[str, tuple]] = []
    for i, t in enumerate((a, b)):
        lost = m["state"] == "post" and not t["won"]
        c = LIVE if t["id"] == team_id else DIM if lost else WHITE
        out.append((t["abbr"], c))
        if m["state"] != "pre" or m.get("series"):
            out.append((" " + str(t["score"]), LIVE if m["state"] == "in" and not m.get("series") else c))
        if i == 0:
            out.append(("  " if m["state"] != "pre" else " - ", DIM))
    if m["state"] == "pre" and not m.get("series") and m.get("start"):
        when = datetime.fromisoformat(m["start"].replace("Z", "+00:00"))
        when = when.astimezone(tz) if tz else when
        out.append((f" {when.month}/{when.day}", UPCOMING))
    return out


def bracket_card(p: dict[str, Any], tz=None) -> Image.Image:
    """Rounds left to right, like a bracket: each round's name over its games (three
    per column), a '>' between rounds."""
    team = p.get("team_id")
    cols: list[tuple[str, list[list]]] = []
    for r in p["rounds"]:
        ms = [_matchup_text(m, team, tz) for m in r["matchups"]]
        cols.append((r["name"], [ms[i:i + 3] for i in range(0, len(ms), 3)]))
    label = p.get("league_label", "")
    gap, arrow = 6, text_width(">") + 12
    widths = []
    for i, (name, chunks) in enumerate(cols):
        title = f"{label} {name}".strip() if i == 0 else name
        cw = [max(text_width("".join(s for s, _ in pieces)) for pieces in ch) for ch in chunks]
        widths.append((title, cw, max(text_width(title), sum(cw) + gap * (len(cw) - 1))))
    width = sum(w for _, _, w in widths) + arrow * (len(cols) - 1)
    img = Image.new("RGB", (max(1, width), 32), BLACK)
    x = 0
    for i, ((name, chunks), (title, cw, w)) in enumerate(zip(cols, widths)):
        draw_text(img, x, 0, title, UPCOMING)
        cx = x
        for ch, wch in zip(chunks, cw):
            for row, pieces in enumerate(ch):
                px = cx
                for s, c in pieces:
                    px = draw_text(img, px, 9 + 8 * row, s, c) + 1
            cx += wch + gap
        x += w
        if i < len(cols) - 1:
            draw_text(img, x + 6, 17, ">", DIM)
            x += arrow
    return img


def playoff_card(p: dict[str, Any], tz=None, logos=None) -> Image.Image:
    return bracket_card(p, tz) if p.get("kind") == "bracket" else race_card(p, logos)


def _temp_color(t: float, units: str) -> tuple[int, int, int]:
    f = t * 9 / 5 + 32 if units == "C" else t
    if f < 32:
        return (120, 180, 255)
    if f < 60:
        return (120, 230, 200)
    if f < 80:
        return (255, 200, 0)
    return (255, 120, 40)


def weather_card(w: dict[str, Any] | None, tz) -> Image.Image:
    """Big clock with the date, plus temperature, conditions and today's high/low."""
    now = datetime.now(tz)
    hm, ampm = now.strftime("%I:%M").lstrip("0"), now.strftime("%p")
    date = now.strftime("%a %b %d").upper().replace(" 0", " ")
    cw = max(text_width(hm, 2) + 2 + text_width(ampm), text_width(date))
    parts = []
    if w:
        temp = f"{w['temp']}°"
        hilo = f"H {w['hi']}  L {w['lo']}"
        ww = max(text_width(temp, 2), text_width(w.get("words", "")), text_width(hilo))
        parts = [temp, hilo, ww]
    width = cw + (12 + parts[2] if parts else 0)
    img = Image.new("RGB", (width, 32), BLACK)
    draw_text(img, 0, 2, hm, WHITE, scale=2)
    draw_text(img, text_width(hm, 2) + 2, 2, ampm, DIM)
    draw_text(img, 0, 22, date, DIM)
    if parts:
        x = cw + 12
        draw_text(img, x, 2, parts[0], _temp_color(w["temp"], w.get("units", "F")), scale=2)
        draw_text(img, x + text_width(parts[0], 2) + 4, 2, w.get("units", "F"), DIM)
        draw_text(img, x, 18, w.get("words", ""), UPCOMING)
        draw_text(img, x, 25, parts[1], DIM)
    return img


def has_idle(idle: dict[str, Any] | None) -> bool:
    return bool(idle and (idle.get("next") or idle.get("standings") or idle.get("playoffs")
                          or idle.get("weather") is not None or idle.get("clock")))


def idle_cards(idle: dict[str, Any] | None, tz, logos=None) -> list[Image.Image]:
    if not idle:
        return []
    cards = [next_card(g, tz, logos) for g in idle.get("next") or []]
    cards += [standings_card(g, logos) for g in idle.get("standings") or []]
    cards += [playoff_card(p, tz, logos) for p in idle.get("playoffs") or []]
    if idle.get("weather") is not None or idle.get("clock"):
        cards.append(weather_card(idle.get("weather"), tz))
    return cards


def team_score_color(game, side, leader):
    if game["state"] == "post":
        return WHITE if leader in (None, side) else DIM
    return WHITE


def league_card(label: str, color_hex: str) -> Image.Image:
    w = text_width(label, 2) + 10
    img = Image.new("RGB", (w, 32), BLACK)
    _fill(img, 0, 4, w, 24, led_safe(hex_rgb(color_hex), 120))
    draw_text(img, 5, 9, label, WHITE, scale=2)
    return img


def player_card(p: dict[str, Any], logos=None) -> Image.Image:
    """Favorite player: team color bar and logo, name and position, stat line, and which game."""
    team = p.get("team") or {}
    color = led_safe(hex_rgb(team.get("color") or "444444"), 120)
    logo = logos(team.get("logo") or "", LOGO) if logos else None
    tx = 4 + (LOGO + 3 if logo is not None else 1)
    head = (p.get("name") or "").upper()
    pos = (p.get("pos") or "").upper()
    line, when = p.get("line") or "", p.get("when") or ""
    w = tx + max(text_width(head) + (text_width(pos) + 4 if pos else 0), text_width(line), text_width(when)) + 2
    img = Image.new("RGB", (w, 32), BLACK)
    _fill(img, 0, 2, 2, 28, color)
    if logo is not None:
        img.paste(logo, (4, 8))
    x = draw_text(img, tx, 1, head, WHITE)
    if pos:
        draw_text(img, x + 4, 1, pos, DIM)
    draw_text(img, tx, 12, line, LIVE if p.get("live") else WHITE)
    draw_text(img, tx, 23, when, RED if p.get("live") else DIM)
    return img


UP_GREEN = (40, 220, 90)


def ticker_card(quotes: list[dict[str, Any]]) -> Image.Image:
    """Market ticker: each symbol with its price and today's change, green up / red down."""
    blocks = []
    for q in quotes:
        pct = float(q.get("change_pct") or 0)
        chg = ("\u25b2" if pct >= 0 else "\u25bc") + f"{abs(pct):.2f}%"
        blocks.append((q, chg, max(text_width(q.get("label", "")), text_width(q.get("price_text", "")), text_width(chg))))
    width = sum(w for *_, w in blocks) + 10 * max(0, len(blocks) - 1)
    img = Image.new("RGB", (max(1, width), 32), BLACK)
    x = 0
    for q, chg, w in blocks:
        up = float(q.get("change_pct") or 0) >= 0
        draw_text(img, x, 2, q.get("label", ""), UPCOMING)
        draw_text(img, x, 12, q.get("price_text", ""), WHITE)
        draw_text(img, x, 22, chg, UP_GREEN if up else RED)
        x += w + 10
    return img


FANTASY_GREEN = (40, 220, 90)


def fantasy_card(f: dict[str, Any]) -> Image.Image:
    """Sleeper league: 'WK 15 LEAGUE NAME' across the top, then each matchup as two rows,
    yours first with your team in gold. Points turn green for whoever is ahead."""
    title = f"FANTASY WK {f.get('week', '')}  {f.get('league', '')}".strip()
    blocks = []
    for pair in f.get("pairs") or []:
        pts = [f"{t['points']:.2f}" for t in pair]
        nw = max(text_width(t["name"]) for t in pair)
        pw = max(text_width(p) for p in pts)
        blocks.append((pair, pts, nw, pw))
    width = max(text_width(title), sum(nw + pw + 6 for _, _, nw, pw in blocks) + 12 * max(0, len(blocks) - 1))
    img = Image.new("RGB", (max(1, width), 32), BLACK)
    draw_text(img, 0, 1, title, UPCOMING)
    x = 0
    for pair, pts, nw, pw in blocks:
        a, b = (float(t["points"]) for t in pair)
        for i, (t, p, y) in enumerate(zip(pair, pts, (12, 23))):
            mine_pts, other = (a, b) if i == 0 else (b, a)
            draw_text(img, x, y, t["name"], LIVE if t.get("me") else WHITE)
            col = FANTASY_GREEN if mine_pts > other else (RED if mine_pts < other else DIM)
            draw_text(img, x + nw + 6 + pw - text_width(p), y, p, col)
        x += nw + pw + 6 + 12
    return img


def message_card(msg: dict[str, Any]) -> Image.Image:
    """A saved custom message, as a big colored card in the scroll."""
    color = led_safe(hex_rgb(msg.get("color") or "FFFFFF"), 120)
    text = msg.get("text") or ""
    img = Image.new("RGB", (text_width(text, 2) + 4, 32), BLACK)
    draw_text(img, 2, 9, text, color, scale=2)
    return img


ANNOUNCE_PX_PER_S = 60
ANNOUNCE_PASSES = 2


def announce_seconds(text: str, width: int = 192) -> float:
    """How long a "show now" message holds the board: it scrolls across twice."""
    return ANNOUNCE_PASSES * (width + text_width(text, 2)) / ANNOUNCE_PX_PER_S


def announce_frame(msg: dict[str, Any], t: float, width: int = 192) -> Image.Image:
    """A "show now" message: colored rails top and bottom, big text scrolling through."""
    color = led_safe(hex_rgb(msg.get("color") or "FFFFFF"), 120)
    text = msg.get("text") or ""
    img = Image.new("RGB", (width, 32), BLACK)
    on = t < 1.2 and int(t / 0.3) % 2 == 0          # quick flash of the rails to catch the eye
    _fill(img, 0, 0, width, 3, color if t >= 1.2 or on else BLACK)
    _fill(img, 0, 29, width, 3, color if t >= 1.2 or on else BLACK)
    span = width + text_width(text, 2)
    x = width - int(t * ANNOUNCE_PX_PER_S) % span
    draw_text(img, x, 9, text, color, scale=2)
    return img


def build_strip(games: list[dict[str, Any]], tz, league_colors: dict[str, str], logos=None,
                idle: dict[str, Any] | None = None, messages: list[dict[str, Any]] | None = None,
                players: list[dict[str, Any]] | None = None, ticker: list[dict[str, Any]] | None = None,
                fantasy: dict[str, Any] | None = None) -> Image.Image:
    """Concatenate cards (with league headers) into one wide image. Saved custom
    messages go first; `idle` adds the between-games cards (next games,
    standings, clock + weather) at the end."""
    parts: list[Image.Image] = [message_card(m) for m in messages or [] if m.get("repeat") and m.get("text")]
    last_league = None
    for g in games:
        if g["league"] != last_league:
            parts.append(league_card(g["league_label"], league_colors.get(g["league"], "444444")))
            last_league = g["league"]
        parts.append(game_card(g, tz, logos))
    parts += [player_card(p, logos) for p in players or []]
    if fantasy and fantasy.get("pairs"):
        parts.append(fantasy_card(fantasy))
    if ticker:
        parts.append(ticker_card(ticker))
    parts += idle_cards(idle, tz, logos)
    if not parts:
        return Image.new("RGB", (1, 32), BLACK)
    total = sum(p.width for p in parts) + CARD_GAP * 2 * len(parts)
    strip = Image.new("RGB", (total, 32), BLACK)
    x = 0
    for p in parts:
        strip.paste(p, (x, 0))
        x += p.width + CARD_GAP
        _fill(strip, x, 4, 1, 24, DIVIDER)
        x += CARD_GAP
    return strip


def message_screen(line1: str, line2: str = "", big: str | None = None, color=UPCOMING,
                   width: int = 192) -> Image.Image:
    """Static screen. If `big` is given it is drawn 2x under a small header."""
    img = Image.new("RGB", (width, 32), BLACK)
    if big:
        draw_text(img, (width - text_width(line1)) // 2, 0, line1, color)
        draw_text(img, (width - text_width(big, 2)) // 2, 11, big, WHITE, scale=2)
        return img
    draw_text(img, max(0, (width - text_width(line1)) // 2), 6, line1, color)
    if line2:
        draw_text(img, max(0, (width - text_width(line2)) // 2), 19, line2, WHITE)
    return img


COLOR_TEST = [("RED", (255, 0, 0)), ("ORG", (255, 120, 0)), ("YEL", (255, 220, 0)),
              ("GRN", (0, 255, 0)), ("BLU", (0, 0, 255)), ("WHT", (255, 255, 255))]


def color_test_screen(width: int = 192) -> Image.Image:
    """Six labeled color blocks; each word should match its block's color."""
    img = Image.new("RGB", (width, 32), BLACK)
    w = width // len(COLOR_TEST)
    for i, (name, rgb) in enumerate(COLOR_TEST):
        x = i * w
        _fill(img, x + 1, 0, w - 2, 18, rgb)
        draw_text(img, x + max(0, (w - text_width(name)) // 2), 22, name, rgb)
    return img


def flicker_test_screen(t: float, label: str = "", width: int = 192) -> Image.Image:
    """Dim shades flicker first, so: fading bars of gray, red, green and blue, plus a
    block sliding across, which shows uneven motion or tearing."""
    img = Image.new("RGB", (width, 32), BLACK)
    head = "DISPLAY TEST" + (f" - {label}" if label else "")
    draw_text(img, 2, 1, head, WHITE)
    rows = [(1, 1, 1), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
    for r, (cr, cg, cb) in enumerate(rows):
        y = 9 + r * 4
        for x in range(width):
            v = int(4 + (x / (width - 1)) ** 2 * 251)       # more steps at the dim end
            _fill(img, x, y, 1, 3, (v * cr, v * cg, v * cb))
    span = width - 8
    x = int((t * 48) % (2 * span))
    x = x if x < span else 2 * span - x
    _fill(img, x, 26, 8, 6, WHITE)
    return img


def text_strip(line1: str, line2: str = "", color=UPCOMING) -> Image.Image:
    """Wide two-line strip for scrolling long messages (Wi-Fi setup etc.)."""
    w = max(text_width(line1), text_width(line2)) + 4
    img = Image.new("RGB", (w, 32), BLACK)
    draw_text(img, 2, 6, line1, color)
    draw_text(img, 2, 19, line2, WHITE)
    return img


def clock_screen(tz, note: str = "NO LIVE GAMES", width: int = 192) -> Image.Image:
    now = datetime.now(tz)
    t = now.strftime("%I:%M").lstrip("0")
    img = Image.new("RGB", (width, 32), BLACK)
    draw_text(img, 4, 9, t, WHITE, scale=2)
    draw_text(img, 4 + text_width(t, 2) + 4, 9, now.strftime("%p"), DIM)
    draw_text(img, width - text_width(note) - 4, 5, note, DIM)
    d = now.strftime("%a %b %d").upper()
    draw_text(img, width - text_width(d) - 4, 19, d, UPCOMING)
    return img


def qr_matrix(data: str) -> list[list[bool]] | None:
    """QR modules for `data`, or None if the qrcode package is missing / too big for 32 rows."""
    try:
        import qrcode
    except ImportError:
        return None
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, border=0, box_size=1)
    q.add_data(data)
    q.make(fit=True)
    m = q.get_matrix()
    return m if len(m) + 2 <= 32 else None


def pair_screen(link_url: str, code: str, width: int = 192) -> Image.Image:
    """Pairing code, big, with the website to enter it at (no QR: phones
    couldn't scan one this small reliably)."""
    host = urllib.parse.urlparse(link_url).netloc.upper() if link_url else ""
    header = f"ADD AT {host}" if host and text_width(f"ADD AT {host}") <= width else (host or "ENTER THIS CODE IN THE APP")
    return message_screen(header, big=code, width=width)


def alert_frame(alert: dict[str, Any], t: float, tz, width: int = 192, logos=None) -> Image.Image:
    """Score alert animation, t = seconds since it started (see alerts.ALERT_SECONDS).
    Custom "show now" messages (kind "msg") and the game day kickoff animation (kind
    "kickoff") ride the same queue."""
    if alert.get("kind") == "msg":
        return announce_frame(alert, t, width)
    if alert.get("kind") == "kickoff":
        return countdown_mod.kickoff(alert["game"], t, logos, width)
    team, game, label = alert["team"], alert["game"], alert["label"]
    anim = anims.ANIMATIONS.get(alert.get("anim") or "")
    if anim:                                      # pixel animation, then hold the game card
        draw, length = anim
        if t < length:
            extra = {}
            if alert["anim"] in anims.TAKES_POINTS:
                extra["points"] = alert.get("points")
            if alert["anim"] == "run_scores":
                extra["label"] = label
            return draw(team, game, alert.get("side", "home"), t, width, **extra)
        img = Image.new("RGB", (width, 32), BLACK)
        card = game_card(game, tz)
        img.paste(card, (max(0, (width - card.width) // 2), 0))
        return img
    color = led_safe(hex_rgb(team["color"]), 120)
    fg = text_on(color)
    img = Image.new("RGB", (width, 32), BLACK)
    if t < 1.8:                                   # 1) flash the team color
        on = int(t / 0.3) % 2 == 0
        if on:
            _fill(img, 0, 0, width, 32, color)
        lw = text_width(label, 2)
        draw_text(img, (width - lw) // 2, 9, label, fg if on else color, scale=2)
        return img
    if t < 6.0:                                   # 2) banner: team block + label + new score
        bw = 46
        _fill(img, 0, 0, bw, 32, color)
        abbr = team["abbr"][:4]
        sc = 2 if text_width(abbr, 2) <= bw - 4 else 1
        draw_text(img, (bw - text_width(abbr, sc)) // 2, (32 - 7 * sc) // 2, abbr, fg, scale=sc)
        x = bw + 6
        sc = 2 if text_width(label, 2) <= width - x - 2 else 1
        draw_text(img, x, 3 if sc == 2 else 6, label, WHITE, scale=sc)
        a, h = game["away"], game["home"]
        line = f"{a['abbr']} {a.get('score', '')}  {h['abbr']} {h.get('score', '')}"
        draw_text(img, x, 22, line, LIVE)
        return img
    card = game_card(game, tz)                    # 3) hold the game on screen
    img.paste(card, (max(0, (width - card.width) // 2), 0))
    return img
