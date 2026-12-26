"""Telling the display from a phone on the same computer."""
import io
import re
from types import SimpleNamespace

import pytest

from lenlin import modes, ui as ui_module
from lenlin.modes import Mode, same_display


@pytest.mark.parametrize("known, mode, serial, same", [
    ("HUA00TEST", Mode.ADB, "HUA00TEST", True),
    ("HUA00TEST", Mode.FASTBOOT, "eb2b0000", True),     # its bootloader, when it refuses a system
    ("HUA00TEST", Mode.ADB, "eb2b0000", False),         # a phone with a short number
    ("HUA00TEST", Mode.FASTBOOT, "PHONE1", False),
    ("eb2b0000", Mode.ADB, "HUA00TEST", True),
    ("eb2b0000", Mode.FASTBOOT, "ab120000", False),
])
def test_which_device_counts(known, mode, serial, same):
    assert same_display(known, mode, serial) is same


class Terminal(io.StringIO):
    """Keeps what a person would see: a line can be rewritten or cleared before it ends."""
    encoding = "utf-8"

    def isatty(self):
        return True

    def seen(self) -> list:
        text = re.sub(r"\x1b\[[0-9;?]*m", "", self.getvalue())
        return [re.split(r"\r\x1b\[K|\r", line)[-1].strip() for line in text.split("\n")]


def waiting(monkeypatch, *timeline):
    """wait_for_mode for fastboot, with the display found as `timeline` says: (seconds, devices)."""
    monkeypatch.setattr(ui_module.UI, "_colour", lambda self: True)
    monkeypatch.setattr(ui_module, "_old_windows_console", lambda: False)
    screen, now = Terminal(), [0.0]
    ctx = SimpleNamespace(ui=ui_module.UI(stdin=io.StringIO(), stdout=screen), prompted=None, state={},
                          clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    monkeypatch.setattr(modes, "detect", lambda ctx: [d for t, d in timeline if t <= now[0]][-1])
    modes.wait_for_mode(Mode.FASTBOOT, ctx, prompt=modes.FASTBOOT_PROMPT)
    return screen.seen()


FOUND = [(Mode.FASTBOOT, "HUA00TEST")]


def test_the_mode_line_follows_the_hint_and_ends_on_what_was_found(monkeypatch):
    seen = waiting(monkeypatch, (0, []), (40, FOUND))
    modes_shown = [i for i, line in enumerate(seen) if line.startswith("Display mode:")]
    hint = next(i for i, line in enumerate(seen) if line.startswith("Nothing yet"))
    assert [seen[i] for i in modes_shown] == ["Display mode: fastboot"]     # one line, no old one above the hint
    assert hint < modes_shown[0] < next(i for i, line in enumerate(seen) if line.startswith("Found it"))


def test_the_mode_line_is_right_when_it_is_found_at_once(monkeypatch):
    seen = waiting(monkeypatch, (0, []), (5, FOUND))
    assert [line for line in seen if line.startswith("Display mode:")] == ["Display mode: fastboot"]


def test_the_mode_line_comes_back_after_a_message(monkeypatch):
    two = [(Mode.ADB, "HUA00TEST"), (Mode.ADB, "PHONE1")]
    said = []
    real = ui_module.UI.status
    monkeypatch.setattr(ui_module.UI, "status", lambda self, mode: (said.append(mode), real(self, mode)))
    waiting(monkeypatch, (0, []), (5, two), (10, FOUND))
    assert said == ["nothing on USB", "nothing on USB", "fastboot"]
