import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from dashboard import phone


def rec(t, sym="GEM"):
    return dict(kind="alert", note="", strategy="survivor", notified=True, time=t, symbol=sym,
                chain="solana", address=f"ADDR{t}", pair_address="P", url="", reason="NEW", grade="A",
                score=70, price=1.0, peak_price=1.3, checks={"1": {"pct": 5.0}}, missed=[], milestones=[],
                milestone_times={}, timing=True, levels={}, stops={}, features={})


class TestPhoneApp(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        hist = os.path.join(self.dir, "h.json")
        with open(hist, "w") as f:
            json.dump([rec(100, "<b>X</b>"), rec(200)], f)
        self.journal = os.path.join(self.dir, "real.json")
        self.info = {"scan_no": 3, "last_scan": None, "failures": 0}
        self.server = phone.make_server("123456", port=0, host="127.0.0.1", info=self.info,
                                        history_file=hist, wallet_file=None, journal_path=self.journal)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def req(self, path, body=None, cookie=None, headers=None):
        h = {"Content-Type": "application/json", **(headers or {})}
        if cookie:
            h["Cookie"] = cookie
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, headers=h)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, resp.read(), resp.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers

    def login(self, pin="123456"):
        status, body, headers = self.req("/login", {"pin": pin})
        return status, (headers.get("Set-Cookie") or "").split(";")[0]

    def test_requires_pin(self):
        status, body, _ = self.req("/")
        self.assertIn(b"Enter your PIN", body)
        self.assertEqual(self.req("/api/app")[0], 401)
        self.assertEqual(self.req("/api/buy", {"symbol": "A", "dollars": 5})[0], 401)

    def test_login_data_and_journal(self):
        status, cookie = self.login()
        self.assertEqual(status, 200)
        self.assertIn(b"Latest Survivor alerts", self.req("/", cookie=cookie)[1])
        d = json.loads(self.req("/api/app", cookie=cookie)[1])
        self.assertEqual(d["survivor"]["alerts"], 2)
        self.assertEqual(d["recent"][0]["address"], "ADDR200")
        self.assertFalse(d["bot"]["ok"])
        s, b, _ = self.req("/api/buy", {"symbol": "gem", "dollars": "20"}, cookie=cookie)
        self.assertTrue(json.loads(b)["ok"])
        s, b, _ = self.req("/api/sell", {"trade": "1", "dollars": "22"}, cookie=cookie)
        self.assertTrue(json.loads(b)["ok"])
        d = json.loads(self.req("/api/app", cookie=cookie)[1])
        self.assertEqual(d["journal"]["profit"], 2.0)
        s, b, _ = self.req("/api/buy", {"symbol": "", "dollars": "20"}, cookie=cookie)
        self.assertEqual(s, 400)
        s, b, _ = self.req("/api/delete", {"trade": "1"}, cookie=cookie)
        self.assertTrue(json.loads(b)["ok"])

    def test_lockout_after_wrong_pins(self):
        for _ in range(phone.MAX_TRIES):
            self.assertEqual(self.login("000000")[0], 403)
        self.assertEqual(self.login("123456")[0], 429)       # even the right PIN is refused now

    def test_cross_site_post_refused(self):
        _, cookie = self.login()
        s, _, _ = self.req("/api/buy", {"symbol": "A", "dollars": 5}, cookie=cookie,
                           headers={"Origin": "http://evil.example"})
        self.assertEqual(s, 403)

    def test_check_text(self):
        bad = phone.check_text("hello")
        self.assertFalse(bad["ok"])
        good = phone.check_text("So11111111111111111111111111111111111111112",
                                check=lambda a: "🔎 <b>SOL</b> &amp; friends")
        self.assertEqual(good["msg"], "🔎 SOL & friends")
        _, cookie = self.login()
        s, b, _ = self.req("/api/check", {"address": "nope"}, cookie=cookie)
        self.assertFalse(json.loads(b)["ok"])

    def test_helpers(self):
        self.assertTrue(phone.is_private("192.168.1.5"))
        self.assertTrue(phone.is_private("::ffff:10.0.0.2"))
        self.assertFalse(phone.is_private("8.8.8.8"))
        with self.assertRaises(ValueError):
            phone.make_server("12", port=0)

    def test_address_watch(self):
        ips, sent = ["10.0.0.5"], []
        w = phone.AddressWatch(sent.append, port=8060, get_ip=lambda: ips[0])
        self.assertFalse(w.check())
        ips[0] = "10.0.0.9"
        self.assertTrue(w.check())
        self.assertIn("http://10.0.0.9:8060", sent[0])
        self.assertFalse(w.check())

    def test_setup_creates_pin_once(self):
        env = os.path.join(self.dir, ".env")
        with open(env, "w") as f:
            f.write("NTFY_TOPIC=x\n")
        out = phone.setup(env_path=env, make_pin=lambda: "654321")
        self.assertIn("654321", out)
        phone.setup(env_path=env, make_pin=lambda: "999999")
        text = open(env).read()
        self.assertIn("NTFY_TOPIC=x", text)
        self.assertEqual(text.count("PHONE_PIN="), 1)


if __name__ == "__main__":
    unittest.main()
