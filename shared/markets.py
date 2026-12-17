"""Stock and crypto prices for the board's market ticker.

Crypto: CoinGecko's keyless public API (api.coingecko.com). Free for personal
and open-source use, about 5 calls a minute per IP, and it asks for
attribution ("Crypto prices by CoinGecko"), which the app shows.

Stocks, ETFs and indexes: Yahoo Finance's chart endpoint (query1.finance.yahoo.com).
It's unofficial, like the ESPN feed: no key, may be delayed, and could change.

One server fetches each symbol at most once per TTL for every board.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import urllib.request
from typing import Any

GECKO = "https://api.coingecko.com/api/v3"
YAHOO = "https://query1.finance.yahoo.com"
UA = "Mozilla/5.0 (X11; Linux x86_64) ScoreTime/1.0"   # Yahoo rate-limits the default Python agent
TTL = 120.0
STOCK_RE = re.compile(r"^[A-Z0-9^.=-]{1,15}$")
COIN_RE = re.compile(r"^[a-z0-9-]{1,60}$")
INDEX_NAMES = {"^GSPC": "S&P 500", "^DJI": "DOW", "^IXIC": "NASDAQ", "^RUT": "RUSSELL"}


def _get_json(url: str, timeout: float = 10) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def fmt_price(p: float, cur: str = "$") -> str:
    """Board-friendly price: $44,895 / $326.57 / $0.1834 (indexes get no $)."""
    if p >= 1000:
        return f"{cur}{p:,.0f}"
    if p >= 1:
        return f"{cur}{p:,.2f}"
    return f"{cur}{p:.4f}"


def parse_chart(raw: dict[str, Any]) -> dict[str, Any] | None:
    try:
        r = raw["chart"]["result"][0]
        m = r["meta"]
        price = float(m["regularMarketPrice"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    pct = m.get("regularMarketChangePercent")
    if pct is None:                                   # fall back to the previous daily close
        closes = [c for c in ((r.get("indicators") or {}).get("quote") or [{}])[0].get("close") or [] if c]
        prev = closes[-2] if len(closes) >= 2 else None
        pct = (price - prev) / prev * 100 if prev else 0.0
    sym = str(m.get("symbol", "")).upper()
    label = INDEX_NAMES.get(sym, sym.lstrip("^"))
    return {"symbol": sym, "label": label, "price": price, "change_pct": round(float(pct), 2),
            "name": m.get("shortName") or m.get("longName") or sym}


class Markets:
    def __init__(self, ttl: float = TTL):
        self.ttl = ttl
        self._stocks: dict[str, tuple[float, dict | None]] = {}
        self._coins: dict[str, tuple[float, dict | None]] = {}
        self._coin_meta: dict[str, dict[str, str]] = {}   # id -> {symbol, name}
        self._lock = threading.Lock()

    # ---- stocks ----
    def stock(self, symbol: str) -> dict[str, Any] | None:
        symbol = symbol.upper()
        if not STOCK_RE.match(symbol):
            return None
        now = time.time()
        hit = self._stocks.get(symbol)
        if hit and now - hit[0] < self.ttl:
            return hit[1]
        try:
            q = parse_chart(_get_json(f"{YAHOO}/v8/finance/chart/{urllib.parse.quote(symbol)}?range=5d&interval=1d"))
        except Exception:
            if hit:
                return hit[1]               # stale beats nothing
            return None
        self._stocks[symbol] = (now, q)
        return q

    # ---- crypto ----
    def coins(self, ids: list[str]) -> dict[str, dict[str, Any]]:
        """One CoinGecko call for every id that's due, then answers from the cache."""
        ids = [i for i in dict.fromkeys(ids) if COIN_RE.match(i)]
        now = time.time()
        with self._lock:
            due = [i for i in ids if not (i in self._coins and now - self._coins[i][0] < self.ttl)]
            if due:
                # refresh everything we've been asked for recently in the same call
                due = list(dict.fromkeys(due + [k for k, v in self._coins.items() if now - v[0] < 3600]))[:100]
                try:
                    raw = _get_json(f"{GECKO}/simple/price?ids={','.join(due)}&vs_currencies=usd&include_24hr_change=true")
                    for i in due:
                        d = raw.get(i)
                        q = None
                        if d and d.get("usd") is not None:
                            meta = self._coin_meta.get(i, {})
                            q = {"symbol": meta.get("symbol", i[:6]).upper(), "label": meta.get("symbol", i[:6]).upper(),
                                 "price": float(d["usd"]), "change_pct": round(float(d.get("usd_24h_change") or 0), 2),
                                 "name": meta.get("name", i)}
                        self._coins[i] = (now, q)
                except Exception:
                    pass                    # keep whatever we had
        return {i: self._coins[i][1] for i in ids if i in self._coins and self._coins[i][1]}

    def remember_coin(self, coin_id: str, symbol: str, name: str = "") -> None:
        self._coin_meta[coin_id] = {"symbol": symbol.upper()[:8], "name": name}

    # ---- search (for the app's picker) ----
    def search(self, q: str) -> list[dict[str, str]]:
        q = q.strip()[:40]
        if not q:
            return []
        out: list[dict[str, str]] = []
        coins: list[dict[str, str]] = []
        try:
            raw = _get_json(f"{YAHOO}/v1/finance/search?q={urllib.parse.quote(q)}&quotesCount=6&newsCount=0")
            for x in raw.get("quotes") or []:
                if x.get("quoteType") in ("EQUITY", "ETF", "INDEX", "MUTUALFUND") and STOCK_RE.match(str(x.get("symbol", ""))):
                    out.append({"kind": "stock", "id": x["symbol"], "symbol": INDEX_NAMES.get(x["symbol"], x["symbol"].lstrip("^")),
                                "name": x.get("shortname") or x.get("longname") or x["symbol"],
                                "detail": x.get("exchDisp") or x.get("typeDisp") or ""})
        except Exception:
            pass
        try:
            raw = _get_json(f"{GECKO}/search?query={urllib.parse.quote(q)}")
            for c in (raw.get("coins") or [])[:5]:
                if COIN_RE.match(str(c.get("id", ""))) and c.get("market_cap_rank"):   # skip unranked look-alikes
                    self.remember_coin(c["id"], c.get("symbol", ""), c.get("name", ""))
                    coins.append({"kind": "crypto", "id": c["id"], "symbol": str(c.get("symbol", "")).upper()[:8],
                                "name": c.get("name", ""), "detail": f"Crypto #{c['market_cap_rank']}",
                                  "_rank": c["market_cap_rank"]})
        except Exception:
            pass
        top = [c for c in coins if c["_rank"] <= 200]          # big coins first, then stocks, then small coins
        rest = [c for c in coins if c["_rank"] > 200]
        return [{k: v for k, v in x.items() if k != "_rank"} for x in top + out + rest]

    def quotes(self, items: list[dict[str, str]]) -> list[dict[str, Any]]:
        """Items from settings ({kind, id, symbol}) -> quotes, in the same order."""
        for it in items:
            if it.get("kind") == "crypto" and it.get("id") not in self._coin_meta:
                self.remember_coin(it["id"], it.get("symbol") or it["id"])
        coins = self.coins([it["id"] for it in items if it.get("kind") == "crypto"])
        out = []
        for it in items:
            q = coins.get(it["id"]) if it.get("kind") == "crypto" else self.stock(it["id"])
            if q:
                out.append({**q, "kind": it.get("kind"),
                            "price_text": fmt_price(q["price"], "" if q["symbol"].startswith("^") else "$")})
        return out
