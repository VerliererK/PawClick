import importlib
import logging
import multiprocessing as mp
import queue
import sys
import threading
import time
import traceback
from typing import Callable, Optional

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

        ctx = mp.get_context()
        self._running_event = ctx.Event()
        self._stop_event = ctx.Event()
        self._status_queue = ctx.Queue()
        self._cleanup_done = threading.Event()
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
        self._listener_thread = threading.Thread(
            target=self._listen_status, daemon=True
        )

        try:
            self._process.start()
            self._listener_thread.start()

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

        logger.info("ScriptRunner started (script=%s, loop=%s)", script_name, loop)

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
        current_thread = threading.current_thread()
        with self._lock:
            if self.stopped:
                cleanup_done = self._cleanup_done
                already_stopped = True
            else:
                already_stopped = False
                self._stop_event.set()
                self._running_event.set()  # unblock the worker's wait() call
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

        process = self._process
        # Terminate before waiting. A user script may be blocked in an
        # arbitrary sleep or external call, so waiting for cooperative exit
        # would make STOP depend on the script's implementation.
        try:
            try:
                if process.is_alive():
                    process.terminate()
            except Exception:
                logger.exception("Failed to terminate script process")

            try:
                process.join(timeout=max(0.0, self.stop_timeout_s))
            except Exception:
                logger.exception("Failed while waiting for script process to exit")

            try:
                process_alive = process.is_alive()
            except Exception:
                process_alive = False
            if process_alive:
                logger.warning("Script process did not exit after terminate; killing")
                try:
                    kill = getattr(process, "kill", process.terminate)
                    kill()
                except Exception:
                    logger.exception("Failed to kill script process")
                try:
                    process.join(timeout=1.0)
                except Exception:
                    logger.exception("Failed while waiting after terminate")

            listener = self._listener_thread
            if current_thread is not listener and listener.ident is not None:
                try:
                    listener.join(timeout=max(0.1, self.stop_timeout_s))
                except Exception:
                    logger.exception("Failed while waiting for status listener")

            self._unhook_all()
        finally:
            queue_obj = self._status_queue
            try:
                if queue_obj is not None:
                    queue_obj.close()
            except Exception:
                logger.exception("Failed to close status queue")
            try:
                if queue_obj is not None:
                    queue_obj.join_thread()
            except Exception:
                logger.exception("Failed while waiting for status queue feeder")
            self._status_queue = None

            try:
                process.close()
            except AttributeError:
                self._process = None
            except ValueError:
                logger.error("Script process is still alive; process handle retained")
            except Exception:
                logger.exception("Failed to close script process handle")
                self._process = None
            else:
                self._process = None
            self._running_event = None
            self._stop_event = None
            self._cleanup_done.set()

        self._notify(paused, stopped)

    def wait(self):
        try:
            while not self.stopped:
                time.sleep(0.01)
        except KeyboardInterrupt:
            self.stop()
        try:
            process = self._process
            if process is not None:
                process.join(timeout=0.5)
        except Exception:
            pass
