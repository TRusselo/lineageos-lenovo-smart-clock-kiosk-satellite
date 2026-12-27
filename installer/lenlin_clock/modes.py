"""Which mode is the clock in on USB, and waiting for another one.

The screen stays dark in BROM, the preloader and fastboot, so the tool says the mode instead. Once Android
runs, the clock's USB port only works as a host and nothing shows on USB: the tool reaches it over Wi-Fi
then (android.py). A wait never gives up: what stands in the way is said, and the wait goes on.
"""
from __future__ import annotations

import os
import shutil
import sys
from enum import Enum
from pathlib import Path

from lenlin_clock import doc


class Mode(Enum):
    NONE = "nothing on USB"
    BROM = "BROM"
    PRELOADER = "preloader"
    DA = "BROM, working"        # mtkclient's helper, after it has taken over BROM
    FASTBOOT = "fastboot"


USB_IDS = {(0x0E8D, 0x0003): Mode.BROM, (0x0E8D, 0x2000): Mode.PRELOADER, (0x0E8D, 0x2001): Mode.DA,
           (0x0BB4, 0x0C01): Mode.FASTBOOT}
POLL_SECONDS = 0.25
HINT_AFTER = 30
REMIND_AFTER = 180
STARTED_AFTER = 15          # seconds with nothing on USB after BROM

FASTBOOT_PROMPT = ("For **fastboot mode**: unplug the clock's round power plug. Hold VOLUME UP, plug the power back in, and "
                   "keep holding for **about 10 seconds**, until the tool says it found the clock. On the way it passes "
                   "through BROM mode, so \"Clock mode: BROM\" while you hold is normal. The screen stays dark.")
BROM_PROMPT = ("For **BROM mode**: unplug the clock's round power plug. Hold VOLUME UP, plug the power back in, and keep "
               "holding for **about 5 seconds**, or until Clock mode says BROM, then let go. The screen stays dark. It can "
               "take two or three tries.")
BROM_AGAIN = "BROM mode again, this time to write. " + BROM_PROMPT
POWER_CYCLE = ("To start the clock normally: unplug the clock's round power plug, wait **3 seconds**, and plug it back in. "
               "Hold no buttons.")
CONNECT = "Plug a USB cable from the clock's USB port into this computer. "
NOTHING_HINT = ("Nothing yet. If the screen lit up with the Lenovo logo or a clock face, the clock is starting normally: the "
                "buttons were not held as the power came on. Try again, holding them before you plug it in. Check that the "
                "USB cable is in the clock's USB port and this computer, and that the power is the round plug.")
PRELOADER_HINT = ("That is the preloader, not BROM: the button was let go too soon. Unplug the power and try again. It often "
                  "takes two or three tries.")
STARTED_NORMALLY = ("The clock went past BROM and started normally: the button was let go too soon. Try again, holding "
                    "VOLUME UP the whole time:")
WINDOWS_HINT = "On Windows, a dark screen and nothing found usually means a missing driver: " + doc("drivers.md")
NO_PERMISSION = ("The clock is connected, but this computer account may not use it. Do the one-time USB setup in "
                 + doc("drivers.md", "Linux") + ", then unplug the clock's power and start this step again. The tool goes "
                 "on by itself.")
SEVERAL = ("More than one device in such a mode is connected ({}). Unplug every one except the clock. It could also be a "
           "phone or tablet with a MediaTek chip.")
LIBUSB_MISSING = ("This needs libusb, which could not be loaded. On Linux, install libusb-1.0 with your package manager (for "
                  "example: sudo apt install libusb-1.0-0). On a Mac: brew install libusb. Then run the same command again.")


class ToolBroken(Exception):
    """adb, fastboot or libusb is there but does not run."""


class UsbNoPermission(Exception):
    pass


def _usb_backend():
    """libusb from the libusb-package wheel (it brings the library on Windows and macOS), else the system's."""
    try:
        import libusb_package
        return libusb_package.get_libusb1_backend()
    except Exception:
        return None


def helper_env(cache) -> dict:
    """The environment for the helpers run through uv (mtkclient, fbmulti.py), which load libusb with pyusb on
    their own: on Windows and macOS they find this tool's copy. mtkclient at the pinned commit asks for
    "libusb-1.0.so" on macOS too, so a copy under that name sits next to the real one."""
    env = dict(os.environ)
    try:
        import libusb_package
        path = libusb_package.get_library_path()
    except Exception:
        path = None
    if not path or sys.platform.startswith("linux"):
        return env
    folder = Path(str(path)).parent
    if sys.platform == "darwin":
        own = Path(cache) / "libusb"
        own.mkdir(parents=True, exist_ok=True)
        for lib in folder.glob("libusb-1.0*.dylib"):
            for name in (lib.name, "libusb-1.0.dylib", "libusb-1.0.so"):
                if not (own / name).exists():
                    shutil.copy2(lib, own / name)
        env["DYLD_FALLBACK_LIBRARY_PATH"] = os.pathsep.join(
            [str(own), env.get("DYLD_FALLBACK_LIBRARY_PATH", ""), "/opt/homebrew/lib", "/usr/local/lib", "/usr/lib"])
        return env
    env["PATH"] = os.pathsep.join([str(folder), env.get("PATH", "")])
    return env


def _usb_scan() -> list:
    """Every device in one of the clock's modes: (mode, bus, address)."""
    try:
        import usb.core
        devices = list(usb.core.find(find_all=True, backend=_usb_backend()))
    except Exception as e:
        if type(e).__name__ == "NoBackendError" or isinstance(e, ImportError):
            raise ToolBroken(LIBUSB_MISSING) from e
        return []               # a device that left while it was asked
    return [(USB_IDS[(d.idVendor, d.idProduct)], d.bus, d.address) for d in devices
            if (d.idVendor, d.idProduct) in USB_IDS]


def _may_open(bus: int, address: int) -> bool:
    """Only Linux has a permission for each USB device."""
    return not sys.platform.startswith("linux") or os.access(f"/dev/bus/usb/{bus:03d}/{address:03d}", os.R_OK | os.W_OK)


def detect(ctx) -> list:
    """The modes on USB. UsbNoPermission when this account may not open the clock."""
    found = ctx.usb_scan()
    refused = [d for d in found if d[0] in (Mode.BROM, Mode.FASTBOOT) and not _may_open(d[1], d[2])]
    if refused:
        # A device that is just coming or going looks the same for a moment.
        ctx.sleep(1)
        found = ctx.usb_scan()
        if any(d in found and not _may_open(d[1], d[2]) for d in refused):
            raise UsbNoPermission(NO_PERMISSION)
    return [d[0] for d in found]


def current(ctx) -> Mode:
    """The mode of the one clock on USB. NONE as long as there are several, so nothing is ever sent then."""
    found = detect(ctx)
    return found[0] if len(found) == 1 else Mode.NONE


def wait_for_mode(target: Mode, ctx, *, prompt: str) -> None:
    """Show `prompt` and wait until the clock is in `target` mode."""
    ui, said = ctx.ui, set()
    shown = ctx.prompted == prompt
    ctx.prompted = None
    start, last, hinted, brom_seen = ctx.clock(), None, False, None

    def tell(key, text, again=True):
        nonlocal last
        if key not in said:
            said.add(key)
            last = None
            ui.redraw()
            ui.say(text)
            if again:
                ui.physical(prompt)

    while True:
        try:
            found = detect(ctx)
        except UsbNoPermission as e:
            tell("permission", str(e))
            ctx.sleep(POLL_SECONDS)
            continue
        mode = found[0] if len(found) == 1 else Mode.NONE
        if len(found) > 1:
            tell("several", SEVERAL.format(", ".join(m.value for m in found)))
        elif mode == target:
            if shown:
                if mode.value != last:
                    ui.status(mode.value)
                ui.keep("Found it. Let go of the buttons if you still hold them.")
            return
        elif not shown:
            ui.physical(prompt)
            shown, start = True, ctx.clock()
        elif mode == Mode.PRELOADER and target == Mode.BROM:
            tell(mode, PRELOADER_HINT)
        elif mode not in (Mode.NONE, Mode.PRELOADER, Mode.BROM):
            tell(mode, f"The clock is in {mode.value} mode, not {target.value}. Unplug its power and try again:")
        if mode == Mode.BROM:
            brom_seen = ctx.clock()
        elif target == Mode.FASTBOOT and mode == Mode.NONE and brom_seen is not None and ctx.clock() - brom_seen >= STARTED_AFTER:
            said.discard("started")
            tell("started", STARTED_NORMALLY)
            brom_seen = None
        if mode.value != last:
            ui.status(mode.value)
            last = mode.value
        waited = ctx.clock() - start
        if mode == Mode.NONE and not hinted and waited >= HINT_AFTER:
            ui.clear_status()
            ui.say(NOTHING_HINT + ("\n" + WINDOWS_HINT if sys.platform.startswith("win") else ""))
            hinted, last = True, None
        if waited >= REMIND_AFTER:
            ui.redraw()
            ui.physical(prompt)
            ui.say("Still waiting. Do this whenever you are ready. The tool finds the clock by itself.")
            start, last, said = ctx.clock(), None, set()
        ctx.sleep(POLL_SECONDS)


def wait_quiet(ctx, target: Mode, seconds: float) -> bool:
    """Wait a while for a mode the clock reaches by itself."""
    end = ctx.clock() + seconds
    while ctx.clock() < end:
        if current(ctx) == target:
            return True
        ctx.sleep(1)
    return False


def wait_gone(ctx) -> None:
    """Until the clock is off USB: the person has done what the screen asks."""
    with ctx.ui.busy("Waiting for the clock's power to be unplugged") as job:
        while True:
            try:
                if not detect(ctx):
                    break
            except UsbNoPermission:
                pass
            ctx.sleep(POLL_SECONDS)
        job.done("The clock is unplugged")
