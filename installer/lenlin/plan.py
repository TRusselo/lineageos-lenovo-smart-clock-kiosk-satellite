"""What a run does, in order, and everything it has to know before it begins."""
from __future__ import annotations

from pathlib import Path

from lenlin import ISSUES_URL, android, backup, doc, keep, release, repartition, staticip, wakeword
from lenlin.downloads import fetch, load_manifest, platform_entry, require_free_space
from lenlin.edl import Edl
from lenlin.engine import Step, Stop, Trouble
from lenlin.flash import FirstStartStep, InstallStep
from lenlin.identity import check_fastboot, confirm_label, prop, running
from lenlin.modes import EDL_PROMPT, PLUG_IN, Mode, wait_for_mode
from lenlin.runner import Tools, platform_arch, platform_id
from lenlin.settings import SaveSettingsStep, page
from lenlin.ui import choose
from lenlin.unlock import UnlockStep


class ToolsStep(Step):
    name = "tools"
    title = "Check this computer and get adb and fastboot"

    def run(self, ctx) -> None:
        ctx.paths.root.mkdir(parents=True, exist_ok=True)
        if not ctx.state.get("release"):
            require_free_space(ctx.paths.root)
        fetch(f"platform-tools-{platform_id()}", ctx)
        ctx.state["tools"] = Tools.locate(ctx.paths.cache)


class FindStep(Step):
    name = "find"
    title = "Find the display"

    def run(self, ctx) -> None:
        if ctx.state.get("start"):
            return              # a rerun: each step finds the display in the mode it needs
        while True:
            mode, serial = wait_for_mode((Mode.ADB, Mode.RECOVERY, Mode.FASTBOOT), ctx, prompt=PLUG_IN)
            if mode == Mode.FASTBOOT:
                self._in_fastboot(ctx, serial)
                return
            if mode == Mode.RECOVERY:
                if prop(ctx, serial, "ro.product.device") != "amber":
                    self._other(ctx, serial)
                    continue
                ctx.state.update(serial=serial, start="lineage", unreachable=True)
                ctx.ui.keep("Found the display, in its recovery.")
                return
            system = running(ctx, serial)
            if not system:
                ctx.sleep(3)            # one garbled answer does not make it another device
                system = running(ctx, serial)
            if system:
                ctx.state.update(serial=serial, start=system, had=prop(ctx, serial, "ro.echo.release"))
                ctx.ui.keep("Found the display. It runs " + (f"LineageOS {ctx.state['had']}." if system == "lineage"
                                                             else "our first firmware, with Kiosk Satellite."))
                return
            self._other(ctx, serial)

    def _other(self, ctx, serial) -> None:
        name = prop(ctx, serial, "ro.product.model") or serial
        ctx.ui.say(f"{name} is connected, and that is not a display this tool knows. Unplug it, then connect the display.")
        while any(s == serial for _, s in android.detect(ctx)):
            ctx.sleep(1)

    def _in_fastboot(self, ctx, serial) -> None:
        info = check_fastboot(ctx, serial)
        ctx.state["serial"] = serial
        if info.locked is not False:
            ctx.state["start"] = "stock"
            ctx.ui.keep("Found the display. It has Lenovo's own system.")
            return
        # Unlocked: our first firmware, LineageOS, or Lenovo's system put back. Starting it tells.
        ctx.ui.say("Found the display, in fastboot mode. It starts now, to see which system it has.")
        ctx.runner.run([ctx.state["tools"].fastboot, "-s", serial, "reboot"], timeout=30)
        with ctx.ui.busy("Waiting for the display to start (up to 3 minutes)"):
            started = android.wait_started(ctx, 180) == "started"
        system = running(ctx, ctx.state["serial"]) if started else ""
        if system:
            ctx.state.update(start=system, had=prop(ctx, ctx.state["serial"], "ro.echo.release"))
            ctx.ui.keep("The display has " + ("LineageOS." if system == "lineage" else "our first firmware."))
            return
        ctx.state.update(start="stock", unreachable=True)
        ctx.ui.keep("The display has Lenovo's own system, or one that does not start.")


REINSTALL = ("This display already runs LineageOS. Press Enter to keep it as it is and only go through the settings, or "
             "type reinstall to erase everything and install it again: ")


def ask_all(ctx, args) -> dict:
    """Every question, before anything is downloaded or changed."""
    ui, start = ctx.ui, ctx.state["start"]
    if start == "stock":
        confirm_label(ctx)
    answers = dict(ctx.state.get("answers") or {})
    ui.title("A few questions first")
    tablet = args.no_kiosk
    if start == "lineage":
        now_kiosk = not ctx.state.get("unreachable") and bool(android.kiosk(ctx)[0])
        if tablet and now_kiosk:
            ui.say("Kiosk Satellite is on this display. Android only lets go of it when everything is erased.")
            if not choose(ui, "Type reinstall to erase everything and make it a tablet, or press Enter to stop: ",
                          "reinstall"):
                raise Stop("Stopped. Nothing was changed.")
            answers["install"] = True
        else:
            answers["install"] = bool(ctx.state.get("unreachable")) or choose(ui, REINSTALL, "reinstall")
        if not tablet and not args.kiosk and not now_kiosk and not ctx.state.get("unreachable"):
            # A tablet already: it stays one unless --kiosk says otherwise.
            tablet = android.getprop(ctx, "persist.echo.ks_install") == "0"
    else:
        answers["install"] = True
        if 10 in (ctx.state.get("screen"), ctx.state.get("inches")):
            ui.alert("This is a 10-inch display. " + (
                "LineageOS runs on one, but nobody has used this tool yet to go there from Lenovo's own system."
                if start == "stock" else "So far, one owner has done this with one.")
                + " Please say how it went: " + ISSUES_URL)
    answers["tablet"] = tablet
    if answers["install"] and not (start == "lineage" and not ctx.state.get("unreachable")):
        ui.alert("Installing LineageOS erases everything on the display.")
        if not choose(ui, "Type install to go on, or press Enter to stop: ", "install"):
            raise Stop("Stopped. Nothing was changed.")
    if start == "stock" and not ctx.state.get("unreachable"):
        ui.say("The tool can copy Lenovo's system to this computer first. That copy is the only way back to it, with lenlin restore. It takes "
               "about 10 minutes and 3 GB, and one more round of holding buttons.")
        answers["copy"] = not choose(ui, "Press Enter to make the copy, or type skip: ", "skip")
    if answers["install"]:
        ui.say(repartition.EXPLAIN)
        answers["repartition"] = choose(ui, "Type repartition to do it, or press Enter to leave it as it is: ",
                                        "repartition")
    online = start == "lineage" and not answers["install"] and android.wifi(ctx)[1]
    if online:
        ui.say("The display is already on Wi-Fi.")
    ui.say("Wi-Fi for the display." + (" Press Enter to keep its network." if online else
                                       " Press Enter to choose the network on the display's screen later."))
    ask_rest(ctx, answers)
    if args.wakeword:
        answers["wakeword"] = str(Path(args.wakeword).resolve())
    ctx.state["answers"] = answers
    return answers


def ask_rest(ctx, answers: dict) -> None:
    """What an erased display needs again: its network, the time zone and an app store."""
    ui = ctx.ui
    ssid = ui.ask("Wi-Fi name: ").strip()
    if ssid:
        answers["ssid"] = ssid
        ctx.state["password"] = ui.ask_secret("Password (it is not shown, saved or logged): ")
    static = staticip.ask(ui)
    if static:
        answers["address"] = {**vars(static), "dns": list(static.dns)}
    answers["zone"] = android.computer_zone()
    ui.say("LineageOS comes without an app store. F-Droid is one with free and open apps, and no account.")
    answers["fdroid"] = choose(ui, "Type yes to install F-Droid, or press Enter for none: ", "yes")


class DownloadStep(Step):
    name = "download"
    title = "Download LineageOS and check it"

    def run(self, ctx) -> None:
        prepare(ctx)


def prepare(ctx) -> None:
    """Everything from the internet, so an outage later cannot stop a run halfway. Cheap when it is there."""
    ctx.state["images"] = release.get(ctx)
    manifest = ctx.state.get("manifest") or load_manifest()
    for name in ("avb-unlock", platform_entry("uv", manifest, platform_arch())):
        fetch(name, ctx)
    if ctx.answer("fdroid"):
        fetch("fdroid", ctx)
    if ctx.answer("copy") or ctx.answer("repartition"):
        with ctx.ui.busy("Getting the tools for EDL mode ready"):
            Edl(ctx).prepare()


class CopyStep(Step):
    name = "copy"
    title = "Copy Lenovo's system to this computer"
    box = EDL_PROMPT

    def run(self, ctx) -> None:
        edl = Edl(ctx)
        wait_for_mode(Mode.EDL, ctx, prompt=EDL_PROMPT)
        try:
            backup.backup(ctx, ctx.paths.backup, edl)
        except backup.BackupMismatch as e:
            raise Trouble(str(e), "Do that") from e


class CheckStep(Step):
    name = "check"
    title = "Final check"

    def run(self, ctx) -> None:
        android.ready(ctx)
        slot = android.getprop(ctx, "ro.boot.slot_suffix")
        good = android._until(ctx, 60, lambda: android.shell(
            ctx, f"bootctl is-slot-marked-successful {'_a_b'.index(slot) // 2}; echo rc=$?", check=False).endswith("rc=0"))
        name, address = android.wifi(ctx)
        if not address:
            raise Trouble("The display is not on Wi-Fi.", again=True)
        tablet = ctx.answer("tablet")
        lines = []
        if refused := ctx.state.get("table_refused"):
            lines.append(f"The partitions were not changed: {refused}. User storage stays at about 1 GB.")
        if not good:
            lines.append("The display has not marked this start as good yet. Leave it on for a few minutes.")
        if tablet:
            updater = android.shell(ctx, f"pm path {android.UPDATER}", check=False)
            lines += ["New versions of LineageOS show up in Settings > System > Updater." if updater else
                      "This version has no update app yet. To get the next one, run lenlin setup --no-kiosk again.",
                      "A factory reset brings Kiosk Satellite back. To leave it out again: lenlin setup --no-kiosk"]
        else:
            lines += [f"Kiosk Satellite's settings, from any browser at home: {page(address)}."
                      + ("" if ctx.answer("keep") and not ctx.state.get("fresh") else " Import your exported settings there too."),
                      "New versions of LineageOS show up in Home Assistant, as the display's Firmware update."]
        lines.append("The guide: " + doc("GUIDE.md"))

        def closing():
            ctx.ui.ok("All done. " + ("The display is an Android tablet." if tablet
                                      else "The display is ready for Home Assistant."))
            ctx.ui.section("Good to know", lines)
        ctx.after.append(closing)


def steps(start: str, answers: dict) -> list:
    """The steps after the display is found and the questions are answered."""
    install, more = answers.get("install"), answers.get("repartition")
    plan: list = []
    if more and not install:
        plan.append(repartition.ModelStep())        # an installation checks it before its first write
    if install or more:
        plan.append(DownloadStep())
    if install:
        if start == "stock":
            plan += [CopyStep()] if answers.get("copy") else []
            plan.append(UnlockStep())
        elif not answers.get("tablet"):
            plan.append(SaveSettingsStep())
        plan += [InstallStep(), FirstStartStep()]
    elif answers.get("keep"):
        plan.append(keep.KeepStep())
    elif more and not answers.get("tablet"):
        plan.append(SaveSettingsStep())
    if more:
        plan += [repartition.RepartitionStep(), InstallStep("reinstall", "Install LineageOS in the new space"),
                 FirstStartStep("restart", "Start LineageOS from the new space")]
        if answers.get("keep"):
            plan.append(keep.PutBackStep())
    if answers.get("tablet"):
        plan.append(android.TabletStep())
    plan.append(android.NetworkStep())
    if not answers.get("tablet"):
        # Before any app: Android only makes Kiosk Satellite the owner of a display without accounts.
        plan.append(android.KioskStep())
        if answers.get("wakeword"):
            plan.append(wakeword.WakeWordStep())
    if answers.get("fdroid"):
        plan.append(android.AppStoreStep())
    plan.append(CheckStep())
    return plan

