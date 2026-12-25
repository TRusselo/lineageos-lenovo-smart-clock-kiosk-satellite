#!/usr/bin/env python3
"""Give this system the storage of the display's other system.

    repartition-amber.py show
    repartition-amber.py write IMAGE.zip

`show` prints the display's partitions as they are and as they would be, and
writes nothing. `write` changes them, installs IMAGE.zip and ERASES user
storage: Kiosk Satellite, its settings and all files. Lenovo's own system is
gone after it. Set ADB_SERIAL when more than one device is connected.

This is optional: an image also fits the partitions Lenovo made. It only runs
on a display that already runs this system, over USB.

A partition table is never written from a file. The bootloader changes the
table each time it changes the active slot, so this reads the display's own
and only moves the partitions of the system, the other system and user
storage. All others, with the bootloader, the keys and the factory data, stay
where they are. Displays come with one of two layouts; any other is refused.
"""
import os
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path
from typing import NamedTuple

SECTOR = 512
MB = 2048  # sectors
TABLE = 34 * SECTOR  # the first copy, with the sector before it
SPARE = 33 * SECTOR  # the second copy, at the end of the disk
IMAGES = {"vbmeta": "vbmeta_b", "boot": "boot_b", "vendor": "vendor_b", "product": "oem_b", "system": "system_b"}
DISK = "/dev/block/mmcblk0"


class Refused(Exception):
    pass


class Part(NamedTuple):
    name: str
    first: int
    last: int
    identity: bytes  # its two IDs and its flags


class Layout(NamedTuple):
    old: list
    new: dict


def packed(start: int, *sizes) -> dict:
    """Partitions one after the other, from a sector on."""
    found = {}
    for name, size in sizes:
        found[name] = (start, start + size - 1)
        start += size
    return found


# What is left of the other system: the bootloader wants a partition of each name.
SMALL = packed(160 * MB, ("system_a", 128), ("vendor_a", 128), ("oem_a", 128), ("vbmeta_a", 128), ("vbmeta_b", 128))

LAYOUTS = {
    "userdata in the middle": Layout([
        ("persist", 40, 16423), ("modem_a", 16424, 81959), ("modem_b", 81960, 147495), ("drm_a", 147496, 155687),
        ("drm_b", 155688, 163879), ("bluetooth_a", 163880, 164903), ("bluetooth_b", 164904, 165927),
        ("sbl1_a", 165928, 166951), ("sbl1_b", 166952, 167975), ("aboot_a", 167976, 170023),
        ("aboot_b", 170024, 172071), ("rpm_a", 172072, 173095), ("rpm_b", 173096, 174119), ("tz_a", 174120, 178215),
        ("tz_b", 178216, 182311), ("devcfg_a", 182312, 182823), ("devcfg_b", 182824, 183335),
        ("modemst1", 183336, 186407), ("modemst2", 186408, 189479), ("misc", 189480, 191527), ("fsc", 191528, 191529),
        ("ssd", 191536, 191551), ("DDR", 191552, 191615), ("fsg", 191616, 194687), ("sec", 194688, 194719),
        ("boot_a", 194720, 260255), ("boot_b", 260256, 325791), ("system_a", 325792, 1374367),
        ("system_b", 1374368, 2422943), ("vbmeta_a", 2422944, 2423071), ("vbmeta_b", 2423072, 2423199),
        ("vendor_a", 2423200, 2685343), ("vendor_b", 2685344, 2947487), ("oem_a", 2947488, 3971487),
        ("oem_b", 3971488, 4995487), ("oem_bootloader_a", 4995488, 5003679), ("oem_bootloader_b", 5003680, 5011871),
        ("factory", 5011872, 5077407), ("factory_bootloader", 5077408, 5110175), ("userdata", 5110176, 7315335),
        ("devinfo", 7315336, 7317383), ("keystore", 7317384, 7318407), ("config", 7318408, 7319431),
        ("cmnlib_a", 7319432, 7321479), ("cmnlib_b", 7321480, 7323527), ("dsp_a", 7323528, 7356295),
        ("dsp_b", 7356296, 7389063), ("limits", 7389064, 7389127), ("dip", 7389128, 7391175),
        ("syscfg", 7391176, 7392199), ("mcfg", 7392200, 7400391), ("keymaster_a", 7400392, 7402439),
        ("keymaster_b", 7402440, 7404487), ("apdp", 7404488, 7404999), ("msadp", 7405000, 7405511),
        ("dpo", 7405512, 7405534),
    ], {**SMALL, **packed(161 * MB, ("vendor_b", 128 * MB), ("userdata", 2150 * MB)),
        **packed(2496 * MB, ("system_b", 768 * MB), ("oem_b", 307 * MB))}),
    "userdata at the end": Layout([
        ("persist", 40, 16423), ("modem_a", 16424, 81959), ("modem_b", 81960, 147495), ("drm_a", 147496, 155687),
        ("drm_b", 155688, 163879), ("bluetooth_a", 163880, 164903), ("bluetooth_b", 164904, 165927),
        ("sbl1_a", 165928, 166951), ("sbl1_b", 166952, 167975), ("aboot_a", 167976, 170023),
        ("aboot_b", 170024, 172071), ("rpm_a", 172072, 173095), ("rpm_b", 173096, 174119), ("tz_a", 174120, 178215),
        ("tz_b", 178216, 182311), ("devcfg_a", 182312, 182823), ("devcfg_b", 182824, 183335),
        ("modemst1", 183336, 186407), ("modemst2", 186408, 189479), ("misc", 189480, 191527), ("fsc", 191528, 191529),
        ("ssd", 191536, 191551), ("DDR", 191552, 191615), ("fsg", 191616, 194687), ("sec", 194688, 194719),
        ("boot_a", 194720, 260255), ("boot_b", 260256, 325791), ("system_a", 325792, 1374367),
        ("system_b", 1374368, 2422943), ("vbmeta_a", 2422944, 2423071), ("vbmeta_b", 2423072, 2423199),
        ("vendor_a", 2423200, 2685343), ("vendor_b", 2685344, 2947487), ("oem_bootloader_a", 2947488, 2955679),
        ("oem_bootloader_b", 2955680, 2963871), ("factory", 2963872, 3029407),
        ("factory_bootloader", 3029408, 3062175), ("devinfo", 3062176, 3064223), ("keystore", 3064224, 3065247),
        ("config", 3065248, 3066271), ("cmnlib_a", 3066272, 3068319), ("cmnlib_b", 3068320, 3070367),
        ("dsp_a", 3070368, 3103135), ("dsp_b", 3103136, 3135903), ("limits", 3135904, 3135967),
        ("dip", 3135968, 3138015), ("syscfg", 3138016, 3139039), ("mcfg", 3139040, 3147231),
        ("keymaster_a", 3147232, 3149279), ("keymaster_b", 3149280, 3151327), ("apdp", 3151328, 3151839),
        ("msadp", 3151840, 3152351), ("dpo", 3152352, 3152367), ("oem_a", 3152368, 4176367),
        ("oem_b", 4176368, 5200367), ("userdata", 5200368, 7405527),
    ], {**SMALL, **packed(161 * MB, ("vendor_b", 128 * MB), ("system_b", 768 * MB), ("oem_b", 307 * MB)),
        "userdata": (3152368, 7405527)}),
}


def read_table(main: bytes, spare: bytes) -> list:
    """The partitions of a table whose two copies are whole and agree."""
    if len(main) != TABLE or len(spare) != SPARE:
        raise Refused("the partition table was not read whole")
    first, second = main[SECTOR:2 * SECTOR], spare[-SECTOR:]
    entries = main[2 * SECTOR:]
    if entries != spare[:-SECTOR]:
        raise Refused("the two copies of the partition table differ")
    for head in (first, second):
        size, crc = struct.unpack_from("<II", head, 12)
        if head[:8] != b"EFI PART" or size != 92 or zlib.crc32(head[:16] + bytes(4) + head[20:size]) != crc:
            raise Refused("a partition table header is damaged")
        if struct.unpack_from("<III", head, 80) != (128, 128, zlib.crc32(entries)):
            raise Refused("the partition table is damaged")
    found = []
    for at in range(0, len(entries), 128):
        entry = entries[at:at + 128]
        if entry[:16] != bytes(16):
            found.append(Part(entry[56:].decode("utf-16le").rstrip("\0"), *struct.unpack_from("<QQ", entry, 32),
                              entry[:32] + entry[48:56]))
    return found


def is_done(main: bytes, spare: bytes) -> bool:
    now = [(p.name, p.first, p.last) for p in read_table(main, spare)]
    return any(now == [(n, *layout.new.get(n, (f, l))) for n, f, l in layout.old] for layout in LAYOUTS.values())


def new_table(main: bytes, spare: bytes) -> tuple:
    """Both copies of the display's own table, with our partitions moved."""
    now = [(p.name, p.first, p.last) for p in read_table(main, spare)]
    new = next((layout.new for layout in LAYOUTS.values() if layout.old == now), None)
    if new is None:
        raise Refused("this display is already repartitioned" if is_done(main, spare)
                      else "this display's partitions are not in a layout this script knows")
    entries = bytearray(main[2 * SECTOR:])
    for at in range(0, len(entries), 128):
        name = entries[at + 56:at + 128].decode("utf-16le").rstrip("\0")
        if name in new:
            struct.pack_into("<QQ", entries, at + 32, *new[name])

    def header(old: bytes) -> bytes:
        head = bytearray(old)
        struct.pack_into("<I", head, 88, zlib.crc32(entries))
        struct.pack_into("<I", head, 16, 0)
        struct.pack_into("<I", head, 16, zlib.crc32(head[:92]))
        return bytes(head)
    return main[:SECTOR] + header(main[SECTOR:2 * SECTOR]) + bytes(entries), bytes(entries) + header(spare[-SECTOR:])


def image_size(head: bytes, file_size: int) -> int:
    """An image's size on the partition, unpacked when it is a sparse one."""
    if len(head) >= 28 and struct.unpack_from("<I", head)[0] == 0xED26FF3A:
        block, blocks = struct.unpack_from("<II", head, 12)
        return block * blocks
    return file_size


def too_big(sizes: dict, table: list) -> list:
    """The images that do not fit their partition."""
    room = {p.name: (p.last - p.first + 1) * SECTOR for p in table}
    return [name for name, size in sizes.items() if size > room[IMAGES[name]]]


def run(*command, data=False, seconds=60):
    done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=seconds)
    if done.returncode:
        said = (done.stderr or done.stdout).decode(errors="replace").strip()
        raise Refused(f"{' '.join(command[:4])} failed: {said}")
    return done.stdout if data else done.stdout.decode(errors="replace").strip()


class Display:
    """A display over USB."""

    def __init__(self):
        serial = os.environ.get("ADB_SERIAL")
        self.adb = ["adb"] + (["-s", serial] if serial else [])
        self.fastboot = ["fastboot"] + (["-s", serial] if serial else [])

    def shell(self, command: str) -> str:
        return run(*self.adb, "shell", command)

    def read(self) -> tuple:
        """Both copies of the table, from the disk and not from memory."""
        self.shell("sync; echo 3 > /proc/sys/vm/drop_caches")
        sectors = int(self.shell("cat /sys/block/mmcblk0/size"))
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "table"
            self.shell(f"cd /data/local/tmp && dd if={DISK} of=table bs=512 count=34 2>/dev/null && "
                       f"dd if={DISK} of=table bs=512 skip={sectors - 33} seek=34 count=33 conv=notrunc 2>/dev/null")
            run(*self.adb, "pull", "/data/local/tmp/table", str(copy))
            self.shell("rm /data/local/tmp/table")
            data = copy.read_bytes()
        return data[:TABLE], data[TABLE:]

    def put(self, data: bytes, sector: int) -> None:
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "table"
            copy.write_bytes(data)
            run(*self.adb, "push", str(copy), "/data/local/tmp/table")
        self.shell(f"dd if=/data/local/tmp/table of={DISK} bs=512 seek={sector} conv=notrunc,fsync 2>/dev/null; "
                   "rm /data/local/tmp/table")

    def check(self) -> None:
        run(*self.adb, "root")
        run(*self.adb, "wait-for-device")
        if self.shell("getprop ro.product.vendor.device") != "amber":
            raise Refused("this is not a Lenovo Smart Display 8 that runs this system")
        if self.shell("getprop ro.boot.slot_suffix") != "_b":
            raise Refused("the display did not start from slot B")
        if self.shell("id -u") != "0":
            raise Refused("adb has no root access")


def show(before: list, after: list) -> None:
    print(f"{'':18}{'now':>10}{'new':>10}")
    for a, b in zip(before, after):
        if (a.first, a.last) != (b.first, b.last):
            print(f"{a.name:18}{(a.last - a.first + 1) / MB:>7.0f} MB{(b.last - b.first + 1) / MB:>7.0f} MB")
    print("All other partitions stay as they are.")


def write(display: Display, image: Path, main: bytes, spare: bytes) -> None:
    new_main, new_spare = new_table(main, spare)
    with zipfile.ZipFile(image) as zipped, tempfile.TemporaryDirectory(dir=image.resolve().parent) as folder:
        sizes = {}
        for name in IMAGES:
            with zipped.open(f"{name}.img") as f:
                sizes[name] = image_size(f.read(28), zipped.getinfo(f"{name}.img").file_size)
        big = too_big(sizes, read_table(new_main, new_spare))
        if big:
            raise Refused(f"{', '.join(big)} of this image does not fit the new partitions")
        for name in IMAGES:
            zipped.extract(f"{name}.img", folder)
        print("\nThis ERASES user storage: Kiosk Satellite, its settings and all files. It cannot be undone.")
        if input("Type ERASE to go on: ") != "ERASE":
            raise Refused("nothing was written")
        end = int(display.shell("cat /sys/block/mmcblk0/size")) - 33
        # The second copy first: until the first one is written, the display still starts as before.
        display.put(new_spare, end)
        display.put(new_main, 0)
        if display.read() != (new_main, new_spare):
            display.put(main, 0)
            display.put(spare, end)
            same = display.read() == (main, spare)
            raise Refused("the new table did not read back right. " + (
                "The old one is back; nothing changed." if same
                else "The old one did not either. DO NOT restart the display."))
        print("The new partition table is written.")
        run(*display.adb, "reboot", "bootloader")
        time.sleep(3)
        for _ in range(40):
            try:
                if run(*display.fastboot, "devices", seconds=10):
                    break
            except (Refused, subprocess.TimeoutExpired):
                pass
            time.sleep(1)
        else:
            raise Refused("the new table is written, but the display is not in fastboot. See the guide")
        for name, partition in IMAGES.items():
            print(f"writing {name}", flush=True)
            run(*display.fastboot, "flash", partition, str(Path(folder) / f"{name}.img"), seconds=600)
        run(*display.fastboot, "erase", "userdata", seconds=300)
        run(*display.fastboot, "set_active", "b")
        run(*display.fastboot, "reboot")
        print("Done. The first start takes longer.")


def main() -> None:
    if (sys.argv[1:2], len(sys.argv)) not in ((["show"], 2), (["write"], 3)):
        sys.exit(__doc__)
    try:
        display = Display()
        display.check()
        now = display.read()
        if is_done(*now):
            sys.exit("This display is already repartitioned.")
        show(read_table(*now), read_table(*new_table(*now)))
        if sys.argv[1] == "write":
            write(display, Path(sys.argv[2]), *now)
    except (Refused, OSError, KeyError, zipfile.BadZipFile, subprocess.TimeoutExpired) as problem:
        sys.exit(f"Stopped: {problem}")


if __name__ == "__main__":
    main()
