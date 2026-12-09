#!/usr/bin/env bash
# Get the latest AlphaHunter version and restart (run as root).
set -euo pipefail
REPO_DIR=/opt/alphahunter
APP_DIR=$REPO_DIR/AlphaHunter_1.0
sudo -u alphahunter git -C "$REPO_DIR" pull --ff-only
"$REPO_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"
systemctl restart alphahunter alphahunter-dashboard
sleep 3
sudo -u alphahunter git -C "$REPO_DIR" log --oneline -1
systemctl --no-pager --lines=0 status alphahunter | head -3
