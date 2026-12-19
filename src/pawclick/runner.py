import logging
import multiprocessing as mp
import queue
import threading
import traceback
from typing import Callable, Optional

from pawclick.hotkeys import HotkeyManager
from pawclick.input import release_held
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
        hotkeys: Optional[HotkeyManager] = None,
        working_dir: Optional[str] = None,
    ):
        if not script_name:
            raise ValueError("script_name is required")

        # Single lock guards all mutable state (paused / stopped).
        self._lock = threading.Lock()
        self.paused = True
        self.stopped = False
        self.pause_pending = False
        self.completed_round = None
        self.error = None
        self.loop = loop
        self.on_state_change = on_state_change
        self.stop_timeout_s = stop_timeout_s

        self._owns_hotkeys = hotkeys is None
        self._hotkeys = hotkeys if hotkeys is not None else HotkeyManager()
        # Signals _listen_status to exit its loop during stop().
        self._listener_exit = threading.Event()

        self._cleanup_done = threading.Event()
        self._script_name = script_name
        self._scripts_dir = scripts_dir
        self._working_dir = working_dir
        self._process = None
        self._listener_thread = None
        self._status_queue = None
        self._running_event = None
        self._held_input = None

        self._hotkeys.bind(self, startkey, pausekey, stopkey)
        logger.info("ScriptRunner prepared (script=%s, loop=%s)", script_name, loop)

    def _spawn_worker(self):
        # Called once under _lock. Avoid forking Tk or hook threads on POSIX.
        ctx = mp.get_context("spawn")
        self._running_event = ctx.Event()
        self._running_event.set()
        self._status_queue = ctx.Queue()
        self._held_input = mp.RawArray("c", 256)
        self._process = ctx.Process(
            target=script_worker,
            args=(self._script_name, self._scripts_dir, self._running_event,
                  self.loop, self._status_queue, self._working_dir, self._held_input),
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
                kind, payload = status_queue.get(timeout=0.025)
            except queue.Empty:
                # Process exited unexpectedly (crash / sys.exit in script).
                process = self._process
                if process is not None and not self.stopped and not process.is_alive():
                    self._fail(f"Script process exited unexpectedly (exit code {process.exitcode})")
                continue
            except (AttributeError, EOFError, OSError, ValueError):
                if self._listener_exit.is_set():
                    return
                self._fail(traceback.format_exc())
                return

            if kind in ("paused", "completed"):
                with self._lock:
                    if self.stopped or self._running_event.is_set():
                        continue
                    self.completed_round = payload if kind == "completed" else None
                    self.paused = True
                    self.pause_pending = False
                    paused, stopped = self.paused, self.stopped
                self._notify(paused, stopped)
            elif kind == "error":
                self._fail(payload)

    def _fail(self, message):
        if not self.stopped:
            self.error = message
            logger.error("Script %s failed:\n%s", self._script_name, message)
            self.stop()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def state(self):
        """Read the current pause and stop flags as a single snapshot."""
        with self._lock:
            return self.paused, self.stopped

    def snapshot(self):
        with self._lock:
            return self.paused, self.stopped, self.pause_pending, self.error, self.completed_round

    def start(self):
        try:
            with self._lock:
                if self.stopped or not self.paused:
                    return
                if self._process is None:
                    self._spawn_worker()
                else:
                    self._running_event.set()
                self.completed_round = None
                self.paused = False
                self.pause_pending = False
        except Exception:
            self._fail(traceback.format_exc())
            raise
        self._notify(False, False)

    def pause(self):
        with self._lock:
            if self.stopped or self.paused:
                return
            self.paused = True
            self.pause_pending = True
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
                self.pause_pending = False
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
                if self._held_input.value:
                    try:
                        release_held(self._held_input.value.decode())
                    except Exception:
                        logger.exception("Failed to release held script input")
            listener = self._listener_thread
            if listener is not None and current_thread is not listener and listener.ident is not None:
                listener.join(timeout=max(0.1, self.stop_timeout_s))
            if self._owns_hotkeys:
                self._hotkeys.close()
            else:
                self._hotkeys.detach(self)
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
        self._held_input = None
        self._running_event = None

    def wait(self):
        try:
            self._cleanup_done.wait()
        except KeyboardInterrupt:
            self.stop()
