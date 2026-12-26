#!/usr/bin/env python3
"""The release zip: TWRP installs it, and EchoService recognises it."""
import hashlib
import importlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
pack = importlib.import_module("pack-amber-update")
SERVICE = (ROOT / "common/echo-service/src/me/jxl/echo/service/SystemUpdate.java").read_text()

RAW = {"boot": b"B" * 9000, "vbmeta": b"V" * 8192, "vendor": b"N" * 12288, "product": b"P" * 4096,
       "system": b"S" * 4096 + b"\0" * 8192 + b"\1\2\3\4" * 1024}


def sparse(chunks, blocks):
    head = struct.pack("<IHHHHIIII", 0xED26FF3A, 1, 0, 28, 12, 4096, blocks, len(chunks), 0)
    return head + b"".join(struct.pack("<HHII", kind, 0, count, 12 + len(data)) + data for kind, count, data in chunks)


class Package(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        with zipfile.ZipFile(self.dir / "img.zip", "w") as images:
            for name, data in RAW.items():
                if name == "system":
                    data = sparse([(0xCAC1, 1, b"S" * 4096), (0xCAC3, 2, b""), (0xCAC2, 1, b"\1\2\3\4")], 4)
                images.writestr(f"{name}.img", data)
            images.writestr("userdata.img", b"never")
        self.zip = self.dir / "update.zip"
        pack.pack(self.dir / "img.zip", "2026.12.1", self.zip)
        # A display: a file for each partition, and the two programs that ask about them.
        self.slot = self.dir / "slot"
        self.slot.mkdir()
        for name in RAW:
            (self.slot / name).write_bytes(b"old!" * 8192)
        tools = self.dir / "bin"
        tools.mkdir()
        for name, text in (("getprop", 'echo "${DEVICE:-amber}"'), ("blockdev", 'stat -c %s "$2"'), ("umount", ":")):
            (tools / name).write_text(f"#!/bin/sh\n{text}\n")
            (tools / name).chmod(0o755)
        with zipfile.ZipFile(self.zip) as made:
            self.updater = self.dir / "update-binary"
            self.updater.write_bytes(made.read("META-INF/com/google/android/update-binary"))

    def install(self, **env):
        return subprocess.run(["sh", self.updater, "3", "1", self.zip], capture_output=True, text=True,
                              env={**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}",
                                   "AMBER_SLOT": str(self.slot), **env})

    def untouched(self):
        return all((self.slot / name).read_bytes() == b"old!" * 8192 for name in RAW)

    def test_writes_every_image_whole(self):
        done = self.install()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for name, data in RAW.items():
            self.assertEqual((self.slot / name).read_bytes()[:len(data)], data, name)

    def test_boot_and_vbmeta_go_last(self):
        """The recovery stays startable until everything else is in place."""
        said = self.install().stdout
        order = re.findall(r"Writing (\w+)", said)
        self.assertEqual(set(order[:3]), {"system", "vendor", "product"})
        self.assertEqual(order[3:], ["boot", "vbmeta"])

    def test_refuses_another_device(self):
        self.assertNotEqual(self.install(DEVICE="crown").returncode, 0)
        self.assertTrue(self.untouched())

    def test_refuses_a_partition_too_small(self):
        (self.slot / "product").write_bytes(b"x" * 100)
        done = self.install()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("product", done.stdout)
        self.assertEqual((self.slot / "system").read_bytes(), b"old!" * 8192)

    def test_refuses_a_damaged_zip(self):
        damaged = self.dir / "damaged.zip"
        with zipfile.ZipFile(self.zip) as good, zipfile.ZipFile(damaged, "w") as bad:
            for name in good.namelist():
                bad.writestr(name, b"other" if name == "vendor.img" else good.read(name))
        self.zip = damaged
        self.assertNotEqual(self.install().returncode, 0)
        self.assertTrue(self.untouched())

    def test_twrp_update_knows_when_the_system_was_written(self):
        """common/ota/twrp-update.sh stays in TWRP after a failure behind this line."""
        marker = re.search(r'grep -q "([^"]+)" "\$OUT"', (ROOT / "common/ota/twrp-update.sh").read_text()).group(1)
        self.assertIn(marker, self.install().stdout)
        self.assertNotIn(marker, self.install(DEVICE="crown").stdout)

    def test_a_write_that_fails_is_noticed(self):
        """Even when the partition already holds the same image, which reads back right."""
        for name, data in RAW.items():
            (self.slot / name).write_bytes(data)
        (self.slot / "vendor").chmod(0o444)
        done = self.install()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("vendor", done.stdout)

    def test_errors_do_not_overwrite_the_log(self):
        """twrp-update.sh sends output and errors to one file, opened without append."""
        noisy = self.dir / "bin/unzip"
        noisy.write_text(f'#!/bin/sh\necho "an error long enough to cover a line" >&2\nexec {shutil.which("unzip")} "$@"\n')
        noisy.chmod(0o755)
        with open(self.dir / "out", "w") as log:
            subprocess.run(["sh", self.updater, "3", "1", self.zip], stdout=log, stderr=log,
                           env={**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}",
                                "AMBER_SLOT": str(self.slot)})
        self.assertIn("Patching system image", (self.dir / "out").read_text())

    def test_echo_service_recognises_it(self):
        names = dict(re.findall(r'String (METADATA|RELEASE_PROP|UPDATE_BINARY) = "([^"]+)"', SERVICE))
        with zipfile.ZipFile(self.zip) as made:
            self.assertIn("pre-device=amber\n", made.read(names["METADATA"]).decode())
            self.assertIn("ro.echo.release=2026.12.1\n", made.read(names["RELEASE_PROP"]).decode())
            self.assertIn(names["UPDATE_BINARY"], made.namelist())
            self.assertNotIn("userdata.img", made.namelist())
            self.assertEqual(hashlib.sha256(made.read("system.img")).digest(), hashlib.sha256(RAW["system"]).digest())


class Published(unittest.TestCase):
    """What the display looks for is what the pipeline publishes."""
    def test_the_repository(self):
        publish = (ROOT / "scripts/ci/publish.py").read_text()
        repository = re.search(r'"GITHUB_REPO", "([^"]+)"', publish).group(1)
        self.assertIn(f'"https://api.github.com/repos/{repository}/releases?per_page=100"', SERVICE)
        self.assertIn('tag = f"amber-{release}"', publish)

    def test_one_zip_with_the_codename(self):
        build = (ROOT / "scripts/ci/build-release.sh").read_text()
        publish = (ROOT / "scripts/ci/publish-release.sh").read_text()
        name = re.search(r'^name="([^"]+)"', build, re.M).group(1).replace("$release", "R")
        self.assertEqual(name, re.search(r'^name="([^"]+)"', publish, re.M).group(1).replace("$RELEASE", "R"))
        self.assertTrue(name.endswith("-R-amber.zip"), name)

    def test_signing(self):
        with tempfile.TemporaryDirectory() as folder:
            key, image = Path(folder) / "key.pem", Path(folder) / "x-amber.zip"
            image.write_bytes(b"zip")
            subprocess.run(["openssl", "genrsa", "-out", key, "2048"], check=True, capture_output=True)
            done = subprocess.run([ROOT / "scripts/sign-release.sh", image], capture_output=True, text=True,
                                  env={**os.environ, "LIDAR_OTA_KEY": str(key)})
        # Another key: it signs, and then finds that the display would refuse it.
        self.assertNotIn("codename", done.stderr)
        self.assertNotEqual(done.returncode, 0)

    def test_both_projects_share_the_key(self):
        """The pipelines sign with one private key."""
        self.assertEqual((ROOT / "common/ota/release-key.pem").read_text(),
                         (ROOT / "common/dot/ota/release-key.pem").read_text())


if __name__ == "__main__":
    unittest.main()
