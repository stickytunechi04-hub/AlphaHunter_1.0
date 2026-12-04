"""
Only one live watch at a time.

Two bots running at once (e.g. the auto-start window plus one started by hand)
both rewrite alert_history.json / alert_state.json and overwrite each other's
results — and an old-version bot keeps running old code.

Uses an OS file lock, which is released automatically when the process ends
(even on a crash or power cut), so there is never a stale lock to delete.
"""

import os

LOCK_FILE = "alphahunter.lock"

_handle = None     # keep the file open for the life of the process


def acquire(path=LOCK_FILE):
    """True if we got the lock, False if another bot already holds it."""

    global _handle

    handle = open(path, "a+")

    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return False

    _handle = handle

    return True


def release():

    global _handle

    if _handle is not None:
        _handle.close()
        _handle = None
