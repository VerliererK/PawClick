"""Exercise the desktop application and a clean script worker without sending input."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from pawclick.runner import ScriptRunner
from pawclick.scripts import application_dir

from .app import App


def run():
    root = application_dir()
    if not (root / "scripts" / "auto_click.py").is_file():
        raise RuntimeError(f"Portable example script missing under {root}")

    app = App()
    try:
        app.update()
        if not app.winfo_ismapped() or not app.icon_path or app.runner is None:
            raise RuntimeError("Could not initialize the window, icon and script list")
    finally:
        app._quit_app()

    # Never run a user's scripts or click the desktop during a build check.
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        (folder / "probe.py").write_text(
            "from pathlib import Path\n"
            "import sys\n"
            "import numpy as np\n"
            "from pynput import keyboard, mouse\n"
            "if sys.platform == 'win32':\n"
            "    import pystray, mss.windows.gdi\n"
            "from pawclick import find_img\n"
            "def run():\n"
            "    image = np.zeros((2, 2, 3), dtype=np.uint8)\n"
            "    if find_img(image, image) == [[0, 0]]:\n"
            "        Path('ok').touch()\n",
            encoding="utf-8",
        )
        done = Event()
        runner = ScriptRunner(
            None, None, None, "probe", directory, working_dir=directory,
            on_state_change=lambda paused, stopped: done.set() if paused else None,
        )
        try:
            runner.start()
            if not done.wait(45) or runner.error or not (folder / "ok").is_file():
                raise RuntimeError(runner.error or "External script did not finish")
        finally:
            runner.stop()
