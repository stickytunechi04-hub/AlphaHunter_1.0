"""
AlphaHunter dashboard — a small local web app.

    python main.py --dashboard          # opens http://127.0.0.1:8050

Read-only and local-only (127.0.0.1): it reads the files the live bot
writes and never trades, sends messages or changes settings.
"""

import json
import os
import webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

from dashboard import data

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
PAGES = {"/": ("index.html", "text/html; charset=utf-8")}


class Handler(BaseHTTPRequestHandler):

    history_file = data.TRACK_HISTORY_FILE
    wallet_file = data.WALLET_FILE

    def _send(self, body, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):

        path = self.path.split("?", 1)[0]

        if path == "/api/data":
            try:
                payload = data.build(self.history_file, self.wallet_file)
                self._send(json.dumps(payload).encode(), "application/json")
            except Exception as error:
                self._send(json.dumps({"error": str(error)}).encode(), "application/json", 500)
            return

        if path in PAGES:
            name, ctype = PAGES[path]
            with open(os.path.join(STATIC, name), "rb") as f:
                self._send(f.read(), ctype)
            return

        self._send(b"not found", "text/plain", 404)

    def log_message(self, *args):     # keep the console quiet
        pass


def make_server(port=8050, host="127.0.0.1", history_file=None, wallet_file=None):

    handler = type("BoundHandler", (Handler,), {
        "history_file": history_file or data.TRACK_HISTORY_FILE,
        "wallet_file": wallet_file if wallet_file is not None else data.WALLET_FILE,
    })

    return ThreadingHTTPServer((host, port), handler)


def run(port=8050, open_browser=True):

    server = make_server(port)
    url = f"http://127.0.0.1:{port}"
    print(f"\n📊 Dashboard running at {url}")
    print("   Keep this window open. Press Ctrl+C to stop the dashboard (the bot keeps running).")

    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n👋 Dashboard stopped.")
    finally:
        server.server_close()
