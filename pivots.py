"""
pivots.py — Pivot Point calculation (matches NinjaTrader / standard platform formula)
PP  = (H + L + C) / 3
R1  = (2 * PP) - L
R2  = PP + (H - L)
R3  = PP + 2 * (H - L)
S1  = (2 * PP) - H
S2  = PP - (H - L)
S3  = PP - 2 * (H - L)
"""


def calculate_prior_levels(open_: float, high: float, low: float, close: float) -> dict[str, float]:
    """Prior day OHLC key levels."""
    return {
        "Prior High":  round(high,  2),
        "Prior Open":  round(open_, 2),
        "Prior Close": round(close, 2),
        "Prior Low":   round(low,   2),
    }


def calculate_fib_extensions(high: float, low: float) -> dict[str, float]:
    """
    Fibonacci range extensions above and below the prior day range.
    Matches NinjaTrader's 'Upper/Lower D Ext' indicator.
    Extensions: 38.2%, 61.8%, 100% of prior day range.
    """
    rng = high - low
    levels = {}
    for pct in (0.382, 0.618, 1.0):
        label_pct = f"{pct*100:.1f}%"
        levels[f"Ext +{label_pct}"] = round(high + rng * pct, 2)
        levels[f"Ext -{label_pct}"] = round(low  - rng * pct, 2)
    return levels


def calculate_classic_pivots(high: float, low: float, close: float) -> dict[str, float]:
    PP = (high + low + close) / 3
    rng = high - low
    R1 = (2 * PP) - low
    R2 = PP + rng
    R3 = PP + 2 * rng
    S1 = (2 * PP) - high
    S2 = PP - rng
    S3 = PP - 2 * rng
    return {
        "R3": round(R3, 2),
        "R2": round(R2, 2),
        "R1": round(R1, 2),
        "PP": round(PP, 2),
        "S1": round(S1, 2),
        "S2": round(S2, 2),
        "S3": round(S3, 2),
    }
