"""XBRL concept → candidate-tag mapping.

US-GAAP filers don't all report the same line item under the same tag. For
each logical concept we keep an ordered list of candidate tags; the EDGAR
client tries them in order and uses the first one with data.

Sources for the candidates: the SEC XBRL US-GAAP taxonomy
(https://xbrl.fasb.org/) and observed usage across S&P 500 10-K filings.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ConceptSpec:
    name: str
    candidates: tuple[tuple[str, str], ...]  # (taxonomy, tag)
    unit: str  # XBRL unit, e.g. "USD", "shares"


# --- Income statement (duration concepts) ---

REVENUE = ConceptSpec(
    name="Revenue",
    candidates=(
        ("us-gaap", "Revenues"),
        ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
        ("us-gaap", "RevenueFromContractWithCustomerIncludingAssessedTax"),
        ("us-gaap", "SalesRevenueNet"),
    ),
    unit="USD",
)

COST_OF_REVENUE = ConceptSpec(
    name="Cost of revenue",
    candidates=(
        ("us-gaap", "CostOfRevenue"),
        ("us-gaap", "CostOfGoodsAndServicesSold"),
        ("us-gaap", "CostOfGoodsSold"),
    ),
    unit="USD",
)

GROSS_PROFIT = ConceptSpec(
    name="Gross profit",
    candidates=(("us-gaap", "GrossProfit"),),
    unit="USD",
)

OPERATING_INCOME = ConceptSpec(
    name="Operating income",
    candidates=(("us-gaap", "OperatingIncomeLoss"),),
    unit="USD",
)

NET_INCOME = ConceptSpec(
    name="Net income",
    candidates=(
        ("us-gaap", "NetIncomeLoss"),
        ("us-gaap", "ProfitLoss"),
    ),
    unit="USD",
)

INCOME_TAX_EXPENSE = ConceptSpec(
    name="Income tax expense",
    candidates=(("us-gaap", "IncomeTaxExpenseBenefit"),),
    unit="USD",
)

PRETAX_INCOME = ConceptSpec(
    name="Pretax income",
    candidates=(
        (
            "us-gaap",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        ),
        (
            "us-gaap",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        ),
    ),
    unit="USD",
)

# --- Balance sheet (instant concepts) ---

TOTAL_ASSETS = ConceptSpec(
    name="Total assets",
    candidates=(("us-gaap", "Assets"),),
    unit="USD",
)

CURRENT_ASSETS = ConceptSpec(
    name="Current assets",
    candidates=(("us-gaap", "AssetsCurrent"),),
    unit="USD",
)

CASH = ConceptSpec(
    name="Cash & equivalents",
    candidates=(
        ("us-gaap", "CashAndCashEquivalentsAtCarryingValue"),
        ("us-gaap", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"),
    ),
    unit="USD",
)

TOTAL_LIABILITIES = ConceptSpec(
    name="Total liabilities",
    candidates=(("us-gaap", "Liabilities"),),
    unit="USD",
)

CURRENT_LIABILITIES = ConceptSpec(
    name="Current liabilities",
    candidates=(("us-gaap", "LiabilitiesCurrent"),),
    unit="USD",
)

LONG_TERM_DEBT = ConceptSpec(
    name="Long-term debt",
    candidates=(
        ("us-gaap", "LongTermDebtNoncurrent"),
        ("us-gaap", "LongTermDebt"),
    ),
    unit="USD",
)

SHORT_TERM_DEBT = ConceptSpec(
    name="Short-term debt",
    candidates=(
        ("us-gaap", "DebtCurrent"),
        ("us-gaap", "ShortTermBorrowings"),
    ),
    unit="USD",
)

STOCKHOLDERS_EQUITY = ConceptSpec(
    name="Stockholders' equity",
    candidates=(
        ("us-gaap", "StockholdersEquity"),
        ("us-gaap", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
    ),
    unit="USD",
)

# --- Cash flow (duration concepts) ---

OPERATING_CASH_FLOW = ConceptSpec(
    name="Operating cash flow",
    candidates=(("us-gaap", "NetCashProvidedByUsedInOperatingActivities"),),
    unit="USD",
)

INVESTING_CASH_FLOW = ConceptSpec(
    name="Investing cash flow",
    candidates=(("us-gaap", "NetCashProvidedByUsedInInvestingActivities"),),
    unit="USD",
)

FINANCING_CASH_FLOW = ConceptSpec(
    name="Financing cash flow",
    candidates=(("us-gaap", "NetCashProvidedByUsedInFinancingActivities"),),
    unit="USD",
)

CAPEX = ConceptSpec(
    name="CapEx",
    candidates=(("us-gaap", "PaymentsToAcquirePropertyPlantAndEquipment"),),
    unit="USD",
)


# Logical groupings used by the financials feature / UI.
INCOME_STATEMENT_CONCEPTS = (
    REVENUE,
    COST_OF_REVENUE,
    GROSS_PROFIT,
    OPERATING_INCOME,
    PRETAX_INCOME,
    INCOME_TAX_EXPENSE,
    NET_INCOME,
)

BALANCE_SHEET_CONCEPTS = (
    TOTAL_ASSETS,
    CURRENT_ASSETS,
    CASH,
    TOTAL_LIABILITIES,
    CURRENT_LIABILITIES,
    LONG_TERM_DEBT,
    SHORT_TERM_DEBT,
    STOCKHOLDERS_EQUITY,
)

CASH_FLOW_CONCEPTS = (
    OPERATING_CASH_FLOW,
    INVESTING_CASH_FLOW,
    FINANCING_CASH_FLOW,
    CAPEX,
)

# Concepts that are point-in-time (BS) vs duration (IS/CF). Determines which
# XBRL period semantics apply.
INSTANT_CONCEPTS = frozenset(c.name for c in BALANCE_SHEET_CONCEPTS)
