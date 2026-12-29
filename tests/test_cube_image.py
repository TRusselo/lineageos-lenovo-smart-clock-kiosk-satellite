#!/usr/bin/env python3
"""The image checks find what would keep a Lenovo Smart Clock from starting."""
import hashlib
import importlib
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
check = importlib.import_module("check-cube-image")

DEVICE = Path(__file__).resolve().parent.parent / "sources/device/lenovo/cube"
CMDLINE = ("bootopt=64S3,32N2,64N2 androidboot.hardware=mt8167 androidboot.selinux=permissive "
           "buildvariant=userdebug")


def boot(kernel=b"K" * 5000, ramdisk=98, address=0x40080000, cmdline=CMDLINE, version=0):
    head = struct.pack("<8s10I", b"ANDROID!", len(kernel), address, ramdisk, 0x55000000, 0, 0x40F78000,
                       0x4E000000, 2048, version, 0)
    head += b"\0" * 16 + cmdline.encode().ljust(512, b"\0")
    return head.ljust(2048, b"\0") + kernel


PARTS = ("boot", "system", "vendor", "product", "factory", "oem_bootloader", "oem")


def vbmeta(flags=0, minor=0, rollback=1, parts=PARTS, root=True):
    descriptors = b""
    for part in parts:
        name = part.encode()
        if part in ("boot", "factory", "oem_bootloader"):
            body = struct.pack(">Q32sIIII60x", 0, b"sha256", len(name), 0, 0, 0) + name
            tag = 2
        else:
            body = struct.pack(">IQQQIIIQQ32sIIII60x", 1, 0, 0, 0, 0, 0, 0, 0, 0, b"sha1", len(name), 0, 0, 0) + name
            tag = 1
        body += b"\0" * (-len(body) % 8)
        descriptors += struct.pack(">QQ", tag, len(body)) + body
    if root:
        line = b'dm="1 vroot none ro 1,0 8 verity" root=/dev/dm-0'
        body = struct.pack(">II", 1, len(line)) + line
        body += b"\0" * (-len(body) % 8)
        descriptors += struct.pack(">QQ", 3, len(body)) + body
    head = struct.pack(">4sII", b"AVB0", 1, minor) + struct.pack(">QQ", 0, len(descriptors))
    head += struct.pack(">I10Q", 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, len(descriptors))
    head += struct.pack(">QI", rollback, flags)
    return head.ljust(256, b"\0") + descriptors


class Battery(unittest.TestCase):
    """The clock has no battery, and must not show one."""
    OURS = "VENDOR/lib/hw/android.hardware.health@2.0-impl-2.1-cube.so"
    STOCK = "VENDOR/lib/hw/android.hardware.health@2.0-impl-2.1.so"

    def test_the_health_service_leaves_the_battery_out(self):
        device = DEVICE
        self.assertIn('ignorePowerSupplyNames.push_back(android::String8("battery"))',
                      (device / "health/impl.cpp").read_text())
        rules = (device / "device.mk").read_text()
        self.assertIn("android.hardware.health@2.1-impl-cube ", rules)
        self.assertNotIn("android.hardware.health@2.1-impl ", rules)

    def test_it_still_counts_as_plugged_in(self):
        # Android calls a device without a battery "not charging": it may doze, and at 0 percent it holds back
        # the jobs that wait for a charger.
        device = DEVICE
        self.assertIn("batteryLevel = 100;", (device / "health/impl.cpp").read_text())
        self.assertIn('<bool name="config_enableAutoPowerModes">false</bool>',
                      (device / "overlay/frameworks/base/core/res/res/values/config.xml").read_text())

    def test_our_overlay_goes_before_lineages(self):
        # LineageOS turns Doze on in a product overlay, and those win over every device overlay. Of the product
        # overlays the first wins, so ours has to be one, from a makefile inherited before LineageOS's.
        device = DEVICE
        rules = (device / "device.mk").read_text()
        self.assertRegex(rules, r"(?m)^PRODUCT_PACKAGE_OVERLAYS \+= \\\n    \$\(LOCAL_PATH\)/overlay$")
        self.assertNotIn("DEVICE_PACKAGE_OVERLAYS", rules)
        product = (device / "lineage_cube.mk").read_text()
        self.assertLess(product.index("device/lenovo/cube/device.mk"), product.index("vendor/lineage/config/"))

    def test_the_built_framework_has_doze_off(self):
        dump = "    resource 0x0111006e bool/config_enableAutoPowerModes\n      () {}\n    resource 0x0111006f bool/other\n      () true\n"
        self.assertEqual(check.doze_problems(dump.format("false")), [])
        self.assertEqual(len(check.doze_problems(dump.format("true"))), 1)
        self.assertEqual(len(check.doze_problems("")), 1)

    def test_the_image_has_only_our_library(self):
        # The service takes the first library it finds, so Android's own must not be there too.
        self.assertTrue(any(re.match(p, self.OURS) for p in check.MUST_HAVE))
        self.assertTrue(any(re.match(p, self.STOCK) for p in check.MUST_NOT_HAVE))
        self.assertFalse(any(re.match(p, self.OURS) for p in check.MUST_NOT_HAVE))


class Sensors(unittest.TestCase):
    def test_the_image_has_the_sensors_and_the_touch_service(self):
        for path in ("VENDOR/lib/hw/sensors.mt8167.so", "VENDOR/bin/hw/android.hardware.sensors@1.0-service",
                     "VENDOR/lib/hw/android.hardware.sensors@1.0-impl.so",
                     "VENDOR/bin/clocktouchd", "VENDOR/etc/init/clocktouchd.rc"):
            self.assertTrue(any(re.match(p, path) for p in check.MUST_HAVE), path)

    def test_android_is_told_of_them(self):
        self.assertIn("android.hardware.sensors", (DEVICE / "manifest.xml").read_text())
        self.assertNotIn("sensor.accelerometer", (DEVICE / "configs/permissions/cube-unavailable.xml").read_text())
        product = (DEVICE / "device.mk").read_text()
        for name in ("accelerometer", "light", "proximity"):
            self.assertIn(f"android.hardware.sensor.{name}.xml:", product)

    def test_the_brightness_steps_match(self):
        text = (DEVICE / "overlay/frameworks/base/core/res/res/values/config.xml").read_text()
        def items(name):
            return [int(n) for n in re.findall(r"<item>(\d+)</item>", text.split(f'name="{name}"')[1].split("</integer-array>")[0])]
        lux, levels = items("config_autoBrightnessLevels"), items("config_autoBrightnessLcdBacklightValues")
        self.assertEqual(len(levels), len(lux) + 1)
        self.assertEqual((lux, levels), (sorted(lux), sorted(levels)))
        self.assertGreaterEqual(levels[0], 10)  # darker is off
        self.assertEqual(levels[-1], 255)


class Widevine(unittest.TestCase):
    root = Path(__file__).resolve().parent.parent

    def test_its_files_are_pinned_and_checked_in_the_image(self):
        listed = check.pinned()
        for name in ("lib/libwvhidl.so", "bin/hw/android.hardware.drm@1.3-service.widevine"):
            self.assertRegex(listed[name], "^[0-9a-f]{64}$")
        self.assertIn("lib/libsrv_um.so", listed)           # Lenovo's own are still among them
        self.assertNotIn("lib/liboemcrypto.so", listed)     # another chip's: the clock uses the software level

    def test_the_source_cannot_change(self):
        text = (self.root / "blobs/cube/widevine.txt").read_text()
        self.assertRegex(text, r"(?m)^url https://\S+/[0-9a-f]{40}/")

    def test_android_can_start_and_find_it(self):
        device = DEVICE
        rc = (device / "drm/cube_widevine.rc").read_text()
        self.assertIn("service vendor.drm-widevine-hal-1-3 /vendor/bin/hw/android.hardware.drm@1.3-service.widevine", rc)
        self.assertIn("mkdir /data/vendor/mediadrm 0770 media mediadrm", rc)
        manifest = (device / "manifest.xml").read_text()
        for name in ("ICryptoFactory", "IDrmFactory"):
            self.assertIn(f"<fqname>@1.3::{name}/widevine</fqname>", manifest)
        self.assertIn("libprotobuf-cpp-lite-3.9.1", (device / "device.mk").read_text())


class Boot(unittest.TestCase):
    def test_accepts_the_right_one(self):
        self.assertEqual(check.boot_problems(boot(), b"K" * 5000), [])

    def test_names_each_problem(self):
        for wrong, word in ((dict(kernel=b"X" * 5000), "kernel"), (dict(ramdisk=0), "ramdisk"),
                            (dict(address=0x10008000), "address"), (dict(version=2), "version"),
                            (dict(cmdline="quiet"), "command line")):
            with self.subTest(word):
                problems = check.boot_problems(boot(**wrong), b"K" * 5000)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(word, problems[0])

    def test_only_the_start_of_the_command_line_counts(self):
        # The first build on a real clock: the bootloader passes on 99 characters, so SELinux enforced and
        # surfaceflinger could not open the GPU.
        first = ("bootopt=64S3,32N2,64N2 androidboot.hardware=mt8167 androidboot.boot_devices=soc/11120000.mmc "
                 "firmware_class.path=/vendor/firmware androidboot.selinux=permissive buildvariant=userdebug")
        problems = check.boot_problems(boot(cmdline=first), b"K" * 5000)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("androidboot.selinux=permissive", problems[0])

    def test_a_word_cut_in_half_does_not_count(self):
        word = "androidboot.selinux=permissive"
        rest = "bootopt=64S3,32N2,64N2 androidboot.hardware=mt8167 "
        fits = rest + "x" * (98 - len(rest) - len(word)) + " " + word
        self.assertEqual(len(fits), 99)
        self.assertEqual(check.boot_problems(boot(cmdline=fits), b"K" * 5000), [])
        self.assertEqual(len(check.boot_problems(boot(cmdline=fits.replace("x ", "xx ")), b"K" * 5000)), 1)

    def test_the_device_tree_asks_for_what_fits(self):
        rules = (DEVICE / "BoardConfig.mk").read_text()
        line = " ".join(re.findall(r"^BOARD_KERNEL_CMDLINE [:+]= (.*)$", rules, re.M))
        self.assertLessEqual(len(line), 99)
        self.assertEqual(check.boot_problems(boot(cmdline=line + " buildvariant=userdebug"), b"K" * 5000), [])

    def test_what_did_not_fit_is_set_elsewhere(self):
        # Android takes the storage device from the fstab's paths, and init sets the firmware folder before
        # the drivers that read from it.
        fstab = (DEVICE / "configs/fstab.mt8167").read_text()
        self.assertIn("/dev/block/platform/soc/11120000.mmc/by-name/vendor ", fstab)
        init = (DEVICE / "init/init.mt8167.rc").read_text()
        path = "write /sys/module/firmware_class/parameters/path /vendor/firmware\n"
        self.assertIn(path, init)
        self.assertLess(init.index(path), init.index("insmod "))


class Adb(unittest.TestCase):
    def test_a_computer_needs_approval(self):
        """adb listens on the network. The clock's screen asks before it lets a new computer in."""
        self.assertEqual(check.adb_problems({"ro.adb.secure": "1"}), [])
        for open_one in ({"ro.adb.secure": "0"}, {}):
            with self.subTest(open_one):
                self.assertEqual(len(check.adb_problems(open_one)), 1)

    def test_the_build_does_not_turn_that_off(self):
        self.assertNotIn("WITH_ADB_INSECURE", (DEVICE / "lineage_cube.mk").read_text())


class Graphics(unittest.TestCase):
    def test_the_gpu_nodes_have_the_gpus_label(self):
        labels = (DEVICE / "sepolicy/file_contexts").read_text()
        rules = [line.split() for line in labels.splitlines() if line.startswith("/dev/")]
        for node in ("/dev/dri/card0", "/dev/dri/renderD128", "/dev/pvr_sync"):
            with self.subTest(node):
                self.assertIn("u:object_r:gpu_device:s0", [label for rule, label in rules if re.fullmatch(rule, node)])

    def test_apps_are_not_told_they_can_go_without_a_window(self):
        """Lenovo's driver then draws to a window it has freed, and the app stops."""
        offered = b"EGL_KHR_config_attribs \0EGL_KHR_surfaceless_context EGL_KHR_stream "
        self.assertEqual(len(check.egl_problems(offered)), 1)
        self.assertEqual(check.egl_problems(b"EGL_KHR_config_attribs EGL_KHR_stream "), [])


class Vbmeta(unittest.TestCase):
    def test_accepts_the_right_one(self):
        self.assertEqual(check.vbmeta_problems(vbmeta()), [])

    def test_names_each_problem(self):
        for wrong, word in ((dict(flags=2), "flags"), (dict(minor=1), "1.0"), (dict(root=False), "root"),
                            (dict(rollback=0), "rollback"), (dict(parts=PARTS[:3] + PARTS[4:]), "product"),
                            (dict(parts=PARTS[:-1]), "oem")):
            with self.subTest(word):
                problems = check.vbmeta_problems(vbmeta(**wrong))
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(word, problems[0])

    def test_boot_must_be_the_image_it_was_signed_with(self):
        """An unlocked bootloader starts another one too, but then the image is not what was built."""
        image = boot()
        name, salt = b"boot", b"salt"
        body = struct.pack(">Q32sIIII60x", len(image), b"sha256", len(name), len(salt), 32, 0) + name + salt
        body += hashlib.sha256(salt + image).digest()
        body += b"\0" * (-len(body) % 8)
        descriptor = struct.pack(">QQ", 2, len(body)) + body
        head = struct.pack(">4sII", b"AVB0", 1, 0) + struct.pack(">QQ", 0, len(descriptor))
        head += struct.pack(">I10Q", 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, len(descriptor)) + struct.pack(">QI", 0, 1)
        signed = head.ljust(256, b"\0") + descriptor
        self.assertEqual(check.match_problems(image + b"\0" * 4096, signed), [])
        self.assertEqual(len(check.match_problems(image[:-1] + b"X", signed)), 1)
        self.assertEqual(len(check.match_problems(image, vbmeta(parts=("system",)))), 1)

    def test_refuses_other_files(self):
        self.assertEqual(len(check.vbmeta_problems(b"nope" * 100)), 1)


class Adapters(unittest.TestCase):
    def test_reads_several(self):
        board = "TARGET_LD_SHIM_LIBS := /vendor/lib/a.so|x.so\nTARGET_LD_SHIM_LIBS += /vendor/lib/hw/b@1.0-impl.so|y.so\n"
        self.assertEqual(check.adapters(board), {"VENDOR/lib/a.so": ["x.so"], "VENDOR/lib/hw/b@1.0-impl.so": ["y.so"]})


class Partitions(unittest.TestCase):
    """Android 11's first stage mounts vendor and product, and product is on Lenovo's oem partition."""

    def lines(self):
        for line in (DEVICE / "configs/fstab.mt8167").read_text().splitlines():
            if line and not line.startswith("#"):
                yield line.split()

    def test_the_first_stage_mounts_vendor_and_oem(self):
        first = {mount: device.rsplit("/", 1)[-1] for device, mount, _, _, flags in self.lines() if "first_stage_mount" in flags}
        self.assertEqual(first, {"/vendor": "vendor", "/product": "oem"})

    def test_they_come_from_the_slot_that_started(self):
        for _, mount, _, _, flags in self.lines():
            if mount in ("/vendor", "/product", "/boot"):
                self.assertIn("slotselect", flags.split(","))

    def test_the_fstab_is_in_the_root(self):
        self.assertIn("fstab.mt8167:$(TARGET_COPY_OUT_ROOT)/fstab.mt8167", (DEVICE / "device.mk").read_text())
        self.assertTrue(any(re.match(p, "ROOT/fstab.mt8167") for p in check.MUST_HAVE))

    def test_the_images_fit_the_partitions(self):
        board = (DEVICE / "BoardConfig.mk").read_text()
        for name, key in (("boot", "BOOT"), ("system", "SYSTEM"), ("vendor", "VENDOR"), ("product", "PRODUCT")):
            size = re.search(rf"^BOARD_{key}IMAGE_PARTITION_SIZE := (\d+)$", board, re.M)[1]
            self.assertEqual(int(size), check.SIZES[name])


class Screen(unittest.TestCase):
    def test_the_panel_is_declared_as_mounted_sideways(self):
        """A user rotation does not last: the navigation bar resets it at every start."""
        found = check.properties((DEVICE / "system.prop").read_text())
        self.assertEqual(check.panel_problems(found), [])
        self.assertEqual(len(check.panel_problems({})), 1)
        overlay = DEVICE / "overlay/frameworks/base/packages/SettingsProvider/res/values/defaults.xml"
        self.assertFalse(overlay.exists() and "def_user_rotation" in overlay.read_text())

    def test_the_touchscreen_turns_with_it(self):
        """Android looks for the file under the name the kernel driver gives."""
        self.assertIn("touch.orientation = ORIENTATION_90", (DEVICE / "configs/idc/mtk-tpd.idc").read_text())
        self.assertIn("/usr/idc/mtk-tpd.idc", (DEVICE / "device.mk").read_text())
        self.assertTrue(any(re.search(pattern, "VENDOR/usr/idc/mtk-tpd.idc") for pattern in check.MUST_HAVE))

    def test_it_turns_on_either_side(self):
        """Android leaves out one of the four ways, which is the clock on its left side."""
        config = (DEVICE / "overlay/frameworks/base/core/res/res/values/config.xml").read_text()
        self.assertIn('<bool name="config_allowAllRotations">true</bool>', config)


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


class Services(unittest.TestCase):
    def test_a_service_may_be_named_in_a_file_of_its_own(self):
        """android.hardware.wifi@1.0-service brings its own entry."""
        self.assertEqual(check.service_problems(["<name>a.b</name>", "<name>c.d</name>"], ("a.b", "c.d")), [])
        self.assertEqual(check.service_problems(["<name>a.b</name>"], ("a.b", "c.d")), ["the vendor manifest has no c.d"])

    def test_the_boot_service_finds_its_module(self):
        """external/avb installs it in system, which a vendor service only searches without full Treble."""
        system, vendor = "SYSTEM/lib/hw/bootctrl.avb.so", "VENDOR/lib/hw/bootctrl.avb.so"
        self.assertEqual(check.bootctrl_problems([system], "false"), [])
        self.assertEqual(check.bootctrl_problems([vendor], "true"), [])
        self.assertEqual(len(check.bootctrl_problems([system], "true")), 1)
        self.assertEqual(len(check.bootctrl_problems([system], None)), 1)
        self.assertEqual(len(check.bootctrl_problems([], "false")), 1)


class Script(unittest.TestCase):
    def test_check_image_needs_no_update_zip(self):
        root = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "tree"
            files = tree / "out/target/product/cube/obj/PACKAGING/target_files_intermediates"
            files.mkdir(parents=True)
            with zipfile.ZipFile(files / "lineage_cube-target_files-1.zip", "w") as target:
                target.writestr("SYSTEM/build.prop", "")
            done = subprocess.run([root / "scripts/check-image.sh"], capture_output=True, text=True,
                                  env={**os.environ, "DEVICE": "cube", "LINEAGE_TREE": str(tree),
                                       "ECHO_WORKSPACE": tmp})
        self.assertIn("missing IMAGES/boot.img", done.stdout, done.stderr)


if __name__ == "__main__":
    unittest.main()
