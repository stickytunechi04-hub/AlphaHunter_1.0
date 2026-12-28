import os
import tempfile
import unittest

from core.journal import Journal


class TestJournal(unittest.TestCase):

    def make(self, limit=100):
        self.dir = tempfile.TemporaryDirectory()
        return Journal(path=os.path.join(self.dir.name, "real.json"), loss_limit=limit, max_stake=20)

    def tearDown(self):
        if hasattr(self, "dir"):
            self.dir.cleanup()

    def test_buy_sell_profit_and_persist(self):
        j = self.make()
        ok, msg = j.buy("punch", 20, now=0)
        self.assertTrue(ok)
        self.assertIn("#1", msg)
        ok, msg = j.sell("1", "23.40", now=60)
        self.assertTrue(ok)
        self.assertIn("+3.40$", msg)
        self.assertEqual(Journal(path=j.path).profit(), 3.40)       # saved to disk

    def test_sell_by_symbol_closes_latest_open(self):
        j = self.make()
        j.buy("PUNCH", 20, now=0)
        j.buy("PUNCH", 20, now=10)
        j.sell("punch", 10, now=20)
        self.assertEqual([t["received"] for t in j.trades], [None, 10.0])

    def test_loss_limit_blocks_new_buys(self):
        j = self.make(limit=30)
        j.buy("A", 20); j.sell("1", 0)
        j.buy("B", 20); ok, msg = j.sell("2", 5)
        self.assertIn("STOP", msg)                                  # lost 35 >= 30
        ok, msg = j.buy("C", 20)
        self.assertFalse(ok)
        self.assertIn("STOP", msg)
        self.assertIn("limit reached", j.report())

    def test_bad_input_and_big_stake_warning(self):
        j = self.make()
        self.assertFalse(j.buy("A", "twenty")[0])
        self.assertFalse(j.buy("", 20)[0])
        self.assertFalse(j.buy("?", 20)[0])
        self.assertFalse(j.sell("9", 5)[0])
        self.assertIn("more than the agreed $20", j.buy("A", 50)[1])

    def test_delete(self):
        j = self.make()
        j.buy("A", 20); j.sell("1", 30); j.buy("B", 5)
        self.assertTrue(j.delete("1")[0])
        self.assertFalse(j.delete("9")[0])
        self.assertEqual(Journal(path=j.path).profit(), 0)
        self.assertEqual(j.buy("C", 5)[1].split()[2], "#3")     # numbers never reused

    def test_report_empty_and_open(self):
        j = self.make()
        self.assertIn("no trades yet", j.report())
        j.buy("ZECT", 20, now=0)
        self.assertIn("open", j.report())


if __name__ == "__main__":
    unittest.main()
