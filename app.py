"""Streamlit entry point for the stock research dashboard.

Run: `uv run streamlit run app.py`
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

# Allow `import stock_research` when running `streamlit run app.py` from the repo root.
_SRC = Path(__file__).parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

load_dotenv()

from stock_research.cache import Cache  # noqa: E402
from stock_research.features.snapshot import get_snapshot  # noqa: E402
from stock_research.models import CompanySnapshot  # noqa: E402

st.set_page_config(page_title="Stock Research", layout="wide")


@st.cache_resource
def _cache() -> Cache:
    return Cache()


def _format_market_cap(v: float) -> str:
    for unit, scale in (("T", 1e12), ("B", 1e9), ("M", 1e6)):
        if v >= scale:
            return f"${v / scale:,.2f}{unit}"
    return f"${v:,.0f}"


def _render(snapshot: CompanySnapshot) -> None:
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
        _format_market_cap(snapshot.market_cap.value),
        help=snapshot.market_cap.tooltip(),
    )

    if snapshot.market_cap_disagreement is not None:
        edgar_mc, yf_mc = snapshot.market_cap_disagreement
        st.warning(
            "Market cap sources disagree by >5%: "
            f"EDGAR-derived = {_format_market_cap(edgar_mc)}, "
            f"yfinance = {_format_market_cap(yf_mc)}. "
            "Per project policy, the EDGAR-derived value is shown above."
        )

    desc = snapshot.description.value
    if desc:
        with st.expander("Business description", expanded=True):
            st.write(desc)
            st.caption(snapshot.description.tooltip())
    else:
        st.info("No business description available.")


def main() -> None:
    st.title("Stock Research")
    st.caption("Personal research dashboard. Data: yfinance + SEC EDGAR.")

    ticker = st.text_input("Ticker", value="", placeholder="e.g. AAPL").strip().upper()
    if not ticker:
        st.info("Enter a ticker to load the snapshot.")
        return

    cache = _cache()
    try:
        with st.spinner(f"Fetching {ticker}…"):
            snapshot = get_snapshot(ticker, cache)
    except Exception as exc:  # noqa: BLE001 — UI must surface every failure
        st.error(f"Failed to fetch {ticker}: {type(exc).__name__}: {exc}")
        return

    _render(snapshot)


if __name__ == "__main__":
    main()
