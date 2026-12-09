"""Capture and save behavior with fake key state; no Windows desktop is assumed."""
import copy
import json
import queue
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import App, DEFAULTS
from hotkey import DEFAULT_HOTKEYS, WindowsKeyboard, normalize_hotkeys
from hotkey_capture import CaptureWindow


class Variable:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class KeyState:
    def __init__(self):
        self.keys = {}

    def GetAsyncKeyState(self, key):
        return self.keys.get(key, 0)


def capture_model(on_choose):
    # Exercise the actual event/use/cancel methods without manufacturing a desktop.
    window = CaptureWindow.__new__(CaptureWindow)
    keys = KeyState()
    window.keyboard = WindowsKeyboard(keys)
    window.on_choose = on_choose
    window.candidate = None
    window.ready, window.closing = True, False
    window.preview, window.message = Variable(""), Variable("")
    window.use_button = SimpleNamespace(configure=Mock())
    window.listener = SimpleNamespace(resume=Mock())
    window.capture_tag = "test.capture"
    window.unbind_class, window.grab_release, window.destroy = Mock(), Mock(), Mock()
    window.after = Mock()
    return window, keys


class CaptureBehavior(unittest.TestCase):
    def test_capture_releases_keys_before_choosing_and_resuming(self):
        chosen = []
        window, keys = capture_model(chosen.append)
        keys.keys = {0x11: -32768, 0x12: -32768, 0x79: -32768}
        window.keypress(SimpleNamespace(keysym="F10", keycode=0x79))
        self.assertEqual(window.preview.get(), "Ctrl+Alt+F10")
        window.use()
        self.assertEqual(chosen, [])
        window.listener.resume.assert_not_called()
        keys.keys.clear()
        window.use()
        self.assertEqual(chosen, ["Ctrl+Alt+F10"])
        window.listener.resume.assert_called_once()
        window.destroy.assert_called_once()

    def test_escape_cancels_without_replacing_the_existing_mapping(self):
        chosen = []
        window, _ = capture_model(chosen.append)
        self.assertEqual(window.keypress(SimpleNamespace(keysym="Escape", keycode=0x1B)), "break")
        self.assertEqual(chosen, [])
        window.listener.resume.assert_called_once()

    def test_cancel_waits_for_held_keys_before_resuming(self):
        window, keys = capture_model(Mock())
        keys.keys[0x11] = -32768
        window.cancel()
        window.listener.resume.assert_not_called()
        window.after.assert_called_once()
        keys.keys.clear()
        window.finish()
        window.listener.resume.assert_called_once()

    def test_invalid_capture_cannot_accidentally_accept_an_earlier_candidate(self):
        chosen = Mock()
        window, keys = capture_model(chosen)
        window.keypress(SimpleNamespace(keysym="F10", keycode=0x79))
        self.assertIsNotNone(window.candidate)
        window.keypress(SimpleNamespace(keysym="F12", keycode=0x7B))
        self.assertIsNone(window.candidate)
        window.use()
        chosen.assert_not_called()

    def test_duplicate_choice_keeps_capture_open_and_does_not_apply(self):
        values = dict(DEFAULT_HOTKEYS)
        def choose(text):
            normalize_hotkeys(dict(values, clip=text))
        window, keys = capture_model(choose)
        keys.keys = {0x11: -32768, 0x12: -32768}
        window.keypress(SimpleNamespace(keysym="F9", keycode=0x78))
        keys.keys.clear()
        window.use()
        self.assertIn("different shortcuts", window.message.get())
        window.listener.resume.assert_not_called()
        window.destroy.assert_not_called()


def app_model():
    app = App.__new__(App)
    app.config = copy.deepcopy(DEFAULTS)
    app.hotkey_vars = {a: Variable(k) for a, k in DEFAULT_HOTKEYS.items()}
    app.hotkey_enabled = Variable(True)
    app.hotkey_status = {a: Variable("") for a in DEFAULT_HOTKEYS}
    app.hotkey_notice = Variable("")
    app.connected = True
    app.engine = SimpleNamespace(is_alive=lambda: True, commands=queue.Queue())
    app.log = Mock()
    return app


class HotkeySettingsBehavior(unittest.TestCase):
    def test_apply_writes_settings_then_sends_the_live_update(self):
        app = app_model()
        app.hotkey_vars["clip"].set("Shift + Ctrl + K")
        with tempfile.TemporaryDirectory() as directory, patch("app.DATA", Path(directory)):
            self.assertTrue(app.apply_hotkeys())
            saved = json.loads((Path(directory)/"settings.json").read_text())
        self.assertEqual(saved["hotkeys"]["clip"], "Ctrl+Shift+K")
        self.assertEqual(app.hotkey_vars["clip"].get(), "Ctrl+Shift+K")
        kind, (enabled, bindings) = app.engine.commands.get_nowait()
        self.assertEqual(kind, "hotkeys")
        self.assertTrue(enabled)
        self.assertEqual(bindings, saved["hotkeys"])

    def test_duplicate_shortcut_does_not_write_or_send_an_update(self):
        app = app_model()
        before = copy.deepcopy(app.config)
        app.hotkey_vars["clip"].set(DEFAULT_HOTKEYS["victory"])
        with patch("app.save_json") as save, patch("app.messagebox.showerror") as error:
            self.assertFalse(app.apply_hotkeys())
        save.assert_not_called()
        error.assert_called_once()
        self.assertEqual(app.config, before)
        self.assertTrue(app.engine.commands.empty())

    def test_failed_save_does_not_replace_config_or_active_hotkeys(self):
        app = app_model()
        before = copy.deepcopy(app.config)
        app.hotkey_vars["clip"].set("Ctrl+Shift+K")
        with patch("app.save_json", side_effect=OSError("Disk full")), patch("app.messagebox.showerror"):
            self.assertFalse(app.apply_hotkeys())
        self.assertEqual(app.config, before)
        self.assertTrue(app.engine.commands.empty())

    def test_reset_populates_fields_without_saving_or_applying_until_requested(self):
        app = app_model()
        app.hotkey_vars["clip"].set("Ctrl+Shift+K")
        with patch("app.save_json") as save:
            app.reset_hotkeys()
        self.assertEqual(app.hotkey_vars["clip"].get(), DEFAULT_HOTKEYS["clip"])
        self.assertTrue(app.engine.commands.empty())
        save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
