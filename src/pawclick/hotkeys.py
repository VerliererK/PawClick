"""Global keyboard shortcuts and mouse-button releases for one active script."""

import logging
from concurrent.futures import ThreadPoolExecutor
from functools import partial

logger = logging.getLogger(__name__)


def _shortcut(key):
    if not key:
        return None
    parts = [part.strip().lower() for part in key.split("+")]
    if not all(parts) or len(parts) != len(set(parts)):
        raise ValueError(f"無效的快捷鍵 {key}")
    if parts[0].startswith("mouse."):
        if parts[0] not in ("mouse.left", "mouse.right", "mouse.middle") or len(parts) != 1:
            raise ValueError(f"無效的滑鼠按鍵 {key}")
        return parts[0]
    return "+".join(part if len(part) == 1 else f"<{part}>" for part in sorted(parts))


class HotkeyManager:
    def __init__(self):
        self._target = None
        self._keys = None
        self._listeners = []
        # Windows hook callbacks must return immediately. Preserve input order.
        self._commands = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hotkeys")

    def bind(self, target, start, pause, stop):
        keys = tuple(_shortcut(key) for key in (start, pause, stop))
        enabled = [key for key in keys if key]
        combos = [set(key.split("+")) for key in enabled]
        if any(a <= b or b <= a for i, a in enumerate(combos) for b in combos[i + 1:]):
            raise ValueError("開始、暫停與停止的快捷鍵不可重複或互相包含")
        if self._target is not None and self._target is not target:
            raise RuntimeError("Stop the current script before binding another")
        if keys != self._keys:
            self._clear()
            try:
                self._register(keys)
                self._keys = keys
            except Exception:
                self._clear()
                raise
        self._target = target

    def _dispatch(self, action):
        target = self._target
        if target is not None:
            self._commands.submit(self._invoke, target, action)

    def _invoke(self, target, action):
        if target is self._target:
            try:
                getattr(target, action)()
            except Exception:
                logger.exception("Hotkey action failed: %s", action)

    def _register(self, keys):
        shortcuts, buttons = {}, {}
        for key, action in zip(keys, ("start", "pause", "stop")):
            if not key:
                continue
            if key.startswith("mouse."):
                buttons[key.removeprefix("mouse.")] = action
            else:
                shortcuts[key] = partial(self._dispatch, action)
        if shortcuts:
            from pynput.keyboard import GlobalHotKeys

            self._listeners.append(GlobalHotKeys(shortcuts))
        if buttons:
            from pynput.mouse import Listener

            def on_click(x, y, button, pressed, injected):
                if not injected and not pressed and button.name in buttons:
                    self._dispatch(buttons[button.name])

            self._listeners.append(Listener(on_click=on_click))
        for listener in self._listeners:
            listener.start()

    def detach(self, target):
        if self._target is target:
            self._target = None

    def _clear(self):
        self._target = None
        self._keys = None
        for listener in self._listeners:
            listener.stop()
        self._listeners.clear()

    def close(self):
        self._clear()
        self._commands.shutdown(wait=False, cancel_futures=True)
