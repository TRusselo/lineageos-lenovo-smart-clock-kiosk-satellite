#!/usr/bin/env python3
"""Make the Lenovo Smart Display 8's recovery from the Echo Show 8's TWRP.

usage: scripts/make-amber-recovery.py <TWRP image for crown> <kernel> <ramdisk to write>

The bootloader starts recovery from the boot image, with the same kernel as
Android and the image's ramdisk. Both displays have a 32-bit userspace, so the
Echo's TWRP only needs its start-up files changed (sources/device/lenovo/amber/
recovery) and its picture and touch turned: the Lenovo's panel is mounted the
other way round.
"""
import gzip
import lzma
import re
import struct
import sys
from pathlib import Path

OVERLAY = Path(__file__).resolve().parent.parent / "sources/device/lenovo/amber/recovery"
BOOT_PARTITION = 33554432
AVB_FOOTER = 69632  # what avbtool keeps free behind the image
PAGE = 2048
LIBRARY = "sbin/libminuitwrp.so"
# In ev_get, after a touch is scaled to the screen. For the Echo's panel:
# x = raw y, y = height - raw x. For the Lenovo's: x = 1279 - raw y, y = raw x.
TOUCH_AT = 0x12C62
TOUCH_ECHO = bytes.fromhex("dde903a5cdf810a0fbf71eec401b")
TOUCH_AMBER = bytes.fromhex("dde903a5caf5a06aaaf1010a2846")
# Not needed here, and the kernel takes 20 of the partition's 32 MB.
LEFT_OUT = re.compile(r"init\.recovery\.(mt8163|vold_decrypt)\.rc$|ramdisk-files\.|etc/python(/|$)|"
                      r"sbin/(libssh\.so|(sload|mkfs|fsck)\.f2fs)$|"
                      r"sbin/etc/terminfo/./(?!xterm|linux$|vt100$|screen|dumb$|ansi$)")
IDENTITY = {"ro.product.model": "Lenovo Smart Display 8", "ro.product.brand": "Lenovo",
            "ro.product.manufacturer": "Lenovo", "ro.product.device": "amber", "ro.build.product": "amber",
            "ro.omni.device": "amber"}


def read_cpio(data: bytes) -> dict:
    files, at = {}, 0
    while data[at:at + 6] == b"070701":
        field = [int(data[at + 6 + i * 8:at + 14 + i * 8], 16) for i in range(13)]
        mode, size, name_size = field[1], field[6], field[11]
        name = data[at + 110:at + 110 + name_size - 1].decode()
        start = at + (110 + name_size + 3 & ~3)
        if name == "TRAILER!!!":
            return files
        if name != ".":
            files[name[2:] if name.startswith("./") else name] = (mode, data[start:start + size])
        at = start + (size + 3 & ~3)
    raise ValueError("the ramdisk is not a whole cpio archive")


def write_cpio(files: dict) -> bytes:
    out = bytearray()
    for number, name in enumerate([*sorted(files), "TRAILER!!!"], 1):
        mode, data = files.get(name, (0, b""))
        path = name.encode() + b"\0"
        out += b"070701" + b"".join(b"%08X" % value for value in
                                    (number, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(path), 0))
        out += path
        out += b"\0" * (-len(out) % 4) + data
        out += b"\0" * (-len(out) % 4)
    return bytes(out)


def pack(files: dict) -> bytes:
    return gzip.compress(write_cpio(files), 9, mtime=0)


def ramdisk(image: bytes) -> bytes:
    """The unpacked ramdisk of a boot image, which may have a MediaTek header on each part."""
    at = image.find(b"ANDROID!")
    if at < 0:
        raise ValueError("this is not a boot image")
    kernel, _, size, _, _, _, _, page = struct.unpack_from("<8I", image, at + 8)
    start = at + page + (kernel + page - 1) // page * page
    packed = image[start:start + size]
    begin = packed[:600].find(b"\x1f\x8b\x08")
    if begin >= 0:
        return gzip.decompress(packed[begin:])
    try:
        return lzma.decompress(packed)
    except lzma.LZMAError:
        raise ValueError("the boot image has no ramdisk packed with gzip or lzma") from None


def adapt(files: dict) -> dict:
    done = {name: entry for name, entry in files.items() if not LEFT_OUT.match(name)}

    mode, library = done[LIBRARY]
    if library[TOUCH_AT:TOUCH_AT + len(TOUCH_ECHO)] != TOUCH_ECHO:
        raise ValueError("this is not the TWRP whose touch code is known")
    done[LIBRARY] = (mode, library[:TOUCH_AT] + TOUCH_AMBER + library[TOUCH_AT + len(TOUCH_ECHO):])

    # The Echo's USB is Android's old driver. init.recovery.usb.rc sets up ours.
    mode, init = done["init.rc"]
    done["init.rc"] = (mode, b"".join(line for line in init.splitlines(True)
                                      if not re.search(rb"android_usb|mkdir /dev/usb-ffs|mount functionfs", line)))

    mode, text = done["prop.default"]
    lines = []
    for line in text.decode().splitlines():
        key = line.split("=", 1)[0]
        if "fingerprint" in line or key == "ro.build.description":
            continue
        lines.append(f"{key}={IDENTITY[key]}" if key in IDENTITY else line.replace("omni_crown", "twrp_amber"))
    lines.append("persist.twrp.rotation=270")
    done["prop.default"] = (mode, ("\n".join(lines) + "\n").encode())

    for path in sorted(OVERLAY.rglob("*")):
        if path.is_file():
            name = path.relative_to(OVERLAY).as_posix()
            done[name] = (0o100750 if name.endswith(".rc") else 0o100644, path.read_bytes())
    return done


def room(kernel_size: int) -> int:
    """How big the ramdisk may be next to a kernel of this size."""
    pages = (BOOT_PARTITION - AVB_FOOTER) // PAGE - 1 - (kernel_size + PAGE - 1) // PAGE
    return max(pages, 0) * PAGE


def make(source: Path, kernel: Path) -> bytes:
    packed = pack(adapt(read_cpio(ramdisk(source.read_bytes()))))
    limit = room(kernel.stat().st_size)
    if len(packed) > limit:
        raise ValueError(f"the recovery is {len(packed) - limit} bytes too big for the boot partition")
    return packed


def main() -> None:
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    try:
        packed = make(Path(sys.argv[1]), Path(sys.argv[2]))
    except (ValueError, KeyError) as error:
        sys.exit(f"ERROR: {error}")
    Path(sys.argv[3]).write_bytes(packed)
    print(f"Recovery: {len(packed) / 1e6:.1f} of {room(Path(sys.argv[2]).stat().st_size) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
