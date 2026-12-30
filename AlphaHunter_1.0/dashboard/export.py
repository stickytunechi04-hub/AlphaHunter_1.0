"""
Public results page: a single self-contained HTML file with a snapshot of the
results baked in. Host it anywhere static (e.g. Netlify Drop) — no server needed.

    python main.py --export-site        # writes site/index.html
"""

import json
import os
import time

from dashboard import data

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "index.html")


def public_data(snapshot, contact_url=None, contact_text=None):
    """Same data as the private dashboard, minus things that shouldn't be public."""

    snapshot = dict(snapshot)
    if snapshot.get("wallets"):
        w = dict(snapshot["wallets"])
        w["top"] = [dict(x, wallet=x["wallet"][:4] + "…" + x["wallet"][-4:]) for x in w["top"]]
        snapshot["wallets"] = w
    snapshot["data_updated"] = snapshot["generated"]
    snapshot["public"] = {"contact_url": contact_url, "contact_text": contact_text}
    return snapshot


HEADERS = """/
  Content-Type: text/html; charset=UTF-8
  X-Content-Type-Options: nosniff
/index.html
  Content-Type: text/html; charset=UTF-8
  X-Content-Type-Options: nosniff
"""


def safe_json(payload):
    """JSON that can sit inside <script> whatever coin names contain (<!--, </script>, ...)."""

    blob = json.dumps(payload, ensure_ascii=True, default=str)
    for ch, esc in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026")):
        blob = blob.replace(ch, esc)
    return blob


def export(out_dir="site", history_file=None, wallet_file=None, contact_url=None, contact_text=None):

    from config import PUBLIC_CONTACT_URL, PUBLIC_CONTACT_TEXT

    snapshot = data.build(history_file or data.TRACK_HISTORY_FILE,
                          wallet_file if wallet_file is not None else data.WALLET_FILE)
    payload = public_data(snapshot, contact_url or PUBLIC_CONTACT_URL, contact_text or PUBLIC_CONTACT_TEXT)

    with open(STATIC, encoding="utf-8") as f:
        page = f.read()

    blob = safe_json(payload)
    page = page.replace("<!--STATIC_DATA-->", f"<script>window.STATIC_DATA = {blob};</script>", 1)
    from config import PUBLIC_ANALYTICS_TOKEN
    if PUBLIC_ANALYTICS_TOKEN:
        beacon = json.dumps({"token": str(PUBLIC_ANALYTICS_TOKEN)}).replace("<", "")
        page = page.replace("</body>", "<script defer src=\"https://static.cloudflareinsights.com/beacon.min.js\" "
                            f"data-cf-beacon='{beacon}'></script>\n</body>", 1)
    page = page.replace("<title>AlphaHunter</title>", "<title>AlphaHunter — transparent results</title>", 1)

    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)

    # Netlify: always serve the page as a web page (some sites got it as plain text)
    with open(os.path.join(out_dir, "_headers"), "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADERS)

    return path, payload
