"""No hardware, no network: downloads are files made here."""
from types import SimpleNamespace

import pytest

from lenlin import android, backup, cli, edl, modes, plan, release, restore, unlock, uvrun
from tests.display import context

RELEASE = "2026.12.1"


@pytest.fixture
def online(tmp_path, monkeypatch):
    """Every download as a small file. `online.down` cuts the internet for that many tries."""
    root = tmp_path / "downloads"
    state = SimpleNamespace(down=0, root=root)

    def fetch(name, ctx):
        if state.down:
            state.down -= 1
            import requests
            raise requests.ConnectionError("no route")
        folder = root / name
        (folder / "edl-1").mkdir(parents=True, exist_ok=True)
        for f in ("edl-1/edl.py", "edl-1/requirements.txt", "uv", "uv.exe", edl.LOADER):
            (folder / f).touch()
        return folder

    def images(ctx):
        fetch("rom", ctx)
        ctx.state["release"] = {"tag": f"amber-{RELEASE}", "zip_url": "x", "sig_url": "x", "size": 1}
        found = {}
        for name in release.IMAGES:
            found[name] = root / f"{name}.img"
            found[name].write_text(f"{RELEASE} {name}")
        return found
    for module in (android, edl, plan, restore, unlock, uvrun):
        monkeypatch.setattr(module, "fetch", fetch)
    monkeypatch.setattr(plan, "require_free_space", lambda path: None)     # not this computer's disk
    monkeypatch.setattr(edl, "check_libusb", lambda: None)
    # Pretend partitions are empty files here: on Windows, a file of nothing still takes its full size.
    # tests/test_backup.py uses real sizes.
    monkeypatch.setattr(backup, "SECTOR", 0)
    monkeypatch.setattr(modes, "_may_open", lambda device: True)
    monkeypatch.setattr(release, "get", images)
    monkeypatch.setattr(plan, "Tools", SimpleNamespace(locate=lambda cache: context_tools()))
    monkeypatch.setattr(android, "computer_zone", lambda: "America/Toronto")
    return state


def context_tools():
    from pathlib import Path

    from lenlin.runner import Tools
    return Tools(adb=Path("adb"), fastboot=Path("fastboot"))


ANSWERS = {"Type install": "install", "Wi-Fi name": "HomeNet", "Password": "hunter22"}


@pytest.fixture
def setup(tmp_path, online):
    """Run `lenlin setup` on a display. Returns the context and the exit code."""
    def go(display, answers=None, fault=None, at=None, argv=(), folder="work", command="setup"):
        ctx = context(display, tmp_path / folder, {**ANSWERS, **(answers or {})}, fault, at)
        args = cli._parser().parse_args([command, *argv])
        ctx.code = cli.run(ctx, args)
        return ctx
    return go


