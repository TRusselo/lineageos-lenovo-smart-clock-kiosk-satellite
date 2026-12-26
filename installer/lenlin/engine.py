"""Steps in order, saved after each, and a way on from every failure.

A step that fails starts again, up to three times. In between, the screen says
what happened and the one thing to do. The third time a report is saved and the
run ends, with everything done so far kept.
"""
from __future__ import annotations

import errno
import json
import os
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import requests

from lenlin import ISSUES_URL, __version__, doc
from lenlin.downloads import DiskTooFull, DownloadFailed, HashMismatch
from lenlin.modes import POWER_CYCLE, ToolBroken, _usb_scan, wait_gone
from lenlin.runner import CommandFailed

TRIES = 3
# What a rerun needs. The Wi-Fi password is never here: it is asked again.
SAVED = ("serial", "start", "screen", "slot", "answers", "release", "written", "installed", "starts", "table_skipped", "table_refused", "table_written", "kept", "putback", "bad_starts", "fresh", "unlocked", "address")


@dataclass
class Paths:
    root: Path

    def __post_init__(self):
        self.root = Path(self.root)
        self.cache = self.root / "cache"
        self.logs = self.root / "logs"
        self.progress = self.root / "progress.json"
        self.backup = self.root / "lenovo-system"
        self.settings = self.root / "kiosk-satellite-settings"
        self.table = self.root / "partition-table"
        self.data = self.root / "your-data"


@dataclass
class Context:
    runner: Any
    ui: Any
    paths: Paths
    state: dict = field(default_factory=dict)
    sleep: Callable = time.sleep
    clock: Callable = time.monotonic
    usb_scan: Callable = _usb_scan
    prompted: str | None = None     # the box a failure already shows, so the next wait does not repeat it
    after: list = field(default_factory=list)

    def answer(self, name: str, default=None):
        return self.state.get("answers", {}).get(name, default)


class Step:
    name = "step"
    title = "Step"
    box = POWER_CYCLE       # what to do with the display when it stops answering in this step

    def done(self, ctx: Context) -> bool:
        """True when the display already has this step's result."""
        return False

    def skipped(self, ctx: Context) -> bool:
        """True when this step is left out, or left the display as it was."""
        return False

    def run(self, ctx: Context) -> None:
        raise NotImplementedError


class Trouble(Exception):
    """A failure in words. device: something to do with the display's cable or buttons.
    Otherwise Enter goes on, or nothing at all when it can try again by itself."""

    def __init__(self, what: str, action: str = "", *, device: bool = False, again: bool = False):
        super().__init__(what)
        self.what, self.action, self.device, self.again = what, action, device, again


class Stop(Exception):
    """The person chose to stop, or the display cannot be used. In words."""


def explain(error: BaseException) -> Trouble:
    """The one place that turns an error into words."""
    if isinstance(error, Trouble):
        return error
    if isinstance(error, (CommandFailed, subprocess.TimeoutExpired)):
        return Trouble("The display stopped answering. Usually the cable moved or the power blinked.", device=True)
    if isinstance(error, HashMismatch):
        return Trouble("A download was damaged on the way. It was thrown away and is fetched again.", again=True)
    if isinstance(error, (requests.RequestException, DownloadFailed)):
        return Trouble("This computer could not reach the internet, or the website is down.",
                       "Check this computer's internet connection")
    if isinstance(error, DiskTooFull) or (isinstance(error, OSError) and error.errno in (errno.ENOSPC, errno.EDQUOT)):
        return Trouble(str(error) if isinstance(error, DiskTooFull) else "This computer's disk is full.",
                       "Free at least 6 GB on this computer")
    if isinstance(error, ToolBroken):
        return Trouble("This computer did not let Google's adb or fastboot run. Usually an antivirus blocks it.",
                       "Allow it in the antivirus, or delete the folder named cache next to this tool")
    if isinstance(error, OSError):
        return Trouble("This computer did not let the tool read or write one of its files.",
                       "Close other programs that may use the tool's folder, also an antivirus that is checking it")
    return Trouble("Something went wrong inside this tool. That is our mistake, not yours.",
                   "Nothing to do on the display")


def load(ctx: Context) -> list:
    """What an earlier run saved. A damaged file counts as none."""
    try:
        data = json.loads(ctx.paths.progress.read_text(encoding="utf-8"))
        done, state = list(data["done"]), dict(data["state"])
    except (OSError, ValueError, KeyError, TypeError):
        return []
    for key in SAVED:
        if key in state:
            ctx.state.setdefault(key, state[key])
    return done


def save(ctx: Context, done: list) -> None:
    ctx.state["done"] = list(done)
    path = ctx.paths.progress
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".tmp")
    part.write_text(json.dumps({"version": __version__, "done": done,
                                "state": {k: ctx.state[k] for k in SAVED if k in ctx.state}}, indent=1),
                    encoding="utf-8")
    os.replace(part, path)


def forget(ctx: Context) -> None:
    ctx.paths.progress.unlink(missing_ok=True)


def attempt(step: Step, ctx: Context) -> bool:
    """One step, with its retries. False after the third failure."""
    from lenlin import report
    for number in range(1, TRIES + 1):
        try:
            if step.skipped(ctx):
                pass
            elif step.done(ctx):
                ctx.ui.say(f"Already done: {step.title}.")
            else:
                step.run(ctx)
            return True
        except Stop:
            raise
        except Exception as error:
            trouble = explain(error)
            logger = ctx.state.get("log")
            if logger:
                logger.info("step %s, try %d: %s", step.name, number, trouble.what, exc_info=error)
            if number < TRIES:
                _next(step, ctx, trouble)
                continue
            where = report.make(ctx)
            ctx.ui.failure(f"{trouble.what} This happened {TRIES} times in a row.",
                           "Leave the display as it is. Run the same command again whenever you like: it "
                           f"{'begins again' if ctx.state.get('begins_again') else 'goes on at this step'}. If it stops here again, please report it at {ISSUES_URL} and attach this file: {where}. "
                           "It has no password, network name, address or serial number in it.")
            return False
    return False


def _next(step: Step, ctx: Context, trouble: Trouble) -> None:
    if trouble.device:
        box = trouble.action or step.box
        ctx.ui.failure(trouble.what, box)
        wait_gone(ctx)
        ctx.prompted = box
    elif trouble.again:
        ctx.ui.say(trouble.what)
        ctx.sleep(3)
    else:
        ctx.ui.failure(trouble.what, f"{trouble.action}, then press Enter here.")
        ctx.ui.ask("Press Enter to go on: ")


def run_steps(steps: list, ctx: Context, done: list | None = None) -> bool:
    done = list(done or [])
    titles = [s.title for s in steps]

    def marks():
        """The numbers of the finished steps, and of those that were left out."""
        past = {i: s for i, s in enumerate(steps, 1) if s.name in done}
        left_out = {i for i, s in past.items() if s.skipped(ctx)}
        return set(past) - left_out, left_out

    for number, step in enumerate(steps, 1):
        if step.name in done:
            continue
        ctx.ui.screen(titles, number, *marks())
        if not attempt(step, ctx):
            return False
        done.append(step.name)
        save(ctx, done)
        if step.skipped(ctx):
            ctx.ui.say(f"Skipped: {step.title}.")
        else:
            ctx.ui.ok(step.title)
    ctx.ui.screen(titles, len(steps) + 1, *marks())
    for closing in ctx.after:
        closing()
    return True


__all__ = ["Context", "Paths", "Step", "Stop", "Trouble", "attempt", "doc", "explain", "forget", "load", "run_steps", "save"]
