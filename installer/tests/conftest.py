"""No hardware, no network: downloads are files made here."""
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from lenlin_clock import android, cli, flash, modes, mtk, plan, release, settings, uvrun
from lenlin_clock.runner import Tools
from tests.clock import KEY, context

RELEASE = "2026.12.8-r1"


@pytest.fixture
def online(tmp_path, monkeypatch):
    """Every download as a small file. `online.down` cuts the internet for that many tries."""
    root = tmp_path / "downloads"
    state = SimpleNamespace(down=0, root=root, gains=[], commands=[], plugin="0.6.2", refuse=(), has=[])

    def fetch(name, ctx):
        if state.down:
            state.down -= 1
            import requests
            raise requests.ConnectionError("no route")
        if name.endswith(".py"):
            root.mkdir(exist_ok=True)
            (root / name).touch()
            return root / name
        folder = root / name
        (folder / "mtkclient-1").mkdir(parents=True, exist_ok=True)
        for f in ("mtkclient-1/mtk.py", "uv", "uv.exe", "cube_unlock_credentials_v2.zip"):
            (folder / f).touch()
        return folder

    def images(ctx):
        fetch("rom", ctx)
        ctx.state["release"] = {"tag": f"cube-{RELEASE}", "zip_url": "x", "sig_url": "x", "size": 1}
        found = {}
        for name in release.IMAGES:
            found[name] = root / f"{name}.img"
            found[name].write_bytes(f"release {RELEASE} {name} ".encode().ljust(8192, b"."))
        return found

    def patch(url, json, headers, timeout):
        state.gains.append((url, json))
        return SimpleNamespace(status_code=200, json=lambda: {})

    def post(url, json, headers, timeout):
        """Kiosk Satellite's commands. `online.refuse` names the ones that fail."""
        name = url.rsplit("/", 1)[1]
        state.commands.append((name, json))
        if name in state.refuse:
            return SimpleNamespace(status_code=400, json=lambda: {"ok": False, "error": "no"})
        data = {"previewId": "seen", "compatible": True, "manifest": {"id": "lenovo-clock-touch", "version": state.plugin}}
        data = {"previewPluginRepository": data, "getPluginState": {"enabled": True, "plugins": state.has}}.get(name, [])
        return SimpleNamespace(status_code=200, json=lambda: {"ok": True, "data": data})
    for module in (android, flash, mtk, plan, uvrun):
        monkeypatch.setattr(module, "fetch", fetch)
    monkeypatch.setattr(plan, "require_free_space", lambda *a: None)     # not this computer's disk
    monkeypatch.setattr(plan, "needs_sudo", lambda: False)
    monkeypatch.setattr(mtk.windrivers, "is_windows", lambda platform=None: False)
    monkeypatch.setattr(modes, "_may_open", lambda bus, address: True)
    monkeypatch.setattr(release, "get", images)
    monkeypatch.setattr(plan, "Tools", SimpleNamespace(locate=lambda cache: Tools(adb=Path("adb"), fastboot=Path("fastboot"))))
    monkeypatch.setattr(android, "computer_zone", lambda: "America/Toronto")
    monkeypatch.setattr(flash, "host_key", lambda ctx: KEY)
    monkeypatch.setattr(settings.requests, "patch", patch)
    monkeypatch.setattr(settings.requests, "post", post)
    return state


ANSWERS = {"Type install if": "install", "Wi-Fi name": "HomeNet", "Password": "hunter22", "make the copy": "skip"}


@pytest.fixture
def setup(tmp_path, online):
    """Run a command of lenlin-clock on a clock. Returns the context, with the exit code."""
    def go(clock, answers=None, fault=None, at=None, argv=(), folder="work", command="setup"):
        mine = dict(ANSWERS)
        clock.known = clock.known or bool(clock.running)       # the person remembers what the clock ran
        if clock.known:
            mine["address, or Enter for Lenovo"] = "its address"
        ctx = context(clock, tmp_path / folder, {**(answers or {}), **{k: v for k, v in mine.items() if k not in (answers or {})}},
                      fault, at)
        ctx.state["log"] = logging.getLogger("test")
        ctx.code = cli.run(ctx, cli._parser().parse_args([command, *map(str, argv)]))
        return ctx
    return go
