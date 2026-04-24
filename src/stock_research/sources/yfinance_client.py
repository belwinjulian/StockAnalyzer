"""yfinance-backed data source.

Cache-first: all fetches consult the shared cache before hitting the network.
"""
from __future__ import annotations

from typing import Any

import yfinance as yf

from stock_research.cache import TTL_COMPANY_INFO, TTL_PRICE, Cache
from stock_research.models import DataPoint

SOURCE = "yfinance"

# Keys from yfinance's Ticker.info dict that we care about for the snapshot.
_INFO_KEYS = (
    "shortName",
    "longName",
    "sector",
    "industry",
    "longBusinessSummary",
    "marketCap",
    "sharesOutstanding",
    "currency",
)


class YFinanceError(RuntimeError):
    pass


def _fetch_info(ticker: str) -> dict[str, Any]:
    raw = yf.Ticker(ticker).info
    if not raw or raw.get("quoteType") is None and "longName" not in raw and "shortName" not in raw:
        raise YFinanceError(f"yfinance returned no info for ticker {ticker!r}")
    return {k: raw.get(k) for k in _INFO_KEYS}


def get_info(ticker: str, cache: Cache) -> DataPoint[dict[str, Any]]:
    key = f"yf:info:{ticker.upper()}"
    cached = cache.get(key)
    if cached is not None:
        payload, fetched_at = cached
        return DataPoint(value=payload, source=SOURCE, fetched_at=fetched_at)
    payload = _fetch_info(ticker)
    fetched_at = cache.put(key, SOURCE, payload, TTL_COMPANY_INFO)
    return DataPoint(value=payload, source=SOURCE, fetched_at=fetched_at)


def _fetch_price(ticker: str) -> float:
    t = yf.Ticker(ticker)
    fast = getattr(t, "fast_info", None)
    if fast is not None:
        price = fast.get("last_price") if isinstance(fast, dict) else getattr(fast, "last_price", None)
        if price is not None:
            return float(price)
    # Fallback: recent history close.
    hist = t.history(period="1d")
    if hist.empty:
        raise YFinanceError(f"yfinance returned no price for ticker {ticker!r}")
    return float(hist["Close"].iloc[-1])


def get_price(ticker: str, cache: Cache) -> DataPoint[float]:
    key = f"yf:price:{ticker.upper()}"
    cached = cache.get(key)
    if cached is not None:
        payload, fetched_at = cached
        return DataPoint(value=float(payload), source=SOURCE, fetched_at=fetched_at)
    price = _fetch_price(ticker)
    fetched_at = cache.put(key, SOURCE, price, TTL_PRICE)
    return DataPoint(value=price, source=SOURCE, fetched_at=fetched_at)


__all__ = ["YFinanceError", "get_info", "get_price", "SOURCE"]
