"""Application-owned global hooks with one active script at a time."""

import logging
import threading

logger = logging.getLogger(__name__)


class HotkeyManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._target = None
        self._keys = None
        self._removers = []

    def bind(self, target, start, pause, stop):
        keys = tuple(key.strip().lower() if key else None for key in (start, pause, stop))
        enabled = [frozenset(part.strip() for part in k.split("+")) for k in keys if k]
        if len(set(enabled)) != len(enabled):
            raise ValueError("開始、暫停與停止不能使用相同的快捷鍵")
        with self._lock:
            if self._target is not None and self._target is not target:
                raise RuntimeError("Stop the current script before binding another")
            if keys != self._keys:
                self._clear()
                try:
                    for key, action in zip(keys, ("start", "pause", "stop")):
                        if key:
                            self._register(key, action)
                except Exception:
                    self._clear()
                    raise
                self._keys = keys
            self._target = target

    def detach(self, target):
        with self._lock:
            if self._target is target:
                self._target = None

    def close(self):
        with self._lock:
            self._clear()

    def _clear(self):
        self._target = None
        self._keys = None
        for remove in self._removers:
            try:
                remove()
            except Exception:
                logger.exception("Failed to unregister hotkey")
        self._removers.clear()

    def _register(self, key, action):
        def dispatch():
            with self._lock:
                target = self._target
            if target is None:
                return
            try:
                if action == "stop":
                    # Never wait for worker cleanup on an input callback thread.
                    threading.Thread(target=target.stop, daemon=True).start()
                else:
                    getattr(target, action)()
            except Exception:
                logger.exception("Hotkey action failed: %s", action)

        if key.startswith("mouse."):
            import mouse

            button = key[len("mouse."):]

            def on_mouse(event):
                if (isinstance(event, mouse.ButtonEvent)
                        and event.event_type == "up" and event.button == button):
                    dispatch()

            mouse.hook(on_mouse)
            self._removers.append(lambda: mouse.unhook(on_mouse))
        else:
            import keyboard

            handle = keyboard.add_hotkey(key, dispatch)
            self._removers.append(lambda: keyboard.remove_hotkey(handle))
