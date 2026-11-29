"""
==========================================
ALPHA HUNTER
MOMENTUM ENGINE v2
==========================================

Rewards healthy, confirmed upward movement.
No free points for paid boosts.
"""


class MomentumEngine:

    @staticmethod
    def score(coin):

        score = 0

        m5 = coin["price_change_5m"]
        h1 = coin["price_change_1h"]

        # 5 minute momentum
        if m5 >= 20:
            score += 7
        elif m5 >= 10:
            score += 5
        elif m5 >= 3:
            score += 3

        # 1 hour trend: healthy climb beats a vertical spike
        if 20 <= h1 <= 150:
            score += 8
        elif h1 > 150:
            score += 4
        elif h1 >= 5:
            score += 4

        # Buy pressure now
        if coin["buys_5m"] > coin["sells_5m"]:
            score += 5

        # Buy pressure sustained over the hour
        if coin["buys_1h"] > coin["sells_1h"] * 1.3:
            score += 5

        return min(score, 25)
