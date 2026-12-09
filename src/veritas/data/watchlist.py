"""Curated NSE Nifty 50 watchlist registry and dynamic instrument builder."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from veritas.schemas.market import WatchlistInstrument

NIFTY50_BENCHMARK = WatchlistInstrument(
    ticker="NIFTY50",
    company_name="Nifty 50",
    instrument_key="NSE_INDEX|Nifty 50",
    isin="NIFTY50",
    sector="Benchmark",
    yfinance_symbol="^NSEI",
)

WATCHLIST_INSTRUMENTS: tuple[WatchlistInstrument, ...] = (
    WatchlistInstrument(
        ticker="HDFCBANK",
        company_name="HDFC Bank Ltd.",
        instrument_key="NSE_EQ|INE040A01034",
        isin="INE040A01034",
        sector="Financials",
        yfinance_symbol="HDFCBANK.NS",
    ),
    WatchlistInstrument(
        ticker="ICICIBANK",
        company_name="ICICI Bank Ltd.",
        instrument_key="NSE_EQ|INE090A01021",
        isin="INE090A01021",
        sector="Financials",
        yfinance_symbol="ICICIBANK.NS",
    ),
    WatchlistInstrument(
        ticker="TCS",
        company_name="Tata Consultancy Services Ltd.",
        instrument_key="NSE_EQ|INE467B01029",
        isin="INE467B01029",
        sector="IT Services",
        yfinance_symbol="TCS.NS",
    ),
    WatchlistInstrument(
        ticker="INFY",
        company_name="Infosys Ltd.",
        instrument_key="NSE_EQ|INE009A01021",
        isin="INE009A01021",
        sector="IT Services",
        yfinance_symbol="INFY.NS",
    ),
    WatchlistInstrument(
        ticker="RELIANCE",
        company_name="Reliance Industries Ltd.",
        instrument_key="NSE_EQ|INE002A01018",
        isin="INE002A01018",
        sector="Energy",
        yfinance_symbol="RELIANCE.NS",
    ),
    WatchlistInstrument(
        ticker="LT",
        company_name="Larsen & Toubro Ltd.",
        instrument_key="NSE_EQ|INE018A01030",
        isin="INE018A01030",
        sector="Industrials",
        yfinance_symbol="LT.NS",
    ),
    WatchlistInstrument(
        ticker="BHARTIARTL",
        company_name="Bharti Airtel Ltd.",
        instrument_key="NSE_EQ|INE397D01024",
        isin="INE397D01024",
        sector="Telecom",
        yfinance_symbol="BHARTIARTL.NS",
    ),
    WatchlistInstrument(
        ticker="ITC",
        company_name="ITC Ltd.",
        instrument_key="NSE_EQ|INE154A01025",
        isin="INE154A01025",
        sector="Consumer Staples",
        yfinance_symbol="ITC.NS",
    ),
    WatchlistInstrument(
        ticker="HINDUNILVR",
        company_name="Hindustan Unilever Ltd.",
        instrument_key="NSE_EQ|INE030A01027",
        isin="INE030A01027",
        sector="Consumer Staples",
        yfinance_symbol="HINDUNILVR.NS",
    ),
    WatchlistInstrument(
        ticker="SUNPHARMA",
        company_name="Sun Pharmaceutical Industries Ltd.",
        instrument_key="NSE_EQ|INE044A01036",
        isin="INE044A01036",
        sector="Healthcare",
        yfinance_symbol="SUNPHARMA.NS",
    ),
)

_BY_TICKER: dict[str, WatchlistInstrument] = {
    inst.ticker.upper(): inst for inst in WATCHLIST_INSTRUMENTS
}
_BY_KEY: dict[str, WatchlistInstrument] = {
    inst.instrument_key.upper(): inst for inst in WATCHLIST_INSTRUMENTS
}
_BY_ISIN: dict[str, WatchlistInstrument] = {
    inst.isin.upper(): inst for inst in WATCHLIST_INSTRUMENTS
}

COMPANY_DOMAINS: dict[str, str] = {
    "HDFCBANK": "hdfcbank.com",
    "ICICIBANK": "icicibank.com",
    "TCS": "tcs.com",
    "INFY": "infosys.com",
    "RELIANCE": "ril.com",
    "LT": "larsentoubro.com",
    "BHARTIARTL": "airtel.in",
    "ITC": "itcportal.com",
    "HINDUNILVR": "hul.co.in",
    "SUNPHARMA": "sunpharma.com",
}

COMPANY_DESCRIPTIONS: dict[str, str] = {
    "HDFCBANK": (
        "HDFC Bank Limited is India's largest private-sector bank, offering retail banking, "
        "wholesale banking, treasury operations, home loans, and digital payment services."
    ),
    "ICICIBANK": (
        "ICICI Bank Limited is a leading private-sector bank providing retail and corporate "
        "banking, SME lending, treasury, and wealth management services across India."
    ),
    "TCS": (
        "Tata Consultancy Services Limited is a global IT services, consulting, and business "
        "solutions company serving banking, retail, manufacturing, and telecom clients worldwide."
    ),
    "INFY": (
        "Infosys Limited is a global technology consulting and digital services provider "
        "helping enterprises modernize cloud infrastructure, data platforms, and AI workflows."
    ),
    "RELIANCE": (
        "Reliance Industries Limited operates across oil-to-chemicals (O2C), oil and gas "
        "exploration, organized retail (Reliance Retail), digital services (Jio), and new energy."
    ),
    "LT": (
        "Larsen & Toubro Limited is an Indian engineering, procurement, and construction (EPC) "
        "conglomerate spanning infrastructure, power transmission, and heavy manufacturing."
    ),
    "BHARTIARTL": (
        "Bharti Airtel Limited is a leading telecom provider operating mobile 4G/5G, "
        "home broadband, enterprise connectivity, and digital services in India and Africa."
    ),
    "ITC": (
        "ITC Limited is a diversified Indian conglomerate spanning packaged FMCG foods, personal "
        "care, agribusiness, paperboards and packaging, and cigarettes."
    ),
    "HINDUNILVR": (
        "Hindustan Unilever Limited is India's largest fast-moving consumer goods company across "
        "home care, beauty and personal care, and packaged foods and refreshments."
    ),
    "SUNPHARMA": (
        "Sun Pharmaceutical Industries Limited is India's largest pharmaceutical company across "
        "specialty dermatology, chronic branded therapies, and generic medicines globally."
    ),
}


def get_company_logo_url(ticker: str) -> str | None:
    """Return a crisp high-resolution company logo PNG URL for NSE equities."""
    clean_symbol = ticker.strip().upper().removesuffix(".NS")
    if not clean_symbol:
        return None
    if "|" in clean_symbol:
        clean_symbol = clean_symbol.split("|")[-1].strip()
    if not clean_symbol.isalnum():
        return None
    return f"https://assets-netstorage.groww.in/stock-assets/logos2/{clean_symbol}.png"


def get_company_description(ticker: str) -> str | None:
    """Return concise fallback business summary for curated watchlist equities."""
    return COMPANY_DESCRIPTIONS.get(ticker.strip().upper().removesuffix(".NS"))


def list_watchlist() -> list[WatchlistInstrument]:
    """Return the curated 10-stock multi-sector Nifty 50 watchlist."""
    return list(WATCHLIST_INSTRUMENTS)


def get_watchlist_instrument(ticker: str) -> WatchlistInstrument | None:
    """Resolve a curated watchlist equity by ticker, ISIN, or Upstox key (case-insensitive)."""
    normalized = ticker.strip()
    if not normalized:
        return None
    upper = normalized.upper()
    if upper in _BY_KEY:
        return _BY_KEY[upper]
    if upper in _BY_ISIN:
        return _BY_ISIN[upper]
    cleaned_ticker = upper.removesuffix(".NS")
    return _BY_TICKER.get(cleaned_ticker)


def is_benchmark_identifier(identifier: str) -> bool:
    """Return True when identifier refers to the Nifty 50 benchmark index."""
    upper = identifier.strip().upper()
    return upper in {
        "NIFTY50",
        "NIFTY 50",
        "^NSEI",
        NIFTY50_BENCHMARK.instrument_key.upper(),
    }


def build_instrument_for_symbol(
    ticker: str,
    instrument_key: str | None = None,
    company_name: str | None = None,
    isin: str | None = None,
    sector: str = "NSE Equity",
    yfinance_symbol: str | None = None,
) -> WatchlistInstrument:
    """Build a WatchlistInstrument for a dynamic NSE equity lookup."""
    clean_ticker = ticker.strip().upper().removesuffix(".NS")
    if not clean_ticker:
        raise ValueError("ticker must be a non-empty NSE symbol")

    if is_benchmark_identifier(clean_ticker) or (
        instrument_key and is_benchmark_identifier(instrument_key)
    ):
        return NIFTY50_BENCHMARK

    existing = get_watchlist_instrument(clean_ticker)
    if existing is not None and (
        instrument_key is None or instrument_key.strip().upper() == existing.instrument_key.upper()
    ):
        return existing

    resolved_key = instrument_key.strip() if instrument_key and instrument_key.strip() else None
    resolved_isin = isin.strip().upper() if isin and isin.strip() else None

    if resolved_isin is None and resolved_key and "|" in resolved_key:
        candidate = resolved_key.split("|", 1)[1].strip().upper()
        if candidate.startswith("INE"):
            resolved_isin = candidate

    if resolved_key is None:
        key_suffix = resolved_isin if resolved_isin is not None else clean_ticker
        resolved_key = f"NSE_EQ|{key_suffix}"

    if resolved_isin is None:
        resolved_isin = clean_ticker

    resolved_name = company_name.strip() if company_name and company_name.strip() else clean_ticker
    resolved_sector = sector.strip() if sector and sector.strip() else "NSE Equity"
    resolved_yf = (
        yfinance_symbol.strip()
        if yfinance_symbol and yfinance_symbol.strip()
        else f"{clean_ticker}.NS"
    )

    return WatchlistInstrument(
        ticker=clean_ticker,
        company_name=resolved_name,
        instrument_key=resolved_key,
        isin=resolved_isin,
        sector=resolved_sector,
        yfinance_symbol=resolved_yf,
    )


def instrument_from_search_result(raw: Mapping[str, Any]) -> WatchlistInstrument | None:
    """Convert an Upstox InstrumentsApi search result dict into a WatchlistInstrument."""
    trading_symbol = str(raw.get("trading_symbol") or raw.get("short_name") or "").strip()
    instrument_key = str(raw.get("instrument_key") or "").strip()
    if not trading_symbol and not instrument_key:
        return None
    ticker = trading_symbol or instrument_key.split("|", 1)[-1]
    existing = get_watchlist_instrument(ticker) or (
        get_watchlist_instrument(instrument_key) if instrument_key else None
    )
    if existing is not None:
        return existing
    return build_instrument_for_symbol(
        ticker=ticker,
        instrument_key=instrument_key or None,
        company_name=str(raw.get("name") or raw.get("short_name") or ticker),
        isin=str(raw.get("isin")).strip() if raw.get("isin") else None,
        sector=str(raw.get("sector") or "NSE Equity"),
    )
