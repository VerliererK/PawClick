"""Run with uv run python benchmarks/benchmark.py. Does not access the desktop."""

from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter

from pawclick import find_img
from pawclick.runner import ScriptRunner


def measure(label, operation):
    operation()
    times = []
    for _ in range(5):
        start = perf_counter()
        operation()
        times.append((perf_counter() - start) * 1000)
    print(f"{label:30} {median(times):8.2f} ms")


def run_worker(root):
    done = Event()
    runner = ScriptRunner(None, None, None, "noop", str(root),
                          on_state_change=lambda paused, stopped: done.set() if paused else None)
    try:
        runner.start()
        if not done.wait(10) or runner.error:
            raise RuntimeError(runner.error or "worker timed out")
    finally:
        runner.stop()


def main():
    import numpy as np

    rng = np.random.default_rng(42)
    frame = rng.integers(0, 256, (360, 640, 4), dtype=np.uint8)[:, :, 2::-1]
    tile = np.full((24, 24, 3), 238, dtype=np.uint8)
    tile[8:16, 8:16] = [21, 105, 169]
    frame[-24:, -24:] = tile
    measure("Noise, exact", lambda: find_img(frame, tile))
    measure("Noise, MAE < 2", lambda: find_img(frame, tile, 2))
    frame[:] = 238
    frame[-24:, -24:] = tile
    measure("Flat, exact", lambda: find_img(frame, tile))
    measure("Flat, MAE < 2", lambda: find_img(frame, tile, 2))
    # Every candidate has similar channel means but different structure.
    frame[:90, :160] = rng.integers(0, 256, (90, 160, 3), dtype=np.uint8)
    measure("Dense candidates, MAE < 10",
            lambda: find_img(frame[:90, :160], frame[66:90, 136:160], 10))
    with TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "noop.py").write_text("def run(): pass", encoding="utf-8")
        measure("Spawn, run and stop", lambda: run_worker(root))


if __name__ == "__main__":
    main()
