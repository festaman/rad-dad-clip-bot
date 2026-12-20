"""Fetch official GitHub installers; verify bytes before scheduling installation."""
import hashlib
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

REPOSITORY = "festaman/rad-dad-clip-bot"
FEED = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=20"
MAX_INSTALLER = 300 * 1024 * 1024


def version(text):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(text))
    return tuple(map(int, match.groups())) if match else None


def select_release(releases, current):
    candidates = []
    for release in releases:
        number = version(release.get("tag_name"))
        if release.get("draft") or not number or number <= version(current):
            continue
        name = f"RadDadClipBot-Setup-{release['tag_name'].removeprefix('v')}.exe"
        for asset in release.get("assets", []):
            digest = asset.get("digest", "") or ""
            url = asset.get("browser_download_url", "")
            parsed = urllib.parse.urlparse(url)
            expected = f"/{REPOSITORY}/releases/download/{release['tag_name']}/{name}"
            if (asset.get("name") == name and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
                    and parsed.scheme == "https" and parsed.netloc == "github.com"
                    and parsed.path == expected and not parsed.query and not parsed.fragment
                    and isinstance(asset.get("size"), int) and 0 < asset["size"] <= MAX_INSTALLER):
                candidates.append((number, {"name": name, "version": release["tag_name"].removeprefix("v"),
                                            "url": url, "sha256": digest[7:], "size": asset["size"]}))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def request(url):
    return urllib.request.Request(url, headers={"User-Agent": "RadDadClipBot-Updater",
                                               "Accept": "application/vnd.github+json"})


def check(current):
    with urllib.request.urlopen(request(FEED), timeout=20) as response:
        data = response.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("Update response was too large.")
    releases = json.loads(data)
    if not isinstance(releases, list):
        raise ValueError("GitHub did not return a release list.")
    return select_release(releases, current)


def verified(path, expected):
    path = Path(path)
    if not path.is_file() or path.stat().st_size != expected["size"]:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest() == expected["sha256"]


def download(expected, directory, cancelled=lambda: False):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / expected["name"]
    if verified(path, expected):
        path.with_suffix(".json").write_text(json.dumps(expected), encoding="utf-8")
        return path
    part = path.with_suffix(".part")
    try:
        with urllib.request.urlopen(request(expected["url"]), timeout=20) as response, part.open("wb") as output:
            if urllib.parse.urlparse(response.url).scheme != "https":
                raise ValueError("Update download did not use HTTPS.")
            size = 0
            while block := response.read(1024 * 1024):
                if cancelled():
                    raise InterruptedError("Update download cancelled.")
                size += len(block)
                if size > expected["size"] or size > MAX_INSTALLER:
                    raise ValueError("Update exceeded its published size.")
                output.write(block)
        if not verified(part, expected):
            raise ValueError("Update checksum did not match. Update discarded.")
        part.replace(path)
        metadata = path.with_suffix(".json")
        metadata.write_text(json.dumps(expected), encoding="utf-8")
        return path
    finally:
        part.unlink(missing_ok=True)
