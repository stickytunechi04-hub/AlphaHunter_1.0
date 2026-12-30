"""
=========================================
AlphaHunter Safety Checker
=========================================

Routes each coin to the right rug checker:
  solana        -> RugCheck
  EVM chains    -> GoPlus
  anything else -> unsupported (warn or block, see config)

Results are cached so a coin isn't re-checked every scan.
API errors are cached briefly and retried.
"""

import json
import os
import time

from config import (
    SAFETY_ENABLED,
    SAFETY_ON_ERROR,
    SAFETY_UNSUPPORTED,
    SAFETY_CACHE_MINUTES,
    SAFETY_STICKY_BLOCKS,
    SAFETY_BLOCKED_FILE,
)
from safety import goplus, rugcheck


class SafetyResult:

    def __init__(self, safe, reasons=None, note="", status="checked"):

        self.safe = safe
        self.reasons = reasons or []
        self.note = note
        self.status = status      # checked / unsupported / error / disabled

    def __repr__(self):

        return f"SafetyResult({self.status}, safe={self.safe}, {self.reasons or self.note})"


def check_raw(chain, address):
    """Fetch + evaluate. Raises on network/API errors. -> (SafetyResult, raw)"""

    if chain == "solana":
        raw = rugcheck.fetch(address)
        safe, reasons, note = rugcheck.evaluate(raw)
        return SafetyResult(safe, reasons, note), raw

    if goplus.supports(chain):
        raw = goplus.fetch(chain, address)
        safe, reasons, note = goplus.evaluate(raw)
        return SafetyResult(safe, reasons, note), raw

    unsupported_note = f"⚠ No rug check available for {chain} — extra caution"

    if SAFETY_UNSUPPORTED == "block":
        return SafetyResult(False, [f"no rug check for {chain}"], status="unsupported"), None

    return SafetyResult(True, [], unsupported_note, status="unsupported"), None


class SafetyChecker:

    def __init__(self, enabled=SAFETY_ENABLED, check=None, blocked_file=SAFETY_BLOCKED_FILE,
                 sticky=SAFETY_STICKY_BLOCKS):

        self.enabled = enabled
        self.check = check or (lambda chain, address: check_raw(chain, address)[0])
        self.cache = {}          # key -> (expires_at, SafetyResult)
        self.sticky = sticky
        self.blocked_file = blocked_file
        self.blocked = self._load()   # key -> {"symbol", "reasons", "time"}

    def _load(self):

        if self.blocked_file and os.path.exists(self.blocked_file):
            try:
                with open(self.blocked_file, encoding="utf-8") as f:
                    data = json.load(f)
                return data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                pass

        return {}

    def _save(self):

        if not self.blocked_file:
            return

        tmp = self.blocked_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.blocked, f, indent=1, ensure_ascii=False)
        os.replace(tmp, self.blocked_file)

    def __call__(self, coin, now=None):

        if not self.enabled:
            return SafetyResult(True, status="disabled")

        now = time.time() if now is None else now
        key = f"{coin.get('chain', '')}:{coin['address']}"

        if self.sticky and key in self.blocked:
            return self._sticky_result(key)

        cached = self.cache.get(key)
        if cached and cached[0] > now:
            return cached[1]

        try:
            result = self.check(coin.get("chain", ""), coin["address"])
            ttl = SAFETY_CACHE_MINUTES * 60

        except Exception as error:
            name = error.__class__.__name__
            if SAFETY_ON_ERROR == "allow":
                result = SafetyResult(True, [], f"⚠ Rug check unavailable ({name})", status="error")
            else:
                result = SafetyResult(False, [f"rug check unavailable ({name}), retrying"], status="error")
            ttl = 60

        self.cache[key] = (now + ttl, result)

        if self.sticky and not result.safe and result.status != "error":
            self.blocked[key] = {"symbol": coin.get("symbol", ""), "reasons": result.reasons[:3],
                                 "time": now}
            try:
                self._save()
            except OSError:
                pass

        return result

    def _sticky_result(self, key):
        """Same object every time, so the console prints the verdict only once."""

        cached = self.cache.get(key)
        if cached and cached[0] == float("inf"):
            return cached[1]

        reasons = self.blocked[key].get("reasons") or ["failed the rug check earlier"]
        result = SafetyResult(False, list(reasons), "blocked earlier (stays blocked)", status="blocked")
        self.cache[key] = (float("inf"), result)

        return result

    def peek(self, coin):
        """Cached result without calling the API (for display)."""

        key = f"{coin.get('chain', '')}:{coin['address']}"
        if self.sticky and key in self.blocked:
            return self._sticky_result(key)

        cached = self.cache.get(key)

        return cached[1] if cached else None
