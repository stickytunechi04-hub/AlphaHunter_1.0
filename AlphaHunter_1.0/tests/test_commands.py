import unittest

from alerts.commands import CommandBot, reply_scorecard, reply_signals, reply_status

NOW = 1_800_000_000


def data(status="testing"):
    best = {"name": "Hold 1h, then sell", "avg": 6.0, "n": 6}
    return {
        "cost_pct": 3.0,
        "strategies": [{"name": "Survivor", "status": status, "alerts": 6, "best": best, "proof_n": 30},
                       {"name": "Launch", "status": "losing", "alerts": 93, "best": None, "proof_n": 30}],
        "alerts": [{"kind": "alert", "symbol": "<GEM>", "strategy": "survivor", "time": NOW - 60,
                    "h1": 13.2, "h6": None, "h24": "GONE"},
                   {"kind": "blocked_safety", "symbol": "BAD", "strategy": "launch", "time": NOW - 60,
                    "h1": None, "h6": None, "h24": None}],
        "wallets": {"judged": 10, "ready": 2, "smart": 0, "pending": 5, "top": []},
    }


class FakeResponse:
    def __init__(self, result):
        self.result = result

    def raise_for_status(self):
        pass

    def json(self):
        return {"ok": True, "result": self.result}


def update(uid, chat, text):
    return {"update_id": uid, "message": {"chat": {"id": chat}, "text": text}}


class TestReplies(unittest.TestCase):

    def test_scorecard_is_honest(self):
        text = reply_scorecard(data())
        self.assertIn("Nothing proven yet", text)
        self.assertIn("+6.0%", text)
        self.assertIn("6/30", text)
        self.assertIn("Proven: Survivor", reply_scorecard(data("proven")))

    def test_signals_escape_html_and_skip_blocked(self):
        text = reply_signals(data())
        self.assertIn("&lt;GEM&gt;", text)
        self.assertIn("+13% / — / GONE", text)
        self.assertNotIn("BAD", text)

    def test_status(self):
        info = {"started": NOW - 7200, "scan_no": 240, "last_scan": NOW - 20, "failures": 0}
        text = reply_status(info, data(), now=NOW)
        self.assertIn("🟢", text)
        self.assertIn("survivor 1", text)
        self.assertIn("🟠", reply_status({"started": NOW, "last_scan": None}, data(), now=NOW))


class TestPolling(unittest.TestCase):

    def make(self, batches):
        self.sent = []
        self.calls = []

        def http_get(url, params=None, timeout=None):
            self.calls.append(params)
            return FakeResponse(batches.pop(0) if batches else [])

        return CommandBot("TOKEN", 42, self.sent.append, lambda: {"started": NOW},
                          get_data=data, http_get=http_get)

    def test_only_owner_gets_answers(self):
        bot = self.make([[update(1, 42, "/scorecard"), update(2, 999, "/scorecard"),
                          update(3, 42, "hello"), update(4, 42, "/help@AlphaBot")]])
        self.assertEqual(bot.poll_once(timeout=0), 2)
        self.assertIn("Scorecard", self.sent[0])
        self.assertIn("commands", self.sent[1])
        self.assertEqual(bot.offset, 5)

    def test_old_commands_are_skipped_at_start(self):
        bot = self.make([[update(7, 42, "/status"), update(8, 42, "/status")], []])
        bot.skip_old()
        self.assertEqual(bot.offset, 9)
        self.assertEqual(bot.poll_once(timeout=0), 0)
        self.assertEqual(self.calls[-1]["offset"], 9)

    def test_data_errors_are_reported_not_raised(self):
        bot = self.make([[update(1, 42, "/signals")]])
        bot.get_data = lambda: (_ for _ in ()).throw(ValueError("bad json"))
        bot.poll_once(timeout=0)
        self.assertIn("bad json", self.sent[0])
