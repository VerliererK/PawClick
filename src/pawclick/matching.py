"""NumPy template matching without desktop or input dependencies."""

import numpy as np

from .runtime import checkpoint


def _exact_candidates(frame, tile, rows, cols):
    # The upper-left pixel is often the background of a UI control. Estimate
    # channel frequencies on a sparse grid and start with a rarer pixel.
    if frame.dtype == tile.dtype == np.uint8:
        sample = frame[::17, ::19]
        counts = np.array([
            np.bincount(sample[:, :, c].ravel(), minlength=256) for c in range(3)
        ])
        costs = counts[np.arange(3), tile]
        y, x, channel = np.unravel_index(costs.argmin(), tile.shape)
    else:
        y = x = channel = 0

    mask = frame[y:y + rows, x:x + cols, channel] == tile[y, x, channel]
    if np.count_nonzero(mask) > max(128, mask.size // 100):
        # Filter dense matches before allocating a pair of indices per candidate.
        contrast = np.abs(tile.astype(np.float64) - tile[y, x])
        dy, dx, c = np.unravel_index(contrast.argmax(), tile.shape)
        mask &= frame[dy:dy + rows, dx:dx + cols, c] == tile[dy, dx, c]
    ys, xs = np.nonzero(mask)
    if ys.size:
        ok = (frame[ys + y, xs + x] == tile[y, x]).all(axis=1)
        ys, xs = ys[ok], xs[ok]
    return ys, xs


def _approx_candidates(frame, tile, rows, cols, threshold):
    # |sum(a - b)| <= sum(|a - b|) for each channel. A summed-area
    # table gives a safe lower bound on MAE without testing individual pixels.
    h, w = tile.shape[:2]
    bound = np.zeros((rows, cols), dtype=np.int64)
    for c in range(3):
        integral = np.zeros((frame.shape[0] + 1, frame.shape[1] + 1), dtype=np.int64)
        np.cumsum(frame[:, :, c], axis=1, dtype=np.int64, out=integral[1:, 1:])
        np.cumsum(integral, axis=0, out=integral)
        sums = integral[h:, w:] - integral[:-h, w:]
        sums -= integral[h:, :-w]
        sums += integral[:-h, :-w]
        sums -= tile[:, :, c].sum(dtype=np.int64)
        bound += np.abs(sums)
    return np.nonzero(bound / tile.size < threshold)


def match(frame, tile, threshold, find_all):
    for image in (frame, tile):
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("Expected RGB arrays with shape (height, width, 3)")
    h, w = tile.shape[:2]
    if not h or not w:
        raise ValueError("Template must not be empty")
    rows, cols = frame.shape[0] - h + 1, frame.shape[1] - w + 1
    if rows <= 0 or cols <= 0 or threshold < 0:
        return []

    rgb8 = frame.dtype == tile.dtype == np.uint8
    if threshold:
        target = tile.astype(np.int16 if rgb8 else np.float64)

    # Bound temporary masks and indices independently of screen height.
    matches = []
    band = max(1, 262144 // cols)
    for top in range(0, rows, band):
        checkpoint()
        n = min(band, rows - top)
        strip = frame[top:top + n + h - 1]
        if not threshold:
            candidates = _exact_candidates(strip, tile, n, cols)
        elif rgb8:
            candidates = _approx_candidates(strip, tile, n, cols, threshold)
        else:
            candidates = np.indices((n, cols)).reshape(2, -1)

        ys, xs = candidates
        if threshold and len(ys) > 16:
            # The view is zero-copy. Gather only bounded batches of candidates,
            # never the full (screen x template) tensor.
            windows = np.lib.stride_tricks.sliding_window_view(strip, (h, w), axis=(0, 1))
            windows = np.moveaxis(windows, 2, -1)
            batch = max(1, 262144 // tile.size)
            for i in range(0, len(ys), batch):
                checkpoint()
                yy, xx = ys[i:i + batch], xs[i:i + batch]
                errors = np.abs(windows[yy, xx] - target).mean(axis=(1, 2, 3))
                for j in np.flatnonzero(errors < threshold):
                    matches.append([int(xx[j]), top + int(yy[j])])
                    if not find_all:
                        return matches
            continue

        for row, col in zip(ys, xs):
            y, x = top + int(row), int(col)
            region = frame[y:y + h, x:x + w]
            if threshold:
                ok = np.abs(region - target).mean() < threshold
            else:
                ok = np.array_equal(region, tile)
            if ok:
                matches.append([x, y])
                if not find_all:
                    return matches
    return matches
