"""Kiosk Satellite's settings. Its own web page exports them before the display is erased, and imports them after."""
from __future__ import annotations

import re

from lenlin.android import KIOSK, ready, shell
from lenlin.engine import Step

PORT = 2324


def page(address: str) -> str:
    return f"http://{address}:{PORT}"


class SaveSettingsStep(Step):
    name = "save"
    title = "Save Kiosk Satellite's settings"

    def run(self, ctx) -> None:
        if ctx.state.get("unreachable"):
            ctx.ui.say("The display does not start, so nothing on it can be saved.")
            return
        ready(ctx)
        if KIOSK not in shell(ctx, f"pm path {KIOSK}", check=False):
            ctx.ui.say("Kiosk Satellite is not on this display, so there is nothing to save.")
            return
        # Our first firmware has no command of its own that tells the address.
        found = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", shell(ctx, "ip -4 addr show wlan0", check=False))
        where = f"open {page(found.group(1))}" if found else "open Kiosk Satellite's web page"
        ctx.ui.alert("The next steps erase everything on the display.")
        ctx.ui.say(f"To keep Kiosk Satellite's settings, {where} in a browser on this computer and export them there. You "
                   "import the file on the same page at the end.")
        ctx.ui.ask("Press Enter when you have the file, or to go on without it: ")
