"""Which mode is the display in, and waiting for another one.

The screen stays dark in fastboot and EDL, so the tool says the mode instead.
Lenovo's own system does not show up on USB at all. A wait never gives up and
never fails: what stands in the way is said, and the wait goes on.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from enum import Enum

from lenlin import doc

EDL_USB_ID = (0x05C6, 0x9008)
POLL_SECONDS = 0.5
HINT_AFTER = 25
REMIND_AFTER = 180


class Mode(Enum):
    NONE = "nothing on USB"
    ADB = "started"
    RECOVERY = "recovery"
    FASTBOOT = "fastboot"
    EDL = "EDL"
    LOCKED_OUT = "waiting for Allow"


class ToolBroken(Exception):
    """adb or fastboot is there but does not run."""


FASTBOOT_PROMPT = ("For **fastboot mode**: unplug the display's power. Hold VOLUME DOWN, plug the power back in, and let "
                   "go after **3 to 5 seconds**. The screen stays dark in this mode.")
EDL_PROMPT = ("For **EDL mode**: unplug the display's power. Hold VOLUME UP and VOLUME DOWN together, plug the power back "
              "in, and let go after **3 to 5 seconds**. The screen stays dark in this mode.")
POWER_CYCLE = ("Unplug the display's power, wait **3 seconds**, and plug it back in. Hold no buttons. Leave the USB cable "
               "in.")
PLUG_IN = ("Plug the display's USB cable into this computer and leave its power on.\n"
           "If it runs Kiosk Satellite or LineageOS, that is all: wait for it to be found.\n"
           "If it still has Lenovo's own system, it needs **fastboot mode**: unplug the display's power. Hold VOLUME "
           "DOWN, plug the power back in, and let go after **3 to 5 seconds**. The screen stays dark in this mode.")
NOTHING_HINT = ("Nothing yet. If the screen shows a logo, the display is starting normally: the buttons were not held as "
                "the power came on. Try again, holding them before you plug it in. Also try another USB cable: many only "
                "charge.")
WINDOWS_HINT = "On Windows, a dark screen and nothing found usually means a missing driver: " + doc("drivers.md")
NO_PERMISSION = ("The display is connected, but this computer account may not use it. Do the one-time USB setup in "
                 + doc("drivers.md", "Linux") + ", then unplug the display's USB cable and plug it back in. The tool "
                 "goes on by itself.")
ALLOW = "Tap **Allow** on the display's screen, where it asks about USB debugging."


def _usb_scan() -> list:
    """The displays in EDL mode, as (bus, address)."""
    try:
        import usb.core
        try:
            import libusb_package
            backend = libusb_package.get_libusb1_backend()
        except Exception:
            backend = None
        return [(d.bus, d.address) for d in usb.core.find(find_all=True, idVendor=EDL_USB_ID[0],
                                                          idProduct=EDL_USB_ID[1], backend=backend)]
    except Exception:       # no libusb: edl.py says so before anyone has to go into EDL mode
        return []


def _may_open(device) -> bool:
    """Only Linux has a permission for each USB device."""
    return not sys.platform.startswith("linux") or os.access("/dev/bus/usb/%03d/%03d" % device, os.R_OK | os.W_OK)


def _listed(ctx, tool, words: dict) -> list:
    try:
        out = ctx.runner.run([tool, "devices"], check=False, timeout=15).out
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    except OSError as e:
        raise ToolBroken(str(e)) from e
    found = []
    for line in out.splitlines():
        parts = line.split()
        if "no permissions" in line:
            found.append((None, parts[0]))
        # adb over Wi-Fi (address:port) is another device on the network, never the display on USB.
        elif len(parts) >= 2 and parts[1] in words and ":" not in parts[0]:
            found.append((words[parts[1]], parts[0]))
    return found


def same_display(known: str, mode, serial: str) -> bool:
    """Whether this is the display a run is for. Its bootloader shows the short number of its storage
    chip instead of Lenovo's when it refuses to start a system. Some phones have such a number too,
    so a started device with one never counts."""
    short = re.compile(r"[0-9a-f]{6,8}")
    if known == serial:
        return True
    if short.fullmatch(known):
        return not short.fullmatch(serial)
    return mode == Mode.FASTBOOT and bool(short.fullmatch(serial))


def detect(ctx) -> list:
    """Every device on USB that could be the display: (mode, serial). A mode of None is one this
    account may not use. Once the display is known, others such as a phone do not count."""
    tools = ctx.state["tools"]
    found = _listed(ctx, tools.adb, {"device": Mode.ADB, "recovery": Mode.RECOVERY, "unauthorized": Mode.LOCKED_OUT})
    found += _listed(ctx, tools.fastboot, {"fastboot": Mode.FASTBOOT})
    found += [(Mode.EDL if _may_open(d) else None, "EDL") for d in ctx.usb_scan()]
    known = ctx.state.get("serial")
    if known and len(found) > 1:
        mine = [f for f in found if f[1] in (known, "EDL")]
        found = mine or [f for f in found if same_display(known, *f)]
    return found


def wait_for_mode(targets, ctx, *, prompt: str) -> tuple:
    """Show `prompt` and wait until the one display is in one of `targets`: (mode, serial)."""
    targets = {targets} if isinstance(targets, Mode) else set(targets)
    ui, said, started_in = ctx.ui, set(), None
    shown = ctx.prompted == prompt
    ctx.prompted = None
    start, last, hinted, denied = ctx.clock(), None, False, None

    def tell(key, text, box=False):
        nonlocal last
        if key not in said:
            said.add(key)
            last = None     # the mode line comes back under this
            ui.redraw()
            (ui.physical if box else ui.say)(text)
            if not box:
                ui.physical(prompt)

    while True:
        found = detect(ctx)
        mode, serial = found[0] if len(found) == 1 else (Mode.NONE, "")
        known = ctx.state.get("serial")
        if len(found) > 1:
            names = ", ".join(f"{s} ({m.value if m else 'no access'})" for m, s in found)
            tell(names, f"More than one device is connected: {names}. Unplug every one except the display, also phones.")
        elif found and mode is None:
            # A device that is just coming or going looks the same for a moment.
            denied = ctx.clock() if denied is None else denied
            if ctx.clock() - denied >= 3:
                tell("permission", NO_PERMISSION, box=True)
        elif mode == Mode.LOCKED_OUT:
            tell("allow", ALLOW, box=True)
        elif mode in targets:
            if known and serial != "EDL" and not same_display(known, mode, serial):
                tell(serial, f"That is another device ({serial}), not the display this run is for ({known}). Unplug it "
                             "and connect the display.")
            else:
                if shown:
                    if mode.value != last:
                        ui.status(mode.value)
                    ui.keep("Found it. Let go of the buttons if you still hold them.")
                return mode, serial
        elif not shown:
            ui.physical(prompt)
            # The mode it is in now is where this starts from, not a mistake.
            shown, start, started_in = True, ctx.clock(), mode
        elif mode != Mode.NONE and mode != started_in:
            wanted = " or ".join(sorted(m.value for m in targets))
            tell(mode, f"That is {mode.value}, not {wanted}. Try again:")
        if mode != started_in:
            started_in = None
        if mode is not None:
            denied = None
        if mode and mode.value != last:
            ui.status(mode.value)
            last = mode.value
        waited = ctx.clock() - start
        if mode == Mode.NONE and not hinted and waited >= HINT_AFTER:
            ui.clear_status()
            ui.say(NOTHING_HINT + ("\n" + WINDOWS_HINT if sys.platform.startswith("win") else ""))
            ui.status(mode.value)
            hinted = True
        if waited >= REMIND_AFTER:
            ui.redraw()
            ui.physical(prompt)
            ui.say("Still waiting. Do this whenever you are ready. The tool finds the display by itself.")
            start, last, said = ctx.clock(), None, set()
        ctx.sleep(POLL_SECONDS)


def wait_gone(ctx) -> None:
    """Until the display is off USB: the person has done what the screen asks."""
    with ctx.ui.busy("Waiting for the display to be unplugged") as job:
        while detect(ctx):
            ctx.sleep(POLL_SECONDS)
        job.done("The display is unplugged")
