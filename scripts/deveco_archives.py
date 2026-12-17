"""Review-gated updates for Huawei downloads, which have no anonymous index."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from zipfile import ZipFile

CLT = "deveco-command-line-tools"
STUDIO = "deveco-studio"
REPO = "ohpm-repo"
VERSION = r"([0-9]+(?:\.[0-9]+){3})"
FILENAMES = {
    CLT: re.compile(r"commandline-tools-linux-x64-" + VERSION + r"\.zip"),
    STUDIO: re.compile(r"devecostudio-mac-(?:x64-)?" + VERSION + r"\.zip", re.I),
    REPO: re.compile("ohpm-repo-" + VERSION + r"\.zip"),
}


def version_key(version):
    return tuple(int(part) for part in version.split("."))


def archive_pin(name, archive, version):
    checksum = archive.with_name(archive.name + ".sha256")
    if not checksum.is_file() or checksum.stat().st_size > 512:
        raise SystemExit(f"{archive.name}: supply Huawei's SHA-256 in {checksum.name}")
    line = checksum.read_text().strip()
    match = re.fullmatch(r"([0-9a-fA-F]{64})(?:\s+\*?" + re.escape(archive.name) + ")?", line)
    if not match:
        raise SystemExit(f"{archive.name}: invalid checksum file")
    with archive.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").digest()
    if digest.hex() != match[1].lower():
        raise SystemExit(f"{archive.name}: SHA-256 mismatch")
    with ZipFile(archive) as z:
        if name == STUDIO:
            if len([x for x in z.namelist() if x.lower().endswith(".dmg")]) != 1:
                raise SystemExit("expected a single Studio DMG")
        else:
            key = "command-line-tools/version.txt" if name == CLT else "package.json"
            if z.namelist().count(key) != 1 or z.getinfo(key).file_size > 65536:
                raise SystemExit(f"{archive.name}: missing or ambiguous metadata")
            metadata = z.read(key).decode()
            if name == CLT:
                if f"# Version: {version}" not in metadata.splitlines() or \
                        "command-line-tools/sdk/default/sdk-pkg.json" not in z.namelist():
                    raise SystemExit("unexpected Command Line Tools version or SDK layout")
            else:
                info = json.loads(metadata)
                if info.get("name") != "@ohos/ohpm-repo" or info.get("version") != version.rsplit(".", 1)[0]:
                    raise SystemExit("unexpected ohpm-repo package or version")
    return {"version": version, "name": archive.name, "hash": "sha256-" + base64.b64encode(digest).decode()}


def update_archives(item, path, release_version, *, check=False):
    """Update Studio and CLT as a pair, or update the private registry independently."""
    pins = json.loads(path.read_text())
    name = item["attribute"]
    names = [REPO] if name == REPO else [CLT, STUDIO]
    current = pins[name]["version"]
    location = os.environ.get("DEVECO_ARCHIVE_DIR")
    if not location:
        if name == REPO:
            print(f"{name}: {current} (local archives only)")
        else:
            latest = release_version(item["owner"], item["repo"])
            print(f"{name}: {current} -> {latest} (archive verification required for changes)")
        return False

    files = list(Path(location).glob("*.zip"))
    candidates = {}
    for component in names:
        for file in files:
            match = FILENAMES[component].fullmatch(file.name)
            if match:
                assets = candidates.setdefault(match[1], {})
                if component in assets:
                    raise SystemExit(f"{component}: duplicate archive for {match[1]}")
                assets[component] = file
    if not candidates:
        raise SystemExit(f"{name}: no matching ZIP in DEVECO_ARCHIVE_DIR")
    latest = max(candidates, key=version_key)
    print(f"{name}: {current} -> {latest}")
    if version_key(latest) < version_key(current) or set(candidates[latest]) != set(names):
        raise SystemExit(f"{name}: refusing incomplete or older release")
    if check:
        return False
    verified = {key: archive_pin(key, candidates[latest][key], latest) for key in names}
    if latest == current:
        if any(pins[key] != verified[key] for key in names):
            raise SystemExit(f"{name}: archive changed without a version bump")
        return False
    pins.update(verified)
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        staged = Path(work) / path.name
        staged.write_text(json.dumps(pins, indent=2) + "\n")
        staged.replace(path)
    return True
