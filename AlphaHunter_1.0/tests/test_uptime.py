import unittest

from core.uptime import PauseWatch, ScanStats, keep_awake, format_parts, fmt_duration
from alerts.commands import reply_status


class TestPauseWatch(unittest.TestCase):

    def test_detects_sleep_not_normal_ticks(self):
        seen = []
        w = PauseWatch(lambda lost, at: seen.append(round(lost)), tick=10, threshold=120)
        self.assertEqual(w.check(0, 10.5), 0)               # normal tick
        self.assertEqual(w.check(0, 60), 0)                  # a hiccup, not a pause
        self.assertEqual(round(w.check(0, 3 * 3600 + 10)), 3 * 3600)
        self.assertEqual(seen, [3 * 3600])
        self.assertEqual(w.count, 1)
        self.assertEqual(fmt_duration(3 * 3600 + 20 * 60), "3h 20m")

    def test_keep_awake_is_harmless_off_windows(self):
        self.assertIn(keep_awake(), (True, False))


class TestScanStats(unittest.TestCase):

    def test_speed_and_slowest_part(self):
        s = ScanStats(interval=30)
        for i in range(10):
            s.add(1000 + i * 300, {"download": 20, "wallet test": 280})
        summ = s.summary(now=1000 + 10 * 300)
        self.assertEqual(summ["per_hour"], 10)
        self.assertEqual(summ["normal"], 120)
        self.assertEqual(summ["slowest"], "wallet test")
        self.assertTrue(s.is_slow({"download": 20, "wallet test": 280}))
        self.assertFalse(s.is_slow({"download": 5}))
        self.assertEqual(format_parts({"a": 1, "b": 9}), "b 9s · a 1s")

    def test_status_shows_speed(self):
        s = ScanStats(interval=30)
        for i in range(10):
            s.add(i * 300, {"wallet test": 290})
        text = reply_status({"started": 0, "scan_no": 10, "last_scan": 3000, "stats": s,
                             "paused_total": 7200}, {"alerts": []}, now=3000)
        self.assertIn("Scans last hour: 10 (normal ≈120)", text)
        self.assertIn("most time in: wallet test", text)
        self.assertIn("Paused (PC asleep/frozen) since start: 2h 0m", text)


if __name__ == "__main__":
    unittest.main()
