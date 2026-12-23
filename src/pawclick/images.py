"""Desktop image search, waiting and click actions."""

import os
import time

from .capture import load_img, pixel, screenshot
from .input import click, move
from .runtime import checkpoint, sleep


def _image(value):
    return load_img(value) if isinstance(value, (str, os.PathLike)) else value


def find_img(large_image, small_image, threshold=0, find_all=False):
    """Match in scan order. Positive thresholds are exclusive RGB MAE limits."""
    from .matching import match

    return match(_image(large_image), _image(small_image), threshold, find_all)


def find_img_on_screen(image, region=None, threshold=0, find_all=False):
    """Return desktop coordinates, including the monitor or region offset."""
    from .capture import _capture

    if region is None:
        monitor = _capture(False).monitors[1]
        region = (monitor["left"], monitor["top"], monitor["width"], monitor["height"])
    hits = find_img(screenshot(region), image, threshold, find_all)
    return [[x + region[0], y + region[1]] for x, y in hits]


def find_img_on_window(image, threshold=0, find_all=False, *, hwnd=None):
    """Return desktop hits for the foreground window or a specific HWND."""
    from .window import foreground_region, grab_client

    if hwnd is not None:
        import numpy as np

        checkpoint()
        try:
            frame, (left, top) = grab_client(hwnd)
        except OSError:
            return []
        hits = find_img(np.asarray(frame), image, threshold, find_all)
        return [[left + x, top + y] for x, y in hits]

    region = foreground_region()
    return [] if region is None else find_img_on_screen(image, region, threshold, find_all)


def _wait(check, timeout, interval):
    if interval <= 0 or (timeout is not None and timeout < 0):
        raise ValueError("Use a positive interval and non-negative timeout")
    deadline = None if timeout is None else time.monotonic() + timeout
    while True:
        checkpoint()
        result = check()
        if result:
            return result
        remaining = interval if deadline is None else deadline - time.monotonic()
        if remaining <= 0:
            return None
        sleep(min(interval, remaining))


def wait_img(image, timeout=None, *, region=None, threshold=0, interval=0.1):
    """Return the first match's top-left (x, y), or None on timeout."""
    tile = _image(image)

    def locate():
        hits = find_img_on_screen(tile, region, threshold)
        return tuple(hits[0]) if hits else None

    return _wait(locate, timeout, interval)


def wait_img_disappear(image, timeout=None, *, region=None, threshold=0, interval=0.1):
    tile = _image(image)
    return bool(_wait(lambda: not find_img_on_screen(tile, region, threshold), timeout, interval))


def wait_pixel(x, y, color, timeout=None, *, interval=0.1):
    rgb = tuple(color)
    return bool(_wait(lambda: pixel(x, y) == rgb, timeout, interval))


def click_img(image, timeout=0, *, region=None, threshold=0, button="left"):
    """Click the center of the first match. By default check just once."""
    tile = _image(image)
    hit = wait_img(tile, timeout, region=region, threshold=threshold)
    if hit is None:
        return False
    h, w = tile.shape[:2]
    move(hit[0] + w // 2, hit[1] + h // 2)
    click(button)
    return True
