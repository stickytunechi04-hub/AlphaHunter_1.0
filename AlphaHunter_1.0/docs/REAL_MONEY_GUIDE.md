# First real trades — step by step

Only start when Survivor still shows ✅ PROFITABLE at 33+ trades (re-check ~Dec 30).
Rules: **$20 per trade**, **$100 total loss limit** (the journal enforces it), Survivor alerts only.

## 1. Wallet (Phantom)
1. Install **Phantom** only from the official app store / phantom.com. Ignore ads and links in chats.
2. Create a new wallet. Write the **12-word recovery phrase on paper**, keep it offline.
   - Never type it into any website, never photograph it, never send it to anyone (not even "support" or Claude).
3. Turn on a PIN / fingerprint.

## 2. Get SOL
- Buy about **$30–40 of SOL**: $20 to trade + a little for fees (keep at least ~$2 of SOL at all times).
- Either inside Phantom (Buy button) or on an exchange you already use, then send SOL to your Phantom
  address (copy-paste it, check the first and last 4 characters).

## 3. $5 practice trade (before any real alert)
1. In Phantom tap **Swap**. From: SOL. To: paste a coin's **contract address** (never search by name — copycats).
2. Enter $5, tap Review, check the coin name and address, Swap.
3. Log it:  `python main.py --bought PRACTICE 5`
4. Swap it back to SOL, read how many $ came back, log it:  `python main.py --sold PRACTICE 4.85`
5. The difference is your real cost per round trip. If it's more than ~3%, tell Claude — the plan assumes 3%.

## 4. A real Survivor trade
1. Alert arrives (ntfy/Telegram) → copy the address from the alert → Swap $20 of SOL into it.
2. `python main.py --bought SYMBOL 20`
3. Sell when the bot says **"+20% target hit"** or at the **6h reminder** — whichever comes first. No holding longer, no "it'll come back".
4. `python main.py --sold <trade number> <dollars received>`
5. Check anytime: `python main.py --trades`

## Never
- Never share the recovery phrase. Anyone who asks for it is a scammer.
- Never interact with random tokens/NFTs that appear in your wallet (scam "airdrops").
- Never trade money you need. Never raise the stake after a loss.
- If the journal says 🛑 STOP: stop, and review with Claude.
