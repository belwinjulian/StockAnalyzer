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


# ---------- get_annual_concept_series ----------

from datetime import datetime  # noqa: E402

from stock_research.concepts import REVENUE  # noqa: E402


def _make_facts(records_by_tag: dict[str, list[dict]]) -> dict:
    """Build a minimal company-facts shape under us-gaap / USD."""
    return {
        "facts": {
            "us-gaap": {
                tag: {"units": {"USD": records}} for tag, records in records_by_tag.items()
            }
        }
    }


def _annual(fy_filing: int, val: float, end: str, *, form: str = "10-K",
            filed: str | None = None, accn: str | None = None) -> dict:
    """Build an annual-duration record. start = end − ~1 year."""
    end_d = datetime.fromisoformat(end).date()
    start = (end_d.replace(year=end_d.year - 1)).isoformat()
    return {
        "fy": fy_filing,
        "fp": "FY",
        "form": form,
        "val": val,
        "start": start,
        "end": end,
        "filed": filed or f"{end_d.year}-11-01",
        "accn": accn or f"a-{end_d.year}",
    }


def test_get_annual_concept_series_extracts_annual_duration_records() -> None:
    facts = _make_facts({
        "Revenues": [
            _annual(2024, 100, "2024-09-30"),
            _annual(2023, 90, "2023-09-30"),
            # Quarterly record — short duration, must be filtered out.
            {"fy": 2024, "fp": "Q1", "form": "10-Q", "val": 25,
             "start": "2024-07-01", "end": "2024-09-30",
             "filed": "2024-11-01", "accn": "q-2024"},
        ]
    })
    result = edgar_client.get_annual_concept_series(facts, REVENUE)
    assert [v.fiscal_year for v in result] == [2024, 2023]
    assert [v.value for v in result] == [100.0, 90.0]
    assert all(v.tag == "Revenues" for v in result)


def test_get_annual_concept_series_dedups_by_latest_filed_per_end_date() -> None:
    facts = _make_facts({
        "Revenues": [
            _annual(2023, 90, "2023-09-30",
                    form="10-K", filed="2023-10-30", accn="a-2023"),
            # Restated value in a 10-K/A filed later — should win.
            _annual(2023, 88, "2023-09-30",
                    form="10-K/A", filed="2024-03-15", accn="a-2023-amend"),
        ]
    })
    result = edgar_client.get_annual_concept_series(facts, REVENUE)
    assert len(result) == 1
    assert result[0].value == 88.0
    assert result[0].accn == "a-2023-amend"


def test_get_annual_concept_series_merges_across_candidate_tags() -> None:
    # Filer switched from Revenues (pre-ASC 606) to the new ASC 606 tag.
    # Both candidates should be merged into one continuous series.
    facts = _make_facts({
        "Revenues": [_annual(2017, 200, "2017-09-30")],
        "RevenueFromContractWithCustomerExcludingAssessedTax": [
            _annual(2024, 400, "2024-09-30"),
            _annual(2023, 380, "2023-09-30"),
        ],
    })
    result = edgar_client.get_annual_concept_series(facts, REVENUE)
    assert [v.fiscal_year for v in result] == [2024, 2023, 2017]
    assert [v.value for v in result] == [400.0, 380.0, 200.0]
    # The 2017 entry comes from the older tag; the others from the new tag.
    by_fy = {v.fiscal_year: v.tag for v in result}
    assert by_fy[2017] == "Revenues"
    assert by_fy[2024] == "RevenueFromContractWithCustomerExcludingAssessedTax"


def test_get_annual_concept_series_uses_end_date_for_fiscal_year_label() -> None:
    # Critical regression test: parent-filing fy and data fy diverge for
    # comparative-period records inside a single 10-K.
    facts = _make_facts({
        "Revenues": [
            # All three records are tagged fy=2024 (parent filing year),
            # but represent FY2024, FY2023, and FY2022 data.
            _annual(2024, 110, "2024-09-30"),
            _annual(2024, 100, "2023-09-30"),
            _annual(2024, 90, "2022-09-30"),
        ]
    })
    result = edgar_client.get_annual_concept_series(facts, REVENUE)
    assert [v.fiscal_year for v in result] == [2024, 2023, 2022]
    assert [v.value for v in result] == [110.0, 100.0, 90.0]


def test_get_annual_concept_series_returns_empty_when_no_data() -> None:
    assert edgar_client.get_annual_concept_series({"facts": {}}, REVENUE) == []
