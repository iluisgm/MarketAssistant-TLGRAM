# MarketAssistant: futures pivot alerts on Telegram

![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Telegram](https://img.shields.io/badge/Telegram-bot-26A5E4?logo=telegram&logoColor=white)
![Data](https://img.shields.io/badge/data-Yahoo%20Finance-6001D2)

A Telegram bot for micro futures traders. It watches MES and MNQ, sends an alert when price comes
within half a point of a pivot level or VWAP, and draws a chart with every level marked on request.
A morning pre-market report and bell reminders come on their own on weekdays.

![MNQ 5-minute chart from the bot, with pivots, Fibonacci extensions, prior-day levels and VWAP](docs/images/chart-mnq-5m.png)

## Why it exists

I trade MES and MNQ around the classic daily pivots. Re-drawing those levels every morning and
watching for price to reach them took attention away from the trade itself. The bot does the
arithmetic from the prior day's numbers and taps me on the shoulder when a level is close.

## What it does

- **Level alerts.** Every 20 seconds it checks MES and MNQ against the classic pivots (PP, R1 to R3,
  S1 to S3) and VWAP, and alerts when price is within 0.5 points. Quiet from midnight to 6 AM ET.
- **Charts on request.** `/chart MNQ 5M` returns a candlestick chart with pivots, prior-day open,
  high, low and close, Fibonacci extensions, VWAP and volume, like the one above.
- **Pre-market report** at 7:00 AM ET on weekdays: index futures, market news, the day's high-impact USD
  events from Forex Factory, VIX and VXN, and the Fear and Greed index. Also on demand with `/premarket`.
- **Bell and event reminders** before the 9:30 open and the 4:00 PM close, and ahead of
  high-impact economic releases.

Bot messages are in Spanish.

| Command | What it does |
|---|---|
| `/start` | Subscribe this chat to alerts |
| `/stop` | Pause alerts |
| `/chart MNQ 5M` | Chart with all levels (MES, MNQ, RTY, MYM, MCL; 2M, 5M, 15M, 1H, 4H, 1D) |
| `/premarket` | Pre-market report now |
| `/volatility` | VIX and VXN snapshot |
| `/symbols` | Symbols and timeframes available |
| `/help` | Command list |

## How it works

```
bot.py        commands, alert loop, scheduled messages
data_feed.py  price bars from Yahoo Finance (yfinance), with timeouts
pivots.py     classic pivots, prior-day levels, Fibonacci extensions
chart.py      chart rendering with mplfinance
premarket.py  news, economic calendar, VIX/VXN, Fear and Greed
```

Subscribed chats are saved in `chat_ids.json` when someone sends `/start`. That file and `.env`
stay out of git.

## Tech stack

Python, python-telegram-bot, yfinance, pandas, mplfinance and matplotlib, BeautifulSoup for the news pages.

## Getting started

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. Install and configure:

   ```bash
   pip install -r requirements.txt
   cp .env.example .env    # then paste the token into TELEGRAM_BOT_TOKEN
   python bot.py
   ```

3. Send `/start` to your bot.

## Status

Working, run on my own PC. Yahoo Finance data can lag by a few minutes, so treat alerts as a heads-up,
not an execution signal. `test_close.py` sends the 4 PM close summary once, for testing.

## License

No license file yet. Ask before reusing the code.
