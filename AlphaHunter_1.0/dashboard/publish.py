"""
Auto-update the public page on Netlify.

Needs two lines in .env (never in chat, never committed):
    NETLIFY_AUTH_TOKEN=...   Netlify: User settings > Applications > Personal access tokens
    NETLIFY_SITE_ID=...      Netlify: your site > Site configuration > Site details > Site ID

Netlify's free plan allows about 20 updates a month (15 of 300 credits each),
so the live bot updates every PUBLIC_UPDATE_HOURS (default 48h) — about 15 a month.

    python main.py --publish-site      # update once, right now (test)
"""

import io
import json
import os
import time
import zipfile

import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from config import PUBLIC_UPDATE_HOURS, PUBLIC_STATE_FILE

DEPLOY_URL = "https://api.netlify.com/api/v1/sites/{}/deploys"


def credentials():
    return os.getenv("NETLIFY_AUTH_TOKEN"), os.getenv("NETLIFY_SITE_ID")


def zip_dir(folder):

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(folder):
            for name in files:
                full = os.path.join(root, name)
                z.write(full, os.path.relpath(full, folder))
    return buf.getvalue()


def deploy(folder, site_id, token, post=None):
    """Upload the folder as a new production deploy. Returns (ok, message)."""

    post = post or requests.post
    try:
        r = post(DEPLOY_URL.format(site_id), data=zip_dir(folder), timeout=(10, 60),
                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/zip"})
    except requests.RequestException as error:
        return False, f"Netlify unreachable ({error.__class__.__name__})"

    if r.status_code in (401, 403):
        return False, "Netlify refused the token (check NETLIFY_AUTH_TOKEN in .env)"
    if r.status_code == 404:
        return False, "Netlify site not found (check NETLIFY_SITE_ID in .env)"
    if r.status_code >= 300:
        return False, f"Netlify error {r.status_code}: {r.text[:150]}"

    body = r.json() if r.content else {}
    return True, body.get("ssl_url") or body.get("url") or "deployed"


def publish(export_fn=None, deploy_fn=deploy, out_dir="site"):
    """Export the page and upload it. Returns (ok, message)."""

    token, site_id = credentials()
    if not token or not site_id:
        return False, "Add NETLIFY_AUTH_TOKEN and NETLIFY_SITE_ID to .env to auto-update the public page"

    if export_fn is None:
        from dashboard.export import export as export_fn
    path, payload = export_fn(out_dir=out_dir)
    ok, msg = deploy_fn(os.path.dirname(path) or ".", site_id, token)
    return ok, (f"{msg} · {payload['totals']['alerts']} signals" if ok else msg)


class AutoPublisher:
    """Publishes at most once every `hours`; remembers the last time across restarts."""

    def __init__(self, hours=PUBLIC_UPDATE_HOURS, state_file=PUBLIC_STATE_FILE, publish_fn=publish):

        self.hours = hours
        self.state_file = state_file
        self.publish_fn = publish_fn
        self.last = self._load()

    @property
    def enabled(self):
        token, site_id = credentials()
        return bool(self.hours and token and site_id)

    def _load(self):
        try:
            with open(self.state_file) as f:
                return json.load(f).get("last", 0)
        except (OSError, ValueError, TypeError):
            return 0

    def maybe_publish(self, now=None):
        """Returns None if not due, else (ok, message)."""

        now = time.time() if now is None else now
        if not self.enabled or now - self.last < self.hours * 3600:
            return None

        self.last = now                      # mark first: a failure must not retry every scan
        if self.state_file:
            with open(self.state_file, "w") as f:
                json.dump({"last": now}, f)
        return self.publish_fn()
