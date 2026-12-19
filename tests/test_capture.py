import unittest
from unittest.mock import patch

import numpy as np
from mss.screenshot import ScreenShot

from pawclick import find_img_on_window, pixel, screenshot


class CaptureTests(unittest.TestCase):
    def test_pixel_and_region_have_same_rgb_order(self):
        shot = ScreenShot.from_size(bytearray([30, 20, 10, 255]), 1, 1)
        with patch("pawclick.capture._capture") as factory:
            capture = factory.return_value.__enter__.return_value
            capture.grab.return_value = shot
            self.assertEqual(pixel(-5, 10), (10, 20, 30))
            self.assertEqual(screenshot((-5, 10, 1, 1))[0, 0].tolist(), [10, 20, 30])
            capture.grab.assert_called_with({"top": 10, "left": -5, "width": 1, "height": 1})

    def test_invalid_window_never_falls_back_to_full_screen(self):
        with patch("pawclick.window.foreground_region", return_value=None), patch("pawclick.images.screenshot") as grab:
            self.assertEqual(find_img_on_window(np.zeros((1, 1, 3))), [])
            grab.assert_not_called()

    def test_window_results_use_desktop_coordinates(self):
        frame = np.array([[[0, 0, 0], [10, 20, 30]]], dtype=np.uint8)
        with patch("pawclick.window.foreground_region", return_value=(-5, 10, 2, 1)), patch("pawclick.images.screenshot", return_value=frame):
            self.assertEqual(find_img_on_window(frame[:, 1:]), [[-4, 10]])
