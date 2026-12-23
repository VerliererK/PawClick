"""RGB desktop capture via MSS and Windows client capture via Pillow."""

import atexit
from functools import cache

from .runtime import checkpoint


@cache
def _capture(with_cursor):
    from mss import MSS

    session = MSS(with_cursor=True) if with_cursor else MSS()
    atexit.register(session.close)
    return session


def pixel(x, y):
    """Return the RGB tuple at desktop coordinates (x, y)."""
    checkpoint()
    shot = _capture(False).grab({"top": y, "left": x, "width": 1, "height": 1})
    return shot.pixel(0, 0)


def screenshot(region=None, monitor=1, with_cursor=False, *, hwnd=None):
    """Return RGB uint8 pixels. With hwnd, region is client-relative."""
    import numpy as np

    checkpoint()
    if hwnd is not None:
        from .window import grab_client

        if with_cursor or monitor != 1:
            raise ValueError("Cursor capture and monitor selection require desktop capture")
        frame, _ = grab_client(hwnd)
        if region is not None:
            x, y, width, height = region
            if (min(x, y) < 0 or min(width, height) <= 0
                    or x + width > frame.width or y + height > frame.height):
                raise ValueError("Region must be inside the window client area")
            frame = frame.crop((x, y, x + width, y + height))
        return np.asarray(frame)

    session = _capture(bool(with_cursor))
    if region is None:
        bounds = session.monitors[monitor]
    else:
        x, y, width, height = region
        bounds = {"top": y, "left": x, "width": width, "height": height}
    return np.asarray(session.grab(bounds), dtype=np.uint8)[:, :, 2::-1]


def load_img(img_file):
    import numpy as np
    from PIL import Image

    with Image.open(img_file) as img:
        return np.asarray(img.convert("RGB"))
