"""
Keep the bot awake and honest about its own uptime.

keep_awake()   asks Windows not to sleep while the bot runs (no-op elsewhere).
               Closing a laptop lid or a Windows Update restart can still stop it.
PauseWatch     a tiny background clock: if 10 seconds suddenly took minutes, the
               PC was asleep / frozen. Reports how long, so nothing is silently lost.
ScanStats      scans per hour, average scan time, and which part of a scan is slow.
"""

import sys
import threading
import time

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def keep_awake():
    """Returns True if Windows accepted the request."""

    if not sys.platform.startswith("win"):
        return False
    try:
        import ctypes
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED))
    except Exception:
        return False


def fmt_duration(seconds):
    m = int(seconds // 60)
    return f"{m // 60}h {m % 60}m" if m >= 60 else f"{m} min"


class PauseWatch:

    def __init__(self, on_pause, tick=10, threshold=120, clock=time.time, sleep=time.sleep):
        self.on_pause = on_pause          # callable(seconds_lost, resumed_at)
        self.tick = tick
        self.threshold = threshold
        self.clock = clock
        self.sleep = sleep
        self.total = 0.0
        self.count = 0

    def check(self, before, after):
        """One tick: returns seconds lost (0 if none)."""

        lost = after - before - self.tick
        if lost < self.threshold:
            return 0
        self.total += lost
        self.count += 1
        try:
            self.on_pause(lost, after)
        except Exception:
            pass
        return lost

    def run_forever(self):
        while True:
            before = self.clock()
            self.sleep(self.tick)
            self.check(before, self.clock())

    def start(self):
        thread = threading.Thread(target=self.run_forever, name="pause-watch", daemon=True)
        thread.start()
        return thread


class ScanStats:

    def __init__(self, interval):
        self.interval = interval
        self.history = []                 # (start, seconds, {part: seconds})

    def add(self, start, parts):
        self.history.append((start, sum(parts.values()), dict(parts)))
        cutoff = start - 3600
        self.history = [h for h in self.history if h[0] >= cutoff]

    def summary(self, now=None):
        now = time.time() if now is None else now
        recent = [h for h in self.history if now - h[0] < 3600]
        if not recent:
            return None
        avg = sum(h[1] for h in recent) / len(recent)
        parts = {}
        for _, _, p in recent:
            for k, v in p.items():
                parts[k] = parts.get(k, 0) + v
        slowest = max(parts, key=parts.get) if parts else None
        return {"per_hour": len(recent), "expected": int(3600 // max(self.interval, avg, 1)),
                "normal": int(3600 // self.interval), "avg": avg, "slowest": slowest,
                "slowest_avg": parts[slowest] / len(recent) if slowest else 0}

    def is_slow(self, parts):
        return sum(parts.values()) > max(60, 2 * self.interval)


def format_parts(parts):
    return " · ".join(f"{k} {v:.0f}s" for k, v in sorted(parts.items(), key=lambda kv: -kv[1]))
