"""Telling the display from a phone on the same computer."""
import pytest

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
