# Run AlphaHunter on a server (24/7)

Any Ubuntu 22.04/24.04 VPS with 1 GB RAM is enough (Hetzner CX22, DigitalOcean $6, ...).

1. On your PC, stop the local bot and copy your data + settings to the server:

       taskkill /IM python.exe /F
       scp .env alert_history.json alert_state.json wallet_book.json blocked_tokens.json root@SERVER_IP:/root/

2. Log in and install:

       ssh root@SERVER_IP
       git clone -b claude/stoic-hamilton-iylarh https://github.com/stickytunechi04-hub/AlphaHunter_1.0 /opt/alphahunter
       bash /opt/alphahunter/AlphaHunter_1.0/deploy/setup_server.sh

3. Remove the PC's Startup shortcut so only the server sends alerts.

Daily use:

    journalctl -u alphahunter -f                              # live bot output
    bash /opt/alphahunter/AlphaHunter_1.0/deploy/scorecard.sh   # scorecard
    bash /opt/alphahunter/AlphaHunter_1.0/deploy/update.sh      # update + restart

Dashboard (private, through an SSH tunnel) — on your PC:

    ssh -L 8050:127.0.0.1:8050 root@SERVER_IP

then open http://127.0.0.1:8050 while that window stays open.
