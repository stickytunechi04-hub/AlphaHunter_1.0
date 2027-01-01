import time
import unittest

from api import geckoterminal
from strategies import graduation

NOW = time.time()


def coin(**k):
    c = dict(address="AbCdpump", symbol="GRAD", chain="solana", dex="pumpswap",
             pair_created=int((NOW - 20 * 60) * 1000), liquidity=40_000,
             buys_1h=300, sells_1h=200, price_change_5m=2.0)
    c.update(k)
    return c


class FakeResp:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return {"data": self.data}


def pool(addr, dex="pumpswap"):
    return {"relationships": {"base_token": {"data": {"id": f"solana_{addr}"}},
                              "dex": {"data": {"id": dex}}}}


class TestGraduation(unittest.TestCase):

    def test_fresh_graduation_qualifies(self):
        self.assertEqual(graduation.blockers(coin(), now=NOW), [])

    def test_each_rule(self):
        self.assertEqual(graduation.blockers(coin(address="NoSuffix111"), now=NOW), [])   # pumpswap: any mint
        cases = {"raydium non-pump": coin(address="Regular111", dex="raydium"),
                 "bonding curve": coin(dex="pumpfun"),
                 "not fresh": coin(pair_created=int((NOW - 3 * 3600) * 1000)),
                 "liq": coin(liquidity=3_000),
                 "trades": coin(buys_1h=10, sells_1h=5),
                 "dumping": coin(price_change_5m=-30),
                 "solana": coin(chain="base")}
        for name, c in cases.items():
            self.assertTrue(graduation.blockers(c, now=NOW), name)
        self.assertEqual(graduation.blockers(coin(dex="raydium"), now=NOW), [])

    def test_new_pool_feed_keeps_pumpswap_pools(self):
        geckoterminal._new.update(retry=float("-inf"), page=0, pages={})
        from unittest import mock
        from api.gecko_limit import limiter
        with mock.patch.object(limiter, "take", return_value=True):
            got = geckoterminal.new_pool_addresses(
                now=NOW, get=lambda *a, **k: FakeResp([pool("Grad1", "pumpswap"), pool("Curve1", "pump-fun"), pool("Grad1", "pumpswap")]))
        self.assertEqual(got, ["Grad1"])                       # newest pools: PumpSwap only, no repeats


if __name__ == "__main__":
    unittest.main()
