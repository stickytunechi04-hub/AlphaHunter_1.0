import json
import os
import tempfile
import unittest

from dashboard.export import export


class TestExport(unittest.TestCase):

    def test_static_page_has_snapshot_and_hides_full_wallets(self):
        d = tempfile.mkdtemp()
        hist = os.path.join(d, "h.json")
        with open(hist, "w") as f:
            json.dump([], f)
        wallets = os.path.join(d, "w.json")
        with open(wallets, "w") as f:
            json.dump({"stats": {"WALLETfullADDRESS1234567890": {"n": 6, "sum": 90, "wins": 5}},
                       "pending": [], "bots": [], "firsts": [], "signalled": []}, f)
        path, payload = export(os.path.join(d, "site"), hist, wallets, contact_url="https://t.me/x")
        page = open(path, encoding="utf-8").read()
        self.assertIn("window.STATIC_DATA", page)
        self.assertNotIn("WALLETfullADDRESS1234567890", page)
        self.assertEqual(payload["wallets"]["top"][0]["wallet"], "WALL…7890")
        self.assertEqual(payload["public"]["contact_url"], "https://t.me/x")
        self.assertNotIn("<!--STATIC_DATA-->", page)


class TestSafeJson(unittest.TestCase):

    def test_coin_names_cannot_break_the_page(self):
        import json
        from dashboard.export import safe_json
        nasty = {"symbol": "<!--<script></script>&", "x": float("nan")}
        blob = safe_json(nasty)
        for bad in "<>&":
            self.assertNotIn(bad, blob)
        self.assertEqual(json.loads(blob.replace("NaN", "null"))["symbol"], nasty["symbol"])


class TestNetlifyHeaders(unittest.TestCase):

    def test_headers_file_forces_html(self):
        import os, tempfile
        from dashboard.export import export
        d = tempfile.mkdtemp()
        path = os.path.join(d, "h.json")
        open(path, "w").write("[]")
        export(out_dir=d, history_file=path, wallet_file="")
        text = open(os.path.join(d, "_headers")).read()
        self.assertIn("/index.html\n  Content-Type: text/html", text)


class TestAnalytics(unittest.TestCase):

    def test_beacon_only_when_token_set(self):
        import os, tempfile
        from unittest import mock
        from dashboard.export import export
        d = tempfile.mkdtemp()
        path = os.path.join(d, "h.json")
        open(path, "w").write("[]")
        page = lambda: open(export(out_dir=d, history_file=path, wallet_file="")[0], encoding="utf-8").read()
        self.assertNotIn("cloudflareinsights", page())
        with mock.patch("config.PUBLIC_ANALYTICS_TOKEN", "tok123"):
            self.assertIn('data-cf-beacon=\'{"token": "tok123"}\'', page())
