"""Build the public Windows source package without runtime/user data."""
from pathlib import Path
import argparse
import hashlib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.9.0"
FILES = (
    "app.py", "ui.py", "trainings.py", "bootstrap.py", "core.py", "hotkey.py", "hotkey_capture.py", "launch_bot.py", "voice.py",
    "app_paths.py", "credentials.py", "desktop.py", "updates.py", "START.vbs",
    "requirements.txt", "SETUP_AND_START.bat", "START.bat", "CHECK_SETUP.bat", "START_HERE.html",
    "README.md", "OBS_AND_STREAM_DECK_SETUP.md", "QUICK_START.txt", "VALIDATION.md", "CHANGELOG.md",
    "LICENSE", "THIRD_PARTY_NOTICES.md", "RELEASE_NOTES.md",
)


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    paths = [ROOT / name for name in FILES]
    paths += sorted((ROOT / "assets").rglob("*.png"))
    paths += sorted((ROOT / "tests").glob("test_*.py"))
    paths += [Path(__file__).resolve(), ROOT / "tools/build_windows.py", ROOT / "tools/test_windows_package.py", ROOT / "installer/RadDadClipBot.iss"]
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(path)
    archive = output / f"Rad_Dad_Clip_Bot_v{VERSION}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in sorted(paths):
            relative = path.relative_to(ROOT).as_posix()
            info = zipfile.ZipInfo("Rad_Dad_Clip_Bot/" + relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            content = path.read_bytes()
            if path.suffix.lower() == ".bat":
                content = content.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            bundle.writestr(info, content)
    with zipfile.ZipFile(archive) as bundle:
        if bundle.testzip() is not None:
            raise RuntimeError("Release ZIP integrity check failed")
        for name in bundle.namelist():
            if {"data", "models", "__pycache__", ".bot_runtime", ".git"} & set(Path(name).parts):
                raise RuntimeError("Unexpected runtime/user files in release")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    checksum = archive.with_suffix(".zip.sha256")
    checksum.write_text(f"{digest}  {archive.name}\n", encoding="utf-8")
    print(f"Built {archive.name}: {archive.stat().st_size:,} bytes, {len(paths)} files")
    print(f"SHA-256: {digest}")
    return archive, checksum


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    build(parser.parse_args().output)
