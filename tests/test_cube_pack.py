#!/usr/bin/env python3
"""The release zip has the images under the names of the clock's partitions."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts/pack-cube-images.py"


class Pack(unittest.TestCase):
    def pack(self, names):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        source, target = Path(folder.name) / "in.zip", Path(folder.name) / "out.zip"
        with zipfile.ZipFile(source, "w") as images:
            for name in names:
                images.writestr(f"{name}.img", f"{name} data" * 1000)
        done = subprocess.run([sys.executable, SCRIPT, source, "2026.12.8-r1", target], capture_output=True, text=True)
        return done, target

    def test_product_goes_to_the_oem_partition(self):
        done, target = self.pack(("boot", "system", "vendor", "product", "vbmeta", "userdata"))
        self.assertEqual(done.returncode, 0, done.stderr)
        with zipfile.ZipFile(target) as release:
            self.assertEqual(sorted(release.namelist()),
                             ["boot.img", "oem.img", "release.json", "system.img", "vbmeta.img", "vendor.img"])
            self.assertEqual(release.read("oem.img"), b"product data" * 1000)
            about = json.loads(release.read("release.json"))
        self.assertEqual((about["device"], about["release"]), ("cube", "2026.12.8-r1"))
        self.assertEqual(about["sha256"]["oem.img"], hashlib.sha256(b"product data" * 1000).hexdigest())

    def test_a_missing_image_stops_it(self):
        done, target = self.pack(("boot", "system", "vendor", "vbmeta"))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("product.img", done.stderr)
        self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
