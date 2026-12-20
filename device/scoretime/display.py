"""
Output backends. All take a 192x32 PIL RGB image per frame.

  MatrixBackend   - real panels via hzeller/rpi-rgb-led-matrix Python bindings
  TerminalBackend - truecolor ANSI preview (2 LED rows per text row)
  PngBackend      - writes a scaled "LED look" PNG every N seconds
"""
from __future__ import annotations

import os
import sys
import time
from typing import Any

from PIL import Image, ImageDraw


class MatrixBackend:
    def __init__(self, hw: dict[str, Any]):
        from rgbmatrix import RGBMatrix, RGBMatrixOptions  # installed by setup/install.sh

        o = RGBMatrixOptions()
        o.rows = hw.get("rows", 32)
        o.cols = hw.get("cols", 64)
        o.chain_length = hw.get("chain_length", 3)
        o.parallel = hw.get("parallel", 1)
        # "regular" for most generic/Waveshare-style HATs, "adafruit-hat" or
        # "adafruit-hat-pwm" for Adafruit boards (pwm = jumper GPIO4<->18 mod).
        o.hardware_mapping = hw.get("hardware_mapping", "regular")
        o.gpio_slowdown = hw.get("gpio_slowdown", 4)          # Pi 4 usually needs 3-4
        o.brightness = hw.get("brightness", 70)
        o.pwm_bits = hw.get("pwm_bits", 11)
        o.pwm_lsb_nanoseconds = hw.get("pwm_lsb_nanoseconds", 130)
        o.limit_refresh_rate_hz = hw.get("limit_refresh_rate_hz", 0)
        if hw.get("pwm_dither_bits") is not None and hasattr(o, "pwm_dither_bits"):
            o.pwm_dither_bits = hw["pwm_dither_bits"]
        if hw.get("panel_type"):                               # e.g. "FM6126A" for some P2.5 panels
            o.panel_type = hw["panel_type"]
        if hw.get("row_address_type") is not None:
            o.row_address_type = hw["row_address_type"]
        if hw.get("multiplexing") is not None:
            o.multiplexing = hw["multiplexing"]
        if hw.get("rgb_sequence"):
            o.led_rgb_sequence = hw["rgb_sequence"]
        o.disable_hardware_pulsing = hw.get("disable_hardware_pulsing", False)
        o.drop_privileges = False      # we need to keep reading config/state files
        self.matrix = RGBMatrix(options=o)
        self.canvas = self.matrix.CreateFrameCanvas()
        self.width = self.matrix.width
        self.height = self.matrix.height

    def set_brightness(self, pct: int) -> None:
        self.matrix.brightness = max(1, min(100, int(pct)))

    def show(self, img: Image.Image) -> None:
        self.canvas.SetImage(img, 0, 0)
        self.canvas = self.matrix.SwapOnVSync(self.canvas)


class TerminalBackend:
    """Renders with '▀' (upper half block): fg = top LED row, bg = bottom row."""

    def __init__(self, width=192, height=32, fps_cap=20):
        self.width, self.height = width, height
        self.min_dt = 1.0 / fps_cap
        self._last = 0.0
        self.brightness = 100
        sys.stdout.write("\x1b[2J\x1b[?25l")

    def set_brightness(self, pct: int) -> None:
        self.brightness = pct

    def show(self, img: Image.Image) -> None:
        now = time.time()
        if now - self._last < self.min_dt:
            return
        self._last = now
        k = self.brightness / 100
        px = img.load()
        out = ["\x1b[H"]
        for y in range(0, self.height, 2):
            row = []
            for x in range(self.width):
                t = px[x, y]
                b = px[x, y + 1]
                row.append("\x1b[38;2;%d;%d;%dm\x1b[48;2;%d;%d;%dm\u2580" % (
                    t[0] * k, t[1] * k, t[2] * k, b[0] * k, b[1] * k, b[2] * k))
            out.append("".join(row) + "\x1b[0m\n")
        sys.stdout.write("".join(out))
        sys.stdout.flush()


def led_look(img: Image.Image, scale: int = 5) -> Image.Image:
    """Upscale with round 'LED' dots on a dark board, for previews."""
    w, h = img.size
    out = Image.new("RGB", (w * scale, h * scale), (8, 8, 8))
    d = ImageDraw.Draw(out)
    px = img.load()
    r = max(1, scale // 2 - (0 if scale < 4 else 1))
    for y in range(h):
        for x in range(w):
            c = px[x, y]
            if c == (0, 0, 0):
                c = (22, 22, 22)
            cx, cy = x * scale + scale // 2, y * scale + scale // 2
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=c)
    return out


class PngBackend:
    def __init__(self, path: str, every_s: float = 1.0, width=192, height=32):
        self.path, self.every_s = path, every_s
        self.width, self.height = width, height
        self._last = 0.0

    def set_brightness(self, pct: int) -> None:
        pass

    def show(self, img: Image.Image) -> None:
        now = time.time()
        if now - self._last < self.every_s:
            return
        self._last = now
        tmp = self.path + ".tmp.png"
        led_look(img).save(tmp)
        os.replace(tmp, self.path)


class MultiBackend:
    def __init__(self, *backends):
        self.backends = backends
        self.width, self.height = backends[0].width, backends[0].height

    def set_brightness(self, pct):
        for b in self.backends:
            b.set_brightness(pct)

    def show(self, img):
        for b in self.backends:
            b.show(img)
