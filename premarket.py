"""
premarket.py — Pre-market report data: news, Forex Factory calendar, VIX/VXN
"""
import requests
from bs4 import BeautifulSoup
import yfinance as yf
import pandas as pd
from datetime import datetime, timedelta
import pytz
import logging

logger = logging.getLogger(__name__)
ET = pytz.timezone("America/New_York")

_DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
_MESES = [
    "", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
]

def _fecha_es(dt: datetime) -> str:
    """Format a datetime as 'Lunes, 30 de Marzo · 16:59 ET'."""
    dia = _DIAS[dt.weekday()]
    mes = _MESES[dt.month]
    return f"{dia}, {dt.day} de {mes} · {dt.strftime('%H:%M')} ET"

def _fecha_es_larga(dt: datetime) -> str:
    """Format a datetime as 'Lunes, 30 de Marzo de 2026'."""
    dia = _DIAS[dt.weekday()]
    mes = _MESES[dt.month]
    return f"{dia}, {dt.day} de {mes} de {dt.year}"

# ── Headers to mimic a real browser (Forex Factory blocks bare requests) ──────
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


# ── 1. Market news (via yfinance) ─────────────────────────────────────────────
def fetch_market_news(max_items: int = 6) -> list[dict]:
    """
    Fetch recent market-moving news from yfinance for broad indices.
    Returns list of dicts with 'title', 'publisher', 'link'.
    """
    seen_titles = set()
    articles = []

    for ticker in ("^GSPC", "^IXIC", "SPY", "QQQ"):
        try:
            news = yf.Ticker(ticker).news
            if not news:
                continue
            for item in news:
                # yfinance nests data under 'content' in newer versions
                content = item.get("content", item)
                title = content.get("title", "")
                if not title or title in seen_titles:
                    continue

                # Extract publisher
                provider = content.get("provider", {})
                publisher = provider.get("displayName", "") if isinstance(provider, dict) else content.get("publisher", "")

                # Extract publish date and filter to current day
                pub_date = content.get("pubDate", "")
                if pub_date:
                    try:
                        pub_dt = datetime.fromisoformat(pub_date.replace("Z", "+00:00"))
                        pub_et = pub_dt.astimezone(ET)
                        today_et = datetime.now(ET).date()
                        if pub_et.date() != today_et:
                            continue
                    except (ValueError, TypeError):
                        pass

                seen_titles.add(title)
                articles.append({
                    "title": title,
                    "publisher": publisher,
                    "summary": content.get("summary", ""),
                })
        except Exception as e:
            logger.warning(f"News fetch failed for {ticker}: {e}")

    return articles[:max_items]


# ── 1b. Financial news RSS feeds ──────────────────────────────────────────────
_RSS_SOURCES = [
    ("ZeroHedge",  "https://feeds.feedburner.com/zerohedge/feed"),
    ("MarketWatch", "https://feeds.marketwatch.com/marketwatch/topstories/"),
    ("CNBC",       "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"),
    ("Bloomberg",  "https://feeds.bloomberg.com/markets/news.rss"),
]


def _parse_rss_items(url: str, max_items: int = 5) -> list[dict]:
    """Fetch and parse an RSS feed, filtering to today's articles (ET)."""
    from email.utils import parsedate_to_datetime
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=10)
        if resp.status_code != 200:
            return []
        soup = BeautifulSoup(resp.text, "lxml-xml")
        items = soup.find_all("item") or soup.find_all("entry")
        today_et = datetime.now(ET).date()
        results = []

        for item in items:
            title_tag = item.find("title")
            if not title_tag or not title_tag.text.strip():
                continue
            title = title_tag.text.strip()

            # Filter by today's date
            pub_tag = item.find("pubDate") or item.find("published") or item.find("updated")
            if pub_tag and pub_tag.string:
                try:
                    pub_dt = parsedate_to_datetime(pub_tag.string.strip())
                except Exception:
                    try:
                        pub_dt = datetime.fromisoformat(pub_tag.string.strip().replace("Z", "+00:00"))
                    except Exception:
                        pub_dt = None
                if pub_dt:
                    if pub_dt.astimezone(ET).date() != today_et:
                        continue

            desc_tag = item.find("description")
            summary = ""
            if desc_tag and desc_tag.text:
                raw = desc_tag.text.strip()
                summary = BeautifulSoup(raw, "html.parser").get_text(strip=True) if "<" in raw else raw
                if len(summary) > 200:
                    summary = summary[:197] + "…"

            results.append({"title": title, "summary": summary})
            if len(results) >= max_items:
                break

        return results
    except Exception as e:
        logger.warning(f"RSS fetch failed for {url}: {e}")
        return []


def fetch_rss_news() -> dict[str, list[dict]]:
    """Fetch today's headlines from all tracked RSS sources."""
    feeds = {}
    for name, url in _RSS_SOURCES:
        items = _parse_rss_items(url, max_items=3)
        if items:
            feeds[name] = items
    return feeds


# ── 2. Forex Factory — high-impact USD events ────────────────────────────────
_ff_cache: dict = {"data": None, "fetched_at": None}
_FF_CACHE_TTL = timedelta(minutes=30)

def _fetch_ff_raw() -> list[dict]:
    """Fetch the weekly calendar JSON, with caching to avoid rate limits."""
    now = datetime.now(ET)
    if (_ff_cache["data"] is not None
            and _ff_cache["fetched_at"] is not None
            and (now - _ff_cache["fetched_at"]) < _FF_CACHE_TTL):
        return _ff_cache["data"]

    import time as _time
    url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=_HEADERS, timeout=10)
            if resp.status_code == 429:
                _time.sleep(5 * (attempt + 1))
                continue
            resp.raise_for_status()
            data = resp.json()
            _ff_cache["data"] = data
            _ff_cache["fetched_at"] = now
            return data
        except Exception as e:
            if attempt == 2:
                logger.error(f"Forex Factory data fetch failed: {e}")
            _time.sleep(3)
    # Return cached data if available, even if stale
    return _ff_cache["data"] or []


def fetch_forex_factory_calendar() -> list[dict]:
    """
    Fetch this week's high-impact USD events from Forex Factory data feed.
    Filters to today's events only.
    Returns list of dicts with 'time', 'event', 'forecast', 'previous', 'actual'.
    """
    events = []
    data = _fetch_ff_raw()
    today_et = datetime.now(ET).date()

    for ev in data:
        # Filter: USD only, High impact only
        if ev.get("country") != "USD" or ev.get("impact") != "High":
            continue

        # Filter: today's events only
        date_str = ev.get("date", "")
        if not date_str:
            continue
        try:
            ev_dt = datetime.fromisoformat(date_str)
            if ev_dt.date() != today_et:
                continue
            event_time = ev_dt.strftime("%I:%M%p").lstrip("0").lower()
        except (ValueError, TypeError):
            event_time = ""

        events.append({
            "date": today_et.strftime("%b %d"),
            "time": event_time,
            "event": ev.get("title", ""),
            "forecast": ev.get("forecast", "").strip(),
            "previous": ev.get("previous", "").strip(),
            "actual": ev.get("actual", "").strip() if ev.get("actual") else "",
        })

    return events


# ── 3. VIX & VXN volatility data ─────────────────────────────────────────────
def fetch_volatility() -> dict:
    """
    Fetch current VIX (S&P 500 vol) and VXN (Nasdaq 100 vol) values.
    Returns dict with 'vix' and 'vxn', each containing 'price', 'change', 'change_pct'.
    """
    result = {}
    for label, ticker in [("vix", "^VIX"), ("vxn", "^VXN")]:
        try:
            tk = yf.Ticker(ticker)
            hist = tk.history(period="2d", interval="1d")
            if hist.empty:
                result[label] = None
                continue
            current = float(hist["Close"].iloc[-1])
            if len(hist) >= 2:
                prev = float(hist["Close"].iloc[-2])
                change = current - prev
                change_pct = (change / prev) * 100
            else:
                change = 0.0
                change_pct = 0.0
            result[label] = {
                "price": current,
                "change": change,
                "change_pct": change_pct,
            }
        except Exception as e:
            logger.error(f"Volatility fetch failed for {ticker}: {e}")
            result[label] = None
    return result


# ── 4. Fear & Greed Index ─────────────────────────────────────────────────────
def fetch_fear_and_greed() -> dict | None:
    """
    Fetch the current Fear & Greed Index from alternative.me.
    Returns dict with 'value' (0-100) and 'classification'.
    """
    try:
        resp = requests.get(
            "https://api.alternative.me/fng/?limit=1&format=json",
            headers=_HEADERS, timeout=10
        )
        resp.raise_for_status()
        entry = resp.json()["data"][0]
        value = int(entry["value"])
        classification = entry["value_classification"]
        return {"value": value, "classification": classification}
    except Exception as e:
        logger.error(f"Fear & Greed fetch failed: {e}")
        return None


# ── 5. Pre-market futures ─────────────────────────────────────────────────────
def fetch_premarket_futures() -> dict:
    """
    Fetch ES (S&P 500) and NQ (Nasdaq 100) futures.
    Returns dict with 'es' and 'nq', each with 'price', 'change', 'change_pct'.
    """
    result = {}
    for label, ticker in [("es", "ES=F"), ("nq", "NQ=F")]:
        try:
            hist = yf.Ticker(ticker).history(period="5d", interval="1d")
            if len(hist) < 2:
                result[label] = None
                continue
            prev  = float(hist["Close"].iloc[-2])
            current = float(hist["Close"].iloc[-1])
            change = current - prev
            change_pct = (change / prev) * 100
            result[label] = {
                "price": current,
                "change": change,
                "change_pct": change_pct,
            }
        except Exception as e:
            logger.error(f"Futures fetch failed for {ticker}: {e}")
            result[label] = None
    return result


# ── 6. Session summary (end of day) ──────────────────────────────────────────
def fetch_session_summary() -> dict:
    """
    Fetch today's session data for MES and MNQ.
    Returns open, high, low, close, points change, % change.
    Also includes VIX and VXN closing values.
    """
    from data_feed import TICKER_MAP
    result = {}

    for label, ticker in [("mes", "MES=F"), ("mnq", "MNQ=F")]:
        try:
            hist = yf.Ticker(ticker).history(period="2d", interval="1d")
            if len(hist) < 1:
                result[label] = None
                continue
            row = hist.iloc[-1]
            open_  = float(row["Open"])
            high   = float(row["High"])
            low    = float(row["Low"])
            close  = float(row["Close"])
            change = close - open_
            change_pct = (change / open_) * 100
            result[label] = {
                "open": open_, "high": high, "low": low, "close": close,
                "change": change, "change_pct": change_pct,
            }
        except Exception as e:
            logger.error(f"Session summary fetch failed for {ticker}: {e}")
            result[label] = None

    # VIX and VXN end of day
    for label, ticker in [("vix", "^VIX"), ("vxn", "^VXN")]:
        try:
            hist = yf.Ticker(ticker).history(period="2d", interval="1d")
            if not hist.empty:
                current = float(hist["Close"].iloc[-1])
                prev    = float(hist["Close"].iloc[-2]) if len(hist) >= 2 else current
                change  = current - prev
                change_pct = (change / prev) * 100
                result[label] = {"price": current, "change": change, "change_pct": change_pct}
            else:
                result[label] = None
        except Exception as e:
            logger.error(f"Session vol fetch failed for {ticker}: {e}")
            result[label] = None

    return result


def format_session_summary(data: dict) -> str:
    """Build the end-of-day session summary message."""
    now = datetime.now(ET)
    lines = [f"📊 *Resumen de Sesión*", f"_{_fecha_es(now)}_\n"]

    for label, name in [("mes", "MES — Micro S&P 500"), ("mnq", "MNQ — Micro Nasdaq 100")]:
        d = data.get(label)
        lines.append("─────────────────────────")
        if d:
            arrow   = "🟢" if d["change"] >= 0 else "🔴"
            trend   = "📈" if d["change"] >= 0 else "📉"
            sign    = "+" if d["change"] >= 0 else ""
            lines.append(f"{trend} *{name}*")
            lines.append(
                f"{arrow} Cierre: `{d['close']:,.2f}`  "
                f"({sign}{d['change']:.2f} pts / {sign}{d['change_pct']:.2f}%)"
            )
            lines.append(
                f"↕️ Rango: `{d['low']:,.2f}` — `{d['high']:,.2f}`  "
                f"_(+{d['high'] - d['low']:.2f} pts)_"
            )
        else:
            lines.append(f"⚪ *{name}* — _no disponible_")

    # VIX / VXN
    lines.append("─────────────────────────")
    lines.append("🌡️ *Volatilidad al Cierre*\n")
    for label, name in [("vix", "VIX  (S&P 500)"), ("vxn", "VXN  (Nasdaq 100)")]:
        d = data.get(label)
        if d:
            arrow = "🔺" if d["change"] >= 0 else "🔻"
            lines.append(
                f"{arrow} *{name}:* `{d['price']:.2f}`  "
                f"({d['change']:+.2f} / {d['change_pct']:+.1f}%)"
            )
        else:
            lines.append(f"⚪ *{name}:* _no disponible_")

    # Mood based on VIX
    vix = data.get("vix")
    if vix:
        v = vix["price"]
        if v < 15:
            mood = "😎 Baja volatilidad — sesión calmada"
        elif v < 20:
            mood = "😐 Volatilidad normal"
        elif v < 30:
            mood = "⚠️ Volatilidad elevada"
        else:
            mood = "🚨 Alta volatilidad — sesión de alto riesgo"
        lines.append(f"\n_{mood}_")

    return "\n".join(lines)


# ── Format the full pre-market report text ────────────────────────────────────
def _format_rss_section(rss_feeds: dict) -> list[str]:
    """Build the RSS news section lines."""
    lines = []
    lines.append("━━━━━━━━━━━━━━━━━━━━")
    lines.append("📡 *Fuentes de Noticias*\n")
    if rss_feeds:
        for source, items in rss_feeds.items():
            lines.append(f"*{source}:*")
            for item in items:
                lines.append(f"  • {item['title']}")
            lines.append("")
    else:
        lines.append("_Sin datos de fuentes disponibles._\n")
    return lines


def format_premarket_report(calendar: list, vol: dict, sentiment: dict | None = None, futures: dict | None = None) -> str:
    """Build the Markdown text for the Telegram pre-market report."""
    now = datetime.now(ET)
    lines = [
        f"📋 *REPORTE PRE-MARKET*",
        f"_{_fecha_es(now)}_\n",
    ]

    # ── Forex Factory calendar ────────────────────────────────────────────────
    lines.append("━━━━━━━━━━━━━━━━━━━━")
    lines.append("🔴 *Eventos de Alto Impacto (USD)*\n")
    if calendar:
        for ev in calendar:
            time_str = ev["time"] if ev["time"] else "Todo el día"
            fc = f"  |  Pron: `{ev['forecast']}`" if ev["forecast"] else ""
            pv = f"  |  Ant: `{ev['previous']}`" if ev["previous"] else ""
            ac = f"  |  Real: `{ev['actual']}`" if ev["actual"] else ""
            lines.append(f"⏰ `{time_str}` — *{ev['event']}*{fc}{pv}{ac}")
        lines.append("")
    else:
        lines.append("_Sin eventos de alto impacto en USD para hoy._\n")

    # ── Fear & Greed Index ────────────────────────────────────────────────────
    lines.append("━━━━━━━━━━━━━━━━━━━━")
    lines.append("🧠 *Sentimiento de Mercado*\n")
    if sentiment:
        val = sentiment["value"]

        # Spanish classification + emoji
        if val <= 25:
            cls_es = "Miedo Extremo"
            zone_emoji = "😱"
        elif val <= 45:
            cls_es = "Miedo"
            zone_emoji = "😨"
        elif val <= 55:
            cls_es = "Neutral"
            zone_emoji = "😐"
        elif val <= 75:
            cls_es = "Codicia"
            zone_emoji = "😊"
        else:
            cls_es = "Codicia Extrema"
            zone_emoji = "🤑"

        # Colored emoji bar (10 segments)
        # Zones: 1-2=🟥 3-4=🟧 5-6=🟨 7-8=🟩 9-10=💚
        zone_colors = ["🟥", "🟥", "🟧", "🟧", "🟨", "🟨", "🟩", "🟩", "💚", "💚"]
        filled = round(val / 10)
        bar = "".join(zone_colors[i] if i < filled else "⬜" for i in range(10))

        lines.append(f"{zone_emoji} *Fear & Greed:* {bar}")
        lines.append(f"_{cls_es}_ — `{val}/100`\n")
    else:
        lines.append("_No disponible._\n")

    # ── Pre-market Futures ────────────────────────────────────────────────────
    lines.append("━━━━━━━━━━━━━━━━━━━━")
    lines.append("📈 *Mercado de Futuros — Precio*\n")
    if futures:
        labels = [("es", "ES  (S&P 500)"), ("nq", "NQ  (Nasdaq 100)")]
        for key, name in labels:
            data = futures.get(key)
            if data:
                arrow = "🔺" if data["change"] >= 0 else "🔻"
                lines.append(
                    f"{arrow} *{name}:* `{data['price']:,.2f}`  "
                    f"({data['change']:+.2f} / {data['change_pct']:+.2f}%)"
                )
            else:
                lines.append(f"⚪ *{name}:* _no disponible_")
        lines.append("")
    else:
        lines.append("_No disponible._\n")

    # ── Volatility ────────────────────────────────────────────────────────────
    lines.append("━━━━━━━━━━━━━━━━━━━━")
    lines.append("📊 *Volatilidad*\n")
    for label, name, index in [("vix", "VIX (S&P 500)", "MES"), ("vxn", "VXN (Nasdaq 100)", "MNQ")]:
        data = vol.get(label)
        if data:
            arrow = "🔺" if data["change"] >= 0 else "🔻"
            lines.append(
                f"{arrow} *{name}:* `{data['price']:.2f}`  "
                f"({data['change']:+.2f} / {data['change_pct']:+.1f}%)"
            )
        else:
            lines.append(f"⚪ *{name}:* _no disponible_")

    # ── Sentiment hint ────────────────────────────────────────────────────────
    vix_data = vol.get("vix")
    if vix_data:
        vix_val = vix_data["price"]
        if vix_val < 15:
            mood = "😎 Baja volatilidad — mercados calmados"
        elif vix_val < 20:
            mood = "😐 Volatilidad normal"
        elif vix_val < 30:
            mood = "⚠️ Volatilidad elevada — precaución"
        else:
            mood = "🚨 Alta volatilidad — miedo extremo"
        lines.append(f"\n_{mood}_")

    return "\n".join(lines)


# ── Format standalone news report ─────────────────────────────────────────────
def format_news_report(news: list, rss_feeds: dict = None) -> str:
    """Build the Markdown text for a standalone /news command."""
    now = datetime.now(ET)
    lines = [
        f"📰 *Noticias del Mercado — {_fecha_es_larga(now)}*",
        f"_Actualizado a las {now.strftime('%H:%M')} ET_\n",
        "━━━━━━━━━━━━━━━━━━━━\n",
    ]

    if news:
        for i, article in enumerate(news, 1):
            pub = f" — _{article['publisher']}_" if article.get("publisher") else ""
            lines.append(f"*{i}.* {article['title']}{pub}")
            if article.get("summary"):
                lines.append(f"   _{article['summary']}_")
            lines.append("")
    else:
        lines.append("_No hay noticias del mercado disponibles aún._")
        lines.append("_Las noticias suelen aparecer alrededor de las 6:00 AM ET._\n")

    if rss_feeds is not None:
        lines.extend(_format_rss_section(rss_feeds))

    return "\n".join(lines)
