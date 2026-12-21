"""Game day countdown: counts down to your team's next game on game day, then plays a
kickoff hype animation with both teams' logos when the clock hits zero.

The server sends the next game of a team you follow as `countdown` in the feed
(settings.countdown turns it off). The board works the rest out from the clock:

  - from WINDOW_HOURS before the start, a full-screen countdown (logos at both ends,
    H:MM:SS ticking) takes over the board for SHOW_SECONDS out of every EVERY_SECONDS
  - in the last HOLD_SECONDS (or when that game is the one held in game mode) it stays up
  - at zero: the kickoff animation (HYPE_SECONDS), once per game
"""
from __future__ import annotations

import math
import random
from datetime import datetime, timezone
from typing import Any

from PIL import Image, ImageDraw

from .font import HEIGHT as FH, draw_text, text_width

WINDOW_HOURS = 12            # "game day": the countdown starts this long before the start
EVERY_SECONDS = 40           # between games: the countdown shows for SHOW_SECONDS of every EVERY_SECONDS
SHOW_SECONDS = 10
HOLD_SECONDS = 5 * 60        # the last 5 minutes: the countdown stays on screen
LATE_SECONDS = 10 * 60       # don't play the kickoff animation for a game that started longer ago than this
HYPE_SECONDS = 6.5
LOGO = 30

WHITE = (255, 255, 255)
DIM = (110, 110, 110)
GOLD = (255, 200, 0)
SKY = (0, 190, 255)
RED = (255, 40, 40)

# what the start of a game is called, per sport
START_WORD = {"football": "KICKOFF", "soccer": "KICKOFF", "basketball": "TIP-OFF",
              "baseball": "FIRST PITCH", "hockey": "PUCK DROP"}


def start_word(game: dict[str, Any]) -> str:
    return START_WORD.get(game.get("sport", ""), "GAME TIME")


def seconds_left(game: dict[str, Any] | None, now: float) -> float | None:
    """Seconds until the game starts, or None when there's nothing to count down to
    (no game, kickoff time not set yet, or postponed)."""
    if not game or game.get("time_valid") is False or (game.get("status") or [""])[0] == "PPD":
        return None
    try:
        start = datetime.fromisoformat(str(game["start"]).replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return None
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return start.timestamp() - now


def in_window(secs: float | None) -> bool:
    return secs is not None and 0 < secs <= WINDOW_HOURS * 3600


def showing(secs: float | None, now: float, hold: bool = False) -> bool:
    """Is the countdown on screen right now? (it takes turns with the rest of the board)"""
    if not in_window(secs):
        return False
    return hold or secs <= HOLD_SECONDS or now % EVERY_SECONDS < SHOW_SECONDS


def due_kickoff(secs: float | None) -> bool:
    return secs is not None and -LATE_SECONDS < secs <= 0


def clock_text(secs: float) -> str:
    s = max(0, math.ceil(secs))
    h, m, s = s // 3600, s // 60 % 60, s % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ----------------------------------------------------------------- drawing ----

def _rgb(h: str | None, default: str = "444444") -> tuple[int, int, int]:
    h = (h or default).lstrip("#")
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except (ValueError, IndexError):
        return (68, 68, 68)


def _bright(c: tuple[int, int, int], min_peak: int = 120) -> tuple[int, int, int]:
    p = max(c)
    if p >= min_peak:
        return c
    if p == 0:
        return (min_peak,) * 3
    return tuple(min(255, v * min_peak // p) for v in c)  # type: ignore[return-value]


def _text_on(c) -> tuple:
    return (0, 0, 0) if 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2] > 150 else WHITE


def _dim(c, k: float) -> tuple:
    return tuple(max(0, min(255, int(v * k))) for v in c)


def _centered(img: Image.Image, y: int, txt: str, color, scale: int = 1, cx: int | None = None) -> None:
    cx = img.width // 2 if cx is None else cx
    draw_text(img, cx - text_width(txt, scale) // 2, y, txt, color, scale=scale)


def _logo(img: Image.Image, team: dict[str, Any], x: int, y: int, logos=None) -> None:
    """Team logo (or a team-color block with the abbreviation while it loads / with logos off)."""
    pic = logos(team.get("logo") or "", LOGO) if logos else None
    if pic is not None:
        img.paste(pic, (x, y))
        return
    col = _bright(_rgb(team.get("color")))
    ImageDraw.Draw(img).rectangle((x, y, x + LOGO - 1, y + LOGO - 1), fill=col)
    ab = (team.get("abbr") or "?")[:4]
    draw_text(img, x + (LOGO - text_width(ab)) // 2, y + (LOGO - FH) // 2, ab, _text_on(col))


def _when_line(game: dict[str, Any], tz) -> str:
    try:
        start = datetime.fromisoformat(str(game["start"]).replace("Z", "+00:00")).astimezone(tz)
        when = start.strftime("%I:%M %p").lstrip("0")
    except (KeyError, ValueError):
        when = ""
    a, h = game["away"]["abbr"], game["home"]["abbr"]
    parts = [f"{a} @ {h}", when]
    bc = (game.get("broadcast") or "").split(",")[0].strip().upper()
    if bc:
        parts.append(bc)
    return "  ".join(p for p in parts if p)


def screen(game: dict[str, Any], secs: float, tz, logos=None, width: int = 192) -> Image.Image:
    """The countdown: logos at both ends, '<KICKOFF> IN' on top, the clock big in the middle,
    teams, start time and TV channel underneath. The last 10 seconds count down huge."""
    img = Image.new("RGB", (width, 32))
    away, home = game["away"], game["home"]
    _logo(img, away, 1, 1, logos)
    _logo(img, home, width - LOGO - 1, 1, logos)
    d = ImageDraw.Draw(img)
    ca, ch = _bright(_rgb(away.get("color")), 160), _bright(_rgb(home.get("color")), 160)
    d.line((1, 31, LOGO, 31), fill=ca)
    d.line((width - LOGO - 1, 31, width - 2, 31), fill=ch)
    word = start_word(game)
    if secs <= 10:                                     # final seconds: one big flashing number
        n = str(max(1, math.ceil(secs)))
        frac = math.ceil(secs) - secs                  # 0 -> 1 through each second
        col = WHITE if frac < 0.5 else (ca if math.ceil(secs) % 2 else ch)
        _centered(img, 5, n, col, 3)
        return img
    top = "GAME DAY" if int(secs) % 6 >= 3 else f"{word} IN"     # takes turns every 3 s
    _centered(img, 0, top, GOLD)
    clock = clock_text(secs)
    last_min = secs <= 60
    col = (RED if int(secs * 2) % 2 else WHITE) if last_min else WHITE
    _centered(img, 9, clock, col, 2)
    line = _when_line(game, tz)
    if text_width(line) > width - 2 * LOGO - 8:
        line = f"{away['abbr']} @ {home['abbr']}"
    _centered(img, 25, line, SKY)
    return img


def _rays(img: Image.Image, cx: int, cy: int, t: float, cols: list) -> None:
    """Rotating light rays from the center (behind the text)."""
    d = ImageDraw.Draw(img)
    for i in range(12):
        a = t * 1.2 + i * math.pi / 6
        col = _dim(cols[i % len(cols)], 0.35)
        d.line((cx, cy, cx + math.cos(a) * 140, cy + math.sin(a) * 140), fill=col)


def _confetti(img: Image.Image, cols: list, t: float, t0: float, seed: int, per_sec: int = 70) -> None:
    if t < t0:
        return
    rnd = random.Random(seed)
    for n in range(int((t - t0) * per_sec)):
        born = t0 + n / per_sec
        x0, vx, vy, col = rnd.uniform(0, img.width), rnd.uniform(-8, 8), rnd.uniform(10, 22), rnd.choice(cols)
        x, y = x0 + vx * (t - born), -1 + vy * (t - born)
        if 0 <= x < img.width and 0 <= y < img.height:
            img.putpixel((int(x), int(y)), col)


def kickoff(game: dict[str, Any], t: float, logos=None, width: int = 192) -> Image.Image:
    """Kickoff hype, t seconds in: both teams' color stripes and logos charge in from the
    ends and meet in the middle, VS flashes, then KICKOFF! (TIP-OFF!, PUCK DROP!...) in
    team colors with light rays and confetti, ending on 'GAME ON' between the logos."""
    away, home = game["away"], game["home"]
    ca, ch = _bright(_rgb(away.get("color")), 140), _bright(_rgb(home.get("color")), 140)
    img = Image.new("RGB", (width, 32))
    d = ImageDraw.Draw(img)
    mid = width // 2
    word = start_word(game) + "!"
    if t < 1.0:                                        # 1) charge in from both ends
        k = (t / 1.0) ** 2
        xa = int(-LOGO + (mid - LOGO - 3 + LOGO) * k)
        xh = int(width - (width - mid - 3) * k)
        d.rectangle((0, 12, max(0, xa + LOGO // 2), 19), fill=_dim(ca, 0.6))
        d.rectangle((min(width - 1, xh + LOGO // 2), 12, width - 1, 19), fill=_dim(ch, 0.6))
        _logo(img, away, xa, 1, logos)
        _logo(img, home, xh, 1, logos)
        return img
    if t < 2.0:                                        # 2) clash: flash and VS
        flash = t < 1.15
        if flash:
            d.rectangle((0, 0, width - 1, 31), fill=WHITE)
        else:
            d.rectangle((0, 0, mid - 1, 31), fill=_dim(ca, 0.35))
            d.rectangle((mid, 0, width - 1, 31), fill=_dim(ch, 0.35))
        shake = int(math.sin(t * 60) * 2) if t < 1.5 else 0
        _logo(img, away, mid - LOGO - 14 + shake, 1, logos)
        _logo(img, home, mid + 14 - shake, 1, logos)
        if not flash:
            _centered(img, 12, "VS", GOLD if int(t * 8) % 2 else WHITE)
        return img
    if t < 5.0:                                        # 3) the big word, rays and confetti
        _rays(img, mid, 16, t, [ca, ch, GOLD])
        s = min(1.0, (t - 2.0) / 0.25)                 # slam in
        _logo(img, away, 1, 1, logos)
        _logo(img, home, width - LOGO - 1, 1, logos)
        scale = 2
        if text_width(word, 2) > width - 2 * LOGO - 6:
            scale = 1
        col = (ca, ch, WHITE)[int(t * 6) % 3]
        y = int(-16 + (9 - -16) * s) if scale == 2 else 12
        _centered(img, y, word, col, scale)
        _confetti(img, [ca, ch, GOLD, WHITE], t, 2.1, 7)
        return img
    # 4) GAME ON between the logos, stripes in team colors
    d.rectangle((0, 0, mid - 1, 2), fill=ca)
    d.rectangle((mid, 0, width - 1, 2), fill=ch)
    d.rectangle((0, 29, mid - 1, 31), fill=ca)
    d.rectangle((mid, 29, width - 1, 31), fill=ch)
    _logo(img, away, 1, 1, logos)
    _logo(img, home, width - LOGO - 1, 1, logos)
    _centered(img, 6, "GAME ON", WHITE, 2)
    _centered(img, 22, f"{away['abbr']} @ {home['abbr']}", GOLD)
    _confetti(img, [ca, ch, GOLD, WHITE], t, 2.1, 7)
    return img
