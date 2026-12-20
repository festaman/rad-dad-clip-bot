"""Windowed Windows entry point and after-exit installer helper."""
import ctypes
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

from app_paths import APP_MUTEX, DATA, FROZEN, UPDATE_CACHE


def install_after_exit(parent, filename):
    from updates import verified
    path = Path(filename).resolve()
    if path.parent != UPDATE_CACHE.resolve() or not path.name.startswith("RadDadClipBot-Setup-"):
        raise ValueError("Installer is outside the bot's update folder.")
    expected = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    if not verified(path, expected):
        raise ValueError("Installer verification failed.")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_uint]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    process = kernel.OpenProcess(0x00100000, False, parent)
    if process:
        try:
            if kernel.WaitForSingleObject(process, 60000) != 0:
                return
        finally:
            kernel.CloseHandle(process)
    subprocess.Popen([str(path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RESTARTBOT=1"],
                     cwd=path.parent)


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    from logging.handlers import RotatingFileHandler
    logging.basicConfig(level=logging.INFO, handlers=[RotatingFileHandler(
        DATA / "desktop.log", maxBytes=1024 * 1024, backupCount=2, encoding="utf-8")])
    # Windowed Python has no stdout/stderr; libraries can still write to them.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w"))
    try:
        if sys.argv[1:] == ["--self-test"]:
            import tkinter
            import cv2, numpy, PIL, websocket, sounddevice, vosk
            from app import App
            root = tkinter.Tk()
            root.withdraw()
            root.update()
            root.destroy()
            return
        if len(sys.argv) == 4 and sys.argv[1] == "--apply-update":
            install_after_exit(int(sys.argv[2]), sys.argv[3])
            return
        mutex = None
        if os.name == "nt":
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
            kernel.CreateMutexW.restype = ctypes.c_void_p
            kernel.CloseHandle.argtypes = [ctypes.c_void_p]
            mutex = kernel.CreateMutexW(None, False, APP_MUTEX)
            if not mutex:
                raise ctypes.WinError(ctypes.get_last_error())
            if ctypes.get_last_error() == 183:
                kernel.CloseHandle(mutex)
                ctypes.windll.user32.MessageBoxW(None, "The bot is already open. Check your taskbar.",
                                                "Rad Dad Clip Bot", 0x40)
                return
        try:
            from app import App
            App().mainloop()
        finally:
            if mutex:
                kernel.CloseHandle(mutex)
    except Exception:
        logging.exception("Desktop startup failed")
        if sys.argv[1:] == ["--self-test"]:
            raise SystemExit(1)
        if os.name == "nt":
            ctypes.windll.user32.MessageBoxW(None, f"The bot could not start. Details are in:\n{DATA / 'desktop.log'}",
                                           "Rad Dad Clip Bot", 0x10)
        else:
            raise


if __name__ == "__main__":
    main()
