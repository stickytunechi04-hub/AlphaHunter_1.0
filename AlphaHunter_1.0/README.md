# AlphaHunter 1.0

Scans new DexScreener tokens, scores them with 10 intelligence engines,
and sends **live Telegram alerts** for the strongest setups.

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
python main.py --watch              # scans every 30s, alerts to Telegram
python main.py --watch --dry-run    # same, but prints alerts instead
python main.py --watch --mode aggressive   # many more alerts
python main.py --watch --interval 120
```

Keep it running 24/7 on a VPS with `nohup python main.py --watch > hunter.log 2>&1 &`
(or tmux / systemd). It survives API errors and backs off automatically.

## Alert rules (`config.py`)

| Setting | Default | Meaning |
|---|---|---|
| `ALERT_MODE` | balanced | `aggressive` 60/40/25, `balanced` 70/50/20, `strict` 80/60/15 (score/conf/max risk) |
| `ALERT_RESCORE_JUMP` | 8 | re-alert when score climbs this much |
| `ALERT_COOLDOWN` | 3600 | seconds before a token can repeat-alert |
| `ALERT_MAX_PER_SCAN` | 5 | anti-spam cap |

Already-alerted tokens are remembered in `alert_state.json`, so restarts don't re-spam.

## Tests

```bash
python -m unittest discover -s tests -t .
```

⚠ Not financial advice. Scores are heuristics on public DEX data.
