"""Tests for the EDGAR client.

Network calls are mocked via pytest-httpx. Verifies:
  - User-Agent header is sent (SEC requirement).
  - ticker → CIK lookup
  - shares-outstanding extraction from the company facts JSON shape.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from pytest_httpx import HTTPXMock

from stock_research.cache import Cache
from stock_research.sources import edgar_client


def _cache(tmp_path: Path) -> Cache:
    return Cache(db_path=tmp_path / "edgar_test.duckdb",
                 clock=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc))


def test_user_agent_header_sent(tmp_path: Path, httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEC_USER_AGENT", "Test User test@example.com")
    httpx_mock.add_response(
        url=edgar_client.TICKER_MAP_URL,
        json={"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}},
    )
    cache = _cache(tmp_path)
    edgar_client.lookup_cik("AAPL", cache)

    request = httpx_mock.get_requests()[0]
    assert request.headers["User-Agent"] == "Test User test@example.com"
    cache.close()


def test_lookup_cik_resolves_ticker(tmp_path: Path, httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=edgar_client.TICKER_MAP_URL,
        json={
            "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
            "1": {"cik_str": 789019, "ticker": "MSFT", "title": "Microsoft Corp"},
        },
    )
    cache = _cache(tmp_path)
    dp = edgar_client.lookup_cik("MSFT", cache)
    assert dp.value == 789019
    cache.close()


def test_lookup_cik_unknown_ticker_raises(tmp_path: Path, httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=edgar_client.TICKER_MAP_URL,
        json={"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}},
    )
    cache = _cache(tmp_path)
    with pytest.raises(edgar_client.EdgarError):
        edgar_client.lookup_cik("ZZZZZZ", cache)
    cache.close()


def test_get_company_facts_404_raises(tmp_path: Path, httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=edgar_client.COMPANY_FACTS_URL.format(cik=999999),
        status_code=404,
    )
    cache = _cache(tmp_path)
    with pytest.raises(edgar_client.EdgarError):
        edgar_client.get_company_facts(999999, cache)
    cache.close()


def test_latest_shares_outstanding_picks_max_end_date() -> None:
    facts = {
        "facts": {
            "dei": {
                "EntityCommonStockSharesOutstanding": {
                    "units": {
                        "shares": [
                            {"end": "2024-09-30", "val": 15_400_000_000},
                            {"end": "2025-06-30", "val": 14_900_000_000},  # latest
                            {"end": "2024-12-31", "val": 15_200_000_000},
                        ]
                    }
                }
            }
        }
    }
    result = edgar_client.latest_shares_outstanding(facts)
    assert result == (14_900_000_000.0, "2025-06-30")


def test_latest_shares_outstanding_falls_back_to_us_gaap() -> None:
    facts = {
        "facts": {
            "us-gaap": {
                "CommonStockSharesOutstanding": {
                    "units": {"shares": [{"end": "2025-03-31", "val": 1_000_000}]}
                }
            }
        }
    }
    result = edgar_client.latest_shares_outstanding(facts)
    assert result == (1_000_000.0, "2025-03-31")


def test_latest_shares_outstanding_returns_none_when_missing() -> None:
    assert edgar_client.latest_shares_outstanding({"facts": {}}) is None
