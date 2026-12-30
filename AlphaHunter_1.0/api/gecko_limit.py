"""
One shared speed limit for every GeckoTerminal call (discovery lists and the
wallet test), because the free API answers 429 when we go too fast.

    if limiter.take(): ...call...      # False = budget used up, skip this round
    limiter.cooldown()                 # after a 429: pause all calls for a minute
"""

import time

from config import GECKO_CALLS_PER_MIN, GECKO_COOLDOWN_SECONDS


class Limiter:

    def __init__(self, per_minute=GECKO_CALLS_PER_MIN, cooldown_seconds=GECKO_COOLDOWN_SECONDS):
        self.per_minute = per_minute
        self.cooldown_seconds = cooldown_seconds
        self.calls = []
        self.paused_until = 0.0

    def available(self, now=None):
        now = time.time() if now is None else now
        if now < self.paused_until:
            return 0
        self.calls = [t for t in self.calls if now - t < 60]
        return max(0, self.per_minute - len(self.calls))

    def take(self, now=None):
        now = time.time() if now is None else now
        if self.available(now) <= 0:
            return False
        self.calls.append(now)
        return True

    def cooldown(self, now=None):
        now = time.time() if now is None else now
        self.paused_until = max(self.paused_until, now + self.cooldown_seconds)


limiter = Limiter()


def is_rate_limited(error):
    response = getattr(error, "response", None)
    return getattr(response, "status_code", None) == 429
