"""Current weather for the board's clock card, from Open-Meteo (free, no key,
CC BY 4.0: https://open-meteo.com). One request per place every 15 minutes,
shared by every board at that place."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from typing import Any

UA = "ScoreTime/0.1 (personal LED scoreboard)"
TTL = 900

# WMO weather codes -> short words that fit the board
_WORDS = [((0,), "CLEAR"), ((1,), "MOSTLY CLEAR"), ((2,), "PARTLY CLOUDY"), ((3,), "CLOUDY"),
          ((45, 48), "FOG"), ((51, 53, 55, 56, 57), "DRIZZLE"), ((61, 63, 65, 66, 67), "RAIN"),
          ((71, 73, 75, 77), "SNOW"), ((80, 81, 82), "SHOWERS"), ((85, 86), "SNOW SHOWERS"),
          ((95, 96, 99), "T-STORMS")]


def words(code: int | None) -> str:
    for codes, w in _WORDS:
        if code in codes:
            return w
    return ""


def _get(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def geocode(q: str) -> list[dict[str, Any]]:
    """City name or US ZIP -> up to 5 places."""
    q = q.strip()[:60]
    if not q:
        return []
    d = _get("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": q, "count": 5, "language": "en", "format": "json"}))
    out = []
    for r in d.get("results") or []:
        label = ", ".join(x for x in (r.get("name"), r.get("admin1"), r.get("country_code")) if x)
        out.append({"place": label, "lat": round(r["latitude"], 3), "lon": round(r["longitude"], 3)})
    return out


_cache: dict[tuple, tuple[float, dict]] = {}


def current(lat: float, lon: float, units: str = "F") -> dict[str, Any] | None:
    key = (round(lat, 2), round(lon, 2), units)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    try:
        d = _get("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
            "latitude": key[0], "longitude": key[1], "current": "temperature_2m,weather_code,is_day",
            "daily": "temperature_2m_max,temperature_2m_min", "forecast_days": 1, "timezone": "auto",
            "temperature_unit": "celsius" if units == "C" else "fahrenheit"}))
        cur, day = d.get("current") or {}, d.get("daily") or {}
        w = {"temp": round(cur["temperature_2m"]), "code": cur.get("weather_code"),
             "words": words(cur.get("weather_code")), "is_day": bool(cur.get("is_day", 1)),
             "hi": round((day.get("temperature_2m_max") or [cur["temperature_2m"]])[0]),
             "lo": round((day.get("temperature_2m_min") or [cur["temperature_2m"]])[0]), "units": units}
    except Exception:
        return hit[1] if hit else None
    _cache[key] = (time.time(), w)
    if len(_cache) > 500:
        _cache.clear()
    return w
