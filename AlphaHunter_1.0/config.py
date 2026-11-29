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
