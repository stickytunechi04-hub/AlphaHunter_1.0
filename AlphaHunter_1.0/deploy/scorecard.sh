#!/usr/bin/env bash
# Show the scorecard on the server: bash /opt/alphahunter/AlphaHunter_1.0/deploy/scorecard.sh [--details]
cd /opt/alphahunter/AlphaHunter_1.0
sudo -u alphahunter /opt/alphahunter/.venv/bin/python main.py --scorecard "$@"
