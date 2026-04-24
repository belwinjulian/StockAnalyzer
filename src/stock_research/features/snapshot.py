"""Feature 1: ticker → company snapshot.

Composes yfinance + EDGAR. Per CLAUDE.md, prefer EDGAR-derived values when
they disagree with yfinance, and surface the disagreement to the user.
"""
from __future__ import annotations

from stock_research.cache import Cache
from stock_research.models import CompanySnapshot, DataPoint
from stock_research.sources import edgar_client, yfinance_client

DISAGREEMENT_THRESHOLD = 0.05  # 5%


def _pick_name(yf_info: dict) -> str | None:
    return yf_info.get("longName") or yf_info.get("shortName")


def get_snapshot(ticker: str, cache: Cache) -> CompanySnapshot:
    """Build a CompanySnapshot for `ticker`.

    Raises whatever the underlying clients raise; the UI is responsible for
    rendering the error.
    """
    ticker = ticker.upper().strip()
    if not ticker:
        raise ValueError("ticker is empty")

    yf_info_dp = yfinance_client.get_info(ticker, cache)
    yf_info = yf_info_dp.value
    yf_price_dp = yfinance_client.get_price(ticker, cache)

    name = _pick_name(yf_info)
    if not name:
        raise yfinance_client.YFinanceError(f"no company name for {ticker!r}")

    name_dp: DataPoint[str] = DataPoint(
        value=name, source=yf_info_dp.source, fetched_at=yf_info_dp.fetched_at
    )
    sector_dp: DataPoint[str | None] = DataPoint(
        value=yf_info.get("sector"), source=yf_info_dp.source, fetched_at=yf_info_dp.fetched_at
    )
    industry_dp: DataPoint[str | None] = DataPoint(
        value=yf_info.get("industry"), source=yf_info_dp.source, fetched_at=yf_info_dp.fetched_at
    )
    description_dp: DataPoint[str | None] = DataPoint(
        value=yf_info.get("longBusinessSummary"),
        source=yf_info_dp.source,
        fetched_at=yf_info_dp.fetched_at,
    )

    yf_market_cap = yf_info.get("marketCap")

    # EDGAR-derived market cap = shares outstanding × price.
    edgar_market_cap: float | None = None
    edgar_fetched_at = None
    try:
        cik_dp = edgar_client.lookup_cik(ticker, cache)
        facts_dp = edgar_client.get_company_facts(cik_dp.value, cache)
        shares = edgar_client.latest_shares_outstanding(facts_dp.value)
        if shares is not None:
            edgar_market_cap = shares[0] * yf_price_dp.value
            edgar_fetched_at = facts_dp.fetched_at
    except edgar_client.EdgarError:
        # EDGAR lookup failed (foreign issuer, ETF, etc.). Fall back to yfinance.
        edgar_market_cap = None

    disagreement: tuple[float, float] | None = None
    if edgar_market_cap is not None and yf_market_cap:
        rel_diff = abs(edgar_market_cap - yf_market_cap) / max(yf_market_cap, 1.0)
        if rel_diff > DISAGREEMENT_THRESHOLD:
            disagreement = (float(edgar_market_cap), float(yf_market_cap))

    if edgar_market_cap is not None:
        market_cap_dp: DataPoint[float] = DataPoint(
            value=float(edgar_market_cap),
            source="EDGAR (shares) × yfinance (price)",
            fetched_at=edgar_fetched_at or yf_price_dp.fetched_at,
        )
    elif yf_market_cap:
        market_cap_dp = DataPoint(
            value=float(yf_market_cap),
            source=yfinance_client.SOURCE,
            fetched_at=yf_info_dp.fetched_at,
        )
    else:
        raise yfinance_client.YFinanceError(f"no market cap available for {ticker!r}")

    return CompanySnapshot(
        ticker=ticker,
        name=name_dp,
        sector=sector_dp,
        industry=industry_dp,
        description=description_dp,
        price=yf_price_dp,
        market_cap=market_cap_dp,
        market_cap_disagreement=disagreement,
    )


__all__ = ["get_snapshot", "DISAGREEMENT_THRESHOLD"]
