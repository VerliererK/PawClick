"""Public helpers. Load desktop and image libraries only on first use."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


def _capture(with_cursor=False):
    import mss

    # mss 10.2 introduced MSS and deprecated the original factory.
    factory = mss.MSS if hasattr(mss, "MSS") else mss.mss
    return factory(with_cursor=True) if with_cursor else factory()


def pixel(x, y) -> tuple:
    """
    Get pixel color at specified coordinates
    Returns:
        tuple: RGB color (r, g, b)
    """
    with _capture() as sct:
        im = sct.grab({'top': y, 'left': x, 'width': 1, 'height': 1})
        return im.pixel(0, 0)


def screenshot(region=None, monitor=1, with_cursor=False) -> "np.ndarray":
    """
    Capture screen using mss library
    Args:
        region (tuple, optional): Screenshot region (x, y, width, height)
        monitor (int, optional): Monitor index (0=all, 1=primary, 2+=others)
    Returns:
        numpy array: Screenshot image in RGB format
    """
    import numpy as np

    with _capture(with_cursor) as sct:
        if region is None:
            mon = sct.monitors[monitor]
        else:
            mon = {'top': region[1], 'left': region[0], 'width': region[2], 'height': region[3]}
        im = sct.grab(mon)
    img = np.asarray(im, dtype=np.uint8)
    return np.flip(img[:, :, :3], 2)


def load_img(img_file) -> "np.ndarray":
    import numpy as np
    from PIL import Image

    with Image.open(img_file) as img:
        return np.asarray(img.convert("RGB"))
