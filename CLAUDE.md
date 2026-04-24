# Stock Research Tool — Claude Code Project Instructions

## Project Vision

A personal stock research tool. Type in a ticker, get a comprehensive research dashboard back: financials, valuation, peer comparison, bull case, bear case, key risks. Used to inform discretionary investment decisions — not for automated trading or backtesting.

The goal is **speed and depth of insight**, not algorithmic alpha. Replace 2 hours of manual research per stock with 30 seconds of running this tool.

## What This Is and Isn't

**This is:**
- A personal dashboard that pulls and synthesizes public data faster than I could manually
- A way to enforce systematic evaluation (so I don't fall in love with a stock and skip the bear case)
- A learning tool — explanations and source citations matter

**This is not:**
- A trading bot or signal generator
- A backtesting platform
- Something that gives a single "buy/sell" answer

## Tech Stack

Keep it simple and modern. Suggested:

- **Python 3.11+**
- **Streamlit** for the UI (single-page app, ticker input → full dashboard)
- **DuckDB** for local data caching, or just SQLite if simpler
- **Pandas/Polars** for data manipulation
- **Plotly** for interactive charts
- **Anthropic Claude API** (claude-sonnet-4-5) for qualitative analysis
- **httpx** for API calls with retries
- **pytest** for tests on financial calculations

Run locally. No cloud, no orchestration, no servers. Just a Streamlit app I launch on my laptop.

## Data Sources

Free sources are fine for personal use:

- **yfinance** — prices, basic fundamentals, financials, analyst estimates
- **SEC EDGAR** — 10-K, 10-Q, 8-K filings (use `sec-edgar-downloader`)
- **FRED** — macro data (interest rates, inflation) for context
- **Financial Modeling Prep** free tier — fallback for fundamentals when yfinance is sparse
- Optional later: paid tier of FMP or Tiingo if free sources have gaps

Cache aggressively in DuckDB. Don't re-fetch the same 10-K every time.

## Features (Build in This Order)

### 1. Ticker Lookup + Company Snapshot
- Input ticker, get: company name, sector, industry, market cap, current price, brief business description
- Pulled from yfinance + EDGAR company facts API

### 2. Financial Statements View
- Last 5 years annual + 8 quarters of: income statement, balance sheet, cash flow
- Show key derived metrics: gross/operating/net margins, ROE, ROIC, FCF, debt/equity
- Flag big YoY changes visually

### 3. Valuation Dashboard
- Current multiples: P/E, P/S, EV/EBITDA, P/FCF, P/B
- vs 5-year own history (percentile)
- vs sector median
- A simple DCF calculator with sliders for growth rate, margin, discount rate, terminal growth — show implied fair value range
- Reverse DCF: "at today's price, what does the market believe about growth?"

### 4. Peer Comparison
- Auto-pull 5-7 peers (use sector/industry from yfinance, refine manually if needed)
- Side-by-side table: valuation multiples, growth rates, margins, returns
- Highlight where target ticker is cheapest/most expensive vs peers

### 5. Bull/Bear Synthesis (Claude API)
- Pull the latest 10-K (Item 1, Item 1A, Item 7 — Business, Risk Factors, MD&A)
- Pull last 2 earnings call transcripts if available
- Send to Claude API with structured prompt: extract bull thesis, bear thesis, key risks, recent management tone shifts
- Display as three clear sections with citations back to source documents
- Cache the LLM output per filing (don't re-run unless filing changed)

### 6. Insider & Institutional Activity
- Recent insider buys/sells from EDGAR Form 4 filings
- 13F holdings changes (which big funds are accumulating/selling)
- yfinance has some of this; EDGAR is more authoritative

### 7. Quick Quality Checks
- Piotroski F-Score (9-point fundamental quality, easy to compute)
- Altman Z-Score (bankruptcy risk)
- FCF/Net Income ratio (earnings quality — are they real?)
- Debt maturity schedule from latest 10-K
- These don't predict returns but they filter out obvious garbage

### 8. News & Recent Filings
- Last 10 filings with links
- Recent news headlines (yfinance has this)
- Earnings date countdown

### 9. My Notes
- A text field per ticker, saved locally
- "What's my thesis? What would change my mind? What price would I buy at?"
- Forces me to write things down before buying

## What Each View Should Answer

When I open the dashboard for a ticker, I should be able to answer in 5 minutes:
- What does this company do and how does it make money?
- Is it growing? Is it profitable? Is it cash generative?
- Is it cheap or expensive vs its history and peers?
- What's the bull case? What's the bear case?
- What are the real risks management is worried about?
- Is anything weird happening with insiders or accounting?

## Code Standards

- Type hints on functions
- Each financial calculation has a unit test with a hand-computed expected value (otherwise I won't trust my own tool)
- Cite sources in docstrings for formulas (e.g., Piotroski 2000 paper, Damodaran)
- Cache API responses locally — every call to yfinance or EDGAR should hit cache first
- Show the user where each number came from (hover tooltips with source)
- Errors should be visible, not silent — if a data source is down, say so

## Things to Watch Out For

- **yfinance is unreliable.** Numbers sometimes disagree with EDGAR. When they do, prefer EDGAR-derived values. Show both if they differ meaningfully.
- **Don't hide assumptions.** The DCF should show every input. If I move a slider, the output changes. No black boxes.
- **Be honest about limitations.** If data is missing or stale, say so. Don't fabricate.
- **The LLM bull/bear synthesis is a starting point, not gospel.** Always link back to the source document so I can verify.

## Working Style

- Propose the approach before writing code for non-trivial features
- Explain financial concepts as they come up — assume I'm technically strong but learning the finance side
- Prefer simple, readable code over clever code
- When something is ambiguous, ask rather than assume
- Cite sources for any formula or methodology