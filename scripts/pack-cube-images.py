#!/usr/bin/env python3
"""Make the release zip of the Lenovo Smart Clock from the build's images.

usage: scripts/pack-cube-images.py <images zip> <release> <zip to write>

The images go in under the names of the partitions the installer writes them
to: product becomes oem, since the clock has no product partition.
release.json names the release and the checksum of each.
"""
import hashlib
import json
import sys
import zipfile
from pathlib import Path

IMAGES = {"boot": "boot", "system": "system", "vendor": "vendor", "oem": "product", "vbmeta": "vbmeta"}


def main() -> None:
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    source, release, target = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    with zipfile.ZipFile(source) as images:
        missing = [f"{name}.img" for name in IMAGES.values() if f"{name}.img" not in images.namelist()]
        if missing:
            sys.exit(f"ERROR: {source} has no {', '.join(missing)}")
        sums = {}
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
            for partition, name in IMAGES.items():
                info = zipfile.ZipInfo(f"{partition}.img", (2009, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                digest = hashlib.sha256()
                with images.open(f"{name}.img") as read, out.open(info, "w", force_zip64=True) as write:
                    while data := read.read(1 << 20):
                        digest.update(data)
                        write.write(data)
                sums[info.filename] = digest.hexdigest()
            out.writestr(zipfile.ZipInfo("release.json", (2009, 1, 1, 0, 0, 0)),
                         json.dumps({"device": "cube", "release": release, "sha256": sums}, indent=2) + "\n")
    print(f"Wrote {target}")


if __name__ == "__main__":
    main()
