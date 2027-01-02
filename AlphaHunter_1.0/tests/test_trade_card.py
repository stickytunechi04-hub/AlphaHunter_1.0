import os
import tempfile
import time
import unittest

from core import trade_watch
from core.journal import Journal
from dashboard.phone import trade_card

NOW = 1_767_000_000.0
ADDR = "AinnMint111pump"


def fetch_at(price):
    return lambda addrs: [{"baseToken": {"address": ADDR}, "priceUsd": str(price), "liquidity": {"usd": 50_000}},
                          {"baseToken": {"address": ADDR}, "priceUsd": "9", "liquidity": {"usd": 10}}]


class TestTradeCard(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "real_trades.json")

    def test_links(self):
        l = trade_watch.phantom_links(ADDR)
        self.assertTrue(l["phone"].startswith("https://phantom.app/ul/v1/swap/?buy=solana%3A101%2Faddress%3A" + ADDR))
        self.assertEqual(l["pc"], f"https://trade.phantom.com/token/{ADDR}")
        self.assertEqual(trade_watch.phantom_links(ADDR, "bsc"), {})
        self.assertTrue(trade_watch.phantom_links(ADDR, side="sell")["phone"].endswith("sell=solana%3A101%2Faddress%3A" + ADDR))

    def test_prices_use_most_liquid_pair(self):
        self.assertEqual(trade_watch.prices([ADDR], fetch_at(0.002)), {ADDR: 0.002})

    def test_pings_once_at_target_then_once_at_6h(self):
        j = Journal(path=self.path)
        j.buy("AINN", 3, now=NOW, address=ADDR, price=0.002)
        sent = []
        send = lambda m: sent.append(m) or True
        trade_watch.TradeWatch(send, self.path, fetch_at(0.0021)).check(now=NOW + 600)
        self.assertEqual(sent, [])                                   # +5%: nothing
        trade_watch.TradeWatch(send, self.path, fetch_at(0.00244)).check(now=NOW + 900)
        trade_watch.TradeWatch(send, self.path, fetch_at(0.00244)).check(now=NOW + 960)
        self.assertEqual(len(sent), 1)
        self.assertIn("🎯 AINN is +22%", sent[0])
        trade_watch.TradeWatch(send, self.path, fetch_at(0.0019)).check(now=NOW + 6 * 3600 + 5)
        trade_watch.TradeWatch(send, self.path, fetch_at(0.0019)).check(now=NOW + 6 * 3600 + 60)
        self.assertEqual(len(sent), 2)
        self.assertIn("⏰ AINN: 6 hours are up", sent[1])

    def test_failed_send_retries_next_scan(self):
        Journal(path=self.path).buy("AINN", 3, now=NOW, address=ADDR, price=0.002)
        self.assertEqual(trade_watch.TradeWatch(lambda m: False, self.path, fetch_at(0.003)).check(now=NOW + 60), [])
        sent = trade_watch.TradeWatch(lambda m: True, self.path, fetch_at(0.003)).check(now=NOW + 120)
        self.assertEqual(len(sent), 1)

    def test_card_offers_fresh_solana_alert_only(self):
        recent = [{"symbol": "OLD", "address": "Old1", "chain": "solana", "time": NOW - 5 * 3600},
                  {"symbol": "ETHY", "address": "0xabc", "chain": "ethereum", "time": NOW - 60}]
        card = trade_card(recent, Journal(path=self.path), NOW)
        self.assertIsNone(card["alert"])
        self.assertIn("Nothing to buy", card["wait"])
        recent.insert(0, {"symbol": "AINN", "address": ADDR, "chain": "solana", "time": NOW - 600})
        card = trade_card(recent, Journal(path=self.path), NOW)
        self.assertEqual(card["alert"]["symbol"], "AINN")
        self.assertIn("phantom.app/ul/v1/swap", card["alert"]["phone"])

    def test_card_one_trade_at_a_time_and_live_state(self):
        j = Journal(path=self.path)
        j.buy("AINN", 3, now=NOW, address=ADDR, price=0.002)
        recent = [{"symbol": "NEXT", "address": "Next1", "chain": "solana", "time": NOW - 60}]
        card = trade_card(recent, Journal(path=self.path), NOW + 900, fetch=fetch_at(0.0025))
        self.assertIsNone(card["alert"])
        self.assertIn("One trade at a time", card["wait"])
        t = card["open"][0]
        self.assertEqual((t["pct"], t["value"], t["target_value"], t["sell"]), (25.0, 3.75, 3.6, True))
        self.assertIn("?buy=&sell=", t["phone"])                     # SELL button: coin in the sell box

    def test_card_survives_price_outage(self):
        Journal(path=self.path).buy("AINN", 3, now=NOW, address=ADDR, price=0.002)
        def boom(a):
            raise RuntimeError("down")
        t = trade_card([], Journal(path=self.path), NOW + 60, fetch=boom)["open"][0]
        self.assertIsNone(t["pct"])
        self.assertFalse(t["sell"])


if __name__ == "__main__":
    unittest.main()
