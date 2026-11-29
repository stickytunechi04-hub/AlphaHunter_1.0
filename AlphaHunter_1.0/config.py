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
SCAN_INTERVAL = 60            # seconds between live scans
ALERT_MIN_SCORE = 80          # final_score needed to alert (80 = "STRONG BUY")
ALERT_MIN_CONFIDENCE = 60
ALERT_MAX_RISK = 15           # skip coins with risk_score above this
ALERT_RESCORE_JUMP = 8        # re-alert if score improves by this many points
ALERT_COOLDOWN = 60 * 60      # seconds before the same token can alert again
ALERT_MAX_PER_SCAN = 5        # avoid flooding the chat
ALERT_STATE_FILE = "alert_state.json"
