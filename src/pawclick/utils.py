"""Public helpers. Load desktop and image libraries only on first use."""

from typing import TYPE_CHECKING

from .capture import load_img, pixel, screenshot

if TYPE_CHECKING:
    import numpy as np


def find_img(large_image: "np.ndarray", small_image: "np.ndarray", threshold=0, find_all=False) -> list:
    """Return [x, y] matches in row-major order, including overlaps.

    Zero requires equality. Positive thresholds require mean absolute error
    across all RGB values strictly below the given threshold.
    """
    from .matching import match

    return match(large_image, small_image, threshold, find_all)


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
    if not active_window or active_window.isMinimized:
        return []
    region = (active_window.left, active_window.top, active_window.width, active_window.height)
    if region[2] <= 0 or region[3] <= 0:
        return []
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
