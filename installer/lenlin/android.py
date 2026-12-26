"""The started display: its shell, Wi-Fi, clock, and Kiosk Satellite or a plain tablet."""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

from lenlin import staticip
from lenlin.downloads import fetch
from lenlin.engine import Step, Stop, Trouble
from lenlin.modes import POWER_CYCLE, Mode, detect, same_display, wait_for_mode
from lenlin.runner import CommandFailed
from lenlin.staticip import StaticIp

KIOSK = "me.jxl.kiosk_satellite"
UPDATER = "org.lineageos.updater"
WIFI_STORE = "/data/misc/apexdata/com.android.wifi/WifiConfigStore.xml"
MODELS = ("amber", "msm8x53_som")      # LineageOS, and our first firmware
JOIN_SECONDS = 45
GONE = re.compile(r"device ('.*' )?not found|no devices|device offline")
KIOSK_SECONDS = 300


def quote(text: str) -> str:
    """One word for the display's shell."""
    return "'" + text.replace("'", "'\\''") + "'"


def adb_on(ctx, serial: str, *args, **options):
    return ctx.runner.run([ctx.state["tools"].adb, "-s", serial, *args], **options)


def adb(ctx, *args, **options):
    return adb_on(ctx, ctx.state["serial"], *args, **options)


def shell(ctx, command: str, *, hide=(), check=True, timeout=60, log_output=True) -> str:
    hide = [h for secret in hide for h in (quote(secret), secret)]
    result = adb(ctx, "shell", command, check=check, timeout=timeout, hide=hide, log_output=log_output)
    # A display that is gone is never an empty answer: a wait would go on for ever.
    if result.code and GONE.search(result.out):
        raise CommandFailed(["adb"], result)
    return result.out.replace("\r\n", "\n").strip()


def getprop(ctx, name: str) -> str:
    return shell(ctx, f"getprop {name}", check=False, timeout=20)


def wait_quiet(ctx, target: Mode, seconds: float) -> bool:
    """Wait a while for a mode the display reaches by itself."""
    end = ctx.clock() + seconds
    while ctx.clock() < end:
        if any(m == target and _ours(ctx, m, s) for m, s in detect(ctx)):
            return True
        ctx.sleep(1)
    return False


def _ours(ctx, mode: Mode, serial: str) -> bool:
    """Whether it is this run's display. Notes the number it has now."""
    known = ctx.state.get("serial")
    if known and not same_display(known, mode, serial):
        return False
    if mode == Mode.ADB and serial != known:
        model = adb_on(ctx, serial, "shell", "getprop ro.product.device", check=False, timeout=20).out.strip()
        if model not in MODELS:
            return False
        ctx.state["serial"] = serial
    return True


def wait_started(ctx, seconds: float) -> str:
    """After a restart: "started", or where it ended up instead ("fastboot", "recovery", "")."""
    begin = ctx.clock()
    stuck: dict = {}
    while ctx.clock() - begin < seconds:
        found = detect(ctx)
        mode, serial = found[0] if len(found) == 1 else (Mode.NONE, "")
        if mode in (Mode.ADB, Mode.FASTBOOT, Mode.RECOVERY) and not _ours(ctx, mode, serial):
            mode = Mode.NONE            # a phone, while the display is away
        if mode == Mode.ADB:
            try:
                if getprop(ctx, "sys.boot_completed") == "1":
                    return "started"
            except CommandFailed:       # it went away while it was asked
                pass
        # Seen for 20 seconds: it stays there. Shorter, it is only on its way.
        stuck = {mode: stuck.get(mode, ctx.clock())}
        if mode in (Mode.FASTBOOT, Mode.RECOVERY) and ctx.clock() - stuck[mode] >= 20:
            return mode.value
        ctx.sleep(2)
    return ""


def ready(ctx) -> None:
    """The display started, with root over adb. Asks for the cable when it is not there."""
    while True:
        wait_for_mode(Mode.ADB, ctx, prompt=(
            "Plug the display's USB cable into this computer, with the display started. If it does not start by itself: "
            + POWER_CYCLE))
        if wait_started(ctx, 180) == "started":
            break
    if shell(ctx, "id -u", check=False) != "0":
        adb(ctx, "root", check=False, timeout=30)
        for _ in range(15):
            ctx.sleep(2)
            if wait_started(ctx, 30) == "started" and shell(ctx, "id -u", check=False) == "0":
                return
        raise Trouble("The display does not give this tool full access.", device=True)


def restart(ctx, why: str) -> None:
    adb(ctx, "reboot", timeout=30)
    with ctx.ui.busy(why):
        for _ in range(30):         # it is still there for a moment
            if not detect(ctx):
                break
            ctx.sleep(1)
        how = wait_started(ctx, 240)
    if how != "started":
        raise Trouble("The display did not come back after its restart.", device=True)
    ready(ctx)


# Wi-Fi and clock

def wifi(ctx) -> tuple:
    """The network the display is on and its address, or ("", "")."""
    text = shell(ctx, "echo_service wifi status", check=False, timeout=30)
    m = re.match(r"connected to (.*), \d+ MHz, -?\d+ dBm, (\d+\.\d+\.\d+\.\d+)", text)
    return (m.group(1), m.group(2)) if m else ("", "")


def _until(ctx, seconds, ready_now) -> bool:
    end = ctx.clock() + seconds
    while True:
        if ready_now():
            return True
        if ctx.clock() >= end:
            return False
        ctx.sleep(2)


def join(ctx, ssid: str, password: str | None) -> None:
    while True:
        if password is None:
            password = ctx.ui.ask_secret(f"Password of {ssid} (it is not shown, saved or logged; Enter for a network without "
                                         "one): ")
        command = f"echo_service wifi connect {quote(ssid)}" + (f" {quote(password)}" if password else "")
        with ctx.ui.busy(f"Joining {ssid}"):
            shell(ctx, command, hide=[password], check=False, timeout=90)
            joined = _until(ctx, JOIN_SECONDS, lambda: wifi(ctx)[0] == ssid)
        if joined:
            return
        ctx.ui.say(f"The display could not join {ssid}. Usually the password has a typo.")
        password = ctx.ui.ask_secret("Type the password again, or press Enter to choose the network on the display: ")
        if not password:
            on_screen(ctx)
            return


def on_screen(ctx) -> None:
    shell(ctx, "am start -a android.settings.WIFI_SETTINGS", check=False)
    ctx.ui.physical("Choose your Wi-Fi network on the display and type its password there. The tool goes on when the "
                    "display is connected.")
    with ctx.ui.busy("Waiting for Wi-Fi"):
        while not wifi(ctx)[1]:
            ctx.sleep(2)


def fix_address(ctx, static: StaticIp) -> None:
    """Android keeps it in its list of networks."""
    ssid = wifi(ctx)[0]

    def store() -> str:
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "store.xml"
            adb(ctx, "pull", WIFI_STORE, copy, timeout=60)
            return copy.read_bytes().decode("utf-8")
    try:
        staticip.with_fixed_address(store(), ssid, static)
    except ValueError:
        ctx.ui.keep("The display's list of networks is not as expected, so its address stays automatic. You can fix it in "
                    "your router instead.")
        return
    # It stays off until after the restart: Android writes its own list back while Wi-Fi is on.
    shell(ctx, "svc wifi disable")
    try:
        with ctx.ui.busy("Saving the fixed address"):
            ctx.sleep(12)           # Android saves the list up to 10 seconds after a change
            with tempfile.TemporaryDirectory() as folder:
                copy = Path(folder) / "store.xml"
                copy.write_bytes(staticip.with_fixed_address(store(), ssid, static).encode("utf-8"))
                adb(ctx, "push", copy, "/data/local/tmp/lenlin-wifi", timeout=60)
            shell(ctx, f"cat /data/local/tmp/lenlin-wifi > {WIFI_STORE}; rm /data/local/tmp/lenlin-wifi; sync")
        restart(ctx, "Restarting the display with its new address")
    finally:
        shell(ctx, "svc wifi enable", check=False)
    if not _until(ctx, 90, lambda: wifi(ctx)[1] == static.address):
        ctx.ui.keep(f"The display did not take the address {static.address}. Try another one with: lenlin wifi")


def computer_zone(platform=sys.platform) -> str:
    """This computer's time zone, as the display understands it, or ""."""
    if platform.startswith("win"):
        import subprocess
        try:
            return subprocess.run(["tzutil", "/g"], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    where = os.path.realpath("/etc/localtime")
    return where.split("zoneinfo/", 1)[1].removeprefix("posix/") if "zoneinfo/" in where else ""


class NetworkStep(Step):
    name = "network"
    title = "Connect Wi-Fi and set the clock"

    def run(self, ctx) -> None:
        import time
        ready(ctx)
        zone = ctx.answer("zone")
        if zone:
            shell(ctx, f"echo_service time sync {int(time.time())} {quote(zone)}", check=False)
            now_zone = getprop(ctx, "persist.sys.timezone")
            if now_zone:
                ctx.ui.keep(f"Setting the time zone to match this computer: {now_zone}. You can change it later in "
                            "LineageOS's settings.")
        ssid = ctx.answer("ssid")
        if ctx.answer("keep") and not ctx.state.get("fresh"):
            with ctx.ui.busy("Waiting for Wi-Fi"):
                _until(ctx, 60, lambda: wifi(ctx)[1])
        now, address = wifi(ctx)
        if not address or (ssid and now != ssid):
            if ssid:
                join(ctx, ssid, ctx.state.get("password"))
            else:
                on_screen(ctx)
        static = ctx.answer("address")
        if static and wifi(ctx)[1] != static["address"]:
            fix_address(ctx, StaticIp(**{**static, "dns": tuple(static["dns"])}))
        ctx.ui.keep("The display is on Wi-Fi.")


# Kiosk Satellite, or a tablet

def kiosk(ctx) -> tuple:
    """Kiosk Satellite's version, or "", and whether it is the device owner."""
    m = re.search(r"^Kiosk Satellite: (\d[^,\s]*)(, device owner)?", shell(ctx, "echo_service status", check=False), re.M)
    return (m.group(1), bool(m.group(2))) if m else ("", False)


class KioskStep(Step):
    name = "kiosk"
    title = "Install Kiosk Satellite"

    def run(self, ctx) -> None:
        ready(ctx)
        if ctx.answer("keep") and kiosk(ctx)[1]:
            return
        if getprop(ctx, "persist.echo.ks_install") == "0":
            shell(ctx, "setprop persist.echo.ks_install 1")
        for number in range(3):
            # The system's own installer. Asking again while it still runs changes nothing.
            shell(ctx, "setprop ctl.start echo_ks_install")
            with ctx.ui.busy("The display downloads and sets up Kiosk Satellite") as job:
                if _until(ctx, KIOSK_SECONDS, lambda: kiosk(ctx)[1]):
                    job.done("Kiosk Satellite is installed")
                    return
            if kiosk(ctx)[0]:
                ctx.ui.keep("Kiosk Satellite is installed, but Android did not make it the owner of the display. That "
                            "happens when the display has an account. It works, but asks before it updates itself. "
                            "Remove the accounts in Settings, then restart the display.")
                return
            if not wifi(ctx)[1]:
                raise Trouble("The display lost its Wi-Fi, so it could not download Kiosk Satellite.", again=True)
            if number < 2:
                ctx.ui.say("It is not there yet. The display tries again.")
        raise Trouble("The display is on Wi-Fi, but could not download Kiosk Satellite from GitHub.", again=True)


class TabletStep(Step):
    name = "tablet"
    title = "Make it a plain Android tablet"

    def run(self, ctx) -> None:
        ready(ctx)
        if kiosk(ctx)[0]:
            raise Stop("Kiosk Satellite is already on this display, and Android only lets go of it when everything is "
                       "erased. Run: lenlin setup --no-kiosk --restart, and type reinstall when it asks.")
        if ctx.answer("keep") and getprop(ctx, "persist.echo.ks_install") == "0":
            return
        # Before Wi-Fi: the system installs Kiosk Satellite as soon as it is online, unless this is 0.
        # The restart ends the run that already waits, and turns on the Updater app.
        shell(ctx, "setprop persist.echo.ks_install 0")
        # The image keeps one app in memory, which suits a kiosk.
        shell(ctx, "device_config put activity_manager max_cached_processes 12", check=False)
        restart(ctx, "Restarting the display as a tablet")
        if getprop(ctx, "persist.echo.ks_install") != "0":
            raise Trouble("The display did not keep the tablet setting.", again=True)


class AppStoreStep(Step):
    name = "fdroid"
    title = "Install the F-Droid app store"

    def run(self, ctx) -> None:
        ready(ctx)
        with ctx.ui.busy("Installing F-Droid"):
            adb(ctx, "install", "-r", fetch("fdroid", ctx), timeout=300)
