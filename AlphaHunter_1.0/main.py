"""
=========================================
AlphaHunter v1.0.0
=========================================

Usage:
    python main.py                       # one live scan (DexScreener)
    python main.py --watch               # LIVE: scan forever + Telegram alerts
    python main.py --watch --dry-run     # live scan, print alerts instead of sending
    python main.py --test-alert          # send one test message to Telegram
    python main.py --scorecard           # how did past alerts perform? (--send to Telegram)
    python main.py --scorecard --details # one line per alert
    python main.py --check-token solana <MINT> [--raw]   # run the rug check on one token
    python main.py --offline FILE.json   # scan saved pairs (no network)
    python main.py -v                    # also print first enriched coin
"""

import argparse
import json
import time
from datetime import datetime

import requests

from config import APP_NAME, VERSION, SCAN_INTERVAL, ALERT_MODE, ALERT_MODES
from core.scanner import Scanner


def build_notifier(dry_run):

    from alerts.telegram import TelegramNotifier, ConsoleNotifier

    if dry_run:
        return ConsoleNotifier()

    notifier = TelegramNotifier()

    if not notifier.configured:
        raise SystemExit(
            "❌ Telegram not configured.\n"
            "   Create a .env file with TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID\n"
            "   (see .env.example), or run with --dry-run."
        )

    return notifier


def show_candidates(manager, coins, sent, top=5):
    """Print the best coins of this scan and why they did / didn't alert."""

    sent_ids = {id(c) for c in sent}

    for coin in coins[:top]:

        if id(coin) in sent_ids:
            status = "🔔 ALERTED"
        else:
            blockers = manager.blockers(coin)
            safety = manager.safety.peek(coin) if manager.safety is not None else None
            if blockers:
                status = "⛔ " + ", ".join(blockers)
            elif safety is not None and not safety.safe:
                status = "🛑 " + "; ".join(safety.reasons[:3])
            else:
                status = "⏸ already alerted"

        print(
            f"   {coin['symbol'][:12]:<12} {coin['chain'][:8]:<8}"
            f" score:{coin['final_score']:>3} conf:{coin['confidence']:>3}"
            f" risk:{coin['risk_score']:>2}  {status}"
        )


MAX_BACKOFF = 120   # seconds; longest wait between retries after failures


def watch(scanner, notifier, interval, mode):

    from alerts.alert_manager import AlertManager
    from alerts.tracker import OutcomeTracker
    from safety.checker import SafetyChecker

    manager = AlertManager(notifier, mode=mode, safety=SafetyChecker())
    tracker = OutcomeTracker(notifier)
    rules = manager.rules

    summary = (
        f"mode={mode}: score ≥ {rules['score']}, conf ≥ {rules['confidence']}, "
        f"risk ≤ {rules['risk']}, every {interval}s"
    )

    print(f"\n👁  Live watch started — {summary}")
    print("   Press Ctrl+C to stop.\n")

    notifier.send(f"👁 {APP_NAME} live watch started\n{summary}")

    scan_no = 0
    failures = 0
    shown_checks = set()      # print each rug-check verdict once

    while True:

        scan_no += 1
        started = time.time()
        stamp = datetime.now().strftime("%H:%M:%S")

        print(f"\n[{stamp}] Scan #{scan_no}")

        try:
            coins = scanner.download(show_report=False)
            manager.observe(scanner.last_seen)
            sent = manager.process(coins)
            if failures:
                print(f"[{stamp}] ✅ Connection back after {failures} failed scan(s)")
            print(f"[{stamp}] 🔔 {len(sent)} alert(s) sent"
                  + (": " + ", ".join(c["symbol"] for c in sent) if sent else ""))
            show_candidates(manager, coins, sent)
            failures = 0

            for coin, result in manager.safety_log:
                if id(result) in shown_checks:
                    continue
                shown_checks.add(id(result))
                if result.status == "error":
                    verdict = f"⚠ check unavailable — {'; '.join(result.reasons)}"
                elif result.safe:
                    verdict = f"✅ passed — {result.note}"
                else:
                    verdict = f"🛑 BLOCKED — {'; '.join(result.reasons[:3])}"
                print(f"[{stamp}] 🛡 Rug check {coin['symbol']} ({coin['chain']}): {verdict}")

            # result tracking (never let it break scanning)
            try:
                for coin in sent:
                    tracker.record(coin)
                for coin, kind, note in manager.shadow:
                    if not tracker.tracked(coin):
                        tracker.record(coin, kind=kind, note=note)
                        print(f"[{stamp}] 👻 Shadow-tracking {coin['symbol']} ({note})")
                tracker.update_peaks(coins)
                tracker.poll()
                for r, h, res in tracker.check_due():
                    print(f"[{stamp}] 📊 {r['symbol']} {h}h result: {res['pct']:+.1f}%")
            except Exception as error:
                print(f"[{stamp}] ⚠ Result tracking skipped: {error}")

        except KeyboardInterrupt:
            raise

        except Exception as error:
            failures += 1
            print(f"[{stamp}] ⚠ Scan failed ({failures} in a row): {error}")

        # back off when the network keeps failing (max 2 min), and say so
        if failures:
            wait = min(interval * 2 ** (failures - 1), MAX_BACKOFF)
            print(f"[{stamp}] 🔌 Connection problem — retrying in {wait}s "
                  f"(check internet / WARP). The bot keeps trying by itself.")
        else:
            wait = interval

        wait = max(0, wait - (time.time() - started))

        time.sleep(wait)


def check_token(chain, address, raw=False):

    from safety.checker import check_raw

    chain = chain.lower()

    try:
        result, data = check_raw(chain, address)
    except Exception as error:
        print(f"❌ Rug check failed: {error.__class__.__name__}: {error}")
        return

    print(f"\nChain: {chain}\nToken: {address}\n")

    if chain == "solana" and isinstance(data, dict):
        from safety.rugcheck import insider_pct, top10_pct
        token = data.get("token") if isinstance(data.get("token"), dict) else {}
        ins, top = insider_pct(data, token), top10_pct(data)
        print(f"Insider networks hold: {'?' if ins is None else f'{ins:.1f}%'} of supply")
        print(f"Top-10 wallets (excl. pools): {'?' if top is None else f'{top:.1f}%'}\n")

    if result.safe:
        print(f"✅ WOULD ALLOW  {result.note}")
    else:
        print("🛑 WOULD BLOCK")
        for reason in result.reasons:
            print(f"   - {reason}")

    if raw and data is not None:
        print("\nRaw fields (for debugging the parser):")
        for key, value in (data.items() if isinstance(data, dict) else []):
            text = json.dumps(value, ensure_ascii=False, default=str)
            print(f"   {key}: {text[:300]}{'…' if len(text) > 300 else ''}")


def main():

    parser = argparse.ArgumentParser(description=f"{APP_NAME} scanner")
    parser.add_argument("--offline", metavar="FILE",
                        help="JSON file with DexScreener pairs (list or {'pairs': [...]})")
    parser.add_argument("--watch", action="store_true",
                        help="scan continuously and send alerts")
    parser.add_argument("--interval", type=int, default=SCAN_INTERVAL,
                        help=f"seconds between scans (default {SCAN_INTERVAL})")
    parser.add_argument("--mode", choices=list(ALERT_MODES), default=ALERT_MODE,
                        help=f"alert strictness (default {ALERT_MODE})")
    parser.add_argument("--dry-run", action="store_true",
                        help="print alerts instead of sending to Telegram")
    parser.add_argument("--test-alert", action="store_true",
                        help="send a test message to Telegram and exit")
    parser.add_argument("--scorecard", action="store_true",
                        help="show how past alerts performed (add --send to post to Telegram)")
    parser.add_argument("--send", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--details", action="store_true",
                        help="with --scorecard: one line per alert")
    parser.add_argument("--check-token", nargs=2, metavar=("CHAIN", "ADDRESS"),
                        help="run the rug check on one token, e.g. --check-token solana <mint>")
    parser.add_argument("--raw", action="store_true",
                        help="with --check-token: also print the raw API fields")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    print("=" * 50)
    print(f"🚀 {APP_NAME} v{VERSION}")
    print("=" * 50)

    if args.check_token:
        check_token(*args.check_token, raw=args.raw)
        return

    if args.scorecard:
        from alerts.tracker import OutcomeTracker
        tracker = OutcomeTracker()
        text = tracker.scorecard()
        print(text)
        if args.details:
            print()
            print(tracker.details())
        if args.send:
            build_notifier(args.dry_run).send(text)
        return

    if args.test_alert:
        notifier = build_notifier(args.dry_run)
        ok = notifier.send(f"✅ {APP_NAME} v{VERSION} is connected. Alerts will arrive here.")
        print("Test alert sent ✅" if ok else "Test alert failed ❌")
        return

    scanner = Scanner(verbose=args.verbose)

    if args.offline:

        with open(args.offline) as f:
            data = json.load(f)

        pairs = data.get("pairs", []) if isinstance(data, dict) else data

        print(f"\nLoaded {len(pairs)} pairs from {args.offline}")

        coins = scanner.analyze(pairs)
        scanner.report(coins)

        if args.dry_run:
            from alerts.alert_manager import AlertManager
            from alerts.telegram import ConsoleNotifier
            AlertManager(ConsoleNotifier(), state_file=None, mode=args.mode).process(coins)

        return

    if args.watch:
        try:
            watch(scanner, build_notifier(args.dry_run), args.interval, args.mode)
        except KeyboardInterrupt:
            print("\n👋 Live watch stopped.")
        return

    try:
        scanner.download()

    except requests.ConnectionError as error:
        print(f"\n❌ Cannot reach DexScreener: {error.__class__.__name__}")
        print("   Check your internet connection. If the browser can't open")
        print("   https://api.dexscreener.com either, try DNS 1.1.1.1 / 8.8.8.8 or a VPN.")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
