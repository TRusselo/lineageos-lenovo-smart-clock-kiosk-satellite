"""Whole runs, on a pretend clock with a pretend person."""
import json
import re
import shutil
import zipfile
from pathlib import Path

import pytest

from lenlin_clock import misc
from tests.clock import KEY, Clock, disk

NEW = "2026.12.8-r1"
ALL = ["system_a", "oem_a", "vendor_a", "boot_a", "vbmeta_a", "userdata", "misc"]


def finished(ctx, clock):
    assert ctx.code == 0, ctx.ui.text
    assert clock.forbidden == [] and clock.running == NEW and clock.wifi
    assert not ctx.paths.progress.exists()
    assert not hasattr(clock, "asked_other")        # other devices on the network are left alone


@pytest.mark.parametrize("start", ["stock", "first"])
def test_from_either_start(setup, online, start):
    c = Clock(start)
    ctx = setup(c)
    finished(ctx, c)
    assert c.flashed == ALL and c.kiosk and c.owner and all(c.unlocked)
    assert c.keys == {KEY} and c.wifi == "HomeNet"
    assert c.props["persist.sys.timezone"] == "America/Toronto"
    assert online.gains == [("http://192.0.2.7:2324/api/settings", {"audio.mic_gain_db": 24})]
    assert c.misc == misc.build(b"")            # the network's password is gone from the clock's disk


def test_the_password_is_written_down_nowhere(setup):
    ctx = setup(Clock("stock"))
    everything = ctx.ui.text + "\n".join(ctx.runner.log)
    assert "hunter22" not in everything
    assert not [p for p in ctx.paths.root.rglob("*") if p.is_file() and b"hunter22" in p.read_bytes()]
    assert not [p for p in ctx.paths.root.rglob("misc*")]


def test_first_firmware_needs_no_buttons_and_its_settings_are_offered(setup):
    ctx = setup(Clock("first"))
    assert not any("VOLUME" in b for b in ctx.ui.boxes)
    lines = ctx.ui.lines
    export = next(i for i, l in enumerate(lines) if "http://192.0.2.7:2324" in l and "export" in l)
    assert export < next(i for i, l in enumerate(lines) if "[busy] Installing LineageOS" in l)
    assert "Import your exported settings" in "\n".join(lines[export + 1:])


@pytest.mark.parametrize("start", ["stock", "first", "lineage"])
def test_the_end_says_which_scale_fits_the_screen(setup, start):
    end = [l for l in setup(Clock(start)).ui.lines if l.startswith("[section] Good to know")]
    assert len(end) == 1 and "Settings > Device > Scale UI > 80" in end[0] and "Music Assistant" in end[0]


def test_a_tablet_gets_no_kiosk_satellite_tip(setup):
    ctx = setup(Clock("stock"), argv=["--no-kiosk"])
    assert ctx.code == 0 and "Good to know" in ctx.ui.text and "Scale UI" not in ctx.ui.text


def test_a_clock_that_does_not_go_to_fastboot_by_itself(setup):
    c = Clock("first")
    c.enters_fastboot = c.leaves_fastboot = False
    ctx = setup(c)
    finished(ctx, c)
    assert any("VOLUME UP" in b for b in ctx.ui.boxes) and any("Hold no buttons" in b for b in ctx.ui.boxes)


def test_all_questions_come_before_the_first_download(setup):
    lines = setup(Clock("stock")).ui.lines
    asked = [i for i, l in enumerate(lines) if l.startswith("[ask]")]
    assert max(asked) < next(i for i, l in enumerate(lines) if l.startswith("[screen] Download"))


def test_nothing_happens_without_a_yes(setup):
    for start in ("stock", "first"):
        c = Clock(start)
        ctx = setup(c, {"Type install if": ""}, folder=start)
        assert ctx.code == 1 and c.flashed == [] and "Nothing was changed" in ctx.ui.text


def test_lineage_is_kept_as_it_is(setup, online):
    c = Clock("lineage")
    ctx = setup(c, {"Wi-Fi name": ""})
    assert ctx.code == 0 and c.flashed == [] and c.boots == 1 and online.gains == []


def test_an_update_keeps_everything(setup, online):
    c = Clock("lineage")
    ctx = setup(c, {"type update or reinstall": "update", "Wi-Fi name": ""})
    finished(ctx, c)
    assert c.flashed == ALL[:5] and c.kiosk and online.gains == []
    assert "export" not in ctx.ui.text


def test_an_update_of_a_clock_that_updated_itself(setup, online):
    """It runs from slot B then, and has to start slot A again, with everything on it."""
    c = Clock("lineage").updated_itself("2026.12.7")
    data = c.data
    ctx = setup(c, {"type update or reinstall": "update", "Wi-Fi name": ""})
    finished(ctx, c)
    assert c.flashed == ALL[:5] + ["misc"] and c.data == data and c.wifi == "HomeNet"
    assert c.slot == "_a" and c.boots == 2


@pytest.mark.parametrize("a_works", [True, False])
def test_the_final_check_asks_about_the_slot_that_runs(setup, a_works):
    """Slot A may hold half an update by then."""
    c = Clock("lineage").updated_itself("2026.12.7")
    c.good_a = a_works
    ctx = setup(c, {"type update or reinstall": "", "Wi-Fi name": ""})
    assert ctx.code == 0 and c.flashed == []
    assert "has not marked this start as good" not in ctx.ui.text


def test_an_update_can_change_the_network(setup):
    c = Clock("lineage")
    ctx = setup(c, {"type update or reinstall": "update", "Wi-Fi name": "Other", "Password": "password2"})
    finished(ctx, c)
    assert c.wifi == "Other" and "misc" not in c.flashed


@pytest.mark.parametrize("start", ["first", "lineage"])
def test_the_cable_is_asked_for_before_it_is_needed(setup, start):
    c = Clock(start)
    ctx = setup(c, {"type update or reinstall": "update"})
    finished(ctx, c)
    assert not any("VOLUME" in b for b in ctx.ui.boxes)


def test_lineage_can_be_installed_again(setup):
    c = Clock("lineage")
    ctx = setup(c, {"type update or reinstall": "reinstall"})
    finished(ctx, c)
    assert c.flashed == ALL and "export them" in ctx.ui.text


def test_a_tablet(setup, online):
    c = Clock("stock")
    ctx = setup(c, {"F-Droid": "yes"}, argv=["--no-kiosk"])
    finished(ctx, c)
    assert not c.kiosk and c.props["persist.echo.ks_install"] == "0" and online.gains == []
    assert any("max_cached_processes 12" in l for l in ctx.runner.log) and any(" install -r" in l for l in ctx.runner.log)


def test_a_kiosk_becomes_a_tablet_only_by_erasing(setup):
    c = Clock("lineage")
    ctx = setup(c, argv=["--no-kiosk"])
    assert ctx.code == 1 and c.flashed == [] and "Nothing was changed" in ctx.ui.text
    c = Clock("lineage")
    finished(setup(c, {"Type reinstall": "reinstall"}, argv=["--no-kiosk"], folder="two"), c)
    assert not c.kiosk


@pytest.mark.parametrize("argv, kiosk", [([], False), (["--kiosk"], True)])
def test_a_tablet_stays_one_unless_asked(setup, argv, kiosk):
    c = Clock("lineage")
    c.kiosk = c.owner = False
    c.props["persist.echo.ks_install"] = "0"
    ctx = setup(c, {"Wi-Fi name": ""}, argv=argv)
    assert ctx.code == 0 and c.kiosk == kiosk and c.flashed == []


@pytest.mark.parametrize("name, password", [("HomeNet", "wrongpass"), ("", None)])
def test_the_network_can_be_chosen_on_the_clock(setup, name, password):
    c = Clock("stock")
    ctx = setup(c, {"Wi-Fi name": name, "Password": password})
    finished(ctx, c)
    assert c.flashed == ALL


def test_a_password_that_cannot_be_right_is_asked_again_at_once(setup):
    c = Clock("stock")
    ctx = setup(c, {"Password": ["short", "hunter22"]})
    finished(ctx, c)
    assert "8 to 63" in ctx.ui.text and c.boots == 1


def test_a_network_without_a_password(setup):
    c = Clock("stock")
    finished(setup(c, {"Wi-Fi name": "Open", "Password": ""}), c)
    assert c.wifi == "Open"


def test_a_network_that_hides_the_clock(setup):
    c = Clock("stock")
    c.listed = False
    ctx = setup(c)
    finished(ctx, c)
    assert any("IP address" in b for b in ctx.ui.boxes)


def test_a_wrong_address_is_not_touched(setup):
    c = Clock("first")
    ctx = setup(c, {"address, or Enter for Lenovo": ["192.0.2.99", "300.1.1.1", "192.0.2.55", "192.0.2.7"]})
    assert ctx.code == 0 and c.running == NEW
    text = ctx.ui.text
    assert "is not a Lenovo Smart Clock" in text and "0 to 255" in text and "Nothing answers at 192.0.2.55" in text


def test_a_clock_that_another_computer_set_up(setup):
    c = Clock("first")
    c.keys = {"another computer"}
    ctx = setup(c, {"address, or Enter for Lenovo": "192.0.2.7", "Type erase": "erase"})
    finished(ctx, c)
    assert "export them first" in ctx.ui.text and not any("make the copy" in a for a in ctx.ui.asked)


def test_an_update_from_another_computer_only_needs_a_tap(setup):
    c = Clock("lineage")
    c.keys = {"another computer"}
    data = c.data
    ctx = setup(c, {"type update or reinstall": "update", "Wi-Fi name": ""})
    finished(ctx, c)
    boxes = [b for b in ctx.ui.boxes if "Tap **Allow**" in b]
    assert len(boxes) == 1 and c.data == data and "userdata" not in c.flashed


def test_a_clock_that_forgot_the_key_asks_on_its_screen(setup, monkeypatch):
    from lenlin_clock import flash
    monkeypatch.setattr(flash, "host_key", lambda ctx: "")
    c = Clock("stock")
    ctx = setup(c)
    finished(ctx, c)
    assert any("Tap **Allow**" in b for b in ctx.ui.boxes)


def test_when_it_does_not_start_it_can_be_installed_again(setup):
    c = Clock("stock")
    c.boots_wrong = 1
    ctx = setup(c, {"Type the clock's address, again": "again"})
    finished(ctx, c)
    assert c.flashed == ALL * 2


@pytest.mark.parametrize("other", ["phone", "clock"])
def test_nothing_is_sent_while_two_devices_are_there(setup, other):
    c = Clock("stock")
    c.other_usb = other
    ctx = setup(c)
    finished(ctx, c)
    assert "More than one device" in ctx.ui.text


def test_a_fixed_address(setup):
    c = Clock("first")
    ctx = setup(c, {"Fixed address": "192.0.2.50", "Gateway": "192.0.2.1"})
    finished(ctx, c)
    assert c.address == "192.0.2.50" and "http://192.0.2.50:2324" in ctx.ui.text


def test_wake_words_and_a_bad_folder(setup, tmp_path):
    files = tmp_path / "words"
    (files / "lib").mkdir(parents=True)
    (files / "models" / "one").mkdir(parents=True)
    for f in ("lib/libpryon.so", "models/one/pryon.manifest", "locales.txt"):
        (files / f).touch()
    ctx = setup(Clock("lineage"), {"Wi-Fi name": ""}, argv=["--wakeword", files])
    assert ctx.code == 0 and "wake words are ready" in ctx.ui.text
    ctx = setup(Clock("lineage"), argv=[tmp_path], command="wakeword", folder="two")
    assert ctx.code == 1 and "cannot be used" in ctx.ui.text


def test_another_network_later(setup):
    c = Clock("lineage")
    ctx = setup(c, {"Wi-Fi name": "Other", "Password": "password2"}, command="wifi")
    assert ctx.code == 0 and c.wifi == "Other" and "password2" not in "\n".join(ctx.runner.log)
    c = Clock("lineage")
    ctx = setup(c, {"Wi-Fi name": "Other", "Password": "notthisone"}, command="wifi", folder="two")
    assert ctx.code == 0 and c.wifi == "HomeNet" and "could not join Other" in ctx.ui.text


def test_status(setup):
    assert "2026.12.37, device owner" in setup(Clock("lineage"), command="status").ui.text
    assert setup(Clock("first"), command="status", folder="two").code == 1


def test_a_stopped_run_goes_on_and_asks_only_for_the_password(setup, online):
    c = Clock("stock")
    online.down = 0
    ctx = setup(c, fault="blocked", at=None)
    finished(ctx, c)
    c = Clock("stock")
    c.unlocked = [False, False]
    ctx = setup(c, {"Password": "hunter22"}, folder="stop")
    saved = {"done": ["tools", "find", "download"], "state": {
        "start": "stock", "answers": {"install": True, "erase": True, "ssid": "HomeNet", "zone": "UTC", "tablet": False}}}
    c = Clock("stock")
    folder = ctx.paths.root.parent / "again"
    folder.mkdir()
    (folder / "progress.json").write_text(json.dumps(saved))
    ctx = setup(c, folder="again")
    finished(ctx, c)
    assert [a for a in ctx.ui.asked if "Password" not in a] == [] and len(ctx.ui.asked) == 1


def test_no_internet_is_said_and_tried_again(setup, online):
    online.down = 2
    c = Clock("stock")
    ctx = setup(c)
    finished(ctx, c)
    assert "could not reach the internet" in ctx.ui.text


def test_a_copy_first_and_back_again(setup):
    c = Clock("stock")
    ctx = setup(c, {"make the copy": ""})
    finished(ctx, c)
    copy = ctx.paths.backup
    assert (copy / "SHA256SUMS").is_file() and not (copy / "full_user.bin").exists()
    ctx = setup(c, {"Type restore": "restore"}, command="restore")
    assert ctx.code == 0, ctx.ui.text
    assert c.forbidden == [] and len(c.restored) == 14
    assert c.restored["misc"] == bytes([17]) * 8192
    # As the zip the first project made, and only for the clock it came from.
    packed = copy.parent / "old-backup.zip"
    with zipfile.ZipFile(packed, "w") as z:
        for f in copy.iterdir():
            z.write(f, f.name)
    other = Clock("first")
    other.disk = disk(2)
    ctx = setup(other, {"Type restore": "restore"}, command="restore", argv=[packed], folder="two")
    assert ctx.code == 1 and "different clock" in ctx.ui.text and not hasattr(other, "restored")
    ctx = setup(c, {"Type restore": "restore"}, command="restore", argv=[packed], folder="three")
    assert ctx.code == 0
    data = next(copy.glob("*.zst"))
    data.write_bytes(data.read_bytes()[:-5])
    ctx = setup(c, {"Type restore": "restore"}, command="restore", folder="work")
    assert ctx.code == 1 and "cannot be put back" in ctx.ui.text
    shutil.rmtree(copy)


def test_a_file_without_a_signature_needs_a_word(setup, tmp_path):
    rom = tmp_path / "rom.zip"
    with zipfile.ZipFile(rom, "w") as z:
        z.writestr("release.json", json.dumps({"device": "cube", "release": NEW, "sha256": {}}))
    c = Clock("stock")
    ctx = setup(c, argv=["--zip", rom])
    assert ctx.code == 1 and c.flashed == [] and "no signature" in ctx.ui.text
    c = Clock("stock")
    finished(setup(c, {"Type unsigned": "unsigned"}, argv=["--zip", rom], folder="two"), c)


def test_only_slot_a_user_storage_and_misc_can_be_written():
    from lenlin_clock import flash, mtk
    for part in ("boot_b", "lk_a", "tee_a", "preloader", "kb", "dkb", "proinfo", "nvram", "seccfg", "metadata", "frp"):
        with pytest.raises(flash.ForbiddenCommand):
            flash.assert_safe([("x", part)])
    for command in ("w lk_a x", "w kb x", "wf x", "e userdata", "da seccfg unlock"):
        with pytest.raises(mtk.ForbiddenCommand):
            mtk.assert_safe(command)


def test_every_page_the_tool_names_exists():
    root = Path(__file__).resolve().parents[2]
    pages = {n for f in (root / "installer/lenlin_clock").glob("*.py")
             for n in re.findall(r'[^f] doc\("([^"]+)"(?:, "([^"]+)")?\)', f.read_text())}
    assert len(pages) >= 3
    for name, section in pages:
        text = (root / "docs/installer" / name).read_text()
        assert not section or re.search(rf"^#+ {section}$", text, re.M), (name, section)


PLUGIN = "https://github.com/TRusselo/lenovo-clock-touch"


def test_the_touch_plugin_comes_from_its_repository(setup, online):
    """From there and not from a file, or Kiosk Satellite never offers its updates."""
    c = Clock("stock")
    ctx = setup(c)
    finished(ctx, c)
    assert online.commands == [
        ("previewPluginRepository", {"url": PLUGIN}), ("installPluginRepository", {"previewId": "seen", "trusted": True}),
        ("enablePlugin", {"id": "lenovo-clock-touch"}), ("setPluginsEnabled", {"enabled": True})]
    assert "Lenovo Clock Touch 0.6.2 is installed" in ctx.ui.text


def test_the_touch_plugin_can_be_left_out(setup, online):
    finished(setup(c := Clock("stock"), {"bring it up to date": "skip"}), c)
    assert online.commands == []


def test_a_tablet_is_not_asked_about_the_plugin(setup, online):
    ctx = setup(c := Clock("stock"), argv=["--no-kiosk"])
    finished(ctx, c)
    assert online.commands == [] and "Clock Touch" not in ctx.ui.text


@pytest.mark.parametrize("typed", ["", "update"])
def test_an_update_offers_the_plugin_too(setup, online, typed):
    """Plugins somebody paused stay paused, so there is no setPluginsEnabled."""
    ctx = setup(c := Clock("lineage"), {"Wi-Fi name": "", "type update or reinstall": typed})
    assert ctx.code == 0 and c.kiosk
    assert [n for n, _ in online.commands] == ["getPluginState", "previewPluginRepository", "installPluginRepository", "enablePlugin"]


@pytest.mark.parametrize("has, after", [
    ("0.6.2", []),
    ("0.7.0", []),
    ("0.5.0", ["installPluginRepository"]),         # and it stays off if somebody turned it off
])
def test_a_plugin_that_is_there_is_only_brought_up_to_date(setup, online, has, after):
    online.has = [{"id": "lenovo-clock-touch", "version": has, "enabled": False}]
    ctx = setup(Clock("lineage"), {"Wi-Fi name": "", "type update or reinstall": "update"})
    assert ctx.code == 0
    assert [n for n, _ in online.commands] == ["getPluginState", "previewPluginRepository", *after]


@pytest.mark.parametrize("start, typed", [("first", ""), ("lineage", "reinstall")])
def test_an_erased_clock_gets_it_like_a_new_one(setup, online, start, typed):
    finished(setup(c := Clock(start), {"type update or reinstall": typed}), c)
    assert [n for n, _ in online.commands] == ["previewPluginRepository", "installPluginRepository", "enablePlugin", "setPluginsEnabled"]


def test_a_plugin_made_before_this_system_is_not_installed(setup, online):
    online.plugin = "0.5.0"
    ctx = setup(c := Clock("stock"))
    finished(ctx, c)
    assert [n for n, _ in online.commands] == ["previewPluginRepository"]
    assert "no version for LineageOS yet" in ctx.ui.text


@pytest.mark.parametrize("name", ["previewPluginRepository", "installPluginRepository", "enablePlugin"])
def test_a_plugin_that_does_not_install_stops_nothing(setup, online, name):
    online.refuse = (name,)
    ctx = setup(c := Clock("stock"))
    finished(ctx, c)
    assert "Settings > Plugin Manager" in ctx.ui.text and PLUGIN in ctx.ui.text
