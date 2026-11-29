"""
==========================================
ALPHA HUNTER
CONVICTION ENGINE
==========================================

Measures how strongly the independent engines AGREE.

A coin with one huge signal and nothing else is noise.
A coin where momentum, whale, smart money and narrative
all fire together - while risk stays low - is conviction.
"""


from modules.risk import RISK_MAX

# engine key -> max points that engine can produce
SIGNALS = {
    "momentum_score": 25,
    "whale_score": 20,
    "smart_money_score": 20,
    "narrative_score": 20,
}

STRONG = 0.60       # >= 60% of an engine's max = strong signal
ACTIVE = 0.30       # >= 30% of an engine's max = active signal


class ConvictionEngine:

    @staticmethod
    def score(coin):

        strong = 0
        active = 0
        strength = 0.0

        for key, maximum in SIGNALS.items():

            ratio = coin.get(key, 0) / maximum

            strength += ratio

            if ratio >= STRONG:
                strong += 1

            elif ratio >= ACTIVE:
                active += 1

        ########################################
        # Agreement: how many engines fire
        ########################################

        score = strong * 15 + active * 6

        ########################################
        # Average signal strength (0-20)
        ########################################

        score += (strength / len(SIGNALS)) * 20

        ########################################
        # Buy pressure confirmed on two timeframes
        ########################################

        if (
            coin.get("buys_5m", 0) > coin.get("sells_5m", 0)
            and coin.get("buys_1h", 0) > coin.get("sells_1h", 0)
        ):
            score += 10

        ########################################
        # Risk dampens conviction
        ########################################

        risk_ratio = min(coin.get("risk_score", 0) / RISK_MAX, 1)

        score *= (1 - risk_ratio * 0.6)

        score = round(score)

        return max(0, min(score, 100))
