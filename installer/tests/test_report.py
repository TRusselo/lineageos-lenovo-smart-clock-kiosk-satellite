"""The report is made to be attached to a public page."""
import subprocess
import zipfile

import pytest

from lenlin_clock import flash, log, report
from lenlin_clock.runner import RealRunner, Tools
from tests.clock import Clock, context

PRIVATE = ("Smith, Family", "OldNet", "HomeNet", "192.0.2.7", "198.51.100.9", "G9X0CLOCK1", "R58OTHERPHONE", "OLDCLOCK77",
           "hunter22", "QAAAAkey", "me@pc", "A1B2C3D4E5F6")


def test_a_report_names_nobody(tmp_path):
    ctx = context(Clock("lineage"), tmp_path)
    logger = log.setup(ctx.paths.logs / "1.log")
    # This run, and what an earlier run in the same folder left, whose network and serial are no longer known.
    for line in ("$ adb -s 192.0.2.7:5555 shell getprop ro.product.device", "$ fastboot -s OLDCLOCK77 getvar unlocked",
                 "exit 0\nOLDCLOCK77\tfastboot", "exit 0\nconnected to Smith, Family, 5745 MHz, -42 dBm, 192.0.2.7",
                 "exit 0\nconnected to 192.0.2.7:5555", "failed to connect to '192.0.2.7:5555': refused",
                 "$ adb -s 192.0.2.7:5555 shell echo_service wifi connect 'OldNet' ***",
                 "adb-R58OTHERPHONE-x1\t_adb._tcp\t198.51.100.9:5555", "$ at_auth_unlock.py -s G9X0CLOCK1 x.zip",
                 "fastboot: G9X0CLOCK1", "HomeNet", "ME_ID: A1B2C3D4E5F6", "SOC_ID:  A1B2C3D4E5F6",
                 "adb: device 'G9X0CLOCK1' not found", "QAAAAkey me@pc"):
        logger.info(line)
    ctx.state.update(serial="G9X0CLOCK1", ip="192.0.2.7", password="hunter22", now={"ssid": "HomeNet"}, answers={})
    with zipfile.ZipFile(report.make(ctx)) as z:
        text = "".join(z.read(n).decode() for n in z.namelist())
    assert "getprop ro.product.device" in text and "getvar unlocked" in text
    assert [p for p in PRIVATE if p in text] == []


def test_what_the_tool_logs_itself(tmp_path, monkeypatch):
    """Real log, real report, pretend clock."""
    from lenlin_clock import android
    clock = Clock("lineage")
    ctx = context(clock, tmp_path)
    logger = log.setup(ctx.paths.logs / "1.log")
    real, pretend = RealRunner(logger), ctx.runner

    class Popen:
        def __init__(self, argv, **_):
            self.args, self.pid, self.returncode = argv, 0, 0

        def communicate(self, timeout=None):
            result = pretend.run(self.args, check=False)
            self.returncode = result.code
            return result.out.encode(), None
    monkeypatch.setattr(subprocess, "Popen", Popen)
    ctx.runner = real
    clock.props["ro.serialno"] = "PRETEND0001"
    assert android.call(ctx, clock.address) == "device" and android.is_ours(ctx, clock.address)
    android.look(ctx), android.wifi(ctx), android.announced(ctx)
    ctx.state = {"tools": ctx.state["tools"]}       # the next run knows none of it
    with zipfile.ZipFile(report.make(ctx)) as z:
        text = "".join(z.read(n).decode() for n in z.namelist())
    assert "getprop ro.serialno" in text
    assert [p for p in ("PRETEND0001", "ELSE", "HomeNet", "192.0.2") if p in text] == []


@pytest.mark.parametrize("have", ["nothing", "a private key", "both"])
def test_this_computers_key(tmp_path, monkeypatch, have):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    folder = tmp_path / ".android"
    if have != "nothing":
        folder.mkdir()
        (folder / "adbkey").write_text("private")
    if have == "both":
        (folder / "adbkey.pub").write_text("QAAAAold me@pc\n")

    class Adb:
        def run(self, args, **options):
            from lenlin_clock.runner import Result
            if args[1] == "keygen":
                args[2].write_text("private")
                args[2].with_name("adbkey.pub").write_text("QAAAAnew me@pc")
            if args[1] == "pubkey":
                assert options["log_output"] is False
                return Result(0, "QAAAAold me@pc\n")
            return Result(0, "")
    ctx = context(Clock(), tmp_path / "work")
    ctx.runner = Adb()
    assert flash.host_key(ctx) == ("QAAAAnew me@pc" if have == "nothing" else "QAAAAold me@pc")
