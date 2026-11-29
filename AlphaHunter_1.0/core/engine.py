"""
==========================================
ALPHA HUNTER
DECISION ENGINE v5
==========================================
"""


class DecisionEngine:

    def evaluate(self, coin):

        ########################################
        # Weighted Final Score (each engine -> 0..1, weights sum to 1)
        ########################################

        quality = (
            0.30 * coin["hunter_score"] / 100
            + 0.15 * coin["momentum_score"] / 25
            + 0.15 * coin["whale_score"] / 20
            + 0.15 * coin["smart_money_score"] / 20
            + 0.05 * coin["narrative_score"] / 20
            + 0.20 * coin.get("conviction_score", 0) / 100
        ) * 100

        # every risk point costs 1.5 score points (max -60)
        final = quality - coin["risk_score"] * 1.5

        final = round(max(0, min(final, 100)))

        coin["final_score"] = final

        ########################################
        # Confidence: how much the engines agree, minus risk
        ########################################

        confidence = round(
            (final + coin.get("conviction_score", 0)) / 2
            - coin["risk_score"] * 0.5
        )

        confidence = max(0, min(confidence, 100))

        coin["confidence"] = confidence

        ########################################
        # Grade
        ########################################

        # Calibrated to the v5 score range: realistic strong coins land 65-80,
        # 85+ needs nearly every engine firing with no risk.
        if final >= 85:
            grade = "S+"

        elif final >= 80:
            grade = "S"

        elif final >= 75:
            grade = "A+"

        elif final >= 70:
            grade = "A"

        elif final >= 65:
            grade = "B+"

        elif final >= 60:
            grade = "B"

        elif final >= 50:
            grade = "C"

        elif final >= 40:
            grade = "D"

        else:
            grade = "F"

        coin["grade"] = grade

        ########################################
        # Verdict
        ########################################

        if final >= 85:
            verdict = "💎 ELITE GEM"

        elif final >= 80:
            verdict = "🔥 ALPHA CANDIDATE"

        elif final >= 70:
            verdict = "🚀 STRONG BUY"

        elif final >= 60:
            verdict = "👀 WATCHLIST"

        elif final >= 50:
            verdict = "⚠ SPECULATIVE"

        else:
            verdict = "❌ AVOID"

        coin["verdict"] = verdict

        return coin