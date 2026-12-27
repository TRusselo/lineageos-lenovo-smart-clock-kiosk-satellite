"""A zip for a bug report, without anything private."""
from __future__ import annotations

import json
import platform
import re
import time
import zipfile
from pathlib import Path

from lenlin_clock import __version__
from lenlin_clock.log import redact

ADDRESS = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
MAC = re.compile(r"\b[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}\b")
SERIAL = re.compile(r"\bHUA[0-9A-Z]{4,}\b")
# A serial number where adb and fastboot write one, the chip's own numbers, and adb's keys.
NUMBERS = [re.compile(r"((?:adb|fastboot)\S*\s+-s\s+|at_auth_unlock\.py\s+-s\s+)(\S+)"), re.compile(r"(\badb-)(\S+?)(?=[\s.]|$)"),
           re.compile(r"()(^\S+)(?=\s+(?:fastboot|device|unauthorized|offline)\s*$)", re.M),
           re.compile(r"(\bdevice ')([^']+)"), re.compile(r"(\b(?:ME|SOC)_ID\s*:\s*)(\S+)"), re.compile(r"()(\bQAAAA.*)")]
NETWORK = re.compile(r"((?:ssid|wifi connect|connected to)\s*[=:]?\s*)(.+?)(?=, \d+ MHz|$)", re.I | re.M)


def clean(text: str, secrets=()) -> str:
    for secret in sorted(filter(None, secrets), key=len, reverse=True):
        text = text.replace(secret, "***")
    text = NETWORK.sub(r"\1***", redact(text))
    for pattern in NUMBERS:
        text = pattern.sub(r"\1***", text)
    for pattern in (ADDRESS, MAC, SERIAL):
        text = pattern.sub("***", text)
    return text.replace(str(Path.home()), "~")


def make(ctx) -> Path:
    answers = ctx.state.get("answers", {})
    secrets = [ctx.state.get("password"), ctx.state.get("serial"), answers.get("ssid"),
               (ctx.state.get("now") or {}).get("ssid"), Path.home().name]
    secrets += [answers["address"][k] for k in ("address", "gateway") if answers.get("address")]
    where = ctx.paths.root / time.strftime("report-%Y%m%d-%H%M%S.zip")
    where.parent.mkdir(parents=True, exist_ok=True)
    about = {"lenlin-clock": __version__, "system": platform.platform(), "python": platform.python_version(),
             "start": ctx.state.get("start"), "slot": ctx.state.get("slot"), "done": ctx.state.get("done"),
             "release": ctx.state.get("release")}
    with zipfile.ZipFile(where, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("about.json", clean(json.dumps(about, indent=1), secrets))
        for log in sorted(ctx.paths.logs.glob("*.log"))[-3:]:
            z.writestr(log.name, clean(log.read_text(encoding="utf-8", errors="replace"), secrets))
    return where
