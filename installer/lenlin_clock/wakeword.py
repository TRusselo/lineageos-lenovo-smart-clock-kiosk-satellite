"""Amazon's wake word engine for Kiosk Satellite, from files the person has. None come with this tool."""
from __future__ import annotations

import json
from pathlib import Path

from lenlin_clock.android import adb, ready, shell
from lenlin_clock.engine import Step, Trouble

FOLDER = "/data/pryon"


def check_folder(folder) -> list:
    """What is wrong with the folder. Empty when it looks usable."""
    folder = Path(folder)
    if not folder.is_dir():
        return [f"{folder} is not a folder"]
    problems = []
    if not (folder / "lib" / "libpryon.so").is_file():
        problems.append("lib/libpryon.so is missing (lib holds the engine's libraries)")
    models = folder / "models"
    if not models.is_dir() or not any((p / "pryon.manifest").is_file() for p in models.iterdir()):
        problems.append("models has no model folders (one folder for each, with a pryon.manifest in it)")
    if not (folder / "locales.txt").is_file():
        problems.append("locales.txt is missing (one line per locale: the locale, then its models)")
    return problems


def answer(ctx) -> dict:
    """What the clock's wake word service says it found."""
    lines = shell(ctx, "pryond status", check=False, timeout=30).splitlines()
    try:
        data = json.loads(lines[-1]) if lines else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


class WakeWordStep(Step):
    name = "wakeword"
    title = "Add your wake word files"

    def run(self, ctx) -> None:
        folder = Path(ctx.answer("wakeword"))
        problems = check_folder(folder)
        if problems:
            ctx.ui.keep("The wake word files were not added: " + "; ".join(problems) + ". Add them later with: lenlin-clock "
                        "wakeword FOLDER")
            return
        ready(ctx)
        with ctx.ui.busy("Copying your wake word files"):
            for part in ("lib", "models", "locales.txt"):
                adb(ctx, "push", folder / part, f"{FOLDER}/", timeout=600)
            shell(ctx, f"chmod -R a+rX {FOLDER}; setprop ctl.restart pryond")
            ctx.sleep(3)
        found = answer(ctx)
        if not found:
            raise Trouble("The clock's wake word service does not answer.", device=True)
        if not found.get("available"):
            missing = ", ".join(map(str, found.get("missing") or [])) or "no model it can use"
            ctx.ui.keep(f"The files are on the clock, but its wake word service cannot use them ({missing}).")
            return
        ctx.ui.keep("The wake words are ready. Restart the clock once, then choose Amazon as the wake word engine in "
                    "Kiosk Satellite's settings.")
