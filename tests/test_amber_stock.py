#!/usr/bin/env python3
"""The stock partitions come out of the firmware's disk image whole."""
import io
import struct
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import importlib

stock = importlib.import_module("extract-amber-stock")
SECTOR = 512


def disk(partitions, sectors=200, entry_size=128):
    image = bytearray(b"\xaa" * sectors * SECTOR)
    header = bytearray(92)
    header[:8] = b"EFI PART"
    struct.pack_into("<Q", header, 72, 2)
    struct.pack_into("<II", header, 80, len(partitions), entry_size)
    image[SECTOR:SECTOR + 92] = header
    for i, (name, first, content) in enumerate(partitions):
        entry = uuid.uuid4().bytes * 2 + struct.pack("<QQQ", first, first + len(content) // SECTOR - 1, 0)
        entry += name.encode("utf-16-le").ljust(72, b"\0")
        at = 2 * SECTOR + i * entry_size
        image[at:at + entry_size] = entry
        image[first * SECTOR:first * SECTOR + len(content)] = content
    return bytes(image)


class Pipe(io.BytesIO):
    """Like a pipe: short reads and no seeking."""
    def read(self, size=-1):
        return super().read(min(size, 700) if size > 0 else size)

    def seek(self, *_):
        raise io.UnsupportedOperation


class Extract(unittest.TestCase):
    def setUp(self):
        self.out = Path(tempfile.mkdtemp())
        self.vendor = bytes(range(256)) * 2 * 3
        self.system = b"\x01\x02" * 256 * 20
        self.image = disk([("vendor_a", 60, self.vendor), ("system_a", 100, self.system), ("other", 40, b"x" * 512)])

    def test_writes_only_the_named_partitions(self):
        stock.extract(Pipe(self.image), self.out, ["system_a", "vendor_a"])
        self.assertEqual((self.out / "vendor_a.img").read_bytes(), self.vendor)
        self.assertEqual((self.out / "system_a.img").read_bytes(), self.system)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["system_a.img", "vendor_a.img"])

    def test_refuses_a_missing_partition(self):
        with self.assertRaisesRegex(ValueError, "oem_a"):
            stock.extract(Pipe(self.image), self.out, ["oem_a"])

    def test_refuses_an_image_that_ends_early(self):
        with self.assertRaisesRegex(ValueError, "ends"):
            stock.extract(Pipe(self.image[:105 * SECTOR]), self.out, ["system_a"])

    def test_refuses_what_is_not_a_disk(self):
        with self.assertRaisesRegex(ValueError, "partition table"):
            stock.extract(Pipe(b"\0" * 4096), self.out, ["system_a"])


if __name__ == "__main__":
    unittest.main()
