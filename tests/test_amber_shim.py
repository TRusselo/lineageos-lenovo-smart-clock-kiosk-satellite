"""The adapter for Lenovo's boot control library gives the CRC-32 its partition table code needs."""
import ctypes
import os
import pathlib
import random
import subprocess
import tempfile
import unittest
import zlib

SOURCE = pathlib.Path(__file__).resolve().parent.parent / "sources/device/lenovo/amber/shims/sparse_crc32.c"


class SparseCrc32Test(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        library = os.path.join(self.folder.name, "shim.so")
        subprocess.run(["cc", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror", "-o", library, str(SOURCE)], check=True)
        self.crc = ctypes.CDLL(library).sparse_crc32
        self.crc.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32]
        self.crc.restype = ctypes.c_uint32

    def test_known_value(self):
        self.assertEqual(self.crc(0, b"123456789", 9), 0xCBF43926)

    def test_matches_zlib_in_one_go_and_in_parts(self):
        numbers = random.Random(1)
        data = bytes(numbers.getrandbits(8) for _ in range(16384))
        for size in (0, 1, 92, 512, 16384):
            self.assertEqual(self.crc(0, data, size), zlib.crc32(data[:size]))
        self.assertEqual(self.crc(self.crc(0, data, 92), data[92:], 420), zlib.crc32(data[:512]))


if __name__ == "__main__":
    unittest.main()
