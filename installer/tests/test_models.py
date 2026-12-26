"""lenlin repartition writes nothing on another model, also one with the same partitions and screen."""
import pytest

from tests.display import Display

GO = {"Type repartition": "repartition"}


@pytest.mark.parametrize("answers", [GO, {**GO, "type erase": "erase"}])
@pytest.mark.parametrize("slot", "ab")
def test_another_model_is_refused_before_anything_is_written(setup, answers, slot):
    d = Display("lineage", slot=slot)
    d.hash = "the 10-inch one"
    before, parts = list(d.table), dict(d.parts)
    ctx = setup(d, answers, command="repartition")
    assert ctx.code == 1 and "8-inch" in ctx.ui.text and "Nothing was changed" in ctx.ui.text
    assert d.table == before and d.parts == parts and not d.erased and d.forbidden == []
    d.sleep(60)
    assert d.running() == "2026.11.1" and d.mode.name == "ADB", "LineageOS starts again by itself"


def test_a_model_that_does_not_say_what_it_is_is_refused_too(setup):
    d = Display("lineage")
    d.hash = ""
    before = list(d.table)
    ctx = setup(d, GO, command="repartition")
    assert ctx.code == 1 and d.table == before and not d.erased


def test_the_8_inch_display_goes_on(setup):
    d = Display("lineage")
    ctx = setup(d, GO, command="repartition")
    assert ctx.code == 0 and d.data == "the owner's", ctx.ui.text


def test_one_that_was_caught_by_the_old_version_is_not_told_that_nothing_changed(setup, monkeypatch):
    from lenlin import repartition
    d = Display("lineage")
    monkeypatch.setattr(repartition.ModelStep, "run", lambda self, ctx: None)
    d.hash = "the 10-inch one"
    ctx = setup(d, GO, command="repartition")
    assert ctx.code == 1 and "Nothing was changed" not in ctx.ui.text and "partitions were changed" in ctx.ui.text


# The partitions of a real 10-inch display after its repartitioning from slot a: name, first sector, sectors.
REAL_10_INCH = """system_a 591872 1572864, system_b 327680 128, vendor_a 329728 262144, vendor_b 327808 128,
oem_a 2164736 628736, oem_b 327936 128, vbmeta_a 328192 128, vbmeta_b 328064 128, userdata 3152368 4253160,
boot_a 194720 65536, boot_b 260256 65536, aboot_a 167976 2048, persist 40 16384, factory 2963872 65536,
oem_bootloader_a 2947488 8192, keystore 3064224 1024, devinfo 3062176 2048, keymaster_b 3149280 2048, dpo 3152352 16"""
TEN = "d297f657599cca07f365a13dfa8d3ec6"


@pytest.mark.parametrize("keep", [True, False])
def test_the_10_inch_display_gets_what_a_real_one_has(setup, keep):
    d = Display("lineage", layout="userdata at the end", chip=7634944, swapped=True)
    d.hash = TEN
    ctx = setup(d, GO if keep else {**GO, "type erase": "erase"}, command="repartition")
    assert ctx.code == 0 and d.forbidden == [], ctx.ui.text
    now = {p.name: (p.first, p.last - p.first + 1) for p in d.slots()}
    for line in REAL_10_INCH.replace("\n", " ").split(", "):
        name, first, count = line.split()
        assert now[name] == (int(first), int(count))
    assert (d.data == "the owner's") is keep


def test_the_10_inch_display_can_install_a_newer_version(setup):
    d = Display("lineage", layout="userdata at the end", chip=7634944, swapped=True)
    d.hash = TEN
    ctx = setup(d, {"type reinstall": "reinstall"})
    assert ctx.code == 0 and d.running() == "2026.12.1" and d.forbidden == [], ctx.ui.text


@pytest.mark.parametrize("system", ["stock", "first"])
def test_the_10_inch_display_is_refused_from_any_other_system(setup, system):
    d = Display(system)
    d.hash = TEN
    parts = dict(d.parts)
    ctx = setup(d, {"Type repartition": "repartition"})
    assert ctx.code == 1 and "10-inch" in ctx.ui.text and "Nothing was changed" in ctx.ui.text
    assert d.parts == parts and not d.erased and d.locked == (system == "stock")
