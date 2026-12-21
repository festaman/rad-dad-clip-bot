"""Saved Windows shortcuts and a thread-owned RegisterHotKey listener."""
from __future__ import annotations

import ctypes
import os
import queue
import threading
from ctypes import wintypes
from dataclasses import dataclass

WM_HOTKEY = 0x0312
PM_REMOVE = 1
HOTKEY_ID = 0x5244
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 1, 2, 4, 0x4000
MODIFIERS = MOD_ALT | MOD_CONTROL | MOD_NOREPEAT
VK_F10 = 0x79
LABEL = "Ctrl + Alt + F10"
DEFAULT_HOTKEYS = {"clip": "Ctrl+Alt+F10", "potg": "Ctrl+Alt+F11", "victory": "Ctrl+Alt+F9",
                   "teach": "F13"}
ACTION_TITLES = {"clip": "Clip", "potg": "Play of the Game", "victory": "Victory Royale",
                 "teach": "Teach screen trigger"}
# Retained for older integrations; registration now uses the saved mapping below.
BINDINGS = {
    HOTKEY_ID: ("clip", VK_F10, "CLIP", LABEL),
    HOTKEY_ID + 1: ("potg", 0x7A, "PLAY OF THE GAME", "Ctrl + Alt + F11"),
    HOTKEY_ID + 2: ("victory", 0x78, "VICTORY ROYALE", "Ctrl + Alt + F9"),
    HOTKEY_ID + 3: ("teach", 0x7C, "TEACH SCREEN TRIGGER", "F13"),
}
KEY_NAMES = {**{n: chr(n) for n in range(0x30, 0x3A)},
             **{n: chr(n) for n in range(0x41, 0x5B)},
             **{0x6F + n: f"F{n}" for n in range(1, 25)},
             **{0x60 + n: f"Num{n}" for n in range(10)},
             0x08: "Backspace", 0x0D: "Enter", 0x20: "Space", 0x21: "PageUp",
             0x22: "PageDown", 0x23: "End", 0x24: "Home", 0x25: "Left",
             0x26: "Up", 0x27: "Right", 0x28: "Down", 0x2D: "Insert", 0x2E: "Delete"}
NAME_KEYS = {name.casefold(): vk for vk, name in KEY_NAMES.items()}
NAME_KEYS.update({"return": 0x0D, "pgup": 0x21, "pgdn": 0x22, "del": 0x2E, "ins": 0x2D})
MODIFIER_KEYS = {0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}


@dataclass(frozen=True)
class Shortcut:
    modifiers: int
    key: int

    def __post_init__(self):
        if self.modifiers & ~(MOD_ALT | MOD_CONTROL | MOD_SHIFT):
            raise ValueError("Use Ctrl, Alt or Shift. Windows-key shortcuts are reserved for Windows.")
        if self.key not in KEY_NAMES:
            raise ValueError("Choose a letter, number, function key, arrow, or navigation key.")
        if self.key == 0x7B:
            raise ValueError("F12 is reserved by Windows. Choose another key.")
        if not (self.modifiers & (MOD_CONTROL | MOD_ALT)) and not 0x70 <= self.key <= 0x87:
            raise ValueError("Include Ctrl or Alt, or choose a function key such as F10.")
        if self.modifiers == MOD_ALT and self.key == 0x73:
            raise ValueError("Alt+F4 closes windows. Choose another shortcut.")
        if self.modifiers == (MOD_CONTROL | MOD_ALT) and self.key == 0x2E:
            raise ValueError("Ctrl+Alt+Delete is reserved by Windows. Choose another shortcut.")

    @property
    def text(self):
        parts = [name for bit, name in ((MOD_CONTROL, "Ctrl"), (MOD_ALT, "Alt"), (MOD_SHIFT, "Shift"))
                 if self.modifiers & bit]
        return "+".join(parts + [KEY_NAMES[self.key]])


def parse_shortcut(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Enter a shortcut or use Capture.")
    parts = [part.strip().casefold() for part in text.split("+")]
    modifiers = 0
    aliases = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT,
               "option": MOD_ALT, "shift": MOD_SHIFT}
    for part in parts[:-1]:
        if part not in aliases:
            raise ValueError("Use Ctrl, Alt or Shift followed by one key, for example Ctrl+Alt+F10.")
        bit = aliases[part]
        if modifiers & bit:
            raise ValueError("Use each modifier only once.")
        modifiers |= bit
    if parts[-1] not in NAME_KEYS:
        raise ValueError("Choose a letter, number, function key, arrow, or navigation key.")
    return Shortcut(modifiers, NAME_KEYS[parts[-1]])


def normalize_hotkeys(values=None):
    if values is None:
        values = DEFAULT_HOTKEYS
    if not isinstance(values, dict):
        raise ValueError("Hotkeys must be an object containing the button shortcuts.")
    values = dict(values)
    if "teach" not in values:
        # An upgrade must not reset a user's existing three custom shortcuts.
        used = {parse_shortcut(values.get(action, default)).text
                for action, default in DEFAULT_HOTKEYS.items() if action != "teach"}
        candidates = [f"F{n}" for n in range(13, 25)]
        values["teach"] = next(text for text in candidates if text not in used)
    result, used = {}, {}
    for action in DEFAULT_HOTKEYS:
        shortcut = parse_shortcut(values.get(action, DEFAULT_HOTKEYS[action]))
        if shortcut in used:
            raise ValueError(f"{ACTION_TITLES[action]} and {ACTION_TITLES[used[shortcut]]} need different shortcuts.")
        used[shortcut] = action
        result[action] = shortcut.text
    return result


class WindowsKeyboard:
    """Read physical modifiers while the focused capture window handles a keypress."""
    def __init__(self, api=None):
        if api is None:
            if os.name != "nt":
                raise OSError("Capture is available on Windows. You can also type a shortcut in its field.")
            api = ctypes.WinDLL("user32", use_last_error=True)
            api.GetAsyncKeyState.argtypes = [ctypes.c_int]
            api.GetAsyncKeyState.restype = wintypes.SHORT
        self.api = api

    def down(self, key):
        # The low 'pressed since last call' bit is deliberately ignored.
        return bool(self.api.GetAsyncKeyState(key) & 0x8000)

    def shortcut(self, key):
        if key in MODIFIER_KEYS:
            return None
        if self.down(0x5B) or self.down(0x5C):
            raise ValueError("Windows-key shortcuts are reserved. Use Ctrl, Alt or Shift instead.")
        modifiers = sum(bit for vk, bit in ((0x11, MOD_CONTROL), (0x12, MOD_ALT), (0x10, MOD_SHIFT))
                        if self.down(vk))
        return Shortcut(modifiers, key)

    def held(self, shortcut=None):
        keys = [0x10, 0x11, 0x12, 0x5B, 0x5C]
        if shortcut:
            keys.append(shortcut.key)
        return any(self.down(key) for key in keys)


class Hotkey(threading.Thread):
    def __init__(self, trigger, log, api=None, *, bindings=None, status=None):
        super().__init__(daemon=True)
        self.trigger, self.log, self.api = trigger, log, api
        self.bindings = normalize_hotkeys(bindings)
        self.status = status or (lambda action, label, state: None)
        self.stop_event = threading.Event()
        self.muted = threading.Event()
        self.control = queue.Queue()

    def pause(self):
        """Mute immediately; acknowledge after the owning thread unregisters every key."""
        self.muted.set()
        done = threading.Event()
        self.control.put(("pause", None, done))
        if not self.is_alive():
            done.set()
        return done

    def resume(self):
        self.control.put(("resume", None, None))

    def reconfigure(self, bindings):
        # Reject duplicates/invalid input before touching an active registration.
        self.control.put(("apply", normalize_hotkeys(bindings), None))

    def run(self):
        registered = {}
        paused = False

        def unregister():
            for identity in list(registered):
                self.api.UnregisterHotKey(None, identity)
                registered.pop(identity)

        def drain_hotkeys():
            for _ in range(256):
                if not self.api.PeekMessageW(ctypes.byref(message), None, WM_HOTKEY, WM_HOTKEY, PM_REMOVE):
                    break

        def register():
            for index, (action, text) in enumerate(self.bindings.items()):
                if self.stop_event.is_set():
                    break
                shortcut = parse_shortcut(text)
                identity = HOTKEY_ID + index
                if not self.api.RegisterHotKey(None, identity, shortcut.modifiers | MOD_NOREPEAT, shortcut.key):
                    self.log(f"HOTKEY OFF: {ACTION_TITLES[action].upper()} ({text}) could not be registered; another app may use it.")
                    self.status(action, text, "Unavailable — choose another shortcut")
                    continue
                registered[identity] = action
                self.log(f"HOTKEY READY: {ACTION_TITLES[action].upper()} — {text}.")
                self.status(action, text, "Ready")

        try:
            if self.api is None:
                if os.name != "nt":
                    self.log("HOTKEY OFF: the global Stream Deck shortcut requires Windows.")
                    for action, text in self.bindings.items():
                        self.status(action, text, "Windows required")
                    return
                self.api = ctypes.WinDLL("user32", use_last_error=True)
                self.api.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
                self.api.RegisterHotKey.restype = wintypes.BOOL
                self.api.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
                self.api.UnregisterHotKey.restype = wintypes.BOOL
                self.api.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                                 ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
                self.api.PeekMessageW.restype = wintypes.BOOL
            if self.stop_event.is_set():
                return
            message = wintypes.MSG()
            self.api.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
            register()
            if not registered:
                return
            while not self.stop_event.is_set():
                for _ in range(20):
                    try:
                        operation, value, done = self.control.get_nowait()
                    except queue.Empty:
                        break
                    if operation == "pause":
                        paused = True
                        unregister()
                        for action, text in self.bindings.items():
                            self.status(action, text, "Paused for capture")
                    elif operation == "apply":
                        self.bindings = value
                        if not paused:
                            unregister()
                            drain_hotkeys()
                            register()
                    elif operation == "resume":
                        if paused:
                            paused = False
                            # Drop WM_HOTKEY messages queued before the capture pause.
                            drain_hotkeys()
                            register()
                        self.muted.clear()
                    if done:
                        done.set()
                if not registered and not paused:
                    return
                for _ in range(32):
                    if not self.api.PeekMessageW(ctypes.byref(message), None, 0, 0, PM_REMOVE):
                        break
                    if message.message == WM_HOTKEY and message.wParam in registered and not self.muted.is_set():
                        self.trigger(registered[message.wParam])
                        if self.stop_event.is_set():
                            break
                self.stop_event.wait(.025)
        except Exception as error:
            self.log(f"HOTKEY OFF: {error}")
            for action, text in self.bindings.items():
                self.status(action, text, "Stopped — apply hotkeys to retry")
        finally:
            if registered:
                unregister()
            # Never leave a capture popup waiting after its listener exits.
            while not self.control.empty():
                _, _, done = self.control.get_nowait()
                if done:
                    done.set()

    def stop(self):
        self.muted.set()
        self.stop_event.set()
