"""Script input helpers. Keep pynput out of imports until a device is used."""

from functools import cache

from .runtime import checkpoint


@cache
def _keyboard():
    from pynput.keyboard import Controller

    return Controller()


@cache
def _mouse():
    from pynput.mouse import Controller

    return Controller()


def _keys(chord):
    from pynput.keyboard import Key

    for part in chord.split("+"):
        name = part.strip().lower()
        if len(name) == 1:
            yield name
        else:
            try:
                yield Key[name]
            except KeyError:
                raise ValueError(f"Unknown key: {name}") from None


def keypress(key):
    checkpoint()
    with _keyboard().pressed(*_keys(key)):
        pass


def write(text):
    board = _keyboard()
    for char in text:
        checkpoint()
        board.type(char)


def click(button="left"):
    from pynput.mouse import Button

    checkpoint()
    _mouse().click(Button[button])


def move(x, y, absolute=True):
    checkpoint()
    if absolute:
        _mouse().position = (x, y)
    else:
        _mouse().move(x, y)


def position():
    checkpoint()
    return _mouse().position
