import importlib.util
import multiprocessing
import queue
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

# ScriptRunner's lifecycle does not need real global input hooks. Stubbing these
# modules keeps the tests runnable on machines without keyboard/mouse drivers.
sys.modules.setdefault("keyboard", types.ModuleType("keyboard"))
sys.modules.setdefault("mouse", types.ModuleType("mouse"))
runner_path = ROOT / "src" / "pawclick" / "gui" / "runner.py"
runner_spec = importlib.util.spec_from_file_location("runner_under_test", runner_path)
runner_module = importlib.util.module_from_spec(runner_spec)
runner_spec.loader.exec_module(runner_module)
real_get_context = multiprocessing.get_context


class FakeQueue:
    def __init__(self):
        self.closed = False
        self.joined = False

    def get(self, timeout):
        time.sleep(min(timeout, 0.01))
        raise queue.Empty

    def close(self):
        self.closed = True

    def join_thread(self):
        self.joined = True


class FakeProcess:
    def __init__(self, target, args):
        self.events = []
        self.alive = False
        self.closed = False
        self.join_delay = 0

    def start(self):
        self.events.append("start")
        self.alive = True

    def is_alive(self):
        return self.alive

    def terminate(self):
        self.events.append("terminate")
        self.alive = False

    def join(self, timeout):
        self.events.append("join")
        time.sleep(self.join_delay)
        if self.alive:
            time.sleep(timeout)

    def close(self):
        if self.alive:
            raise ValueError("process is still running")
        self.events.append("close")
        self.closed = True


class FakeContext:
    def __init__(self):
        self.queue = FakeQueue()
        self.process = None

    def Event(self):
        return threading.Event()

    def Queue(self):
        return self.queue

    def Process(self, target, args):
        self.process = FakeProcess(target, args)
        return self.process


class ScriptRunnerLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.context = FakeContext()
        self.get_context = mock.patch.object(
            runner_module.mp, "get_context", return_value=self.context
        )
        self.get_context.start()

    def tearDown(self):
        self.get_context.stop()

    def make_runner(self):
        return runner_module.ScriptRunner(
            startkey=None,
            pausekey=None,
            stopkey=None,
            script_name="unused_test_script",
            stop_timeout_s=0.25,
        )

    def test_stop_terminates_before_joining(self):
        runner = self.make_runner()

        started_at = time.perf_counter()
        runner.stop()
        elapsed = time.perf_counter() - started_at

        self.assertLess(elapsed, 0.1)
        self.assertEqual(
            self.context.process.events,
            ["start", "terminate", "join", "close"],
        )

    def test_stop_releases_parent_resources(self):
        runner = self.make_runner()
        listener = runner._listener_thread

        runner.stop()
        runner.stop()

        self.assertTrue(runner._cleanup_done.is_set())
        self.assertFalse(listener.is_alive())
        self.assertTrue(self.context.queue.closed)
        self.assertTrue(self.context.queue.joined)
        self.assertTrue(self.context.process.closed)
        self.assertIsNone(runner._status_queue)
        self.assertIsNone(runner._process)
        self.assertIsNone(runner._running_event)
        self.assertIsNone(runner._stop_event)
        self.assertEqual(self.context.process.events.count("terminate"), 1)

    def test_concurrent_stop_calls_cleanup_once(self):
        runner = self.make_runner()
        self.context.process.join_delay = 0.05
        stop_threads = [threading.Thread(target=runner.stop) for _ in range(2)]

        for thread in stop_threads:
            thread.start()
        for thread in stop_threads:
            thread.join(timeout=1.0)

        self.assertTrue(all(not thread.is_alive() for thread in stop_threads))
        self.assertEqual(self.context.process.events.count("terminate"), 1)
        self.assertEqual(self.context.process.events.count("close"), 1)


class RealProcessStopTests(unittest.TestCase):
    def test_stop_interrupts_a_running_sleep(self):
        context = real_get_context("spawn")
        runner = runner_module.ScriptRunner.__new__(runner_module.ScriptRunner)
        runner._lock = threading.Lock()
        runner.paused = False
        runner.stopped = False
        runner.on_state_change = None
        runner.stop_timeout_s = 2.0
        runner._keyboard_hotkey_handles = []
        runner._mouse_hook_callbacks = []
        runner._listener_exit = threading.Event()
        runner._cleanup_done = threading.Event()
        runner._running_event = context.Event()
        runner._stop_event = context.Event()
        runner._status_queue = context.Queue()
        process = context.Process(target=time.sleep, args=(30,))
        runner._process = process
        runner._listener_thread = threading.Thread(
            target=runner._listener_exit.wait, daemon=True
        )

        process.start()
        runner._listener_thread.start()
        try:
            started_at = time.perf_counter()
            runner.stop()
            elapsed = time.perf_counter() - started_at

            self.assertLess(elapsed, 1.0)
            self.assertIsNone(runner._process)
            self.assertFalse(runner._listener_thread.is_alive())
        finally:
            try:
                if process.is_alive():
                    process.terminate()
                    process.join(timeout=1.0)
            except ValueError:
                pass


if __name__ == "__main__":
    unittest.main()
