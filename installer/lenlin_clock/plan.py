"""What a run does, in order, and everything it has to know before it begins."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from lenlin_clock import android, backup, doc, flash, mtk, release, staticip, wakeword
from lenlin_clock.downloads import fetch, load_manifest, platform_entry, require_free_space
from lenlin_clock.engine import Step, Stop, Trouble
from lenlin_clock.modes import CONNECT, POWER_CYCLE
from lenlin_clock.runner import Tools, platform_arch, platform_id
from lenlin_clock.settings import MIC_TIP, SCALE_TIP, MicStep, PluginStep, SaveSettingsStep, page
from lenlin_clock.ui import choose
from lenlin_clock.windrivers import UsbDkMissing

COPY_FREE_BYTES = 10 * 1024 ** 3


class ToolsStep(Step):
    name = "tools"
    title = "Check this computer and get adb and fastboot"

    def run(self, ctx) -> None:
        ctx.paths.root.mkdir(parents=True, exist_ok=True)
        if not ctx.state.get("release"):
            require_free_space(ctx.paths.root)
        fetch(f"platform-tools-{platform_id()}", ctx)
        ctx.state["tools"] = Tools.locate(ctx.paths.cache)


FIND = ("Which system does the clock have now?\n"
        "**Lenovo's own**, as it came: press Enter.\n"
        "**Kiosk Satellite or LineageOS**: type the clock's address, such as 10.0.0.23. " + android.WHERE.split(". ", 1)[1]
        + " On the first project's firmware: Settings, then About device.")
REFUSED = ("The clock at {} runs, but does not know this computer yet.\n"
           "- If its screen asks about debugging, tap Allow there and press Enter here. Nothing is erased.\n"
           "- If it asks nothing, use the computer that set the clock up. On this one, LineageOS can still be installed, "
           "which erases the clock. To keep Kiosk Satellite's settings, export them first, at http://{}:2324 in a browser.")


class FindStep(Step):
    name = "find"
    title = "Find the clock"

    def run(self, ctx) -> None:
        if ctx.state.get("start"):
            return              # a rerun: each step finds the clock where it needs it
        ctx.ui.say(FIND)
        while True:
            typed = android.ask_address(ctx, "The clock's address, or Enter for Lenovo's own system: ")
            if not typed:
                ctx.state.update(start="stock", ip=None, serial=None)
                return
            if typed == "refused":
                where = ctx.state.pop("refused")
                ctx.ui.say(REFUSED.format(where, where))
                ctx.ui.physical(android.ALLOW)
                if choose(ctx.ui, "Type erase to go on that way, or press Enter to try again: ", "erase"):
                    ctx.state.update(start="stock", ip=None, serial=None, converted=True)
                    return
                continue
            if ctx.state.get("ip"):
                break
            ctx.ui.say("Type the address, or press Enter.")
        start = android.MODELS[ctx.state["model"]]
        # What the questions need to know. Asking them talks to nothing, so it cannot fail halfway.
        now = {"kiosk": False, "tablet": False, "ssid": ""}
        if start == "lineage":
            now = {"kiosk": bool(android.kiosk(ctx)[0]), "ssid": android.wifi(ctx)[0],
                   "tablet": android.getprop(ctx, "persist.echo.ks_install") == "0"}
        ctx.state.update(now=now, had=android.getprop(ctx, "ro.echo.release"), start=start,
                         slot=android.getprop(ctx, "ro.boot.slot_suffix"))
        ctx.ui.keep("Found the clock. It runs " + (f"LineageOS {ctx.state['had']}." if start == "lineage" else
                                                   "the first project's firmware, with Kiosk Satellite."))


LINEAGE = ("This clock already runs LineageOS.\n"
           "Press Enter to keep it as it is and only go through the settings.\n"
           "Type **update** to install the newest version. Your apps and settings stay.\n"
           "Type **reinstall** to erase everything and install it again.")


def ask_all(ctx, args) -> dict:
    """Every question, before anything is downloaded or changed."""
    ui, start = ctx.ui, ctx.state["start"]
    ui.title("A few questions first")
    if args.zip:
        check_zip(ctx, args.zip)
    answers: dict = {"install": True, "erase": True}
    tablet = args.no_kiosk
    if start == "lineage":
        now = ctx.state["now"]
        if tablet and now["kiosk"]:
            ui.say("Kiosk Satellite is on this clock. Android only lets go of it when everything is erased.")
            if not choose(ui, "Type reinstall to erase everything and make it a tablet, or press Enter to stop: ", "reinstall"):
                raise Stop("Stopped. Nothing was changed.")
        else:
            ui.say(LINEAGE)
            typed = ui.ask("Press Enter, or type update or reinstall: ").strip().lower()
            answers["install"], answers["erase"] = typed in ("update", "reinstall"), typed == "reinstall"
        if not tablet and not args.kiosk and not now["kiosk"]:
            # A tablet already: it stays one unless --kiosk says otherwise.
            tablet = now["tablet"]
    else:
        ui.say("This is for the **Lenovo Smart Clock** with **CD-24501F** on its label. The Smart Clock Essential and the Smart "
               "Clock 2 are other devices, and this would damage them.")
        ui.alert("Installing LineageOS erases everything on the clock.")
        if not choose(ui, "Type install if the label says CD-24501F, or press Enter to stop: ", "install"):
            raise Stop("Stopped. Nothing was changed.")
    answers["tablet"] = tablet
    if start == "stock" and not ctx.state.get("converted"):
        ask_copy(ctx, answers)
    if answers["erase"]:
        ui.say("Wi-Fi for the clock. It has no USB connection once it runs, so the tool reaches it over your Wi-Fi: use the "
               "network this computer is on. Press Enter to choose the network on the clock's screen instead.")
    else:
        ui.say(f"The clock is on {ctx.state['now']['ssid'] or 'Wi-Fi'}. Press Enter to keep it there.")
    ssid = ui.ask("Wi-Fi name: ").strip()
    if ssid:
        answers["ssid"] = ssid
        ctx.state["password"] = android.ask_password(ctx, ssid)
    static = staticip.ask(ui)
    if static:
        answers["address"] = {**vars(static), "dns": list(static.dns)}
    answers["zone"] = android.computer_zone()
    ui.say("LineageOS comes without an app store. F-Droid is one with free and open apps, and no account.")
    answers["fdroid"] = choose(ui, "Type yes to install F-Droid, or press Enter for none: ", "yes")
    if not tablet:
        ui.say("The **Lenovo Clock Touch** plugin lets Kiosk Satellite use taps on the clock's case, shakes and turns. It is from "
               "this project, and runs inside Kiosk Satellite with all its rights.")
        answers["plugin"] = not choose(ui, "Press Enter to install it or bring it up to date, or type skip: ", "skip")
    if args.wakeword:
        answers["wakeword"] = str(Path(args.wakeword).resolve())
    if answers["install"] and start != "stock":
        # Android gives no sign of the cable: the clock's USB port is for accessories then.
        ui.ask(CONNECT + "Leave its power plugged in. Then press Enter: ")
    ctx.state["answers"] = answers
    return answers


def needs_sudo() -> bool:
    """macOS's own driver takes the clock in BROM mode, and only root can take it back."""
    return sys.platform == "darwin" and os.geteuid() != 0


SUDO = "On a Mac, that needs administrator rights: start the tool with sudo in front, as in: sudo ./lenlin-clock/lenlin-clock {}"


def ask_copy(ctx, answers) -> None:
    ui = ctx.ui
    ui.say("The tool can copy the whole clock to this computer first. That copy is the only way back to Lenovo's system, with "
           "lenlin-clock restore. It takes about 40 minutes and 10 GB while it works, and one more round of holding a button.")
    if needs_sudo():
        ui.say(SUDO.format("setup"))
        if not choose(ui, "Type skip to go on without a copy, or press Enter to stop: ", "skip"):
            raise Stop("Stopped. Nothing was changed.")
        answers["copy"] = False
        return
    answers["copy"] = not choose(ui, "Press Enter to make the copy, or type skip: ", "skip")


def check_zip(ctx, path) -> None:
    if not Path(path).is_file():
        raise Stop(f"There is no file {path}. Nothing was changed.")
    about = release.about(Path(path))
    if Path(f"{path}.sig").is_file():
        return
    ctx.ui.alert(f"LineageOS {about['release']} in this file has no signature next to it, so the tool cannot tell who made it.")
    if not choose(ctx.ui, "Type unsigned if you made it yourself, or press Enter to stop: ", "unsigned"):
        raise Stop("Stopped. Nothing was changed.")


class DownloadStep(Step):
    name = "download"
    title = "Download LineageOS and check it"

    def run(self, ctx) -> None:
        """Everything from the internet, so an outage later cannot stop a run halfway. Cheap when it is there."""
        ctx.state["images"] = release.get(ctx)
        manifest = ctx.state.get("manifest") or load_manifest()
        names = ["fbmulti.py", platform_entry("uv", manifest, platform_arch())]
        if ctx.answer("erase"):
            names += ["cube-avb-unlock", "at_auth_unlock.py"]
        if ctx.answer("fdroid"):
            names.append("fdroid")
        for name in names:
            fetch(name, ctx)
        if ctx.answer("copy"):
            mtk.prepare(ctx)


class CopyStep(Step):
    name = "copy"
    title = "Copy the clock to this computer"
    usb = True

    def run(self, ctx) -> None:
        if not backup.verify_backup(ctx.paths.backup):
            ctx.ui.keep(f"There is a complete copy already, in {ctx.paths.backup}.")
            return
        require_free_space(ctx.paths.root, COPY_FREE_BYTES)
        ctx.ui.say(CONNECT)
        try:
            backup.backup(ctx, ctx.paths.backup)
        except (UsbDkMissing, mtk.ReconnectStalled) as e:
            raise Stop(str(e)) from e
        except (backup.BackupMismatch, mtk.MtkFailed) as e:
            ctx.ui.say(str(e))
            if choose(ctx.ui, "Press Enter to try again, or type skip to go on without a copy: ", "skip"):
                return
            raise Trouble("The copy was not finished.", again=True) from e


class CheckStep(Step):
    name = "check"
    title = "Final check"

    def run(self, ctx) -> None:
        android.ready(ctx)
        good = android._until(ctx, 60, lambda: android.shell(
            ctx, "bootctl is-slot-marked-successful $(bootctl get-current-slot); echo rc=$?", check=False).endswith("rc=0"))
        address = android.wifi(ctx)[1] or ctx.state["ip"]
        tablet = ctx.answer("tablet")
        lines = [f"The clock's address: {address}."]
        if not good:
            lines.append("The clock has not marked this start as good yet. Leave it on for a few minutes.")
        if not tablet:
            lines.append(f"Kiosk Satellite's settings, from any browser at home: {page(address)}."
                         + (" Import your exported settings there too." if ctx.answer("erase") else ""))
            lines.append(SCALE_TIP)
            if ctx.state.get("mic_tip"):
                lines.append(MIC_TIP)
        else:
            lines.append("A factory reset brings Kiosk Satellite back. To leave it out again: lenlin-clock setup --no-kiosk")
        lines += ["New versions of LineageOS show up " + ("in Settings > System > Updater" if tablet else "in Kiosk Satellite's About page and in "
                  "Home Assistant") + ". Your apps and settings stay.",
                  "The guide: " + doc("GUIDE.md")]

        def closing():
            ctx.ui.ok("All done. " + ("The clock is an Android tablet." if tablet else "The clock is ready for Home Assistant."))
            ctx.ui.section("Good to know", lines)
        ctx.after.append(closing)


def steps(start: str, answers: dict) -> list:
    """The steps after the clock is found and the questions are answered."""
    install, erase, tablet = answers.get("install"), answers.get("erase"), answers.get("tablet")
    plan: list = []
    if install:
        plan.append(DownloadStep())
        if answers.get("copy"):
            plan.append(CopyStep())
        if erase and start != "stock":
            plan.append(SaveSettingsStep())
        if start == "stock":
            plan.append(flash.UnlockStep())
        plan += [flash.InstallStep(), flash.FirstStartStep()]
    if tablet:
        plan.append(android.TabletStep())
    plan.append(android.NetworkStep())
    if not tablet:
        # Before any app: Android only makes Kiosk Satellite the owner of a clock without accounts.
        plan.append(android.KioskStep())
        if install and erase:
            plan.append(MicStep())
        if answers.get("plugin"):
            plan.append(PluginStep())
        if answers.get("wakeword"):
            plan.append(wakeword.WakeWordStep())
    if answers.get("fdroid"):
        plan.append(android.AppStoreStep())
    plan.append(CheckStep())
    return plan


class RestoreStep(Step):
    name = "restore"
    title = "Put the copy back"
    usb = True
    box = POWER_CYCLE

    def run(self, ctx) -> None:
        try:
            backup.restore(ctx, Path(ctx.state["copy"]), ctx.paths.root / "restore")
        except (UsbDkMissing, mtk.ReconnectStalled, mtk.MtkFailed, backup.BackupMismatch) as e:
            raise Stop(str(e)) from e
