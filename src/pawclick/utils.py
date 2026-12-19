"""Public helpers. Load desktop and image libraries only on first use."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


def pixel(x, y) -> tuple:
    """
    Get pixel color at specified coordinates
    Returns:
        tuple: RGB color (r, g, b)
    """
    from mss import mss

    with mss() as sct:
        im = sct.grab({'top': y, 'left': x, 'width': 1, 'height': 1})
        bgra = im.pixel(0, 0)
        return (bgra[2], bgra[1], bgra[0])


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
    from mss import mss

    with mss(with_cursor=with_cursor) as sct:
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

    img = Image.open(img_file).convert('RGB')
    return np.asarray(img)


def find_img(large_image: "np.ndarray", small_image: "np.ndarray", threshold=0, find_all=False) -> list:
    """
    Find small image in a larger image using numpy
    Args:
        large_image (numpy array): Large image to search in
        small_image (numpy array): Template image to find
        threshold (int, optional): Threshold for image matching
        find_all (bool, optional): Whether to return all matches or just the first one
    Returns:
        list: List of coordinates where template is found
    """
    import numpy as np

    small_height, small_width = small_image.shape[:2]
    large_height, large_width = large_image.shape[:2]
    if small_height > large_height or small_width > large_width:
        return []

    max_y = large_height - small_height + 1
    max_x = large_width - small_width + 1
    p0 = small_image[0, 0]

    # Sparse first-pixel filter: match one channel then refine.
    # Avoids np.all over the full search grid (main bottleneck of the old path).
    step = 16
    sample = large_image[:max_y:step, :max_x:step]
    ch_counts = [(sample[:, :, c] == p0[c]).sum() for c in range(3)]
    c0 = int(np.argmin(ch_counts))
    c1, c2 = (0, 1, 2)[:c0] + (0, 1, 2)[c0 + 1:]

    ys, xs = np.nonzero(large_image[:max_y, :max_x, c0] == p0[c0])
    if ys.size:
        ok = (large_image[ys, xs, c1] == p0[c1]) & (large_image[ys, xs, c2] == p0[c2])
        ys, xs = ys[ok], xs[ok]

    locations = []
    if threshold == 0:
        for y, x in zip(ys, xs):
            y = int(y)
            x = int(x)
            if small_height > 1 and not (
                large_image[y + 1, x, 0] == small_image[1, 0, 0]
                and large_image[y + 1, x, 1] == small_image[1, 0, 1]
                and large_image[y + 1, x, 2] == small_image[1, 0, 2]
            ):
                continue
            if (large_image[y:y + small_height, x:x + small_width] == small_image).all():
                locations.append([x, y])
                if not find_all:
                    break
    else:
        small16 = small_image.astype(np.int16, copy=False)
        for y, x in zip(ys, xs):
            y = int(y)
            x = int(x)
            if small_height > 1:
                d = np.abs(large_image[y + 1, x].astype(np.int16) - small16[1, 0])
                if np.mean(d) >= threshold:
                    continue
            diff = np.abs(
                large_image[y:y + small_height, x:x + small_width].astype(np.int16) - small16
            )
            if np.mean(diff) < threshold:
                locations.append([x, y])
                if not find_all:
                    break
    return locations


def find_img_on_screen(image: "np.ndarray", region: tuple = None, threshold=0, find_all: bool = False) -> list:
    """
    Find image on screen
    Args:
        image (numpy array): Template image to find
        region (tuple, optional): Search region (x, y, width, height)
        threshold (int, optional): Threshold for image matching
        find_all (bool, optional): Whether to return all matches or just the first one
    Returns:
        list: List of coordinates where template is found
    """
    pos = find_img(screenshot(region), image, threshold=threshold, find_all=find_all)
    if region:
        for p in pos:
            p[0] += region[0]
            p[1] += region[1]
    return pos


def find_img_on_window(image: "np.ndarray", threshold=0, find_all: bool = False) -> list:
    """
    Find image on active window
    Args:
        image (numpy array): Template image to find
        threshold (int, optional): Threshold for image matching
        find_all (bool, optional): Whether to return all matches or just the first one
    Returns:
        list: List of coordinates where template is found
    """
    import pygetwindow as gw

    active_window = gw.getActiveWindow()
    region = (active_window.left, active_window.top, active_window.width, active_window.height) if active_window else None
    return find_img_on_screen(image, region=region, threshold=threshold, find_all=find_all)


def keypress(key: str):
    import keyboard

    keyboard.press_and_release(key)


def write(text: str):
    import keyboard

    keyboard.write(text)


def click(button: str = 'left'):
    import mouse

    mouse.click(button)


def move(x: int, y: int, absolute=True):
    import mouse

    mouse.move(x, y, absolute=absolute)


def position():
    import mouse

    return mouse.get_position()
