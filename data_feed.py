"""
data_feed.py — Price data from Yahoo Finance (yfinance)
"""
import yfinance as yf
import pandas as pd
from datetime import datetime
import pytz

ET = pytz.timezone("America/New_York")

# ── Instrument map ─────────────────────────────────────────────────────────────
TICKER_MAP = {
    "MNQ": "MNQ=F",   # Micro E-mini Nasdaq 100
    "MES": "MES=F",   # Micro E-mini S&P 500
    "RTY": "M2K=F",   # Micro E-mini Russell 2000
    "MYM": "MYM=F",   # Micro E-mini Dow Jones
    "MCL": "CL=F",    # Micro Crude Oil → using full CL (MCL not on yfinance)
}

# ── Time-based TF config: label → (yf_interval, yf_period) ───────────────────
TF_CONFIG = {
    "2M":  ("2m",  "2d"),
    "5M":  ("5m",  "2d"),
    "15M": ("15m", "5d"),
    "1H":  ("60m", "30d"),
    "4H":  ("1h",  "60d"),
    "1D":  ("1d",  "365d"),
}


def _fetch_worker(ticker: str, interval: str, period: str) -> pd.DataFrame:
    """Worker that runs in a separate process — isolated from any asyncio loop."""
    import yfinance as _yf
    import time, random
    for attempt in range(3):
        try:
            df = _yf.Ticker(ticker).history(interval=interval, period=period)
            if not df.empty:
                df = df.dropna()
                df.index = pd.to_datetime(df.index)
                df.columns = [c.lower() for c in df.columns]
                for col in ["open", "high", "low", "close", "volume"]:
                    if col not in df.columns:
                        df[col] = 0.0
                return df[["open", "high", "low", "close", "volume"]]
        except Exception:
            pass
        time.sleep(1 + random.random())
    return pd.DataFrame()


def _fetch(ticker: str, interval: str, period: str) -> pd.DataFrame:
    """
    Fetch OHLC in a ProcessPoolExecutor so yfinance runs in a clean
    process with no asyncio event loop — avoids yfinance 1.2+ bug.
    """
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(max_workers=1) as ex:
        future = ex.submit(_fetch_worker, ticker, interval, period)
        return future.result(timeout=30)



def get_ohlc_data(product: str, tf_label: str) -> pd.DataFrame:
    """
    Fetch OHLC data for a given product and timeframe label.
    tf_label examples: '5M', '1H', '1D'
    """
    ticker = TICKER_MAP[product]
    tf_upper = tf_label.upper()

    if tf_upper not in TF_CONFIG:
        raise ValueError(f"Unknown timeframe: {tf_label}")
    interval, period = TF_CONFIG[tf_upper]
    df = _fetch(ticker, interval, period)
    if df.empty:
        raise ValueError(f"No data for {ticker} ({interval}/{period})")
    return df


def get_previous_day_ohlc(product: str) -> dict:
    """Return the previous trading day's High, Low, Close for pivot calculation."""
    ticker = TICKER_MAP[product]
    df = _fetch(ticker, "1d", "5d")
    if df.empty:
        raise ValueError(f"No daily data for {ticker}")
    today = datetime.now(ET).date()
    completed = df[pd.to_datetime(df.index).date < today]
    if completed.empty:
        completed = df
    last = completed.iloc[-1]
    return {
        "open":  float(last["open"]),
        "high":  float(last["high"]),
        "low":   float(last["low"]),
        "close": float(last["close"]),
    }


def get_current_price(product: str) -> float:
    """Get latest price using fast 1-minute tick."""
    ticker = TICKER_MAP[product]
    df = _fetch(ticker, "1m", "1d")
    if df.empty:
        raise ValueError(f"No price data for {ticker}")
    return float(df["close"].iloc[-1])


def get_current_vwap(product: str) -> float | None:
    """Calculate current VWAP from today's intraday data."""
    ticker = TICKER_MAP[product]
    df = _fetch(ticker, "2m", "1d")
    if df.empty:
        return None
    tp = (df["high"] + df["low"] + df["close"]) / 3
    vol = df["volume"].replace(0, float("nan"))
    cum_tpv = (tp * vol).cumsum()
    cum_vol = vol.cumsum()
    vwap = cum_tpv / cum_vol
    return float(vwap.iloc[-1]) if not vwap.empty else None
