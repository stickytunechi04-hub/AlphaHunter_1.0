"""
=========================================
AlphaHunter Quality Filter
=========================================
"""

from config import MIN_LIQUIDITY, MIN_VOLUME, MIN_FDV


class QualityFilter:

    def check(self, coin):

        reasons = []

        # Liquidity
        if coin["liquidity"] < MIN_LIQUIDITY:
            reasons.append("Low Liquidity")

        # Volume
        if coin["volume"] < MIN_VOLUME:
            reasons.append("Low Volume")

        # FDV
        if coin["fdv"] < MIN_FDV:
            reasons.append("Low FDV")

        if reasons:

            return False, reasons

        return True, []
