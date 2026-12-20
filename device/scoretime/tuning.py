"""
Flicker fix settings ("Display smoothness" in the app).

The LED driver only takes these options when it starts, so when the app's
`settings.display` asks for different ones the board saves them to
/var/lib/scoretime/display_tuning.json and restarts itself (systemd brings it
straight back). On start the saved values go on top of config.json's
"hardware" section, and the board shows a flicker test pattern for 20 seconds.

Mode "board" means: use config.json as it is, so hand-tuned boards keep
working exactly as before.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

log = logging.getLogger("scoretime")

TEST_SECONDS = 20

# What each driver option does to flicker:
#   limit_refresh_rate_hz  caps the refresh rate so every frame takes the same time
#                          (the fix for uneven shimmer on a busy Pi Zero 2 W)
#   pwm_bits               fewer bits = fewer color shades but a faster refresh
#   pwm_lsb_nanoseconds    shorter = faster refresh, too short = dim colors look uneven
#   pwm_dither_bits        trades some shade accuracy for a faster refresh
#   gpio_slowdown          higher fixes sparkles or garbled pixels, lowers refresh
PRESETS: dict[str, dict[str, Any]] = {
    "board": {},
    "steady": {"limit_refresh_rate_hz": 120, "pwm_bits": 10, "pwm_lsb_nanoseconds": 130, "pwm_dither_bits": 0},
    "extra_steady": {"limit_refresh_rate_hz": 90, "pwm_bits": 8, "pwm_lsb_nanoseconds": 150, "pwm_dither_bits": 0},
    "camera": {"limit_refresh_rate_hz": 0, "pwm_bits": 7, "pwm_lsb_nanoseconds": 50, "pwm_dither_bits": 1},
}

LIMITS = {
    "gpio_slowdown": (0, 5),
    "pwm_bits": (1, 11),
    "pwm_lsb_nanoseconds": (50, 300),
    "limit_refresh_rate_hz": (0, 500),
    "pwm_dither_bits": (0, 2),
}


def overrides(display: dict | None) -> dict[str, int]:
    """Driver options the app asks for, on top of config.json. {} = config.json as is."""
    if not isinstance(display, dict):
        return {}
    mode = display.get("mode") or "board"
    if mode == "custom":
        out = {}
        for k, (lo, hi) in LIMITS.items():
            v = display.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out[k] = max(lo, min(hi, int(v)))
        return out
    return dict(PRESETS.get(mode, {}))


def load(path: Path) -> dict[str, int]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return overrides({"mode": "custom", **data}) if isinstance(data, dict) else {}


def save(path: Path, values: dict[str, int]) -> bool:
    """False if it couldn't be written (then don't restart, or we'd loop)."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(values))
        tmp.replace(path)
        return load(path) == values
    except OSError as e:
        log.warning("couldn't save display settings: %s", e)
        return False


def mark_test(path: Path) -> None:
    """Ask the next start to show the flicker test pattern."""
    try:
        path.with_suffix(".test").write_text("1")
    except OSError:
        pass


def take_test_mark(path: Path) -> bool:
    marker = path.with_suffix(".test")
    if marker.exists():
        try:
            marker.unlink()
        except OSError:
            pass
        return True
    return False
