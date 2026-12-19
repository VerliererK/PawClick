import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pawclick import scripts


class ScriptLibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.library = scripts.ScriptLibrary(self.root)

    def test_portable_paths_ignore_working_directory(self):
        with patch.object(scripts, "__compiled__", object(), create=True), \
                patch.object(scripts.sys, "argv", [str(self.root / "PawClick.exe")]):
            self.assertEqual(scripts.application_dir(), self.root.resolve())
        with patch.object(scripts.sys, "frozen", True, create=True), \
                patch.object(scripts.sys, "executable", str(self.root / "PawClick.exe")):
            self.assertEqual(scripts.application_dir(), self.root.resolve())

    def test_rescan_restore_and_fallback_when_last_script_removed(self):
        directory = self.library.directory
        self.assertIsNone(self.library.preferred([]))
        for file in ("__init__.py", "連點.py", "abc.py", "test.txt"):
            (directory / file).touch()
        (directory / "folder.py").mkdir()
        self.assertEqual(self.library.names(), ["abc", "連點"])
        prefs = dict(scripts.DEFAULTS, start="mouse.left", loop=True)
        self.library.remember("連點", prefs)
        reopened = scripts.ScriptLibrary(self.root)
        self.assertEqual(reopened.preferred(reopened.names()), "連點")
        self.assertEqual(reopened.settings("連點"), prefs)
        self.assertEqual(reopened.settings("abc"), scripts.DEFAULTS)
        (directory / "連點.py").unlink()
        self.assertEqual(reopened.preferred(reopened.names()), "abc")

    def test_invalid_json_is_not_overwritten(self):
        self.library.config.write_text("{", encoding="utf-8")
        with self.assertLogs(scripts.logger, level="WARNING"):
            reopened = scripts.ScriptLibrary(self.root)
        reopened.remember("abc", scripts.DEFAULTS)
        self.assertEqual(self.library.config.read_text(), "{")

    def test_invalid_values_fall_back_to_defaults(self):
        data = {"scripts": {"abc": {"start": 1, "stop": "", "loop": "false"}}}
        self.library.config.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(scripts.ScriptLibrary(self.root).settings("abc"), scripts.DEFAULTS)
