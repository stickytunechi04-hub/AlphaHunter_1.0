import os
import tempfile
import unittest
from datetime import datetime

from alerts.daily import DailySummary, build_summary
from tests.test_commands import data


def at(hour, day=10):
    return datetime(2026, 12, day, hour, 5).timestamp()


class TestDaily(unittest.TestCase):

    def test_sends_once_per_day_after_hour_and_survives_restart(self):
        sent = []
        path = os.path.join(tempfile.mkdtemp(), "d.json")
        d = DailySummary(sent.append, get_data=data, hour=21, state_file=path)
        self.assertFalse(d.maybe_send(at(20)))
        self.assertTrue(d.maybe_send(at(21)))
        self.assertFalse(d.maybe_send(at(23)))
        again = DailySummary(sent.append, get_data=data, hour=21, state_file=path)   # restart
        self.assertFalse(again.maybe_send(at(22)))
        self.assertTrue(again.maybe_send(at(21, day=11)))
        self.assertEqual(len(sent), 2)

    def test_summary_text(self):
        d = data()
        for a in d["alerts"]:
            a["time"] = at(20)
        text = build_summary(d, now=at(21))
        self.assertIn("1 signals today", text)
        self.assertIn("&lt;GEM&gt;", text)
        self.assertIn("1 coins blocked", text)
        self.assertIn("Nothing proven yet", text)
        self.assertIn("6/30", text)
