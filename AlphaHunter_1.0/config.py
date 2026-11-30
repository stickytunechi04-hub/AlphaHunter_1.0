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
