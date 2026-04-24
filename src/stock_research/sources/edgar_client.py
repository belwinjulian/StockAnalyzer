"""SEC EDGAR XBRL company facts client.

Two endpoints:
  - https://www.sec.gov/files/company_tickers.json  (ticker → CIK map)
  - https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json

SEC mandates a descriptive User-Agent with contact info
(https://www.sec.gov/os/accessing-edgar-data). We read it from the
SEC_USER_AGENT env var; falls back to a generic one for tests.
"""
from __future__ import annotations

import os
from typing import Any

import httpx

from stock_research.cache import TTL_COMPANY_FACTS, TTL_TICKER_CIK, Cache
from stock_research.models import DataPoint

SOURCE = "EDGAR"
TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"


class EdgarError(RuntimeError):
    pass


def _user_agent() -> str:
    ua = os.environ.get("SEC_USER_AGENT", "").strip()
    if not ua:
        # Reasonable default so a fresh clone works; override via env in practice.
        ua = "StockResearch Personal Tool contact@example.com"
    return ua


def _client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": _user_agent(), "Accept": "application/json"},
        timeout=15.0,
    )


def lookup_cik(ticker: str, cache: Cache) -> DataPoint[int]:
    """Resolve ticker to CIK using SEC's company_tickers.json map."""
    key = "edgar:ticker_map"
    cached = cache.get(key)
    if cached is not None:
        table, fetched_at = cached
    else:
        with _client() as client:
            resp = client.get(TICKER_MAP_URL)
            resp.raise_for_status()
            table = resp.json()
        fetched_at = cache.put(key, SOURCE, table, TTL_TICKER_CIK)

    target = ticker.upper()
    for entry in table.values():
        if entry.get("ticker", "").upper() == target:
            return DataPoint(value=int(entry["cik_str"]), source=SOURCE, fetched_at=fetched_at)
    raise EdgarError(f"ticker {ticker!r} not found in SEC company_tickers map")


def get_company_facts(cik: int, cache: Cache) -> DataPoint[dict[str, Any]]:
    key = f"edgar:facts:{cik}"
    cached = cache.get(key)
    if cached is not None:
        payload, fetched_at = cached
        return DataPoint(value=payload, source=SOURCE, fetched_at=fetched_at)
    url = COMPANY_FACTS_URL.format(cik=cik)
    with _client() as client:
        resp = client.get(url)
        if resp.status_code == 404:
            raise EdgarError(f"no EDGAR company facts for CIK {cik}")
        resp.raise_for_status()
        payload = resp.json()
    fetched_at = cache.put(key, SOURCE, payload, TTL_COMPANY_FACTS)
    return DataPoint(value=payload, source=SOURCE, fetched_at=fetched_at)


def latest_shares_outstanding(facts: dict[str, Any]) -> tuple[float, str] | None:
    """Return (value, end_date) for the most recent shares-outstanding fact,
    or None if the filer doesn't report it.

    Tries dei:EntityCommonStockSharesOutstanding first (reported on most 10-K/10-Q
    cover pages), falls back to us-gaap:CommonStockSharesOutstanding.
    """
    candidates = [
        ("dei", "EntityCommonStockSharesOutstanding"),
        ("us-gaap", "CommonStockSharesOutstanding"),
    ]
    for taxonomy, tag in candidates:
        series = (
            facts.get("facts", {}).get(taxonomy, {}).get(tag, {}).get("units", {}).get("shares")
        )
        if not series:
            continue
        latest = max(series, key=lambda r: r.get("end", ""))
        return float(latest["val"]), latest.get("end", "")
    return None


def company_description(facts: dict[str, Any]) -> str | None:
    """EDGAR company facts carry the entity name but not a free-form description.
    Return the entity name as a minimal description — callers prefer yfinance's
    longBusinessSummary when available.
    """
    name = facts.get("entityName")
    return name if isinstance(name, str) else None


__all__ = [
    "EdgarError",
    "SOURCE",
    "lookup_cik",
    "get_company_facts",
    "latest_shares_outstanding",
    "company_description",
]
