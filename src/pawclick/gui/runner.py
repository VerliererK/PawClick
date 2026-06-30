import importlib
import logging
import multiprocessing as mp
import queue
import sys
import threading
import time
import traceback
from typing import Callable, Optional

import keyboard
import mouse

logger = logging.getLogger(__name__)


def _script_worker(
    script_name: str,
    scripts_dir: str,
    running_event: "mp.synchronize.Event",
    stop_event: "mp.synchronize.Event",
    loop: bool,
    status_queue: "mp.Queue",
):
    if scripts_dir and scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)

    try:
        module = importlib.import_module(script_name)
        module = importlib.reload(module)
        run = getattr(module, "run", None)
        if not callable(run):
            raise TypeError(f"{script_name}.run is not callable")
    except Exception:
        status_queue.put(("error", traceback.format_exc()))
        return

    while not stop_event.is_set():
        if not running_event.is_set():
            running_event.wait(timeout=0.1)
            continue

        try:
            run()
        except Exception:
            status_queue.put(("error", traceback.format_exc()))
            return

        if not loop:
            running_event.clear()
            status_queue.put(("paused", None))

    status_queue.put(("stopped", None))


class ScriptRunner:
    def __init__(
        self,
        startkey: Optional[str],
        pausekey: Optional[str],
        stopkey: str = "esc",
        script_name: Optional[str] = None,
        scripts_dir: str = "",
        loop: bool = False,
        on_state_change: Optional[Callable[[bool, bool], None]] = None,
        stop_timeout_s: float = 1.0,
    ):
        # Single lock guards all mutable state (paused / stopped).
        self._lock = threading.Lock()
        self.paused = True
        self.stopped = False
        self.loop = loop
        self.on_state_change = on_state_change
        self.stop_timeout_s = stop_timeout_s

        self._keyboard_hotkey_handles = []
        self._mouse_hook_callbacks = []
        # Signals _listen_status to exit its loop after stop() completes.
        self._listener_exit = threading.Event()

        if startkey:
            self._hook_hotkey(startkey, self.start)
        if pausekey:
            self._hook_hotkey(pausekey, self.pause)
        if stopkey:
            # stop() blocks on process.join; dispatch to a new thread so the
            # keyboard-library callback thread is never stalled.
            self._hook_hotkey(
                stopkey, lambda: threading.Thread(target=self.stop, daemon=True).start()
            )

        if not script_name:
            raise ValueError("script_name is required")

        ctx = mp.get_context()
        self._running_event = ctx.Event()
        self._stop_event = ctx.Event()
        self._status_queue = ctx.Queue()
        self._process = ctx.Process(
            target=_script_worker,
            args=(
                script_name,
                scripts_dir,
                self._running_event,
                self._stop_event,
                loop,
                self._status_queue,
            ),
        )
        self._process.start()

        self._listener_thread = threading.Thread(
            target=self._listen_status, daemon=True
        )
        self._listener_thread.start()

        logger.info("ScriptRunner started (script=%s, loop=%s)", script_name, loop)

    # ------------------------------------------------------------------
    # Hook helpers
    # ------------------------------------------------------------------

    def _mouse_hook(self, button: str, callback: Callable[[], None]):
        def _on_mouse_event(event):
            try:
                if (
                    isinstance(event, mouse.ButtonEvent)
                    and event.event_type == "up"
                    and event.button == button
                ):
                    callback()
            except Exception:
                logger.exception("Mouse hook callback failed")

        mouse.hook(_on_mouse_event)
        self._mouse_hook_callbacks.append(_on_mouse_event)

    def _hook_hotkey(self, key: str, callback: Callable[[], None]):
        normalized = key.strip().lower()
        if normalized.startswith("mouse."):
            self._mouse_hook(normalized.replace("mouse.", ""), callback)
            return
        handle = keyboard.add_hotkey(normalized, callback)
        self._keyboard_hotkey_handles.append(handle)

    def _unhook_all(self):
        for handle in self._keyboard_hotkey_handles:
            try:
                keyboard.remove_hotkey(handle)
            except Exception:
                logger.exception("Failed to remove keyboard hotkey")
        self._keyboard_hotkey_handles.clear()

        for cb in self._mouse_hook_callbacks:
            try:
                mouse.unhook(cb)
            except Exception:
                logger.exception("Failed to unhook mouse callback")
        self._mouse_hook_callbacks.clear()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _notify(self, paused: bool, stopped: bool):
        """Invoke on_state_change with a consistent snapshot of state.

        Values are captured under _lock by the caller and passed in
        explicitly so the callback always sees a coherent pair.
        """
        if self.on_state_change:
            self.on_state_change(paused, stopped)

    def _listen_status(self):
        while not self._listener_exit.is_set():
            try:
                kind, payload = self._status_queue.get(timeout=0.1)
            except queue.Empty:
                # Process exited unexpectedly (crash / sys.exit in script).
                if not self._process.is_alive() and not self.stopped:
                    self.stop()
                continue

            if kind == "paused":
                with self._lock:
                    if self.stopped:
                        continue
                    self.paused = True
                    paused, stopped = self.paused, self.stopped
                self._notify(paused, stopped)
            elif kind == "error":
                logger.error("Error in script process:\n%s", payload)
                self.stop()
            elif kind == "stopped":
                self.stop()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self):
        with self._lock:
            if self.stopped:
                return
            self.paused = False
            self._running_event.set()
            paused, stopped = self.paused, self.stopped
        self._notify(paused, stopped)

    def pause(self):
        with self._lock:
            if self.stopped:
                return
            self.paused = True
            self._running_event.clear()
            paused, stopped = self.paused, self.stopped
        self._notify(paused, stopped)

    def stop(self):
        with self._lock:
            if self.stopped:
                return
            self._stop_event.set()
            self._running_event.set()  # unblock the worker's wait() call
            self.paused = True
            self.stopped = True
            paused, stopped = self.paused, self.stopped

        # Signal the listener loop to exit after this method returns.
        self._listener_exit.set()

        try:
            self._process.join(timeout=self.stop_timeout_s)
        except Exception:
            logger.exception("Failed while waiting for script process to exit")

        if self._process.is_alive():
            logger.warning("Script process did not exit in time; terminating")
            try:
                self._process.terminate()
            except Exception:
                logger.exception("Failed to terminate script process")
            try:
                self._process.join(timeout=1.0)
            except Exception:
                logger.exception("Failed while waiting after terminate")

        self._unhook_all()
        self._notify(paused, stopped)

    def wait(self):
        try:
            while not self.stopped:
                time.sleep(0.01)
        except KeyboardInterrupt:
            self.stop()
        try:
            self._process.join(timeout=0.5)
        except Exception:
            pass
