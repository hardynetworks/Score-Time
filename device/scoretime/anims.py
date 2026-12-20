"""Football pixel animations: touchdown, field goal and first down.

Each function draws one frame at t seconds into the animation, so the render loop
can call it like any other alert frame (no state is kept between frames).
Sparks and fireworks are worked out from t too, with a fixed seed per animation.
"""
from __future__ import annotations

import math
import random
from typing import Any

from PIL import Image, ImageDraw

from .font import draw_text, text_width

TOUCHDOWN_SECONDS = 5.5
FIELD_GOAL_SECONDS = 5.0
FIRST_DOWN_SECONDS = 4.0

GRASS = (0, 70, 20)
GRASS_EDGE = (0, 90, 28)
YARD_LINE = (150, 150, 150)
BALL = (150, 75, 25)
LACE = (230, 230, 230)
POST = (255, 210, 0)
WHITE = (255, 255, 255)
SCORE = (255, 200, 0)
CHAINS = (255, 120, 0)
SKIN = (230, 170, 120)
TRAIL = (60, 30, 10)


def _rgb(h: str | None, default: str) -> tuple[int, int, int]:
    h = (h or default).lstrip("#")
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except (ValueError, IndexError):
        return _rgb(default, "444444")


def _bright(c: tuple[int, int, int], min_peak: int = 120) -> tuple[int, int, int]:
    """Dark team colors are invisible on LEDs: scale them up."""
    p = max(c)
    if p >= min_peak:
        return c
    if p == 0:
        return (min_peak,) * 3
    return tuple(min(255, v * min_peak // p) for v in c)


def team_colors(team: dict[str, Any]) -> tuple[tuple, tuple]:
    """(main, second) colors that both show up on the panel and differ from each other."""
    main = _bright(_rgb(team.get("color"), "444444"))
    alt = _bright(_rgb(team.get("alt_color"), "ffffff"))
    if sum(abs(a - b) for a, b in zip(main, alt)) < 120:
        alt = WHITE if sum(main) < 500 else (40, 40, 40)
    return main, alt


def _text_on(c) -> tuple:
    return (0, 0, 0) if 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2] > 150 else WHITE


def _score_line(game: dict[str, Any], side: str) -> str:
    me, other = game[side], game["away" if side == "home" else "home"]
    return f"{me['abbr']} {me.get('score', '')}  {other['abbr']} {other.get('score', '')}"


def _centered(img, y, txt, color, scale=1):
    draw_text(img, (img.width - text_width(txt, scale)) // 2, y, txt, color, scale=scale)


# ---------------------------------------------------------------- pieces ----

def _field(img: Image.Image, scroll: int = 0, endzone_x: int | None = None, endzone=None) -> None:
    d = ImageDraw.Draw(img)
    w = img.width
    d.rectangle((0, 18, w - 1, 31), fill=GRASS)
    d.line((0, 31, w - 1, 31), fill=GRASS_EDGE)
    for x in range(-scroll % 16, w, 16):
        d.line((x, 18, x, 31), fill=YARD_LINE)
    if endzone_x is not None and endzone_x < w:
        d.rectangle((endzone_x, 18, w - 1, 31), fill=tuple(c * 45 // 100 for c in endzone))
        d.line((endzone_x, 18, endzone_x, 31), fill=WHITE)


def _football(img: Image.Image, x: int, y: int, spin: float = 0.0) -> None:
    d = ImageDraw.Draw(img)
    if abs(math.sin(spin)) > 0.7:                      # end-on: the ball is spinning
        d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=BALL)
        if 0 <= x < img.width and 0 <= y < img.height:
            img.putpixel((x, y), LACE)
        return
    d.ellipse((x - 4, y - 2, x + 4, y + 2), fill=BALL)
    d.line((x - 1, y - 1, x + 1, y - 1), fill=LACE)


def _player(img: Image.Image, x: int, y: int, t: float, jersey, helmet, carry=True, running=True) -> None:
    d = ImageDraw.Draw(img)
    step = int(t * 12) % 2 if running else 0
    d.rectangle((x + 1, y, x + 4, y + 3), fill=helmet)
    d.point((x + 4, y + 2), fill=(60, 60, 60))           # face mask
    d.rectangle((x, y + 4, x + 5, y + 9), fill=jersey)
    d.rectangle((x, y + 10, x + 5, y + 11), fill=WHITE)  # pants
    if step:
        d.line((x, y + 12, x - 2, y + 14), fill=WHITE)
        d.line((x + 5, y + 12, x + 7, y + 14), fill=WHITE)
    else:
        d.line((x + 1, y + 12, x + 2, y + 14), fill=WHITE)
        d.line((x + 4, y + 12, x + 3, y + 14), fill=WHITE)
    if carry:
        d.ellipse((x + 5, y + 5, x + 9, y + 8), fill=BALL)


def _sparks(img: Image.Image, bursts: list[tuple[float, int, int, tuple]], t: float, seed: int) -> None:
    """Fireworks: each burst = (start time, x, y, color); particles fall and fade."""
    for n, (t0, bx, by, col) in enumerate(bursts):
        age = (t - t0) * 20                              # in 20 fps steps
        if age < 0 or age > 33:
            continue
        rnd = random.Random(seed * 1000 + n)
        life = 1 - 0.03 * age
        for _ in range(24):
            a, v = rnd.random() * 6.283, rnd.uniform(0.6, 2.2)
            x = bx + math.cos(a) * v * age
            y = by + math.sin(a) * v * age + 0.025 * age * age
            if 0 <= x < img.width and 0 <= y < img.height:
                img.putpixel((int(x), int(y)), tuple(int(c * life) for c in col))


# ------------------------------------------------------------ animations ----

def touchdown(team: dict[str, Any], game: dict[str, Any], side: str, t: float, width: int = 192) -> Image.Image:
    """Runner breaks free, crosses into the end zone, spikes it; then fireworks + TOUCHDOWN."""
    main, alt = team_colors(team)
    img = Image.new("RGB", (width, 32))
    if t < 2.2:
        ez = width + 40 - int(t * 90)
        _field(img, int(t * 60), ez, main)
        _player(img, min(40 + int(t * 55), width - 42), 15, t, main, alt)
        draw_text(img, 4, 3, "GO! GO! GO!", POST if int(t * 6) % 2 else WHITE)
        return img
    if t < 2.7:                                          # the spike
        _field(img, 0, width - 60, main)
        px = width - 42
        _player(img, px, 15, 0, main, alt, carry=False, running=False)
        k = (t - 2.2) / 0.5
        y = int(18 + k * 10) if k < 0.6 else 28 - int((k - 0.6) * 15)
        _football(img, px + 12, y, k * 9)
        return img
    flash = int(t * 5) % 2 == 0 and t < 3.6
    if flash:
        ImageDraw.Draw(img).rectangle((0, 0, width - 1, 31), fill=main)
    rnd = random.Random(31)
    bursts = [(2.7 + i * 0.3, rnd.randint(20, width - 22), rnd.randint(4, 20), rnd.choice([main, alt, WHITE]))
              for i in range(7)]
    _sparks(img, bursts, t, 31)
    scale = 2 if t >= 2.95 else 1
    _centered(img, (32 - 7 * scale) // 2 if t < 3.6 else 6, "TOUCHDOWN",
              _text_on(main) if flash else alt, scale)
    if t >= 3.6:
        _centered(img, 24, _score_line(game, side), SCORE)
    return img


def field_goal(team: dict[str, Any], game: dict[str, Any], side: str, t: float, width: int = 192) -> Image.Image:
    """Kick sails through the uprights; IT'S GOOD! then FIELD GOAL +3 and the score."""
    main, alt = team_colors(team)
    img = Image.new("RGB", (width, 32))
    d = ImageDraw.Draw(img)
    px = width - 34
    d.rectangle((0, 28, width - 1, 31), fill=GRASS)

    def uprights(color=POST):
        d.line((px - 14, 0, px - 14, 14), fill=color)
        d.line((px + 14, 0, px + 14, 14), fill=color)

    d.line((px, 14, px, 27), fill=POST)
    d.line((px - 14, 14, px + 14, 14), fill=POST)
    uprights()
    if t < 0.5:                                          # kicker steps up
        _player(img, 8 + int(t * 20), 13, t, main, alt, carry=False)
        _football(img, 24, 26)
        return img
    if t < 2.3:                                          # the kick
        k = (t - 0.5) / 1.8
        _player(img, 18, 13, 0, main, alt, carry=False, running=False)
        end = px + 12

        def at(kk):
            return 24 + kk * (end - 24), 26 - math.sin(kk * math.pi * 0.85) * 24
        for j in range(1, 6):
            tx, ty = at(max(0.0, k - j * 0.03))
            if 0 <= ty < 32 and 0 <= tx < width:
                img.putpixel((int(tx), int(ty)), TRAIL)
        x, y = at(k)
        _football(img, int(x), int(y), k * 20)
        uprights()                                       # posts stay in front of the ball
        return img
    good = t < 3.6
    _sparks(img, [(2.3 + i * 0.25, px, 6, POST) for i in range(5)], t, 7)
    if int(t * 6) % 2 == 0 and t < 3.0:
        uprights(WHITE)
    draw_text(img, 8, 4, "IT'S GOOD!" if good else "FIELD GOAL", POST if good else alt, scale=2)
    draw_text(img, 8, 23, "+3  " + _score_line(game, side), WHITE)
    return img


def first_down(team: dict[str, Any], game: dict[str, Any], side: str, t: float, width: int = 192) -> Image.Image:
    """Yellow line sweeps out, the chains move up, the ref signals, 1ST DOWN slides in."""
    main, alt = team_colors(team)
    img = Image.new("RGB", (width, 32))
    d = ImageDraw.Draw(img)
    _field(img, int(t * 30))
    line = int(min(1.0, t / 1.0) * (width - 72)) + 20
    d.rectangle((line, 18, line + 1, 31), fill=POST)
    cx = min(line, 20 + int(t * 120))                    # the chain crew catches up to the line
    for x in (cx - 30, cx):
        d.line((x, 8, x, 17), fill=CHAINS)
        d.rectangle((x - 1, 6, x + 1, 8), fill=CHAINS)
    d.line((cx - 30, 10, cx, 10), fill=(120, 120, 120))
    if t > 1.0:                                          # the ref points the way
        k = min(1.0, (t - 1.0) / 0.3)
        rx = width - 42
        d.rectangle((rx, 1, rx + 3, 4), fill=SKIN)
        d.line((rx, 1, rx + 3, 1), fill=WHITE)
        d.rectangle((rx, 5, rx + 3, 15), fill=(0, 0, 0))
        for y in range(5, 16, 2):
            d.line((rx, y, rx + 3, y), fill=WHITE)
        d.rectangle((rx + 4, 6, rx + 4 + int(10 * k), 7), fill=WHITE)
        d.line((rx, 16, rx - 1, 20), fill=(30, 30, 30))
        d.line((rx + 3, 16, rx + 4, 20), fill=(30, 30, 30))
    if t > 1.3:                                          # text slides in from the left
        k = min(1.0, (t - 1.3) / 0.4)
        w = text_width("1ST DOWN", 2)
        x = int(-w + (4 + w) * k)
        draw_text(img, x, 1, "1ST DOWN", POST if int(t * 4) % 2 else WHITE, scale=2)
        for j in range(3):                               # moving arrows
            ax = x + w + 8 + j * 8 + int(t * 20) % 8
            if ax < cx - 33:
                d.line((ax, 4, ax + 3, 8), fill=alt)
                d.line((ax + 3, 8, ax, 12), fill=alt)
    return img


ANIMATIONS = {
    "touchdown": (touchdown, TOUCHDOWN_SECONDS),
    "field_goal": (field_goal, FIELD_GOAL_SECONDS),
    "first_down": (first_down, FIRST_DOWN_SECONDS),
}
