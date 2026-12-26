"""Only a Lenovo Smart Display 8 (SD-8501F, "amber") or 10 (SD-X701B, "blueberry") gets past here.

Both have the same product name in fastboot. They are told apart by a hardware
ID there, and by the screen's size once a system runs.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass

from lenlin import ISSUES_URL
from lenlin.engine import Stop
from lenlin.ui import choose

PRODUCT = "msm8x53"
# at-perm-attr-hash in fastboot -> the display's size in inches.
HARDWARE_IDS = {"802e273eca8ccaaa69b1623f96cd7e11": 8, "d297f657599cca07f365a13dfa8d3ec6": 10}
# The screen, as our first firmware gives it -> the display's size in inches.
SCREENS = {"800x1280": 8, "1280x800": 8, "1200x1920": 10, "1920x1200": 10}
FIRST_FIRMWARE = "OIMK.211005.001/7795499:userdebug"
OLD_PROJECT = "https://github.com/TRusselo/lenovo-display-ha-kiosk"


@dataclass
class Fastboot:
    """What the bootloader says about the display."""
    current: str
    successful: dict        # slot -> whether it has started before
    locked: bool | None     # None: this bootloader does not say
    old_bootloader: bool


def getvar(ctx, serial, name) -> str:
    try:
        out = ctx.runner.run([ctx.state["tools"].fastboot, "-s", serial, "getvar", name], check=False, timeout=20).out
    except subprocess.TimeoutExpired:       # the 2018 bootloader can hang on at-vboot-state
        return ""
    return out


def value(out: str, key: str) -> str:
    m = re.search(rf"^(?:\(bootloader\)\s*)?{re.escape(key)}[:=][ \t]*(\S*)", out, re.M)
    return m.group(1) if m else ""


def check_fastboot(ctx, serial) -> Fastboot:
    """Stop for anything that is not the 8" or the 10" display."""
    product = value(getvar(ctx, serial, "product"), "product")
    vboot = getvar(ctx, serial, "at-vboot-state")
    if product != PRODUCT:
        if not product:
            raise subprocess.TimeoutExpired("getvar product", 20)
        raise Stop(f"This is not a Lenovo Smart Display (it says {product}). Nothing was changed.")
    found = next(iter(HARDWARE_IDS)) if ctx.state.get("own_copy") else value(vboot, "at-perm-attr-hash")
    if found and found not in HARDWARE_IDS:
        raise Stop("This is not the 8-inch display (SD-8501F) or the 10-inch one (SD-X701B). " + (
            "Its partitions were changed by an earlier step, so keep the tool's folder and ask for help: " + ISSUES_URL
            if ctx.state.get("table_written") else f"For other displays, see {OLD_PROJECT}. Nothing was changed."))
    if not found and not ctx.answer("is_8_inch") and ctx.state.get("start") not in ("first", "lineage"):
        ctx.ui.say("This display does not say which model it is. Look at the label under it: the 8-inch one is SD-8501F. "
                   "A 10-inch one that does not say it cannot be installed from Lenovo's system yet.")
        if not choose(ctx.ui, "Type 8501 if the label says SD-8501F, or press Enter to stop: ", "8501"):
            raise Stop("Stopped. Nothing was changed.")
        ctx.state.setdefault("answers", {})["is_8_inch"] = True
    locked = value(vboot, "avb-locked")
    old = locked == ""
    if old:
        locked = {"yes": "0"}.get(value(getvar(ctx, serial, "unlocked"), "unlocked"), "")
    start = ctx.state.get("start")
    # A 10" board was also made with the 8" screen (the M10 for Japan), and nobody has tried that one.
    if start == "first" and found and HARDWARE_IDS[found] != ctx.state.get("screen", 8):
        raise Stop("This display's screen does not belong to its model, so it is not one this tool knows. "
                   f"Nothing was changed. Please report it: {ISSUES_URL}")
    ctx.state["inches"] = HARDWARE_IDS.get(found)
    if start == "stock":
        confirm_label(ctx)
    return Fastboot(
        current=value(getvar(ctx, serial, "current-slot"), "current-slot").lstrip("_") or "a",
        successful={s: value(getvar(ctx, serial, f"slot-successful:{s}"), f"slot-successful:{s}") == "yes" for s in "ab"},
        locked=None if locked == "" else locked == "1", old_bootloader=old)


def confirm_label(ctx) -> None:
    """Lenovo's system does not tell the screen's size, and that other 10" board may have the same ID."""
    if ctx.state.get("inches") != 10 or ctx.answer("is_10_inch"):
        return
    ctx.ui.say("This looks like the 10-inch display. Look at the label on it: the tool knows the SD-X701 (SD-X701B or "
               "SD-X701F). The SD-X501F (M10) is another one, and nobody has tried it.")
    if not choose(ctx.ui, "Type X701 if the label says SD-X701, or press Enter to stop: ", "x701"):
        raise Stop("Stopped. Nothing was changed.")
    ctx.state.setdefault("answers", {})["is_10_inch"] = True


def partition_size(ctx, serial, name) -> int | None:
    """In bytes, or None when the bootloader does not say."""
    try:
        return int(value(getvar(ctx, serial, f"partition-size:{name}"), f"partition-size:{name}"), 16)
    except ValueError:
        return None


def prop(ctx, serial, name) -> str:
    return ctx.runner.run([ctx.state["tools"].adb, "-s", serial, "shell", "getprop", name], check=False,
                          timeout=20).out.strip()


def running(ctx, serial) -> str:
    """The system a started device runs: "lineage", "first" (our first firmware), or "" for none of ours."""
    if prop(ctx, serial, "ro.product.device") == "amber" and prop(ctx, serial, "ro.echo.release"):
        return "lineage"
    if FIRST_FIRMWARE not in prop(ctx, serial, "ro.build.fingerprint"):
        return ""
    size = ctx.runner.run([ctx.state["tools"].adb, "-s", serial, "shell", "wm", "size"], check=False, timeout=20).out
    m = re.search(r"Physical size:\s*(\d+x\d+)", size)
    if not m:
        return ""
    if m.group(1) not in SCREENS:
        raise Stop(f"This display has the earlier project's system and a screen this tool does not know ({m.group(1)}). "
                   f"Nothing was changed. Please report it: {ISSUES_URL}")
    ctx.state["screen"] = SCREENS[m.group(1)]
    return "first"
