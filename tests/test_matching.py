import unittest

import numpy as np

from pawclick import find_img


def reference(frame, tile, threshold):
    h, w = tile.shape[:2]
    matches = []
    for y in range(frame.shape[0] - h + 1):
        for x in range(frame.shape[1] - w + 1):
            diff = frame[y:y + h, x:x + w].astype(float) - tile
            error = np.abs(diff).mean()
            if (error == 0 and threshold == 0) or error < threshold:
                matches.append([x, y])
    return matches


class MatchingTests(unittest.TestCase):
    def test_approximate_checks_whole_template(self):
        tile = np.zeros((4, 4, 3), np.uint8)
        for y in range(4):
            frame = tile.copy()
            frame[y, 0] = 8
            self.assertEqual(find_img(frame, tile, threshold=1), [[0, 0]])
            self.assertEqual(find_img(frame, tile, threshold=0.5), [])
            self.assertEqual(find_img(tile, frame, threshold=1), [[0, 0]])

    def test_overlaps_and_order(self):
        frame = np.full((3, 4, 3), 255, np.uint8)
        tile = frame[:2, :3]
        self.assertEqual(find_img(frame, tile, find_all=True),
                         [[0, 0], [1, 0], [0, 1], [1, 1]])
        self.assertEqual(find_img(tile, frame), [])
        with self.assertRaises(ValueError):
            find_img(frame, tile[:0])

    def test_dense_background_and_band_boundary(self):
        frame = np.zeros((520, 512, 3), np.uint8)
        tile = np.zeros((4, 4, 3), np.uint8)
        tile[1, 2] = [20, 110, 255]
        frame[514:518, 8:12] = tile
        frame[-4:, -4:] = tile
        for threshold in (0, 1):
            self.assertEqual(find_img(frame, tile, threshold, True), [[8, 514], [508, 516]])

    def test_randomized_against_exhaustive_search(self):
        rng = np.random.RandomState(137)
        for i in range(100):
            colors = (1, 3, 256)[i % 3]
            frame = rng.randint(colors, size=(12, 15, 4), dtype=np.uint8)[:, :, 2::-1]
            h, w = rng.randint(1, 6, size=2)
            tile = frame[-h:, -w:].copy()
            if i % 2:
                tile[0, 0] = 255
            threshold = (0, 0, 0.6, 2, 80)[i % 5]
            expected = reference(frame, tile, threshold)
            self.assertEqual(find_img(frame, tile, threshold, True), expected)
            self.assertEqual(find_img(frame, tile, threshold), expected[:1])
