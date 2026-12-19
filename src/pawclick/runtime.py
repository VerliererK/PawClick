"""Cooperative controls shared by the script thread and PawClick helpers."""

import time

_running = None
_status = None


def attach(running, status):
    global _running, _status
    _running, _status = running, status


def checkpoint():
    """Wait here if Pause was requested. Safe to call outside a worker."""
    if _running is not None and not _running.is_set():
        _status.put(("paused", None))
        _running.wait()


def sleep(seconds):
    """Sleep for active script time, excluding time spent paused."""
    if seconds < 0:
        raise ValueError("Sleep duration cannot be negative")
    if _running is None:
        time.sleep(seconds)
        return
    checkpoint()
    while seconds > 0:
        start = time.monotonic()
        time.sleep(min(seconds, 0.025))
        seconds -= time.monotonic() - start
        checkpoint()
