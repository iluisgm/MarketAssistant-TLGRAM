"""Test script: sends the 4PM close message + session summary to all chat IDs."""
import asyncio
from telegram import Bot
from premarket import fetch_session_summary, format_session_summary

import dotenv, os
dotenv.load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
# Same subscriber list the bot keeps (written when someone sends /start)
import json
from pathlib import Path
CHAT_IDS = json.loads((Path(__file__).parent / "chat_ids.json").read_text())

CLOSE_MSG = (
    "🔔🔴 *¡El Mercado está CERRADO!* 4:00 PM ET\n\n"
    "🏁 ¡Eso es todo por la sesión de hoy!\n\n"
    "📓 *Rutina Post-Sesión:*\n"
    "• Registra tus operaciones — ganancias Y pérdidas\n"
    "• ¿Qué funcionó? ¿Qué no? ¿Por qué?\n"
    "• Aléjate de las pantallas — descansar es parte del juego\n\n"
    "_Los grandes traders revisan. Los élite reflexionan._ 🧠\n"
    "_¡Nos vemos mañana, campeón!_ 🌙⭐"
)

async def main():
    bot = Bot(token=TOKEN)
    print("Fetching session summary...")
    summary_data = await asyncio.to_thread(fetch_session_summary)
    summary_text = format_session_summary(summary_data)
    print("Sending session summary...")
    for cid in CHAT_IDS:
        await bot.send_message(cid, summary_text, parse_mode="Markdown")

    print("Done.")

asyncio.run(main())
