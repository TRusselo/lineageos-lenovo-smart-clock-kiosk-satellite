"""One thing goes wrong, at every command of a run. The run must finish by itself or end in words, and
a second run must always bring the clock to LineageOS."""
import logging
import traceback
from pathlib import Path

import pytest

from tests.clock import Clock

KINDS = ("cable_out", "power_cut", "timeout", "garbage", "disk_full", "blocked", "computer_slept", "new_address",
         "other_device", "wrong_mode")
RUNS = {"stock": ("stock", {}, []), "first": ("first", {"Fixed address": "192.0.2.50"}, []), "tablet": ("stock", {}, ["--no-kiosk"]),
        "copy": ("stock", {"make the copy": ""}, []),
        "update": ("lineage", {"type update or reinstall": "update", "Wi-Fi name": ""}, [])}


def mistakes(caplog) -> list:
    """Where the tool's own errors came from, innermost first."""
    found = []
    for r in caplog.records:
        if r.exc_info and (r.levelno >= logging.ERROR or "mistake" in str(r.msg % r.args if r.args else r.msg)):
            frames = [f"{Path(f.filename).name}:{f.lineno}" for f in traceback.extract_tb(r.exc_info[2])][::-1]
            found.append(f"{r.exc_info[0].__name__}: {str(r.exc_info[1])[:150]} at {' < '.join(frames[:7])}")
    return found[:1]


@pytest.mark.parametrize("name", RUNS)
@pytest.mark.parametrize("fault", KINDS)
def test_every_fault_at_every_command(setup, caplog, name, fault):
    start, answers, argv = RUNS[name]
    caplog.set_level(logging.INFO)
    total = setup(Clock(start), answers, folder="count", argv=argv).runner.count
    bad = []
    for at in range(1, total + 1):
        caplog.clear()
        c = Clock(start)
        ctx = setup(c, answers, fault, at, folder=f"at{at}", argv=argv)
        first = ctx.code
        if first != 0:
            c.other_usb = False
            ctx = setup(c, answers, folder=f"at{at}", argv=argv)
        what = [w for w, wrong in (("did not finish", ctx.code != 0), ("wrote what it must not", c.forbidden),
                                   ("wrong system", c.running != "2026.12.8-r1"), ("not our fault", "our mistake" in ctx.ui.text),
                                   ("lost their data", name == "update" and "misc" in c.flashed),
                                   ("asked another device", hasattr(c, "asked_other"))) if wrong]
        if what:
            bad.append((at, first, what, c.forbidden, mistakes(caplog) or ctx.ui.text[-400:]))
    assert not bad, f"{len(bad)} of {total}: {bad[:3]}"


@pytest.mark.parametrize("fault", KINDS)
def test_every_fault_at_every_command_of_a_restore(setup, caplog, fault):
    from tests.test_flow import disk
    first = Clock("stock")
    copy = setup(first, {"make the copy": ""}, folder="copy").paths.backup
    want = {"Type restore": "restore"}
    total = setup(Clock("lineage"), want, folder="count", command="restore", argv=[copy]).runner.count
    bad = []
    for at in range(1, total + 1):
        c = Clock("lineage")
        c.disk = disk()
        ctx = setup(c, want, fault, at, folder=f"at{at}", command="restore", argv=[copy])
        if ctx.code != 0:
            ctx = setup(c, want, folder=f"at{at}", command="restore", argv=[copy])
        if ctx.code != 0 or c.forbidden or len(getattr(c, "restored", {})) != 14 or "our mistake" in ctx.ui.text:
            bad.append((at, ctx.code, c.forbidden, ctx.ui.text[-300:]))
    assert not bad, f"{len(bad)} of {total}: {bad[:2]}"
