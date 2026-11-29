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
    "aggressive": {"score": 60, "confidence": 40, "risk": 25},   # many alerts, early & risky
    "balanced":   {"score": 70, "confidence": 50, "risk": 20},   # default
    "strict":     {"score": 80, "confidence": 60, "risk": 15},   # few, high quality
}
ALERT_MODE = "balanced"
ALERT_RESCORE_JUMP = 8        # re-alert if score improves by this many points
ALERT_COOLDOWN = 60 * 60      # seconds before the same token can alert again
ALERT_MAX_PER_SCAN = 5        # avoid flooding the chat
ALERT_STATE_FILE = "alert_state.json"
