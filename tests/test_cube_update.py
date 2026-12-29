#!/usr/bin/env python3
"""The clock updates itself: the zip's installer, the service that runs it, and both ways to start it."""
import hashlib
import importlib
import json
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
pack = importlib.import_module("pack-cube-images")
JAVA = (ROOT / "common/echo-service/src/me/jxl/echo/service/SystemUpdate.java").read_text()
RC = (ROOT / "sources/device/lenovo/cube/init/init.mt8167.rc").read_text()
RUNNER = ROOT / "sources/device/lenovo/cube/init/cube-update.sh"
UPDATER_PATCHES = ROOT / "patches/cube/packages/apps/Updater"

RAW = {"boot": b"B" * 9000, "vbmeta": b"V" * 8192, "vendor": b"N" * 12288, "oem": b"P" * 4096,
       "system": b"S" * 4096 + b"\0" * 8192 + b"\1\2\3\4" * 1024}
OLD = b"old!" * 8192
BUILD = "ro.build.date.utc=1798240921\nro.lineage.build.version=18.1\nro.lineage.releasetype=UNOFFICIAL\nro.other=1\n"

# bootctl of a clock whose slots are the files prio0/ok0 and prio1/ok1.
BOOTCTL = """cd "$CUBE_STATE"; echo "$*" >>calls
case $1 in
    get-current-slot) [ "$(cat suffix)" = _a ] && echo 0 || echo 1 ;;
    is-slot-marked-successful) [ "$(cat ok$2)" = 1 ] ;;
    is-slot-bootable) [ "$(cat prio$2)" != 0 ] ;;
    set-slot-as-unbootable) echo 0 >prio$2; echo 0 >ok$2 ;;
    set-active-boot-slot) [ -z "$STUCK" ] || exit 1; echo 14 >prio$((1 - $2)); echo 15 >prio$2; echo 0 >ok$2 ;;
esac"""


def sparse(chunks, blocks):
    head = struct.pack("<IHHHHIIII", 0xED26FF3A, 1, 0, 28, 12, 4096, blocks, len(chunks), 0)
    return head + b"".join(struct.pack("<HHII", kind, 0, count, 12 + len(data)) + data for kind, count, data in chunks)


class Clock(unittest.TestCase):
    """A clock made of files, running slot A."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        with zipfile.ZipFile(self.dir / "img.zip", "w") as images:
            for name, data in RAW.items():
                if name == "system":
                    data = sparse([(0xCAC1, 1, b"S" * 4096), (0xCAC3, 2, b""), (0xCAC2, 1, b"\1\2\3\4")], 4)
                images.writestr(f"{'product' if name == 'oem' else name}.img", data)
        (self.dir / "build.prop").write_text(BUILD)
        self.ota = self.dir / "ota"
        self.ota.mkdir()
        self.zip = self.ota / "update.zip"
        pack.pack(self.dir / "img.zip", "2026.12.9-r1", self.dir / "build.prop", self.zip)
        with zipfile.ZipFile(self.zip) as made:
            (self.ota / "update-binary").write_bytes(made.read("META-INF/com/google/android/update-binary"))
        self.parts, self.state, self.bin = (self.dir / n for n in ("parts", "state", "bin"))
        for made in (self.parts, self.state, self.bin):
            made.mkdir()
        for name in RAW:
            for slot in "ab":
                (self.parts / f"{name}_{slot}").write_bytes(OLD)
        for name, text in (("suffix", "_a"), ("prio0", "15"), ("ok0", "1"), ("prio1", "14"), ("ok1", "1")):
            (self.state / name).write_text(text)
        self.tool("bootctl", BOOTCTL)
        self.tool("getprop", 'case $1 in ro.product.device) echo "${DEVICE:-cube}" ;; ro.boot.slot_suffix) '
                             'cat "$CUBE_STATE/suffix" ;; sys.boot_completed) echo "$BOOTED" ;; esac')
        self.tool("blockdev", 'stat -c %s "$2"')
        self.tool("reboot", ': >"$CUBE_STATE/rebooted"')
        self.tool("sleep", ":")
        self.env = {**os.environ, "CUBE_PATH": f"{self.bin}:{os.environ['PATH']}", "CUBE_PARTS": str(self.parts),
                    "CUBE_STATE": str(self.state), "CUBE_DIRS": f"{self.ota} {self.dir}/none"}

    def tool(self, name, text):
        (self.bin / name).write_text(f"#!/bin/sh\n{text}\n")
        (self.bin / name).chmod(0o755)

    def run_it(self, *args, **env):
        done = subprocess.run(["sh", RUNNER, *args], capture_output=True, text=True, env={**self.env, **env})
        self.assertEqual(done.returncode, 0, done.stderr)

    def install(self, **env):
        self.run_it("install", str(self.ota), **env)
        return (self.ota / "result").read_text().strip()

    def slot(self, letter):
        return {name: (self.parts / f"{name}_{letter}").read_bytes() for name in RAW}

    def calls(self):
        return (self.state / "calls").read_text().splitlines()

    def next_slot(self):
        return "a" if int((self.state / "prio0").read_text()) > int((self.state / "prio1").read_text()) else "b"

    def rebooted(self):
        return (self.state / "rebooted").exists()


class Install(Clock):
    def test_the_other_slot_gets_every_image_and_starts_next(self):
        self.assertEqual(self.install(), "ok")
        for name, data in RAW.items():
            self.assertEqual((self.parts / f"{name}_b").read_bytes()[:len(data)], data, name)
        self.assertTrue(all(data == OLD for data in self.slot("a").values()))
        self.assertEqual(self.next_slot(), "b")
        self.assertTrue(self.rebooted())

    def test_from_slot_b_it_writes_slot_a(self):
        (self.state / "suffix").write_text("_b")
        self.assertEqual(self.install(), "ok")
        self.assertTrue(all(data == OLD for data in self.slot("b").values()))
        self.assertEqual(self.slot("a")["system"][:len(RAW["system"])], RAW["system"])
        self.assertEqual(self.next_slot(), "a")

    def test_the_bootloader_never_sees_a_half_written_slot(self):
        self.install()
        calls = [c for c in self.calls() if c.startswith("set-")]
        self.assertEqual(calls, ["set-slot-as-unbootable 1", "set-active-boot-slot 1"])

    def fails(self, wanted, written=False, **env):
        result = self.install(**env)
        self.assertRegex(result, f"^failed .*{wanted}")
        self.assertEqual(self.next_slot(), "a")
        self.assertTrue(all(data == OLD for data in self.slot("a").values()))
        if not written:
            self.assertTrue(all(data == OLD for data in self.slot("b").values()))
        self.assertFalse(self.rebooted())
        self.assertFalse((self.ota / "trial").exists())

    def test_another_device(self):
        self.fails("Smart Clock", DEVICE="amber")

    def test_a_partition_too_small(self):
        (self.parts / "oem_b").write_bytes(b"x" * 100)
        self.install()
        self.assertEqual((self.parts / "system_b").read_bytes(), OLD)
        self.assertEqual(self.next_slot(), "a")

    def test_a_damaged_zip(self):
        good = self.dir / "good.zip"
        self.zip.rename(good)
        with zipfile.ZipFile(good) as read, zipfile.ZipFile(self.zip, "w") as bad:
            for name in read.namelist():
                bad.writestr(name, b"other" if name == "vendor.img" else read.read(name))
        self.fails("vendor")

    def test_a_system_that_is_itself_on_trial(self):
        """The other slot is the only one known to work."""
        (self.state / "ok0").write_text("0")
        self.fails("not proven")

    def test_a_write_that_does_not_stick(self):
        self.tool("head", f'case "$*" in *vendor_b*) echo other ;; *) exec {shutil.which("head")} "$@" ;; esac')
        self.fails("vendor", written=True)
        self.assertEqual((self.state / "prio1").read_text().strip(), "0")

    def test_a_bootloader_that_refuses(self):
        self.fails("start", written=True, STUCK="1")

    def test_no_zip(self):
        self.zip.unlink()
        self.fails("missing")


class Guard(Clock):
    """An updated system that never comes up goes back by itself."""

    def updated(self):
        self.assertEqual(self.install(), "ok")
        (self.state / "suffix").write_text("_b")
        for name in ("calls", "rebooted"):
            (self.state / name).unlink()

    def test_a_system_that_does_not_come_up(self):
        self.updated()
        self.run_it("guard", BOOTED="")
        self.assertEqual(self.next_slot(), "a")
        self.assertTrue(self.rebooted())
        self.assertRegex((self.ota / "result").read_text(), "^failed .*did not start")

    def test_one_that_does(self):
        self.updated()
        self.run_it("guard", BOOTED="1")
        self.assertEqual(self.next_slot(), "b")
        self.assertFalse(self.rebooted())
        self.assertFalse((self.ota / "trial").exists())

    def test_a_first_installation_is_left_alone(self):
        (self.state / "ok0").write_text("0")
        self.run_it("guard", BOOTED="")
        self.assertFalse(self.rebooted())

    def test_after_the_bootloader_went_back(self):
        self.updated()
        (self.state / "suffix").write_text("_a")
        self.run_it("guard", BOOTED="")
        self.assertFalse(self.rebooted())


class Zip(Clock):
    def test_echo_service_and_the_installer_recognise_it(self):
        names = dict(re.findall(r'String (METADATA|RELEASE_PROP|UPDATE_BINARY) = "([^"]+)"', JAVA))
        with zipfile.ZipFile(self.zip) as made:
            self.assertIn("pre-device=cube\n", made.read(names["METADATA"]).decode())
            release = made.read(names["RELEASE_PROP"]).decode()
            self.assertIn("ro.echo.release=2026.12.9-r1\n", release)
            self.assertNotIn("ro.other", release)
            self.assertIn(names["UPDATE_BINARY"], made.namelist())
            about = json.loads(made.read("release.json"))
            for name, data in RAW.items():
                self.assertEqual(made.read(f"{name}.img"), data)
                self.assertEqual(about["sha256"][f"{name}.img"], hashlib.sha256(data).hexdigest())

    def test_androids_unzip_takes_it(self):
        """It refuses a zip whose entries do not say the same at the entry as in the list at the end."""
        data = self.zip.read_bytes()
        with zipfile.ZipFile(self.zip) as made:
            for info in made.infolist():
                flags, _, _, _, crc, packed, size, _, extra = struct.unpack_from("<HHHHIIIHH", data, info.header_offset + 6)
                self.assertEqual((flags & 8, crc, packed, size, extra), (0, info.CRC, info.compress_size, info.file_size, 0),
                                 info.filename)

    def test_the_list_for_lineage_updater(self):
        lister = importlib.import_module("list-cube-update")
        found = lister.listed(self.zip, "o/r")["response"][0]
        self.assertEqual((found["datetime"], found["romtype"], found["version"]), (1798240921, "UNOFFICIAL", "18.1"))
        self.assertEqual(found["url"], "https://github.com/o/r/releases/download/cube-2026.12.9-r1/update.zip")

    def test_android_accepts_its_signature(self):
        key, cert, image = self.dir / "key.pem", self.dir / "cert.pem", self.dir / "x-cube.zip"
        shutil.copy(self.zip, image)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=t", "-days", "9",
                        "-keyout", key, "-out", cert], check=True, capture_output=True)
        public = subprocess.run(["openssl", "x509", "-in", cert, "-pubkey", "-noout"], check=True, capture_output=True).stdout
        (self.dir / "pub.pem").write_bytes(public)
        done = subprocess.run([ROOT / "scripts/sign-release.sh", image], capture_output=True, text=True,
                              env={**os.environ, "LIDAR_OTA_KEY": str(key), "OTA_PUBLIC": str(self.dir / "pub.pem"),
                                   "OTA_CERT": str(cert)})
        self.assertEqual(done.returncode, 0, done.stderr)
        data = image.read_bytes()
        self.assertEqual(struct.unpack("<HHH", data[-6:])[1], 0xFFFF)
        self.assertEqual((self.dir / "x-cube.zip.sha256").read_text().split()[0], hashlib.sha256(data).hexdigest())


class Wiring(unittest.TestCase):
    def test_both_ways_have_a_service(self):
        for name, folder in (("cube_update_ks", "/data/system/echo-ota"), ("cube_update_app", "/data/lineageos_updates/install")):
            self.assertRegex(RC, rf"(?m)^service {name} /vendor/bin/cube-update install {folder}\n    user root\n    group root\n"
                                 r"    disabled\n    oneshot$")
            self.assertIn(folder, RUNNER.read_text())
        self.assertRegex(RC, r"(?m)^    start cube_update_guard$")

    def test_echo_service_uses_the_clocks_releases_and_service(self):
        repository = re.search(r'"GITHUB_REPO", "([^"]+)"', (ROOT / "scripts/ci/publish.py").read_text()).group(1)
        self.assertIn(f'"https://api.github.com/repos/{repository}/releases?per_page=100"', JAVA)
        self.assertIn('SystemProperties.get("ro.echo.ota.service", "")', JAVA)
        self.assertIn("ro.echo.ota.service=cube_update_ks", (ROOT / "device/cube/device.mk").read_text())
        self.assertNotIn("ECHO_SHOW_OTA", (ROOT / "sources/device/lenovo/cube/lineage_cube.mk").read_text())

    def test_androids_updater(self):
        added = "\n".join(line[1:] for file in sorted(UPDATER_PATCHES.glob("*.patch"))
                          for line in file.read_text().splitlines() if line.startswith("+"))
        self.assertIn("lineageos-lenovo-smart-clock-kiosk-satellite/releases/latest/download/updates.json<", added)
        self.assertIn('"cube_update_app"', added)
        self.assertNotIn("openrecoveryscript", added)
        self.assertNotIn("smart-display", added)
        self.assertIn("LOCAL_PRODUCT_MODULE := true", added)
        self.assertIn("KioskUpdater", (ROOT / "device/cube/device.mk").read_text())

    def test_the_pipeline_publishes_the_list(self):
        self.assertIn("updates.json", (ROOT / "scripts/ci/publish-release.sh").read_text())
        self.assertIn("updates.json", (ROOT / "scripts/ci/publish.py").read_text())


if __name__ == "__main__":
    unittest.main()
