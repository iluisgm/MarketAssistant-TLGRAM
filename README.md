# 📈 Trading Pivot Bot — Telegram

Real-time Telegram bot for **MES** and **MNQ** futures.
Sends chart images and alerts when price hits pivot levels.

---

## ⚡ Quick Start

### 1. Clone & install
```bash
pip install -r requirements.txt
```

### 2. Create your Telegram bot
1. Open Telegram → search **@BotFather**
2. Send `/newbot` → follow steps → copy the **token**

### 3. Configure
```bash
cp .env.example .env
# Edit .env and paste your token
```

### 4. Run
```bash
export TELEGRAM_BOT_TOKEN="your_token_here"
python bot.py
```

---

## 💬 Commands

| Command | Description |
|---|---|
| `/start` | Activate bot & enable alerts |
| `/stop` | Pause price alerts |
| `/chart MNQ 5M` | Chart image with pivot levels |
| `/chart MES 1H` | Chart image (1H timeframe) |
| `/pivots MNQ` | Show all 7 pivot levels |
| `/levels MES` | Price vs levels with marker |
| `/symbols` | List symbols & timeframes |

**Timeframes:** `5M` `15M` `1H` `4H` `1D`
**Symbols:** `MES` `MNQ`

---

## 🔔 Real-Time Alerts

Once `/start` is called, the bot monitors prices **every 20 seconds**.
When price comes within **0.5 points** of any level (PP, R1-R3, S1-S3),
it sends an automatic Telegram message.

---

## 📁 File Structure

```
trading_bot/
├── bot.py          ← Main bot logic & commands
├── data_feed.py    ← yfinance price data
├── pivots.py       ← Classic pivot calculations
├── chart.py        ← mplfinance chart generator
├── requirements.txt
└── .env.example
```

---

## ⚠️ Notes

- Uses **Yahoo Finance** (free, no API key needed)
- Futures data may have slight delay (~15 min outside RTH)
- For live RTH data, consider upgrading to **Tradovate API** or **Rithmic**
- Run 24/7 on a VPS (DigitalOcean, AWS EC2, etc.) for continuous monitoring
