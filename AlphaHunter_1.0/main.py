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
    python main.py --dashboard           # dashboard in your browser
    python main.py --offline FILE.json   # scan saved pairs (no network)
    python main.py -v                    # also print first enriched coin
"""

import argparse
import json
import os
import time
from datetime import datetime

import requests

from config import APP_NAME, VERSION, SCAN_INTERVAL, ALERT_MODE, ALERT_MODES
from core.scanner import Scanner


def build_notifier(dry_run):

    from alerts.telegram import TelegramNotifier, ConsoleNotifier

    if dry_run:
        return ConsoleNotifier()

    from alerts.ntfy import NtfyNotifier, MultiNotifier

    telegram = TelegramNotifier()
    ntfy = NtfyNotifier()

    if ntfy.configured:
        # backup channel: alerts go to the ntfy app, and to Telegram too when it is set up
        return MultiNotifier([ntfy] + ([telegram] if telegram.configured else []))

    if not telegram.configured:
        raise SystemExit(
            "❌ No alert channel configured.\n"
            "   Create a .env file with TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID\n"
            "   (see .env.example), run  python main.py --ntfy-setup,  or use --dry-run."
        )

    return telegram


def telegram_of(notifier):
    """The Telegram channel inside a notifier (for /commands), or None."""

    from alerts.telegram import TelegramNotifier

    for n in getattr(notifier, "notifiers", [notifier]):
        if isinstance(n, TelegramNotifier) and n.configured:
            return n
    return None


def show_candidates(manager, coins, sent, top=5):
    """Print the best coins of this scan and why they did / didn't alert."""

    sent_ids = {(c.get("chain"), c["address"]) for c in sent}

    if manager.strategy.startswith("survivor"):
        from strategies.survivor import age_hours
        ranked = sorted(coins, key=lambda c: (not manager.qualifies(c), len(manager.blockers(c)),
                                              -c.get("survivor_score", 0)))
    else:
        ranked = coins

    for coin in ranked[:top]:

        if (coin.get("chain"), coin["address"]) in sent_ids:
            status = "🔔 ALERTED"
        else:
            blockers = manager.blockers(coin)
            safety = manager.safety.peek(coin) if manager.safety is not None else None
            if blockers:
                status = "⛔ " + ", ".join(blockers[:3]) + (" …" if len(blockers) > 3 else "")
            elif safety is not None and not safety.safe:
                status = "🛑 " + "; ".join(safety.reasons[:3])
            else:
                status = "⏸ already alerted"

        if manager.strategy.startswith("survivor"):
            age = age_hours(coin)
            stats = (f" surv:{coin.get('survivor_score', 0):>3}"
                     f" age:{'?' if age is None else f'{age / 24:.0f}d':>4}")
        else:
            stats = (f" score:{coin['final_score']:>3} conf:{coin['confidence']:>3}"
                     f" risk:{coin['risk_score']:>2}")

        print(f"   {coin['symbol'][:12]:<12} {coin['chain'][:8]:<8}{stats}  {status}")


MAX_BACKOFF = 120   # seconds; longest wait between retries after failures


def watch(scanner, notifier, interval, mode):

    from alerts.alert_manager import AlertManager
    from alerts.tracker import OutcomeTracker
    from config import STRATEGY_NOTIFY, SURVIVOR_REJECT_SUMMARY_SCANS
    from safety.checker import SafetyChecker
    from strategies.survivor import RejectionStats, RULES as SURVIVOR_RULES

    safety = SafetyChecker()
    managers = [
        AlertManager(notifier, mode=mode, safety=safety, strategy=name,
                     notify=STRATEGY_NOTIFY.get(name, False))
        for name in ("survivor", "survivor_loose", "survivor_v2", "graduation", "launch")
    ]
    tracker = OutcomeTracker(notifier)
    rejections = {name: RejectionStats() for name in SURVIVOR_RULES}

    from config import WALLET_ENABLED
    wallet_watch = None
    if WALLET_ENABLED:
        from wallets.book import WalletWatcher
        wallet_watch = WalletWatcher()
        print(wallet_watch.book.summary())
    rules = managers[-1].rules

    def describe(m):
        return f"{m.strategy}: {'📲 Telegram' if m.notify else '🔇 silent paper-tracking'}"

    summary = (
        "\n".join(describe(m) for m in managers)
        + f"\nlaunch mode={mode} (score ≥ {rules['score']}, conf ≥ {rules['confidence']}, "
          f"risk ≤ {rules['risk']}) · scan every {interval}s"
    )

    info = {"started": time.time(), "scan_no": 0, "last_scan": None, "failures": 0}

    telegram = telegram_of(notifier)
    if telegram:
        from alerts.commands import CommandBot
        from alerts.backup import send_backup
        CommandBot(telegram.token, telegram.chat_id, telegram.send, lambda: dict(info),
                   backup=lambda: send_backup(telegram.send_document)).start()
        summary += "\nType /help in Telegram for commands"
    if getattr(notifier, "notifiers", None):
        summary += "\n📲 Alerts also go to the ntfy app"

    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    phone_pin = os.getenv("PHONE_PIN", "").strip()
    if phone_pin:
        from dashboard.phone import start_in_background
        phone_url = start_in_background(phone_pin, info=info)
        if phone_url:
            from dashboard.phone import AddressWatch
            print(f"📱 Phone app: {phone_url}  (same Wi-Fi, PIN in .env)")
            summary += f"\n📱 Phone app: {phone_url}"
            AddressWatch(notifier.send).start()

    from alerts.daily import DailySummary
    daily = DailySummary(notifier.send)
    from core.trade_watch import TradeWatch
    trade_watch = TradeWatch(notifier.send)

    from dashboard.publish import AutoPublisher
    publisher = AutoPublisher()
    if publisher.enabled:
        summary += f"\nPublic page auto-update every {publisher.hours}h"

    from core.uptime import keep_awake, PauseWatch, ScanStats, fmt_duration, format_parts
    if keep_awake():
        summary += "\nPC kept awake while the bot runs"
    stats = ScanStats(interval)
    info["stats"] = stats

    def on_pause(lost, resumed):
        info["paused_total"] = info.get("paused_total", 0) + lost
        text = (f"⚠ AlphaHunter was paused for {fmt_duration(lost)} "
                f"(PC asleep, frozen or shut off) — running again now.")
        print(f"[{datetime.now():%H:%M:%S}] {text}")
        try:
            notifier.send(text)
        except Exception:
            pass

    PauseWatch(on_pause).start()

    print(f"\n👁  Live watch started\n{summary}")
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

        parts = {}
        mark = time.time()

        def lap(name):
            nonlocal mark
            now_t = time.time()
            parts[name] = parts.get(name, 0) + now_t - mark
            mark = now_t

        try:
            coins = scanner.download(show_report=False)
            lap("download")

            if failures:
                print(f"[{stamp}] ✅ Connection back after {failures} failed scan(s)")
            failures = 0
            info.update(scan_no=scan_no, last_scan=time.time(), failures=0)

            results = []

            for manager in managers:
                manager.observe(scanner.last_seen)
                sent = manager.process(coins)
                results.append((manager, sent))
                label = {"survivor": "🏛 SURVIVOR", "survivor_loose": "🏛~ SURVIVOR-LOOSE",
                         "survivor_v2": "🏛2 SURVIVOR-V2", "graduation": "🎓 GRADUATION",
                         "launch": "🚀 LAUNCH"}.get(manager.strategy, manager.strategy)
                quiet = "" if manager.notify else " (silent)"
                print(f"[{stamp}] {label}: {len(sent)} alert(s){quiet}"
                      + (": " + ", ".join(c["symbol"] for c in sent) if sent else ""))
                if manager.strategy not in ("survivor_loose", "survivor_v2", "graduation"):   # keep the console readable
                    show_candidates(manager, coins, sent, top=3)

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

            lap("strategies + rug checks")

            # every N scans: why did coins fail the survivor rules?
            for name, rej in rejections.items():
                rej.add(coins, rules=SURVIVOR_RULES[name])
                if SURVIVOR_REJECT_SUMMARY_SCANS and rej.scans >= SURVIVOR_REJECT_SUMMARY_SCANS:
                    label = "🏛 SURVIVOR" if name == "survivor" else "🏛~ SURVIVOR-LOOSE"
                    print(f"[{stamp}] " + rej.summary(label))
                    rej.reset()

            lap("strategies + rug checks")

            # wallet-following test (silent paper alerts; never breaks scanning)
            if wallet_watch is not None:
                try:
                    for coin, wallets in wallet_watch.cycle(coins):
                        check = safety(coin)
                        if not check.safe:
                            print(f"[{stamp}] 👛 {coin['symbol']}: {len(wallets)} smart wallets bought, "
                                  f"but rug check blocked it")
                            continue
                        # (each coin signals only once: the wallet book remembers it)
                        tracker.record(dict(coin, strategy="wallets", notified=False,
                                            alert_reason="NEW"),
                                       note=f"{len(wallets)} smart wallets")
                        print(f"[{stamp}] 👛 WALLETS paper alert: {coin['symbol']} "
                              f"({len(wallets)} smart wallets bought)")
                    for coin, wallets in wallet_watch.single:
                        if not safety(coin).safe:
                            continue
                        tracker.record(dict(coin, strategy="wallets_one", notified=False,
                                            alert_reason="NEW"), note="1 smart wallet")
                        print(f"[{stamp}] 👛1 one-wallet paper alert: {coin['symbol']}")
                    if scan_no % 20 == 0:
                        print(f"[{stamp}] " + wallet_watch.book.summary()
                              + (f"\n   ⚠ {wallet_watch.errors} trade downloads failed so far"
                                 if wallet_watch.errors else ""))
                except Exception as error:
                    print(f"[{stamp}] ⚠ Wallet test skipped: {error}")

            lap("wallet test")

            # your REAL open trades: ping once at +20% and once at 6h (never breaks scanning)
            try:
                for msg in trade_watch.check():
                    print(f"[{stamp}] 📲 " + msg.splitlines()[0])
            except Exception as error:
                print(f"[{stamp}] ⚠ Trade watch skipped: {error}")

            try:
                if daily.maybe_send():
                    print(f"[{stamp}] 🌙 Daily summary sent")
                    if hasattr(notifier, "send_document"):
                        from alerts.backup import send_backup
                        print(f"[{stamp}] " + send_backup(notifier.send_document))
            except Exception as error:
                print(f"[{stamp}] ⚠ Daily summary skipped: {error}")

            try:
                published = publisher.maybe_publish()
                if published:
                    ok, msg = published
                    print(f"[{stamp}] {'🌐 Public page updated: ' if ok else '⚠ Public page not updated: '}{msg}")
                    if ok:
                        notifier.send(f"🌐 Public page updated · {msg}")
            except Exception as error:
                print(f"[{stamp}] ⚠ Public page update skipped: {error}")

            lap("summary / backup / page")

            # result tracking (never let it break scanning)
            try:
                for manager, sent in results:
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
            lap("result tracking")

            stats.add(started, parts)
            if stats.is_slow(parts):
                print(f"[{stamp}] ⏱ Slow scan: {sum(parts.values()):.0f}s — {format_parts(parts)}")

        except KeyboardInterrupt:
            raise

        except Exception as error:
            failures += 1
            info["failures"] = failures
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


def check_wallets():
    """Read the trades of one live pool and show how they were understood."""

    from core.scanner import Scanner
    from wallets.book import GECKO_NETWORK, fetch_trades, parse_trades, WalletBook
    from config import WALLET_FILE

    coins = Scanner().download(show_report=False)
    coin = next((c for c in coins if c.get("chain") in GECKO_NETWORK and c.get("pair_address")), None)
    if coin is None:
        print("No suitable coin in this scan, try again in a minute.")
        return

    print(f"\nPool of {coin['symbol']} ({coin['chain']}): {coin['pair_address']}")
    try:
        payload = fetch_trades(coin["chain"], coin["pair_address"])
    except Exception as error:
        print(f"❌ GeckoTerminal trades failed: {error.__class__.__name__}: {error}")
        return

    raw = (payload or {}).get("data") or []
    trades = parse_trades(payload, coin["address"])
    buys = [t for t in trades if t["kind"] == "buy"]
    print(f"Raw trades: {len(raw)} · understood: {len(trades)} · buys: {len(buys)} · "
          f"wallets: {len({t['wallet'] for t in trades})}")
    print(f"Scanner price ${coin['price']:.10g}")
    for t in trades[:3]:
        print(f"   {t['kind']:<4} ${t['usd']:>9.0f}  price ${t['price']:.10g}  {t['wallet']}")
    if raw:
        print("\nFirst raw trade (for debugging the parser):")
        print("   " + json.dumps(raw[0], default=str)[:900])
    print()
    print(WalletBook(WALLET_FILE).summary())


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
    parser.add_argument("--dashboard", action="store_true",
                        help="open the dashboard in your browser (http://127.0.0.1:8050)")
    parser.add_argument("--port", type=int, default=8050, help=argparse.SUPPRESS)
    parser.add_argument("--no-browser", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--export-site", action="store_true",
                        help="write site/index.html: public results page to upload anywhere")
    parser.add_argument("--bought", nargs=2, metavar=("SYMBOL", "DOLLARS"),
                        help="log a REAL buy: coin and dollars spent (fees included)")
    parser.add_argument("--sold", nargs=2, metavar=("TRADE", "DOLLARS"),
                        help="log a REAL sell: trade number (or symbol) and dollars received")
    parser.add_argument("--delete-trade", metavar="TRADE",
                        help="remove a mistaken journal entry by its number")
    parser.add_argument("--research", action="store_true",
                        help="split Survivor results by coin details to find better rules")
    parser.add_argument("--trades", action="store_true",
                        help="show your real-money trades, profit and loss limit")
    parser.add_argument("--phone-setup", action="store_true",
                        help="set up the phone app (PIN + address for your home Wi-Fi)")
    parser.add_argument("--ntfy-setup", action="store_true",
                        help="set up phone alerts through the free ntfy app (Telegram backup)")
    parser.add_argument("--publish-site", action="store_true",
                        help="export the public page and upload it to Netlify now")
    parser.add_argument("--check-coin", metavar="ADDRESS",
                        help="safety report for any coin address (same as /check in Telegram)")
    parser.add_argument("--check-wallets", action="store_true",
                        help="test the wallet-following data source on one live pool")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    print("=" * 50)
    print(f"🚀 {APP_NAME} v{VERSION}")
    print("=" * 50)

    if args.dashboard:
        from dashboard.server import run
        run(port=args.port, open_browser=not args.no_browser)
        return

    if args.check_wallets:
        check_wallets()
        return

    if args.export_site:
        from dashboard.export import export
        path, payload = export()
        print(f"\n✅ Public page written: {os.path.abspath(path)}")
        print(f"   {payload['totals']['alerts']} signals included. Upload the 'site' folder to")
        print("   app.netlify.com/drop (free) — or open the file to preview it.")
        return

    if args.bought or args.sold or args.trades or args.delete_trade:
        from core.journal import Journal
        journal = Journal()
        if args.bought:
            print("\n" + journal.buy(*args.bought)[1])
        if args.sold:
            print("\n" + journal.sell(*args.sold)[1])
        if args.delete_trade:
            print("\n" + journal.delete(args.delete_trade)[1])
        print("\n" + journal.report())
        return

    if args.research:
        from core.research import report
        print("\n" + report())
        return

    if args.phone_setup:
        from dashboard.phone import setup as phone_setup
        print("\n" + phone_setup())
        return

    if args.ntfy_setup:
        from alerts.ntfy import setup
        print("\n" + setup())
        return

    if args.publish_site:
        from dashboard.publish import publish
        ok, msg = publish()
        print(f"\n{'✅ Public page updated: ' if ok else '❌ '}{msg}")
        return

    if args.check_coin:
        import re as _re
        from alerts.coincheck import check_coin, format_report
        text = format_report(check_coin(args.check_coin))
        print("\n" + _re.sub(r"<[^>]+>", "", text).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&"))
        return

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
        from core import single_instance
        if not single_instance.acquire():
            print("\n⛔ AlphaHunter is ALREADY RUNNING in another window.")
            print("   Two bots overwrite each other's results. Close this window")
            print("   (or close ALL bot windows and start just one).")
            raise SystemExit(3)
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
