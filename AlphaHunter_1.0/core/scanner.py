"""
==========================================
ALPHA HUNTER SCANNER v3
==========================================
"""

from api.api_manager import fetch_pairs

from config import TOP_RESULTS

from core.analysis import normalize_pair, best_pairs
from core.filters import QualityFilter
from core.scoring import HunterScore
from core.engine import DecisionEngine
from core.ranking import RankingEngine

from modules.momentum import MomentumEngine
from modules.risk import RiskEngine
from modules.whale import WhaleEngine
from modules.smart_money import SmartMoneyEngine
from modules.narrative import NarrativeEngine
from modules.conviction import ConvictionEngine


class Scanner:

    def __init__(self, verbose=False):

        self.verbose = verbose
        self.last_seen = []

        self.filter_engine = QualityFilter()

        self.hunter = HunterScore()
        self.momentum = MomentumEngine()
        self.whale = WhaleEngine()
        self.smart = SmartMoneyEngine()
        self.narrative = NarrativeEngine()
        self.risk = RiskEngine()
        self.conviction = ConvictionEngine()

        self.decision = DecisionEngine()
        self.ranking = RankingEngine()

    ####################################
    # Live scan
    ####################################

    def download(self, show_report=True):

        print("\nDownloading market data...")

        pairs = fetch_pairs()

        coins = self.analyze(pairs)

        if show_report:
            self.report(coins)

        return coins

    ####################################
    # Analysis pipeline (no network)
    ####################################

    def analyze(self, pairs):

        ####################################
        # Normalize + keep deepest pool per token
        ####################################

        coins = best_pairs(normalize_pair(pair) for pair in pairs)

        self.last_seen = list(coins)     # every token this scan, before filtering

        print(f"Unique tokens: {len(coins)}")

        qualified = []
        rejected = 0

        for coin in coins:

            ####################################
            # Filter
            ####################################

            passed, reasons = self.filter_engine.check(coin)

            if not passed:
                rejected += 1
                continue

            ####################################
            # Intelligence Engines
            ####################################

            coin["hunter_score"] = self.hunter.calculate(coin)

            coin["momentum_score"] = self.momentum.score(coin)

            coin["whale_score"] = self.whale.score(coin)

            coin["smart_money_score"] = self.smart.score(coin)

            coin["narrative_score"] = self.narrative.score(coin)

            coin["risk_score"] = self.risk.score(coin)

            coin["conviction_score"] = self.conviction.score(coin)

            ####################################
            # Future Engines
            ####################################

            coin["wallet_score"] = 0

            ####################################
            # Final Decision
            ####################################

            coin = self.decision.evaluate(coin)

            if self.verbose and not qualified:

                print("=" * 60)
                print("FIRST ENRICHED COIN")
                print("=" * 60)
                print()

                for key, value in coin.items():
                    print(f"{key:<20}: {value}")

                print()

            qualified.append(coin)

        print(f"Rejected {rejected} coins by quality filter")

        return self.ranking.rank(qualified)

    ####################################
    # Report
    ####################################

    def report(self, coins, top=TOP_RESULTS):

        print(f"Qualified {len(coins)} coins")

        print()

        print("=" * 180)
        print("TOP OPPORTUNITIES")
        print("=" * 180)

        for i, coin in enumerate(coins[:top], start=1):

            print(
                f"{i:>2}. "
                f"{coin['symbol'][:12]:<12}"
                f" {coin['chain'][:8]:<8}"
                f" Grade:{coin['grade']:<2}"
                f" Score:{coin['final_score']:>3}"
                f" Conf:{coin['confidence']:>3}%"
                f" Hunter:{coin['hunter_score']:>3}"
                f" Momentum:{coin['momentum_score']:>3}"
                f" Whale:{coin['whale_score']:>3}"
                f" Smart:{coin['smart_money_score']:>3}"
                f" Narrative:{coin['narrative_score']:>3}"
                f" Conviction:{coin['conviction_score']:>3}"
                f" Risk:{coin['risk_score']:>3}"
                f" {coin['verdict']}"
            )

        print()
        print("=" * 180)
