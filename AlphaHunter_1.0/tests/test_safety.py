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

    # shape taken from the real RugCheck report for SUMI (rugged 2026-11-30)
    SUMI = {
        "token": {"mintAuthority": None, "freezeAuthority": None, "supply": 960551286462188},
        "topHolders": [
            {"address": "DPohy", "owner": "GSvAn", "pct": 92.9},      # the pool vault
            {"address": "W1", "owner": "O1", "pct": 1.5},
            {"address": "W2", "owner": "O2", "pct": 1.0},
        ],
        "markets": [{"pubkey": "GSvAn", "liquidityA": "DPohy", "marketType": "pump_fun_amm"}],
        "knownAccounts": {"GSvAn": {"name": "Pump Fun AMM", "type": "AMM"}},
        "risks": [],
        "score_normalised": 32,
        "graphInsidersDetected": 102,
        "insiderNetworks": [
            {"size": 98, "currentHolding": 557221414902214},
            {"size": 4, "currentHolding": 17233652007285},
        ],
    }

    def test_insider_network_blocks(self):
        safe, reasons, _ = rugcheck.evaluate(self.SUMI)
        self.assertFalse(safe)
        self.assertIn("insider wallet networks hold 60% of supply", reasons)

    def test_pool_excluded_from_top10(self):
        self.assertAlmostEqual(rugcheck.top10_pct(self.SUMI), 2.5)

    def test_nested_market_accounts(self):
        nested = {**self.SUMI, "markets": [{
            "pubkey": "GSvAn",
            "liquidityAAccount": {"pubkey": "DPohy", "owner": "GSvAn", "amount": 1},
            "liquidityBAccount": {"pubkey": "SolVault", "owner": "GSvAn"},
            "lp": {"lpLockedPct": 100},
        }], "topHolders": self.SUMI["topHolders"] + [{"address": {"weird": 1}, "pct": 1}]}
        self.assertAlmostEqual(rugcheck.top10_pct(nested), 3.5)

    def test_small_insiders_allowed(self):
        clean = {**self.SUMI, "insiderNetworks": [{"size": 3, "currentHolding": 9605512864621}]}
        safe, reasons, note = rugcheck.evaluate(clean)
        self.assertTrue(safe, reasons)
        self.assertIn("insiders 1%", note)

    def test_whale_wallets_block(self):
        whales = {**self.SUMI, "insiderNetworks": [],
                  "topHolders": self.SUMI["topHolders"] + [{"address": f"X{i}", "pct": 8} for i in range(5)]}
        self.assertTrue(any("top-10" in r for r in rugcheck.evaluate(whales)[1]))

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
