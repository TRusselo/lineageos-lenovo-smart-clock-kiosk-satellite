#!/usr/bin/env python3
"""Check a built Lenovo Smart Clock image before anyone installs it.

usage: scripts/check-cube-image.py <target files zip> <vendor/lenovo/cube> <release>

It reads the target files the partition images come from: that the bootloader
will start it, that every image fits its partition, and that it has the
display's own parts and none of an Echo's.
"""
import hashlib
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
# product goes to Lenovo's oem partition.
SIZES = {"boot": 33554432, "system": 536870912, "vendor": 67108864, "product": 524288000, "vbmeta": 65536}
CMDLINE = ("bootopt=64S3,32N2,64N2", "androidboot.hardware=mt8167", "androidboot.selinux=permissive")
CMDLINE_MAX = 99  # the bootloader (lk) drops what comes after
MUST_HAVE = (
    # The layer of the Echo Shows
    r"SYSTEM/priv-app/EchoService/", r"SYSTEM/bin/echo_service$", r"SYSTEM/bin/echo-ks-install$",
    r"SYSTEM/etc/init/init\.kiosk-satellite\.rc$", r"SYSTEM/etc/init/echo-stay-awake\.rc$",
    r"SYSTEM/bin/pryond$", r"VENDOR/overlay/EchoWifiOverlay\.apk$", r"PRODUCT/app/webview/",
    r"SYSTEM/system_ext/priv-app/SystemUI/", r"SYSTEM/media/bootanimation\.zip$",
    r"SYSTEM/etc/kiosk-satellite/rom\.json$",
    # System updates, with Kiosk Satellite and without
    r"SYSTEM/etc/echo-ota/release-key\.pem$", r"VENDOR/bin/cube-update$", r"PRODUCT/priv-app/KioskUpdater/",
    r"PRODUCT/etc/permissions/privapp_whitelist_org\.lineageos\.updater\.xml$",
    # What starts the clock
    r"ROOT/fstab\.mt8167$", r"VENDOR/etc/fstab\.mt8167$", r"VENDOR/etc/init/hw/init\.mt8167\.rc$",
    r"VENDOR/etc/init/hw/init\.mt8167\.usb\.rc$", r"VENDOR/ueventd\.rc$", r"VENDOR/etc/vintf/manifest\.xml$",
    r"SYSTEM/bin/bootctl$", r"VENDOR/bin/hw/android\.hardware\.boot@1\.0-service$",
    r"VENDOR/etc/media_codecs\.xml$",
    r"VENDOR/lib/hw/android\.hardware\.health@2\.0-impl-2\.1-cube\.so$",
    # Screen, sound and buttons
    r"VENDOR/bin/hw/android\.hardware\.graphics\.composer@2\.1-service$",
    r"VENDOR/bin/hw/android\.hardware\.graphics\.allocator@2\.0-service$",
    r"VENDOR/bin/hw/android\.hardware\.light@2\.0-service$", r"VENDOR/bin/hw/android\.hardware\.audio\.service$",
    r"VENDOR/etc/audio_policy_configuration\.xml$", r"VENDOR/etc/a2dp_audio_policy_configuration\.xml$",
    r"(SYSTEM|VENDOR)/lib/hw/audio\.a2dp\.default\.so$", r"VENDOR/lib/libbase_shim\.so$",
    r"SYSTEM/lib/libutilscallstack\.so$", r"VENDOR/bin/smartclockd$", r"VENDOR/etc/init/smartclockd\.rc$",
    r"VENDOR/usr/idc/mtk-tpd\.idc$",
    # Sensors and taps on the case
    r"VENDOR/lib/hw/sensors\.mt8167\.so$", r"VENDOR/bin/hw/android\.hardware\.sensors@1\.0-service$",
    r"VENDOR/lib/hw/android\.hardware\.sensors@1\.0-impl\.so$", r"VENDOR/bin/clocktouchd$",
    r"VENDOR/etc/init/clocktouchd\.rc$",
    # Wi-Fi and Bluetooth
    r"VENDOR/lib/modules/wlan_drv_gen4_mt7668\.ko$", r"VENDOR/lib/modules/btmtksdio\.ko$",
    r"VENDOR/bin/hw/wpa_supplicant$", r"VENDOR/bin/hw/android\.hardware\.wifi@1\.0-service$",
    r"VENDOR/bin/hw/android\.hardware\.bluetooth@1\.0-service$", r"VENDOR/lib/libbt-vendor\.so$",
    r"VENDOR/bin/cube-btmac$", r"VENDOR/etc/permissions/android\.hardware\.bluetooth_le\.xml$",
    # Widevine
    r"VENDOR/etc/init/cube_widevine\.rc$", r"VENDOR/lib/libprotobuf-cpp-lite-3\.9\.1\.so$",
)
MUST_NOT_HAVE = (
    r"SYSTEM/priv-app/BiscuitService/", r"SYSTEM/bin/ks-install$", r"SYSTEM/etc/biscuit-ota/",
    r"(SYSTEM|VENDOR)/(.*/)?libamznaec_shim\.so$", r"SYSTEM/priv-app/LineageSetupWizard/",
    r".*/lib(pryon|pryonConfig|watermars|AFEMetadataDecoder|blu_native_toolkit)\.so$",
    r".*/liboemcrypto\.so$",  # another chip's
    r"VENDOR/lib/hw/android\.hardware\.health@2\.0-impl-2\.1\.so$",  # may report a battery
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
        problems.append("the boot image has no ramdisk, and the bootloader wants one")
    if (address, tags) != (0x40080000, 0x4E000000):
        problems.append(f"wrong load address: kernel {address:#x}, tags {tags:#x}")
    if version != 0:
        problems.append(f"the boot image has header version {version}, the bootloader knows 0")
    missing = [word for word in CMDLINE if word not in cmdline[:CMDLINE_MAX].split()]
    if missing:
        problems.append(f"the kernel command line has no {' '.join(missing)} in its first {CMDLINE_MAX} characters")
    return problems


def vbmeta_problems(image: bytes) -> list:
    """What the bootloader would not take from this vbmeta image."""
    if image[:4] != b"AVB0":
        return ["the vbmeta image has no header"]
    major, minor, auth_size, _ = struct.unpack_from(">IIQQ", image, 4)
    at, size = struct.unpack_from(">QQ", image, 96)
    rollback, flags = struct.unpack_from(">QI", image, 112)
    problems = []
    if (major, minor) != (1, 0):
        problems.append(f"vbmeta needs libavb {major}.{minor}, the bootloader is only sure to have 1.0")
    # The bootloader marks a slot as broken unless its vbmeta looks like Lenovo's.
    if flags != 0:
        problems.append(f"vbmeta has flags {flags}, not 0")
    if rollback != 1:
        problems.append(f"vbmeta has rollback index {rollback}, not 1")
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
        elif tag == 3:  # kernel command line, flag 1: used with hash trees
            root |= bool(struct.unpack_from(">I", body)[0] & 1) and b"root=/dev/dm-0" in body
        at += 16 + length
    missing = {"boot", "system", "vendor", "product", "factory", "oem_bootloader", "oem"} - names
    if missing:
        problems.append(f"vbmeta does not cover {', '.join(sorted(missing))}")
    if not root:
        problems.append("vbmeta does not tell the kernel its root partition")
    return problems


def match_problems(boot: bytes, vbmeta: bytes) -> list:
    """Whether vbmeta was signed with this boot image."""
    auth_size = struct.unpack_from(">Q", vbmeta, 12)[0] if vbmeta[:4] == b"AVB0" else 0
    at, size = struct.unpack_from(">QQ", vbmeta.ljust(256, b"\0"), 96)
    at += 256 + auth_size
    end = at + size
    while at + 16 <= end:
        tag, length = struct.unpack_from(">QQ", vbmeta, at)
        body = vbmeta[at + 16:at + 16 + length]
        if tag == 2:
            covered, _, name_size, salt_size, digest_size = struct.unpack_from(">Q32sIII", body)
            name, rest = body[116:116 + name_size], body[116 + name_size:]
            if name == b"boot":
                salt, digest = rest[:salt_size], rest[salt_size:salt_size + digest_size]
                if hashlib.sha256(salt + boot[:covered]).digest() == digest:
                    return []
        at += 16 + length
    return ["vbmeta was signed with another boot image"]


def image_size(head: bytes, file_size: int) -> int:
    """An image's size on the partition, unpacked when it is a sparse one."""
    if len(head) >= 28 and struct.unpack_from("<I", head)[0] == 0xED26FF3A:
        block, blocks = struct.unpack_from("<II", head, 12)
        return block * blocks
    return file_size


def library(data: bytes) -> tuple:
    """The libraries an ELF file needs, the functions it takes from them, and those it offers."""
    if data[:4] != b"\x7fELF":
        return [], set(), set()
    wide = data[4] == 2
    if wide:
        at, size, count = struct.unpack_from("<Q", data, 40)[0], *struct.unpack_from("<HH", data, 58)
        sections = [struct.unpack_from("<IIQQQQIIQQ", data, at + i * size) for i in range(count)]
    else:
        at, size, count = struct.unpack_from("<I", data, 32)[0], *struct.unpack_from("<HH", data, 46)
        sections = [struct.unpack_from("<10I", data, at + i * size) for i in range(count)]
    needed, wants, offers = [], set(), set()
    for _, kind, _, _, start, length, link, _, _, _ in sections:
        if kind not in (6, 11):
            continue
        text = sections[link][4]

        def name(offset):
            return data[text + offset:data.index(b"\0", text + offset)].decode()

        if kind == 6:  # what the linker reads: 1 is a needed library
            for tag, value in struct.iter_unpack("<qQ" if wide else "<iI", data[start:start + length]):
                if tag == 0:
                    break
                if tag == 1:
                    needed.append(name(value))
        else:
            for symbol in struct.iter_unpack("<IBBHQQ" if wide else "<IIIBBH", data[start:start + length]):
                offset, info, section = (symbol[0], symbol[1], symbol[3]) if wide else (symbol[0], symbol[3], symbol[5])
                if section:
                    offers.add(name(offset))
                elif offset and info >> 4 == 1:  # global, and not weak
                    wants.add(name(offset))
    return needed, wants, offers


def library_problems(names: list, libraries: dict, shims: dict) -> list:
    """The functions the libraries `names` want and nothing they load offers.

    `libraries` has library() of everything in the image, `shims` the adapters
    the linker loads with a library (TARGET_LD_SHIM_LIBS).
    """
    paths = {}
    for path in libraries:
        paths.setdefault(path.rsplit("/", 1)[-1], path)
    problems = []
    for start in names:
        loaded, waiting, offered, gone = set(), [start], set(), []
        while waiting:
            path = waiting.pop()
            if path in loaded:
                continue
            loaded.add(path)
            offered |= libraries[path][2]
            for need in libraries[path][0] + shims.get(path, []):
                if need in paths:
                    waiting.append(paths[need])
                elif path == start:
                    gone.append(need)
        problems += [f"{start} needs {need}, which is not in the image" for need in gone]
        missing = sorted(libraries[start][1] - offered)
        if missing and not gone:
            problems.append(f"{start} needs {', '.join(missing[:5])}, which nothing it loads has")
    return problems


def adapters(board: str) -> dict:
    """TARGET_LD_SHIM_LIBS of a BoardConfig.mk, by image path."""
    found = {}
    for library_path, shim in re.findall(r"^TARGET_LD_SHIM_LIBS\s*[:+]?=\s*(\S+)\|(\S+)", board, re.M):
        found.setdefault(library_path.replace("/vendor/", "VENDOR/").replace("/system/", "SYSTEM/"), []).append(shim)
    return found


def properties(text: str) -> dict:
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line and not line.startswith("#"))


def pinned() -> dict:
    """The sha256 of each file that is not built here, by its place in vendor."""
    found = {}
    for source in ("files.txt", "widevine.txt"):
        for line in (REPO / "blobs/cube" / source).read_text().splitlines():
            if line and not line.startswith(("#", "url ")):
                *_, destination, sha, _ = line.split(":")
                found[destination] = sha
    return found


def doze_problems(dump: str) -> list:
    """Android would start Doze on a clock without a battery. Takes aapt2's dump of the framework's resources."""
    found = re.search(r" bool/config_enableAutoPowerModes\n\s+\(\) (\w+)", dump)
    if found and found[1] == "false":
        return []
    return [f"config_enableAutoPowerModes is {found[1] if found else 'missing'}, not false: Doze is on"]


def framework_dump(apk: bytes, tree: Path) -> str:
    with tempfile.NamedTemporaryFile(suffix=".apk") as copy:
        copy.write(apk)
        copy.flush()
        return subprocess.run([tree / "prebuilts/sdk/tools/linux/bin/aapt2", "dump", "resources", copy.name],
                              capture_output=True, text=True, check=True).stdout


def service_problems(manifests: list, wanted: tuple) -> list:
    return [f"the vendor manifest has no {service}" for service in wanted
            if not any(f"<name>{service}</name>" in text for text in manifests)]


def adb_problems(found: dict) -> list:
    """adb listens on the network, so it must ask before it lets a computer in."""
    if found.get("ro.adb.secure") == "1":
        return []
    return [f"ro.adb.secure is {found.get('ro.adb.secure')!r}, not '1': anyone on the network gets in"]


def panel_problems(found: dict) -> list:
    """The panel is mounted sideways. Android has to know, or the picture starts upright."""
    turn = found.get("ro.surface_flinger.primary_display_orientation")
    if turn == "ORIENTATION_90":
        return []
    return [f"ro.surface_flinger.primary_display_orientation is {turn!r}, not 'ORIENTATION_90'"]


def egl_problems(library: bytes) -> list:
    """Lenovo's graphics driver keeps a freed window when an app has a context without one. Takes libEGL.so."""
    if b"EGL_KHR_surfaceless_context" not in library:
        return []
    return ["libEGL.so offers EGL_KHR_surfaceless_context, which stops apps in Lenovo's graphics driver"]


def bootctrl_problems(files: list, treble) -> list:
    """Without this module no start is ever marked as good, and the bootloader gives up on the slot."""
    places = ["VENDOR"] + (["SYSTEM"] if treble == "false" else [])
    if any(f"{place}/lib/hw/bootctrl.avb.so" in files for place in places):
        return []
    return ["bootctrl.avb.so is not where the boot service looks for it"]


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
            image = target.read("IMAGES/boot.img")
            problems += boot_problems(image, (vendor / "Image.gz-dtb").read_bytes())
        if "IMAGES/vbmeta.img" in files:
            problems += vbmeta_problems(target.read("IMAGES/vbmeta.img"))
            if "IMAGES/boot.img" in files:
                problems += match_problems(target.read("IMAGES/boot.img"), target.read("IMAGES/vbmeta.img"))
        for destination, sha in pinned().items():
            name = f"VENDOR/{destination}"
            if name not in files or hashlib.sha256(target.read(name)).hexdigest() != sha:
                problems.append(f"{name} is not the one in blobs/cube")
        libraries = {name: library(target.read(name)) for name in files
                     if re.match(r"(SYSTEM|VENDOR)/lib/.*\.so$", name)}
        ours = [f"VENDOR/{destination}" for destination in pinned() if destination.endswith(".so")]
        problems += library_problems([name for name in ours if name in libraries], libraries,
                                     adapters((REPO / "sources/device/lenovo/cube/BoardConfig.mk").read_text()))
        manifests = [target.read(name).decode() for name in files if re.match(r"VENDOR/etc/vintf/(manifest/)?[^/]+\.xml$", name)
                     and not name.endswith("/compatibility_matrix.xml")]
        problems += service_problems(manifests, (
            "android.hardware.bluetooth", "android.hardware.boot", "android.hardware.drm",
            "android.hardware.graphics.composer", "android.hardware.media.omx", "android.hardware.wifi"))
        framework = "SYSTEM/framework/framework-res.apk"
        if framework in files:
            problems += doze_problems(framework_dump(target.read(framework), vendor.parents[2]))
        else:
            problems.append(f"missing {framework}")
        egl = "SYSTEM/lib/libEGL.so"
        problems += egl_problems(target.read(egl)) if egl in files else [f"missing {egl}"]
        found = {}
        for name in ("SYSTEM/build.prop", "ROOT/default.prop", "VENDOR/build.prop"):
            if name in files:
                found.update(properties(target.read(name).decode()))
        problems += bootctrl_problems(files, found.get("ro.treble.enabled"))
        problems += adb_problems(found)
        problems += panel_problems(found)
        for name, want in (("ro.echo.release", release), ("ro.echo.hostname", "lenovo-clock-ks"), ("ro.echo.ota", "1"),
                           ("ro.echo.ota.service", "cube_update_ks"),
                           ("ro.product.first_api_level", "27"), ("ro.hardware.audio.primary", "mt8167"),
                           ("ro.hardware.egl", "mtk"), ("ro.hardware.gralloc", "mt8167"), ("ro.hardware.bootctrl", "avb"),
                           ("ro.sf.lcd_density", "240"), ("ro.product.vendor.device", "cube")):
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
        sys.exit(f"cube {sys.argv[3]}: {len(problems)} problem(s)")
    print(f"PASS cube {sys.argv[3]}")


if __name__ == "__main__":
    main()
