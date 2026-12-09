import os
import tempfile
import unittest
import zipfile
import io
from unittest import mock

from dashboard import publish


class Resp:
    def __init__(self, code, body=b'{"ssl_url": "https://x.netlify.app"}'):
        self.status_code, self.content, self.text = code, body, body.decode()

    def json(self):
        import json
        return json.loads(self.content)


ENV = {"NETLIFY_AUTH_TOKEN": "tok", "NETLIFY_SITE_ID": "site"}


class TestPublish(unittest.TestCase):

    def site(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "index.html"), "w") as f:
            f.write("<html></html>")
        return d

    def test_deploy_sends_zip_with_token(self):
        sent = {}

        def post(url, data, headers, timeout):
            sent.update(url=url, data=data, headers=headers)
            return Resp(200)

        ok, msg = publish.deploy(self.site(), "site", "tok", post=post)
        self.assertTrue(ok)
        self.assertEqual(msg, "https://x.netlify.app")
        self.assertIn("/sites/site/deploys", sent["url"])
        self.assertEqual(sent["headers"]["Authorization"], "Bearer tok")
        self.assertEqual(zipfile.ZipFile(io.BytesIO(sent["data"])).namelist(), ["index.html"])

    def test_bad_token_and_site(self):
        self.assertIn("token", publish.deploy(self.site(), "s", "t", post=lambda *a, **k: Resp(401))[1])
        self.assertIn("SITE_ID", publish.deploy(self.site(), "s", "t", post=lambda *a, **k: Resp(404))[1])

    def test_needs_credentials(self):
        with mock.patch.dict(os.environ, {"NETLIFY_AUTH_TOKEN": "", "NETLIFY_SITE_ID": ""}):
            ok, msg = publish.publish(export_fn=lambda out_dir: self.fail("should not export"))
        self.assertFalse(ok)
        self.assertIn(".env", msg)

    def test_auto_publisher_every_48h(self):
        calls = []
        state = os.path.join(tempfile.mkdtemp(), "p.json")
        with mock.patch.dict(os.environ, ENV):
            p = publish.AutoPublisher(hours=48, state_file=state, publish_fn=lambda: calls.append(1) or (True, "ok"))
            self.assertEqual(p.maybe_publish(now=1_000_000), (True, "ok"))
            self.assertIsNone(p.maybe_publish(now=1_000_000 + 47 * 3600))
            again = publish.AutoPublisher(hours=48, state_file=state, publish_fn=lambda: (True, "ok"))
            self.assertIsNone(again.maybe_publish(now=1_000_000 + 3600))     # remembered across restart
            self.assertIsNotNone(p.maybe_publish(now=1_000_000 + 49 * 3600))
        self.assertEqual(len(calls), 2)

    def test_off_without_credentials(self):
        with mock.patch.dict(os.environ, {"NETLIFY_AUTH_TOKEN": "", "NETLIFY_SITE_ID": ""}):
            p = publish.AutoPublisher(hours=48, state_file=None, publish_fn=lambda: self.fail())
            self.assertIsNone(p.maybe_publish(now=10**9))


if __name__ == "__main__":
    unittest.main()
