"""Cooperative controls shared by the script thread and PawClick helpers."""

import time
from math import isfinite

_running = None
_status = None
held_input = None


def attach(running, status, held):
    global _running, _status, held_input
    held_input = held
    _running, _status = running, status


def pause_requested():
    return _running is not None and not _running.is_set()


def checkpoint():
    """Wait here if Pause was requested. Safe to call outside a worker."""
    if pause_requested():
        _status.put(("paused", None))
        _running.wait()


def sleep(seconds):
    """Sleep for active script time, excluding time spent paused."""
    if not isfinite(seconds) or seconds < 0:
        raise ValueError("Sleep duration must be finite and non-negative")
    if _running is None:
        time.sleep(seconds)
        return
    checkpoint()
    while seconds > 0:
        start = time.monotonic()
        time.sleep(min(seconds, 0.025))
        seconds -= time.monotonic() - start
        checkpoint()
