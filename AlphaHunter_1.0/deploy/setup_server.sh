#!/usr/bin/env bash
# =========================================================
#  AlphaHunter — one-time server setup (Ubuntu 22.04 / 24.04)
#
#  Run as root, after cloning the repo to /opt/alphahunter:
#     bash /opt/alphahunter/AlphaHunter_1.0/deploy/setup_server.sh
#
#  - installs Python, makes a venv, installs requirements
#  - imports your data/.env from /root if you copied them there
#  - creates 2 services that start on boot and restart on crash:
#       alphahunter            (the bot)
#       alphahunter-dashboard  (dashboard on 127.0.0.1:8050, private)
#  Safe to run again.
# =========================================================
set -euo pipefail

REPO_DIR=/opt/alphahunter
APP_DIR=$REPO_DIR/AlphaHunter_1.0
RUN_USER=alphahunter
DATA_FILES="alert_history.json alert_state.json wallet_book.json blocked_tokens.json"

if [ "$(id -u)" -ne 0 ]; then echo "Run as root."; exit 1; fi
if [ ! -f "$APP_DIR/main.py" ]; then echo "Code not found in $APP_DIR (clone the repo first)."; exit 1; fi

echo "==> Installing Python"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git >/dev/null

echo "==> Service user"
id "$RUN_USER" >/dev/null 2>&1 || useradd --system --home "$REPO_DIR" --shell /usr/sbin/nologin "$RUN_USER"

echo "==> Importing data from /root (if present)"
for f in $DATA_FILES .env; do
  if [ -f "/root/$f" ] && [ ! -f "$APP_DIR/$f" ]; then
    mv "/root/$f" "$APP_DIR/$f"
    echo "    imported $f"
  fi
done

if [ ! -f "$APP_DIR/.env" ]; then
  echo "==> Telegram settings (not shown while typing the token)"
  read -r -s -p "    TELEGRAM_BOT_TOKEN: " TOKEN; echo
  read -r -p    "    TELEGRAM_CHAT_ID:   " CHAT
  printf 'TELEGRAM_BOT_TOKEN=%s\nTELEGRAM_CHAT_ID=%s\n' "$TOKEN" "$CHAT" > "$APP_DIR/.env"
fi
chmod 600 "$APP_DIR/.env"

echo "==> Python packages"
python3 -m venv "$REPO_DIR/.venv"
"$REPO_DIR/.venv/bin/pip" install -q --upgrade pip
"$REPO_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"

chown -R "$RUN_USER:$RUN_USER" "$REPO_DIR"

echo "==> Services"
cat > /etc/systemd/system/alphahunter.service <<UNIT
[Unit]
Description=AlphaHunter live bot
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_USER
WorkingDirectory=$APP_DIR
ExecStart=$REPO_DIR/.venv/bin/python main.py --watch
Environment=PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8
Restart=always
RestartSec=15

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/alphahunter-dashboard.service <<UNIT
[Unit]
Description=AlphaHunter dashboard (127.0.0.1:8050)
After=network-online.target

[Service]
User=$RUN_USER
WorkingDirectory=$APP_DIR
ExecStart=$REPO_DIR/.venv/bin/python main.py --dashboard --no-browser
Environment=PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8
Restart=always
RestartSec=15

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable -q alphahunter alphahunter-dashboard
systemctl restart alphahunter alphahunter-dashboard
sleep 5

echo
systemctl --no-pager --lines=0 status alphahunter | head -3 || true
echo
echo "✅ Done. Useful commands:"
echo "   journalctl -u alphahunter -f          # watch the bot live (Ctrl+C to stop watching)"
echo "   bash $APP_DIR/deploy/update.sh        # get the latest version"
echo "   cd $APP_DIR && sudo -u $RUN_USER $REPO_DIR/.venv/bin/python main.py --scorecard"
