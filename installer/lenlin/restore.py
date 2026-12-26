"""Lenovo's own system back on the display, from the copy made before LineageOS was installed.

Only what this installer and the first project write is put back: the partition table and the two
systems. The bootloader, the keys and the factory data never change with an installation, so they are not touched here either.
The table is the display's own with the partitions moved back, never the saved one: the bootloader has
changed its slot flags since. The saved one says whether this is the same display.

Nothing here goes on from an earlier run. A new run looks at the table again and writes both systems
again, so the lock at the end never trusts what some older run did.
"""
from __future__ import annotations

import shutil
import struct
import zipfile
from pathlib import Path

from lenlin import backup, downloads, table, unlock
from lenlin.downloads import fetch
from lenlin.edl import Edl
from lenlin.engine import Step, Stop, Trouble
from lenlin.flash import PARTITIONS, fastboot
from lenlin.identity import check_fastboot, partition_size
from lenlin.modes import EDL_PROMPT, FASTBOOT_PROMPT, Mode, wait_for_mode

NAMES = [f"{part}_{slot}" for part in PARTITIONS.values() for slot in "ab"]     # boot and vbmeta last
SUMS = "SHA256SUMS"
# boot_a of the userdebug firmware that the first project installs. Locked, a display never starts it.
FIRST_FIRMWARE_BOOT = "dfc2591d85fc0cdda9a0522a101c6e45369de91c7eb3b55a3538a9af1714d7db"


def unpack(ctx, archive: Path) -> Path:
    """What is needed of a copy that the first project packed in one file."""
    out = ctx.paths.root / "lenovo-system-unpacked"
    wanted = [SUMS, f"partitions/{backup.GPT_FILE}", *(f"partitions/{n}.bin" for n in NAMES)]
    try:
        with zipfile.ZipFile(archive) as z:
            there = [z.getinfo(n) for n in wanted if n in z.namelist()]
            (out / "partitions").mkdir(parents=True, exist_ok=True)
            downloads.require_free_space(out, sum(i.file_size for i in there) + (1 << 30))
            with ctx.ui.busy(f"Unpacking {archive.name}"):
                for item in there:
                    with z.open(item) as src, open(out / item.filename, "wb") as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
    except zipfile.BadZipFile:
        raise Stop(f"{archive.name} is damaged. Nothing was changed.") from None
    return out


def problems(copy: Path) -> list[str]:
    """Why this copy cannot be put back: damaged, or not Lenovo's own system."""
    parts = copy / "partitions"
    if not (parts / backup.GPT_FILE).is_file() or not (copy / SUMS).is_file():
        return ["it is not complete"]
    listed = {}
    for line in (copy / SUMS).read_text(encoding="utf-8").splitlines():
        if len(words := line.split(None, 1)) == 2:
            listed[words[1].strip().lstrip("*")] = words[0]
    if backup._sha(parts / backup.GPT_FILE) != listed.get(backup.GPT_FILE):
        return [f"{Path(backup.GPT_FILE).stem} is damaged"]
    found, hashes = [], {}
    sizes = backup._expected(parts)
    for name in NAMES:
        file = parts / f"{name}.bin"
        if not file.is_file() or file.stat().st_size != sizes.get(name):
            found.append(f"{name} is missing or not whole")
            continue
        hashes[name] = backup._sha(file)
        if hashes[name] != listed.get(file.name):
            found.append(f"{name} is damaged")
    if found:
        return found
    for slot in "ab":
        with open(parts / f"vbmeta_{slot}.bin", "rb") as f:
            head = f.read(256)
        if head[:4] != b"AVB0" or struct.unpack_from(">I", head, 28)[0] == 0:
            found.append(f"the system in slot {slot.upper()} is not signed by Google")
        elif struct.unpack_from(">I", head, 120)[0] or hashes[f"boot_{slot}"] == FIRST_FIRMWARE_BOOT:
            found.append(f"the system in slot {slot.upper()} has verification off, so it is not Lenovo's own")
    return found


def active_slot(main: bytes) -> str:
    """The slot in use when the copy was made: that system is known to start."""
    for at in range(2 * table.SECTOR, len(main), 128):
        if main[at + 56:at + 128].decode("utf-16le", "replace").rstrip("\0") == "boot_b":
            return "b" if main[at + 54] & 4 else "a"
    return "a"


class ReadyStep(Step):
    name = "ready"
    title = "Get the tools ready"

    def run(self, ctx) -> None:
        fetch("avb-unlock", ctx)
        with ctx.ui.busy("Getting the tools for EDL mode ready"):
            Edl(ctx).prepare()


class TableStep(Step):
    name = "table"
    title = "Put the old partitions back"
    box = EDL_PROMPT

    def run(self, ctx) -> None:
        saved = (ctx.state["copy"] / "partitions" / backup.GPT_FILE).read_bytes()[:table.TABLE]
        edl, folder = Edl(ctx), ctx.paths.table
        folder.mkdir(parents=True, exist_ok=True)
        wait_for_mode(Mode.EDL, ctx, prompt=EDL_PROMPT)

        def read(first: int, size: int) -> bytes:
            file = folder / "read.bin"
            file.unlink(missing_ok=True)
            edl.read_sectors(first, size // table.SECTOR, file)
            data = file.read_bytes() if file.is_file() else b""
            file.unlink(missing_ok=True)
            return data
        with ctx.ui.busy("Reading the partition table"):
            main = read(0, table.TABLE)
            try:
                at = table.spare_sector(main, 1 << 40)
                spare = read(at, table.SPARE)
                table.read_table(main, spare)
            except table.Refused:
                main = spare = None
        if main is None:
            # Cut off while it was written. Both copies were on this computer before that.
            main, spare, at = self._kept(folder, saved)
        try:
            old_main, old_spare = table.old_table(main, spare)
        except table.Refused as e:
            raise Stop(f"Lenovo's system cannot be put back: {e}. Nothing was changed.") from None
        if not self._mine(old_main, saved):
            raise Stop("This copy is of another display. Each one only fits the display it came from. Nothing was changed.")
        ctx.state["own_copy"] = True
        # A second copy that was cut off is written again too: `main` is then from the kept files.
        if read(0, table.TABLE) == old_main and read(at, table.SPARE) == old_spare:
            ctx.ui.say("The partitions are Lenovo's already.")
            return
        for name, data in (("lenovo-main", old_main), ("lenovo-spare", old_spare)):
            (folder / f"{name}.bin").write_bytes(data)
        ctx.ui.alert("Keep the display's power and cable in now.")
        with ctx.ui.busy("Writing the old partition table"):
            edl.write_sectors(at, folder / "lenovo-spare.bin")
            edl.write_sectors(0, folder / "lenovo-main.bin")

    @staticmethod
    def _mine(main: bytes, saved: bytes) -> bool:
        disk = slice(table.SECTOR + 56, table.SECTOR + 72)      # its unique ID
        return main[disk] == saved[disk] and table.same(main, saved)

    def _kept(self, folder: Path, saved: bytes) -> tuple:
        for kind in ("lenovo-main", "lenovo-spare"), ("old-main", "old-spare"):
            files = [folder / f"{name}.bin" for name in kind]
            if all(f.is_file() for f in files):
                main, spare = (f.read_bytes() for f in files)
                try:
                    table.read_table(main, spare)
                    if self._mine(main, saved):
                        return main, spare, table.spare_sector(main, 1 << 40)
                except table.Refused:
                    pass
        raise Trouble("The display's partition table could not be read.", device=True)


def _fastboot_mode(ctx) -> str:
    """By the buttons only: whatever else is on USB, such as a phone, is never restarted from here."""
    ctx.state["serial"] = wait_for_mode(Mode.FASTBOOT, ctx, prompt=FASTBOOT_PROMPT)[1]
    return ctx.state["serial"]


class SystemStep(Step):
    name = "system"
    title = "Put Lenovo's system back"
    box = FASTBOOT_PROMPT

    def run(self, ctx) -> None:
        parts = ctx.state["copy"] / "partitions"
        serial = _fastboot_mode(ctx)
        info = check_fastboot(ctx, serial)
        old = dict(((name, (last - first + 1) * table.SECTOR) for name, first, last in
                    next(iter(table.LAYOUTS.values())).old))
        for name in NAMES:
            if partition_size(ctx, serial, name) != old[name]:
                raise Trouble("The display does not show its old partitions yet.", device=True)
        if info.locked:
            unlock.unlock(ctx, serial)
        ctx.ui.say("Keep the cable and the power in. The display's screen stays dark until the end. That is normal.")
        written = ctx.state.setdefault("lenovo", [])
        for number, name in enumerate(NAMES, 1):
            if name in written:
                continue
            with ctx.ui.busy(f"Writing part {number} of {len(NAMES)}: {name}"):
                fastboot(ctx, serial, "flash", name, parts / f"{name}.bin")
            written.append(name)
        with ctx.ui.busy("Erasing the old data"):
            fastboot(ctx, serial, "erase", "userdata")
        fastboot(ctx, serial, "set_active", active_slot((parts / backup.GPT_FILE).read_bytes()[:table.TABLE]), timeout=60)
        written.append("all")


class LockStep(Step):
    name = "lock"
    title = "Lock the display again and start it"
    box = FASTBOOT_PROMPT

    def run(self, ctx) -> None:
        """Lenovo's system never gets past its loading dots while verified boot is unlocked."""
        if ctx.state.get("lenovo") != [*NAMES, "all"]:
            raise Stop("Lenovo's system is not whole on the display, so it is not locked. Run the same command again.")
        serial = _fastboot_mode(ctx)
        if check_fastboot(ctx, serial).locked is not True:
            fastboot(ctx, serial, "oem", "at-lock-vboot", timeout=60)
            if check_fastboot(ctx, serial).locked is False:
                raise Trouble("The display is still unlocked.", again=True)
        fastboot(ctx, serial, "reboot", timeout=60)


STEPS = (ReadyStep, TableStep, SystemStep, LockStep)
