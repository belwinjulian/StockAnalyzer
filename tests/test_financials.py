"""Tests for the annual financials feature.

Every derived metric below has a hand-computed expected value per CLAUDE.md
("each financial calculation has a unit test with a hand-computed expected
value -- otherwise I won't trust my own tool").

Test data is a synthetic 2-year company:

  FY2023:
    Revenue=1000  COGS=600  GrossProfit=400  OpInc=200  Pretax=180  Tax=36  NI=144
    Equity=800   LTDebt=200  STDebt=50  Cash=100
    OCF=180  CapEx=60

  FY2024:
    Revenue=1100 COGS=660  GrossProfit=440  OpInc=240  Pretax=220  Tax=44  NI=176
    Equity=900   LTDebt=180  STDebt=40  Cash=120
    OCF=220  CapEx=80
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest  # noqa: F401  # used by fixture/parametrize and pytest.approx

from stock_research.features import financials


def _record(fy: int, val: float, end: str, tag: str = "x") -> dict:
    """Build an XBRL-shaped record. `start` is set to ~1 year before `end`
    so duration-concept filters treat this as an annual record."""
    end_d = datetime.fromisoformat(end).date()
    start = end_d.replace(year=end_d.year - 1).isoformat()
    return {
        "fy": fy, "fp": "FY", "form": "10-K", "val": val,
        "start": start, "end": end,
        "filed": f"{fy + 1}-01-30", "accn": f"{tag}-{fy}",
    }


def _facts() -> dict:
    """Build a minimal company-facts dict covering all concepts we use."""
    def usd(records: list[dict]) -> dict:
        return {"units": {"USD": records}}

    rev = [_record(2023, 1000, "2023-12-31"), _record(2024, 1100, "2024-12-31")]
    cogs = [_record(2023, 600, "2023-12-31"), _record(2024, 660, "2024-12-31")]
    gp = [_record(2023, 400, "2023-12-31"), _record(2024, 440, "2024-12-31")]
    op_inc = [_record(2023, 200, "2023-12-31"), _record(2024, 240, "2024-12-31")]
    pretax = [_record(2023, 180, "2023-12-31"), _record(2024, 220, "2024-12-31")]
    tax = [_record(2023, 36, "2023-12-31"), _record(2024, 44, "2024-12-31")]
    ni = [_record(2023, 144, "2023-12-31"), _record(2024, 176, "2024-12-31")]
    equity = [_record(2023, 800, "2023-12-31"), _record(2024, 900, "2024-12-31")]
    ltd = [_record(2023, 200, "2023-12-31"), _record(2024, 180, "2024-12-31")]
    std = [_record(2023, 50, "2023-12-31"), _record(2024, 40, "2024-12-31")]
    cash = [_record(2023, 100, "2023-12-31"), _record(2024, 120, "2024-12-31")]
    ocf = [_record(2023, 180, "2023-12-31"), _record(2024, 220, "2024-12-31")]
    capex = [_record(2023, 60, "2023-12-31"), _record(2024, 80, "2024-12-31")]

    return {
        "facts": {
            "us-gaap": {
                "Revenues": usd(rev),
                "CostOfRevenue": usd(cogs),
                "GrossProfit": usd(gp),
                "OperatingIncomeLoss": usd(op_inc),
                # Pretax: spec uses the long taxonomy tag.
                "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest":
                    usd(pretax),
                "IncomeTaxExpenseBenefit": usd(tax),
                "NetIncomeLoss": usd(ni),
                "Assets": usd([_record(2023, 1500, "2023-12-31"), _record(2024, 1600, "2024-12-31")]),
                "AssetsCurrent": usd([_record(2023, 600, "2023-12-31"), _record(2024, 700, "2024-12-31")]),
                "CashAndCashEquivalentsAtCarryingValue": usd(cash),
                "Liabilities": usd([_record(2023, 700, "2023-12-31"), _record(2024, 700, "2024-12-31")]),
                "LiabilitiesCurrent": usd([_record(2023, 300, "2023-12-31"), _record(2024, 320, "2024-12-31")]),
                "LongTermDebtNoncurrent": usd(ltd),
                "DebtCurrent": usd(std),
                "StockholdersEquity": usd(equity),
                "NetCashProvidedByUsedInOperatingActivities": usd(ocf),
                "NetCashProvidedByUsedInInvestingActivities":
                    usd([_record(2023, -100, "2023-12-31"), _record(2024, -120, "2024-12-31")]),
                "NetCashProvidedByUsedInFinancingActivities":
                    usd([_record(2023, -50, "2023-12-31"), _record(2024, -60, "2024-12-31")]),
                "PaymentsToAcquirePropertyPlantAndEquipment": usd(capex),
            }
        }
    }


@pytest.fixture
def fin() -> financials.AnnualFinancials:
    return financials.build_from_facts(
        "TEST", _facts(), datetime(2026, 1, 1, tzinfo=timezone.utc)
    )


def test_fiscal_years_newest_first(fin: financials.AnnualFinancials) -> None:
    assert fin.fiscal_years == [2024, 2023]


def test_income_statement_loads_revenue(fin: financials.AnnualFinancials) -> None:
    rev = fin.income_statement["Revenue"]
    assert rev.values == {2023: 1000.0, 2024: 1100.0}
    assert rev.tag == "Revenues"


def test_gross_margin_handcomputed(fin: financials.AnnualFinancials) -> None:
    # FY2024: 440 / 1100 = 0.40
    # FY2023: 400 / 1000 = 0.40
    gm = fin.derived["Gross margin"].values
    assert gm[2024] == pytest.approx(0.40)
    assert gm[2023] == pytest.approx(0.40)


def test_operating_margin_handcomputed(fin: financials.AnnualFinancials) -> None:
    # FY2024: 240 / 1100 ≈ 0.21818...
    # FY2023: 200 / 1000 = 0.20
    om = fin.derived["Operating margin"].values
    assert om[2024] == pytest.approx(240 / 1100)
    assert om[2023] == pytest.approx(0.20)


def test_net_margin_handcomputed(fin: financials.AnnualFinancials) -> None:
    # FY2024: 176 / 1100 = 0.16
    # FY2023: 144 / 1000 = 0.144
    nm = fin.derived["Net margin"].values
    assert nm[2024] == pytest.approx(0.16)
    assert nm[2023] == pytest.approx(0.144)


def test_roe_uses_average_equity(fin: financials.AnnualFinancials) -> None:
    # FY2024 ROE: 176 / avg(900, 800) = 176 / 850 ≈ 0.20706
    roe = fin.derived["ROE"].values
    assert roe[2024] == pytest.approx(176 / 850)
    # FY2023: equity_2022 missing → no ROE
    assert 2023 not in roe


def test_roic_handcomputed(fin: financials.AnnualFinancials) -> None:
    # FY2024:
    #   ETR = 44 / 220 = 0.20
    #   NOPAT = 240 × (1 - 0.20) = 192
    #   IC_2024 = 900 + 180 + 40 - 120 = 1000
    #   IC_2023 = 800 + 200 + 50 - 100 = 950
    #   Avg IC = 975
    #   ROIC = 192 / 975 ≈ 0.196923
    roic = fin.derived["ROIC"].values
    assert roic[2024] == pytest.approx(192 / 975)
    assert 2023 not in roic  # IC_2022 missing


def test_free_cash_flow_handcomputed(fin: financials.AnnualFinancials) -> None:
    # FY2024: 220 - 80 = 140
    # FY2023: 180 - 60 = 120
    fcf = fin.derived["Free cash flow"].values
    assert fcf[2024] == pytest.approx(140.0)
    assert fcf[2023] == pytest.approx(120.0)


def test_debt_to_equity_handcomputed(fin: financials.AnnualFinancials) -> None:
    # FY2024: (180 + 40) / 900 ≈ 0.24444
    # FY2023: (200 + 50) / 800 = 0.3125
    de = fin.derived["Debt / equity"].values
    assert de[2024] == pytest.approx(220 / 900)
    assert de[2023] == pytest.approx(0.3125)


def test_missing_concept_yields_empty_series() -> None:
    fin = financials.build_from_facts(
        "EMPTY", {"facts": {}}, datetime(2026, 1, 1, tzinfo=timezone.utc)
    )
    assert fin.fiscal_years == []
    assert fin.income_statement["Revenue"].values == {}
    assert fin.derived["Gross margin"].values == {}


def test_gross_margin_falls_back_to_revenue_minus_cogs() -> None:
    # No GrossProfit tag, but Revenue and COGS present.
    facts = {
        "facts": {
            "us-gaap": {
                "Revenues": {"units": {"USD": [_record(2024, 500, "2024-12-31")]}},
                "CostOfRevenue": {"units": {"USD": [_record(2024, 300, "2024-12-31")]}},
            }
        }
    }
    fin = financials.build_from_facts(
        "TEST", facts, datetime(2026, 1, 1, tzinfo=timezone.utc)
    )
    # (500 - 300) / 500 = 0.40
    assert fin.derived["Gross margin"].values[2024] == pytest.approx(0.40)
