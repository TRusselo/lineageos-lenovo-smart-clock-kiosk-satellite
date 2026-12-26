"""The owner's apps and settings, over a step that erases them.

User storage is not encrypted, so it is copied to this computer as one file and put back into the same
version of Android, or a newer one, on the same display. Nothing is erased before the copy is checked.
Android itself is stopped meanwhile, so that nothing changes under the copy. When it does not start with
the old data, the display gets a fresh start instead.
"""
from __future__ import annotations

import hashlib
import os
import re
import tarfile
from pathlib import Path

from lenlin import android, downloads
from lenlin.engine import Step, Stop, Trouble, save
from lenlin.flash import enter_fastboot, fastboot
from lenlin.modes import Mode, detect
from lenlin.release import version

LIST = "/data/local/tmp/lenlin-list"
# Left out: a second view of /data/data, what Android makes again by itself, and what is not a file.
FIND = (r"cd /data && find . \( -path ./user/0 -o -path ./dalvik-cache -o -path ./lost+found -o "
        rf"-path './local/tmp/lenlin*' -o -type s -o -type p \) -prune -o -print > {LIST} && wc -l < {LIST}")
CLEAR = r"cd /data && find . -mindepth 1 -depth ! -path './user/0*' ! -path './lost+found*' -delete >/dev/null 2>&1; true"
HOURS = 3 * 3600
FAILED = "Your apps and settings could not be put back"


def possible(ctx) -> bool:
    return android.getprop(ctx, "ro.crypto.state") != "encrypted"


def _numbers(name: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", name))


def _hash(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _whole(path: Path, count: int) -> bool:
    """Every file on the list is in the copy, to the last byte."""
    try:
        with tarfile.open(path, "r:") as t:
            found, end = 0, 0
            for entry in t:
                found, end = found + 1, entry.offset_data + (entry.size if entry.isreg() else 0)
        return found == count and path.stat().st_size >= end + 1024
    except (tarfile.TarError, EOFError):
        return False


class KeepStep(Step):
    name = "keep"
    title = "Copy your apps and settings to this computer"

    def run(self, ctx) -> None:
        android.ready(ctx)
        now = android.getprop(ctx, "ro.echo.release")
        if _numbers(now) > _numbers(version(ctx)):
            raise Stop(f"This display runs LineageOS {now}, which is newer than the published {version(ctx)}. Its apps and "
                       "settings may not work there. Nothing was changed.")
        size = int(android.shell(ctx, "du -sk /data", timeout=300).split()[0]) << 10
        folder = ctx.paths.data
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o700)
        downloads.require_free_space(folder, size + (1 << 30))
        copy, part = folder / "data.tar", folder / "data.part"
        ctx.ui.say("The display's screen goes dark while its data is copied. That is normal.")
        try:
            android.shell(ctx, "stop")
            with ctx.ui.busy(f"Copying about {max(size >> 20, 1)} MB from the display"):
                count = int(android.shell(ctx, FIND, timeout=300))
                android.adb(ctx, "shell", "-T", f"cd /data && tar -c --numeric-owner --no-recursion -T {LIST}",
                            timeout=HOURS, save=part)
        finally:
            android.shell(ctx, "start", check=False)
        if not _whole(part, count):
            raise Trouble("The copy of your data is not whole. Nothing was erased.", again=True)
        os.replace(part, copy)
        ctx.state["kept"] = {"count": count, "sha256": _hash(copy)}
        ctx.ui.keep("Your apps and settings are copied.")


class PutBackStep(Step):
    name = "putback"
    title = "Put your apps and settings back"

    def skipped(self, ctx) -> bool:
        return bool(ctx.state.get("table_skipped"))       # nothing was erased

    def run(self, ctx) -> None:
        copy, kept = ctx.paths.data / "data.tar", ctx.state.get("kept") or {}
        if not ctx.state.get("putback"):
            if not copy.exists() or _hash(copy) != kept.get("sha256"):
                self._failed(ctx, "the copy on this computer is damaged or gone")
                return
        else:
            # An earlier try ended in the middle: Android may not start with what is there.
            self._erase(ctx)
        if ctx.state.get("putback", 0) >= 2:
            self._failed(ctx, "Android did not start with them", erased=True)
            return
        android.ready(ctx)
        ctx.state["putback"] = ctx.state.get("putback", 0) + 1
        save(ctx, ctx.state.get("done", []))
        ctx.ui.say("The display's screen goes dark while its data is put back. That is normal.")
        android.shell(ctx, "stop")
        with ctx.ui.busy("Putting your apps and settings back"):
            android.shell(ctx, CLEAR, timeout=600)
            android.adb(ctx, "shell", "-T", "umask 0; cd /data && tar -x --numeric-owner", timeout=HOURS, feed=copy)
            android.shell(ctx, "restorecon -RDF /data; sync", check=False, timeout=600)
            android.adb(ctx, "reboot", timeout=30)
            for _ in range(30):         # it is still there for a moment
                if not detect(ctx):
                    break
                ctx.sleep(1)
        with ctx.ui.busy("Starting Android with them"):
            how = android.wait_started(ctx, 300)
        if how != "started":
            raise Trouble("Android did not start with your apps and settings.", device=not detect(ctx), again=True)
        android.ready(ctx)
        with ctx.ui.busy("Waiting for Wi-Fi"):
            android._until(ctx, 60, lambda: android.wifi(ctx)[1])
        ctx.ui.keep(f"Your apps and settings are back. The copy in {ctx.paths.data} has your passwords in it: delete that "
                    "folder once everything works.")

    def _erase(self, ctx) -> None:
        serial = enter_fastboot(ctx)
        with ctx.ui.busy("Erasing the half-written data"):
            fastboot(ctx, serial, "erase", "userdata")
        fastboot(ctx, serial, "reboot", timeout=60)
        with ctx.ui.busy("Starting LineageOS"):
            for _ in range(30):
                if not any(m == Mode.FASTBOOT for m, _ in detect(ctx)):
                    break
                ctx.sleep(1)
            how = android.wait_started(ctx, 300)
        if how != "started":
            raise Trouble("LineageOS did not start.", device=True)

    def _failed(self, ctx, why: str, erased=False) -> None:
        """A fresh start, which is what the display has now."""
        ctx.state["fresh"] = True
        ctx.state["answers"] = {**ctx.state["answers"], "zone": android.computer_zone()}
        ctx.ui.keep(f"**{FAILED}:** {why}. The display starts fresh instead."
                    + (f" The copy is still in {ctx.paths.data}." if erased else ""))
