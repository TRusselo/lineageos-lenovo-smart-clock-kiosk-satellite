"""Everything written over fastboot, and the list of what may be.

The bootloader's fastboot (LK) hangs on the questions Google's fastboot asks before it writes, so writing goes
through fbmulti.py (downloaded, pinned), which sends the download and the flash command straight over USB.
Only slot A is written. misc goes last: until then the bootloader keeps its old choice of system.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from lenlin_clock import android, misc, sparse
from lenlin_clock.downloads import fetch
from lenlin_clock.engine import Step, Stop, Trouble
from lenlin_clock.modes import CONNECT, FASTBOOT_PROMPT, POWER_CYCLE, Mode, current, helper_env, wait_for_mode, wait_quiet
from lenlin_clock.release import version
from lenlin_clock.runner import CommandFailed, stop
from lenlin_clock.uvrun import uv_path, uv_python

BOX = CONNECT + FASTBOOT_PROMPT
FLASH_SET = {"boot_a", "vendor_a", "vbmeta_a", "system_a", "oem_a", "userdata", "misc"}
PIECE = 90 << 20            # the bootloader takes 96 MiB at once
WIPE = 8 << 20              # zeros over the start of user storage: Android makes it new when it starts
LEFT_AFTER = 3              # looks with the clock out of fastboot before that counts
# fbmulti.py asks libusb whether a kernel driver holds the interface. On Windows libusb cannot answer that and
# pyusb raises an error, so there the answer is no.
SHIM = ("import runpy, sys, usb.core\n"
        "if sys.platform.startswith('win'):\n"
        "    usb.core.Device.is_kernel_driver_active = lambda self, interface: False\n"
        "script = sys.argv[1]\n"
        "sys.argv = sys.argv[1:]\n"
        "runpy.run_path(script, run_name='__main__')\n")


class ForbiddenCommand(Exception):
    pass


def assert_safe(pairs) -> None:
    """The bootloader, the partition table, the clock's keys and slot B are never written from here."""
    for _, part in pairs:
        if part not in FLASH_SET:
            raise ForbiddenCommand(f"refusing to flash {part}")


def write(ctx, pairs, title: str) -> None:
    """Each (file, partition), in order. The clock has to be in fastboot mode."""
    assert_safe(pairs)
    args = [*uv_python(uv_path(ctx), "--with", "pyusb"), "-c", SHIM, fetch("fbmulti.py", ctx),
            *[f"{f}={part}" for f, part in pairs]]
    log = ctx.paths.root / "fbmulti-output.txt"
    proc = ctx.runner.spawn(args, out_file=log, env=helper_env(ctx.paths.cache))
    gone = 0
    try:
        with ctx.ui.busy(title) as job:
            while proc.poll() is None:
                done = log.read_text(errors="replace").count("<- OKAY") // 2 if log.is_file() else 0
                job.note(f"{done} of {len(pairs)}", done, len(pairs))
                # A clock that left would otherwise be waited for by fbmulti.py, for 5 minutes.
                gone = gone + 1 if current(ctx) != Mode.FASTBOOT else 0
                if gone >= LEFT_AFTER:
                    break
                ctx.sleep(1)
    finally:
        if proc.poll() is None:
            stop(proc)
        text = ctx.runner.finished(proc)
        log.unlink(missing_ok=True)
    if gone >= LEFT_AFTER or proc.returncode != 0 or "ALL DONE" not in text:
        raise Trouble("The clock stopped in the middle of the installation. Usually the cable moved or the power blinked. "
                      "Those parts are written again.", device=True)


# Unlocking

def _value(out: str, key: str) -> str:
    m = re.search(rf"^(?:\(bootloader\)\s*)?{re.escape(key)}[:=][ \t]*(\S*)", out, re.M)
    return m.group(1) if m else ""


def serial_in_fastboot(ctx) -> str:
    out = ctx.runner.run([ctx.state["tools"].fastboot, "devices"], check=False, timeout=20).out
    found = [line.split()[0] for line in out.splitlines() if re.search(r"\sfastboot\s*$", line)]
    if len(found) > 1:
        raise Trouble("More than one device is in fastboot mode, so nothing was sent to any of them.",
                      "Unplug every one except the clock")
    if not found:
        raise Trouble("Google's fastboot does not see the clock, although it is in fastboot mode. On Windows, that is a "
                      "missing driver (see the guide).", device=True)
    return found[0]


def fastboot(ctx, serial: str, *args, timeout=30):
    if args not in (("getvar", "unlocked"), ("getvar", "at-vboot-state"), ("flashing", "unlock"), ("reboot",)):
        raise ForbiddenCommand(f"refusing: fastboot {' '.join(args)}")
    return ctx.runner.run([ctx.state["tools"].fastboot, "-s", serial, *args], check=False, timeout=timeout).out


def locks(ctx, serial: str) -> tuple:
    """Whether the bootloader and verified boot are unlocked. Only this kind of device answers both."""
    loader = _value(fastboot(ctx, serial, "getvar", "unlocked"), "unlocked")
    verified = _value(fastboot(ctx, serial, "getvar", "at-vboot-state"), "avb-locked")
    if loader not in ("yes", "no") or verified not in ("0", "1"):
        raise Trouble("The device in fastboot mode did not answer as a Lenovo Smart Clock does. Nothing was changed.", device=True)
    return loader == "yes", verified == "0"


def unlock(ctx, serial: str) -> None:
    loader, verified = locks(ctx, serial)
    if loader and verified:
        return
    if not ctx.answer("erase"):
        raise Stop("The clock is locked, and unlocking it erases everything on it. Nothing was changed. To install LineageOS "
                   "and erase it, run lenlin-clock setup --restart and type reinstall when it asks.")
    if not loader:
        with ctx.ui.busy("Unlocking the bootloader"):
            fastboot(ctx, serial, "flashing", "unlock", timeout=120)
    if not verified:
        keys = sorted(Path(fetch("cube-avb-unlock", ctx)).rglob("cube_unlock_credentials_v2.zip"))
        if not keys:
            raise Trouble("The unlock download is not complete.", again=True)
        # The script calls plain `fastboot`: the downloaded one comes first.
        env = {**os.environ, "PATH": os.pathsep.join([str(ctx.state["tools"].fastboot.parent), os.environ.get("PATH", "")])}
        with ctx.ui.busy("Unlocking verified boot"):
            ctx.runner.run([*uv_python(uv_path(ctx), "--with", "pycryptodome"), fetch("at_auth_unlock.py", ctx), "-s", serial,
                            keys[0]], timeout=300, env=env)
    if locks(ctx, serial) != (True, True):
        raise Trouble("The clock is still locked. No system was written.", device=True)


# Installing

def enter_fastboot(ctx) -> None:
    """The clock in fastboot mode, by itself when Android answers."""
    if current(ctx) == Mode.FASTBOOT:
        return
    if ctx.state.get("ip") and android.look(ctx) == "here":
        with ctx.ui.busy("Restarting the clock into fastboot mode"):
            try:
                android.adb(ctx, "reboot", "bootloader", check=False, timeout=30)
            except (CommandFailed, subprocess.TimeoutExpired):
                pass
            if wait_quiet(ctx, Mode.FASTBOOT, 45):
                return
    wait_for_mode(Mode.FASTBOOT, ctx, prompt=BOX)


def pieces(ctx) -> list:
    """The images as (file, partition), cut to what the bootloader takes. Kept for a rerun."""
    images = ctx.state["images"]
    folder = Path(images["system"]).parent / "pieces"
    listed = folder / "list.json"
    try:
        found = [(folder / name, part) for name, part in json.loads(listed.read_text())]
        if found and all(f.is_file() for f, _ in found):
            return found
    except (OSError, ValueError):
        pass
    folder.mkdir(parents=True, exist_ok=True)
    found = []
    with ctx.ui.busy("Preparing the parts"):
        for name in ("system", "oem"):
            found += [(Path(p), f"{name}_a") for p in sparse.write_pieces(images[name], folder / name, PIECE)]
    # The bootloader starts a system only when boot and vbmeta belong together, so they come last.
    found += [(Path(images[name]), f"{name}_a") for name in ("vendor", "boot", "vbmeta")]
    listed.write_text(json.dumps([[os.path.relpath(f, folder), part] for f, part in found]))
    return found


def host_key(ctx) -> str:
    """This computer's public adb key. adb makes one the first time it runs."""
    key = Path.home() / ".android" / "adbkey"
    public = key.with_name("adbkey.pub")
    if not public.is_file():
        tool = ctx.state["tools"].adb
        ctx.runner.run([tool, "start-server"], check=False, timeout=30)
        if not public.is_file():
            key.parent.mkdir(exist_ok=True)
            if key.is_file():
                text = ctx.runner.run([tool, "pubkey", key], check=False, timeout=30, log_output=False).out.strip()
                return text if text.startswith("QAAAA") else ""
            ctx.runner.run([tool, "keygen", key], check=False, timeout=30)
    try:
        return public.read_text().strip()
    except OSError:
        return ""


def install(ctx) -> None:
    """Slot A, and with "erase" also user storage and the note for the first start. An update keeps both."""
    erase, ssid = ctx.answer("erase"), ctx.answer("ssid") or ""
    if erase and ssid and ctx.state.get("password") is None:
        ctx.state["password"] = android.ask_password(ctx, ssid)       # a rerun: it was not saved
    pairs = pieces(ctx)
    key = host_key(ctx)
    enter_fastboot(ctx)
    serial = serial_in_fastboot(ctx)
    ctx.state["serial"] = ctx.state.get("serial") or serial
    unlock(ctx, serial)
    ctx.ui.say(f"LineageOS {version(ctx)} goes onto the clock. Keep the cable and the power in. The screen stays off until all "
               "parts are installed. That is normal.")
    with tempfile.TemporaryDirectory() as folder:       # only this account may read it, and it is gone afterwards
        if erase:
            zeros, note = Path(folder) / "userdata.img", Path(folder) / "misc.img"
            zeros.write_bytes(bytes(WIPE))
            note.write_bytes(misc.build(misc.note(kiosk=not ctx.answer("tablet"), key=key, ssid=ssid,
                                                  password=ctx.state.get("password") or "")))
            pairs = [*pairs, (zeros, "userdata"), (note, "misc")]
        elif ctx.state.get("slot") == "_b":
            # The clock updated itself into slot B, and would start that again. B stays the one to fall back to.
            slots = Path(folder) / "misc.img"
            slots.write_bytes(misc.build(b""))
            pairs = [*pairs, (slots, "misc")]
        write(ctx, pairs, "Installing LineageOS, about 3 minutes")
    leave_fastboot(ctx, serial)


def leave_fastboot(ctx, serial: str) -> None:
    try:
        fastboot(ctx, serial, "reboot", timeout=20)
    except subprocess.TimeoutExpired:
        pass
    if wait_quiet(ctx, Mode.NONE, 10):
        return
    ctx.ui.physical(POWER_CYCLE)
    with ctx.ui.busy("Waiting for the clock to leave fastboot mode"):
        while current(ctx) == Mode.FASTBOOT:
            ctx.sleep(0.5)


class UnlockStep(Step):
    name = "unlock"
    title = "Unlock the clock"
    box = BOX
    usb = True

    def run(self, ctx) -> None:
        enter_fastboot(ctx)
        serial = serial_in_fastboot(ctx)
        ctx.state["serial"] = ctx.state.get("serial") or serial
        unlock(ctx, serial)


class InstallStep(Step):
    name = "install"
    title = "Install LineageOS"
    box = BOX
    usb = True

    def run(self, ctx) -> None:
        install(ctx)


AGAIN = {"again": "install LineageOS once more"}


class FirstStartStep(Step):
    """Over Wi-Fi. When the clock stops answering here it has to start, never to go to fastboot mode."""
    name = "start"
    title = "Start LineageOS"

    def run(self, ctx) -> None:
        erase, wrong = ctx.answer("erase"), 0
        while True:
            if ctx.state.get("again"):
                install(ctx)
                ctx.state["again"] = False
            elif current(ctx) == Mode.FASTBOOT:
                leave_fastboot(ctx, serial_in_fastboot(ctx))
            ctx.ui.say("The first start takes a few minutes. " + (
                "Then the clock joins your Wi-Fi, and the tool finds it there." if ctx.answer("ssid") or not erase else
                "Then the clock shows its list of Wi-Fi networks: choose yours there."))
            if android.locate(ctx, what="Waiting for LineageOS to start", words=AGAIN) == "again":
                ctx.state["again"] = True
                continue
            release = android.getprop(ctx, "ro.echo.release")
            if release == version(ctx):
                ctx.ui.keep(f"LineageOS {release} runs.")
                return
            wrong += 1
            if wrong == 3:
                raise Stop("LineageOS was installed three times, and the clock still starts something else. Please report it.")
            ctx.ui.say(f"The clock runs {'LineageOS ' + release if release else 'another system'} instead of LineageOS "
                       f"{version(ctx)}. It is installed again.")
            ctx.state["again"] = True
