"""The started clock, over Wi-Fi: its shell, network, time, and Kiosk Satellite or a plain tablet.

The clock's USB port is a host once Android runs, so adb works over the network only, at the clock's own
address. Nothing is sent to a device before it says it is a Lenovo Smart Clock.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from lenlin_clock import staticip
from lenlin_clock.downloads import fetch
from lenlin_clock.engine import Step, Stop, Trouble
from lenlin_clock.runner import CommandFailed, Result
from lenlin_clock.staticip import StaticIp

KIOSK = "me.jxl.kiosk_satellite"
WIFI_STORE = "/data/misc/apexdata/com.android.wifi/WifiConfigStore.xml"
MODELS = {"cube": "lineage", "mt8167s_som": "first"}      # LineageOS, and the first project's firmware
PORT = 5555
JOIN_SECONDS = 90
KIOSK_SECONDS = 300
ASK_AFTER = 300
GONE = re.compile(r"device ('.*' )?not found|no devices|device offline|error: closed|protocol fault|"
                  r"[Cc]onnection re(set|fused)|failed to connect|unauthorized")
WHERE = ("Look up the clock's address. On the clock: **Settings > Network & internet > Wi-Fi**, tap the gear next to your "
         "network, then **Advanced**: it is under IP address. Your router's list of devices shows it too.")
WRONG_WIFI = ("If the clock shows a list of Wi-Fi networks instead, it could not join yours. Choose the network there and type "
              "its password. The tool goes on when the clock is connected.")
ALLOW = "Tap **Allow** on the clock's screen, where it asks about debugging."


def quote(text: str) -> str:
    """One word for the clock's shell."""
    return "'" + text.replace("'", "'\\''") + "'"


# Reaching it

def at(ctx) -> str:
    if not ctx.state.get("ip"):
        raise CommandFailed(["adb"], Result(1, "no devices"))
    return f"{ctx.state['ip']}:{PORT}"


def _adb(ctx, *args, **options):
    return ctx.runner.run([ctx.state["tools"].adb, *args], **options)


def adb(ctx, *args, **options):
    return _adb(ctx, "-s", at(ctx), *args, **options)


def shell(ctx, command: str, *, hide=(), check=True, timeout=60, log_output=True) -> str:
    hide = [h for secret in hide if secret for h in (quote(secret), secret)]
    result = adb(ctx, "shell", command, check=check, timeout=timeout, hide=hide, log_output=log_output)
    # A clock that is gone is never an empty answer: a wait would go on for ever.
    if result.code and GONE.search(result.out):
        raise CommandFailed(["adb"], result)
    return result.out.replace("\r\n", "\n").strip()


def getprop(ctx, name: str, **options) -> str:
    return shell(ctx, f"getprop {name}", check=False, timeout=20, **options)


def call(ctx, ip: str) -> str:
    """"device" when it answers there, "refused" when it does not know this computer's key, or ""."""
    try:
        said = _adb(ctx, "connect", f"{ip}:{PORT}", check=False, timeout=20).out
        state = _adb(ctx, "-s", f"{ip}:{PORT}", "get-state", check=False, timeout=15).out
    except subprocess.TimeoutExpired:
        return ""
    if "unauthorized" in state or "failed to authenticate" in said:
        return "refused"
    if state.strip().splitlines()[-1:] == ["device"]:
        return "device"
    _adb(ctx, "disconnect", f"{ip}:{PORT}", check=False, timeout=15)
    return ""


def announced(ctx) -> list:
    """The addresses at which this run's clock says it is, by its serial number. Others on the network are not asked."""
    serial = ctx.state.get("serial")
    if not serial:
        return []
    try:
        out = _adb(ctx, "mdns", "services", check=False, timeout=15, log_output=False).out
    except subprocess.TimeoutExpired:
        return []
    found = re.findall(r"^(\S+)\s+_adb\._tcp\.?\s+(\d+\.\d+\.\d+\.\d+):%d\s*$" % PORT, out, re.M)
    return [ip for name, ip in found if re.fullmatch(rf"adb-{re.escape(serial)}(-\w+)?", name)]


def is_ours(ctx, ip: str, typed: bool = False) -> bool:
    """Whether a clock answers there, and this run's one. Notes where it is."""
    before = ctx.state.get("ip")
    ctx.state["ip"] = ip
    try:
        model = getprop(ctx, "ro.product.device")
        if model in MODELS:
            serial = getprop(ctx, "ro.serialno", log_output=False)
            if typed or not ctx.state.get("serial") or serial == ctx.state["serial"]:
                ctx.state.update(serial=serial or ctx.state.get("serial"), model=model)
                return True
    except (CommandFailed, subprocess.TimeoutExpired):
        pass
    ctx.state["ip"] = before
    return False


def look(ctx) -> str:
    """"here" when the clock answers and has started, "refused", or ""."""
    refused = False
    for ip in dict.fromkeys([*filter(None, [ctx.state.get("ip")]), *announced(ctx)]):
        how = call(ctx, ip)
        refused |= how == "refused"
        if how == "device" and is_ours(ctx, ip):
            try:
                return "here" if getprop(ctx, "sys.boot_completed") == "1" else ""
            except (CommandFailed, subprocess.TimeoutExpired):
                return ""
    return "refused" if refused else ""


def ask_address(ctx, prompt: str) -> str:
    """An address where a clock answers, or what else was typed: "" or a word."""
    while True:
        typed = ctx.ui.ask(prompt).strip().lower()
        if not typed or typed.isalpha():
            return typed
        try:
            ip = staticip.ip(typed)
        except ValueError as e:
            ctx.ui.say(str(e))
            continue
        with ctx.ui.busy(f"Asking {ip}"):
            how = call(ctx, ip)
            ours = how == "device" and is_ours(ctx, ip, typed=True)
        if ours:
            return ip
        if how == "refused":
            ctx.state["refused"] = ip
            return "refused"
        ctx.ui.say(f"The device at {ip} is not a Lenovo Smart Clock, so nothing was done to it." if how else
                   f"Nothing answers at {ip}. Is it the clock's address, and is this computer on the same network?")


def locate(ctx, *, what="Waiting for the clock on Wi-Fi", words: dict | None = None, ask_after=ASK_AFTER) -> str:
    """Until the clock has started and answers. `words`: what else the person may type, and what it does."""
    words = words or {}
    while True:
        begin, allow = ctx.clock(), False
        with ctx.ui.busy(what):
            while ctx.clock() - begin < ask_after:
                how = look(ctx)
                if how == "here":
                    return ""
                if how == "refused" and ctx.clock() - begin > 20:
                    allow = True
                    break
                ctx.sleep(3)
        if allow:
            ctx.ui.physical(ALLOW)
        else:
            ctx.ui.say("The clock has not shown up on the network yet.")
            ctx.ui.physical(WHERE + "\n" + WRONG_WIFI + "\nIf its screen stays dark: unplug the clock's round power plug, wait "
                            "3 seconds, and plug it back in. Hold no buttons.")
        more = "".join(f", {word} to {does}" for word, does in words.items())
        typed = ask_address(ctx, f"Type the clock's address{more}, or press Enter to keep waiting: ")
        if typed in words:
            return typed
        ask_after = 60


def ready(ctx) -> None:
    """The clock started, with root over adb."""
    locate(ctx)
    if shell(ctx, "id -u", check=False) == "0":
        return
    adb(ctx, "root", check=False, timeout=30)
    for _ in range(15):
        ctx.sleep(2)
        _adb(ctx, "disconnect", at(ctx), check=False, timeout=15)
        locate(ctx)
        if shell(ctx, "id -u", check=False) == "0":
            return
    raise Trouble("The clock does not give this tool full access.", again=True)


def boot_id(ctx) -> str:
    try:
        return shell(ctx, "cat /proc/sys/kernel/random/boot_id", check=False, timeout=15)
    except (CommandFailed, subprocess.TimeoutExpired):
        return ""


def came_back(ctx, old: str, why: str) -> None:
    """Wait for the restart that was just asked for."""
    with ctx.ui.busy(why):
        for _ in range(60):
            ctx.sleep(3)
            if look(ctx) == "here" and boot_id(ctx) not in ("", old):
                break
    ready(ctx)
    if boot_id(ctx) == old:
        raise Trouble("The clock did not restart.", again=True)


def restart(ctx, why: str) -> None:
    old = boot_id(ctx)
    adb(ctx, "reboot", check=False, timeout=30)
    came_back(ctx, old, why)


# Wi-Fi and clock

def wifi(ctx) -> tuple:
    """The network the clock is on and its address, or ("", "")."""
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
    """Another network. The clock leaves the one it is reached over, so it is looked for again."""
    while True:
        if password is None:
            password = ask_password(ctx, ssid)
        command = f"echo_service wifi connect {quote(ssid)}" + (f" {quote(password)}" if password else "")
        with ctx.ui.busy(f"Joining {ssid}"):
            try:
                shell(ctx, command, hide=[password], check=False, timeout=90)
            except (CommandFailed, subprocess.TimeoutExpired):
                pass
            if _until(ctx, JOIN_SECONDS, lambda: look(ctx) == "here" and wifi(ctx)[0] == ssid):
                return
        if look(ctx) != "here":
            locate(ctx, ask_after=0)
        if wifi(ctx)[0] == ssid:
            return
        ctx.ui.say(f"The clock could not join {ssid}. Usually the password has a typo.")
        password = ctx.ui.ask_secret("Type the password again, or press Enter to leave the clock on its network: ")
        if not password:
            return


def password_problem(password: str) -> str:
    """What is wrong with a Wi-Fi password, before a clock is set up with it."""
    if password and not (8 <= len(password.encode("utf-8")) <= 63 or re.fullmatch(r"[0-9A-Fa-f]{64}", password)):
        return "A Wi-Fi password has 8 to 63 characters."
    return ""


def ask_password(ctx, ssid: str) -> str:
    while True:
        password = ctx.ui.ask_secret(f"Password of {ssid} (it is not shown, saved or logged; Enter for a network without "
                                     "one): ")
        wrong = password_problem(password)
        if not wrong:
            return password
        ctx.ui.say(wrong)


def fix_address(ctx, static: StaticIp) -> None:
    """Android keeps it in its list of networks, which it writes back while it runs. So the clock does this by
    itself: it stops Android, saves the list and restarts."""
    ssid = wifi(ctx)[0]
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "store.xml"
        adb(ctx, "pull", WIFI_STORE, copy, timeout=60)
        try:
            text = staticip.with_fixed_address(copy.read_bytes().decode("utf-8"), ssid, static)
        except ValueError:
            ctx.ui.keep("The clock's list of networks is not as expected, so its address stays automatic. You can fix it in "
                        "your router instead.")
            return
        copy.write_bytes(text.encode("utf-8"))
        shell(ctx, "touch /data/local/tmp/lenlin-wifi; chmod 600 /data/local/tmp/lenlin-wifi")
        adb(ctx, "push", copy, "/data/local/tmp/lenlin-wifi", timeout=60)
    old, before = boot_id(ctx), ctx.state["ip"]
    shell(ctx, "nohup sh -c 'sleep 2; stop; sleep 3; cat /data/local/tmp/lenlin-wifi > " + WIFI_STORE +
          "; rm /data/local/tmp/lenlin-wifi; sync; reboot' >/dev/null 2>&1 &", check=False)
    ctx.state["ip"] = static.address
    came_back(ctx, old, "Restarting the clock with its new address")
    if wifi(ctx)[1] != static.address:
        ctx.ui.keep(f"The clock did not take the address {static.address}. Try another one with: lenlin-clock wifi")
        ctx.state["ip"] = wifi(ctx)[1] or before


def computer_zone(platform=sys.platform) -> str:
    """This computer's time zone, as the clock understands it, or ""."""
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
    title = "Set the time zone and the network"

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
        if ssid and not ctx.answer("erase") and wifi(ctx)[0] != ssid:
            join(ctx, ssid, ctx.state.get("password"))
        static = ctx.answer("address")
        if static and wifi(ctx)[1] != static["address"]:
            fix_address(ctx, StaticIp(**{**static, "dns": tuple(static["dns"])}))
        ctx.ui.keep(f"The clock is on Wi-Fi, at {wifi(ctx)[1] or ctx.state['ip']}.")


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
        if kiosk(ctx)[1]:
            return
        if getprop(ctx, "persist.echo.ks_install") == "0":
            shell(ctx, "setprop persist.echo.ks_install 1")
        for number in range(3):
            # The system's own installer. Asking again while it still runs changes nothing.
            shell(ctx, "setprop ctl.start echo_ks_install")
            with ctx.ui.busy("The clock downloads and sets up Kiosk Satellite") as job:
                if _until(ctx, KIOSK_SECONDS, lambda: kiosk(ctx)[1]):
                    job.done("Kiosk Satellite is installed")
                    return
            if kiosk(ctx)[0]:
                ctx.ui.keep("Kiosk Satellite is installed, but Android did not make it the owner of the clock. That "
                            "happens when the clock has an account. It works, but asks before it updates itself. "
                            "Remove the accounts in Settings, then restart the clock.")
                return
            if not wifi(ctx)[1]:
                raise Trouble("The clock lost its Wi-Fi, so it could not download Kiosk Satellite.", again=True)
            if number < 2:
                ctx.ui.say("It is not there yet. The clock tries again.")
        raise Trouble("The clock is on Wi-Fi, but could not download Kiosk Satellite from GitHub.", again=True)


class TabletStep(Step):
    name = "tablet"
    title = "Make it a plain Android tablet"

    def run(self, ctx) -> None:
        ready(ctx)
        if kiosk(ctx)[0]:
            raise Stop("Kiosk Satellite is already on this clock, and Android only lets go of it when everything is "
                       "erased. Run: lenlin-clock setup --no-kiosk --restart, and type reinstall when it asks.")
        # The image keeps one app in memory, which suits a kiosk.
        shell(ctx, "device_config put activity_manager max_cached_processes 12", check=False)
        if getprop(ctx, "persist.echo.ks_install") == "0":
            return          # the installer's note did it before the first start
        # The restart ends the run that already waits to install Kiosk Satellite.
        shell(ctx, "setprop persist.echo.ks_install 0")
        restart(ctx, "Restarting the clock as a tablet")
        if getprop(ctx, "persist.echo.ks_install") != "0":
            raise Trouble("The clock did not keep the tablet setting.", again=True)


class AppStoreStep(Step):
    name = "fdroid"
    title = "Install the F-Droid app store"

    def run(self, ctx) -> None:
        ready(ctx)
        with ctx.ui.busy("Installing F-Droid"):
            adb(ctx, "install", "-r", fetch("fdroid", ctx), timeout=300)
