#!/usr/bin/env python3
"""The new partition table keeps everything that is not the system or user storage."""
import importlib
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
parts = importlib.import_module("repartition-amber")

DISK = 7405568
OURS = {"system_a", "system_b", "vendor_a", "vendor_b", "oem_a", "oem_b", "vbmeta_a", "vbmeta_b", "userdata"}


def table(layout, disk=DISK):
    """Both copies of a partition table, as a display has them, with IDs of our own."""
    entries = b""
    for number, (name, first, last) in enumerate(layout, 1):
        entries += (bytes([number]) * 16 + bytes([200, number]) * 8 + struct.pack("<QQQ", first, last, number << 48)
                    + name.encode("utf-16le").ljust(72, b"\0"))
    entries = entries.ljust(128 * 128, b"\0")

    def header(mine, other, where):
        head = struct.pack("<8sIIIIQQQQ16sQIII", b"EFI PART", 0x10000, 92, 0, 0, mine, other, 34, disk - 34,
                           b"D" * 16, where, 128, 128, zlib.crc32(entries))
        return (head[:16] + struct.pack("<I", zlib.crc32(head)) + head[20:]).ljust(512, b"\0")
    return (b"\0" * 510 + b"\x55\xaa" + header(1, disk - 1, 2) + entries, entries + header(disk - 1, 1, disk - 33))


class NewTable(unittest.TestCase):
    def each(self):
        for name, layout in parts.LAYOUTS.items():
            with self.subTest(name):
                yield layout.old, table(layout.old)

    def test_only_positions_of_our_partitions_change(self):
        for old, (main, spare) in self.each():
            new_main, new_spare = parts.new_table(main, spare, "b")
            before, after = parts.read_table(main, spare), parts.read_table(new_main, new_spare)
            self.assertEqual(len(before), len(after))
            for a, b in zip(before, after):
                self.assertEqual((a.name, a.identity), (b.name, b.identity))
                if a.name not in OURS:
                    self.assertEqual((a.first, a.last), (b.first, b.last), a.name)
            self.assertEqual(main[:512], new_main[:512])

    def test_nothing_overlaps_or_leaves_the_disk(self):
        for _, (main, spare) in self.each():
            rows = sorted(parts.read_table(*parts.new_table(main, spare, "b")), key=lambda p: p.first)
            self.assertGreaterEqual(rows[0].first, 34)
            self.assertLessEqual(rows[-1].last, DISK - 34)
            for a, b in zip(rows, rows[1:]):
                self.assertLess(a.last, b.first, f"{a.name} and {b.name}")

    def test_sizes(self):
        for _, (main, spare) in self.each():
            mb = {p.name: (p.last - p.first + 1) / 2048 for p in parts.read_table(*parts.new_table(main, spare, "b"))}
            self.assertEqual((mb["system_b"], mb["vendor_b"], mb["oem_b"]), (768, 128, 307))
            self.assertGreater(mb["userdata"], 2070)

    def test_our_partitions_start_on_whole_megabytes(self):
        for _, (main, spare) in self.each():
            for p in parts.read_table(*parts.new_table(main, spare, "b")):
                if p.name in ("system_b", "vendor_b", "oem_b", "userdata"):
                    self.assertEqual(p.first % 2048 if p.name != "userdata" else p.first % 8, 0, p.name)

    def test_refuses_what_it_does_not_know(self):
        main, spare = table(parts.LAYOUTS["userdata in the middle"].old)
        moved = [(n, f, l + 8 if n == "limits" else l) for n, f, l in parts.LAYOUTS["userdata in the middle"].old]
        for bad in (table(moved), parts.new_table(main, spare, "b"), (main[:600] + b"x" + main[601:], spare),
                    (main, table(parts.LAYOUTS["userdata at the end"].old)[1])):
            with self.assertRaises(parts.Refused):
                parts.new_table(*bad, "b")

    def test_says_when_it_is_already_done(self):
        for _, (main, spare) in self.each():
            self.assertFalse(parts.is_done(main, spare))
            self.assertTrue(parts.is_done(*parts.new_table(main, spare, "b")))

    def test_images_must_fit(self):
        main, spare = table(parts.LAYOUTS["userdata at the end"].old)
        rows = parts.read_table(*parts.new_table(main, spare, "b"))
        good = {"boot": 32 << 20, "system": 512 << 20, "vendor": 128 << 20, "product": 306 << 20, "vbmeta": 65536}
        self.assertEqual(parts.too_big(good, rows), [])
        self.assertEqual(parts.too_big({**good, "product": 500 << 20}, rows), ["product"])


class Fake(parts.Display):
    """A display whose disk is in memory and which breaks the writes it is told to."""

    def __init__(self, main, spare, broken=()):
        self.disk, self.broken, self.writes, self.commands = [main, spare], broken, 0, []
        self.adb, self.fastboot = ["adb"], ["fastboot"]

    def shell(self, command):
        return str(DISK)

    def read(self):
        return tuple(self.disk)

    def put(self, data, sector):
        self.writes += 1
        self.disk[sector != 0] = data[:-1] + b"?" if self.writes in self.broken else data


class Write(unittest.TestCase):
    def go(self, broken=(), answer="ERASE", product=300 << 20):
        self.old = table(parts.LAYOUTS["userdata in the middle"].old)
        display = Fake(*self.old, broken)
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "image.zip"
            with zipfile.ZipFile(image, "w") as z:
                for name in parts.IMAGES:
                    size = product if name == "product" else 4096
                    z.writestr(f"{name}.img", struct.pack("<IIIII", 0xED26FF3A, 0, 0, 4096, size // 4096) + bytes(8))
            with mock.patch.object(parts, "run", lambda *c, **k: display.commands.append(c) or "x"), \
                    mock.patch("builtins.input", lambda _: answer), mock.patch("builtins.print"), \
                    mock.patch.object(parts.time, "sleep"):
                try:
                    parts.write(display, image, *self.old)
                except parts.Refused as problem:
                    return display, str(problem)
        return display, None

    def test_writes_the_table_and_the_images(self):
        display, problem = self.go()
        self.assertIsNone(problem)
        self.assertTrue(parts.is_done(*display.disk))
        flashed = [c[2] for c in display.commands if c[:2] == ("fastboot", "flash")]
        self.assertEqual(sorted(flashed), ["boot_b", "oem_b", "system_b", "vbmeta_b", "vendor_b"])
        self.assertIn(("fastboot", "erase", "userdata"), display.commands)

    def test_puts_the_old_table_back(self):
        for broken in ((1,), (2,)):
            display, problem = self.go(broken)
            self.assertIn("nothing changed", problem)
            self.assertEqual(tuple(display.disk), self.old)
            self.assertEqual(display.commands, [])
        self.assertIn("DO NOT restart", self.go((2, 3))[1])

    def test_writes_nothing_without_a_yes_or_with_a_big_image(self):
        for kwargs in ({"answer": "yes"}, {"product": 500 << 20}):
            display, problem = self.go(**kwargs)
            self.assertIsNotNone(problem)
            self.assertEqual((display.writes, display.commands), (0, []))


if __name__ == "__main__":
    unittest.main(exit=False, verbosity=0).result.wasSuccessful() or sys.exit(1)
    print("PASS amber partitions")
