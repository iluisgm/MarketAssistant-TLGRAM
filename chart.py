"""
chart.py — Candlestick chart generator with Pivot levels overlay
Returns a BytesIO buffer (PNG) ready to send via Telegram.
"""
import io
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import mplfinance as mpf
from datetime import datetime, time
import pytz

ET = pytz.timezone("America/New_York")

# ── Color palette ─────────────────────────────────────────────────────────────
BG_COLOR      = "#0d1117"
PREMARKET_BG  = "#111820"   # slightly blue-tinted dark for pre-market
PANEL_BG      = "#161b22"
UP_COLOR      = "#00e676"
DOWN_COLOR    = "#ff1744"
GRID_COLOR    = "#21262d"
TEXT_COLOR    = "#e6edf3"
PP_COLOR      = "#ffffff"
R_COLORS      = ["#ff8a80", "#ff5252", "#d50000"]   # R1, R2, R3
S_COLORS      = ["#69f0ae", "#00e676", "#00c853"]   # S1, S2, S3
VOLUME_UP     = "#00e67688"
VOLUME_DN     = "#ff174488"
VWAP_COLOR    = "#e8b84b"   # gold — easy to spot on dark background

# Prior OHLC + Fib extension styles: (color, linestyle)
KEY_LEVEL_STYLE = {
    "Prior High":   ("#c9d1d9", ":"),
    "Prior Open":   ("#8b949e", ":"),
    "Prior Close":  ("#8b949e", ":"),
    "Prior Low":    ("#c9d1d9", ":"),
    "Ext +38.2%":  ("#7ee787", "-."),
    "Ext +61.8%":  ("#56d364", "-."),
    "Ext +100.0%": ("#3fb950", "-."),
    "Ext -38.2%":  ("#f78166", "-."),
    "Ext -61.8%":  ("#ff7b72", "-."),
    "Ext -100.0%": ("#ffa198", "-."),
}

LEVEL_STYLE = {
    "R1": (R_COLORS[0], "--"),
    "R2": (R_COLORS[1], "--"),
    "R3": (R_COLORS[2], "--"),
    "PP": (PP_COLOR,    "-"),
    "S1": (S_COLORS[0], "--"),
    "S2": (S_COLORS[1], "--"),
    "S3": (S_COLORS[2], "--"),
}

_INTRADAY = {"2M", "5M", "15M", "1H", "4H"}


def _filter_pivots(pivots: dict, price_min: float, price_max: float) -> dict:
    """Return only the pivots that price actually visited or approached.
    A pivot is shown if it falls within the session's price range
    plus a 15% buffer on each side."""
    session_range = price_max - price_min
    buffer = session_range * 0.15
    return {
        k: v for k, v in pivots.items()
        if (price_min - buffer) <= v <= (price_max + buffer)
    }


def generate_chart(df: pd.DataFrame, symbol: str, tf_label: str, pivots: dict, key_levels: dict = {}, full_24h: bool = False) -> io.BytesIO:
    df = df.copy()

    tf_upper = tf_label.upper()

    # ── Session filter ────────────────────────────────────────────────────────
    if tf_upper in _INTRADAY:
        if df.index.tzinfo is None:
            df.index = df.index.tz_localize("UTC").tz_convert(ET)
        else:
            df.index = df.index.tz_convert(ET)

        if full_24h:
            # Show last 24 hours of data (for pre-market report)
            cutoff = df.index[-1] - pd.Timedelta(hours=24)
            df = df[df.index >= cutoff]
        else:
            # Show from 4:00 AM ET today (regular /chart command)
            today_et = df.index[-1].date()
            session_start = ET.localize(datetime.combine(today_et, time(4, 0)))
            df_session = df[df.index >= session_start]

            if len(df_session) < 5:
                prev_date = df.index[-1].date() - pd.Timedelta(days=1)
                session_start = ET.localize(datetime.combine(prev_date, time(4, 0)))
                df_session = df[df.index >= session_start]

            df = df_session
    else:
        df = df.tail(120)

    # ── VWAP (intraday/range only, resets at session start) ───────────────────
    vwap_line = None
    if tf_upper in _INTRADAY:
        tp  = (df["high"] + df["low"] + df["close"]) / 3
        vol = df["volume"].replace(0, float("nan"))
        cum_tpv = (tp * vol).cumsum()
        cum_vol = vol.cumsum()
        vwap_line = (cum_tpv / cum_vol).values

    # ── Price range for pivot filtering and Y-axis ────────────────────────────
    price_min = float(df["low"].min())
    price_max = float(df["high"].max())
    session_range = price_max - price_min

    # ── Filter: only show pivots price actually approached ────────────────────
    visible_pivots = _filter_pivots(pivots, price_min, price_max)

    # ── Filter: prior OHLC + fib extensions ──────────────────────────────────
    visible_key = _filter_pivots(key_levels, price_min, price_max)

    # ── mplfinance style ──────────────────────────────────────────────────────
    mc = mpf.make_marketcolors(
        up=UP_COLOR, down=DOWN_COLOR,
        edge={"up": UP_COLOR, "down": DOWN_COLOR},
        wick={"up": UP_COLOR, "down": DOWN_COLOR},
        volume={"up": VOLUME_UP, "down": VOLUME_DN},
    )
    style = mpf.make_mpf_style(
        marketcolors=mc,
        facecolor=BG_COLOR,
        edgecolor=GRID_COLOR,
        figcolor=BG_COLOR,
        gridcolor=GRID_COLOR,
        gridstyle=":",
        gridaxis="both",
        y_on_right=True,
        rc={
            "axes.labelcolor": TEXT_COLOR,
            "xtick.color": TEXT_COLOR,
            "ytick.color": TEXT_COLOR,
            "text.color": TEXT_COLOR,
            "font.family": "monospace",
        },
    )

    # ── Build hlines only for visible pivots ─────────────────────────────────
    if visible_pivots:
        hlines_kwargs = dict(
            hlines=list(visible_pivots.values()),
            colors=[LEVEL_STYLE[k][0] for k in visible_pivots],
            linestyle=[LEVEL_STYLE[k][1] for k in visible_pivots],
            linewidths=[1.2] * len(visible_pivots),
            alpha=0.85,
        )
    else:
        hlines_kwargs = None

    ap = []
    if vwap_line is not None:
        ap.append(mpf.make_addplot(vwap_line, color=VWAP_COLOR, width=1.6, linestyle="-"))

    plot_kwargs = dict(
        type="candle",
        style=style,
        volume=True,
        figsize=(14, 8),
        panel_ratios=(5, 1),
        tight_layout=True,
        returnfig=True,
        warn_too_much_data=9999,
    )
    if ap:
        plot_kwargs["addplot"] = ap
    if hlines_kwargs:
        plot_kwargs["hlines"] = hlines_kwargs

    fig, axes = mpf.plot(df, **plot_kwargs)
    ax_main = axes[0]
    ax_vol  = axes[2]

    # ── Pre-market shading (before 9:30 AM ET) ────────────────────────────────
    if tf_upper in _INTRADAY:
        today_et = df.index[-1].date()
        market_open = ET.localize(datetime.combine(today_et, time(9, 30)))
        pre_market_bars = [i for i, ts in enumerate(df.index) if ts < market_open]
        if pre_market_bars:
            end_idx = pre_market_bars[-1] + 0.5
            ax_main.axvspan(-0.5, end_idx, color=PREMARKET_BG, zorder=0, alpha=1.0)
            ax_vol.axvspan( -0.5, end_idx, color=PREMARKET_BG, zorder=0, alpha=1.0)
            # Subtle vertical line at market open
            open_idx = pre_market_bars[-1] + 1
            ax_main.axvline(open_idx - 0.5, color="#444c56", linewidth=1.2, linestyle="-", zorder=1)
            ax_vol.axvline( open_idx - 0.5, color="#444c56", linewidth=1.2, linestyle="-", zorder=1)
            # Label
            ax_main.text(
                open_idx - 0.5, price_max + session_range * 0.01,
                " 9:30", color="#6e7681", fontsize=7, va="bottom", fontfamily="monospace"
            )

    # ── Draw prior OHLC + fib extension lines ────────────────────────────────
    for lvl_key, lvl_val in visible_key.items():
        color, ls = KEY_LEVEL_STYLE.get(lvl_key, ("#8b949e", ":"))
        ax_main.axhline(lvl_val, color=color, linewidth=0.9, linestyle=ls, alpha=0.75, zorder=2)

    # ── Label visible pivots on the right ─────────────────────────────────────
    x_max = len(df) - 1
    for lvl_key, lvl_val in visible_pivots.items():
        color, _ = LEVEL_STYLE[lvl_key]
        ax_main.text(
            x_max + 0.5, lvl_val,
            f" {lvl_key} {lvl_val:.2f}",
            color=color, fontsize=8, fontweight="bold",
            va="center", ha="left", fontfamily="monospace",
        )

    # ── Label prior OHLC + fib extensions on the right ───────────────────────
    for lvl_key, lvl_val in visible_key.items():
        color, _ = KEY_LEVEL_STYLE.get(lvl_key, ("#8b949e", ":"))
        ax_main.text(
            x_max + 0.5, lvl_val,
            f" {lvl_key} {lvl_val:.2f}",
            color=color, fontsize=7, alpha=0.85,
            va="center", ha="left", fontfamily="monospace",
        )

    # ── Title ─────────────────────────────────────────────────────────────────
    now_str = datetime.now(ET).strftime("%Y-%m-%d %H:%M ET")
    n_shown = len(visible_pivots)
    n_total = len(pivots)
    pivot_note = f"({n_shown}/{n_total} levels)" if n_shown < n_total else "(all levels)"
    tf_display = tf_label
    ax_main.set_title(
        f"  {symbol}  ·  {tf_display}  ·  Pivots {pivot_note}  ·  {now_str}",
        color=TEXT_COLOR, fontsize=11, fontweight="bold",
        loc="left", pad=10, fontfamily="monospace",
    )

    # ── Legend (only for visible levels) ─────────────────────────────────────
    legend_patches = []
    has_r = any("R" in k for k in visible_pivots)
    has_pp = "PP" in visible_pivots
    has_s = any("S" in k for k in visible_pivots)
    if has_r:
        legend_patches.append(mpatches.Patch(color=R_COLORS[0], label="Resistance"))
    if has_pp:
        legend_patches.append(mpatches.Patch(color=PP_COLOR, label="PP — Pivot"))
    if has_s:
        legend_patches.append(mpatches.Patch(color=S_COLORS[0], label="Support"))
    if vwap_line is not None:
        legend_patches.append(mpatches.Patch(color=VWAP_COLOR, label="VWAP"))
    if legend_patches:
        ax_main.legend(
            handles=legend_patches, loc="upper left", fontsize=8,
            framealpha=0.3, facecolor=PANEL_BG, edgecolor=GRID_COLOR, labelcolor=TEXT_COLOR,
        )

    # ── Y-axis zoom: focus on price action, include nearby pivots ─────────────
    pad = session_range * 0.08
    y_vals = [price_min, price_max] + list(visible_pivots.values()) + list(visible_key.values())
    ax_main.set_ylim(min(y_vals) - pad, max(y_vals) + pad)

    fig.patch.set_facecolor(BG_COLOR)
    plt.tight_layout(pad=0.5)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130, bbox_inches="tight", facecolor=BG_COLOR)
    plt.close(fig)
    buf.seek(0)

    # Current VWAP value (last point)
    current_vwap = float(vwap_line[-1]) if vwap_line is not None else None

    return buf, visible_pivots, visible_key, current_vwap
