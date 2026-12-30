import time
import unittest

from alerts.coincheck import check_coin, format_report, looks_like_address
from safety.checker import SafetyResult

NOW = time.time()
MINT = "So1aNaMint111111111111111111111111111111pump"


def pair(liq=300_000, mcap=3_000_000, days=10, buys=300, sells=200, h24=20.0, symbol="GEM"):
    return {"chainId": "solana", "dexId": "raydium", "pairAddress": "PAIR", "url": "https://dexscreener.com/x",
            "baseToken": {"address": MINT, "symbol": symbol, "name": "Gem Coin"},
            "priceUsd": "0.01", "liquidity": {"usd": liq}, "fdv": mcap, "marketCap": mcap,
            "volume": {"h24": 1_000_000, "h1": 50_000}, "pairCreatedAt": int((NOW - days * 86400) * 1000),
            "priceChange": {"m5": 1, "h1": 10, "h6": 15, "h24": h24},
            "txns": {"m5": {"buys": 10, "sells": 5}, "h1": {"buys": buys, "sells": sells},
                     "h24": {"buys": 3000, "sells": 2000}}}


def run(pairs, safe=True, reasons=(), copies=1):
    copies_fn = copies if callable(copies) else (lambda s: copies)
    return check_coin(MINT, market=lambda a: pairs,
                      safety=lambda c, a: (SafetyResult(safe, list(reasons), "(score 1)"), None),
                      copies=copies_fn, now=NOW, blocked_file=None)


class TestCoinCheck(unittest.TestCase):

    def test_address_detection(self):
        self.assertTrue(looks_like_address(MINT))
        self.assertTrue(looks_like_address("0x" + "a" * 40))
        self.assertFalse(looks_like_address("/status"))
        self.assertFalse(looks_like_address("0x123"))

    def test_clean_coin(self):
        r = run([pair()])
        self.assertEqual(r["verdict"], "clear")
        text = format_report(r)
        self.assertIn("No red flags found", text)
        self.assertIn("not a guarantee", text)

    def test_failed_rug_check_is_high_risk(self):
        r = run([pair()], safe=False, reasons=["mint authority enabled"])
        self.assertEqual(r["verdict"], "high")
        self.assertIn("mint authority enabled", format_report(r))

    def test_market_flags(self):
        r = run([pair(liq=5_000, days=0.01, buys=10, sells=80, h24=-70)], copies=3)
        self.assertEqual(r["verdict"], "high")
        text = " ".join(r["flags"])
        for word in ("tiny liquidity", "brand new", "heavy selling", "down -70%", "copycat"):
            self.assertIn(word, text)

    def test_one_flag_is_caution_and_best_pool_used(self):
        r = run([pair(liq=50_000), pair(liq=400_000, mcap=40_000_000)])     # thin pool on the biggest
        self.assertEqual(r["coin"]["liquidity"], 400_000)
        self.assertEqual(r["verdict"], "caution")

    def test_not_found(self):
        r = check_coin(MINT, market=lambda a: [], now=NOW)
        self.assertIn("Not found", format_report(r))


class TestCheckCommand(unittest.TestCase):

    def test_paste_address_runs_check(self):
        from alerts.commands import CommandBot
        sent = []
        bot = CommandBot("T", 1, sent.append, dict, get_data=dict, http_get=None,
                         check=lambda a: "REPORT " + a)
        self.assertEqual(bot.answer(MINT), "REPORT " + MINT)
        self.assertEqual(bot.answer("/check " + MINT), "REPORT " + MINT)
        self.assertIn("/check ADDRESS", bot.answer("/check hello"))
        self.assertIsNone(bot.answer("hello there"))


class TestCopycatDetail(unittest.TestCase):

    def tokens(self, *items):
        return {(c, a.lower()): {"created": int((NOW - d * 86400) * 1000), "liquidity": l} for c, a, d, l in items}

    def test_old_and_other_chain_names_dont_count(self):
        found = self.tokens(("solana", "OLD1", 30, 900_000), ("base", "B1", 1, 900_000))
        r = run([pair()], copies=lambda s: dict(found))
        self.assertEqual(r["copies"], 1)
        self.assertEqual(r["verdict"], "clear")
        self.assertIn("No copycats this week (2 older/other-chain", format_report(r))

    def test_smaller_clone_is_flagged_biggest_gets_note(self):
        found = self.tokens(("solana", "BIGGER", 1, 5_000_000))
        r = run([pair()], copies=lambda s: dict(found))
        self.assertIn("NOT the biggest", " ".join(r["flags"]))
        found = self.tokens(("solana", "SMALLER", 1, 1_000))
        r = run([pair()], copies=lambda s: dict(found))
        self.assertFalse(r["flags"])
        self.assertIn("likely the original", " ".join(r["notes"]))

    def test_dump_after_pump(self):
        p = pair(h24=360.0)
        p["priceChange"]["h1"] = -26
        r = run([p])
        self.assertIn("dumping now: -26% in the last hour after +360% in 24h", r["flags"])
