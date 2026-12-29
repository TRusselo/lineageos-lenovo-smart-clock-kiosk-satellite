"""Kiosk Satellite's settings. Its own web page exports them before the clock is erased, and imports them after."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time

import requests

from lenlin_clock.android import KIOSK, locate, ready, shell
from lenlin_clock.engine import Step

PORT = 2324
PREFS = f"/data/data/{KIOSK}/shared_prefs/FlutterSharedPreferences.xml"
SECRET = re.compile(r'name="flutter\.ks\.secret\.remote_auth">([^<]+)<')
# The clock's microphone chip runs at 0 dB. With +24 dB, Kiosk Satellite hears normal speech across a room.
MIC_GAIN_DB = 24
MIC_SECONDS = 90
MIC_TIP = f"If the clock hears you badly: Kiosk Satellite's settings, voice, microphone gain +{MIC_GAIN_DB} dB."
SCALE_TIP = ("For Kiosk Satellite to display best, and for Music Assistant to be usable, change the UI scale: "
             "**Kiosk Satellite > Settings > Device > Scale UI > 80**.")

PLUGIN = "https://github.com/TRusselo/lenovo-clock-touch"
PLUGIN_ID = "lenovo-clock-touch"
PLUGIN_FROM = (0, 6, 2)     # the first that knows how this system turns the motion sensor
PLUGIN_LATER = f"You can add it later, in Kiosk Satellite's Settings > Plugin Manager: {PLUGIN}"


def page(address: str) -> str:
    return f"http://{address}:{PORT}"


class SaveSettingsStep(Step):
    name = "save"
    title = "Save Kiosk Satellite's settings"

    def run(self, ctx) -> None:
        locate(ctx)
        if KIOSK not in shell(ctx, f"pm path {KIOSK}", check=False):
            ctx.ui.say("Kiosk Satellite is not on this clock, so there is nothing to save.")
            return
        ctx.ui.alert("The next steps erase everything on the clock.")
        ctx.ui.say(f"To keep Kiosk Satellite's settings, open {page(ctx.state['ip'])} in a browser on this computer and export them there. You "
                   "import the file on the same page at the end.")
        ctx.ui.ask("Press Enter when you have the file, or to go on without it: ")


def token(secret: str, now: float) -> str:
    """What Kiosk Satellite's web page gives after a sign-in, for 10 minutes."""
    text = base64.urlsafe_b64encode(json.dumps({"exp": int(now * 1000) + 600_000}).encode()).decode()
    return f"{text}.{base64.urlsafe_b64encode(hmac.new(secret.encode(), text.encode(), hashlib.sha256).digest()).decode()}"


def signed_in(ctx) -> dict:
    # The file also has tokens in it: only read, and never logged.
    found = SECRET.search(shell(ctx, f"cat {PREFS}", check=False, log_output=False))
    if not found:
        raise ValueError("Kiosk Satellite has no sign-in yet")
    return {"Authorization": "Bearer " + token(found.group(1), time.time())}


class MicStep(Step):
    """Only for a Kiosk Satellite that was just installed, so it never changes a setting someone made."""
    name = "microphone"
    title = "Set the microphone's level"

    def run(self, ctx) -> None:
        ready(ctx)
        end = ctx.clock() + MIC_SECONDS
        with ctx.ui.busy("Setting the microphone's level"):
            while True:
                if self._set(ctx):
                    ctx.ui.keep(f"Kiosk Satellite's microphone gain is +{MIC_GAIN_DB} dB.")
                    return
                if ctx.clock() >= end:
                    break
                ctx.sleep(5)
        ctx.state["mic_tip"] = True         # the last page says how to do it

    def _set(self, ctx) -> bool:
        try:
            r = requests.patch(f"{page(ctx.state['ip'])}/api/settings", json={"audio.mic_gain_db": MIC_GAIN_DB}, timeout=20,
                               headers=signed_in(ctx))
            return r.status_code == 200 and not r.json().get("rejected")
        except (requests.RequestException, ValueError):
            return False


class NotDone(Exception):
    """Kiosk Satellite did not do what the tool asked."""


def command(ctx, name: str, **values) -> dict:
    try:
        r = requests.post(f"{page(ctx.state['ip'])}/api/commands/{name}", json=values, timeout=60, headers=signed_in(ctx))
        answer = r.json()
    except (requests.RequestException, ValueError) as e:
        raise NotDone(f"{name}: {type(e).__name__}") from e
    if r.status_code != 200 or not answer.get("ok"):
        raise NotDone(f"{name}: {answer.get('error', r.status_code)}")
    return answer


def number(version: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3])


class PluginStep(Step):
    """From its repository, so Kiosk Satellite says when there is a new version. The clock works without it."""
    name = "plugin"
    title = "Install the Lenovo Clock Touch plugin"

    def run(self, ctx) -> None:
        ready(ctx)
        try:
            with ctx.ui.busy("Installing the Lenovo Clock Touch plugin"):
                version = self._install(ctx)
        except NotDone as e:
            ctx.state["log"].info("plugin: %s", e) if ctx.state.get("log") else None
            ctx.ui.keep(f"The Lenovo Clock Touch plugin was not installed. {PLUGIN_LATER}")
            return
        if version:
            ctx.ui.keep(f"Lenovo Clock Touch {version} is installed. Kiosk Satellite says when there is a new version.")
        else:
            ctx.ui.keep(f"The Lenovo Clock Touch plugin has no version for LineageOS yet. {PLUGIN_LATER}")

    def _install(self, ctx) -> str | None:
        end = ctx.clock() + MIC_SECONDS
        fresh, has = ctx.answer("erase"), None
        while True:
            try:
                if not fresh:
                    plugins = command(ctx, "getPluginState")["data"]["plugins"]
                    has = next((p["version"] for p in plugins if p["id"] == PLUGIN_ID), None)
                seen = command(ctx, "previewPluginRepository", url=PLUGIN)["data"]
                break
            except NotDone:
                if ctx.clock() >= end:      # Kiosk Satellite may still be starting
                    raise
                ctx.sleep(5)
        about = seen["manifest"]
        if about["id"] != PLUGIN_ID or not seen.get("compatible"):
            raise NotDone(f"{about['id']}: {seen.get('compatibilityError')}")
        if number(about["version"]) < PLUGIN_FROM:
            return None
        if has and number(has) >= number(about["version"]):
            return has
        command(ctx, "installPluginRepository", previewId=seen["previewId"], trusted=True)
        if not has:                         # one somebody turned off stays off
            command(ctx, "enablePlugin", id=PLUGIN_ID)
        if fresh:                           # on a clock somebody uses, plugins may be paused on purpose
            command(ctx, "setPluginsEnabled", enabled=True)
        return about["version"]
