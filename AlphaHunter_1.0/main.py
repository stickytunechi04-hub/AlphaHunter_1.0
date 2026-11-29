"""
=========================================
AlphaHunter v1.0.0
=========================================

Usage:
    python main.py                       # live scan (DexScreener)
    python main.py --offline FILE.json   # scan saved pairs (no network)
    python main.py -v                    # also print first enriched coin
"""

import argparse
import json

from config import APP_NAME, VERSION
from core.scanner import Scanner


def main():

    parser = argparse.ArgumentParser(description=f"{APP_NAME} scanner")
    parser.add_argument("--offline", metavar="FILE",
                        help="JSON file with DexScreener pairs (list or {'pairs': [...]})")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    print("=" * 50)
    print(f"🚀 {APP_NAME} v{VERSION}")
    print("=" * 50)

    scanner = Scanner(verbose=args.verbose)

    if args.offline:

        with open(args.offline) as f:
            data = json.load(f)

        pairs = data.get("pairs", []) if isinstance(data, dict) else data

        print(f"\nLoaded {len(pairs)} pairs from {args.offline}")

        scanner.report(scanner.analyze(pairs))

    else:
        scanner.download()


if __name__ == "__main__":
    main()
