import sys
import threading
import unittest
from collections import namedtuple
from unittest.mock import Mock, patch

from pawclick.runner import ScriptRunner
from pawclick.hotkeys import HotkeyManager


class HotkeyTests(unittest.TestCase):
    def setUp(self):
        self.keyboard = Mock()
        self.mouse = Mock()
        self.mouse.ButtonEvent = namedtuple("ButtonEvent", "event_type button")
        modules = patch.dict(sys.modules, keyboard=self.keyboard, mouse=self.mouse)
        modules.start()
        self.addCleanup(modules.stop)
        self.manager = HotkeyManager()
        self.addCleanup(self.manager.close)

    def test_duplicate_shortcuts_are_rejected_before_registration(self):
        with self.assertRaises(ValueError):
            self.manager.bind(Mock(), "Ctrl + F1", "f1+ctrl", "esc")
        self.keyboard.add_hotkey.assert_not_called()

    def test_switch_reuses_hooks_and_detaches_old_target(self):
        first, second = Mock(), Mock()
        self.manager.bind(first, "F1", "mouse.left", "esc")
        start = self.keyboard.add_hotkey.call_args_list[0][0][1]
        mouse = self.mouse.hook.call_args[0][0]
        start()
        first.start.assert_called_once_with()
        self.manager.detach(first)
        start()
        self.manager.bind(second, "f1", "mouse.left", "esc")
        start()
        first.start.assert_called_once_with()
        second.start.assert_called_once_with()
        self.assertEqual(self.keyboard.add_hotkey.call_count, 2)
        self.mouse.hook.assert_called_once()
        mouse(self.mouse.ButtonEvent("down", "left"))
        mouse(self.mouse.ButtonEvent("up", "right"))
        second.pause.assert_not_called()
        mouse(self.mouse.ButtonEvent("up", "left"))
        second.pause.assert_called_once_with()
        stopped = threading.Event()
        second.stop.side_effect = stopped.set
        self.keyboard.add_hotkey.call_args[0][1]()
        self.assertTrue(stopped.wait(1))
        self.manager.close()
        self.manager.close()
        self.mouse.unhook.assert_called_once_with(mouse)
        self.assertEqual(self.keyboard.remove_hotkey.call_count, 2)

    def test_rebind_removes_previous_keys_and_rolls_back_on_failure(self):
        runner = ScriptRunner("f1", None, None, "test", hotkeys=self.manager)
        runner.stop()
        self.keyboard.remove_hotkey.assert_not_called()
        self.keyboard.add_hotkey.side_effect = ["handle", ValueError("invalid key")]
        with self.assertRaises(ValueError):
            ScriptRunner("f2", "invalid", None, "test", hotkeys=self.manager)
        self.assertEqual(self.keyboard.remove_hotkey.call_count, 2)
        self.keyboard.remove_hotkey.assert_called_with("handle")

    def test_standalone_runner_releases_its_own_hooks(self):
        runner = ScriptRunner("f1", None, None, "test")
        runner.stop()
        self.keyboard.remove_hotkey.assert_called_once()
