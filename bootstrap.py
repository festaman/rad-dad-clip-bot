"""First-run dependency and speech-model installation; subsequent START.bat is offline."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from launch_bot import IMPORT_CHECK

ROOT = Path(__file__).resolve().parent
NAME = "vosk-model-small-en-us-0.15"
MODEL_URL = f"https://alphacephei.com/vosk/models/{NAME}.zip"


def ensure_model(root=ROOT, log=print):
    """Download only model data; usable from the installed, bundled application."""
    root = Path(root)
    target = root / "models" / NAME
    if (target / "am").is_dir():
        return
    log("Downloading the approximately 40 MB local English voice model…")
    (root / "models").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="clip-bot-model-") as temporary:
        temp = Path(temporary)
        request = urllib.request.Request(MODEL_URL, headers={"User-Agent": "RadDadClipBot/0.7"})
        with urllib.request.urlopen(request, timeout=30) as response, (temp / "model.zip").open("wb") as destination:
            size = 0
            while block := response.read(1024 * 1024):
                size += len(block)
                if size > 100 * 1024 * 1024:
                    raise ValueError("Speech model download exceeded its size limit.")
                destination.write(block)
        unpack = temp / "unpack"
        unpack.mkdir()
        with zipfile.ZipFile(temp / "model.zip") as archive:
            total = 0
            for info in archive.infolist():
                total += info.file_size
                destination = (unpack / info.filename).resolve()
                if (not destination.is_relative_to(unpack.resolve())
                        or (info.external_attr >> 16) & 0o170000 == 0o120000 or total > 300 * 1024 * 1024):
                    raise ValueError("Invalid path or size in model archive.")
            archive.extractall(unpack)
        if not (unpack / NAME / "am").is_dir():
            raise ValueError("The download did not contain the expected speech model.")
        if target.exists():
            shutil.rmtree(target)
        shutil.move(str(unpack / NAME), str(target))


def install():
    if sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
        raise SystemExit("This starter targets 64-bit Python 3.12. Install it, then run setup again.")
    requirements = ROOT / "requirements.txt"
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
    marker = Path(sys.prefix) / "clip-bot-requirements.txt"
    healthy = subprocess.run([sys.executable, "-c", IMPORT_CHECK], capture_output=True).returncode == 0
    if not marker.exists() or marker.read_text().strip() != digest or not healthy:
        print("Installing the bot's dependencies into its private environment…", flush=True)
        repair = ["--force-reinstall"] if marker.exists() and not healthy else []
        subprocess.run([sys.executable, "-m", "pip", "install", *repair, "-r", str(requirements)], check=True)
        subprocess.run([sys.executable, "-c", IMPORT_CHECK], check=True)
        marker.write_text(digest)
    try:
        ensure_model()
    except Exception as error:
        print(f"Voice model setup did not finish: {error}", flush=True)
        print("Screen and manual clipping are available. Run setup again later to enable voice.", flush=True)


if __name__ == "__main__":
    install()
