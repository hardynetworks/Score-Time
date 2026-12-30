"""Golf simulator mode: yards to the pin and how far you hit it (192x32).

The numbers come from the helper on the sim PC (golf-helper/) through the server. After each
shot the ball flies across the board while the yards count up, then the distance shows big,
then the main screen comes back. server/static/led.js draws the same screens in the browser.
"""
from __future__ import annotations

import math
from typing import Any

from PIL import Image

from .font import draw_text, text_width

H = 32
WHITE = (255, 255, 255)
GREY = (120, 120, 120)
YELLOW = (255, 210, 0)
RED = (235, 30, 30)
PIN = (60, 230, 90)
CYAN = (70, 200, 255)
TURF, TURF2, GREEN = (0, 85, 28), (0, 110, 36), (40, 190, 70)
LINE = (45, 45, 45)

FLIGHT_SECONDS = 2.8          # ball in the air and rolling out
RESULT_SECONDS = 3.0          # the distance on its own
PUTT_SECONDS = 2.2
HOLE_SECONDS = 3.4           # BIRDIE!
SWAP_SECONDS = 8              # layout "both": split and hole map take turns
PUTTS_IN_FEET = 40            # with the putter in hand, distances under this many yards show in feet

_WOODS = {"W": "WOOD", "H": "HYB", "I": "IRON"}
_CLUBS = {"DR": "DRIVER", "PT": "PUTTER", "PW": "P WEDGE", "GW": "G WEDGE", "AW": "A WEDGE",
          "SW": "S WEDGE", "LW": "L WEDGE"}


def club_name(code: str) -> str:
    code = (code or "").upper()
    if code in _CLUBS:
        return _CLUBS[code]
    if len(code) == 2 and code[0] in _WOODS and code[1].isdigit():
        return f"{code[1]} {_WOODS[code[0]]}"
    return code[:7]


def _r(v: float) -> int:
    return math.floor(v + 0.5)


def _dim(c, k):
    return tuple(int(v * k) for v in c)


def _rect(img, x0, y0, x1, y1, c):
    x0, x1, y0, y1 = max(0, x0), min(img.width - 1, x1), max(0, y0), min(H - 1, y1)
    if x0 <= x1 and y0 <= y1:
        img.paste(c, (x0, y0, x1 + 1, y1 + 1))


def _px(img, x, y, c):
    _rect(img, _r(x), _r(y), _r(x), _r(y), c)


def _mid(img, cx, y, t, c):
    draw_text(img, cx - text_width(t) // 2, y, t, c)


def _right(img, x, y, t, c, scale=1):
    draw_text(img, x - text_width(t, scale), y, t, c, scale)


def _big(img, x, y, n, unit, c):
    e = draw_text(img, x, y, n, c, 3)
    draw_text(img, e + 3, y + 14, unit, _dim(c, 0.6))


def _flag(img, x, base, h, t=0.0):
    _rect(img, x, base - h, x, base, WHITE)
    wave = int(t * 4) % 2
    for row, w in enumerate((6, 5, 4, 2)):
        _rect(img, x + 1, base - h + row, x + w - (row % 2 if wave else 0), base - h + row, RED)


def pin_text(g: dict[str, Any]) -> tuple[str, str]:
    """("125", "YD"), ("14", "FT") on the green, or dashes while the ball is still going."""
    if g.get("pin_wait"):
        return "---", ""
    d = float(g.get("to_pin") or 0)
    if g.get("club") == "PT" and d <= PUTTS_IN_FEET:
        return str(_r(d * 3)), "FT"
    return str(_r(d)), "YD"


def shot_text(sh: dict[str, Any]) -> tuple[str, str]:
    d = float(sh.get("total") or 0)
    return (str(_r(d * 3)), "FT") if sh.get("putt") else (str(_r(d)), "YD")


def _split(g, sh, w):
    img = Image.new("RGB", (w, H))
    n, unit = pin_text(g)
    draw_text(img, 3, 1, "TO PIN", GREY)
    _big(img, 3, 10, n, unit, PIN)
    for x in (73, 119):
        _rect(img, x, 2, x, 29, LINE)
    rows = []
    if g.get("hole") and g.get("par"):                     # Muni Golf shows these; Infinite Tees doesn't send them
        rows = [(f"HOLE {g['hole']}", WHITE), (f"PAR {g['par']}", GREY)]
    if g.get("stroke"):
        rows.append((f"SHOT {g['stroke']}", YELLOW))
    if g.get("club") and len(rows) < 2:
        rows.append((club_name(g["club"]), WHITE))
    if sh and not sh.get("putt") and len(rows) < 3:
        rows.append((f"{_r(sh['speed'])} MPH", CYAN))
    for i, (t, c) in enumerate(rows):
        _mid(img, 96, (12 if len(rows) == 1 else 7 if len(rows) == 2 else 2) + i * 10, t, c)
    if sh:
        n, unit = shot_text(sh)
        draw_text(img, 124, 1, club_name(sh.get("club", "")) or "LAST SHOT", GREY)
        _big(img, 124, 10, n, unit, WHITE)
    else:
        draw_text(img, 124, 1, "LAST SHOT", GREY)
        draw_text(img, 124, 14, "READY", _dim(WHITE, 0.6), 2)
    return img


def _map(g, sh, w):
    img = Image.new("RGB", (w, H))
    n, unit = pin_text(g)
    e = draw_text(img, 3, 1, n, PIN, 2)
    draw_text(img, e + 3, 8, "FT TO PIN" if unit == "FT" else "TO PIN", GREY)
    if sh:
        n, unit = shot_text(sh)
        _right(img, w - 3, 1, n, WHITE, 2)
        label = club_name(sh.get("club", "")) or "LAST"
        _right(img, w - 7 - text_width(n, 2), 8, label, GREY)
    else:
        _right(img, w - 3, 8, "READY", GREY)
    _rect(img, 4, 22, 14, 28, TURF2)                       # tee
    _rect(img, 22, 21, 158, 29, TURF)
    _rect(img, 24, 20, 156, 30, TURF)
    for x in range(26, 150, 12):
        _rect(img, x, 21, x + 5, 29, _dim(TURF2, 0.85))
    for y in range(18, 32):                                # green
        half = _r(math.sqrt(max(0.0, 1 - ((y - 24.5) / 7) ** 2)) * 11.5)
        _rect(img, 177 - half, y, 177 + half, y, GREEN)
    _flag(img, 178, 26, 9)
    hole, d = float(g.get("hole_yds") or 0), float(g.get("to_pin") or 0)
    k = min(1.0, max(0.0, 1 - d / hole)) if hole else 0.0
    bx = _r(9 + k * 169)
    for x in range(9, bx, 4):
        _px(img, x, 25, YELLOW)
    if not g.get("pin_wait"):
        _rect(img, bx - 1, 24, bx + 1, 26, WHITE)
    return img


def _range(g, sh, w):
    """No distance to the pin (practice range, or the simulator doesn't send it)."""
    img = Image.new("RGB", (w, H))
    if not sh:
        draw_text(img, 6, 4, "GOLF MODE", PIN, 2)
        draw_text(img, 6, 23, "READY WHEN YOU ARE", GREY)
        _rect(img, 140, 28, w - 1, 31, TURF)
        _rect(img, 160, 28, 184, 29, GREEN)
        _flag(img, 172, 27, 15)
        return img
    n, unit = shot_text(sh)
    draw_text(img, 3, 1, club_name(sh.get("club", "")) or "LAST SHOT", GREY)
    _big(img, 3, 10, n, unit, WHITE)
    _rect(img, 73, 2, 73, 29, LINE)
    if sh.get("putt"):
        rows = [("BALL", f"{sh['speed']:.1f} MPH", CYAN)]
    else:
        rows = [("CARRY", f"{_r(sh['carry'])} YD", PIN), ("BALL", f"{_r(sh['speed'])} MPH", CYAN)]
        if sh.get("offline") is not None:
            off = _r(abs(sh["offline"]))
            rows.append(("OFFLINE", f"{off} YD {'R' if sh['offline'] > 0 else 'L'}" if off else "STRAIGHT", YELLOW))
    for i, (label, v, c) in enumerate(rows):
        draw_text(img, 79, 2 + i * 10, label, GREY)
        _right(img, w - 3, 2 + i * 10, v, c)
    return img


def _flight(sh, t, w):
    img = Image.new("RGB", (w, H))
    total, carry = max(1.0, sh["total"]), max(1.0, min(sh["carry"], sh["total"]))
    pin = float(sh.get("from") or 0)
    # fit the longer of the pin and the shot between the tee and the right edge
    scale = (174 if pin >= total else 160) / max(pin, total)
    x0, xc, xe = 8, 8 + carry * scale, 8 + total * scale
    for x in range(0, w, 12):
        _rect(img, x, 28, x + 5, 31, TURF2)
        _rect(img, x + 6, 28, x + 11, 31, TURF)
    if pin:
        xp = _r(8 + pin * scale)
        _rect(img, xp - 13, 28, xp + 13, 29, GREEN)
        _flag(img, xp, 27, 13, t)
    peak = min(23.0, 6 + carry * 0.12)

    def at(u):                                             # 0..1 in the air, 1..1.35 rolling
        if u <= 1:
            return x0 + (xc - x0) * u, 26 - peak * math.sin(math.pi * u ** 1.12)
        r = 1 - (1 - min(1.0, (u - 1) / 0.35)) ** 2
        return xc + (xe - xc) * r, 26 - 1.5 * abs(math.sin(r * 9)) * (1 - r)

    u = min(1.35, t / (FLIGHT_SECONDS - 0.4) * 1.35)
    for j in range(60):
        v = u * j / 60
        if v <= 1:
            _px(img, *at(v), _dim(YELLOW, 0.15 + 0.55 * j / 60))
    bx, by = at(u)
    _rect(img, _r(bx) - 1, _r(by) - 1, _r(bx), _r(by), WHITE)
    yd = carry * u if u <= 1 else carry + (total - carry) * (1 - (1 - (u - 1) / 0.35) ** 2)
    n = str(_r(yd) if u >= 1.35 else int(yd))
    # under the arc on a full swing, in the corner that's free on a short one
    long_ = xc - x0 >= 90
    cx = _r((x0 + xc) / 2) - 9 if long_ else (150 if xe < 105 else 40)
    nw = text_width(n, 2)
    draw_text(img, cx - nw // 2, 11 if long_ else 2, n, WHITE, 2)
    draw_text(img, cx + nw - nw // 2 + 3, 18 if long_ else 9, "YD", GREY)
    return img


def _result(g, sh, t, w):
    img = Image.new("RGB", (w, H))
    flash = t < 0.8 and int(t * 6) % 2 == 0
    n = str(_r(sh["total"]))
    e = draw_text(img, 8, 5, n, YELLOW if flash else WHITE, 3)
    draw_text(img, e + 4, 5, "YDS", GREY, 2)
    if t > 0.3:
        rows = [(club_name(sh.get("club", "")) or "NICE SHOT", GREY), (f"CARRY {_r(sh['carry'])}", CYAN)]
        if g.get("to_pin") and not g.get("pin_wait"):
            pn, unit = pin_text(g)
            rows.append((f"{pn} {'FT ' if unit == 'FT' else ''}TO PIN", PIN))
        else:
            rows.append((f"{_r(sh['speed'])} MPH", PIN))
        for i, (s, c) in enumerate(rows):
            draw_text(img, 110, 3 + i * 10, s, c)
    return img


def _putt(sh, t, w):
    img = Image.new("RGB", (w, H))
    k = 1 - (1 - min(1.0, t / 1.6)) ** 2
    feet, pin = sh["total"] * 3, float(sh.get("from") or 0) * 3
    _rect(img, 0, 26, w - 1, 31, (25, 130, 48))
    scale = 150 / max(feet, pin, 1)
    if pin:
        xp = _r(20 + pin * scale)
        _rect(img, xp - 3, 26, xp + 3, 28, (0, 0, 0))
        _flag(img, xp, 26, 20, t)
    x = _r(20 + feet * k * scale)
    for q in range(22, x, 5):
        _px(img, q, 25, _dim(YELLOW, 0.4))
    _rect(img, x - 1, 24, x, 25, WHITE)
    e = draw_text(img, 30, 4, str(_r(feet * k)), WHITE, 2)
    draw_text(img, e + 3, 11, "FT PUTT", GREY)
    return img


def _hole(diff, t, w):
    img = Image.new("RGB", (w, H))
    word = {-1: "BIRDIE!", -2: "EAGLE!"}.get(diff, "ALBATROSS!")
    cols = (PIN, YELLOW, WHITE, RED)
    for i in range(70):                                    # confetti
        y = (t - (i * 7 % 23) / 23 * 1.6) * (12 + i * 5 % 11)
        if 0 <= y < H:
            _px(img, (i * 53) % w, math.floor(y), _dim(cols[i % 4], 0.55))
    scale = 3 if len(word) < 8 else 2
    tw, y = text_width(word, scale), (H - 7 * scale) // 2
    x = (w - tw - 36) // 2
    _rect(img, x - 3, y - 2, x + tw + 40, y + 7 * scale + 1, (0, 0, 0))
    draw_text(img, x, y, word, YELLOW if int(t * 4) % 2 else WHITE, scale)
    draw_text(img, x + tw + 8, y, str(diff), RED, scale)
    return img


def shot_seconds(sh: dict[str, Any]) -> float:
    return PUTT_SECONDS if sh.get("putt") else FLIGHT_SECONDS + RESULT_SECONDS


def screen(g: dict[str, Any], shot_t: float | None, now: float, width: int = 192,
           hole_t: float | None = None) -> Image.Image:
    """shot_t, hole_t: seconds since the last shot or finished hole arrived, or None when that
    animation shouldn't play."""
    sh = g.get("shot")
    if sh and shot_t is not None and shot_t < shot_seconds(sh):
        if sh.get("putt"):
            return _putt(sh, shot_t, width)
        if shot_t < FLIGHT_SECONDS:
            return _flight(sh, shot_t, width)
        return _result(g, sh, shot_t - FLIGHT_SECONDS, width)
    if g.get("hole_result") and hole_t is not None and hole_t < HOLE_SECONDS:
        return _hole(g["hole_result"]["diff"], hole_t, width)
    if not g.get("to_pin"):
        return _range(g, sh, width)
    layout = g.get("layout", "split")
    if layout == "map" or (layout == "both" and int(now // SWAP_SECONDS) % 2):
        return _map(g, sh, width)
    return _split(g, sh, width)


class ShotClock:
    """Starts each animation once, when its shot (or finished hole) first reaches the board."""

    def __init__(self):
        self._id: str | None = None
        self._t0: float | None = None

    def elapsed(self, sh: dict[str, Any] | None, now: float) -> float | None:
        if not sh:
            return None
        if sh["id"] != self._id:
            self._id = sh["id"]
            # an old shot (the board just started, or golf mode just came on) doesn't replay
            self._t0 = now if sh.get("age", 0) < 10 else None
        return None if self._t0 is None else now - self._t0

    def playing(self, sh: dict[str, Any] | None, now: float, seconds: float | None = None) -> bool:
        t = self.elapsed(sh, now)
        return t is not None and t < (shot_seconds(sh) if seconds is None else seconds)
