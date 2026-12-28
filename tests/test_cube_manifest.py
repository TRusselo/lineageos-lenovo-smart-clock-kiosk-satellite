#!/usr/bin/env python3
"""The image tells Kiosk Satellite its name, its source and what the clock's hardware needs."""
import importlib
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAYER = ROOT / "device/cube"
sys.path.insert(0, str(ROOT / "scripts"))
check = importlib.import_module("check-cube-image")


class Manifest(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((LAYER / "rom.json").read_text())

    def test_it_names_this_image_and_not_upstreams(self):
        rom = self.manifest["rom"]
        self.assertEqual(self.manifest["schemaVersion"], 1)
        self.assertEqual(rom["name"], "LineageOS for the Lenovo Smart Clock")
        self.assertEqual(rom["device"], "Lenovo Smart Clock")
        repository = "https://github.com/TRusselo/lineageos-lenovo-smart-clock-kiosk-satellite"
        self.assertEqual(rom["repository"], repository)
        guide = rom["guideUrl"].replace(repository + "/blob/main/", "")
        self.assertTrue((ROOT / guide).is_file(), guide)

    def test_the_version_is_the_releases(self):
        self.assertEqual(self.manifest["rom"]["versionProperty"], "ro.echo.release")
        self.assertNotIn("version", self.manifest["rom"])
        self.assertIn("ro.echo.release=$(BISCUIT_RELEASE)", (ROOT / "common/config/show.mk").read_text())

    def test_it_draws_with_skia_from_the_first_start(self):
        # Flutter's Impeller crashes on the clock's graphics driver.
        self.assertIs(self.manifest["hardware"]["disableImpeller"], True)

    def test_a_muted_microphone_is_not_taken_for_a_broken_one(self):
        # The app only assumes this by itself where ro.echo.ota is 1, and here it is 0.
        self.assertIn("ECHO_SHOW_OTA := false", (ROOT / "sources/device/lenovo/cube/lineage_cube.mk").read_text())
        self.assertIs(self.manifest["hardware"]["fixedMicCapture"], True)

    def test_it_is_the_home_screen(self):
        # The app does this by itself only on an image whose updater it knows, and here that is off.
        self.assertIs(self.manifest["defaults"]["home.enabled"], True)

    def test_there_is_no_battery(self):
        self.assertIs(self.manifest["hardware"]["hasBattery"], False)

    def test_it_promises_no_updates(self):
        # Nothing on the clock could install them.
        self.assertNotIn("ota", self.manifest)

    def test_the_image_has_it_where_the_app_looks(self):
        makefile = re.sub(r"\\\n\s*", "", (LAYER / "device.mk").read_text())
        self.assertRegex(makefile, r"PRODUCT_COPY_FILES \+= .*device/kiosk-satellite/cube/rom\.json:"
                         r"\$\(TARGET_COPY_OUT_SYSTEM\)/etc/kiosk-satellite/rom\.json")

    def test_the_image_check_looks_for_it(self):
        path = "SYSTEM/etc/kiosk-satellite/rom.json"
        self.assertTrue(any(re.match(p, path) for p in check.MUST_HAVE))


if __name__ == "__main__":
    unittest.main()
