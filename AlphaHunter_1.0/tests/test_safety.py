import unittest

from safety import goplus, rugcheck


class TestRugCheck(unittest.TestCase):

    def test_clean_token(self):
        safe, reasons, note = rugcheck.evaluate({
            "score_normalised": 3, "rugged": False, "mintAuthority": None, "freezeAuthority": None,
            "risks": [{"name": "Low amount of LP Providers", "level": "warn", "value": ""}],
        })
        self.assertTrue(safe)
        self.assertIn("RugCheck OK", note)
        self.assertIn("score 3", note)

    def test_danger_and_authorities_block(self):
        safe, reasons, _ = rugcheck.evaluate({
            "token": {"mintAuthority": "Dev111", "freezeAuthority": None},
            "risks": [{"name": "Top 10 holders high ownership", "level": "danger", "value": "62%"}],
        })
        self.assertFalse(safe)
        self.assertTrue(any("mint authority" in r for r in reasons))
        self.assertTrue(any("Top 10 holders" in r for r in reasons))

    def test_selected_warn_words_block(self):
        safe, reasons, _ = rugcheck.evaluate({
            "risks": [{"name": "Creator history of rugged tokens", "level": "warn"}]})
        self.assertFalse(safe)

    def test_rugged_flag(self):
        self.assertFalse(rugcheck.evaluate({"rugged": True})[0])

    def test_garbage_does_not_crash(self):
        self.assertFalse(rugcheck.evaluate(None)[0])
        self.assertTrue(rugcheck.evaluate({"risks": "nonsense", "token": 5})[0])


class TestGoPlus(unittest.TestCase):

    CLEAN = {"is_honeypot": "0", "buy_tax": "0", "sell_tax": "0.01", "is_open_source": "1",
             "holders": [{"percent": "0.05", "is_contract": 0, "is_locked": 0}] * 5,
             "lp_holders": [{"percent": "0.99", "is_locked": 1}]}

    def test_clean(self):
        safe, reasons, note = goplus.evaluate(self.CLEAN)
        self.assertTrue(safe, reasons)
        self.assertIn("LP locked 99%", note)

    def test_honeypot(self):
        self.assertFalse(goplus.evaluate({**self.CLEAN, "is_honeypot": "1"})[0])

    def test_tax(self):
        safe, reasons, _ = goplus.evaluate({**self.CLEAN, "sell_tax": "0.25"})
        self.assertFalse(safe)
        self.assertIn("sell 25%", reasons[0])

    def test_whales_but_locked_ok(self):
        whales = [{"percent": "0.2", "is_contract": 0, "is_locked": 0}] * 3
        self.assertFalse(goplus.evaluate({**self.CLEAN, "holders": whales})[0])
        locked = [{"percent": "0.2", "is_contract": 0, "is_locked": 1}] * 3
        self.assertTrue(goplus.evaluate({**self.CLEAN, "holders": locked})[0])

    def test_no_data(self):
        self.assertFalse(goplus.evaluate(None)[0])

    def test_chains(self):
        self.assertTrue(goplus.supports("bsc"))
        self.assertFalse(goplus.supports("elysium"))


if __name__ == "__main__":
    unittest.main()
