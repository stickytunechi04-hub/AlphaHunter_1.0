# AlphaHunter 1.0

A meme-coin scanner that watches new and older DEX coins 24/7, blocks scams
(rug check, honeypot check, copycat names), sends alerts to your phone, and
**tracks every alert honestly** so you can see whether a strategy really makes
money before risking any.

> ⚠ Not financial advice. Most meme coins lose money. This bot is a research and
> safety tool; no strategy here is proven profitable yet.

## Where it stands (Dec 2026)

| Strategy | What | Result so far (after 3% costs) |
|---|---|---|
| 🏛 **Survivor** | coins 3+ days old, climbing calmly with real buyers | ≈ break-even (+0.7%/trade, n=33): **learning mode only** ($3 trades, $10 loss limit) |
| 🏛2 **Survivor v2** | Solana only, 7+ days old, sell +30% / 6h | silent paper test, needs 30 trades |
| 🏛~ Survivor-loose | relaxed Survivor rules | silent, losing (−3.3%) |
| 🚀 Launch | brand-new coins | silent, losing badly (−7%; half die within 24h) |
| 👛 Wallets / one wallet | copy "smart" wallets | silent, losing |

**The rule:** real money only grows when a strategy stays ✅ profitable after costs
over **30+ trades**. Check weekly with `--scorecard` and `--research`.

## Everyday use

| Do this | Command |
|---|---|
| Start the bot (auto-restarts on crash) | double-click `start_alphahunter.bat` (or `python main.py --watch`) |
| Results of every strategy | `python main.py --scorecard` |
| Which coin details / buy timing / sell targets work | `python main.py --research` |
| Check any coin for scam signs | `python main.py --check-coin ADDRESS` (or 🔎 in the phone app) |
| Log a real trade | `python main.py --bought SYMBOL 3` · `--sold TRADE 3.40` · `--trades` · `--delete-trade N` |
| Phone app setup / show PIN again | `python main.py --phone-setup` |
| Phone alerts setup (ntfy) | `python main.py --ntfy-setup` |
| Dashboard on the PC | `python main.py --dashboard` |
| Run the tests | `python -m pytest -q` |

Update the bot on the PC:

```bash
cd C:\Users\HP\AlphaHunter_live\AlphaHunter_1.0
taskkill /IM python.exe /F
git pull origin claude/stoic-hamilton-iylarh
Start-Process .\start_alphahunter.bat
```

## 📱 Phone app

While the bot runs, a private phone app is served on your Wi-Fi/hotspot
(`http://PC-IP:8060`, PIN-protected, home network only; new address links are sent
through ntfy when the PC's IP changes). It shows: bot status, Survivor and v2 results,
latest Survivor alerts (Copy / Buy buttons), 🔎 **Check a coin**, your real-trade
journal with sell-by times, and the 📋 trading rules. Real trades are stored in
`real_trades.json` (never committed); new buys are refused once losses reach
`REAL_LOSS_LIMIT`.

## 🔔 Alerts

Phone alerts go through the free **ntfy** app (`NTFY_TOPIC` in `.env`, keep the topic
private). Telegram also works if a bot token is set. Only 🏛 Survivor alerts are sent;
everything else is tracked silently. 🎯 "+50% since alert" messages are for people
who already bought. **They are not buy signals.**

## 🔬 Research (`--research`)

Splits Survivor + Survivor-loose results by chain, 1h/24h rise, liquidity, market cap,
buy ratio, trades, turnover, age, hour and score; compares sell targets (+10/20/30%);
and replays the 5-minute price path to test **buy timing** (buy at the alert, on a
−5/−10/−20% dip, or after a +5% confirmation). Groups under 10 trades are mostly luck.
Findings so far: Solana and older coins do a bit better; waiting for a dip helps a
little; nothing is clearly profitable yet.

## 🎬 TikTok content

`content/tiktok/` holds the short scam-awareness videos made from the bot's data,
plus their HTML sources and `render.js` to re-render them (see its README).

## Strategies

| Strategy | Coins | Telegram |
|---|---|---|
| 🏛 **survivor** | survived the rug phase: ≥3 days old, ≥$100K liquidity, $250K–$100M mcap, ≥100 trades/h, net buying, +3–40% 1h, 0–150% 24h, not dropping now, actually moving (≥10% swing in 1h/6h/24h, 24h volume ≥ liquidity), no tokenized stocks / wrapped coins / stablecoins, passes rug check | yes (`STRATEGY_NOTIFY`) |
| 🚀 **launch** | the original brand-new-coin strategy | silent paper tracking (it lost money in testing) |

Coins come from DexScreener feeds **plus GeckoTerminal trending pools** (Solana, Base, BSC, Ethereum).
The scorecard reports each strategy separately; the exit simulator deducts
`TRADE_COST_PCT` (3%) per round trip. The scorecard's **⚡ Fast-sell test** simulates "sell at +20/30/50%, optional -20% stop-loss, else sell after 1h" using exact first-hit times (only alerts recorded after this feature; settings `FASTSELL_*`). Every 20 scans the console prints why survivor candidates were rejected, including near misses that failed only one rule (`SURVIVOR_REJECT_SUMMARY_SCANS`). **Paper-trade until the survivor scorecard is
positive over 30+ alerts after costs.**

## Setup (once)

```bash
cd AlphaHunter_1.0
pip install -r requirements.txt
cp .env.example .env        # then put your bot token + chat id in .env
python main.py --test-alert # should arrive in Telegram
```

Getting the Telegram values:
1. In Telegram, message **@BotFather** → `/newbot` → copy the token.
2. Send your new bot any message.
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy the `"chat":{"id": ...}` number.

## Run live alerts

```bash
python main.py --watch              # scans every 30s, alerts to ntfy / Telegram
python main.py --watch --dry-run    # same, but prints alerts instead
python main.py --watch --mode aggressive   # many more alerts
python main.py --watch --interval 120
```

Keep it running 24/7 on a VPS with `nohup python main.py --watch > hunter.log 2>&1 &`
(or tmux / systemd). It survives API errors and backs off automatically.

## Alert rules (`config.py`)

| Setting | Default | Meaning |
|---|---|---|
| `ALERT_MODE` | balanced | `aggressive` 50/45/20, `balanced` 60/55/12, `strict` 70/60/8 (score/conf/max risk; risk is 0-40) |
| `ALERT_MIN_LIQUIDITY` | 30000 | hard gate in every mode |
| `ALERT_REQUIRE_NET_BUYING` | True | 1h buys must beat 1h sells |
| `ALERT_MAX_DROP_1H` / `ALERT_MAX_PUMP_1H` | -10 / 200 | skip dumping or overextended coins |
| `ALERT_MAX_PER_TOKEN` | 3 | lifetime cap per token |
| `ALERT_RESCORE_JUMP` | 8 | UPGRADE needs this jump AND a better grade, price not lower |
| `ALERT_COOLDOWN` | 10800 | STILL HOT repeat needs 3h and price +10% since last alert |
| `ALERT_MAX_PER_SCAN` | 5 | anti-spam cap |

Already-alerted tokens are remembered in `alert_state.json`, so restarts don't re-spam.

## Safety checks (rug / honeypot)

Before any alert is sent, the coin is checked:

| Chain | Checker | Blocks |
|---|---|---|
| solana | [RugCheck](https://rugcheck.xyz) | marked rugged, mint/freeze authority active, any "danger" risk (e.g. top-10 holders), warn risks about rugs/insiders/bundles |
| ethereum, bsc, base, arbitrum, polygon, avalanche, optimism | [GoPlus](https://gopluslabs.io) | honeypot, can't sell, tax > 10%, owner can change balances/tax, hidden owner, closed source, top-10 wallets > 40% |
| others (elysium, robinhood, …) | none | alert is sent with "⚠ No rug check available" (`SAFETY_UNSUPPORTED = "block"` to skip them) |

If the checker is unreachable the alert is skipped and retried next scan (`SAFETY_ON_ERROR`).

Test the checker on any token:

```bash
python main.py --check-token solana <MINT>
python main.py --check-token bsc <ADDRESS> --raw     # --raw shows the API fields
```

Also: **copycat filter** (several tokens with the same name in 24h are all skipped)
and **one alert per token** (`ALERT_REPEATS = False`).

## Result tracking

Every alert is saved to `alert_history.json` and its price is checked again
**1h, 6h and 24h** later (`TRACK_CHECKPOINTS_HOURS`). Each check sends a
Telegram follow-up (📈 / 📉 / 🚀, or 💀 if the pool disappeared).
The highest price seen in later scans is kept as the "peak".
Recent alerts (24h) are also price-checked every 5 minutes, and a 🎯 message is sent
the first time a coin is **+50%, +100%, +200%, +400%** since its alert (`TRACK_PROFIT_MILESTONES`).

```bash
python main.py --scorecard          # win rate, average %, best/worst, peaks, by grade
python main.py --scorecard --send   # also post it to Telegram
python main.py --scorecard --details   # one line per alert
```

**Exit simulator** (in the scorecard): what $100 per NEW alert would have returned
with different exit rules — hold 1h/6h/24h, sell all/half at +50% or 2x (else at 6h).
Alerts from before timing was recorded are estimated from their peak.

**Shadow tracking:** coins that passed every score/quality rule but were stopped
only by the rug check or the copycat filter are tracked silently (no Telegram)
and shown separately in the scorecard as 👻. If blocked coins do worse than the
alerts, the filters are earning their keep. (Coins blocked because the rug-check
API was unreachable are not shadow-tracked.)

If the PC was off when a check was due, the earlier missed checks are skipped
and only the latest one runs, labelled with the real time since the alert.

## Replay real alerts

```bash
python -m tests.replay_real_alerts
```

## Tests

```bash
python -m unittest discover -s tests -t .
```

⚠ Not financial advice. Scores are heuristics on public DEX data.


## 👛 Wallet-following test (silent, paper only)

Reads recent trades of the pools the scanner sees (GeckoTerminal, free, no key),
remembers each wallet's first buy of each coin, and judges it with the real price
1 hour later (after 3% costs). Wallets with 5+ judged buys, +10% average and a 50%+
win rate become "smart"; wallets buying 15+ different coins an hour are treated as
bots. When 2+ smart wallets buy the same coin within 30 minutes and it passes the
rug check, a silent **WALLETS** paper alert is recorded and scored in the scorecard
like every other strategy. Settings: `WALLET_*` in config.py.

    python main.py --check-wallets     # test the trade data source on one live pool


## 📊 Dashboard

    python main.py --dashboard     # or double-click start_dashboard.bat

Opens http://127.0.0.1:8050 in your browser: each strategy's status (Testing /
Promising / Proven / Losing), progress to 30 results, every sell plan, the rug
check and copycat filter, smart wallets, and a searchable signal list. It only
reads the bot's files and is reachable from this PC only. Refreshes every minute.


## 🤖 Telegram commands

While the live watch runs, type in your bot chat: `/status`, `/scorecard`,
`/signals`, `/wallets`, `/help`. Only your own chat (TELEGRAM_CHAT_ID) gets answers;
commands are read-only.


## 🔎 Coin checker, sell plan, daily summary, public page

- **/check ADDRESS** in Telegram (or just paste an address), or `python main.py --check-coin ADDRESS`:
  rug/honeypot check, insiders, top holders, copycat names, liquidity, age, earlier blocks,
  Survivor fit → 🔴 HIGH RISK / 🟡 CAUTION / 🟢 no red flags found (never "safe").
- **Sell plan** (`SELL_PLANS`): Survivor alerts say "sell at +20% or after 6h"; you get a
  message when the target is hit, or at 6h if it wasn't. (Survivor v2 tests +30% / 6h.)
- **Daily summary** at `DAILY_SUMMARY_HOUR` (21:00 PC time): today's signals and progress to proven.
- **Public results page**: `python main.py --export-site` → `site/index.html`, one file with
  every result baked in. Upload the `site` folder to app.netlify.com/drop (free).
  Optional button: set `PUBLIC_CONTACT_URL` (e.g. your Telegram channel).
