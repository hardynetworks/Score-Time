"""
Boot splash: a short "system boot" animation that ends on the Score Time logo.

    0.0 - 1.0 s  terminal boot lines type out
    1.0 - 1.2 s  glitch burst
    1.2 - 2.0 s  scan beam sweeps across and reveals the logo
    2.0 s on     logo holds: stopwatch hand spins, light sweep, data packet on the rail

`splash_frame(t)` is pure (same t -> same image), so it looks identical on the
panels, in the terminal simulator and in GIF previews. Static layers are drawn once.
"""
from __future__ import annotations

import math
import random
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw

from .font import draw_text, text_width

SPLASH_SECONDS = 5.0

W, H = 192, 32
CYAN = (0, 225, 255)
MAGENTA = (255, 0, 190)
GREEN = (40, 255, 110)
WHITE = (255, 255, 255)
SHADOW = (30, 0, 70)

T_BOOT, T_GLITCH, T_REVEAL = 1.0, 1.2, 2.0

BOOT_LINES = [("> INIT LED MATRIX 192X32", "OK"),
              ("> LOAD SCORE ENGINE", "OK"),
              ("> OPEN DATA UPLINK", "OK")]
TAGLINE = "LIVE SCORES // REAL TIME"

# Angular wordmark glyphs, 14 px tall, 2 px strokes, built from rectangles (x, y, w, h).
_GLYPHS: dict[str, tuple[int, list[tuple[int, int, int, int]]]] = {
    "S": (12, [(0, 0, 12, 2), (0, 0, 2, 8), (0, 6, 12, 2), (10, 6, 2, 8), (0, 12, 12, 2)]),
    "C": (12, [(0, 0, 12, 2), (0, 0, 2, 14), (0, 12, 12, 2)]),
    "O": (12, [(0, 0, 12, 2), (0, 0, 2, 14), (10, 0, 2, 14), (0, 12, 12, 2)]),
    "R": (12, [(0, 0, 12, 2), (0, 0, 2, 14), (10, 0, 2, 8), (0, 6, 12, 2)]
              + [(5 + i, 8 + i, 2, 1) for i in range(6)]),
    "E": (12, [(0, 0, 12, 2), (0, 0, 2, 14), (0, 6, 9, 2), (0, 12, 12, 2)]),
    "T": (12, [(0, 0, 12, 2), (5, 0, 2, 14)]),
    "I": (6, [(0, 0, 6, 2), (2, 0, 2, 14), (0, 12, 6, 2)]),
    "M": (14, [(0, 0, 14, 2), (0, 0, 2, 14), (6, 0, 2, 10), (12, 0, 2, 14)]),
}
GLYPH_H = 14

ICON_C = (15, 17)          # stopwatch center
ICON_R = 11
TEXT_X, TEXT_Y = 38, 2
RAIL_Y = 19
TAG_Y = 24


def _lerp(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


def _gradient(x: int, x0: int = 0, x1: int = W) -> tuple[int, int, int]:
    k = min(1.0, max(0.0, (x - x0) / max(1, x1 - x0)))
    return _lerp(CYAN, MAGENTA, k)


def _wordmark_mask() -> tuple[Image.Image, int]:
    """1-bit mask of 'SCORE TIME' plus the x where TIME starts."""
    m = Image.new("L", (W, H))
    d = ImageDraw.Draw(m)
    x = TEXT_X
    time_x = 0
    for i, ch in enumerate("SCORE TIME"):
        if ch == " ":
            x += 4
            time_x = x
            continue
        gw, rects = _GLYPHS[ch]
        for rx, ry, rw, rh in rects:
            d.rectangle((x + rx, TEXT_Y + ry, x + rx + rw - 1, TEXT_Y + ry + rh - 1), fill=255)
        # chamfer the top-left and bottom-right corners for the angular look
        for cx, cy in ((x, TEXT_Y), (x + gw - 1, TEXT_Y + GLYPH_H - 1)):
            m.putpixel((cx, cy), 0)
        x += gw + 3
    return m, time_x


@lru_cache(maxsize=1)
def _logo() -> tuple[Image.Image, Image.Image]:
    """The full static logo (no tagline, no hand) and the mask of its lit pixels."""
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    mask, time_x = _wordmark_mask()
    text_end = mask.getbbox()[2]

    # drop shadow, then the letters: SCORE in white, TIME in a cyan->magenta gradient
    img.paste(SHADOW, (1, 1), mask)
    color = Image.new("RGB", (W, H), WHITE)
    cd = ImageDraw.Draw(color)
    for x in range(time_x, text_end):
        cd.line((x, 0, x, H), fill=_gradient(x, time_x, text_end))
    img.paste(color, (0, 0), mask)

    # stopwatch: gradient ring, crown, side button, tick marks
    cx, cy = ICON_C
    ring = Image.new("L", (W, H))
    rd = ImageDraw.Draw(ring)
    rd.ellipse((cx - ICON_R, cy - ICON_R, cx + ICON_R, cy + ICON_R), outline=255, width=2)
    rd.rectangle((cx - 1, cy - ICON_R - 3, cx + 1, cy - ICON_R - 1), fill=255)     # stem
    rd.rectangle((cx - 4, cy - ICON_R - 5, cx + 4, cy - ICON_R - 4), fill=255)     # crown
    rd.line((cx + 8, cy - 10, cx + 10, cy - 8), fill=255, width=2)                 # side button
    rcol = Image.new("RGB", (W, H))
    rcd = ImageDraw.Draw(rcol)
    for y in range(H):
        rcd.line((0, y, 40, y), fill=_lerp(CYAN, MAGENTA, y / (H - 1)))
    img.paste(rcol, (0, 0), ring)
    for k in range(12):
        a = k * math.pi / 6
        r = ICON_R - 4 if k % 3 else ICON_R - 5
        x, y = cx + round(math.sin(a) * (ICON_R - 3)), cy - round(math.cos(a) * (ICON_R - 3))
        x2, y2 = cx + round(math.sin(a) * r), cy - round(math.cos(a) * r)
        d.line((x, y, x2, y2), fill=(120, 120, 140) if k % 3 else WHITE)

    lit = img.convert("L").point(lambda v: 255 if v else 0)
    return img, lit


def _boot(t: float) -> Image.Image:
    img = Image.new("RGB", (W, H))
    per = T_BOOT / len(BOOT_LINES)
    for i, (line, ok) in enumerate(BOOT_LINES):
        lt = t - i * per
        if lt <= 0:
            break
        n = min(len(line), int(len(line) * lt / (per * 0.7)) + 1)
        y = 2 + i * 10
        x = draw_text(img, 1, y, line[:n], GREEN)
        if n == len(line) and lt > per * 0.75:
            draw_text(img, W - text_width(ok) - 2, y, ok, WHITE)
        elif int(t * 10) % 2 == 0:
            img.paste(GREEN, (x + 2, y + 6, x + 6, y + 7))         # cursor
    return img


def _glitch(img: Image.Image, seed: int, amount: int) -> Image.Image:
    """Horizontal tear: shift random bands of rows sideways, tint a few."""
    rnd = random.Random(seed)
    out = img.copy()
    y = 0
    while y < H:
        band = rnd.randint(1, 5)
        if rnd.random() < 0.55:
            dx = rnd.randint(-amount, amount)
            strip = img.crop((0, y, W, y + band))
            out.paste((0, 0, 0), (0, y, W, y + band))
            out.paste(strip, (dx, y))
            if rnd.random() < 0.3:
                r, g, b = strip.split()
                out.paste(Image.merge("RGB", (b, r, g)), (dx + rnd.choice((-2, 2)), y))
        y += band
    return out


def _hand(img: Image.Image, angle: float) -> None:
    cx, cy = ICON_C
    d = ImageDraw.Draw(img)
    x, y = cx + math.sin(angle) * (ICON_R - 4), cy - math.cos(angle) * (ICON_R - 4)
    d.line((cx, cy, round(x), round(y)), fill=MAGENTA, width=1)
    d.point((cx, cy), fill=WHITE)


def _hold(t: float, tagline: str) -> Image.Image:
    logo, lit = _logo()
    img = logo.copy()
    since = t - T_REVEAL
    _hand(img, since * math.pi)                         # one turn every 2 s

    # light sweep: a slanted bright band that crosses the logo every 2.5 s
    pos = (since % 2.5) / 1.4 * (W + 40) - 20
    if -20 < pos < W + 20:
        band = Image.new("L", (W, H))
        bd = ImageDraw.Draw(band)
        for i, a in ((0, 255), (1, 150), (-1, 150), (2, 70), (-2, 70)):
            bd.line((pos + i + 8, 0, pos + i - 8, H), fill=a)
        band = ImageChops.multiply(band, lit)
        img.paste(WHITE, (0, 0), band)

    # rail under the wordmark with a data packet running along it
    d = ImageDraw.Draw(img)
    rail_end = W - 4
    for x in range(TEXT_X, rail_end):
        d.point((x, RAIL_Y), fill=_lerp((0, 80, 110), (100, 0, 80), (x - TEXT_X) / (rail_end - TEXT_X)))
    px = TEXT_X + int(((since * 90) % (rail_end - TEXT_X)))
    for k, a in ((0, 1.0), (1, 0.55), (2, 0.3), (3, 0.15)):
        if px - k >= TEXT_X:
            d.point((px - k, RAIL_Y), fill=_lerp((0, 0, 0), _gradient(px, TEXT_X, rail_end), a))
    d.point((px, RAIL_Y), fill=WHITE)

    # uplink signal bars, filling up one by one and then pulsing
    for i in range(5):
        x, h = 176 + i * 3, 3 + i * 3
        on = since * 6 > i + 1 and not (since > 2.0 and int(since * 8) % 10 == i)
        top = _gradient(x, 170, W)
        d.rectangle((x, 15 - h + 1, x + 1, 15), fill=top if on else (25, 25, 35))

    # tagline types in, then a blinking block cursor
    n = min(len(tagline), max(0, int(since / 0.03)))
    x = draw_text(img, TEXT_X, TAG_Y, tagline[:n], (150, 150, 170))
    if int(since * 3) % 2 == 0:
        img.paste(CYAN, (x + 2, TAG_Y, x + 5, TAG_Y + 7))
    return img


def splash_frame(t: float, tagline: str = TAGLINE, width: int = W) -> Image.Image:
    """Frame of the boot animation at t seconds. Past SPLASH_SECONDS it keeps holding the logo."""
    if t < T_BOOT:
        img = _boot(t)
    elif t < T_GLITCH:
        k = (t - T_BOOT) / (T_GLITCH - T_BOOT)
        src = _boot(T_BOOT) if k < 0.5 else _logo()[0]
        img = _glitch(src, int(t * 1000), 6 + int(20 * k))
    elif t < T_REVEAL:
        k = (t - T_GLITCH) / (T_REVEAL - T_GLITCH)
        k = 1 - (1 - k) ** 2                            # ease out
        beam = int(k * (W + 6))
        img = Image.new("RGB", (W, H))
        if beam > 0:
            img.paste(_logo()[0].crop((0, 0, min(beam, W), H)), (0, 0))
            img = _glitch(img, int(t * 1000), 3) if k < 0.85 else img
            # wipe the right side again so the tear can't leak past the beam
            img.paste((0, 0, 0), (max(0, beam), 0, W, H))
        d = ImageDraw.Draw(img)
        for off, c in ((0, WHITE), (-1, CYAN), (-2, (0, 120, 150)), (-3, (0, 50, 70)), (1, (90, 0, 70))):
            x = beam + off
            if 0 <= x < W:
                d.line((x, 0, x, H), fill=c)
    else:
        img = _hold(t, tagline)
    if width != W:
        out = Image.new("RGB", (width, H))
        out.paste(img, ((width - W) // 2, 0))
        return out
    return img
