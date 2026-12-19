"""RGB screen capture with one reusable MSS session per cursor mode."""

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


def screenshot(region=None, monitor=1, with_cursor=False):
    """Capture (x, y, width, height) or a monitor as an RGB uint8 array."""
    import numpy as np

    checkpoint()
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
