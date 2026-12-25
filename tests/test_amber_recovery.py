#!/usr/bin/env python3
"""The recovery for the Lenovo Smart Display 8 is made from the Echo Show 8's TWRP."""
import gzip
import importlib
import lzma
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
recovery = importlib.import_module("make-amber-recovery")

LIBRARY = b"\0" * recovery.TOUCH_AT + recovery.TOUCH_ECHO + b"rest"
FILES = {
    "init.rc": (0o100750, b"on fs\n    mkdir /dev/usb-ffs 0770 shell shell\n    mount functionfs adb /dev/usb-ffs/adb uid=2000\n"
                          b"    write /sys/class/android_usb/android0/enable 0\n    start ueventd\n"),
    "init.recovery.mt8163.rc": (0o100750, b"mediatek"),
    "prop.default": (0o100644, b"ro.product.model=Echo Show 8\nro.product.device=crown\nro.twrp.version=3.7.0_9-0\n"
                               b"ro.build.fingerprint=Amazon/omni_crown\n"),
    "default.prop": (0o120777, b"prop.default"),
    "etc/python/lib/abc.py": (0o100644, b"python"),
    "etc/recovery.fstab": (0o100644, b"/dev/block/mmcblk0p16 /system"),
    "sbin": (0o040755, b""),
    "sbin/recovery": (0o100755, b"\x7fELF"),
    "sbin/libminuitwrp.so": (0o100755, LIBRARY),
}


def image(ramdisk):
    kernel = b"K" * 3000
    head = struct.pack("<8s10I", b"ANDROID!", len(kernel), 0, len(ramdisk), 0, 0, 0, 0, 2048, 0, 0).ljust(2048, b"\0")
    return head + kernel.ljust(4096, b"\0") + ramdisk


class Cpio(unittest.TestCase):
    def test_reads_what_it_writes(self):
        self.assertEqual(recovery.read_cpio(recovery.write_cpio(FILES)), FILES)

    def test_same_files_same_bytes(self):
        turned = dict(reversed(list(FILES.items())))
        self.assertEqual(recovery.pack(FILES), recovery.pack(turned))

    def test_finds_the_ramdisk_in_a_boot_image(self):
        self.assertEqual(recovery.read_cpio(recovery.ramdisk(image(recovery.pack(FILES)))), FILES)


    def test_the_echo_s_is_packed_with_lzma(self):
        packed = lzma.compress(recovery.write_cpio(FILES), format=lzma.FORMAT_ALONE)
        self.assertEqual(recovery.read_cpio(recovery.ramdisk(image(packed))), FILES)


class Adapt(unittest.TestCase):
    def setUp(self):
        self.done = recovery.adapt(FILES)

    def test_turns_the_picture_and_the_touch(self):
        self.assertIn(b"\npersist.twrp.rotation=270\n", self.done["prop.default"][1])
        library = self.done["sbin/libminuitwrp.so"][1]
        self.assertEqual(len(library), len(LIBRARY))
        self.assertEqual(library[recovery.TOUCH_AT:][:14], recovery.TOUCH_AMBER)
        self.assertEqual(library[recovery.TOUCH_AT + 14:], b"rest")

    def test_refuses_another_twrp(self):
        other = {**FILES, "sbin/libminuitwrp.so": (0o100755, b"\0" * 90000)}
        with self.assertRaises(ValueError):
            recovery.adapt(other)

    def test_says_what_it_runs_on(self):
        text = self.done["prop.default"][1].decode()
        self.assertIn("ro.product.device=amber\n", text)
        self.assertIn("ro.product.model=Lenovo Smart Display 8\n", text)
        self.assertNotIn("crown", text)

    def test_leaves_the_echo_out(self):
        for name in ("init.recovery.mt8163.rc", "etc/python/lib/abc.py"):
            self.assertNotIn(name, self.done)
        init = self.done["init.rc"][1]
        self.assertNotIn(b"android_usb", init)
        self.assertNotIn(b"functionfs", init)
        self.assertIn(b"start ueventd", init)

    def test_uses_the_partitions_of_the_slot_that_started(self):
        fstab = self.done["etc/recovery.fstab"][1].decode()
        self.assertNotRegex(fstab, r"_[ab]\s")
        rows = [line.split()[:2] for line in fstab.splitlines() if line and not line.startswith("#")]
        links = self.done["init.recovery.msm8x53.rc"][1].decode()
        for device, mount in rows:
            if device.startswith("/dev/block/slot/"):
                self.assertIn(f"${{ro.boot.slot_suffix}} {device}\n", links, mount)
        self.assertLessEqual({"/boot", "/system", "/vendor", "/product", "/data", "/misc"}, {row[1] for row in rows})

    def test_never_offers_the_protected_partitions(self):
        fstab = self.done["etc/recovery.fstab"][1].decode()
        for name in ("persist", "aboot", "sbl1", "tz", "rpm", "devinfo", "modem", "fsg", "factory"):
            self.assertNotIn(f"/{name}", fstab)


class Size(unittest.TestCase):
    def test_a_ramdisk_that_does_not_fit_is_refused(self):
        self.assertEqual(recovery.room(20960007), 12521472)
        with tempfile.TemporaryDirectory() as folder:
            source, kernel = Path(folder) / "twrp.img", Path(folder) / "zImage"
            source.write_bytes(image(recovery.pack(FILES)))
            kernel.write_bytes(b"K" * (33554432 - 69632 - 2048))
            with self.assertRaises(ValueError):
                recovery.make(source, kernel)
            kernel.write_bytes(b"K" * 5000)
            self.assertTrue(gzip.decompress(recovery.make(source, kernel)).startswith(b"070701"))


if __name__ == "__main__":
    unittest.main()
