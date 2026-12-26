"""Give LineageOS the space of the display's other system. Optional.

The one step that could lose fastboot mode, for the second between two writes.
So the tables are on this computer first, and the way back does not need the
display's own software: EDL mode is in the chip.
"""
from __future__ import annotations

from pathlib import Path

from lenlin import table
from lenlin.android import adb, ready, shell, wait_quiet, wait_started
from lenlin.edl import Edl
from lenlin.engine import Step, Trouble, save
from lenlin.identity import check_fastboot, getvar, partition_size, value
from lenlin.modes import EDL_PROMPT, FASTBOOT_PROMPT, POWER_CYCLE, Mode, detect, wait_for_mode

DISK = "/dev/block/mmcblk0"
TMP = "/data/local/tmp/lenlin-table"
EXPLAIN = ("Optional: more space. Half of the display's storage is kept for a second system that LineageOS does not use. "
           "It can be given to your files (about 1 GB more) and to later, bigger updates. The other system is gone for "
           "good after that. If the power fails in the one second that matters, the tool guides you through a repair.")


def read(ctx) -> tuple:
    """Both copies of the table, from the disk and not from memory."""
    shell(ctx, "sync; echo 3 > /proc/sys/vm/drop_caches")
    disk = int(shell(ctx, "cat /sys/block/mmcblk0/size"))
    main = _sectors(ctx, 0, table.TABLE // table.SECTOR)
    at = table.spare_sector(main, disk)
    return main, _sectors(ctx, at, table.SPARE // table.SECTOR), at


def _sectors(ctx, first: int, count: int) -> bytes:
    shell(ctx, f"dd if={DISK} of={TMP} bs=512 skip={first} count={count} 2>/dev/null")
    copy = ctx.paths.table / "read"
    copy.parent.mkdir(parents=True, exist_ok=True)
    adb(ctx, "pull", TMP, copy)
    shell(ctx, f"rm {TMP}")
    data = copy.read_bytes()
    copy.unlink()
    return data


def _is_there(ctx, main: bytes, spare: bytes) -> bool:
    try:
        return read(ctx)[:2] == (main, spare)
    except table.Refused:
        return False


def put(ctx, file: Path, sector: int) -> None:
    adb(ctx, "push", file, TMP)
    shell(ctx, f"dd if={TMP} of={DISK} bs=512 seek={sector} conv=notrunc,fsync 2>/dev/null; rm {TMP}")


def files(ctx) -> dict:
    return {name: ctx.paths.table / f"{name}.bin" for name in ("old-main", "old-spare", "new-main", "new-spare")}


def written(ctx) -> None:
    ctx.state["table_written"] = "yes"
    save(ctx, ctx.state.get("done", []))


def repair(ctx) -> None:
    """Write the new table through EDL mode, which works without anything on the display."""
    f = files(ctx)
    sector = int((ctx.paths.table / "spare-sector").read_text())
    edl = Edl(ctx)
    ctx.ui.say("The display lost its partition table halfway. That is what the copy on this computer is for.")
    wait_for_mode(Mode.EDL, ctx, prompt=EDL_PROMPT)
    with ctx.ui.busy("Repairing the partition table"):
        edl.write_sectors(sector, f["new-spare"])
        edl.write_sectors(0, f["new-main"])
    written(ctx)
    ctx.ui.say("Repaired.")
    wait_for_mode(Mode.FASTBOOT, ctx, prompt=FASTBOOT_PROMPT)


class ModelStep(Step):
    """Only the bootloader can tell the models apart for sure: other displays run this LineageOS too, with
    the same partitions, and a 10" board was made with the 8" screen. So it is asked before anything is written."""
    name = "model"
    title = "Check the display's model"

    def done(self, ctx) -> bool:
        return bool(ctx.state.get("table_written"))     # an older version began: go on with its repair

    def run(self, ctx) -> None:
        from lenlin.flash import enter_fastboot, fastboot
        if not ctx.state.get("model_known"):
            serial = enter_fastboot(ctx)
            try:
                check_fastboot(ctx, serial)
                known = value(getvar(ctx, serial, "at-vboot-state"), "at-perm-attr-hash")
            finally:
                fastboot(ctx, serial, "reboot", timeout=60)
            if not known:
                raise Trouble("The display did not say which model it is. Nothing was changed.", again=True)
            ctx.state["model_known"] = True
        with ctx.ui.busy("Waiting for the display to start again"):
            how = wait_started(ctx, 240)
        if how != "started":
            raise Trouble("The display did not start again.", device=True)


class RepartitionStep(Step):
    name = "repartition"
    title = "Give LineageOS the other system's space"

    def done(self, ctx) -> bool:
        return ctx.state.get("table_written") == "yes"

    def skipped(self, ctx) -> bool:
        return bool(ctx.state.get("table_refused"))

    def run(self, ctx) -> None:
        begun = ctx.state.get("table_written") == "begun"
        if begun:
            how = self._look(ctx)
            if how != "again":
                written(ctx) if how else repair(ctx)
                return
        ready(ctx)
        slot = shell(ctx, "getprop ro.boot.slot_suffix").lstrip("_")
        try:
            if begun:
                self._undo(ctx)
            main, spare, sector = read(ctx)
            if table.is_done(main, spare):
                if not begun:
                    ctx.ui.say("This display already has the new partitions.")
                    ctx.state["table_skipped"] = True
                written(ctx)
                return
            new_main, new_spare = table.new_table(main, spare, slot)
        except table.Refused as e:
            ctx.ui.keep(f"**The partitions were not changed:** {e}. LineageOS works the same without this step.")
            ctx.state["table_skipped"], ctx.state["table_refused"] = True, str(e)
            return
        f = files(ctx)
        for name, data in zip(f, (main, spare, new_main, new_spare)):
            f[name].write_bytes(data)
        (ctx.paths.table / "spare-sector").write_text(str(sector))
        Edl(ctx).prepare()          # the way back is ready before it could be needed
        ctx.state["table_written"] = "begun"
        save(ctx, ctx.state.get("done", []))
        ctx.ui.alert("Keep the display's power and cable in now.")
        with ctx.ui.busy("Writing the new partition table"):
            # The second copy first: until the first one is written, the display starts as before.
            put(ctx, f["new-spare"], sector)
            put(ctx, f["new-main"], 0)
            good = _is_there(ctx, new_main, new_spare)
            if not good:
                put(ctx, f["old-main"], 0)
                put(ctx, f["old-spare"], sector)
        if not good:
            raise Trouble("The new partition table did not read back right, so the old one was put back.", again=True)
        written(ctx)
        adb(ctx, "reboot", "bootloader", check=False, timeout=30)
        with ctx.ui.busy("Restarting the display into fastboot mode"):
            back = wait_quiet(ctx, Mode.FASTBOOT, 60)
        if not back:
            repair(ctx)

    def _undo(self, ctx) -> None:
        """The last run ended between the two writes: the display still has its old first copy, and the
        second one is new or damaged. Put the old second copy back, to begin again from there."""
        f = files(ctx)
        main = _sectors(ctx, 0, table.TABLE // table.SECTOR)
        old = f["old-main"].read_bytes()
        if table.same(main, old):
            at = table.spare_sector(main, int(shell(ctx, "cat /sys/block/mmcblk0/size")))
            put(ctx, f["old-spare"], at)

    def _look(self, ctx) -> str:
        """After a run that ended in the middle of the writing: "written" when the new table is there,
        "again" when the display starts as before, "" when it shows nothing at all."""
        if not detect(ctx):
            ctx.ui.physical(POWER_CYCLE)
        with ctx.ui.busy("Looking whether the display still starts"):
            for _ in range(60):
                found = detect(ctx)
                mode, serial = found[0] if len(found) == 1 else (Mode.NONE, "")
                if mode == Mode.ADB:
                    return "again"
                if mode == Mode.FASTBOOT:
                    if partition_size(ctx, serial, f"system_{ctx.state['slot']}") == 768 << 20:
                        return "written"
                    ctx.runner.run([ctx.state["tools"].fastboot, "-s", serial, "reboot"], timeout=30)
                ctx.sleep(2)
        return ""
