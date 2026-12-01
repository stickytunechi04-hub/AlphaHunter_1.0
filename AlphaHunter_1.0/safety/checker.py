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

import time

from config import (
    SAFETY_ENABLED,
    SAFETY_ON_ERROR,
    SAFETY_UNSUPPORTED,
    SAFETY_CACHE_MINUTES,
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

    def __init__(self, enabled=SAFETY_ENABLED, check=None):

        self.enabled = enabled
        self.check = check or (lambda chain, address: check_raw(chain, address)[0])
        self.cache = {}          # key -> (expires_at, SafetyResult)

    def __call__(self, coin, now=None):

        if not self.enabled:
            return SafetyResult(True, status="disabled")

        now = time.time() if now is None else now
        key = f"{coin.get('chain', '')}:{coin['address']}"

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

        return result

    def peek(self, coin):
        """Cached result without calling the API (for display)."""

        cached = self.cache.get(f"{coin.get('chain', '')}:{coin['address']}")

        return cached[1] if cached else None
