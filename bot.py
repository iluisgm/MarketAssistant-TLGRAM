import asyncio
import json
import logging
import os
import random
from datetime import datetime, time
from pathlib import Path
import pytz
from dotenv import load_dotenv
load_dotenv()

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from data_feed import get_ohlc_data, get_current_price, get_previous_day_ohlc, get_current_vwap
from pivots import calculate_classic_pivots, calculate_prior_levels, calculate_fib_extensions
from chart import generate_chart
from premarket import (
    fetch_forex_factory_calendar, fetch_volatility,
    fetch_fear_and_greed, fetch_premarket_futures,
    fetch_session_summary, format_session_summary,
    format_premarket_report,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ─── CONFIG ────────────────────────────────────────────────────────────────────
BOT_TOKEN      = os.getenv("TELEGRAM_BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
MONITOR_ACTIVE = False
ET             = pytz.timezone("America/New_York")
_CHAT_IDS_FILE = Path(__file__).parent / "chat_ids.json"

def _load_chat_ids() -> set[int]:
    try:
        if _CHAT_IDS_FILE.exists():
            return set(json.loads(_CHAT_IDS_FILE.read_text()))
    except Exception:
        pass
    return set()

def _save_chat_ids():
    try:
        _CHAT_IDS_FILE.write_text(json.dumps(list(CHAT_IDS)))
    except Exception as e:
        logger.error(f"Failed to save chat IDs: {e}")

CHAT_IDS: set[int] = _load_chat_ids()

SYMBOLS    = {"MES", "MNQ", "RTY", "MYM", "MCL"}
TIMEFRAMES = {"2M", "5M", "15M", "1H", "4H", "1D"}

_last_alerted: dict[str, str] = {}

# ─── HELPERS ────────────────────────────────────────────────────────────────────
def get_pivots(sym: str) -> dict[str, float] | None:
    try:
        prev = get_previous_day_ohlc(sym)
        return calculate_classic_pivots(prev["high"], prev["low"], prev["close"])
    except Exception as e:
        logger.error(f"get_pivots({sym}): {e}")
        return None

def get_key_levels(sym: str) -> dict[str, float] | None:
    try:
        prev = get_previous_day_ohlc(sym)
        levels = {}
        levels.update(calculate_prior_levels(prev["open"], prev["high"], prev["low"], prev["close"]))
        levels.update(calculate_fib_extensions(prev["high"], prev["low"]))
        return levels
    except Exception as e:
        logger.error(f"get_key_levels({sym}): {e}")
        return None

# ─── COMMANDS ───────────────────────────────────────────────────────────────────
def _register_chat(update: Update):
    cid = update.effective_chat.id
    if cid not in CHAT_IDS:
        CHAT_IDS.add(cid)
        _save_chat_ids()

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    _register_chat(update)
    global MONITOR_ACTIVE
    MONITOR_ACTIVE = True
    await update.message.reply_text(
        "🤖 *¡AsistTraderBot Activado!*\n\n"
        "Tu asistente de trading de futuros está activo.\n"
        "Esto es lo que puedo hacer por ti:\n\n"
        "─────────────────────────\n"
        "📊 *Gráficos*\n"
        "Velas japonesas con pivotes, VWAP y niveles clave\n"
        "Símbolos: `MES` `MNQ` `RTY` `MYM` `MCL`\n"
        "Temporalidades: `2M` `5M` `15M` `1H` `4H` `1D`\n"
        "→ `/chart` `[símbolo]` `[temporalidad]`\n\n"
        "─────────────────────────\n"
        "📋 *Reportes*\n"
        "→ `/premarket` — Sentimiento, VIX/VXN, futuros\n"
        "   y eventos de alto impacto del día\n"
        "→ `/volatility` — VIX y VXN en tiempo real\n\n"
        "─────────────────────────\n"
        "🔔 *Alertas de Precio* _(MES y MNQ)_\n"
        "Notificación automática al tocar niveles\n"
        "R3 · R2 · R1 · PP · S1 · S2 · S3 · VWAP\n"
        "→ Alertas *ACTIVADAS* · `/stop` para pausar\n\n"
        "─────────────────────────\n"
        "⏰ *Avisos Automáticos* _(Lun–Vie)_\n"
        "`7:00 AM` — 📋 Reporte pre-market\n"
        "`9:20 AM` — ⏰ Aviso 10 min antes de apertura\n"
        "`9:30 AM` — 🟢 Apertura del mercado\n"
        "`3:50 PM` — ⏰ Aviso 10 min antes del cierre\n"
        "`4:00 PM` — 🔴 Cierre + resumen de sesión\n"
        "📅 Recordatorios de eventos económicos\n"
        "   _(10 min antes y en el momento exacto)_\n\n"
        "─────────────────────────\n"
        "`/help` — ver todos los comandos",
        parse_mode="Markdown"
    )

async def cmd_stop(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    global MONITOR_ACTIVE
    MONITOR_ACTIVE = False
    await update.message.reply_text("⏸ Alertas pausadas. Usa /start para reanudar.")

async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    _register_chat(update)
    await update.message.reply_text(
        "📖 *AsistTraderBot — Referencia de Comandos*\n\n"
        "─────────────────────────\n"
        "📊 *Gráficos*\n"
        "`/chart` `[símbolo]` `[temporalidad]`\n"
        "Temporalidades: `2M` `5M` `15M` `1H` `4H` `1D`\n"
        "Símbolos: `MES` `MNQ` `RTY` `MYM` `MCL`\n\n"
        "─────────────────────────\n"
        "📋 *Reportes*\n"
        "`/premarket` — reporte pre-market completo\n"
        "  _Eventos de alto impacto · VIX/VXN · Gráficos MES/MNQ_\n"
        "`/volatility` — VIX y VXN en tiempo real\n\n"
        "─────────────────────────\n"
        "🔔 *Alertas de Precio* _(solo MES y MNQ)_\n"
        "`/start` — activar bot y alertas de precio\n"
        "`/stop` — pausar alertas de precio\n"
        "Niveles: `R3` `R2` `R1` `PP` `S1` `S2` `S3` `VWAP`\n\n"
        "─────────────────────────\n"
        "⏰ *Horario Automático (Lun–Vie)*\n"
        "`12:00 AM` — 😴 Modo sueño (alertas pausadas)\n"
        "`6:00 AM` — ☀️ Alertas se reanudan\n"
        "`7:00 AM` — 📋 Reporte pre-market automático\n"
        "`9:20 AM` — ⏰ 10 min antes de apertura\n"
        "`9:30 AM` — 🟢 Apertura del mercado\n"
        "`3:50 PM` — ⏰ 10 min antes del cierre\n"
        "`4:00 PM` — 🔴 Cierre del mercado\n\n"
        "─────────────────────────\n"
        "ℹ️ *Otros*\n"
        "`/symbols` — listar símbolos y temporalidades\n"
        "`/help` — mostrar este mensaje\n\n"
        "_Los niveles pivote se calculan automáticamente y se muestran_\n"
        "_solo cuando el precio ha operado cerca de ellos hoy._",
        parse_mode="Markdown"
    )

async def cmd_symbols(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📊 *Símbolos Disponibles:*\n"
        "• `MNQ` — Micro E-mini Nasdaq 100\n"
        "• `MES` — Micro E-mini S&P 500\n"
        "• `RTY` — Micro E-mini Russell 2000\n"
        "• `MYM` — Micro E-mini Dow Jones\n"
        "• `MCL` — Micro Crude Oil _(vía CL)_\n\n"
        "📐 *Temporalidades:* `2M` `5M` `15M` `1H` `4H` `1D`",
        parse_mode="Markdown"
    )

async def cmd_chart(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    _register_chat(update)
    args = ctx.args
    if len(args) < 2:
        await update.message.reply_text("Uso: `/chart MNQ 5M`", parse_mode="Markdown")
        return

    sym = args[0].upper()
    tf  = args[1].upper()

    if sym not in SYMBOLS:
        await update.message.reply_text(
            f"❌ Símbolo desconocido `{sym}`.\nDisponibles: `MNQ` `MES` `RTY` `MYM` `MCL`",
            parse_mode="Markdown"
        )
        return
    if tf not in TIMEFRAMES:
        await update.message.reply_text(
            f"❌ Temporalidad desconocida `{tf}`.\nDisponibles: `2M` `5M` `15M` `1H` `4H` `1D`",
            parse_mode="Markdown"
        )
        return

    msg = await update.message.reply_text(f"📊 Generando gráfico {sym} {tf}…")
    try:
        def _fetch_and_render():
            df         = get_ohlc_data(sym, tf)
            pivots     = get_pivots(sym)
            key_levels = get_key_levels(sym)
            if pivots is None:
                raise ValueError("No se pudieron obtener los datos de pivotes.")
            return generate_chart(df, sym, tf, pivots, key_levels or {}, full_24h=True)

        buf, vis_pivots, vis_key, vwap_val = await asyncio.to_thread(_fetch_and_render)

        lines = [f"📈 *{sym} — {tf}*\n"]

        if vis_pivots:
            piv_str = "  ".join(f"`{k}` {v:.2f}" for k, v in vis_pivots.items())
            lines.append(f"📊 *Pivotes:*\n{piv_str}")

        if vwap_val is not None:
            lines.append(f"〰️ *VWAP:* `{vwap_val:.2f}`")

        prior_keys = ["Prior High", "Prior Open", "Prior Close", "Prior Low"]
        prior_vals = {k: vis_key[k] for k in prior_keys if k in vis_key}
        if prior_vals:
            prior_str = "  ".join(f"`{k.split()[-1][0]}` {v:.2f}" for k, v in prior_vals.items())
            lines.append(f"📅 *OHLC Anterior:* {prior_str}")

        fib_vals = {k: v for k, v in vis_key.items() if "Ext" in k}
        if fib_vals:
            fib_str = "  ".join(f"`{k}` {v:.2f}" for k, v in fib_vals.items())
            lines.append(f"📐 *Fibs:*\n{fib_str}")

        caption = "\n".join(lines)

        await update.message.reply_photo(
            photo=buf,
            caption=caption,
            parse_mode="Markdown"
        )
        await msg.delete()
    except Exception as e:
        logger.error(e)
        await msg.edit_text(f"❌ Error: {e}")


async def cmd_volatility(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    _register_chat(update)
    msg = await update.message.reply_text("📊 Obteniendo datos de volatilidad…")
    try:
        vol = await asyncio.to_thread(fetch_volatility)

        lines = ["📊 *Volatilidad en Tiempo Real*\n"]
        for label, name in [("vix", "VIX (S&P 500)"), ("vxn", "VXN (Nasdaq 100)")]:
            data = vol.get(label)
            if data:
                arrow = "🔺" if data["change"] >= 0 else "🔻"
                lines.append(
                    f"{arrow} *{name}:* `{data['price']:.2f}`  "
                    f"({data['change']:+.2f} / {data['change_pct']:+.1f}%)"
                )
            else:
                lines.append(f"⚪ *{name}:* _no disponible_")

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

        now_et = datetime.now(ET).strftime("%H:%M ET")
        lines.append(f"\n_Actualizado a las {now_et}_")

        await msg.edit_text("\n".join(lines), parse_mode="Markdown")
    except Exception as e:
        logger.error(f"Volatility command error: {e}")
        await msg.edit_text(f"❌ Error obteniendo volatilidad: {e}")


async def cmd_premarket(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    _register_chat(update)
    msg = await update.message.reply_text("📋 Generando reporte pre-market…")
    try:
        def _build_report():
            calendar  = fetch_forex_factory_calendar()
            vol       = fetch_volatility()
            sentiment = fetch_fear_and_greed()
            futures   = fetch_premarket_futures()
            report    = format_premarket_report(calendar, vol, sentiment, futures)
            charts = {}
            for sym in ("MES", "MNQ"):
                df         = get_ohlc_data(sym, "5M")
                pivots     = get_pivots(sym)
                key_levels = get_key_levels(sym)
                if pivots is None:
                    continue
                buf, _, _, _ = generate_chart(df, sym, "5M", pivots, key_levels or {}, full_24h=True)
                charts[sym] = buf
            return report, charts

        report_text, charts = await asyncio.to_thread(_build_report)

        await msg.edit_text(report_text, parse_mode="Markdown")

        for sym, buf in charts.items():
            await update.message.reply_photo(
                photo=buf,
                caption=f"📈 *{sym} — 5M (24h)*",
                parse_mode="Markdown"
            )
    except Exception as e:
        logger.error(f"Premarket report error: {e}")
        await msg.edit_text(f"❌ Error generando reporte: {e}")

# ─── SLEEP MODE ────────────────────────────────────────────────────────────────
SLEEP_START = time(0, 0)
SLEEP_END   = time(6, 0)
_sleep_notified = False

def _is_sleep_hours() -> bool:
    now = datetime.now(ET).time()
    return SLEEP_START <= now < SLEEP_END

# ─── PRICE MONITOR ──────────────────────────────────────────────────────────────
ALERT_SYMBOLS = ("MES", "MNQ")
ALERT_LEVELS  = {"R3", "R2", "R1", "PP", "S1", "S2", "S3"}

async def price_monitor(app: Application):
    global _sleep_notified
    await asyncio.sleep(10)
    while True:
        if MONITOR_ACTIVE and CHAT_IDS:
            if _is_sleep_hours():
                if not _sleep_notified:
                    _sleep_notified = True
                    now_et = datetime.now(ET).strftime("%H:%M ET")
                    text = (
                        "😴 *Modo Sueño — Alertas Pausadas*\n\n"
                        f"_{now_et} — Las alertas estarán silenciadas hasta las 6:00 AM ET._\n"
                        "_El bot sigue activo. Usa_ `/stop` _para desactivar alertas._"
                    )
                    for cid in CHAT_IDS:
                        await app.bot.send_message(cid, text, parse_mode="Markdown")
                await asyncio.sleep(60)
                continue

            if _sleep_notified:
                _sleep_notified = False
                now_et = datetime.now(ET).strftime("%H:%M ET")
                text = (
                    "☀️ *Buenos Días — Alertas Activas*\n\n"
                    f"_{now_et} — Las alertas de precio están de vuelta._"
                )
                for cid in CHAT_IDS:
                    await app.bot.send_message(cid, text, parse_mode="Markdown")

            for sym in ALERT_SYMBOLS:
                try:
                    price = get_current_price(sym)
                    now_et = datetime.now(ET).strftime("%H:%M ET")

                    p = get_pivots(sym)
                    if p:
                        for lvl_key, lvl_val in p.items():
                            if lvl_key not in ALERT_LEVELS:
                                continue
                            if abs(price - lvl_val) <= 0.5:
                                alert_key = f"{sym}_{lvl_key}_{lvl_val:.0f}"
                                if _last_alerted.get(f"{sym}_{lvl_key}") != alert_key:
                                    _last_alerted[f"{sym}_{lvl_key}"] = alert_key
                                    emoji = "🔴" if "R" in lvl_key else ("🟢" if "S" in lvl_key else "⚪")
                                    text = (
                                        f"{emoji} *ALERTA DE PRECIO — {sym}*\n"
                                        f"Precio `{price:.2f}` tocó *{lvl_key}* en `{lvl_val:.2f}`\n"
                                        f"🕐 {now_et}"
                                    )
                                    for cid in CHAT_IDS:
                                        await app.bot.send_message(cid, text, parse_mode="Markdown")

                    vwap = get_current_vwap(sym)
                    if vwap is not None and abs(price - vwap) <= 0.5:
                        alert_key = f"{sym}_VWAP_{vwap:.0f}"
                        if _last_alerted.get(f"{sym}_VWAP") != alert_key:
                            _last_alerted[f"{sym}_VWAP"] = alert_key
                            text = (
                                f"〰️ *ALERTA VWAP — {sym}*\n"
                                f"Precio `{price:.2f}` tocó *VWAP* en `{vwap:.2f}`\n"
                                f"🕐 {now_et}"
                            )
                            for cid in CHAT_IDS:
                                await app.bot.send_message(cid, text, parse_mode="Markdown")

                except Exception as e:
                    logger.error(f"Monitor error {sym}: {e}")
        await asyncio.sleep(20)

# ─── SCHEDULED PRE-MARKET REPORT ──────────────────────────────────────────────
_GREETINGS = [
    "☀️🔥 *¡Buenos días, trader!* Aquí tienes tu Mini Reporte Pre-Market!\n"
    "_Mantén la disciplina. Sé consistente. Confía en el proceso._ 💪📈\n",

    "🌅💰 *¡A moler, trader!* Tu Reporte Pre-Market está listo!\n"
    "_Los campeones aparecen todos los días — ¡hagamos que hoy cuente!_ 🏆🔔\n",

    "☕📊 *¡Buenos días!* Hora de prepararse para la sesión!\n"
    "_La disciplina supera a la motivación. Sigue tu plan hoy._ 🎯✅\n",

    "🚀🔔 *¡Despierta, trader!* ¡Los mercados te llaman!\n"
    "_La consistencia es la ventaja. Una operación a la vez._ 🧠💎\n",

    "🌤️📈 *¡Buenos días!* ¡Esto es lo que se mueve hoy!\n"
    "_Sin FOMO. Sin operaciones de venganza. Solo ejecución._ 🎯🔥\n",

    "⚡💼 *¡Vamos, trader!* ¡Tu reporte diario está aquí!\n"
    "_El mercado premia la paciencia — espera tu setup._ 🕐🎯\n",

    "🏋️‍♂️📈 *¡Otro día, otra oportunidad!* El Pre-Market está listo!\n"
    "_Protege tu capital primero. Las ganancias siguen a la disciplina._ 🛡️💰\n",

    "🔔☕ *¡Buenos días!* ¡La campana está por sonar!\n"
    "_Planea la operación. Opera el plan. Sin excepciones._ 📋✨\n",

    "🌊🧠 *¡Mente calmada, ejecución precisa!* ¡Aquí está tu reporte!\n"
    "_Los mejores traders son aburridos. Sé aburrido. Sé rentable._ 💎📊\n",

    "💪🔥 *¡Nuevo día, nuevo comienzo!* ¡Revisemos los mercados!\n"
    "_Las pérdidas son matrícula. Las ganancias se ganan. Sigue aprendiendo._ 📚🎓\n",

    "🎯⏰ *¡Arriba, trader!* ¡Hora de hacer la tarea!\n"
    "_Las pequeñas ganancias se acumulan en grandes resultados. Mantén el rumbo._ 📈🏆\n",

    "🧊💰 *¡Frío como el hielo, enfocado como láser!* Tu reporte te espera!\n"
    "_Las emociones pierden dinero. Los sistemas lo ganan. Confía en el tuyo._ 🤖📊\n",

    "🌅🔑 *¡Buenos días!* ¿La clave del éxito? ¡Preparación!\n"
    "_El dinero está en la espera. Sé paciente, estate listo._ ⏳💎\n",

    "⚔️📈 *¡Los guerreros se preparan antes de la batalla!* ¡Aquí tu información!\n"
    "_La gestión de riesgo no es opcional — es tu superpoder._ 🛡️🔥\n",

    "🌟☕ *¡Otro día para mejorar!* ¡Reporte Pre-Market en camino!\n"
    "_No necesitas cada operación. Necesitas la operación correcta._ 🎯✅\n",
]

_premarket_sent_today = False

async def scheduled_premarket(app: Application):
    """Send the pre-market report automatically at 7:00 AM ET, Mon–Fri."""
    global _premarket_sent_today
    await asyncio.sleep(15)
    while True:
        now_et = datetime.now(ET)
        is_weekday = now_et.weekday() < 5
        is_time = now_et.hour == 7 and 0 <= now_et.minute < 1

        if not is_time:
            _premarket_sent_today = False

        if is_weekday and is_time and not _premarket_sent_today:
            _premarket_sent_today = True
            try:
                greeting = random.choice(_GREETINGS)
                calendar  = fetch_forex_factory_calendar()
                vol       = fetch_volatility()
                sentiment = fetch_fear_and_greed()
                futures   = fetch_premarket_futures()
                report    = format_premarket_report(calendar, vol, sentiment, futures)

                full_msg = greeting + "\n" + report

                charts = {}
                for sym in ("MES", "MNQ"):
                    df         = get_ohlc_data(sym, "5M")
                    pivots     = get_pivots(sym)
                    key_levels = get_key_levels(sym)
                    if pivots is None:
                        continue
                    buf, _, _, _ = generate_chart(df, sym, "5M", pivots, key_levels or {}, full_24h=True)
                    charts[sym] = buf

                if CHAT_IDS:
                    for cid in CHAT_IDS:
                        await app.bot.send_message(cid, full_msg, parse_mode="Markdown")
                        for sym, buf in charts.items():
                            buf.seek(0)
                            await app.bot.send_photo(
                                cid,
                                photo=buf,
                                caption=f"📈 *{sym} — 5M (24h)*",
                                parse_mode="Markdown",
                            )

                logger.info("Scheduled pre-market report sent.")
            except Exception as e:
                logger.error(f"Scheduled premarket error: {e}")

        await asyncio.sleep(30)

# ─── MARKET BELL NOTIFICATIONS ────────────────────────────────────────────────
_bell_flags = {
    "pre_open": False,
    "open": False,
    "pre_close": False,
    "close": False,
}

_PRE_OPEN_MSGS = [
    "⏰🔔 *¡10 Minutos para la Apertura!*\n\n"
    "🧠 Lista de verificación final:\n"
    "• Revisa tu watchlist y niveles clave\n"
    "• Coloca tus stop loss ANTES de entrar\n"
    "• Conoce tu riesgo máximo del día\n\n"
    "_No persigas la apertura. Deja que el mercado venga a ti._ 🎯\n"
    "_La paciencia paga — espera tu setup A+!_ 💎",

    "⏰🔔 *¡10 Minutos para la Apertura!*\n\n"
    "📋 Recordatorios de último momento:\n"
    "• Revisa si hay noticias de último minuto\n"
    "• Confirma tu sesgo — pero mantente flexible\n"
    "• Dimensiona tus posiciones correctamente\n\n"
    "_Los primeros 15 minutos son caos. Opera el plan, no el ruido._ 🧊\n"
    "_La disciplina es hacer lo correcto, no lo que se siente bien._ 💪",

    "⏰🔔 *¡10 Minutos para la Apertura!*\n\n"
    "🎯 Checklist pre-vuelo:\n"
    "• ¿Niveles pivote? ✅\n"
    "• ¿VWAP marcado? ✅\n"
    "• ¿Riesgo definido? ✅\n\n"
    "_Mente calmada, entradas precisas. Ya hiciste el trabajo._ 🧠\n"
    "_¡Ahora ejecuta con confianza!_ 🚀",
]

_OPEN_MSGS = [
    "🔔🟢 *¡El Mercado está ABIERTO!* 9:30 AM ET\n\n"
    "📈 ¡La campana sonó — la sesión está en vivo!\n\n"
    "_Mantén la paciencia durante la volatilidad de apertura._\n"
    "_Espera que los setups se desarrollen. Los mejores movimientos_\n"
    "_ocurren cuando estás preparado, no reactivo._ 🧊🎯\n\n"
    "💪 *¡Tengamos una gran sesión!*",

    "🔔🟢 *¡El Mercado está ABIERTO!* 9:30 AM ET\n\n"
    "🚀 ¡Estamos en vivo! ¡Deja que las velas cuenten la historia!\n\n"
    "_Primeros 15 min = salvajes. No te dejes sacudir._\n"
    "_Sigue tu plan. Respeta tus stops._\n"
    "_El mercado estará aquí todo el día._ ⏳📊\n\n"
    "🔥 *¡Opera inteligente, opera bien!*",

    "🔔🟢 *¡El Mercado está ABIERTO!* 9:30 AM ET\n\n"
    "⚡ ¡La arena está abierta — hora de ejecutar!\n\n"
    "_Recuerda: no tienes que operar la apertura._\n"
    "_A veces la mejor operación es no operar._\n"
    "_Espera claridad, luego actúa._ 🎯💎\n\n"
    "🏆 *¡Que cuente, trader!*",
]

_PRE_CLOSE_MSGS = [
    "⏰🔶 *¡10 Minutos para el Cierre!*\n\n"
    "📋 Checklist de fin de día:\n"
    "• Cierra o reduce posiciones abiertas\n"
    "• Asegura tus ganancias — no las devuelvas\n"
    "• Revisa tus operaciones para el journal\n\n"
    "_Protege lo que ganaste hoy._ 🛡️💰\n"
    "_El mercado abre de nuevo mañana._ 🌅",

    "⏰🔶 *¡10 Minutos para el Cierre!*\n\n"
    "🧹 Hora de cerrar la sesión:\n"
    "• ¿Tienes runners? Pon trailing stops\n"
    "• No entres operaciones nuevas tan tarde\n"
    "• Respira — sobreviviste un día más\n\n"
    "_Los ganadores gestionan el riesgo al cierre._ 🎯\n"
    "_No dejes que un buen día se arruine en 10 minutos._ 🧠",

    "⏰🔶 *¡10 Minutos para el Cierre!*\n\n"
    "🏁 La meta está cerca:\n"
    "• Evalúa tu P&L — ¿seguiste el plan?\n"
    "• Cierra lo que no quieras mantener overnight\n"
    "• Anota tus lecciones mientras están frescas\n\n"
    "_Cerrar bien es tan importante como abrir bien._ 💎\n"
    "_Termina el día con disciplina._ ✅",
]

_CLOSE_MSGS = [
    "🔔🔴 *¡El Mercado está CERRADO!* 4:00 PM ET\n\n"
    "🏁 ¡Eso es todo por la sesión de hoy!\n\n"
    "📓 *Rutina Post-Sesión:*\n"
    "• Registra tus operaciones — ganancias Y pérdidas\n"
    "• ¿Qué funcionó? ¿Qué no? ¿Por qué?\n"
    "• Aléjate de las pantallas — descansar es parte del juego\n\n"
    "_Los grandes traders revisan. Los élite reflexionan._ 🧠\n"
    "_¡Nos vemos mañana, campeón!_ 🌙⭐",

    "🔔🔴 *¡El Mercado está CERRADO!* 4:00 PM ET\n\n"
    "✅ ¡Sesión completada! Hora de descomprimirse.\n\n"
    "📓 *Antes de irte:*\n"
    "• Captura tus mejores y peores operaciones\n"
    "• Escribe una cosa que mejorarás el próximo día\n"
    "• Celebra tu disciplina, no solo tu P&L\n\n"
    "_La consistencia no se construye en un día — se construye cada día._ 💪\n"
    "_Descansa, recarga, vuelve más fuerte._ 🔋🌙",

    "🔔🔴 *¡El Mercado está CERRADO!* 4:00 PM ET\n\n"
    "🎬 ¡Eso es todo por hoy!\n\n"
    "📓 *Reflexión de Fin de Día:*\n"
    "• ¿Seguiste tus reglas hoy?\n"
    "• ¿Operaciones emocionales? Aprende de ellas\n"
    "• Prepara tu watchlist con tiempo\n\n"
    "_La mejor inversión que puedes hacer es en ti mismo._ 📚\n"
    "_Buenas noches, trader. Te presentaste — eso importa._ 🌙💎",
]

# Mensajes especiales para el cierre del viernes
_CLOSE_MSGS_FRIDAY = [
    "🔔🔴 *¡El Mercado está CERRADO!* 4:00 PM ET\n\n"
    "🎉 *¡Eso es todo por esta semana!*\n\n"
    "📓 *Rutina de Fin de Semana:*\n"
    "• Registra todas tus operaciones de la semana\n"
    "• ¿Qué funcionó? ¿Qué mejorarás la próxima semana?\n"
    "• Aléjate de las pantallas — el mercado reabre el lunes\n\n"
    "_Los grandes traders revisan. Los élite reflexionan._ 🧠\n"
    "_¡Buen fin de semana, campeón! Descansa bien._ 🌙⭐",

    "🔔🔴 *¡El Mercado está CERRADO!* 4:00 PM ET\n\n"
    "✅ *¡Semana completada!* Hora de desconectarse.\n\n"
    "📓 *Antes de cerrar la semana:*\n"
    "• Captura tus mejores y peores operaciones\n"
    "• Escribe una lección clave de esta semana\n"
    "• Celebra tu disciplina — te lo mereces\n\n"
    "_La consistencia se construye semana a semana._ 💪\n"
    "_Recarga energías — el lunes volvemos con todo._ 🔋🌙",

    "🔔🔴 *¡El Mercado está CERRADO!* 4:00 PM ET\n\n"
    "🎬 *¡Fin de semana! Los mercados reabren el lunes.*\n\n"
    "📓 *Reflexión Semanal:*\n"
    "• ¿Seguiste tus reglas esta semana?\n"
    "• ¿Operaciones emocionales? Aprende y sigue adelante\n"
    "• Usa el fin de semana para preparar la semana siguiente\n\n"
    "_La mejor inversión que puedes hacer es en ti mismo._ 📚\n"
    "_Buenas noches, trader. Disfruта el descanso — lo ganaste._ 🌙💎",
]


async def market_bell_alerts(app: Application):
    global _bell_flags
    await asyncio.sleep(15)
    while True:
        now_et = datetime.now(ET)
        is_weekday = now_et.weekday() < 5
        h, m = now_et.hour, now_et.minute

        if not (h == 9 and 20 <= m < 31) and not (h == 15 and 50 <= m <= 59) and not (h == 16 and m < 1):
            _bell_flags = {k: False for k in _bell_flags}

        if is_weekday and CHAT_IDS:
            msg = None

            if h == 9 and 20 <= m < 21 and not _bell_flags["pre_open"]:
                _bell_flags["pre_open"] = True
                msg = random.choice(_PRE_OPEN_MSGS)

            elif h == 9 and 30 <= m < 31 and not _bell_flags["open"]:
                _bell_flags["open"] = True
                msg = random.choice(_OPEN_MSGS)

            elif h == 15 and 50 <= m < 51 and not _bell_flags["pre_close"]:
                _bell_flags["pre_close"] = True
                msg = random.choice(_PRE_CLOSE_MSGS)

            elif h == 16 and 0 <= m < 1 and not _bell_flags["close"]:
                _bell_flags["close"] = True
                is_friday = now_et.weekday() == 4
                msg = random.choice(_CLOSE_MSGS_FRIDAY if is_friday else _CLOSE_MSGS)

                # Send close message first, then session summary
                for cid in CHAT_IDS:
                    try:
                        await app.bot.send_message(cid, msg, parse_mode="Markdown")
                    except Exception as e:
                        logger.error(f"Bell alert error: {e}")

                # Session summary
                try:
                    summary_data = await asyncio.to_thread(fetch_session_summary)
                    summary_text = format_session_summary(summary_data)
                    for cid in CHAT_IDS:
                        await app.bot.send_message(cid, summary_text, parse_mode="Markdown")
                except Exception as e:
                    logger.error(f"Session summary error: {e}")
                continue

            if msg:
                for cid in CHAT_IDS:
                    try:
                        await app.bot.send_message(cid, msg, parse_mode="Markdown")
                    except Exception as e:
                        logger.error(f"Bell alert error: {e}")

        await asyncio.sleep(15)

# ─── HIGH-IMPACT EVENT REMINDERS ─────────────────────────────────────────────
_event_reminders_sent: set[str] = set()

async def event_reminders(app: Application):
    global _event_reminders_sent
    await asyncio.sleep(20)

    last_fetch_date = None
    cached_events = []

    while True:
        now_et = datetime.now(ET)
        is_weekday = now_et.weekday() < 5
        today = now_et.date()

        if last_fetch_date != today:
            _event_reminders_sent.clear()
            last_fetch_date = today
            cached_events = []

        if is_weekday and CHAT_IDS:
            if not cached_events:
                try:
                    cached_events = await asyncio.to_thread(fetch_forex_factory_calendar)
                except Exception as e:
                    logger.error(f"Event reminder fetch error: {e}")

            for ev in cached_events:
                event_time_str = ev.get("time", "")
                event_name = ev.get("event", "")
                if not event_time_str or not event_name:
                    continue

                try:
                    ev_time = datetime.strptime(event_time_str, "%I:%M%p").time()
                except ValueError:
                    continue

                ev_dt = ET.localize(datetime.combine(today, ev_time))
                mins_until = (ev_dt - now_et).total_seconds() / 60

                reminder_key = f"{event_name}@{event_time_str}"
                if 9 <= mins_until <= 11 and reminder_key not in _event_reminders_sent:
                    _event_reminders_sent.add(reminder_key)

                    forecast = ev.get("forecast", "")
                    previous = ev.get("previous", "")
                    fc_line = f"\n📊 Pronóstico: `{forecast}`  |  Anterior: `{previous}`" if forecast or previous else ""

                    text = (
                        f"🚨🔴 *¡EVENTO DE ALTO IMPACTO en 10 minutos!*\n\n"
                        f"⏰ `{event_time_str.upper()}` — *{event_name}*{fc_line}\n\n"
                        f"⚠️ _Se espera alta volatilidad._\n"
                        f"_Ajusta stops, reduce tamaño, o quédate fuera._\n"
                        f"_Protege tu capital — el mercado seguirá aquí después._ 🛡️💎"
                    )

                    for cid in CHAT_IDS:
                        try:
                            await app.bot.send_message(cid, text, parse_mode="Markdown")
                        except Exception as e:
                            logger.error(f"Event reminder error: {e}")

                # ── En el momento exacto del evento ───────────────────────
                live_key = f"{event_name}@{event_time_str}_live"
                if -1 <= mins_until <= 1 and live_key not in _event_reminders_sent:
                    _event_reminders_sent.add(live_key)
                    text = (
                        f"🔴🔔 ⏰ `{event_time_str.upper()}` — *{event_name}*\n"
                        f"_¡Sucediendo ahora! Mantente alerta._ 👁️📊"
                    )
                    for cid in CHAT_IDS:
                        try:
                            await app.bot.send_message(cid, text, parse_mode="Markdown")
                        except Exception as e:
                            logger.error(f"Event live alert error: {e}")

        await asyncio.sleep(15)

# ─── MAIN ────────────────────────────────────────────────────────────────────────
async def post_init(app: Application):
    asyncio.create_task(price_monitor(app))
    asyncio.create_task(scheduled_premarket(app))
    asyncio.create_task(market_bell_alerts(app))
    asyncio.create_task(event_reminders(app))

def main():
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )
    app.add_handler(CommandHandler("start",     cmd_start))
    app.add_handler(CommandHandler("stop",      cmd_stop))
    app.add_handler(CommandHandler("chart",     cmd_chart))
    app.add_handler(CommandHandler("premarket", cmd_premarket))
    app.add_handler(CommandHandler("symbols",   cmd_symbols))
    app.add_handler(CommandHandler("volatility", cmd_volatility))
    app.add_handler(CommandHandler("help",      cmd_help))
    logger.info("Bot started!")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
