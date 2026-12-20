"""Build the self-contained windowed Windows app, then its per-user installer."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app_paths import VERSION


def build():
    if os.name != "nt":
        raise SystemExit("Build the Windows installer on Windows (the GitHub workflow does this).")
    from PIL import Image
    (ROOT / "build").mkdir(exist_ok=True)
    Image.open(ROOT / "assets/profile_logo.png").save(ROOT / "build/rad-dad.ico", format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed",
               "--name", "RadDadClipBot", "--icon", "build/rad-dad.ico", "--collect-all", "vosk",
               "--collect-all", "sounddevice", "--hidden-import", "_sounddevice_data",
               "--collect-all", "_sounddevice_data", "--add-data", "assets;assets"]
    for name in ["START_HERE.html", "README.md", "OBS_AND_STREAM_DECK_SETUP.md", "LICENSE", "THIRD_PARTY_NOTICES.md"]:
        command += ["--add-data", f"{name};."]
    subprocess.run(command + ["desktop.py"], cwd=ROOT, check=True)
    compiler = shutil.which("ISCC")
    if not compiler:
        compiler = next((str(p) for p in [Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) /
                         "Inno Setup 6/ISCC.exe", Path("C:/Program Files/Inno Setup 6/ISCC.exe")] if p.is_file()), None)
    if not compiler:
        raise SystemExit("Install official Inno Setup 6, or use the configured GitHub Windows runner.")
    subprocess.run([compiler, f"/DAppVersion={VERSION}", str(ROOT / "installer/RadDadClipBot.iss")], cwd=ROOT, check=True)
    import hashlib
    installer = ROOT / "dist/installer" / f"RadDadClipBot-Setup-{VERSION}.exe"
    installer.with_suffix(".exe.sha256").write_text(
        f"{hashlib.sha256(installer.read_bytes()).hexdigest()}  {installer.name}\n", encoding="utf-8")
    print(f"Built {installer.name}: {installer.stat().st_size:,} bytes")


if __name__ == "__main__":
    build()
