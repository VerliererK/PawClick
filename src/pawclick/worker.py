"""Script execution in a dedicated child process, independent of Tk and hooks."""

import importlib
import importlib.util
import os
from pathlib import Path
import sys
import time
import traceback

from . import runtime


def _load_script(script_name, scripts_dir):
    if not scripts_dir:
        return importlib.import_module(script_name)

    directory = Path(scripts_dir).resolve()
    path = directory / (script_name + ".py")
    if path.parent != directory:
        raise ValueError("Expected a script name, not a path")

    # Only the worker needs access to sibling modules. Load the selected file
    # directly even when its name collides with a module already in sys.modules.
    sys.path.insert(0, str(directory))
    spec = importlib.util.spec_from_file_location("_pawclick_script", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    # Read current source even for same-size edits within a .pyc timestamp tick.
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


def script_worker(script_name, scripts_dir, running_event, loop, status_queue, working_dir, held_input):
    try:
        if sys.platform == "win32":
            # Use physical coordinates before the first pointer or window call.
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        if working_dir:
            os.chdir(working_dir)
        runtime.attach(running_event, status_queue, held_input)
        runtime.checkpoint()
        module = _load_script(script_name, scripts_dir)
        run = getattr(module, "run", None)
        if not callable(run):
            raise TypeError(f"{script_name}.run is not callable")

        completed = 0
        while True:
            runtime.checkpoint()
            started = time.monotonic()
            run()
            if not loop:
                running_event.clear()
                completed += 1
                status_queue.put(("completed", completed))
                running_event.wait()
            else:
                # Cap otherwise empty loops at roughly 100 iterations per second.
                remaining = 0.01 - (time.monotonic() - started)
                if remaining > 0:
                    runtime.sleep(remaining)
    except BaseException:
        status_queue.put(("error", traceback.format_exc()))
