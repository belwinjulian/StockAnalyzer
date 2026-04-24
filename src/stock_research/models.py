"""Data models for the stock research tool.

Every value the app displays is wrapped in a DataPoint carrying its source
and fetch time, so the UI can render "where did this number come from?"
tooltips per CLAUDE.md ("Show the user where each number came from").
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Generic, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class DataPoint(Generic[T]):
    value: T
    source: str
    fetched_at: datetime

    def tooltip(self) -> str:
        ts = self.fetched_at.strftime("%Y-%m-%d %H:%M:%S UTC")
        return f"source: {self.source} · fetched {ts}"


@dataclass(frozen=True)
class CompanySnapshot:
    ticker: str
    name: DataPoint[str]
    sector: DataPoint[str | None]
    industry: DataPoint[str | None]
    description: DataPoint[str | None]
    price: DataPoint[float]
    market_cap: DataPoint[float]
    # Set when yfinance's reported market cap and the EDGAR-derived one
    # disagree by more than 5%. None means "no disagreement or no EDGAR value".
    market_cap_disagreement: tuple[float, float] | None = None

    def to_display_dict(self) -> dict[str, Any]:
        return {
            "ticker": self.ticker,
            "name": self.name.value,
            "sector": self.sector.value,
            "industry": self.industry.value,
            "price": self.price.value,
            "market_cap": self.market_cap.value,
            "description": self.description.value,
        }
