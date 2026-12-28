"""The misc image: the slots for the bootloader, and the note for the clock's first start."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from lenlin_clock import misc

SCRIPT = Path(__file__).resolve().parents[2] / "sources/device/lenovo/cube/init/cube-setup.sh"
KEY = "QAAAA" + "x" * 700 + " me@computer"


def test_slot_a_on_trial_with_slot_b_behind_it():
    image = misc.build(misc.note(key=KEY))
    assert len(image) == 1 << 20
    a, b = misc.decode_ab(image)
    assert (a.priority, a.tries, a.successful) == (15, 3, False)
    assert (b.priority, b.tries, b.successful) == (14, 0, True)
    assert misc.read_channel(image) == "none-channel"


def test_the_note_has_only_what_was_asked():
    assert misc.note() == b"LENLIN-CLOCK 1\nend\n"
    assert b"kiosk 0\n" in misc.note(kiosk=False) and b"kiosk" not in misc.note(kiosk=True)
    assert misc.note(ssid="Net").count(b"wifi") == 1
    assert b"hunter22" not in misc.note(ssid="Net", password="hunter22")


def test_a_note_that_does_not_fit_is_refused():
    with pytest.raises(ValueError):
        misc.build(misc.note(key="x" * 9000))


@pytest.mark.skipif(sys.platform.startswith("win"), reason="the clock's own shell script")
@pytest.mark.parametrize("ssid, password", [("HomeNet", "hunter22"), ("It's a \"Net\" $HOME ü", "p' w$(x)`y`\\n"),
                                            ("Open", ""), ("", "")])
def test_the_clock_reads_it(tmp_path, ssid, password):
    """Through the script that runs on the clock, with stand-ins for Android's commands."""
    asked = tmp_path / "asked"
    asked.touch()
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name in ("setprop", "am", "chown", "restorecon", "sleep"):
        (bin_ / name).write_text(f'#!/bin/sh\necho "{name} $*" >>"{asked}"\n')
    (bin_ / "echo_service").write_text(
        f'#!/bin/sh\ncase "$2" in\n  connect) printf "%s|" "$@" >>"{asked}" ;;\n  status) grep -q "connect|" "{asked}" && '
        'echo "connected to x, 1 MHz, -1 dBm, 192.0.2.7" ;;\nesac\n')
    for f in bin_.iterdir():
        f.chmod(0o755)
    image = tmp_path / "misc"
    whole = misc.build(misc.note(kiosk=False, key=KEY, ssid=ssid, password=password))
    image.write_bytes(whole)
    lines = SCRIPT.read_text().splitlines()
    for i, line in enumerate(lines):
        for name in ("misc", "note", "keys"):
            if line.startswith(f"{name}=/"):
                lines[i] = f"{name}={tmp_path / name}"
        if line.startswith("export PATH=/system/bin:"):
            lines[i] = f"export PATH='{bin_}:{os.environ['PATH']}'"
    script = tmp_path / "setup.sh"
    script.write_text("\n".join(lines) + "\n")
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}"}
    subprocess.run(["sh", script, "early"], env=env, check=True)
    assert (tmp_path / "keys").read_text() == KEY + "\n"
    assert "setprop persist.echo.ks_install 0" in asked.read_text()
    assert image.read_bytes() == misc.build(b"")          # the note is gone, the slots are untouched
    subprocess.run(["sh", script, "late"], env=env, check=True)
    told = asked.read_text()
    if ssid:
        assert f"wifi|connect|{ssid}|" + (f"{password}|" if password else "") in told
        assert "WIFI_SETTINGS" not in told
    else:
        assert "connect|" not in told and "WIFI_SETTINGS" in told
    assert not (tmp_path / "note").exists()
