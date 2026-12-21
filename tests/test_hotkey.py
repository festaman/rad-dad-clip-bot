import ctypes
import sys
import threading
import time
import unittest
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hotkey import BINDINGS, HOTKEY_ID, MODIFIERS, PM_REMOVE, VK_F10, WM_HOTKEY, Hotkey
from hotkey import DEFAULT_HOTKEYS, Shortcut, WindowsKeyboard, normalize_hotkeys, parse_shortcut


class FakeUser32:
    def __init__(self, success=True, messages=None, fail_keys=None):
        self.success = success
        self.messages = list(messages or [])
        self.registered = []
        self.unregistered = []
        self.fail_keys = set(fail_keys or [])
        self.owner_threads = []

    def RegisterHotKey(self, window, identity, modifiers, key):
        self.owner_threads.append(threading.get_ident())
        self.registered.append((window, identity, modifiers, key))
        return self.success and key not in self.fail_keys

    def UnregisterHotKey(self, window, identity):
        self.owner_threads.append(threading.get_ident())
        self.unregistered.append((window, identity))
        return True

    def PeekMessageW(self, pointer, window, first, last, flags):
        if flags != PM_REMOVE or not self.messages:
            return False
        index = next((i for i, (kind, _) in enumerate(self.messages)
                      if not first or first <= kind <= last), None)
        if index is None:
            return False
        kind, identity = self.messages.pop(index)
        message = ctypes.cast(pointer, ctypes.POINTER(wintypes.MSG)).contents
        message.message = kind
        message.wParam = identity
        return True


class GlobalHotkey(unittest.TestCase):
    def test_stream_deck_shortcut_fires_once_and_releases_registration(self):
        calls, logs = [], []
        api = FakeUser32(messages=[(WM_HOTKEY, HOTKEY_ID)])
        listener = None
        def trigger(action):
            calls.append(action)
            listener.stop()
        listener = Hotkey(trigger, logs.append, api)
        listener.run()
        self.assertEqual(calls, ["clip"])
        self.assertEqual(api.registered, [(None, HOTKEY_ID, 0x4003, 0x79), (None, HOTKEY_ID+1, 0x4003, 0x7A),
                                          (None, HOTKEY_ID+2, 0x4003, 0x78), (None, HOTKEY_ID+3, 0x4000, 0x7C)])
        self.assertTrue(MODIFIERS & 0x4000)
        self.assertEqual(api.unregistered, [(None, key) for key in BINDINGS])
        self.assertTrue(any("HOTKEY READY" in text for text in logs))

    def test_registration_conflict_is_reported_without_triggering(self):
        calls, logs = [], []
        api = FakeUser32(success=False)
        listener = Hotkey(lambda action: calls.append(action), logs.append, api)
        listener.run()
        self.assertEqual(calls, [])
        self.assertEqual(api.unregistered, [])
        self.assertTrue(any("could not be registered" in text for text in logs))

    def test_unrelated_windows_messages_are_ignored(self):
        calls = []
        api = FakeUser32(messages=[(WM_HOTKEY, HOTKEY_ID+100), (0x0200, HOTKEY_ID), (WM_HOTKEY, HOTKEY_ID)])
        listener = None
        def trigger(action):
            calls.append(action)
            listener.stop()
        listener = Hotkey(trigger, lambda text: None, api)
        listener.run()
        self.assertEqual(calls, ["clip"])

    def test_stop_releases_the_shortcut_while_idle(self):
        api = FakeUser32()
        listener = None
        def log(text):
            if "HOTKEY READY" in text:
                listener.stop()
        listener = Hotkey(lambda action: None, log, api)
        listener.run()
        self.assertEqual(api.unregistered, [(None, HOTKEY_ID)])

    def test_stop_before_start_never_registers(self):
        api = FakeUser32()
        listener = Hotkey(lambda action: None, lambda text: None, api)
        listener.stop()
        listener.run()
        self.assertEqual(api.registered, [])

    def test_callback_error_still_releases_the_shortcut(self):
        logs = []
        api = FakeUser32(messages=[(WM_HOTKEY, HOTKEY_ID)])
        def trigger(action):
            raise RuntimeError("test callback failure")
        Hotkey(trigger, logs.append, api).run()
        self.assertEqual(api.unregistered, [(None, key) for key in BINDINGS])
        self.assertTrue(any("test callback failure" in text for text in logs))

    def test_four_buttons_dispatch_distinct_actions(self):
        calls = []
        api = FakeUser32(messages=[(WM_HOTKEY, key) for key in BINDINGS])
        listener = None
        def trigger(action):
            calls.append(action)
            if len(calls) == 4:
                listener.stop()
        listener = Hotkey(trigger, lambda text: None, api)
        listener.run()
        self.assertEqual(calls, ["clip", "potg", "victory", "teach"])
        self.assertEqual(len(api.unregistered), 4)

    def test_one_shortcut_conflict_preserves_the_other_buttons(self):
        calls, logs = [], []
        api = FakeUser32(messages=[(WM_HOTKEY, HOTKEY_ID+1), (WM_HOTKEY, HOTKEY_ID+2)], fail_keys={0x7A})
        listener = None
        def trigger(action):
            calls.append(action)
            listener.stop()
        listener = Hotkey(trigger, logs.append, api)
        listener.run()
        self.assertEqual(calls, ["victory"])
        self.assertEqual(api.unregistered, [(None, HOTKEY_ID), (None, HOTKEY_ID+2), (None, HOTKEY_ID+3)])
        self.assertTrue(any("PLAY OF THE GAME" in text and "HOTKEY OFF" in text for text in logs))

    def test_custom_bindings_register_their_own_modifier_masks(self):
        api = FakeUser32(messages=[(WM_HOTKEY, HOTKEY_ID)])
        listener = None
        def trigger(action):
            listener.stop()
        listener = Hotkey(trigger, lambda text: None, api, bindings={
            "clip": "Ctrl+Shift+K", "potg": "Alt+F8", "victory": "F14"})
        listener.run()
        self.assertEqual([(m, k) for _, _, m, k in api.registered],
                         [(0x4006, 0x4B), (0x4001, 0x77), (0x4000, 0x7D), (0x4000, 0x7C)])

    def test_pause_capture_apply_resume_keeps_registration_on_its_owner_thread(self):
        api = FakeUser32()
        statuses, calls = [], []
        ready = threading.Event()
        def status(action, label, state):
            statuses.append((action, label, state))
            if action == "teach" and state == "Ready":
                ready.set()
        listener = None
        def trigger(action):
            calls.append(action)
            listener.stop()
        listener = Hotkey(trigger, lambda text: None, api, status=status)
        listener.start()
        try:
            self.assertTrue(ready.wait(1))
            ready.clear()
            paused = listener.pause()
            self.assertTrue(paused.wait(1))
            self.assertEqual(len(api.unregistered), 4)
            # A message already queued before capture must never turn into a clip.
            api.messages.append((WM_HOTKEY, HOTKEY_ID))
            listener.reconfigure({"clip": "Ctrl+Shift+K", "potg": "Alt+F8", "victory": "F14"})
            listener.resume()
            self.assertTrue(ready.wait(1))
            self.assertEqual(calls, [])
            self.assertEqual(api.registered[-4][2:], (0x4006, 0x4B))
            api.messages.append((WM_HOTKEY, HOTKEY_ID + 1))
            listener.join(timeout=1)
            self.assertEqual(calls, ["potg"])
            self.assertEqual(set(api.owner_threads), {listener.ident})
        finally:
            listener.stop()
            listener.join(timeout=1)

    def test_cancel_capture_resumes_unchanged_shortcuts(self):
        api = FakeUser32()
        ready = threading.Event()
        listener = Hotkey(lambda action: None, lambda text: None, api,
                          status=lambda a, k, s: ready.set() if a == "teach" and s == "Ready" else None)
        listener.start()
        try:
            self.assertTrue(ready.wait(1)); ready.clear()
            self.assertTrue(listener.pause().wait(1))
            listener.resume()
            self.assertTrue(ready.wait(1))
            self.assertEqual(api.registered[:4], api.registered[4:])
        finally:
            listener.stop(); listener.join(timeout=1)

    def test_duplicate_edit_does_not_touch_running_shortcuts(self):
        api = FakeUser32()
        listener = Hotkey(lambda action: None, lambda text: None, api)
        with self.assertRaisesRegex(ValueError, "different shortcuts"):
            listener.reconfigure({"clip": "Alt+Ctrl+F9"})
        self.assertTrue(listener.control.empty())
        self.assertEqual(listener.bindings, DEFAULT_HOTKEYS)


class ShortcutCapture(unittest.TestCase):
    def test_parse_normalizes_case_spacing_modifier_order_and_aliases(self):
        self.assertEqual(parse_shortcut(" shift + ALT + control + k ").text, "Ctrl+Alt+Shift+K")
        self.assertEqual(parse_shortcut("ctrl+pgdn"), Shortcut(2, 0x22))
        self.assertEqual(parse_shortcut("F24"), Shortcut(0, 0x87))

    def test_invalid_or_reserved_shortcuts_are_rejected(self):
        for text in ("", "Ctrl", "Ctrl+Ctrl+K", "Ctrl+Alt+", "Shift+K", "K", "Ctrl+F12",
                     "Win+K", "Alt+F4", "Ctrl+Alt+Delete", "Ctrl+F25"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_shortcut(text)

    def test_duplicates_are_caught_after_normalizing(self):
        with self.assertRaisesRegex(ValueError, "different shortcuts"):
            normalize_hotkeys({"clip": "Alt + Ctrl + f9"})

    def test_physical_capture_uses_current_key_state_not_historical_low_bit(self):
        class Keys:
            values = {0x11: -32768, 0x12: -32768, 0x10: 1}
            def GetAsyncKeyState(self, key):
                return self.values.get(key, 0)
        keys = Keys()
        keyboard = WindowsKeyboard(keys)
        self.assertEqual(keyboard.shortcut(0x79).text, "Ctrl+Alt+F10")
        self.assertIsNone(keyboard.shortcut(0x11))
        self.assertTrue(keyboard.held(parse_shortcut("Ctrl+Alt+F10")))
        keys.values.clear()
        self.assertFalse(keyboard.held(parse_shortcut("Ctrl+Alt+F10")))
        keys.values[0x79] = -32768
        self.assertTrue(keyboard.held(parse_shortcut("Ctrl+Alt+F10")))

    def test_windows_key_is_rejected_during_capture(self):
        class Keys:
            def GetAsyncKeyState(self, key):
                return -32768 if key == 0x5B else 0
        with self.assertRaisesRegex(ValueError, "Windows-key"):
            WindowsKeyboard(Keys()).shortcut(0x4B)


if __name__ == "__main__":
    unittest.main()
