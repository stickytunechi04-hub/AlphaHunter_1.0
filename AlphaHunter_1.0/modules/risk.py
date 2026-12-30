"""
==========================================
ALPHA HUNTER
RISK ENGINE v2
==========================================

Risk is 0-40. Higher = more dangerous.
Looks at BOTH 5m and 1h activity, liquidity depth vs market cap,
dumps in progress and late "chase the top" entries.
"""

RISK_MAX = 40


class RiskEngine:

    @staticmethod
    def score(coin):

        risk = 0

        liquidity = coin["liquidity"]
        mcap = coin.get("market_cap") or coin["fdv"]

        buys_1h, sells_1h = coin["buys_1h"], coin["sells_1h"]

        ########################################
        # Thin liquidity = easy to rug / dump
        ########################################

        if liquidity < 15000:
            risk += 10
        elif liquidity < 30000:
            risk += 5

        ########################################
        # Liquidity too small for the market cap
        ########################################

        if mcap > 0:
            depth = liquidity / mcap
            if depth < 0.08:
                risk += 8
            elif depth < 0.15:
                risk += 4

        ########################################
        # Sell pressure (1h matters most)
        ########################################

        if sells_1h > buys_1h * 1.5:
            risk += 12
        elif sells_1h > buys_1h:
            risk += 8

        if coin["sells_5m"] > coin["buys_5m"]:
            risk += 4

        ########################################
        # Dump in progress
        ########################################

        if coin["price_change_1h"] <= -10:
            risk += 6

        ########################################
        # Chasing a vertical pump
        ########################################

        if coin["price_change_5m"] >= 50 or coin["price_change_1h"] >= 200:
            risk += 6

        ########################################
        # Big caps have less upside
        ########################################

        if coin["fdv"] > 2_000_000:
            risk += 3

        return min(risk, RISK_MAX)
