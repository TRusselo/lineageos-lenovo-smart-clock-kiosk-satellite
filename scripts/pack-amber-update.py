#!/usr/bin/env python3
"""Make the release zip of the Lenovo Smart Display 8 from the build's images.

usage: scripts/pack-amber-update.py <images zip> <release> <system build.prop> <zip to write>

One zip does for everything: TWRP and system updates install it
(scripts/amber-update-binary.sh), and fastboot takes the images in it. Android
11's own packages leave vbmeta out, which this bootloader has to match boot.
"""
import hashlib
import struct
import sys
import zipfile
from pathlib import Path

NAMES = ("system", "vendor", "product", "boot", "vbmeta")
UPDATER = Path(__file__).resolve().parent / "amber-update-binary.sh"
PROPS = ("ro.build.date.utc", "ro.lineage.build.version", "ro.lineage.releasetype")  # for list-amber-update.py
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


def pack(images: Path, release: str, build: Path, out: Path) -> None:
    listed = []
    prop = dict(line.split("=", 1) for line in build.read_text().splitlines() if "=" in line and line[0] != "#")
    kept = "".join(f"{name}={prop[name]}\n" for name in PROPS)
    with zipfile.ZipFile(images) as source, zipfile.ZipFile(out, "w") as made:
        made.writestr(entry("META-INF/com/google/android/update-binary", 0o755), UPDATER.read_bytes())
        made.writestr(entry("META-INF/com/google/android/updater-script"), "# scripts/amber-update-binary.sh\n")
        made.writestr(entry("META-INF/com/android/metadata"), "ota-type=FILE\npre-device=amber\n")
        made.writestr(entry("META-INF/com/kiosk-satellite/release.prop"),
                      f"ro.product.device=amber\nro.echo.release={release}\n{kept}")
        for name in NAMES:
            digest, size = hashlib.sha256(), 0
            with source.open(f"{name}.img") as packed, made.open(entry(f"{name}.img"), "w") as image:
                for data in unpacked(packed):
                    image.write(data)
                    digest.update(data)
                    size += len(data)
            listed.append(f"{name} {size} {digest.hexdigest()}\n")
        made.writestr(entry("images.txt"), "".join(listed))


def main() -> None:
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    pack(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
    print(f"{sys.argv[4]}: {Path(sys.argv[4]).stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
