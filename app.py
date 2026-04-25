"""Streamlit entry point for the stock research dashboard.

Run: `uv run streamlit run app.py`
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

# Allow `import stock_research` when running `streamlit run app.py` from the repo root.
_SRC = Path(__file__).parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

load_dotenv()

from stock_research.cache import Cache  # noqa: E402
from stock_research.features.financials import (  # noqa: E402
    AnnualFinancials,
    FinancialSeries,
    get_annual_financials,
)
from stock_research.features.snapshot import get_snapshot  # noqa: E402
from stock_research.models import CompanySnapshot  # noqa: E402
from stock_research.sources.edgar_client import EdgarError  # noqa: E402

st.set_page_config(page_title="Stock Research", layout="wide")

YOY_FLAG_THRESHOLD = 0.20  # color cells when |YoY %| > 20%

# Concepts displayed as ratios/percentages rather than dollars.
_PERCENT_DERIVED = frozenset({"Gross margin", "Operating margin", "Net margin", "ROE", "ROIC"})
_RATIO_DERIVED = frozenset({"Debt / equity"})


@st.cache_resource
def _cache() -> Cache:
    return Cache()


def _format_usd(v: float) -> str:
    sign = "-" if v < 0 else ""
    a = abs(v)
    for unit, scale in (("T", 1e12), ("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if a >= scale:
            return f"{sign}${a / scale:,.2f}{unit}"
    return f"{sign}${a:,.0f}"


def _format_pct(v: float) -> str:
    return f"{v * 100:,.1f}%"


def _format_ratio(v: float) -> str:
    return f"{v:,.2f}x"


# ---------------- Snapshot tab ----------------


def _render_snapshot(snapshot: CompanySnapshot) -> None:
    st.subheader(f"{snapshot.name.value} ({snapshot.ticker})")
    sector = snapshot.sector.value or "—"
    industry = snapshot.industry.value or "—"
    st.caption(f"{sector} · {industry}")

    col_price, col_mcap = st.columns(2)
    col_price.metric(
        "Price",
        f"${snapshot.price.value:,.2f}",
        help=snapshot.price.tooltip(),
    )
    col_mcap.metric(
        "Market Cap",
        _format_usd(snapshot.market_cap.value),
        help=snapshot.market_cap.tooltip(),
    )

    if snapshot.market_cap_disagreement is not None:
        edgar_mc, yf_mc = snapshot.market_cap_disagreement
        st.warning(
            "Market cap sources disagree by >5%: "
            f"EDGAR-derived = {_format_usd(edgar_mc)}, "
            f"yfinance = {_format_usd(yf_mc)}. "
            "Per project policy, the EDGAR-derived value is shown above."
        )

    desc = snapshot.description.value
    if desc:
        with st.expander("Business description", expanded=True):
            st.write(desc)
            st.caption(snapshot.description.tooltip())
    else:
        st.info("No business description available.")


# ---------------- Financials tab ----------------


def _format_for_concept(concept: str, derived: bool) -> callable:
    """Pick a formatter based on which section/concept this row is in."""
    if derived:
        if concept in _PERCENT_DERIVED:
            return _format_pct
        if concept in _RATIO_DERIVED:
            return _format_ratio
    return _format_usd


def _values_table(
    section: dict[str, FinancialSeries], fiscal_years: list[int], *, derived: bool
) -> pd.DataFrame:
    """Build a values table: rows = concepts, columns = fiscal years."""
    rows: dict[str, dict[str, str]] = {}
    for concept, series in section.items():
        fmt = _format_for_concept(concept, derived)
        row: dict[str, str] = {}
        for fy in fiscal_years:
            v = series.values.get(fy)
            row[f"FY{fy}"] = fmt(v) if v is not None else "—"
        rows[concept] = row
    return pd.DataFrame.from_dict(rows, orient="index")


def _yoy_table(
    section: dict[str, FinancialSeries], fiscal_years: list[int]
) -> pd.DataFrame:
    """Build a YoY % change table aligned with the values table."""
    rows: dict[str, dict[str, float | None]] = {}
    for concept, series in section.items():
        row: dict[str, float | None] = {}
        for fy in fiscal_years:
            cur = series.values.get(fy)
            prev = series.values.get(fy - 1)
            if cur is None or prev is None or prev == 0:
                row[f"FY{fy}"] = None
            else:
                row[f"FY{fy}"] = (cur - prev) / abs(prev)
        rows[concept] = row
    return pd.DataFrame.from_dict(rows, orient="index")


def _style_yoy(df: pd.DataFrame) -> pd.io.formats.style.Styler:
    """Color cells where |YoY| > threshold; format as percent."""
    def _color(v):
        if pd.isna(v):
            return ""
        if abs(v) >= YOY_FLAG_THRESHOLD:
            # Force dark text — Streamlit dark mode otherwise leaves the value
            # white-on-light and unreadable.
            return "background-color: #fde68a; color: #111827; font-weight: 700;"
        return ""

    def _fmt(v):
        return "—" if pd.isna(v) else f"{v * 100:+.1f}%"

    # Styler.applymap was removed in pandas 2.2; use Styler.map instead.
    return df.style.map(_color).format(_fmt)


def _render_section(
    title: str,
    section: dict[str, FinancialSeries],
    fiscal_years: list[int],
    *,
    derived: bool = False,
) -> None:
    st.markdown(f"#### {title}")
    if not fiscal_years:
        st.info("No annual data available from EDGAR for this filer.")
        return
    values_df = _values_table(section, fiscal_years, derived=derived)
    st.dataframe(values_df, use_container_width=True)
    yoy_df = _yoy_table(section, fiscal_years)
    # Drop rows that are all NaN (no YoY computable).
    yoy_df = yoy_df.dropna(how="all")
    if not yoy_df.empty:
        with st.expander("YoY % change (cells flagged when |Δ| ≥ 20%)"):
            st.dataframe(_style_yoy(yoy_df), use_container_width=True)


def _render_financials(fin: AnnualFinancials) -> None:
    if not fin.fiscal_years:
        st.warning(
            "EDGAR returned no annual data for this ticker. This is expected for "
            "ETFs, ADRs of foreign filers, and very recent IPOs. Try another ticker."
        )
        return
    st.caption(
        f"Source: SEC EDGAR XBRL company facts · "
        f"fetched {fin.fetched_at.strftime('%Y-%m-%d %H:%M UTC')} · "
        f"{len(fin.fiscal_years)} fiscal year(s) shown"
    )

    is_tab, bs_tab, cf_tab, deriv_tab = st.tabs(
        ["Income statement", "Balance sheet", "Cash flow", "Derived metrics"]
    )
    with is_tab:
        _render_section("Income statement", fin.income_statement, fin.fiscal_years)
    with bs_tab:
        _render_section("Balance sheet", fin.balance_sheet, fin.fiscal_years)
    with cf_tab:
        _render_section("Cash flow", fin.cash_flow, fin.fiscal_years)
    with deriv_tab:
        _render_section("Derived metrics", fin.derived, fin.fiscal_years, derived=True)


# ---------------- main ----------------


def main() -> None:
    st.title("Stock Research")
    st.caption("Personal research dashboard. Data: yfinance + SEC EDGAR.")

    ticker = st.text_input("Ticker", value="", placeholder="e.g. AAPL").strip().upper()
    if not ticker:
        st.info("Enter a ticker to load the dashboard.")
        return

    cache = _cache()

    snapshot: CompanySnapshot | None = None
    snapshot_err: Exception | None = None
    try:
        with st.spinner(f"Fetching snapshot for {ticker}…"):
            snapshot = get_snapshot(ticker, cache)
    except Exception as exc:  # noqa: BLE001 — UI must surface every failure
        snapshot_err = exc

    fin: AnnualFinancials | None = None
    fin_err: Exception | None = None
    try:
        with st.spinner(f"Fetching financials for {ticker}…"):
            fin = get_annual_financials(ticker, cache)
    except EdgarError as exc:
        fin_err = exc
    except Exception as exc:  # noqa: BLE001
        fin_err = exc

    snap_tab, fin_tab = st.tabs(["Snapshot", "Financials"])

    with snap_tab:
        if snapshot is not None:
            _render_snapshot(snapshot)
        else:
            st.error(f"Failed to fetch snapshot: {type(snapshot_err).__name__}: {snapshot_err}")

    with fin_tab:
        if fin is not None:
            _render_financials(fin)
        else:
            st.error(f"Failed to fetch financials: {type(fin_err).__name__}: {fin_err}")


if __name__ == "__main__":
    main()
