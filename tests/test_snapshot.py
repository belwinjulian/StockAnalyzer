"""Tests for the snapshot composition logic.

Mocks both data clients, then verifies:
  - hand-computed market cap = shares × price (CLAUDE.md: each financial
    calculation has a unit test with a hand-computed expected value).
  - disagreement is flagged when EDGAR-derived and yfinance market caps
    differ by more than 5%, and not flagged when within 5%.
  - EDGAR failures fall back to yfinance market cap.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from stock_research.cache import Cache
from stock_research.features import snapshot as snap
from stock_research.models import DataPoint
from stock_research.sources import edgar_client, yfinance_client

FETCHED = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _cache(tmp_path: Path) -> Cache:
    return Cache(db_path=tmp_path / "snap_test.duckdb", clock=lambda: FETCHED)


def _patch_yfinance(monkeypatch: pytest.MonkeyPatch, info: dict, price: float) -> None:
    monkeypatch.setattr(
        yfinance_client,
        "get_info",
        lambda ticker, cache: DataPoint(value=info, source="yfinance", fetched_at=FETCHED),
    )
    monkeypatch.setattr(
        yfinance_client,
        "get_price",
        lambda ticker, cache: DataPoint(value=price, source="yfinance", fetched_at=FETCHED),
    )


def _patch_edgar(monkeypatch: pytest.MonkeyPatch, *, shares: float | None, raise_on_lookup: bool = False) -> None:
    if raise_on_lookup:
        def _raise(*_args, **_kwargs):
            raise edgar_client.EdgarError("not found")

        monkeypatch.setattr(edgar_client, "lookup_cik", _raise)
        return

    monkeypatch.setattr(
        edgar_client,
        "lookup_cik",
        lambda ticker, cache: DataPoint(value=320193, source="EDGAR", fetched_at=FETCHED),
    )
    monkeypatch.setattr(
        edgar_client,
        "get_company_facts",
        lambda cik, cache: DataPoint(value={"facts": {}}, source="EDGAR", fetched_at=FETCHED),
    )
    monkeypatch.setattr(
        edgar_client,
        "latest_shares_outstanding",
        lambda facts: (shares, "2025-06-30") if shares is not None else None,
    )


def test_market_cap_equals_shares_times_price(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Hand-computed: 1,000,000,000 shares × $200.00 = $200,000,000,000
    info = {
        "longName": "Test Co",
        "shortName": "Test",
        "sector": "Tech",
        "industry": "Software",
        "longBusinessSummary": "We test things.",
        "marketCap": 200_000_000_000,
    }
    _patch_yfinance(monkeypatch, info, price=200.00)
    _patch_edgar(monkeypatch, shares=1_000_000_000)

    result = snap.get_snapshot("TEST", _cache(tmp_path))
    assert result.market_cap.value == pytest.approx(200_000_000_000.0)
    assert result.market_cap.source.startswith("EDGAR")
    assert result.market_cap_disagreement is None


def test_disagreement_flagged_when_edgar_diverges_more_than_5pct(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # EDGAR: 1.20B shares × $100 = $120B. yfinance reports $100B → 20% diff.
    info = {"longName": "Test Co", "marketCap": 100_000_000_000}
    _patch_yfinance(monkeypatch, info, price=100.0)
    _patch_edgar(monkeypatch, shares=1_200_000_000)

    result = snap.get_snapshot("TEST", _cache(tmp_path))
    assert result.market_cap_disagreement is not None
    edgar_mc, yf_mc = result.market_cap_disagreement
    assert edgar_mc == pytest.approx(120_000_000_000.0)
    assert yf_mc == pytest.approx(100_000_000_000.0)


def test_no_disagreement_when_within_5pct(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # EDGAR: 1.02B × $100 = $102B vs yfinance $100B → 2% diff.
    info = {"longName": "Test Co", "marketCap": 100_000_000_000}
    _patch_yfinance(monkeypatch, info, price=100.0)
    _patch_edgar(monkeypatch, shares=1_020_000_000)

    result = snap.get_snapshot("TEST", _cache(tmp_path))
    assert result.market_cap_disagreement is None


def test_falls_back_to_yfinance_market_cap_when_edgar_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    info = {"longName": "Foreign Co", "marketCap": 5_000_000_000}
    _patch_yfinance(monkeypatch, info, price=50.0)
    _patch_edgar(monkeypatch, shares=None, raise_on_lookup=True)

    result = snap.get_snapshot("FRN", _cache(tmp_path))
    assert result.market_cap.value == pytest.approx(5_000_000_000.0)
    assert result.market_cap.source == "yfinance"
    assert result.market_cap_disagreement is None
