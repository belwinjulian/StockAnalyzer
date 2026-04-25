"""SEC EDGAR XBRL company facts client.

Two endpoints:
  - https://www.sec.gov/files/company_tickers.json  (ticker → CIK map)
  - https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json

SEC mandates a descriptive User-Agent with contact info
(https://www.sec.gov/os/accessing-edgar-data). We read it from the
SEC_USER_AGENT env var; falls back to a generic one for tests.
"""
from __future__ import annotations

import datetime as _dt
import os
from dataclasses import dataclass
from typing import Any

import httpx

from stock_research.cache import TTL_COMPANY_FACTS, TTL_TICKER_CIK, Cache
from stock_research.concepts import INSTANT_CONCEPTS, ConceptSpec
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


@dataclass(frozen=True)
class AnnualValue:
    """One annual fiscal-year value extracted from XBRL company facts."""
    fiscal_year: int
    value: float
    end_date: str
    accn: str
    filed: str
    taxonomy: str
    tag: str


# Annual filings: 10-K (US filers), 20-F (foreign private issuers), 40-F (Canadian).
_ANNUAL_FORMS = frozenset({"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"})

# Minimum span (days) for a duration record to count as annual. Allows for
# 52/53-week filers and short fiscal-year transitions.
_ANNUAL_MIN_DAYS = 340


def _is_annual_duration(rec: dict[str, Any]) -> bool:
    start = rec.get("start")
    end = rec.get("end")
    if not start or not end:
        return False
    try:
        s = _dt.date.fromisoformat(start)
        e = _dt.date.fromisoformat(end)
    except ValueError:
        return False
    return (e - s).days >= _ANNUAL_MIN_DAYS


def _data_fiscal_year(end_date: str) -> int | None:
    """Best-effort fiscal-year label derived from period-end date.

    Uses the calendar year of the end date — matches the labeling convention
    of nearly all US filers (the FY label = year the fiscal year ends).
    """
    try:
        return int(end_date[:4])
    except (ValueError, TypeError):
        return None


def get_annual_concept_series(
    facts: dict[str, Any], spec: ConceptSpec
) -> list[AnnualValue]:
    """Return annual (fiscal-year) values for a concept, newest fiscal year first.

    Important XBRL quirk: in EDGAR company facts, a record's `fy` field is the
    **parent filing's** fiscal year, not the data point's fiscal year. A 10-K
    for FY2024 carries comparative records from FY2023 and FY2022, all tagged
    fy=2024. So we derive the data fiscal year from the period `end` date and
    filter income/cash-flow records by duration (~1 year).

    Candidate tags are merged: a filer that switched from `Revenues` to
    `RevenueFromContractWithCustomerExcludingAssessedTax` gets a continuous
    series spanning both tags. When multiple records share an end date,
    the most recently filed value wins (restatements override originals).
    """
    facts_root = facts.get("facts", {})
    is_instant = spec.name in INSTANT_CONCEPTS

    candidate_records: list[tuple[str, str, dict[str, Any]]] = []
    for taxonomy, tag in spec.candidates:
        series = (
            facts_root.get(taxonomy, {})
            .get(tag, {})
            .get("units", {})
            .get(spec.unit)
        )
        if not series:
            continue
        for rec in series:
            if rec.get("form", "") not in _ANNUAL_FORMS:
                continue
            if is_instant:
                # Instant concepts are point-in-time; a 10-K reports balance-
                # sheet snapshots only at FY-end dates.
                if rec.get("fp") != "FY":
                    continue
            else:
                if not _is_annual_duration(rec):
                    continue
            candidate_records.append((taxonomy, tag, rec))

    if not candidate_records:
        return []

    # Dedup by `end` date — multiple filings/tags reporting the same period.
    # Latest `filed` wins (restated values > original values).
    by_end: dict[str, tuple[str, str, dict[str, Any]]] = {}
    for taxonomy, tag, rec in candidate_records:
        end = rec.get("end", "")
        if not end:
            continue
        existing = by_end.get(end)
        if existing is None or rec.get("filed", "") > existing[2].get("filed", ""):
            by_end[end] = (taxonomy, tag, rec)

    # Collapse to one value per data fiscal year (handles fiscal-year-end
    # changes where the same FY label could span multiple end dates).
    by_fy: dict[int, AnnualValue] = {}
    for end, (taxonomy, tag, rec) in by_end.items():
        fy = _data_fiscal_year(end)
        if fy is None:
            continue
        candidate = AnnualValue(
            fiscal_year=fy,
            value=float(rec["val"]),
            end_date=end,
            accn=rec.get("accn", ""),
            filed=rec.get("filed", ""),
            taxonomy=taxonomy,
            tag=tag,
        )
        existing = by_fy.get(fy)
        if existing is None or candidate.end_date > existing.end_date:
            by_fy[fy] = candidate

    return sorted(by_fy.values(), key=lambda v: v.fiscal_year, reverse=True)


def company_description(facts: dict[str, Any]) -> str | None:
    """EDGAR company facts carry the entity name but not a free-form description.
    Return the entity name as a minimal description — callers prefer yfinance's
    longBusinessSummary when available.
    """
    name = facts.get("entityName")
    return name if isinstance(name, str) else None


__all__ = [
    "AnnualValue",
    "EdgarError",
    "SOURCE",
    "company_description",
    "get_annual_concept_series",
    "get_company_facts",
    "latest_shares_outstanding",
    "lookup_cik",
]
