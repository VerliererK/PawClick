import subprocess
import sys
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class StartupTests(unittest.TestCase):
    def check_clean_import(self, code):
        # Use a fresh interpreter so other tests cannot mask eager imports.
        subprocess.run(
            [sys.executable, "-c", "import sys; sys.path.insert(0, 'src')\n" + textwrap.dedent(code)],
            cwd=ROOT, check=True, timeout=10,
        )

    def test_public_api_and_runner_do_not_initialize_backends(self):
        self.check_clean_import("""
            from pawclick import click, screenshot, find_img_on_window
            from pawclick.gui.runner import ScriptRunner
            for name in ('numpy', 'pygetwindow', 'PIL', 'mss', 'keyboard', 'mouse', 'customtkinter'):
                assert name not in sys.modules, name
        """)

    def test_spawn_entry_point_does_not_import_gui(self):
        self.check_clean_import("""
            import runpy
            runpy.run_path('app.py', run_name='__mp_main__')
            assert 'pawclick.gui.app' not in sys.modules
        """)
