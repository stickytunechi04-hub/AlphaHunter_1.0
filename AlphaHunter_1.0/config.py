"""
=========================================
AlphaHunter 1.0 Configuration
=========================================
"""

APP_NAME = "AlphaHunter"
VERSION = "1.0.0"

# APIs
DEXSCREENER_API = "https://api.dexscreener.com/latest/dex/search"

# Scanner Settings
# Discovery feeds (more feeds = more tokens checked per scan)
DISCOVERY_URLS = [
    "https://api.dexscreener.com/token-profiles/latest/v1",
    "https://api.dexscreener.com/token-boosts/latest/v1",
    "https://api.dexscreener.com/token-boosts/top/v1",
    "https://api.dexscreener.com/community-takeovers/latest/v1",
]

MAX_PAIRS = 30            # DexScreener accepts up to 30 addresses per call
REQUEST_TIMEOUT = 10
TOP_RESULTS = 10

# Filters
MIN_LIQUIDITY = 10000
MIN_VOLUME = 25000
MIN_FDV = 25000

# Scoring
MAX_SCORE = 100

# Live Watch / Alerts
SCAN_INTERVAL = 30            # seconds between live scans
# Alert modes: pick with  python main.py --watch --mode aggressive
#   score = min final_score, confidence = min confidence, risk = max risk_score
ALERT_MODES = {
    "aggressive": {"score": 50, "confidence": 45, "risk": 20},   # more alerts, early & risky
    "balanced":   {"score": 60, "confidence": 55, "risk": 12},   # default ("WATCHLIST" and up)
    "strict":     {"score": 70, "confidence": 60, "risk": 8},    # "STRONG BUY" and up only
}
# risk is 0-40 (see modules/risk.py)

# Hard quality gates: a coin must pass ALL of these to alert, in every mode
ALERT_MIN_LIQUIDITY = 30000       # thin pools are easy to rug
ALERT_REQUIRE_NET_BUYING = True   # 1h buys must beat 1h sells
ALERT_MAX_DROP_1H = -10           # skip coins down more than 10% in the last hour
ALERT_MAX_PUMP_1H = 200           # skip coins already up 200%+ (chasing the top)

ALERT_MODE = "balanced"
ALERT_RESCORE_JUMP = 8        # upgrade alert needs this score jump AND a better grade
ALERT_COOLDOWN = 3 * 60 * 60  # seconds before a "still hot" repeat is allowed
ALERT_MAX_PER_TOKEN = 3       # never more than this many alerts for one token
ALERT_MAX_PER_SCAN = 5        # avoid flooding the chat
ALERT_STATE_FILE = "alert_state.json"

# Result Tracking
TRACK_CHECKPOINTS_HOURS = [1, 6, 24]   # re-check price this long after each alert
TRACK_FOLLOWUPS = True                 # send Telegram follow-up at each checkpoint
TRACK_HISTORY_FILE = "alert_history.json"

# Safety (rug / honeypot) checks — run only on coins about to alert
SAFETY_ENABLED = True
SAFETY_ON_ERROR = "block"        # API down: "block" (skip alert, retry next scan) or "allow"
SAFETY_UNSUPPORTED = "warn"      # chain with no checker: "warn" (alert with warning) or "block"
SAFETY_CACHE_MINUTES = 15
# Once a token FAILS the rug check it stays blocked for good (no re-check that
# might pass later). Real data: Schrodinger, POINTLESS, TERMINUS were blocked,
# passed a later re-check, got alerted, then rugged.
SAFETY_STICKY_BLOCKS = True
SAFETY_BLOCKED_FILE = "blocked_tokens.json"
# RugCheck (Solana): block on any "danger" risk, plus "warn" risks containing these words
RUGCHECK_BLOCK_WARN_WORDS = ["rug", "insider", "bundle", "single holder", "top 10", "freeze", "mint"]
RUGCHECK_MAX_INSIDER_PCT = 20   # block if linked insider wallet networks hold > 20% of supply
RUGCHECK_MAX_TOP10_PCT = 35     # block if top-10 real wallets (not pools/lockers) hold > 35%
# GoPlus (EVM chains)
GOPLUS_MAX_TAX = 0.10            # block buy/sell tax above 10%
GOPLUS_MAX_TOP10_PCT = 0.40      # block if top-10 wallets (not contracts/locked) hold > 40%

# Copycat filter: several different tokens using the same name within this window
COPYCAT_WINDOW_HOURS = 24
COPYCAT_BLOCK = True

# One alert per token (no UPGRADE / STILL HOT buy alerts)
ALERT_REPEATS = False

# Take-profit follow-ups: notify when price is up this many % since the alert
TRACK_PROFIT_MILESTONES = [50, 100, 200, 400]
TRACK_POLL_MINUTES = 2           # how often to price-check recent alerts
TRACK_ACTIVE_HOURS = 24          # stop polling alerts older than this

# =========================================
# Strategies
# =========================================
# "launch"   = original strategy: brand-new coins from DexScreener feeds
# "survivor" = coins that already survived the rug phase (older, deep liquidity)
STRATEGY_NOTIFY = {
    "launch": False,     # tracked silently (paper only) — it lost money in testing
    "survivor": True,    # sent to Telegram, tagged SURVIVOR
    "survivor_loose": False,  # relaxed survivor rules, silent: collects data faster
    "survivor_v2": False,     # Dec 29 2026 candidate, silent paper test (see SURVIVOR_V2)
    "graduation": False,      # Jan 2027: pump.fun coins right after graduating, silent paper test
}
# phone pings only for these chains (Jan 2 2027: a BSC Survivor alert got bought by mistake;
# selling off-Solana needs extra fee coins). Other chains are still tracked silently.
NOTIFY_CHAINS = ["solana"]

# pump.fun GRADUATION test: a pump.fun coin whose bonding curve just filled and
# moved to a real pool. Candidates: GeckoTerminal's PumpSwap pools (newest + busiest).
GRADUATION = {
    "dexes": ["pumpswap", "raydium"],   # DexScreener dexId of the real pool (substring match)
    "max_pool_age_minutes": 240,        # pool created at graduation: first 4h (60m was too rare, Jan 1 check)
    "min_liquidity": 10_000,
    "min_trades_1h": 50,
    "min_change_5m": -15,               # not crashing at this moment
}
GRAD_PUMPSWAP_PAGES = 2                 # busiest PumpSwap pools, pages 1..N (20 a page)
GRAD_REFRESH_SECONDS = 120              # re-read each list this often (shares GECKO_CALLS_PER_MIN)

SURVIVOR = {
    "min_age_hours": 72,          # 3 days: most rugs happen in the first hours
    "min_liquidity": 100_000,
    "min_mcap": 250_000,
    "max_mcap": 100_000_000,
    "min_depth": 0.05,            # liquidity / market cap
    "min_volume_24h": 100_000,
    "min_trades_1h": 100,         # buys + sells
    "min_buy_ratio_1h": 1.0,      # buys / sells must be above this
    "change_1h": (3, 40),         # healthy climb, not a vertical spike
    "change_24h": (0, 150),
    "min_change_5m": -3,          # not dumping right now
    "min_turnover": 1.0,          # 24h volume / liquidity: coin is actively traded
    "min_swing": 10,              # biggest 1h/6h/24h move in % — must actually move
}

# Relaxed variant, tracked silently to learn which survivor rules matter
SURVIVOR_LOOSE = {
    "min_age_hours": 48,
    "min_liquidity": 50_000,
    "min_mcap": 150_000,
    "max_mcap": 200_000_000,
    "min_depth": 0.03,
    "min_volume_24h": 50_000,
    "min_trades_1h": 50,
    "min_buy_ratio_1h": 1.0,
    "change_1h": (0, 60),
    "change_24h": (-10, 200),
    "min_change_5m": -5,
    "min_turnover": 0.5,
    "min_swing": 6,
}

# Survivor v2 (from --research, Dec 29 2026): loose rules, but Solana only and
# 7+ days old; sell at +30% or 6h. On past data: +3.2%/trade (n=56) — picked
# after looking, so it must prove itself on NEW coins (30+ trades) first.
SURVIVOR_V2 = dict(SURVIVOR_LOOSE, min_age_hours=7 * 24, chains=["solana"])

# Print "why survivors were rejected" every N scans (console only; 0 = off)
SURVIVOR_REJECT_SUMMARY_SCANS = 20

# GeckoTerminal trending pools (free, no key, ~30 calls/min limit)
GECKO_NETWORKS = ["solana", "base", "bsc", "eth"]
GECKO_REFRESH_SECONDS = 600
GECKO_TRENDING_PAGES = 3        # trending pools, pages 1..N per network (20 pools a page)
GECKO_TOP_POOL_PAGES = 2        # busiest pools by 24h volume, pages 1..N per network
GECKO_LISTS_PER_SCAN = 1        # lists fetched per scan (spread out: no bursts)
GECKO_CALLS_PER_MIN = 8         # shared budget for ALL GeckoTerminal calls (free API answers 429 above ~10)
GECKO_COOLDOWN_SECONDS = 60     # after a 429, pause every GeckoTerminal call this long
# 20 lists, 1 per 30s scan (~2/min, full refresh ~10 min) + wallet test ~5/min = ~7/min

# Exit simulator: estimated fees + slippage per round trip (buy + sell), in %
TRADE_COST_PCT = 3.0
# A strategy counts as PROVEN only above this average %/trade (after costs, n>=30).
# Between 0 and this it is "break-even": too small to beat luck (Dec 2026 research).
PROVEN_MIN_AVG = 3.0

# Fast-sell test: for every alert, remember the FIRST time it reached each
# gain level / each loss level (exact timing, no notifications). The scorecard
# then simulates "sell at +X%, stop at -Y%, else sell after N hours".
TRACK_GAIN_LEVELS = [10, 20, 30, 50, 100]
TRACK_LOSS_LEVELS = [10, 20, 30]
FASTSELL_TAKE_PROFIT = [20, 30, 50]
FASTSELL_STOP_LOSS = [None, 20]        # None = no stop-loss
FASTSELL_MAX_HOURS = 1                 # sell anyway after this long
FASTSELL_WINDOWS = [1, 6]              # also test "sell at target within 6h, else at 6h"
# Trailing stop: once up +activate%, sell when price drops trail% from its high.
# Needs the price path, recorded for signals from Dec 2026 on.
TRAILING_PLANS = [(20, 15), (30, 20), (50, 25)]   # (activate %, trail %)
TRAILING_HOURS = 6                     # sell anyway after this long
PATH_SAMPLE_MINUTES = 5                # price path: one point per 5 min (more on big moves)
SAME_COIN_HOURS = 24                   # repeat NEW signals for one coin within this = one trade

# Daily Telegram summary at this hour (PC local time, 0-23). None = off.
DAILY_SUMMARY_HOUR = 21
DAILY_STATE_FILE = "daily_state.json"

# Sell plan shown in Telegram alerts + reminders (only for strategies that notify).
# Based on the best fast-sell result so far for survivor; re-check as data grows.
# Dec 2026 (n=13): "+20% or 6h" +11.0%/trade beat "+30% or 1h" -3.1%. Survivor coins move slowly.
SELL_PLANS = {
    "survivor": {"take_profit": 20, "max_hours": 6},
    "survivor_v2": {"take_profit": 30, "max_hours": 6},
    "wallets": {"take_profit": 20, "max_hours": 6},
}

# ==========================================
# WALLET-FOLLOWING test (paper only, silent)
# ==========================================
# Learn which wallets buy coins that go UP, then paper-alert when several
# proven wallets buy the same coin. Trades come from GeckoTerminal (free, no key).
WALLET_ENABLED = True
WALLET_FILE = "wallet_book.json"
WALLET_POOLS_PER_CYCLE = 5         # pools whose recent trades are read per cycle
WALLET_CYCLE_SECONDS = 60          # ~5 calls/min; all GeckoTerminal calls share GECKO_CALLS_PER_MIN
WALLET_MIN_BUY_USD = 100           # ignore dust buys
WALLET_EVAL_HOURS = 1              # a buy is judged by the price 1h later
WALLET_MIN_SCORED_BUYS = 5         # judged buys needed before a wallet can be "smart"
WALLET_MIN_AVG_PCT = 10            # smart = avg 1h result after costs >= this ...
WALLET_MIN_WIN_RATE = 0.5          # ... and wins at least half the time
WALLET_BOT_TOKENS_PER_HOUR = 15    # buys more distinct tokens than this per hour = bot, ignored
WALLET_SIGNAL_MIN_WALLETS = 2      # smart wallets buying the same coin ...
WALLET_SIGNAL_WINDOW_MIN = 30      # ... within this many minutes -> paper alert
WALLET_MAX_PENDING = 6000          # memory cap for buys waiting to be judged
WALLET_MAX_BUY_PCT = 1000          # one buy "gaining" more than this in 1h = bad price data, not counted
WALLET_RESET_AVG_PCT = 200         # wallets averaging above this were scored on bad prices: judged again
# wrapped coins and stablecoins are not memecoin trades: never signal or sample them
WALLET_IGNORE_SYMBOLS = {"WETH", "ETH", "WBNB", "BNB", "SOL", "WSOL", "WBTC", "CBBTC", "BTCB",
                         "USDC", "USDT", "USDS", "DAI", "USDE", "FDUSD", "PYUSD", "USD1", "USDB",
                         "USDC.E", "USDBC", "WAVAX", "WMATIC", "WPOL"}

# Public results page (python main.py --export-site). Optional button, e.g. your
# Telegram channel: PUBLIC_CONTACT_URL = "https://t.me/yourchannel"
PUBLIC_CONTACT_URL = None
PUBLIC_CONTACT_TEXT = "Get notified"

# Auto-update the public page on Netlify (needs NETLIFY_AUTH_TOKEN + NETLIFY_SITE_ID in .env).
# Free Netlify plan ≈ 20 updates/month, so every 48h (≈15/month). None = off.
PUBLIC_UPDATE_HOURS = 48
PUBLIC_STATE_FILE = "publish_state.json"

# Visitor counts for the public page (Cloudflare Web Analytics: free, no cookies,
# counts only — never names). Paste the token from Cloudflare here, e.g. "abc123...".
PUBLIC_ANALYTICS_TOKEN = None


# ---- Real-money journal (python main.py --bought / --sold / --trades) ----
REAL_TRADES_FILE = "real_trades.json"
REAL_LOSS_LIMIT = 10               # $: learning mode (Dec 30 2026): buys refused once real losses reach this
REAL_MAX_STAKE = 3                 # $ per trade in learning mode (warning only)
TRADE_TAKE_PROFIT = 20             # %: phone app Trade card + "🎯 SELL NOW" ping for your real trades
TRADE_HOLD_HOURS = 6               # hours: "⏰ sell now" ping, win or lose
TRADE_ALERT_FRESH_HOURS = 2        # Trade card offers a Survivor alert to buy only this long after it fired

# ---- Phone app (python main.py --phone-setup; PIN lives in .env as PHONE_PIN) ----
PHONE_PORT = 8060
