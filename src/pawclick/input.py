"""Keyboard and pointer actions. Import pynput only when a device is used."""

from contextlib import contextmanager
from functools import cache
from threading import Lock
import time

from . import runtime

_input_lock = Lock()


@cache
def _keyboard():
    from pynput.keyboard import Controller

    return Controller()


@cache
def _mouse():
    from pynput.mouse import Controller

    return Controller()


def _controls(chord):
    if chord.startswith("mouse."):
        from pynput.mouse import Button

        return _mouse(), [Button[chord.removeprefix("mouse.")]]

    from pynput.keyboard import Key

    names = [part.strip().lower() for part in chord.split("+")]
    try:
        return _keyboard(), [name if len(name) == 1 else Key[name] for name in names]
    except KeyError:
        raise ValueError(f"Unknown key in {chord}") from None


def release_held(chord):
    """Best-effort cleanup by the parent after forced worker termination."""
    controller, keys = _controls(chord)
    for key in reversed(keys):
        controller.release(key)


@contextmanager
def _pressed(chord):
    runtime.checkpoint()
    controller, keys = _controls(chord)
    with _input_lock:
        # The worker may die without running finally. Publish the chord before
        # pressing, and clear it only after all keys have been released.
        if runtime.held_input is not None:
            runtime.held_input.value = chord.encode()
        pressed = []
        try:
            for key in keys:
                controller.press(key)
                pressed.append(key)
            yield
        finally:
            for key in reversed(pressed):
                controller.release(key)
            if runtime.held_input is not None:
                runtime.held_input.value = b""


def keypress(key):
    with _pressed(key):
        pass


def write(text):
    board = _keyboard()
    for char in text:
        runtime.checkpoint()
        board.type(char)


def click(button="left"):
    with _pressed("mouse." + button):
        pass


def move(x, y, absolute=True):
    runtime.checkpoint()
    if absolute:
        _mouse().position = (x, y)
    else:
        _mouse().move(x, y)


def position():
    runtime.checkpoint()
    return _mouse().position


def _steps(duration):
    start = time.monotonic()
    while not runtime.pause_requested():
        remaining = duration - (time.monotonic() - start)
        if remaining <= 0:
            yield 1.0
            return
        yield 1 - remaining / duration
        time.sleep(min(remaining, 0.01))


def hold(key, seconds):
    """Hold a key combination or mouse button. Pause releases it early."""
    if seconds < 0:
        raise ValueError("Negative hold duration")
    with _pressed(key):
        for _ in _steps(seconds):
            pass
    runtime.checkpoint()


def drag(x, y, duration=0.3, button="left"):
    """Drag from the current position to (x, y). Pause ends the drag early."""
    if duration < 0:
        raise ValueError("Negative drag duration")
    x0, y0 = position()
    with _pressed("mouse." + button):
        for t in _steps(duration):
            _mouse().position = (round(x0 + (x - x0) * t), round(y0 + (y - y0) * t))
    runtime.checkpoint()
