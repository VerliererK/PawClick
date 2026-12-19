import queue
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pawclick import runner as runner_module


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
        self.context_factory = self.get_context.start()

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

    def test_load_pause_stop_without_start_does_not_create_worker(self):
        runner = self.make_runner()
        runner.pause()
        runner.stop()
        self.context_factory.assert_not_called()
        self.assertTrue(runner.stopped)
        self.assertTrue(runner._cleanup_done.is_set())

    def test_stop_terminates_before_joining(self):
        runner = self.make_runner()
        runner.start()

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
        runner.start()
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
        self.assertEqual(self.context.process.events.count("terminate"), 1)

    def test_concurrent_stop_calls_cleanup_once(self):
        runner = self.make_runner()
        runner.start()
        self.context.process.join_delay = 0.05
        stop_threads = [threading.Thread(target=runner.stop) for _ in range(2)]

        for thread in stop_threads:
            thread.start()
        for thread in stop_threads:
            thread.join(timeout=1.0)

        self.assertTrue(all(not thread.is_alive() for thread in stop_threads))
        self.assertEqual(self.context.process.events.count("terminate"), 1)
        self.assertEqual(self.context.process.events.count("close"), 1)


class ScriptProcessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.output = self.directory / "result.txt"
        self.paused = threading.Event()
        self.stopped = threading.Event()

    def on_state(self, paused, stopped):
        if stopped:
            self.stopped.set()
        elif paused:
            self.paused.set()

    def prepare(self, source, loop=False):
        # A module already imported by the worker must not shadow this script.
        (self.directory / "sys.py").write_text(source, encoding="utf-8")
        self.runner = runner_module.ScriptRunner(
            None, None, None, "sys", str(self.directory), loop, self.on_state,
            working_dir=str(self.directory),
        )
        self.addCleanup(self.runner.stop)

    def test_immediate_return_reports_each_completed_round(self):
        self.prepare("def run(): return")
        for count in range(1, 11):
            self.paused.clear()
            self.runner.start()
            self.assertTrue(self.paused.wait(5))
            self.assertEqual(self.runner.snapshot(), (True, False, False, None, count))

    def test_load_once_and_resume_with_sibling_import(self):
        (self.directory / "helper.py").write_text("VALUE = 'run'", encoding="utf-8")
        self.prepare(
            "from pathlib import Path\n"
            "from helper import VALUE\n"
            "out = Path('result.txt')\n"
            "def log(value):\n"
            "    with out.open('a') as f: f.write(value)\n"
            "log('load')\n"
            "def run(): log(VALUE)\n"
        )
        self.assertIsNone(self.runner._process)
        self.assertFalse(self.output.exists())
        for count in (1, 2):
            self.paused.clear()
            self.runner.start()
            self.assertTrue(self.paused.wait(5))
            self.assertEqual(self.output.read_text(), "load" + "run" * count)

    def test_switch_sessions_reads_new_source_and_ignores_old_commands(self):
        source = (
            "from pathlib import Path\n"
            "def run():\n"
            "    with Path('result.txt').open('a') as f: f.write('A')\n"
        )
        self.prepare(source)
        first = self.runner
        first.start()
        self.assertTrue(self.paused.wait(5))
        first.stop()
        self.paused.clear()
        self.prepare(source.replace("'A'", "'B'"))
        first.start()
        self.assertEqual(first.state(), (True, True))
        self.assertEqual(self.runner.state(), (True, False))
        self.runner.start()
        self.assertTrue(self.paused.wait(5))
        self.assertEqual(self.output.read_text(), "AB")

    def test_loop_pause_and_resume_in_same_process(self):
        self.prepare(
            "from pathlib import Path\n"
            "import time\n"
            "def run():\n"
            "    with Path('result.txt').open('a') as f: f.write('x')\n"
            "    time.sleep(0.01)\n",
            loop=True,
        )
        self.runner.start()
        worker = self.runner._process
        self.wait_for_size(2)
        self.runner.pause()
        self.assertEqual(self.runner.state(), (True, False))
        time.sleep(0.05)
        size = self.output.stat().st_size
        time.sleep(0.05)
        self.assertEqual(self.output.stat().st_size, size)
        self.runner.start()
        self.wait_for_size(size + 2)
        self.assertIs(worker, self.runner._process)

    def wait_for_size(self, size):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if self.output.exists() and self.output.stat().st_size >= size:
                return
            time.sleep(0.01)
        self.fail("Worker did not write the expected output")

    def test_invalid_script_stops_and_cleans_up(self):
        self.prepare("run = None")
        with self.assertLogs(runner_module.logger, level="ERROR") as logs:
            self.runner.start()
            self.assertTrue(self.stopped.wait(5))
        self.assertIn("not callable", logs.output[0])
        self.assertIn("not callable", self.runner.error)
        self.assertIsNone(self.runner._process)

    def test_pause_inside_a_single_run(self):
        self.prepare(
            "from pawclick import sleep\n"
            "from pathlib import Path\n"
            "def run():\n"
            "    Path('result.txt').write_text('a')\n"
            "    sleep(0.25)\n"
            "    Path('result.txt').write_text('ab')\n"
        )
        self.runner.start()
        self.wait_for_size(1)
        self.runner.pause()
        time.sleep(0.35)
        self.assertFalse(self.runner.pause_pending)
        self.assertIsNone(self.runner.completed_round)
        self.assertEqual(self.output.read_text(), "a")
        self.runner.start()
        self.wait_for_size(2)

    def test_stop_interrupts_a_running_sleep(self):
        self.prepare(
            "import time\n"
            "from pathlib import Path\n"
            "def run():\n"
            "    Path(__file__).with_name('result.txt').touch()\n"
            "    time.sleep(30)\n"
        )
        self.runner.start()
        deadline = time.monotonic() + 5
        while not self.output.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(self.output.exists())
        started_at = time.perf_counter()
        self.runner.stop()
        self.assertLess(time.perf_counter() - started_at, 1.0)
        self.assertIsNone(self.runner._process)
        self.assertFalse(self.runner._listener_thread.is_alive())


if __name__ == "__main__":
    unittest.main()
