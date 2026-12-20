"""Encrypt OBS passwords with Windows DPAPI for this Windows user only."""
import ctypes
import hashlib
import os
from ctypes import wintypes
from pathlib import Path


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _transform(value, protect):
    if os.name != "nt":
        raise OSError("Remembering passwords requires Windows; no plaintext password was saved.")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    buffer = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
    source, result = Blob(len(value), buffer), Blob()
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if protect:
        fn = crypt.CryptProtectData
        fn.argtypes = [ctypes.POINTER(Blob), wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p,
                       ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
        ok = fn(ctypes.byref(source), "Rad Dad OBS password", None, None, None, 1, ctypes.byref(result))
    else:
        fn = crypt.CryptUnprotectData
        fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                       ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
        ok = fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result))
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel.LocalFree(result.data)


class PasswordStore:
    def __init__(self, directory):
        self.directory = Path(directory)

    def path(self, host, port):
        endpoint = f"{host.strip().lower()}:{int(port)}".encode()
        return self.directory / (hashlib.sha256(endpoint).hexdigest() + ".dpapi")

    def read(self, host, port):
        path = self.path(host, port)
        return _transform(path.read_bytes(), False).decode("utf-8") if path.exists() else None

    def write(self, host, port, password):
        encrypted = _transform(password.encode("utf-8"), True)
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.path(host, port)
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(encrypted)
        temporary.replace(path)

    def forget(self, host, port):
        self.path(host, port).unlink(missing_ok=True)
