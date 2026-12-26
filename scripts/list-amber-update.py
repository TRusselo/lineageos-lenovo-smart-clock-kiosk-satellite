#!/usr/bin/env python3
"""Print the list LineageOS's Updater reads, with one release in it.

usage: scripts/list-amber-update.py <release zip> <owner/repository>

It goes on GitHub next to the zip as updates.json, and the image asks for the
newest one (lineage.updater.uri in device/amber/device.mk). The app shows a
release whose datetime is after its own build's.
"""
import hashlib
import json
import sys
import zipfile
from pathlib import Path


def listed(image: Path, repository: str) -> dict:
    with zipfile.ZipFile(image) as made:
        text = made.read("META-INF/com/kiosk-satellite/release.prop").decode()
    prop = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    digest = hashlib.sha256()
    with image.open("rb") as f:
        for data in iter(lambda: f.read(1 << 20), b""):
            digest.update(data)
    return {"response": [{
        "datetime": int(prop["ro.build.date.utc"]), "filename": image.name, "id": digest.hexdigest(),
        "romtype": prop["ro.lineage.releasetype"], "size": image.stat().st_size,
        "url": f"https://github.com/{repository}/releases/download/amber-{prop['ro.echo.release']}/{image.name}",
        "version": prop["ro.lineage.build.version"]}]}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(json.dumps(listed(Path(sys.argv[1]), sys.argv[2]), indent=1))
