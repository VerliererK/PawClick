import unittest
from unittest.mock import patch

import numpy as np
from mss.screenshot import ScreenShot
from PIL import Image

from pawclick import find_img_on_window, pixel, screenshot


class CaptureTests(unittest.TestCase):
    def test_hwnd_capture_and_client_relative_crop(self):
        rgb = np.arange(18, dtype=np.uint8).reshape(2, 3, 3)
        with patch("pawclick.window.grab_client", return_value=(Image.fromarray(rgb), (-50, 10))) as grab:
            np.testing.assert_array_equal(screenshot(hwnd=42), rgb)
            np.testing.assert_array_equal(screenshot((1, 0, 2, 1), hwnd=42), rgb[:1, 1:])
            grab.assert_called_with(42)
            with self.assertRaises(ValueError):
                screenshot((2, 0, 2, 1), hwnd=42)

    def test_hwnd_rejects_desktop_options(self):
        with self.assertRaises(ValueError):
            screenshot(hwnd=42, with_cursor=True)
        with self.assertRaises(ValueError):
            screenshot(hwnd=42, monitor=0)

    def test_hwnd_matches_use_client_origin_on_desktop(self):
        rgb = np.array([[[1, 2, 3], [0, 0, 0], [1, 2, 3]]], dtype=np.uint8)
        with patch("pawclick.window.grab_client", return_value=(Image.fromarray(rgb), (-5, 10))) as grab:
            hits = find_img_on_window(rgb[:, :1] + 1, threshold=2, find_all=True, hwnd=42)
            self.assertEqual(hits, [[-5, 10], [-3, 10]])
            grab.assert_called_once_with(42)

    def test_unavailable_hwnd_never_uses_desktop(self):
        with patch("pawclick.window.grab_client", side_effect=OSError), patch("pawclick.capture._capture") as mss:
            with self.assertRaises(OSError):
                screenshot(hwnd=0)
            self.assertEqual(find_img_on_window(np.zeros((1, 1, 3)), hwnd=42), [])
            mss.assert_not_called()

    def test_pixel_and_region_have_same_rgb_order(self):
        shot = ScreenShot.from_size(bytearray([30, 20, 10, 255]), 1, 1)
        with patch("pawclick.capture._capture") as factory:
            capture = factory.return_value
            capture.grab.return_value = shot
            self.assertEqual(pixel(-5, 10), (10, 20, 30))
            self.assertEqual(screenshot((-5, 10, 1, 1))[0, 0].tolist(), [10, 20, 30])
            capture.grab.assert_called_with({"top": 10, "left": -5, "width": 1, "height": 1})

    def test_invalid_window_never_falls_back_to_full_screen(self):
        with patch("pawclick.window.foreground_hwnd", return_value=None), patch("pawclick.window.grab_client") as grab:
            self.assertEqual(find_img_on_window(np.zeros((1, 1, 3))), [])
            grab.assert_not_called()

    def test_zero_hwnd_does_not_select_foreground(self):
        with patch("pawclick.window.foreground_hwnd") as foreground:
            self.assertEqual(find_img_on_window(np.zeros((1, 1, 3)), hwnd=0), [])
            foreground.assert_not_called()

    def test_window_results_use_desktop_coordinates(self):
        frame = np.array([[[0, 0, 0], [10, 20, 30]]], dtype=np.uint8)
        with patch("pawclick.window.foreground_hwnd", return_value=42), \
                patch("pawclick.window.grab_client", return_value=(Image.fromarray(frame), (-5, 10))) as grab:
            self.assertEqual(find_img_on_window(frame[:, 1:]), [[-4, 10]])
            grab.assert_called_once_with(42)

    def test_click_img_only_clicks_on_match_and_uses_center(self):
        from pawclick import click_img

        tile = np.ones((2, 4, 3), dtype=np.uint8)
        with patch("pawclick.images.screenshot", side_effect=[tile, tile * 0]), \
                patch("pawclick.images.move") as move, patch("pawclick.images.click") as click:
            region = (-8, 20, 4, 2)
            self.assertTrue(click_img(tile, region=region))
            self.assertFalse(click_img(tile, region=region))
            move.assert_called_once_with(-6, 21)
            click.assert_called_once_with("left")
