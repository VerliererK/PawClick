import logging
import multiprocessing as mp
import queue
import threading
from typing import Callable, Optional

from pawclick.worker import script_worker

logger = logging.getLogger(__name__)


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
        if not script_name:
            raise ValueError("script_name is required")

        # Single lock guards all mutable state (paused / stopped).
        self._lock = threading.Lock()
        self.paused = True
        self.stopped = False
        self.loop = loop
        self.on_state_change = on_state_change
        self.stop_timeout_s = stop_timeout_s

        self._keyboard_hotkey_handles = []
        self._mouse_hook_callbacks = []
        # Signals _listen_status to exit its loop during stop().
        self._listener_exit = threading.Event()

        self._cleanup_done = threading.Event()
        self._script_name = script_name
        self._scripts_dir = scripts_dir
        self._process = None
        self._listener_thread = None
        self._status_queue = None
        self._running_event = None

        try:
            if startkey:
                self._hook_hotkey(startkey, self.start)
            if pausekey:
                self._hook_hotkey(pausekey, self.pause)
            if stopkey:
                # Keep the keyboard-library callback thread responsive while
                # stop() reaps the process and closes IPC resources.
                self._hook_hotkey(
                    stopkey,
                    lambda: threading.Thread(target=self.stop, daemon=True).start(),
                )
        except Exception:
            self.stop()
            raise

        logger.info("ScriptRunner prepared (script=%s, loop=%s)", script_name, loop)

    # ------------------------------------------------------------------
    # Hook helpers
    # ------------------------------------------------------------------

    def _mouse_hook(self, button: str, callback: Callable[[], None]):
        import mouse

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
        import keyboard

        handle = keyboard.add_hotkey(normalized, callback)
        self._keyboard_hotkey_handles.append(handle)

    def _unhook_all(self):
        for handle in self._keyboard_hotkey_handles:
            try:
                import keyboard

                keyboard.remove_hotkey(handle)
            except Exception:
                logger.exception("Failed to remove keyboard hotkey")
        self._keyboard_hotkey_handles.clear()

        for cb in self._mouse_hook_callbacks:
            try:
                import mouse

                mouse.unhook(cb)
            except Exception:
                logger.exception("Failed to unhook mouse callback")
        self._mouse_hook_callbacks.clear()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _spawn_worker(self):
        # Called once under _lock. Avoid forking Tk or hook threads on POSIX.
        ctx = mp.get_context("spawn")
        self._running_event = ctx.Event()
        self._status_queue = ctx.Queue()
        self._process = ctx.Process(
            target=script_worker,
            args=(self._script_name, self._scripts_dir, self._running_event,
                  self.loop, self._status_queue),
        )
        self._process.start()
        self._listener_thread = threading.Thread(target=self._listen_status, daemon=True)
        self._listener_thread.start()

    def _notify(self, paused: bool, stopped: bool):
        """Invoke on_state_change with a consistent snapshot of state.

        Values are captured under _lock by the caller and passed in
        explicitly so the callback always sees a coherent pair.
        """
        if self.on_state_change:
            self.on_state_change(paused, stopped)

    def _listen_status(self):
        while not self._listener_exit.is_set():
            status_queue = self._status_queue
            if status_queue is None:
                return
            try:
                kind, payload = status_queue.get(timeout=0.1)
            except queue.Empty:
                # Process exited unexpectedly (crash / sys.exit in script).
                process = self._process
                if process is not None and not process.is_alive() and not self.stopped:
                    self.stop()
                continue
            except (AttributeError, OSError, ValueError):
                if self._listener_exit.is_set():
                    return
                logger.exception("Status queue failed")
                self.stop()
                return

            if kind == "paused":
                with self._lock:
                    if self.stopped or self._running_event.is_set():
                        continue
                    self.paused = True
                    paused, stopped = self.paused, self.stopped
                self._notify(paused, stopped)
            elif kind == "error":
                logger.error("Error in script process:\n%s", payload)
                self.stop()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self):
        try:
            with self._lock:
                if self.stopped or not self.paused:
                    return
                if self._process is None:
                    self._spawn_worker()
                self.paused = False
                self._running_event.set()
        except Exception:
            self.stop()
            raise
        self._notify(False, False)

    def pause(self):
        with self._lock:
            if self.stopped or self.paused:
                return
            self.paused = True
            self._running_event.clear()
        self._notify(True, False)

    def stop(self):
        current_thread = threading.current_thread()
        with self._lock:
            if self.stopped:
                cleanup_done = self._cleanup_done
                already_stopped = True
            else:
                already_stopped = False
                self.paused = True
                self.stopped = True
                paused, stopped = self.paused, self.stopped

        if already_stopped:
            # A call from the listener itself must not wait for that same
            # listener to finish cleaning up.
            if current_thread is not self._listener_thread:
                cleanup_done.wait()
            return

        # Signal the listener loop to exit before closing its Queue.
        self._listener_exit.set()

        try:
            if self._process is not None:
                self._terminate_worker()
            listener = self._listener_thread
            if listener is not None and current_thread is not listener and listener.ident is not None:
                listener.join(timeout=max(0.1, self.stop_timeout_s))
            self._unhook_all()
        finally:
            self._close_resources()
            self._cleanup_done.set()

        self._notify(paused, stopped)

    def _terminate_worker(self):
        process = self._process
        try:
            if process.is_alive():
                process.terminate()
        except Exception:
            logger.exception("Failed to terminate script process")
        try:
            process.join(timeout=max(0.0, self.stop_timeout_s))
            if process.is_alive():
                logger.warning("Script process did not exit after terminate; killing")
                kill = getattr(process, "kill", process.terminate)
                kill()
                process.join(timeout=1.0)
        except Exception:
            logger.exception("Failed to reap script process")

    def _close_resources(self):
        if self._status_queue is not None:
            try:
                self._status_queue.close()
                self._status_queue.join_thread()
            except Exception:
                logger.exception("Failed to close status queue")
            self._status_queue = None
        if self._process is not None:
            try:
                self._process.close()
            except AttributeError:
                self._process = None
            except ValueError:
                logger.error("Script process is still alive; process handle retained")
            except Exception:
                logger.exception("Failed to close script process handle")
            else:
                self._process = None
        self._running_event = None

    def wait(self):
        try:
            self._cleanup_done.wait()
        except KeyboardInterrupt:
            self.stop()
