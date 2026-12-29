#!/usr/bin/env python3
"""Make the release zip of the Lenovo Smart Clock from the build's images.

usage: scripts/pack-cube-images.py <images zip> <release> <system build.prop> <zip to write>

The images go in under the names of the partitions they are written to:
product becomes oem, since the clock has no product partition. One zip does for
everything: lenlin-clock writes its images over USB and reads release.json,
and the clock installs it itself (scripts/cube-update-binary.sh, images.txt).
"""
import hashlib
import json
import struct
import sys
import zipfile
from pathlib import Path

IMAGES = {"boot": "boot", "system": "system", "vendor": "vendor", "oem": "product", "vbmeta": "vbmeta"}
UPDATER = Path(__file__).resolve().parent / "cube-update-binary.sh"
PROPS = ("ro.build.date.utc", "ro.lineage.build.version", "ro.lineage.releasetype")  # for list-cube-update.py
SPARSE = 0xED26FF3A
STEP = 1 << 20


def unpacked(source):
    """The bytes of an image, unpacked when it is a sparse one."""
    head = source.read(28)
    if len(head) < 28 or struct.unpack_from("<I", head)[0] != SPARSE:
        yield head
        while True:
            data = source.read(STEP)
            if not data:
                return
            yield data
    _, _, _, head_size, chunk_head, block, _, chunks, _ = struct.unpack("<IHHHHIIII", head)
    source.read(head_size - 28)
    for _ in range(chunks):
        kind, _, count, size = struct.unpack("<HHII", source.read(12))
        source.read(chunk_head - 12)
        left = count * block
        if kind == 0xCAC1:
            while left:
                data = source.read(min(left, STEP))
                if not data:
                    raise ValueError("a sparse image ends early")
                left -= len(data)
                yield data
        elif kind in (0xCAC2, 0xCAC3):
            fill = source.read(4) if kind == 0xCAC2 else b"\0" * 4
            while left:
                part = min(left, STEP)
                yield fill * (part // 4)
                left -= part
        elif kind == 0xCAC4:
            source.read(size - chunk_head)
        else:
            raise ValueError(f"a sparse image has an unknown part {kind:#x}")


def entry(name: str, mode: int = 0o644) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, (2009, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = mode << 16
    return info


def pack(source: Path, release: str, build: Path, target: Path) -> None:
    prop = dict(line.split("=", 1) for line in build.read_text().splitlines() if "=" in line and line[0] != "#")
    kept = "".join(f"{name}={prop[name]}\n" for name in PROPS)
    with zipfile.ZipFile(source) as images:
        missing = [f"{name}.img" for name in IMAGES.values() if f"{name}.img" not in images.namelist()]
        if missing:
            sys.exit(f"ERROR: {source} has no {', '.join(missing)}")
        sums, listed = {}, []
        with zipfile.ZipFile(target, "w") as out:
            out.writestr(entry("META-INF/com/google/android/update-binary", 0o755), UPDATER.read_bytes())
            out.writestr(entry("META-INF/com/google/android/updater-script"), "# scripts/cube-update-binary.sh\n")
            out.writestr(entry("META-INF/com/android/metadata"), "ota-type=FILE\npre-device=cube\n")
            out.writestr(entry("META-INF/com/kiosk-satellite/release.prop"),
                         f"ro.product.device=cube\nro.echo.release={release}\n{kept}")
            for partition, name in IMAGES.items():
                digest, size = hashlib.sha256(), 0
                with images.open(f"{name}.img") as packed, out.open(entry(f"{partition}.img"), "w") as write:
                    for data in unpacked(packed):
                        digest.update(data)
                        write.write(data)
                        size += len(data)
                sums[f"{partition}.img"] = digest.hexdigest()
                listed.append(f"{partition} {size} {digest.hexdigest()}\n")
            out.writestr(entry("images.txt"), "".join(listed))
            out.writestr(entry("release.json"), json.dumps({"device": "cube", "release": release, "sha256": sums}, indent=2) + "\n")


def main() -> None:
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    pack(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
    print(f"Wrote {sys.argv[4]}")


if __name__ == "__main__":
    main()
