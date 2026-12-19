import sys
import threading
import unittest
from unittest.mock import Mock, patch

from pawclick.hotkeys import HotkeyManager


class HotkeyTests(unittest.TestCase):
    def test_duplicate_shortcuts_are_rejected_before_registration(self):
        manager = HotkeyManager()
        with self.assertRaises(ValueError):
            manager.bind(Mock(), "Ctrl + F1", "f1+ctrl", "esc")
        manager.close()

    def test_reuse_hooks_filter_injected_clicks_and_release(self):
        keyboard, mouse = Mock(), Mock()
        manager = HotkeyManager()
        self.addCleanup(manager.close)
        first, second = Mock(), Mock()
        with patch.dict(sys.modules, {"pynput.keyboard": keyboard, "pynput.mouse": mouse}):
            manager.bind(first, "F1", "mouse.left", "esc")
            manager.detach(first)
            manager.bind(second, "f1", "mouse.left", "esc")
        stopped = threading.Event()
        second.stop.side_effect = stopped.set
        keyboard.GlobalHotKeys.assert_called_once()
        bindings = keyboard.GlobalHotKeys.call_args.args[0]
        bindings["<f1>"]()
        click = mouse.Listener.call_args.kwargs["on_click"]
        button = Mock()
        button.name = "left"
        click(0, 0, button, True, False)
        click(0, 0, button, False, True)
        click(0, 0, button, False, False)
        bindings["<esc>"]()
        self.assertTrue(stopped.wait(2))
        first.start.assert_not_called()
        second.start.assert_called_once()
        second.pause.assert_called_once()
        manager.close()
        keyboard.GlobalHotKeys.return_value.stop.assert_called_once()
        mouse.Listener.return_value.stop.assert_called_once()
