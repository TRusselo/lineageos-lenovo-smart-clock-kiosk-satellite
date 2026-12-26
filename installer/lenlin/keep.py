"""The owner's apps and settings, over a step that erases them.

User storage is not encrypted, so it is copied to this computer as one file and put back into the same
version of Android, or a newer one, on the same display. Nothing is erased before the copy is checked.
Android itself is stopped meanwhile, so that nothing changes under the copy. When it does not start with
the old data, the display gets a fresh start instead.

It travels as text without line ends (base64): adb on Windows changes the line ends in what it carries.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import tarfile
import time
from pathlib import Path

from lenlin import android, downloads
from lenlin.engine import Step, Stop, Trouble, save
from lenlin.flash import enter_fastboot, fastboot
from lenlin.modes import Mode, detect
from lenlin.release import version
from lenlin.ui import choose

LIST = "/data/local/tmp/lenlin-list"
# Left out: a second view of /data/data, what Android makes again by itself, and what is not a file.
FIND = (r"cd /data && find . \( -path ./user/0 -o -path ./dalvik-cache -o -path ./lost+found -o "
        rf"-path './local/tmp/lenlin*' -o -type s -o -type p \) -prune -o -print > {LIST} && wc -l < {LIST}")
CLEAR = r"cd /data && find . -mindepth 1 -depth ! -path './user/0*' ! -path './lost+found*' -delete >/dev/null 2>&1; true"
OUT = f"set -o pipefail; cd /data && tar -c --numeric-owner --no-recursion -T {LIST} | base64 -w 0"
BACK = "set -o pipefail; umask 0; cd /data && base64 -d | tar -x --numeric-owner"
CHECK = "set -o pipefail; base64 -d | sha256sum"
CHUNK = 3 << 20         # each three bytes are four letters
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


def _to_text(path: Path, text: Path) -> None:
    with open(path, "rb") as f, open(text, "wb") as t:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            t.write(base64.b64encode(chunk))


def _from_text(text: Path, path: Path) -> bool:
    try:
        with open(text, "rb") as t, open(path, "wb") as f:
            for chunk in iter(lambda: t.read(CHUNK // 3 * 4), b""):
                f.write(base64.b64decode(chunk, validate=True))
        return True
    except ValueError:
        return False


def _files(path: Path) -> int:
    """How many files the copy has, or 0 when it ends too soon."""
    try:
        with tarfile.open(path, "r:") as t:
            found, end = 0, 0
            for entry in t:
                found, end = found + 1, entry.offset_data + (entry.size if entry.isreg() else 0)
        return found if path.stat().st_size >= end + 1024 else 0
    except (tarfile.TarError, EOFError):
        return 0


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
        downloads.require_free_space(folder, size * 7 // 3 + (1 << 30))      # the copy, and the text it travels as
        part, text = folder / "data.part", folder / "data.text"
        try:
            self._copy(ctx, size, part, text)
        finally:
            text.unlink(missing_ok=True)

    def _copy(self, ctx, size: int, part: Path, text: Path) -> None:
        ctx.ui.say("The display's screen goes dark while its data is copied. That is normal.")
        try:
            android.shell(ctx, "stop")
            with ctx.ui.busy(f"Copying about {max(size >> 20, 1)} MB from the display"):
                count = int(android.shell(ctx, FIND, timeout=300))
                android.adb(ctx, "shell", "-T", OUT, timeout=HOURS, save=text)
        finally:
            android.shell(ctx, "start", check=False)
        found = _files(part) if _from_text(text, part) else 0
        if found != count:
            raise Trouble(f"The copy of your data is not whole ({found} of {count} files). Nothing was erased.", again=True)
        mine = _hash(part)
        with ctx.ui.busy("Checking the copy, there and back"):
            android.ready(ctx)
            there = android.adb(ctx, "shell", "-T", CHECK, timeout=HOURS, feed=text).out.split()
        if there[:1] != [mine]:
            raise Trouble("The copy did not travel back to the display unchanged. Nothing was erased.", again=True)
        copy = _free_name(part.parent)
        os.replace(part, copy)
        ctx.state["kept"] = {"file": copy.name, "sha256": mine}
        ctx.ui.keep("Your apps and settings are copied.")


def _free_name(folder: Path) -> Path:
    """An older copy is never replaced: it may be the only one of someone's data."""
    name = time.strftime("data-%Y%m%d-%H%M%S")
    return next(f for n in range(1000) if not (f := folder / f"{name}{f'-{n}' if n else ''}.tar").exists())


class PutBackStep(Step):
    name = "putback"
    title = "Put your apps and settings back"

    def skipped(self, ctx) -> bool:
        return bool(ctx.state.get("table_skipped"))       # nothing was erased

    def done(self, ctx) -> bool:
        return ctx.state.get("putback") == "back"

    def run(self, ctx) -> None:
        # "begun": what is on the display may be half of it. "whole": all of it, but not seen running yet.
        if ctx.state.get("putback") != "whole":
            self._write(ctx)
        if ctx.state.get("putback") == "whole":
            self._see_it_start(ctx)

    def _write(self, ctx) -> None:
        kept = ctx.state.get("kept") or {}
        copy = ctx.paths.data / kept.get("file", "none")
        good = copy.exists() and _hash(copy) == kept.get("sha256")
        if ctx.state.get("putback") == "begun" and (not good or not self._starts(ctx)):
            self._erase(ctx)        # Android may not start with half of it
        if not good:
            self._failed(ctx, "the copy on this computer is damaged or gone")
            return
        text = ctx.paths.data / "data.text"
        try:
            _to_text(copy, text)
            android.ready(ctx)
            self._note(ctx, "begun")
            ctx.ui.say("The display's screen goes dark while its data is put back. That is normal.")
            android.shell(ctx, "stop")
            with ctx.ui.busy("Putting your apps and settings back"):
                android.shell(ctx, CLEAR, timeout=600)
                android.adb(ctx, "shell", "-T", BACK, timeout=HOURS, feed=text)
                android.shell(ctx, "restorecon -RDF /data; sync", check=False, timeout=600)
        finally:
            text.unlink(missing_ok=True)
        # From here on it is the owner's display again, also when this computer sees no more of it.
        self._note(ctx, "whole")
        android.adb(ctx, "reboot", check=False, timeout=30)
        for _ in range(30):         # it is still there for a moment
            if not detect(ctx):
                break
            ctx.sleep(1)

    def _see_it_start(self, ctx) -> None:
        if not self._starts(ctx):
            ctx.state["bad_starts"] = ctx.state.get("bad_starts", 0) + 1
            self._note(ctx, "whole")
            # Never without a word: it may run well, with only the cable out.
            if ctx.state["bad_starts"] < 3 or not choose(
                    ctx.ui, "Type fresh to erase it and start fresh, or press Enter to try again: ", "fresh"):
                raise Trouble("Android has not started with your apps and settings yet.", device=True)
            self._erase(ctx)
            self._failed(ctx, "Android did not start with them", erased=True)
            return
        self._note(ctx, "back")
        ctx.ui.keep(f"Your apps and settings are back. The copy in {ctx.paths.data} has your passwords in it: delete that "
                    "folder once everything works.")

    def _starts(self, ctx) -> bool:
        with ctx.ui.busy("Waiting for Android to start"):
            return android.wait_started(ctx, 300) == "started"

    def _note(self, ctx, what: str | None) -> None:
        ctx.state["putback"] = what
        save(ctx, ctx.state.get("done", []))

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
        ctx.state["fresh"], ctx.state["putback"] = True, None
        ctx.state["answers"] = {**ctx.state["answers"], "zone": android.computer_zone()}
        ctx.ui.keep(f"**{FAILED}:** {why}. The display starts fresh instead."
                    + (f" The copy is still in {ctx.paths.data}." if erased else ""))
