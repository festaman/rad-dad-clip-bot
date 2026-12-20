"""Exercise the actual built EXE/installer on the Windows build runner."""
import json
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app_paths import VERSION


def run():
    exe = ROOT / "dist/RadDadClipBot/RadDadClipBot.exe"
    data = exe.read_bytes()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    assert data[pe:pe + 4] == b"PE\0\0"
    assert struct.unpack_from("<H", data, pe + 24 + 68)[0] == 2, "EXE must use GUI subsystem, with no console"
    subprocess.run([str(exe), "--self-test"], check=True, timeout=60)
    installer = ROOT / "dist/installer" / f"RadDadClipBot-Setup-{VERSION}.exe"
    state = Path(os.environ["LOCALAPPDATA"]) / "RadDadClipBot/data"
    state.mkdir(parents=True, exist_ok=True)
    settings = state / "settings.json"
    original = json.dumps({"host": "127.0.0.1", "potg_delay": 19, "auto_connect": False}).encode()
    settings.write_bytes(original)
    with tempfile.TemporaryDirectory(prefix="rad-dad-install-test-") as temporary:
        target = Path(temporary) / "App"
        command = [str(installer), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                   "/MERGETASKS=!desktopicon,!startup", f"/DIR={target}"]
        subprocess.run(command, check=True, timeout=120)
        installed = target / "RadDadClipBot.exe"
        assert installed.is_file()
        subprocess.run([str(installed), "--self-test"], check=True, timeout=60)
        subprocess.run(command, check=True, timeout=120)
        assert settings.read_bytes() == original, "Upgrade changed user settings"
        subprocess.run([str(target / "unins000.exe"), "/VERYSILENT", "/NORESTART"], check=True, timeout=120)
        assert settings.read_bytes() == original, "Uninstall removed user settings"
    print("PASS: GUI subsystem, packaged imports/Tk, silent installation, upgrade and uninstall data preservation")


if __name__ == "__main__":
    run()
