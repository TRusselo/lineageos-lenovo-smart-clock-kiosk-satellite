#!/usr/bin/env python3
"""The image checks find what would keep a Lenovo Smart Display from starting."""
import importlib
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
check = importlib.import_module("check-amber-image")

CMDLINE = ("console=ttyMSM0,115200,n8 androidboot.hardware=msm8x53 androidboot.boot_devices=soc/7824900.sdhci "
           "firmware_class.path=/vendor/firmware androidboot.selinux=permissive")


def boot(kernel=b"K" * 5000, ramdisk=98, address=0x10008000, cmdline=CMDLINE, version=0):
    head = struct.pack("<8s10I", b"ANDROID!", len(kernel), address, ramdisk, 0x11000000, 0, 0x10F00000,
                       0x10000100, 2048, version, 0)
    head += b"\0" * 16 + cmdline.encode().ljust(512, b"\0")
    return head.ljust(2048, b"\0") + kernel


def vbmeta(flags=1, minor=0, parts=("boot", "system", "vendor", "product"), root=True):
    descriptors = b""
    for part in parts:
        name = part.encode()
        if part == "boot":
            body = struct.pack(">Q32sIIII60x", 0, b"sha256", len(name), 0, 0, 0) + name
            tag = 2
        else:
            body = struct.pack(">IQQQIIIQQ32sIIII60x", 1, 0, 0, 0, 0, 0, 0, 0, 0, b"sha1", len(name), 0, 0, 0) + name
            tag = 1
        body += b"\0" * (-len(body) % 8)
        descriptors += struct.pack(">QQ", tag, len(body)) + body
    if root:
        line = b"root=PARTUUID=$(ANDROID_SYSTEM_PARTUUID)"
        body = struct.pack(">II", 2, len(line)) + line
        body += b"\0" * (-len(body) % 8)
        descriptors += struct.pack(">QQ", 3, len(body)) + body
    head = struct.pack(">4sII", b"AVB0", 1, minor) + struct.pack(">QQ", 0, len(descriptors))
    head += struct.pack(">I10Q", 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, len(descriptors))
    head += struct.pack(">QI", 0, flags)
    return head.ljust(256, b"\0") + descriptors


class Boot(unittest.TestCase):
    def test_accepts_the_right_one(self):
        self.assertEqual(check.boot_problems(boot(), b"K" * 5000), [])

    def test_names_each_problem(self):
        for wrong, word in ((dict(kernel=b"X" * 5000), "kernel"), (dict(ramdisk=0), "ramdisk"),
                            (dict(address=0x80008000), "address"), (dict(version=2), "version"),
                            (dict(cmdline="quiet"), "command line")):
            with self.subTest(word):
                problems = check.boot_problems(boot(**wrong), b"K" * 5000)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(word, problems[0])


class Vbmeta(unittest.TestCase):
    def test_accepts_the_right_one(self):
        self.assertEqual(check.vbmeta_problems(vbmeta()), [])

    def test_names_each_problem(self):
        for wrong, word in ((dict(flags=0), "flags"), (dict(minor=1), "1.0"), (dict(root=False), "root"),
                            (dict(parts=("boot", "system", "vendor")), "product")):
            with self.subTest(word):
                problems = check.vbmeta_problems(vbmeta(**wrong))
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(word, problems[0])

    def test_refuses_other_files(self):
        self.assertEqual(len(check.vbmeta_problems(b"nope" * 100)), 1)


class Libraries(unittest.TestCase):
    """Lenovo's libraries find every function they need in this image."""
    LIBS = {"SYSTEM/lib/libsparse.so": ([], set(), {"_Z12sparse_crc32jPKvj"}),
            "SYSTEM/lib/libc.so": ([], set(), {"read"}),
            "VENDOR/lib/librecovery_updater_msm.so": (["libsparse.so", "libc.so"], {"sparse_crc32", "read"}, set()),
            "VENDOR/lib/libsparse_shim.so": ([], set(), {"sparse_crc32"})}

    def test_names_a_function_nothing_offers(self):
        problems = check.library_problems(["VENDOR/lib/librecovery_updater_msm.so"], self.LIBS, {})
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("sparse_crc32", problems[0])

    def test_counts_the_adapter(self):
        shims = {"VENDOR/lib/librecovery_updater_msm.so": ["libsparse_shim.so"]}
        self.assertEqual(check.library_problems(["VENDOR/lib/librecovery_updater_msm.so"], self.LIBS, shims), [])

    def test_names_a_missing_library(self):
        libs = {"VENDOR/lib/a.so": (["libgone.so"], set(), set())}
        self.assertIn("libgone.so", check.library_problems(["VENDOR/lib/a.so"], libs, {})[0])

    def test_reads_a_real_library(self):
        with tempfile.TemporaryDirectory() as folder:
            source, library = Path(folder) / "a.c", Path(folder) / "a.so"
            source.write_text("extern int wanted(void); int offered(void) { return wanted(); }")
            subprocess.run(["cc", "-shared", "-fPIC", "-nostdlib", "-o", library, source], check=True)
            _, wants, offers = check.library(library.read_bytes())
        self.assertIn("wanted", wants)
        self.assertIn("offered", offers)


class Size(unittest.TestCase):
    def test_sparse_images_count_unpacked(self):
        sparse = struct.pack("<IHHHHIIII", 0xED26FF3A, 1, 0, 28, 12, 4096, 1000, 3, 0)
        self.assertEqual(check.image_size(sparse, 500), 4096000)
        self.assertEqual(check.image_size(b"\0" * 64, 500), 500)


class Script(unittest.TestCase):
    def test_check_image_needs_no_update_zip(self):
        root = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "tree"
            files = tree / "out/target/product/amber/obj/PACKAGING/target_files_intermediates"
            files.mkdir(parents=True)
            with zipfile.ZipFile(files / "lineage_amber-target_files-1.zip", "w") as target:
                target.writestr("SYSTEM/build.prop", "")
            done = subprocess.run([root / "scripts/check-image.sh"], capture_output=True, text=True,
                                  env={**os.environ, "DEVICE": "amber", "LINEAGE_TREE": str(tree),
                                       "ECHO_WORKSPACE": tmp})
        self.assertIn("missing IMAGES/boot.img", done.stdout, done.stderr)


if __name__ == "__main__":
    unittest.main()
