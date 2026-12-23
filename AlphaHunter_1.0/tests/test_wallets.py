import unittest

from wallets.book import WalletBook, WalletWatcher, parse_trades

H = 3600
TOKEN = "TokenMint111"


def trade(wallet, kind="buy", price=1.0, usd=500, t=0, tx=None):
    side = ({"to_token_address": TOKEN, "price_to_in_usd": str(price),
             "from_token_address": "So111", "price_from_in_usd": "150"} if kind == "buy" else
            {"from_token_address": TOKEN, "price_from_in_usd": str(price),
             "to_token_address": "So111", "price_to_in_usd": "150"})
    return {"id": tx or f"{wallet}{t}{kind}", "type": "trade",
            "attributes": dict(side, tx_from_address=wallet, kind=kind, volume_in_usd=str(usd),
                               block_timestamp=t, tx_hash=tx or f"{wallet}{t}{kind}")}


def payload(*trades):
    return {"data": list(trades)}


class TestParse(unittest.TestCase):

    def test_buy_and_sell_prices_are_for_our_token(self):
        rows = parse_trades(payload(trade("W1", price=2.5), trade("W2", "sell", price=3.0),
                                    {"attributes": {"kind": "buy"}}), TOKEN.lower())
        self.assertEqual([(r["wallet"], r["kind"], r["price"]) for r in rows],
                         [("W1", "buy", 2.5), ("W2", "sell", 3.0)])

    def test_iso_timestamp(self):
        t = trade("W1")
        t["attributes"]["block_timestamp"] = "2026-12-01T00:00:00Z"
        self.assertGreater(parse_trades(payload(t), TOKEN)[0]["time"], 1.7e9)


class TestBook(unittest.TestCase):

    def book_with_history(self, wallet, results):
        """results: % moves of `wallet`'s past buys, already judged."""
        b = WalletBook(path=None)
        for i, move in enumerate(results):
            tok = f"T{i}"
            b.add_trades("solana", tok, "P", [dict(wallet=wallet, kind="buy", price=1.0, usd=500,
                                                   time=0, tx=tok)], now=0)
            b.judge({("solana", tok): 1 + move / 100}, now=H)
        return b

    def test_only_first_buy_per_token_counts(self):
        b = WalletBook(path=None)
        rows = parse_trades(payload(trade("W", t=0), trade("W", t=10), trade("W", usd=5, t=20)), TOKEN)
        self.assertEqual(b.add_trades("solana", TOKEN, "P", rows, now=30), 1)

    def test_judged_after_one_hour_with_costs(self):
        b = WalletBook(path=None)
        b.add_trades("solana", TOKEN, "P", parse_trades(payload(trade("W")), TOKEN), now=0)
        self.assertEqual(b.judge({("solana", TOKEN): 2.0}, now=0.5 * H), 0)      # too early
        self.assertEqual(b.judge({("solana", TOKEN): 2.0}, now=H), 1)
        self.assertAlmostEqual(b.stats["W"]["sum"], 97.0)                          # +100% - 3%

    def test_vanished_token_counts_as_total_loss(self):
        b = WalletBook(path=None)
        b.add_trades("solana", TOKEN, "P", parse_trades(payload(trade("W")), TOKEN), now=0)
        b.judge({}, now=H)
        self.assertAlmostEqual(b.stats["W"]["sum"], -103.0)

    def test_smart_needs_enough_good_buys(self):
        self.assertFalse(self.book_with_history("W", [50, 50, 50, 50]).is_smart("W"))     # only 4
        self.assertTrue(self.book_with_history("W", [50, 50, 50, -20, 30]).is_smart("W"))
        self.assertFalse(self.book_with_history("W", [200, -90, -90, -90, -90]).is_smart("W"))  # 1 lucky hit

    def test_bots_are_never_smart(self):
        b = self.book_with_history("W", [50] * 6)
        rows = [dict(wallet="W", kind="buy", price=1.0, usd=500, time=100 + i, tx=f"x{i}")
                for i in range(20)]
        for i, r in enumerate(rows):
            b.add_trades("solana", f"spam{i}", "P", [r], now=200)
        self.assertIn("W", b.bots)
        self.assertFalse(b.is_smart("W"))

    def test_signal_needs_two_smart_wallets_once(self):
        b = self.book_with_history("A", [50] * 5)
        for w in ("B",):
            for i in range(5):
                b.add_trades("solana", f"B{i}", "P", [dict(wallet=w, kind="buy", price=1.0, usd=500,
                                                           time=0, tx=f"b{i}")], now=0)
                b.judge({("solana", f"B{i}"): 1.5}, now=H)
        new = 10 * H
        b.add_trades("solana", TOKEN, "P", [dict(wallet="A", kind="buy", price=1.0, usd=500,
                                                 time=new, tx="a")], now=new)
        self.assertEqual(b.signals(), [])                     # one smart wallet is not enough
        self.assertEqual(b.signals(1, b.signalled_one), [("solana", TOKEN, ["A"])])   # 1-wallet test
        self.assertEqual(b.signals(1, b.signalled_one), [])   # once
        b.add_trades("solana", TOKEN, "P", [dict(wallet="B", kind="buy", price=1.0, usd=500,
                                                 time=new + 60, tx="b")], now=new + 60)
        self.assertEqual(b.signals(), [("solana", TOKEN, ["A", "B"])])
        self.assertEqual(b.signals(), [])                     # only once


class TestWatcher(unittest.TestCase):

    def test_cycle_reads_pools_and_rate_limits(self):
        calls = []

        def fetch(chain, pool):
            calls.append(pool)
            return payload(trade("W"))

        from api.gecko_limit import Limiter
        w = WalletWatcher(book=WalletBook(path=None), fetch=fetch, price_lookup=lambda r: {},
                          pools_per_cycle=2, cycle_seconds=90, limiter=Limiter(per_minute=100))
        coins = [dict(address=TOKEN, chain="solana", pair_address=f"P{i}", volume_1h=i, symbol="X")
                 for i in range(3)] + [dict(address="Z", chain="robinhood", pair_address="PZ", symbol="Z")]
        w.cycle(coins, now=0)
        self.assertEqual(calls, ["P2", "P1"])                 # busiest first, unsupported chain skipped
        w.cycle(coins, now=30)
        self.assertEqual(len(calls), 2)                       # rate limited
        w.cycle(coins, now=100)
        self.assertEqual(calls[2], "P0")                      # least recently read next

    def test_fetch_errors_do_not_break(self):
        def fetch(chain, pool):
            raise ConnectionError("down")
        from api.gecko_limit import Limiter
        w = WalletWatcher(book=WalletBook(path=None), fetch=fetch, price_lookup=lambda r: {},
                          limiter=Limiter(per_minute=100))
        self.assertEqual(w.cycle([dict(address=TOKEN, chain="solana", pair_address="P",
                                       symbol="X")], now=0), [])
        self.assertEqual(w.errors, 1)


class TestOneWalletFixes(unittest.TestCase):

    def _watcher(self, smart):
        from api.gecko_limit import Limiter
        book = WalletBook(path=None)
        book.is_smart = lambda w: w in smart
        return WalletWatcher(book=book, fetch=lambda c, p: payload(trade("S")),
                             price_lookup=lambda r: {}, cycle_seconds=60,
                             limiter=Limiter(per_minute=100)), book

    def test_single_signal_not_replayed_on_skipped_scans(self):
        w, book = self._watcher({"S"})
        coin = dict(address=TOKEN, chain="solana", pair_address="P", symbol="MEME")
        w.cycle([coin], now=0)
        self.assertEqual([c["symbol"] for c, _ in w.single], ["MEME"])
        w.cycle([coin], now=30)                    # cycle skipped (too soon)
        self.assertEqual(w.single, [])             # must not hand the same coin out again
        w.cycle([coin], now=100)
        self.assertEqual(w.single, [])             # already signalled once

    def test_wrapped_and_stable_coins_never_signal(self):
        w, book = self._watcher({"S"})
        weth = dict(address=TOKEN, chain="solana", pair_address="P", symbol="WETH")
        calls = []
        w.fetch = lambda c, p: calls.append(p) or payload(trade("S"))
        w.cycle([weth], now=0)
        self.assertEqual(calls, [])                # its pools are not even sampled
        self.assertEqual(w.single, [])


class TestBadPrices(unittest.TestCase):

    def test_impossible_buy_result_not_counted(self):
        book = WalletBook(path=None)
        book.pending = [dict(wallet="W", chain="solana", address="T", price=1.0, time=0),
                        dict(wallet="W", chain="solana", address="U", price=1.0, time=0)]
        book.due = lambda now: list(book.pending)
        book.judge({("solana", "T"): 5000.0, ("solana", "U"): 1.2}, now=99999)
        self.assertEqual(book.stats["W"]["n"], 1)                  # only the real result
        self.assertEqual(book.bad_prices, 1)
        self.assertEqual(book.pending, [])                         # both buys are done

    def test_wallets_with_impossible_scores_reset_on_load(self):
        import json, os, tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "book.json")
            with open(path, "w") as f:
                json.dump({"stats": {"junk": {"n": 5, "sum": 1936890.0, "wins": 2},
                                     "real": {"n": 5, "sum": 400.0, "wins": 4}}}, f)
            book = WalletBook(path=path)
            self.assertEqual(set(book.stats), {"real"})
            self.assertEqual(book.reset_wallets, ["junk"])
            self.assertIn("judged again", book.summary())


class TestSummary(unittest.TestCase):

    def test_shows_best_wallets(self):
        b = TestBook().book_with_history("WalletAAAA1111", [5, 5, 5, -10, 8])
        text = b.summary()
        self.assertIn("1 with 5+ buys", text)
        self.assertIn("0 smart", text)
        self.assertIn("Wallet…1111", text)


class TestWalletRateLimit(unittest.TestCase):

    def test_shared_budget_caps_wallet_calls(self):
        from api.gecko_limit import Limiter
        calls = []
        w = WalletWatcher(book=WalletBook(path=None), fetch=lambda c, p: calls.append(p) or payload(),
                          price_lookup=lambda r: {}, pools_per_cycle=10, cycle_seconds=0,
                          limiter=Limiter(per_minute=4))
        coins = [dict(address=f"T{i}", chain="solana", pair_address=f"P{i}", volume_1h=i, symbol="X")
                 for i in range(10)]
        w.cycle(coins, now=0)
        self.assertEqual(len(calls), 4)
