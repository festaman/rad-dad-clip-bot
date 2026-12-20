"""Select compatible Python and prepare a private runtime without replacing other installs."""
from __future__ import annotations

import argparse
from app_paths import VERSION
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNTIME_NAME = ".bot_runtime"
PROBE = (
    "import json,os,sys,tkinter,venv; print(json.dumps({'executable':os.path.abspath(sys.executable),"
    "'version':list(sys.version_info[:2]),'bits':64 if sys.maxsize>2**32 else 32}))"
)
IMPORT_CHECK = "import tkinter,websocket,cv2,numpy,PIL,sounddevice,vosk"
HELP = (
    "The bot needs standard 64-bit Python 3.12 for its audio and vision packages.\n"
    "Keep your newer Python installed. In Command Prompt, run: py install 3.12\n"
    "Then run SETUP_AND_START.bat again.\n"
    "If py install is unavailable, install the Python install manager from\n"
    "https://www.python.org/downloads/ and reopen Command Prompt.\n"
    "A classic 64-bit installer is also available at\n"
    "https://www.python.org/downloads/release/python-31210/\n"
    "Choose Add python.exe to PATH and install the launcher if using that installer."
)


def runtime_python(directory):
    return Path(directory) / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def probe_runtime(command):
    """Reject missing, incompatible and nonzero-exit runtimes, including Windows HRESULTs."""
    try:
        result = subprocess.run(list(command) + ["-c", PROBE], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=20)
        if result.returncode != 0:
            return None
        info = json.loads(result.stdout.strip().splitlines()[-1])
        if info.get("version") != [3, 12] or info.get("bits") != 64:
            return None
        executable = info.get("executable")
        if not isinstance(executable, str) or not Path(executable).is_file():
            return None
        return executable
    except (OSError, subprocess.SubprocessError, ValueError, IndexError, AttributeError):
        return None


def find_runtime():
    candidates = [[sys.executable], ["py", "-3.12"], ["python3.12"], ["python"]]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append([str(Path(local) / "Programs/Python/Python312/python.exe")])
    for command in candidates:
        executable = probe_runtime(command)
        if executable:
            return executable
    return None


def find_manager():
    """Avoid mistaking the old py launcher for the new install manager."""
    for name in ("pymanager", "py"):
        command = shutil.which(name)
        if not command:
            continue
        try:
            result = subprocess.run([command, "help", "install"], capture_output=True,
                                    text=True, encoding="utf-8", errors="replace", timeout=15)
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0 and "install" in result.stdout.lower():
            return command
    return None


def compatible_python():
    executable = find_runtime()
    if executable:
        return executable
    manager = find_manager()
    if not manager:
        raise RuntimeError(HELP)
    print("Adding a compatible Python 3.12 alongside your existing Python...", flush=True)
    subprocess.run([manager, "install", "3.12"], check=True)
    executable = probe_runtime([manager, "-V:3.12"])
    if not executable:
        raise RuntimeError("Python installation did not produce a usable 64-bit 3.12 runtime.\n" + HELP)
    return executable


def prepare_runtime(root=ROOT):
    root = Path(root)
    target = root / RUNTIME_NAME
    executable = probe_runtime([str(runtime_python(target))])
    if executable:
        return executable
    base = compatible_python()
    if target.exists():
        backup = root / (RUNTIME_NAME + "-backup-" + str(time.time_ns()))
        target.rename(backup)
        print("Preserved an unusable old runtime as " + backup.name, flush=True)
    print("Creating the bot's private Python environment...", flush=True)
    subprocess.run([base, "-m", "venv", str(target)], check=True)
    executable = probe_runtime([str(runtime_python(target))])
    if not executable:
        raise RuntimeError("The private runtime was not created correctly. Setup stopped before installing packages.")
    return executable


def check_dependencies(executable):
    subprocess.run([executable, "-c", IMPORT_CHECK], check=True)


def run(mode, root=ROOT):
    root = Path(root)
    if mode == "setup":
        executable = prepare_runtime(root)
        subprocess.run([executable, str(root / "bootstrap.py")], check=True, cwd=root)
        check_dependencies(executable)
    else:
        executable = probe_runtime([str(runtime_python(root / RUNTIME_NAME))])
        if not executable:
            raise RuntimeError("Run SETUP_AND_START.bat first. The bot's private Python environment is missing or unusable.")
        check_dependencies(executable)
    if mode == "check":
        print("OK: compatible private Python and all bot packages are available.", flush=True)
        model = root / "models/vosk-model-small-en-us-0.15/am"
        if not model.is_dir():
            print("Voice model is missing. Run SETUP_AND_START.bat to enable voice.", flush=True)
            return 1
        print("OK: local English voice model is available.", flush=True)
        return 0
    print(f"Opening Rad Dad Clip Bot {VERSION}...", flush=True)
    subprocess.run([executable, str(root / "app.py")], check=True, cwd=root)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--setup", action="store_true")
    modes.add_argument("--start", action="store_true")
    modes.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    mode = "setup" if args.setup else "check" if args.check else "start"
    try:
        return run(mode)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print("\nSetup/startup stopped: " + str(error), file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
