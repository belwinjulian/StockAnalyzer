"""Feature 2 (slice 2a): annual financial statements + derived metrics.

Source: SEC EDGAR XBRL company facts (authoritative). yfinance is not used
here — for IS/BS/CF, EDGAR is the source of truth and we want every number
to trace to a 10-K filing.

Derived metric formulas:
  - Gross margin     = GrossProfit / Revenue  (or (Rev - COGS) / Rev fallback)
  - Operating margin = OperatingIncome / Revenue
  - Net margin       = NetIncome / Revenue
  - ROE              = NetIncome_t / avg(Equity_t, Equity_{t-1})
  - ROIC             = NOPAT / avg(InvestedCapital_t, InvestedCapital_{t-1})
                       NOPAT = OperatingIncome × (1 - effective tax rate)
                       InvestedCapital = Equity + LT debt + ST debt − Cash
  - FCF              = OCF − CapEx
  - Debt/Equity      = (LT debt + ST debt) / Equity

Sources for formulas: Damodaran "Investment Valuation" (3e) chs. 9, 12;
Greenwald "Value Investing" ch. 4 (ROIC framing).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from stock_research.cache import Cache
from stock_research.concepts import (
    BALANCE_SHEET_CONCEPTS,
    CASH_FLOW_CONCEPTS,
    INCOME_STATEMENT_CONCEPTS,
    ConceptSpec,
)
from stock_research.sources import edgar_client

MAX_YEARS = 5


@dataclass(frozen=True)
class FinancialSeries:
    """Annual values for one concept, keyed by fiscal year."""
    concept: str
    values: dict[int, float] = field(default_factory=dict)
    end_dates: dict[int, str] = field(default_factory=dict)
    tag: str | None = None  # which XBRL tag matched, None if not reported

    def get(self, fy: int) -> float | None:
        return self.values.get(fy)


@dataclass(frozen=True)
class AnnualFinancials:
    ticker: str
    fiscal_years: list[int]  # newest first
    income_statement: dict[str, FinancialSeries]
    balance_sheet: dict[str, FinancialSeries]
    cash_flow: dict[str, FinancialSeries]
    derived: dict[str, FinancialSeries]
    fetched_at: datetime


def _load_concept(facts: dict, spec: ConceptSpec) -> FinancialSeries:
    rows = edgar_client.get_annual_concept_series(facts, spec)
    if not rows:
        return FinancialSeries(concept=spec.name)
    return FinancialSeries(
        concept=spec.name,
        values={r.fiscal_year: r.value for r in rows},
        end_dates={r.fiscal_year: r.end_date for r in rows},
        tag=rows[0].tag,
    )


def _load_section(facts: dict, specs: tuple[ConceptSpec, ...]) -> dict[str, FinancialSeries]:
    return {spec.name: _load_concept(facts, spec) for spec in specs}


def _select_fiscal_years(*sections: dict[str, FinancialSeries]) -> list[int]:
    """Union of FYs across all sections, sorted descending, capped at MAX_YEARS."""
    years: set[int] = set()
    for section in sections:
        for series in section.values():
            years.update(series.values.keys())
    return sorted(years, reverse=True)[:MAX_YEARS]


def _avg(a: float | None, b: float | None) -> float | None:
    """Average of two values; returns None if either is missing."""
    if a is None or b is None:
        return None
    return (a + b) / 2.0


def _safe_div(num: float | None, den: float | None) -> float | None:
    if num is None or den is None or den == 0:
        return None
    return num / den


def _compute_derived(
    is_: dict[str, FinancialSeries],
    bs: dict[str, FinancialSeries],
    cf: dict[str, FinancialSeries],
    fiscal_years: list[int],
) -> dict[str, FinancialSeries]:
    revenue = is_["Revenue"]
    cogs = is_["Cost of revenue"]
    gross_profit = is_["Gross profit"]
    operating_income = is_["Operating income"]
    pretax = is_["Pretax income"]
    tax_expense = is_["Income tax expense"]
    net_income = is_["Net income"]
    equity = bs["Stockholders' equity"]
    lt_debt = bs["Long-term debt"]
    st_debt = bs["Short-term debt"]
    cash = bs["Cash & equivalents"]
    ocf = cf["Operating cash flow"]
    capex = cf["CapEx"]

    gross_margin: dict[int, float] = {}
    operating_margin: dict[int, float] = {}
    net_margin: dict[int, float] = {}
    roe: dict[int, float] = {}
    roic: dict[int, float] = {}
    fcf: dict[int, float] = {}
    debt_to_equity: dict[int, float] = {}

    for fy in fiscal_years:
        rev = revenue.get(fy)
        gp = gross_profit.get(fy)
        if gp is None:
            cogs_v = cogs.get(fy)
            if rev is not None and cogs_v is not None:
                gp = rev - cogs_v

        gm = _safe_div(gp, rev)
        if gm is not None:
            gross_margin[fy] = gm

        om = _safe_div(operating_income.get(fy), rev)
        if om is not None:
            operating_margin[fy] = om

        nm = _safe_div(net_income.get(fy), rev)
        if nm is not None:
            net_margin[fy] = nm

        # ROE: needs t and t-1 equity for averaging.
        eq_t = equity.get(fy)
        eq_t1 = equity.get(fy - 1)
        avg_equity = _avg(eq_t, eq_t1)
        roe_v = _safe_div(net_income.get(fy), avg_equity)
        if roe_v is not None:
            roe[fy] = roe_v

        # NOPAT: OperatingIncome × (1 - effective tax rate).
        op_inc = operating_income.get(fy)
        pretax_v = pretax.get(fy)
        tax_v = tax_expense.get(fy)
        if op_inc is not None and pretax_v is not None and tax_v is not None and pretax_v > 0:
            etr = max(0.0, min(0.5, tax_v / pretax_v))  # clamp to a sane band
            nopat = op_inc * (1.0 - etr)
        else:
            nopat = None

        def _ic(year: int) -> float | None:
            e = equity.get(year)
            ltd = lt_debt.get(year) or 0.0
            std = st_debt.get(year) or 0.0
            c = cash.get(year) or 0.0
            if e is None:
                return None
            return e + ltd + std - c

        avg_ic = _avg(_ic(fy), _ic(fy - 1))
        roic_v = _safe_div(nopat, avg_ic)
        if roic_v is not None:
            roic[fy] = roic_v

        ocf_v = ocf.get(fy)
        capex_v = capex.get(fy)
        if ocf_v is not None and capex_v is not None:
            # CapEx is reported as a positive outflow in the cash flow statement.
            fcf[fy] = ocf_v - capex_v

        eq_v = equity.get(fy)
        debt_total = (lt_debt.get(fy) or 0.0) + (st_debt.get(fy) or 0.0)
        de = _safe_div(debt_total, eq_v)
        if de is not None:
            debt_to_equity[fy] = de

    return {
        "Gross margin": FinancialSeries(concept="Gross margin", values=gross_margin),
        "Operating margin": FinancialSeries(concept="Operating margin", values=operating_margin),
        "Net margin": FinancialSeries(concept="Net margin", values=net_margin),
        "ROE": FinancialSeries(concept="ROE", values=roe),
        "ROIC": FinancialSeries(concept="ROIC", values=roic),
        "Free cash flow": FinancialSeries(concept="Free cash flow", values=fcf),
        "Debt / equity": FinancialSeries(concept="Debt / equity", values=debt_to_equity),
    }


def build_from_facts(ticker: str, facts: dict, fetched_at: datetime) -> AnnualFinancials:
    """Pure function — no I/O. Useful for tests."""
    is_ = _load_section(facts, INCOME_STATEMENT_CONCEPTS)
    bs = _load_section(facts, BALANCE_SHEET_CONCEPTS)
    cf = _load_section(facts, CASH_FLOW_CONCEPTS)
    fiscal_years = _select_fiscal_years(is_, bs, cf)
    derived = _compute_derived(is_, bs, cf, fiscal_years)
    return AnnualFinancials(
        ticker=ticker.upper(),
        fiscal_years=fiscal_years,
        income_statement=is_,
        balance_sheet=bs,
        cash_flow=cf,
        derived=derived,
        fetched_at=fetched_at,
    )


def get_annual_financials(ticker: str, cache: Cache) -> AnnualFinancials:
    """Fetch + parse annual financials for `ticker`.

    Raises EdgarError if the ticker has no SEC filings (foreign issuer, ETF).
    """
    cik_dp = edgar_client.lookup_cik(ticker, cache)
    facts_dp = edgar_client.get_company_facts(cik_dp.value, cache)
    return build_from_facts(ticker, facts_dp.value, facts_dp.fetched_at)


__all__ = [
    "AnnualFinancials",
    "FinancialSeries",
    "MAX_YEARS",
    "build_from_facts",
    "get_annual_financials",
]
