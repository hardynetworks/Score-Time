"""Pixel animations for big moments: football (touchdown, field goal, first down),
basketball 3-pointers, baseball home runs and runs, hockey and soccer goals, and
your team winning (any sport).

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
THREE_SECONDS = 5.2
HOME_RUN_SECONDS = 6.0
RUN_SECONDS = 4.4
HOCKEY_GOAL_SECONDS = 5.4
SOCCER_GOAL_SECONDS = 5.8
WIN_SECONDS = 5.0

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


# ------------------------------------------------------ other sports ----

SKIN2 = (210, 150, 110)
RED = (230, 20, 20)
FLOOR = (120, 70, 25)
FLOOR_DOT = (95, 55, 20)
RIM = (255, 60, 0)
BBALL = (255, 110, 0)
SEAM = (90, 30, 0)
TURF = (0, 80, 25)
TURF2 = (0, 100, 30)
DIRT = (140, 80, 40)
WALL = (0, 55, 30)
BAT = (200, 150, 90)
ICE = (30, 45, 60)
ICE_MARK = (54, 72, 90)
PITCH = (0, 90, 25)
PITCH2 = (0, 110, 35)
NET = (77, 77, 77)
KEEPER = (240, 200, 0)


def _dim(c, k: float) -> tuple:
    return tuple(max(0, min(255, int(v * k))) for v in c)


def _px(img: Image.Image, x: float, y: float, c) -> None:
    if 0 <= x < img.width and 0 <= y < img.height:
        img.putpixel((int(x), int(y)), c)


def _person(img: Image.Image, x: int, y: int, shirt, pants=WHITE, step: int = 0) -> None:
    """Small 5x14 player: head, shirt, shorts, legs (step 1 = legs apart)."""
    d = ImageDraw.Draw(img)
    d.rectangle((x + 1, y, x + 3, y + 2), fill=SKIN2)
    d.rectangle((x, y + 3, x + 4, y + 8), fill=shirt)
    d.rectangle((x, y + 9, x + 4, y + 10), fill=pants)
    if step:
        d.line((x, y + 11, x - 1, y + 13), fill=pants)
        d.line((x + 4, y + 11, x + 5, y + 13), fill=pants)
    else:
        d.line((x + 1, y + 11, x + 1, y + 13), fill=pants)
        d.line((x + 3, y + 11, x + 3, y + 13), fill=pants)


def _confetti(img: Image.Image, cols: list, t: float, t0: float, seed: int, per_sec: int = 60) -> None:
    """Confetti drifting down from the top, worked out from t."""
    if t < t0:
        return
    rnd = random.Random(seed)
    for n in range(int((t - t0) * per_sec)):
        born = t0 + n / per_sec
        x0, vx, vy, col = rnd.uniform(0, img.width), rnd.uniform(-6, 6), rnd.uniform(8, 20), rnd.choice(cols)
        age = t - born
        _px(img, x0 + vx * age, -1 + vy * age, col)


def _scored_card(img: Image.Image, game: dict[str, Any], side: str, big: str, big_color) -> None:
    """End frame: +N (or an arrow) big, the scoring team and score, the other team, game status."""
    me, other = game[side], game["away" if side == "home" else "home"]
    draw_text(img, 6, 4, big, big_color, scale=3)
    x = 8 + text_width(big, 3) + 6
    draw_text(img, x, 3, f"{me['abbr']} {me.get('score', '')}", WHITE, scale=2)
    draw_text(img, x, 21, f"{other['abbr']} {other.get('score', '')}", _dim(WHITE, 0.6))
    status = " ".join(s for s in (game.get("status") or []) if s).strip()
    if status:
        draw_text(img, img.width - 4 - text_width(status), 21, status, SCORE)


def _plus(points: Any, default: int) -> str:
    try:
        return f"+{int(points)}"
    except (TypeError, ValueError):
        return f"+{default}"


def _bball(img: Image.Image, x: int, y: int, spin: float = 0.0) -> None:
    d = ImageDraw.Draw(img)
    d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=BBALL)
    if int(spin) % 2:
        d.line((x - 2, y, x + 2, y), fill=SEAM)
    else:
        d.line((x, y - 2, x, y + 2), fill=SEAM)


def three_pointer(team: dict[str, Any], game: dict[str, Any], side: str, t: float, width: int = 192,
                  points: Any = 3) -> Image.Image:
    """Jump shot from behind the arc with a 3..2..1 count, swish, FROM DOWNTOWN!, then +3."""
    main, alt = team_colors(team)
    img = Image.new("RGB", (width, 32))
    d = ImageDraw.Draw(img)
    rim_x, rim_y, sx = width - 32, 12, 40
    if t < 2.6:
        d.rectangle((0, 28, width - 1, 31), fill=FLOOR)
        for x in range(0, width, 6):
            d.point((x, 29), fill=FLOOR_DOT)
        d.line((60, 28, 60, 31), fill=WHITE)                  # 3-point line
        d.rectangle((rim_x + 12, 2, rim_x + 13, 16), fill=WHITE)   # backboard
        d.rectangle((rim_x + 8, 6, rim_x + 11, 10), fill=(200, 200, 200))
        d.line((rim_x - 6, rim_y, rim_x + 6, rim_y), fill=RIM)
        sway = int((t - 1.75) * 20) % 3 - 1 if 1.75 < t < 2.2 else 0
        for k in range(5):                                    # net (ripples after the swish)
            y, w = rim_y + 1 + k, 6 - k // 2
            d.point((rim_x - w + sway * (k % 2), y), fill=WHITE)
            d.point((rim_x + w + sway * (k % 2), y), fill=WHITE)
            if k % 2:
                d.line((rim_x - w + 1, y, rim_x + w - 1, y), fill=_dim(WHITE, 0.35))
        jump = int(4 * math.sin(t / 0.6 * math.pi)) if t < 0.6 else 0
        _person(img, sx, 14 - jump, main, alt)
        if t < 0.45:
            _bball(img, sx + 3, 10 - jump)
        elif t < 1.75:
            k = (t - 0.45) / 1.3

            def at(kk):
                return sx + 3 + kk * (rim_x - sx - 3), 10 - math.sin(kk * math.pi) * 26 + kk * 2
            for j in range(1, 5):
                tx, ty = at(max(0.0, k - j * 0.03))
                _px(img, tx, ty, _dim(BBALL, 0.35 - j * 0.06))
            x, y = at(k)
            _bball(img, int(x), int(y), k * 12)
            x = 4
            for n, (txt, until) in enumerate((("3...", 0.4), ("2...", 0.75), ("1", 2.0))):
                if k > (0, 0.35, 0.7)[n]:
                    draw_text(img, x, 2, txt, POST if k < until else _dim(POST, 0.4))
                    x += text_width(txt)
        else:
            y = rim_y + int((t - 1.75) * 40)
            if y < 28:
                _bball(img, rim_x, y)
            if t > 1.85:
                draw_text(img, 80, 1, "SWISH!", WHITE if int(t * 8) % 2 else POST)
            _sparks(img, [(2.0, rim_x, rim_y, alt)], t, 3)
        return img
    rnd = random.Random(33)
    bursts = [(2.6 + i * 0.25, rnd.randint(15, width - 17), rnd.randint(4, 22), rnd.choice([main, alt, WHITE]))
              for i in range(7)]
    _sparks(img, bursts, t, 33)
    col = alt if int(t * 5) % 2 else WHITE
    if t < 3.6:
        if t < 2.9:
            _centered(img, 12, "FROM DOWNTOWN!", col)
        else:
            _centered(img, 3, "FROM DOWNTOWN!", col, 2)
        return img
    _scored_card(img, game, side, _plus(points, 3), alt)
    return img


def _baseball(img: Image.Image, x: int, y: int) -> None:
    ImageDraw.Draw(img).ellipse((x - 1, y - 1, x + 1, y + 1), fill=WHITE)
    _px(img, x, y, (220, 40, 40))


def home_run(team: dict[str, Any], game: dict[str, Any], side: str, t: float, width: int = 192,
             points: Any = 1) -> Image.Image:
    """Pitch, CRACK!, the ball sails over the 408 wall (GOING... GONE!), fireworks, HOME RUN!"""
    main, alt = team_colors(team)
    img = Image.new("RGB", (width, 32))
    d = ImageDraw.Draw(img)
    if t < 1.0:                                           # pitch + swing
        d.rectangle((0, 26, width - 1, 31), fill=TURF)
        d.rectangle((20, 27, 60, 31), fill=DIRT)
        d.rectangle((width - 42, 24, width - 22, 31), fill=DIRT)
        d.polygon([(36, 28), (40, 28), (40, 29), (38, 30), (36, 29)], fill=WHITE)
        _person(img, 30, 13, main, alt)
        _person(img, width - 34, 11, (120, 120, 120), (200, 200, 200))
        k = (t - 0.6) / 0.15
        if k <= 0:
            d.line((34, 13, 30, 7), fill=BAT)
        elif k < 1:
            d.line((34, 15, 38, 10), fill=BAT)
        else:
            d.line((34, 15, 41, 15), fill=BAT)
        if t < 0.7:
            _baseball(img, int(width - 36 - (t / 0.7) * (width - 74)), 18)
        else:
            _sparks(img, [(0.7, 40, 16, WHITE)], t, 4)
        if t > 0.75:
            k = (t - 0.75) / 0.25
            _baseball(img, int(40 + k * 150), int(16 - k * 14))
        if 0.75 < t < 0.95:
            draw_text(img, 48, 2, "CRACK!", POST)
        return img
    if t < 3.0:                                           # the ball sails, the outfield scrolls by
        k = (t - 1.0) / 2.0
        off = int(k * 260)
        d.rectangle((0, 26, width - 1, 31), fill=TURF)
        for x in range(-off % 12, width, 12):
            d.rectangle((x, 26, x + 5, 31), fill=TURF2)
        wx = width + 110 - off
        if wx < width:
            d.rectangle((wx, 14, width - 1, 25), fill=WALL)
            d.line((wx, 14, width - 1, 14), fill=POST)
            draw_text(img, wx + 4, 17, "408", WHITE)
            crowd = [(200, 60, 60), (220, 220, 220), (60, 80, 200), (230, 180, 120)]
            for x in range(wx, width, 3):
                _px(img, x, 8 + (x * 7) % 5, crowd[(x * 13) % 4])
                _px(img, x, 10 + (x * 3) % 4, _dim((200, 200, 200), 0.6))
        bx, by = int(30 + k * 140), int(4 + (k - 0.55) ** 2 * 18)
        for j in range(1, 6):
            _px(img, bx - j * 3, by + (j if k > 0.55 else -j) // 3, _dim(WHITE, 0.5 - j * 0.08))
        _baseball(img, bx, by)
        if k < 0.5:
            draw_text(img, 6, 2, "GOING...", WHITE)
        else:
            draw_text(img, 6, 2, "GOING... GONE!", POST if int(t * 8) % 2 else WHITE)
        return img
    rnd = random.Random(44)
    bursts = [(3.0 + i * 0.2, rnd.randint(15, width - 15), rnd.randint(3, 14), rnd.choice([main, alt, RED, POST, WHITE]))
              for i in range(10)]
    _sparks(img, bursts, t, 44)
    if t < 4.3:
        _centered(img, 4, "HOME RUN!", WHITE if int(t * 5) % 2 else POST, 3)
        return img
    _scored_card(img, game, side, _plus(points, 1), POST)
    return img


def run_scores(team: dict[str, Any], game: dict[str, Any], side: str, t: float, width: int = 192,
               points: Any = 1, label: str = "RUN SCORES") -> Image.Image:
    """Runner slides into home, SAFE!, then RUN SCORES and +N."""
    main, alt = team_colors(team)
    img = Image.new("RGB", (width, 32))
    d = ImageDraw.Draw(img)
    if t < 1.6:
        plate = width - 71
        d.rectangle((0, 26, width - 1, 31), fill=TURF)
        d.rectangle((plate - 58, 26, plate + 32, 31), fill=DIRT)
        d.polygon([(plate - 3, 27), (plate + 3, 27), (plate + 3, 28), (plate, 30), (plate - 3, 28)], fill=WHITE)
        k = min(1.0, t / 1.2)
        rx = int(10 + k * (plate - 26))
        if k < 0.8:
            _person(img, rx, 12, main, alt, int(t * 12) % 2)
        else:                                             # the slide
            d.rectangle((rx, 21, rx + 10, 23), fill=main)
            d.rectangle((rx + 11, 22, rx + 14, 23), fill=alt)
            d.rectangle((rx - 3, 21, rx - 1, 23), fill=SKIN2)
            _sparks(img, [(0.96 + i * 0.1, rx + 12, 24, DIRT) for i in range(4)], t, 9)
        _person(img, plate + 7, 12, (60, 60, 60), (150, 150, 150))   # catcher
        if t > 1.25:
            draw_text(img, plate + 19, 2, "SAFE!", POST, 2)
        if t > 1.2:                                       # umpire's arms out
            d.line((plate + 29, 18, plate + 23, 18), fill=WHITE)
            d.line((plate + 35, 18, plate + 41, 18), fill=WHITE)
        return img
    if t < 2.6:
        if int(t * 5) % 2 == 0:
            d.rectangle((0, 0, width - 1, 31), fill=main)
        sc = 2 if text_width(label, 2) <= width - 4 else 1
        _centered(img, (32 - 7 * sc) // 2, label, _text_on(main) if int(t * 5) % 2 == 0 else alt, sc)
        return img
    _scored_card(img, game, side, _plus(points, 1), POST)
    return img


def hockey_goal(team: dict[str, Any], game: dict[str, Any], side: str, t: float, width: int = 192,
                points: Any = 1) -> Image.Image:
    """Skater shoots, the puck hits the net and the goal light comes on, siren beams + GOAL!"""
    main, alt = team_colors(team)
    img = Image.new("RGB", (width, 32))
    d = ImageDraw.Draw(img)
    if t < 1.6:
        net = width - 34
        d.rectangle((0, 20, width - 1, 31), fill=ICE)
        for x in range(0, width, 9):
            _px(img, x, 24 + (x // 9) % 5, ICE_MARK)
        d.line((60, 20, 60, 31), fill=(0, 60, 200))
        d.line((net - 8, 20, net - 8, 31), fill=(200, 0, 0))
        d.rectangle((net, 12, net + 12, 26), outline=(200, 0, 0))
        for y in range(13, 26, 2):
            d.line((net + 1, y, net + 11, y), fill=NET)
        for x in range(net + 2, net + 12, 2):
            d.line((x, 13, x, 25), fill=NET)
        _person(img, net - 6, 10, WHITE, (40, 40, 40))   # goalie
        sx = int(10 + min(1.0, t) * 100)
        _person(img, sx, 9, main, alt, int(t * 10) % 2)
        d.line((sx + 5, 17, sx + 9, 24), fill=(150, 110, 60))
        d.line((sx + 9, 24, sx + 12, 24), fill=(150, 110, 60))
        if t < 1.0:
            d.rectangle((sx + 12, 24, sx + 13, 25), fill=(20, 20, 20))
            return img
        k = min(1.0, (t - 1.0) / 0.25)
        x, y = int(sx + 12 + k * (net + 8 - sx - 12)), int(24 - k * 8)
        for j in range(1, 4):
            _px(img, x - j * 4, y + j * 2, _dim(WHITE, 0.5 - j * 0.12))
        d.rectangle((x, y, x + 1, y + 1), fill=(20, 20, 20))
        _px(img, x, y, WHITE)
        if k >= 1:                                        # net bulges, the red light comes on
            d.line((net + 13, 13, net + 14, 25), fill=_dim(WHITE, 0.6))
            d.rectangle((net + 4, 2, net + 8, 6), fill=RED if int(t * 10) % 2 else (120, 0, 0))
        return img
    on = int(t * 4) % 2
    if t < 4.2:                                           # spinning goal-light beams
        d.rectangle((0, 0, width - 1, 31), fill=(70, 0, 0) if on else (25, 0, 0))
        a = (t - 1.6) * 7
        for b in (0.0, math.pi):
            bx = width / 2 + math.cos(a + b) * 120
            for half, col in ((10, (120, 0, 0)), (6, (180, 10, 10)), (2, RED)):
                d.polygon([(bx - half - 9.6, 0), (bx + half - 9.6, 0), (bx + half + 9.6, 31), (bx - half + 9.6, 31)], fill=col)
        sc = 3 if t > 1.75 else 2
        _centered(img, (32 - 7 * sc) // 2 + 1, "GOAL!", WHITE, sc)
        for x in (2, width - 10):
            d.rectangle((x, 2, x + 7, 9), fill=RED if on else POST)
        return img
    d.rectangle((0, 0, width - 1, 1), fill=RED if on else (90, 0, 0))
    _scored_card(img, game, side, _plus(points, 1), RED)
    return img


def _sball(img: Image.Image, x: int, y: int, spin: float = 0.0) -> None:
    ImageDraw.Draw(img).ellipse((x - 2, y - 2, x + 2, y + 2), fill=WHITE)
    s = int(spin) % 2
    _px(img, x + (1 if s else -1), y, (30, 30, 30))
    _px(img, x, y - 1 + s * 2, (30, 30, 30))


def soccer_goal(team: dict[str, Any], game: dict[str, Any], side: str, t: float, width: int = 192,
                points: Any = 1) -> Image.Image:
    """Shot bulges the net, then GOOOOOAL! stretches out over team colors and confetti."""
    main, alt = team_colors(team)
    img = Image.new("RGB", (width, 32))
    d = ImageDraw.Draw(img)
    if t < 1.7:
        gx = width - 24
        d.rectangle((0, 24, width - 1, 31), fill=PITCH)
        for x in range(0, width, 24):
            d.rectangle((x, 24, x + 11, 31), fill=PITCH2)
        d.rectangle((gx, 8, gx + 1, 27), fill=WHITE)
        d.line((gx, 8, width - 1, 8), fill=WHITE)
        bulge = max(0, int(4 * math.sin(min(1.0, (t - 1.25) / 0.35) * math.pi))) if t > 1.25 else 0
        for y in range(10, 27, 2):
            d.line((gx + 3, y, width - 2, y), fill=NET)
        for x in range(gx + 3, width - 1, 3):
            d.line((x + bulge, 9, x + bulge, 26), fill=NET)
        keeper = KEEPER if sum(abs(a - b) for a, b in zip(main, KEEPER)) > 150 else (0, 200, 255)
        _person(img, gx - 12, 11, keeper, (30, 30, 30))
        sx = int(20 + min(1.0, t / 0.8) * 90)
        _person(img, sx, 11, main, alt, int(t * 10) % 2 if t < 0.8 else 1)
        if t < 0.85:
            _sball(img, sx + 7, 23)
        else:
            k = min(1.0, (t - 0.85) / 0.4)
            x, y = int(sx + 7 + k * (gx + 6 - sx - 7)), int(23 - math.sin(k * math.pi * 0.6) * 12)
            for j in range(1, 5):
                _px(img, x - j * 4, y + j, _dim(WHITE, 0.5 - j * 0.1))
            _sball(img, x + bulge, y, k * 10)
            _sparks(img, [(1.25, gx + 8, 15, WHITE)], t, 8)
        return img
    if t < 3.9:
        if int(t * 6) % 2 == 0 and t < 3.4:
            d.rectangle((0, 0, width - 1, 31), fill=_dim(main, 0.7))
        _confetti(img, [main, alt, POST, WHITE], t, 1.7, 8)
        n = min(8, int((t - 1.7) * 10) + 1)
        shake = int(t * 20) % 3 - 1 if t < 3.4 else 0
        _centered(img, 9 + shake, "G" + "O" * n + "AL!", WHITE if int(t * 6) % 2 else POST, 2)
        return img
    _confetti(img, [main, alt, POST, WHITE], t, 1.7, 8)
    _scored_card(img, game, side, _plus(points, 1), POST)
    return img


def team_wins(team: dict[str, Any], game: dict[str, Any], side: str, t: float, width: int = 192,
              points: Any = None) -> Image.Image:
    """Any sport, when your team wins: color stripes slide in, FINAL / XXX WIN!, then the final score."""
    main, alt = team_colors(team)
    img = Image.new("RGB", (width, 32))
    d = ImageDraw.Draw(img)
    k = min(1.0, max(0.05, t / 0.5))                     # stripes slide in from both sides
    d.rectangle((0, 0, int(width / 2 * k), 3), fill=main)
    d.rectangle((width - int(width / 2 * k), 28, width - 1, 31), fill=alt)
    _confetti(img, [main, alt, WHITE, POST], t, 0.6, 2, 40)
    if t < 0.5:
        return img
    if t < 2.6:
        _centered(img, 6, "FINAL", _dim(WHITE, 0.7))
        if t > 0.8:
            _centered(img, 15, f"{team['abbr']} WIN!", alt if int(t * 5) % 2 else WHITE, 2)
        return img
    d.rectangle((0, 0, width - 1, 3), fill=main)
    d.rectangle((0, 28, width - 1, 31), fill=alt)
    me, other = game[side], game["away" if side == "home" else "home"]
    draw_text(img, 10, 8, "\u25b2", POST, 2)
    mine = f"{me['abbr']} {me.get('score', '')}"
    draw_text(img, 26, 8, mine, WHITE, 2)
    x = 26 + text_width(mine, 2) + 12
    draw_text(img, x, 8, f"{other['abbr']} {other.get('score', '')}", _dim(WHITE, 0.5), 2)
    draw_text(img, width - 10, 12, "F", POST)
    return img


ANIMATIONS = {
    "touchdown": (touchdown, TOUCHDOWN_SECONDS),
    "field_goal": (field_goal, FIELD_GOAL_SECONDS),
    "first_down": (first_down, FIRST_DOWN_SECONDS),
    "three_pointer": (three_pointer, THREE_SECONDS),
    "home_run": (home_run, HOME_RUN_SECONDS),
    "run_scores": (run_scores, RUN_SECONDS),
    "hockey_goal": (hockey_goal, HOCKEY_GOAL_SECONDS),
    "soccer_goal": (soccer_goal, SOCCER_GOAL_SECONDS),
    "win": (team_wins, WIN_SECONDS),
}
# these take the points scored (and run_scores the label) as keyword arguments
TAKES_POINTS = {"three_pointer", "home_run", "run_scores", "hockey_goal", "soccer_goal"}
