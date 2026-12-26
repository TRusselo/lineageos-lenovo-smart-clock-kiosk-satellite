"""Everything written over fastboot, and the list of what may be."""
from __future__ import annotations

import re

from lenlin import android, unlock
from lenlin.engine import Step, Stop, Trouble, save
from lenlin.identity import check_fastboot, partition_size
from lenlin.modes import FASTBOOT_PROMPT, Mode, detect, same_display, wait_for_mode
from lenlin.release import version
from lenlin.ui import choose

# Image -> partition. The bootloader starts a system only when boot and vbmeta belong together, so
# they come last, one right after the other.
PARTITIONS = {"system": "system", "vendor": "vendor", "product": "oem", "boot": "boot", "vbmeta": "vbmeta"}
ALLOWED = [re.compile(p) for p in (
    r"getvar \S+", rf"flash ({'|'.join(PARTITIONS.values())})_[ab] .+", r"erase userdata", r"set_active [ab]",
    r"reboot", r"oem at-unlock-vboot default_credential",
    r"oem at-lock-vboot")]        # only lenlin/restore.py, with Lenovo's system on both slots


class ForbiddenCommand(Exception):
    pass


def assert_safe(args) -> None:
    """The bootloader, the partition table and the factory data are never written from here."""
    words = " ".join(map(str, args))
    if any("\n" in str(a) for a in args) or not any(p.fullmatch(words) for p in ALLOWED):
        raise ForbiddenCommand(f"refusing: fastboot {words}")


def fastboot(ctx, serial, *args, timeout=600):
    assert_safe(args)
    return ctx.runner.run([ctx.state["tools"].fastboot, "-s", serial, *args], timeout=timeout)


def enter_fastboot(ctx) -> str:
    """The display in fastboot. One that runs our system goes there by itself, without buttons."""
    for _ in range(3):
        now = detect(ctx)
        if len(now) == 1 and now[0][0] in (Mode.ADB, Mode.RECOVERY, Mode.FASTBOOT):
            mode, serial = now[0]
            known = ctx.state.get("serial")
            if known and not same_display(known, mode, serial):
                mode, serial = wait_for_mode(Mode.FASTBOOT, ctx, prompt=FASTBOOT_PROMPT)
        else:
            mode, serial = wait_for_mode((Mode.ADB, Mode.RECOVERY, Mode.FASTBOOT), ctx, prompt=FASTBOOT_PROMPT)
        ctx.prompted = None
        if mode == Mode.FASTBOOT:
            ctx.state.setdefault("serial", serial)
            return serial
        with ctx.ui.busy("Restarting the display into fastboot mode"):
            ctx.runner.run([ctx.state["tools"].adb, "-s", serial, "reboot", "bootloader"], check=False, timeout=30)
            if android.wait_quiet(ctx, Mode.FASTBOOT, 60):
                continue
    return wait_for_mode(Mode.FASTBOOT, ctx, prompt=FASTBOOT_PROMPT)[1]


def choose_slot(info, saved: str | None, fits: dict) -> str:
    """The slot that starts the display now: its bootloader is known to work. `fits` leaves out a slot
    that repartitioning made too small. A rerun keeps its first choice, also when the display has
    fallen back to the other slot meanwhile."""
    usable = [s for s in "ab" if fits[s]]
    if not usable:
        raise Stop("LineageOS does not fit this display's partitions, so nothing was changed. Someone may have changed "
                   "them. Please report it.")
    if saved in usable:
        return saved
    other = "b" if info.current == "a" else "a"
    order = [info.current, other] if info.successful[info.current] or not info.successful[other] else [other, info.current]
    return next(s for s in order if s in usable)


def fits(ctx, serial, images: dict) -> dict:
    found = {}
    for slot in "ab":
        sizes = {name: partition_size(ctx, serial, f"{part}_{slot}") for name, part in PARTITIONS.items()}
        found[slot] = all(size is None or images[name].stat().st_size <= size for name, size in sizes.items())
    return found


def install(ctx) -> None:
    images = ctx.state["images"]
    serial = enter_fastboot(ctx)
    info = check_fastboot(ctx, serial)
    if info.old_bootloader and not ctx.answer("forced"):
        force_or_stop(ctx)
    slot = choose_slot(info, ctx.state.get("slot"), fits(ctx, serial, images))
    if info.locked:
        unlock.unlock(ctx, serial)
    ctx.state["slot"] = slot
    want = {"release": version(ctx), "slot": slot}
    done = ctx.state.get("written") or {}
    if {k: done.get(k) for k in want} != want:
        done = {**want, "names": []}
    ctx.state["written"] = done
    ctx.ui.say(f"LineageOS {version(ctx)} goes to slot {slot.upper()}. Keep the cable and the power in. "
               "The display's screen stays off until all parts are installed. That is normal.")
    for number, (name, part) in enumerate(PARTITIONS.items(), 1):
        if name in done["names"]:
            continue
        with ctx.ui.busy(f"Installing part {number} of {len(PARTITIONS)}: {name}"):
            fastboot(ctx, serial, "flash", f"{part}_{slot}", images[name])
        done["names"].append(name)
        save(ctx, ctx.state.get("done", []))
    with ctx.ui.busy("Erasing the old data"):
        fastboot(ctx, serial, "erase", "userdata")
    fastboot(ctx, serial, "set_active", slot, timeout=60)
    fastboot(ctx, serial, "reboot", timeout=60)
    ctx.state["written"], ctx.state["installed"] = None, True


OLD = ("This display still has Lenovo's first bootloader, from 2018. Nobody has tried LineageOS on one yet. It may not "
       "start. The bootloader itself is never touched, so fastboot mode keeps working and the installation can be "
       "repeated.")


def force_or_stop(ctx) -> None:
    if not ctx.state.get("force"):
        raise Stop(OLD + " So this stops here, and no system was written. To try it anyway, run: lenlin setup --force")
    ctx.ui.alert(OLD)
    if not choose(ctx.ui, "Type force to go on, or press Enter to stop: ", "force"):
        raise Stop("Stopped. No system was written.")
    ctx.state.setdefault("answers", {})["forced"] = True


class InstallStep(Step):
    name = "install"
    title = "Install LineageOS"
    box = FASTBOOT_PROMPT

    def __init__(self, name=None, title=None):
        self.name, self.title = name or self.name, title or self.title

    def skipped(self, ctx) -> bool:
        # The second round, for a repartitioning that did not happen.
        return self.name in ("reinstall", "restart") and bool(ctx.state.get("table_skipped"))

    def run(self, ctx) -> None:
        install(ctx)


START_SECONDS = 240


class FirstStartStep(Step):
    name = "start"
    title = "Start LineageOS for the first time"

    def __init__(self, name=None, title=None):
        self.name, self.title = name or self.name, title or self.title

    def skipped(self, ctx) -> bool:
        # The second round, for a repartitioning that did not happen.
        return self.name in ("reinstall", "restart") and bool(ctx.state.get("table_skipped"))

    def run(self, ctx) -> None:
        for number in (1, 2):
            ctx.ui.say("The first start takes one to two minutes. The screen can stay dark for a moment.")
            problem = self._watch(ctx)
            if problem is None:
                return
            if number == 1:
                ctx.ui.say(f"{problem} That can happen once. LineageOS is installed again.")
                ctx.state["written"] = None
                install(ctx)
        self._other_slot(ctx, problem)

    def _watch(self, ctx) -> str | None:
        with ctx.ui.busy("Waiting for LineageOS to start"):
            how = android.wait_started(ctx, START_SECONDS)
        if how != "started":
            return {"fastboot": "The display went back to fastboot mode instead of starting.",
                    "recovery": "The display started its recovery instead of LineageOS."}.get(
                        how, "The display did not start in 4 minutes.")
        slot = android.getprop(ctx, "ro.boot.slot_suffix").lstrip("_")
        release = android.getprop(ctx, "ro.echo.release")
        if not release or slot != ctx.state["slot"]:
            return "The display started its other, older system by itself."
        if release != version(ctx):
            return f"The display runs LineageOS {release} instead of {version(ctx)}."
        ctx.ui.keep(f"LineageOS {release} runs, from slot {slot.upper()}.")
        return None

    def _other_slot(self, ctx, problem: str) -> None:
        slot = ctx.state["slot"]
        other = "b" if slot == "a" else "a"
        ctx.ui.say(f"{problem} It was installed twice, so doing it again will not help.")
        serial = enter_fastboot(ctx)
        info = check_fastboot(ctx, serial)
        if not ctx.state.get("table_written") and info.successful[other]:
            ctx.ui.say("The system in the display's other slot is untouched and has worked before.")
            if choose(ctx.ui, "Type old to start that one, or press Enter to try LineageOS again: ", "old"):
                fastboot(ctx, serial, "set_active", other, timeout=60)
                fastboot(ctx, serial, "reboot", timeout=60)
                raise Stop("The display starts its other system. Its data was erased, so it begins fresh. Please report "
                           "that LineageOS did not start.")
        ctx.state["written"] = None
        install(ctx)
        raise Trouble(problem, device=True)
