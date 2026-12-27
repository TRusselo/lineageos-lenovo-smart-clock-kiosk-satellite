"""lenlin-clock: put LineageOS on a Lenovo Smart Clock."""
from __future__ import annotations

import argparse
import shutil
import signal
import sys
import time
import zipfile
from pathlib import Path

from lenlin_clock import ISSUES_URL, __version__, android, backup, log, plan, wakeword
from lenlin_clock.downloads import load_manifest
from lenlin_clock.engine import Context, Paths, Stop, attempt, forget, load, run_steps, save
from lenlin_clock.runner import RealRunner, Tools
from lenlin_clock.ui import UI

FOLDER = "lenlin-clock-files"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="lenlin-clock", description=__doc__, epilog="Without a command, it starts setup.")
    p.add_argument("--version", action="version", version=f"lenlin-clock {__version__}")
    p.add_argument("--selfcheck", action="store_true", help="check that this program is complete, and stop")
    sub = p.add_subparsers(dest="command")

    def command(name, text):
        s = sub.add_parser(name, help=text, description=text)
        s.add_argument("--workdir", type=Path, help=f"folder for downloads and progress (default: {FOLDER} here)")
        return s
    s = command("setup", "install LineageOS and set the clock up")
    which = s.add_mutually_exclusive_group()
    which.add_argument("--no-kiosk", action="store_true", help="a plain Android tablet, without Kiosk Satellite")
    which.add_argument("--kiosk", action="store_true", help="bring Kiosk Satellite back to a tablet")
    s.add_argument("--wakeword", type=Path, metavar="FOLDER", help="your own wake word files")
    s.add_argument("--restart", action="store_true", help="forget an unfinished run")
    s.add_argument("--zip", type=Path, metavar="FILE", help="a downloaded release zip, with its .sig next to it")
    command("wifi", "change the clock's Wi-Fi, or give it a fixed address")
    w = command("wakeword", "add your own wake word files")
    w.add_argument("folder", type=Path)
    b = command("restore", "put the copy back that was made before the installation")
    b.add_argument("copy", type=Path, nargs="?", metavar="FOLDER", help="the copy: a folder, or the zip the first project made")
    command("status", "what the clock says about itself")
    return p


def _folder(args) -> Path:
    """Where a run left off, or here."""
    if getattr(args, "workdir", None):
        return args.workdir
    places = [Path.cwd() / FOLDER, Path(sys.argv[0]).resolve().parent / FOLDER, Path.home() / FOLDER]
    for place in places:
        if (place / "progress.json").is_file() or args.command == "restore" and (place / "clock-backup").is_dir():
            return place
    for place in places:
        try:
            place.mkdir(parents=True, exist_ok=True)
            (place / ".try").write_text("")
            (place / ".try").unlink()
            return place
        except OSError:
            continue
    return places[0]


def context(args) -> Context:
    paths = Paths(_folder(args))
    logger = log.setup(paths.logs / time.strftime("%Y%m%d-%H%M%S.log"))
    logger.info("lenlin-clock %s %s", __version__, args.command)
    ctx = Context(runner=RealRunner(logger), ui=UI(logger=logger), paths=paths, state={"log": logger})
    ctx.state["tools"] = Tools.locate(paths.cache)
    return ctx


def setup(ctx, args) -> int:
    if args.restart:
        forget(ctx)
    done = load(ctx)
    if args.zip:
        ctx.state["zip"] = str(args.zip)
    if done and ctx.state.get("start") and ctx.state.get("answers"):
        ctx.ui.say(f"This goes on where the last run stopped. To begin again instead: lenlin-clock setup --restart\nIt works in "
                   f"{ctx.paths.root}.")
    else:
        done = []
        ctx.ui.title("Welcome")
        ctx.ui.say("This puts LineageOS on a Lenovo Smart Clock. It takes about 20 minutes and tells you each "
                   f"time it needs you at the clock.\nIt works in {ctx.paths.root}.")
    if not attempt(plan.ToolsStep(), ctx) or not attempt(plan.FindStep(), ctx):
        return 1
    if not done:
        plan.ask_all(ctx, args)
        save(ctx, ["tools", "find"])
    return _run(ctx, plan.steps(ctx.state["start"], ctx.state["answers"]), done)


class _Done(plan.Step):
    def __init__(self, name, title):
        self.name, self.title = name, title


def _run(ctx, steps, done) -> int:
    first = [_Done("tools", plan.ToolsStep.title), _Done("find", plan.FindStep.title)]
    done = list(dict.fromkeys(["tools", "find", *done]))
    # A step that installs, or may install again, needs the checked images in a rerun.
    if "download" in done and any(s.name in ("install", "start") and s.name not in done for s in steps):
        done.remove("download")
    if not run_steps(first + steps, ctx, done):
        return 1
    forget(ctx)
    return 0


def _started(ctx, title: str) -> None:
    """For the commands that need a clock with LineageOS."""
    ctx.ui.title(title)
    if not attempt(plan.ToolsStep(), ctx):
        raise Stop("It could not get ready.")
    ctx.state["start"] = None
    if not attempt(plan.FindStep(), ctx):
        raise Stop("The clock was not found.")
    if ctx.state["start"] != "lineage":
        raise Stop("This needs a clock that runs LineageOS. Nothing was changed. To install it, run: lenlin-clock setup")
    android.ready(ctx)


def wifi(ctx, args) -> int:
    from lenlin_clock import staticip
    _started(ctx, "Change the clock's Wi-Fi")
    name, _ = android.wifi(ctx)
    ctx.ui.say(f"The clock is on {name}." if name else "The clock is not on Wi-Fi.")
    ssid = ctx.ui.ask("New Wi-Fi name, or press Enter to keep it: " if name else
                      "Wi-Fi name, or press Enter to leave it: ").strip()
    answers = {"ssid": ssid or None}
    if ssid:
        ctx.state["password"] = android.ask_password(ctx, ssid)
    static = staticip.ask(ctx.ui)
    if static:
        answers["address"] = {**vars(static), "dns": list(static.dns)}
    ctx.state["answers"] = answers
    return 0 if attempt(android.NetworkStep(), ctx) else 1


def restore(ctx, args) -> int:
    ctx.ui.title("Put Lenovo's system back")
    if plan.needs_sudo():
        raise Stop(plan.SUDO.format("restore"))
    copy = args.copy or ctx.paths.backup
    try:
        if copy.is_file():
            copy = backup.unpack(ctx, copy, ctx.paths.root / "unpacked")
        with ctx.ui.busy("Checking the copy"):
            wrong = backup.verify_backup(copy)
    except (backup.BackupMismatch, zipfile.BadZipFile) as e:
        raise Stop(str(e)) from e
    if wrong:
        raise Stop(f"The copy in {copy} cannot be put back: {'; '.join(wrong)}. Nothing was changed. If you have another one: "
                   "lenlin-clock restore FOLDER")
    ctx.ui.say("This takes about 20 minutes, and two rounds of holding a button. The clock stays unlocked, which Lenovo's "
               "system does not mind.\n" + plan.CONNECT)
    ctx.state["copy"], ctx.state["begins_again"] = copy, True
    # An unfinished setup means nothing after this, and setup must never go on from here.
    forget(ctx)
    ctx.paths.progress = ctx.paths.root / "restore.json"
    ok = run_steps([plan.ToolsStep(), plan.RestoreStep()], ctx)
    forget(ctx)
    if not ok:
        return 1
    shutil.rmtree(ctx.paths.root / "restore", ignore_errors=True)
    if copy.parent == ctx.paths.root / "unpacked":
        shutil.rmtree(copy, ignore_errors=True)
    ctx.ui.physical(plan.POWER_CYCLE)
    ctx.ui.ok("The copy is back on the clock.")
    return 0


def add_wakeword(ctx, args) -> int:
    problems = wakeword.check_folder(args.folder)
    if problems:
        raise Stop("That folder cannot be used: " + "; ".join(problems) + ".")
    _started(ctx, "Add your wake word files")
    ctx.state["answers"] = {"wakeword": str(args.folder.resolve())}
    return 0 if attempt(wakeword.WakeWordStep(), ctx) else 1


def status(ctx, args) -> int:
    _started(ctx, "The clock")
    ctx.ui.say(android.shell(ctx, "echo_service status", check=False))
    return 0


def selfcheck() -> int:
    """Everything a built program needs is in it."""
    from lenlin_clock import release
    release._public_key(release._pem())
    load_manifest()
    import requests  # noqa: F401
    import zstandard  # noqa: F401
    import usb.core  # noqa: F401
    print("lenlin-clock is complete")
    return 0


COMMANDS = {"setup": setup, "wifi": wifi, "wakeword": add_wakeword, "restore": restore,
            "status": status}


def _stop_adb(ctx) -> None:
    """adb leaves a server running, which on Windows keeps the folder from being deleted. Elsewhere it
    stays: other programs may use it."""
    if not sys.platform.startswith("win"):
        return
    try:
        if ctx.state["tools"].adb.is_file():
            ctx.runner.run([ctx.state["tools"].adb, "kill-server"], check=False, timeout=20)
    except Exception:
        pass


def run(ctx, args) -> int:
    """One command, with every way it can end put in words."""
    try:
        return COMMANDS[args.command](ctx, args)
    except Stop as e:
        ctx.ui.say(str(e))
        return 1
    except (KeyboardInterrupt, EOFError):
        ctx.ui.say(f"Stopped. The clock is not broken. To go on, run the same command again: lenlin-clock {args.command}")
        return 130
    except Exception as e:
        ctx.state["log"].error("not handled", exc_info=e) if ctx.state.get("log") else None
        from lenlin_clock import report
        try:
            where = f" and attach this file: {report.make(ctx)}"
        except Exception:
            where = ""
        ctx.ui.say("Something went wrong inside this tool. That is our mistake, not yours. The clock is not broken. Run "
                   f"the same command again to go on. If it stops here again, please report it at {ISSUES_URL}{where}")
        return 1
    finally:
        _stop_adb(ctx)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    clicked = not argv and getattr(sys, "frozen", False)
    args = _parser().parse_args(argv)
    if args.selfcheck:
        return selfcheck()
    if not args.command:
        args = _parser().parse_args(["setup"])
    try:
        ctx = context(args)
    except OSError as e:
        print(f"This tool needs a folder it can write to: {e.strerror}. Use --workdir FOLDER.", file=sys.stderr)
        return 1

    def pressed(*_):
        if ctx.ui.interrupted(time.monotonic()):
            raise KeyboardInterrupt
    signal.signal(signal.SIGINT, pressed)
    code = run(ctx, args)
    if clicked:
        try:
            input("\n  Press Enter to close this window. ")
        except (EOFError, KeyboardInterrupt):
            pass
    return code

