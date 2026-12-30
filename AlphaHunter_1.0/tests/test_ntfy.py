import os
import tempfile
import unittest

from alerts.ntfy import MultiNotifier, NtfyNotifier, plain_text, setup


class Resp:
    def __init__(self, code=200):
        self.status_code = code
        self.text = ""


class TestNtfy(unittest.TestCase):

    def test_plain_text_strips_telegram_html(self):
        self.assertEqual(plain_text('<b>SURVIVOR</b> &amp; <a href="https://x.io/a">DexScreener</a>'),
                         "SURVIVOR & DexScreener (https://x.io/a)")

    def test_send_posts_plain_utf8_to_topic(self):
        calls = []
        n = NtfyNotifier(topic="t123", server="https://ntfy.example/",
                         post=lambda url, data, timeout: calls.append((url, data)) or Resp())
        self.assertTrue(n.send("🏛 <b>Hi</b>"))
        self.assertEqual(calls, [("https://ntfy.example/t123", "🏛 Hi".encode())])

    def test_error_returns_false(self):
        n = NtfyNotifier(topic="t", post=lambda *a, **k: Resp(500))
        self.assertFalse(n.send("x"))

    def test_backups_never_uploaded(self):
        n = NtfyNotifier(topic="t", post=lambda *a, **k: self.fail("must not upload"))
        self.assertFalse(n.send_document("backup.zip"))

    def test_multi_survives_one_failing_channel(self):
        class Boom:
            def send(self, text):
                raise RuntimeError("deleted bot")
        good = NtfyNotifier(topic="t", post=lambda *a, **k: Resp())
        self.assertTrue(MultiNotifier([Boom(), good]).send("x"))


class TestSetup(unittest.TestCase):

    def test_creates_topic_once_and_keeps_other_lines(self):
        with tempfile.TemporaryDirectory() as d:
            env = os.path.join(d, ".env")
            with open(env, "w") as f:
                f.write("TELEGRAM_CHAT_ID=1\n")
            out = setup(env, make_topic=lambda: "alphahunter-abc", test=False)
            self.assertIn("alphahunter-abc", out)
            setup(env, make_topic=lambda: "other", test=False)       # second run: unchanged
            with open(env) as f:
                self.assertEqual(f.read(), "TELEGRAM_CHAT_ID=1\nNTFY_TOPIC=alphahunter-abc\n")


if __name__ == "__main__":
    unittest.main()
