#!/usr/bin/env python3
"""Check a built Lenovo Smart Display 8 image before anyone installs it.

usage: scripts/check-amber-image.py <target files zip> <vendor/lenovo/amber> <release>

It reads the target files the partition images come from: that the bootloader
will start it, that every image fits its partition, and that it has the
display's own parts and none of an Echo's.
"""
import hashlib
import re
import struct
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SIZES = {"boot": 33554432, "system": 536870912, "vendor": 134217728, "product": 524288000, "vbmeta": 65536}
CMDLINE = ("androidboot.hardware=msm8x53", "firmware_class.path=/vendor/firmware",
           "androidboot.boot_devices=soc/7824900.sdhci")
MUST_HAVE = (
    # The layer of the Echo Shows
    r"SYSTEM/priv-app/EchoService/", r"SYSTEM/bin/echo_service$", r"SYSTEM/bin/echo-ks-install$",
    r"SYSTEM/etc/init/init\.kiosk-satellite\.rc$", r"SYSTEM/etc/init/echo-stay-awake\.rc$",
    r"SYSTEM/bin/pryond$", r"VENDOR/overlay/EchoWifiOverlay\.apk$", r"PRODUCT/app/webview/",
    r"SYSTEM/system_ext/priv-app/SystemUI/", r"SYSTEM/media/bootanimation\.zip$",
    # What starts the display
    r"VENDOR/etc/fstab\.msm8x53$", r"VENDOR/etc/init/hw/init\.msm8x53\.rc$",
    r"VENDOR/etc/init/hw/init\.msm8x53\.usb\.rc$", r"VENDOR/ueventd\.rc$", r"VENDOR/etc/vintf/manifest\.xml$",
    r"SYSTEM/bin/bootctl$", r"VENDOR/bin/hw/android\.hardware\.boot@1\.0-service$",
    r"VENDOR/lib/hw/gralloc\.msm8953\.so$", r"VENDOR/lib/hw/hwcomposer\.msm8953\.so$",
    r"VENDOR/lib/hw/lights\.msm8953\.so$", r"VENDOR/lib/hw/audio\.primary\.amber\.so$",
    r"VENDOR/bin/hw/wpa_supplicant$", r"VENDOR/bin/hw/android\.hardware\.wifi@1\.0-service$",
    # Lenovo's partitions are mounted here
    r"ROOT/firmware/$", r"ROOT/dsp/$", r"ROOT/persist/$", r"ROOT/bt_firmware/$",
)
MUST_NOT_HAVE = (
    r"SYSTEM/priv-app/BiscuitService/", r"SYSTEM/bin/ks-install$", r"SYSTEM/etc/biscuit-ota/",
    r"(SYSTEM|VENDOR)/(.*/)?libamznaec_shim\.so$", r"SYSTEM/priv-app/LineageSetupWizard/",
    r".*/lib(pryon|pryonConfig|watermars|AFEMetadataDecoder|blu_native_toolkit)\.so$",
    r".*/com\.google\.android\.things\.sparrow",
)


def boot_problems(image: bytes, kernel: bytes) -> list:
    """What would keep the bootloader from starting this boot image."""
    if image[:8] != b"ANDROID!":
        return ["the boot image has no header"]
    size, address, ramdisk, _, _, _, tags, page, version, _ = struct.unpack_from("<10I", image, 8)
    cmdline = (image[64:576].rstrip(b"\0") + image[608:1632].rstrip(b"\0")).decode("ascii", "replace")
    problems = []
    if image[page:page + size] != kernel:
        problems.append("the boot image's kernel is not the pinned one")
    if not ramdisk:
        problems.append("the boot image has no ramdisk, and Lenovo's own always has one")
    if (address, tags) != (0x10008000, 0x10000100):
        problems.append(f"wrong load address: kernel {address:#x}, tags {tags:#x}")
    if version != 0:
        problems.append(f"the boot image has header version {version}, the bootloader knows 0")
    missing = [word for word in CMDLINE if word not in cmdline.split()]
    if missing:
        problems.append(f"the kernel command line has no {' '.join(missing)}")
    return problems


def vbmeta_problems(image: bytes) -> list:
    """What the bootloader would not take from this vbmeta image."""
    if image[:4] != b"AVB0":
        return ["the vbmeta image has no header"]
    major, minor, auth_size, _ = struct.unpack_from(">IIQQ", image, 4)
    at, size = struct.unpack_from(">QQ", image, 96)
    flags = struct.unpack_from(">I", image, 120)[0]
    problems = []
    if (major, minor) != (1, 0):
        problems.append(f"vbmeta needs libavb {major}.{minor}, the bootloader is only sure to have 1.0")
    if flags != 1:
        problems.append(f"vbmeta has flags {flags}, not 1 (no hash trees)")
    names, root = set(), False
    at += 256 + auth_size
    end = at + size
    while at + 16 <= end:
        tag, length = struct.unpack_from(">QQ", image, at)
        body = image[at + 16:at + 16 + length]
        if tag == 1:  # hash tree
            name_size = struct.unpack_from(">I", body, 88)[0]
            names.add(body[164:164 + name_size].decode())
        elif tag == 2:  # hash
            name_size = struct.unpack_from(">I", body, 40)[0]
            names.add(body[116:116 + name_size].decode())
        elif tag == 3:  # kernel command line, flag 2: used without hash trees
            root |= bool(struct.unpack_from(">I", body)[0] & 2) and b"root=PARTUUID=" in body
        at += 16 + length
    missing = {"boot", "system", "vendor", "product"} - names
    if missing:
        problems.append(f"vbmeta does not cover {', '.join(sorted(missing))}")
    if not root:
        problems.append("vbmeta does not tell the kernel its root partition")
    return problems


def image_size(head: bytes, file_size: int) -> int:
    """An image's size on the partition, unpacked when it is a sparse one."""
    if len(head) >= 28 and struct.unpack_from("<I", head)[0] == 0xED26FF3A:
        block, blocks = struct.unpack_from("<II", head, 12)
        return block * blocks
    return file_size


def properties(text: str) -> dict:
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line and not line.startswith("#"))


def check(path: Path, vendor: Path, release: str) -> list:
    problems = []
    with zipfile.ZipFile(path) as target:
        files = target.namelist()
        for pattern in MUST_HAVE:
            if not any(re.match(pattern, name) for name in files):
                problems.append(f"missing {pattern}")
        for pattern in MUST_NOT_HAVE:
            problems += [f"has {name}" for name in files if re.match(pattern, name)][:1]
        for name, limit in SIZES.items():
            image = f"IMAGES/{name}.img"
            if image not in files:
                problems.append(f"missing {image}")
                continue
            with target.open(image) as f:
                size = image_size(f.read(28), target.getinfo(image).file_size)
            print(f"{name}: {size / 1e6:.0f} of {limit / 1e6:.0f} MB")
            if size > limit:
                problems.append(f"{name} is {size - limit} bytes too big for its partition")
        if "IMAGES/boot.img" in files:
            problems += boot_problems(target.read("IMAGES/boot.img"), (vendor / "zImage-dtb").read_bytes())
        if "IMAGES/vbmeta.img" in files:
            problems += vbmeta_problems(target.read("IMAGES/vbmeta.img"))
        for line in (REPO / "blobs/amber/files.txt").read_text().splitlines():
            if not line or line.startswith("#"):
                continue
            _, _, destination, sha, _ = line.split(":")
            name = f"VENDOR/{destination}"
            if name not in files or hashlib.sha256(target.read(name)).hexdigest() != sha:
                problems.append(f"{name} is not the one in blobs/amber/files.txt")
        found = {}
        for name in ("SYSTEM/build.prop", "ROOT/default.prop", "VENDOR/build.prop"):
            if name in files:
                found.update(properties(target.read(name).decode()))
        for name, want in (("ro.echo.release", release), ("ro.echo.hostname", "lenovo-display-8-ks"),
                           ("ro.product.first_api_level", "27"), ("ro.hardware.audio.primary", "amber"),
                           ("ro.hardware.egl", "adreno"), ("ro.hardware.gralloc", "msm8953"),
                           ("ro.sf.lcd_density", "300"), ("ro.product.vendor.device", "amber")):
            if found.get(name) != want:
                problems.append(f"{name} is {found.get(name)!r}, not {want!r}")
    return problems


def main() -> None:
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    problems = check(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
    for problem in problems:
        print(f"FAIL {problem}")
    if problems:
        sys.exit(f"amber {sys.argv[3]}: {len(problems)} problem(s)")
    print(f"PASS amber {sys.argv[3]}")


if __name__ == "__main__":
    main()
