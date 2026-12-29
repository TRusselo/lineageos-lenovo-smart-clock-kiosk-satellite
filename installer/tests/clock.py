"""A pretend clock, the network it is on, and a pretend person in front of it. Time is pretend too."""
from __future__ import annotations

import base64
import contextlib
import errno
import re
import struct
import subprocess
import uuid
from pathlib import Path

from lenlin_clock import misc
from lenlin_clock.engine import Context, Paths
from lenlin_clock.modes import Mode
from lenlin_clock.runner import CommandFailed, Result, Tools, hidden

SERIAL = "PRETEND0001"
KEY = "QAAAAthiscomputer me@pc"
PARTS = ("boot", "vendor", "vbmeta", "system", "oem")
NEVER = {"preloader", "proinfo", "nvram", "seccfg", "lk_a", "lk_b", "tee_a", "tee_b", "oem_bootloader_a",
         "oem_bootloader_b", "kb", "dkb"}
STORE = ('<Network>\n<string name="SSID">&quot;HomeNet&quot;</string>\n<IpConfiguration>\n'
         '<string name="IpAssignment">DHCP</string>\n</IpConfiguration>\n</Network>\n')


class Stuck(Exception):
    """The tool waits for something that will never happen."""


def disk(number=1) -> bytes:
    """The start of a clock's disk: a partition table with every partition the tool names, all small."""
    names = ["proinfo", "nvram", "kb", "dkb", "lk_a", "lk_b", "boot_a", "boot_b", "vbmeta_a", "vbmeta_b", "vendor_a",
             "vendor_b", "system_a", "system_b", "oem_a", "oem_b", "misc", "frp", "metadata", "userdata"]
    table = b""
    for i, name in enumerate(names):
        first = 64 + i * 16
        table += uuid.uuid5(uuid.NAMESPACE_DNS, "type").bytes_le + uuid.uuid5(uuid.NAMESPACE_DNS, name).bytes_le + struct.pack(
            "<QQQ", first, first + 15, 0) + name.encode("utf-16-le").ljust(72, b"\0")
    header = b"EFI PART".ljust(56, b"\0") + uuid.UUID(int=number).bytes_le + struct.pack("<QII", 2, 128, 128)
    start = bytes(512) + header.ljust(512, b"\0") + table.ljust(128 * 128, b"\0")
    return start.ljust(64 * 512, b"\0") + b"".join(bytes([i + 1]) * 16 * 512 for i in range(len(names)))


class Clock:
    def __init__(self, system="stock", release="2026.12.1", secure=True):
        self.now = 1000.0
        self.parts = {p: {"stock": "stock", "first": "first", "lineage": release}[system] for p in PARTS}
        converted = system != "stock"
        self.misc = misc.build(b"") if converted else bytes(misc.MISC_SIZE)
        self.good_a = converted
        self.slot_b = None                  # the LineageOS an update by the clock itself put there
        self.slot = "_a"
        self.unlocked = [converted, converted]
        self.data = "theirs, for " + ("lineage" if system == "lineage" else "8.1")
        self.secure = secure
        self.keys = {KEY} if converted else set()
        self.wifi = "HomeNet" if converted else None
        self.networks = {"HomeNet": "hunter22", "Other": "password2", "Open": ""}
        self.address = "192.0.2.7"
        self.listed = True                  # the network lets the clock announce itself
        self.props = {"persist.echo.ks_install": "1"}
        self.kiosk = converted
        self.owner = converted
        self.accounts = self.no_store = False
        self.store = STORE
        self.files: dict = {}
        self.mode, self.next = Mode.NONE, []
        self.running = None                 # the system Android runs, or None
        self.root = False
        self.installing = None
        self.boots = 0
        self.framework = True
        self.leaves_fastboot = True         # by command
        self.enters_fastboot = True
        self.other_usb = False              # another device in fastboot mode
        self.forbidden: list = []
        self.flashed: list = []
        self.disk = disk()
        self.known = False
        self.cable = False                  # a clock in use only has its power plugged in
        self.boots_wrong = 0                # LineageOS does not start this many times
        if converted:
            self.running = self.parts["system"]
            self.boots = 1

    def updated_itself(self, release):
        """The clock's own updater put a newer release into slot B, and the clock runs it."""
        self.slot_b = self.running = release
        self.slot = "_b"
        self.misc = self.misc[:misc.AB_OFFSET] + misc.ab_block(misc.Slot(14, 0, True), misc.Slot(15, 0, True)) \
            + self.misc[misc.AB_OFFSET + misc.AB_SIZE:]
        return self

    # time

    def sleep(self, seconds):
        self.now += seconds
        self.naps = getattr(self, "naps", 0) + 1
        if self.naps > 30000:
            raise Stuck(f"mode {self.mode}, runs {self.running}, next {self.next}, Wi-Fi {self.wifi}")
        while self.next and self.next[0][0] <= self.now:
            self.next.pop(0)[1]()
        if self.running and self.is_lineage() and self.wifi and getattr(self, "installing", None) and self.now > self.installing:
            self.installing = None
            self.kiosk, self.owner = not self.no_store, not (self.accounts or self.no_store)

    def clock(self):
        return self.now

    def is_lineage(self):
        return self.running not in (None, "stock", "first")

    # power

    def off(self):
        self.mode, self.running, self.next, self.root, self.framework = Mode.NONE, None, [], False, True
        self.installing = None

    def buttons(self, mode):
        self.off()

        def enter():
            self.mode = mode
        self.next = [(self.now + 5, enter)]

    def start(self):
        """Power comes on, or a restart, without buttons."""
        self.off()
        a = [False, 0]
        try:
            slot_a, slot_b = misc.decode_ab(self.misc)
            a = [slot_a.priority > slot_b.priority, slot_a.tries]
        except ValueError:
            pass
        whole = len(set(self.parts.values())) == 1 and "half" not in self.parts.values()
        system = self.parts["system"]
        if not a[0] and self.slot_b:
            self.next = [(self.now + 60, lambda: self._up(self.slot_b, "_b"))]
        elif a[0] and (self.good_a or a[1] > 0) and whole and system != "stock" and all(self.unlocked):
            lineage = system != "first"
            if self.boots_wrong or self.data == "theirs, for " + ("8.1" if lineage else "lineage"):
                self.boots_wrong = max(0, self.boots_wrong - 1)
                self.next = [(self.now + 60, lambda: None)]
                return
            self.next = [(self.now + 60, lambda: self._up(system))]
        elif a[0] and self.good_a:
            return              # the bootloader keeps trying a broken slot that once worked
        else:
            self.next = [(self.now + 60, lambda: self._up("stock"))]

    def _up(self, system, slot="_a"):
        self.running, self.slot = system, slot
        self.good_a = self.good_a or (system != "stock" and slot == "_a")
        self.boots += 1
        if not self.is_lineage():
            return
        if self.data == "wiped":
            self.data, self.wifi, self.kiosk, self.owner, self.keys = "theirs, for lineage", None, False, False, set()
            self.props = {"persist.echo.ks_install": "1"}
            self.store = STORE
        self._note()
        if not self.kiosk and self.props["persist.echo.ks_install"] != "0":
            self.installing = self.now + 60

    def _note(self):
        """What cube-setup.sh does. tests/test_misc.py runs the real one."""
        text = self.misc[misc.NOTE_OFFSET:misc.NOTE_OFFSET + misc.NOTE_SIZE].rstrip(b"\0").decode()
        if not re.fullmatch(r"LENLIN-CLOCK 1\n(.*\n)?end\n", text, re.S):
            return
        self.misc = self.misc[:misc.NOTE_OFFSET] + bytes(len(self.misc) - misc.NOTE_OFFSET)
        for line in text.splitlines():
            word, *rest = line.split()
            values = [base64.b64decode(r).decode() for r in rest] if word in ("wifi", "adbkey") else rest
            if word == "kiosk":
                self.props["persist.echo.ks_install"] = values[0]
            elif word == "adbkey":
                self.keys.add(values[0])
            elif word == "wifi" and self.networks.get(values[0]) == (values + [""])[1]:
                self.wifi = values[0]

    # adb, over the network

    @property
    def reachable(self):
        return bool(self.running and self.running != "stock" and self.wifi)

    def _lost(self, text="error: device '192.0.2.7:5555' not found"):
        raise CommandFailed(["adb"], Result(1, text))

    def adb(self, args):
        if args[0] in ("start-server", "kill-server", "disconnect"):
            return ""
        if args == ["mdns", "services"]:
            out = "List of discovered mdns services\nadb-ELSE\t_adb._tcp\t192.0.2.99:5555\n"
            if self.reachable and self.is_lineage() and self.listed:
                out += f"adb-{SERIAL}\t_adb._tcp\t{self.address}:5555\n"
            return out
        if args[0] == "connect":
            ip = args[1].split(":")[0]
            if ip == "192.0.2.99":
                self.asked_other = True
                return f"connected to {args[1]}"
            if ip != self.address or not self.reachable:
                return f"failed to connect to '{args[1]}': Connection refused"
            return f"failed to authenticate to {args[1]}" if self.secure and KEY not in self.keys else f"connected to {args[1]}"
        assert args[0] == "-s", args
        ip, args = args[1].split(":")[0], args[2:]
        if ip == "192.0.2.99":
            assert args == ["get-state"] or args[1:] == ["getprop ro.product.device"], f"sent to another device: {args}"
            return "device" if args == ["get-state"] else "somephone"
        if ip != self.address or not self.reachable:
            self._lost()
        if self.secure and KEY not in self.keys:
            self._lost("error: device unauthorized.")
        if args == ["get-state"]:
            return "device"
        if args[0] == "reboot":
            if args[1:] == ["bootloader"]:
                self.buttons(Mode.FASTBOOT) if self.enters_fastboot else self.start()
            else:
                self.start()
            return ""
        if args[0] == "root":
            self.root = True
            return "restarting adbd as root"
        if args[0] == "install":
            return "Success"
        if args[0] == "pull":
            Path(args[2]).write_bytes(self.store.encode())
            return "1 file pulled"
        if args[0] == "push":
            self.files[args[2]] = Path(args[1]).read_bytes() if Path(args[1]).is_file() else b""
            return "1 file pushed"
        assert args[0] == "shell", args
        return self.shell(" ".join(args[1:]))

    def shell(self, c):
        if c.startswith("getprop "):
            return {"ro.product.device": "cube" if self.is_lineage() else "mt8167s_som", "sys.boot_completed": "1",
                    "ro.echo.release": self.running if self.is_lineage() else "", "ro.serialno": SERIAL,
                    "ro.boot.slot_suffix": self.slot}.get(
                        c[8:], self.props.get(c[8:], ""))
        if c == "id -u":
            return "0" if self.root else "2000"
        if c == "cat /proc/sys/kernel/random/boot_id":
            return f"boot-{self.boots}"
        if m := re.fullmatch(r"setprop (persist\S+) (\S+)", c):
            self.props[m[1]] = m[2]
            return ""
        if c.startswith("pm path"):
            return "package:/data/app/me.jxl.kiosk_satellite" if self.kiosk else ""
        assert self.is_lineage(), f"the first firmware does not know: {c}"
        if c == "echo_service wifi status":
            return f"connected to {self.wifi}, 5745 MHz, -42 dBm, {self.address}"
        if m := re.fullmatch(r"echo_service wifi connect '(.*?)'(?: '(.*)')?", c):
            if self.networks.get(m[1]) == (m[2] or ""):
                self.wifi, self.address = m[1], "192.0.2.8"
                self._lost("error: closed")
            return ""
        if c == "echo_service status":
            return "Kiosk Satellite: " + (("2026.12.37" + (", device owner" if self.owner else ", not the device owner"))
                                          if self.kiosk else "not installed")
        if c.startswith("bootctl is-slot-marked-successful"):
            asked = self.slot if "$(bootctl get-current-slot)" in c else "_a" if " 0;" in c else "_b"
            return "rc=0" if asked == "_b" or self.good_a else "rc=70"
        if c == "setprop ctl.start echo_ks_install":
            if not self.kiosk and self.props["persist.echo.ks_install"] != "0" and not self.installing:
                self.installing = self.now + 60
            return ""
        if c.startswith("nohup sh -c 'sleep 2; stop; sleep 3; cat /data/local/tmp/lenlin-wifi > /data/misc/apexdata"):
            self.store = self.files.pop("/data/local/tmp/lenlin-wifi").decode()
            self.start()
            self.address = re.search(r'"LinkAddress">(.*?)<', self.store)[1]
            return ""
        if c == "pryond status":
            return '{"event":"hello","available":true,"missing":[]}'
        if m := re.fullmatch(r"echo_service time sync \d+ '(.*)'", c):
            self.props["persist.sys.timezone"] = m[1]
            return ""
        if c.startswith("cat /data/data/me.jxl.kiosk_satellite"):
            return '<string name="flutter.ks.secret.remote_auth">s3cret</string>' if self.kiosk else ""
        if c.startswith(("device_config", "chmod", "touch")):
            return ""
        raise AssertionError(f"the pretend clock does not know: {c}")

    # USB

    def seen(self):
        found = [(self.mode, 1, 1)] if self.mode != Mode.NONE and self.cable else []
        return found + ([(Mode.FASTBOOT, 1, 2)] if self.other_usb == "clock" and self.mode == Mode.FASTBOOT else [])

    def fastboot(self, args):
        if args == ["devices"]:
            return (f"{SERIAL}\tfastboot\n" if self.mode == Mode.FASTBOOT and self.cable else "") + ("OTHER1\tfastboot\n" if self.other_usb else "")
        assert args[0] == "-s"
        if args[1] != SERIAL:
            self.forbidden.append(" ".join(args))
        args = args[2:]
        if self.mode != Mode.FASTBOOT or not self.cable:
            raise subprocess.TimeoutExpired("fastboot", 5)
        if args == ["getvar", "unlocked"]:
            return f"unlocked: {'yes' if self.unlocked[0] else 'no'}\nFinished."
        if args == ["getvar", "at-vboot-state"]:
            return f"(bootloader) avb-locked: {int(not self.unlocked[1])}\nFinished."
        if args == ["flashing", "unlock"]:
            self.unlocked[0], self.data = True, "wiped"
            return "OKAY"
        if args == ["reboot"]:
            if self.leaves_fastboot:
                self.start()
            return ""
        self.forbidden.append(" ".join(args))
        return ""

    def flash(self, file, part):
        data = Path(file).read_bytes()
        self.flashed.append(part)
        if self.mode != Mode.FASTBOOT or not all(self.unlocked) or len(data) > 96 << 20:
            self.forbidden.append(f"flash {part}")
        if part == "userdata":
            assert data == bytes(8 << 20)
            self.data = "wiped"
        elif part == "misc":
            assert len(data) == misc.MISC_SIZE
            self.misc, self.good_a = data, False
        elif part.endswith("_a") and part[:-2] in PARTS:
            self.parts[part[:-2]] = re.search(rb"release (\S+) " + part[:-2].encode(), data)[1].decode()
        else:
            self.forbidden.append(f"flash {part}")

    # helpers through uv

    def helper(self, args):
        text = " ".join(args)
        if "at_auth_unlock.py" in text:
            if self.mode != Mode.FASTBOOT:
                raise CommandFailed(["uv"], Result(1, "no device"))
            assert args[args.index("-s") + 1] == SERIAL
            self.unlocked[1] = True
        return ""

    def spawned(self, args, cwd):
        """(seconds it takes, its output, exit code), after doing it."""
        if any("fbmulti.py" in a for a in args):
            out = ""
            for pair in args[next(i for i, a in enumerate(args) if "fbmulti.py" in a) + 1:]:
                file, part = pair.rsplit("=", 1)
                self.flash(file, part)
                out += "  <- OKAY\n-> flash:x\n  <- OKAY\n"
            return 90, out + "ALL DONE in 90 s", 0
        commands = " ".join(args[args.index("multi") + 1:]).split(";") if "multi" in args else [
            " ".join(args[next(i for i, a in enumerate(args) if a.endswith("mtk.py")) + 1:])]
        out = "Detected regular mode\n"
        for c in commands:
            word, *rest = c.split()
            if word == "rf":
                (Path(cwd) / rest[0]).write_bytes(self.disk)
                out += "Dumped x\n"
            elif word == "r":
                (Path(cwd) / rest[1]).write_bytes(bytes(0x400000))
                out += "Dumped x\n"
            elif word == "ro":
                (Path(cwd) / rest[2]).write_bytes(self.disk[int(rest[0]):int(rest[0]) + int(rest[1])])
                out += "Dumped x\n"
            elif word == "w":
                if rest[0] in NEVER:
                    self.forbidden.append(c)
                self.restored = getattr(self, "restored", {})
                self.restored[rest[0]] = (Path(cwd) / rest[1]).read_bytes()
                out += f"Wrote {rest[1]} to\n"
        return 600, out, 0


class Proc:
    """A command in the background. mtkclient only begins once the clock is in BROM mode."""

    def __init__(self, clock, args, cwd, fault, out_file):
        self.out_file = Path(out_file)
        self.out_file.write_text("")
        self.clock, self.args, self.cwd, self.fault = clock, args, cwd, fault
        self.end = self.returncode = None
        self.text = ""

    def poll(self):
        c = self.clock
        if self.returncode is None and self.end is None:
            brom = any(a.endswith("mtk.py") for a in self.args)
            if not brom and self.fault:
                pairs = self.args[next(i for i, a in enumerate(self.args) if "fbmulti.py" in a) + 1:]
                for pair in pairs[:len(pairs) // 2]:
                    c.flash(*pair.rsplit("=", 1))
                part = pairs[len(pairs) // 2].rsplit("=", 1)[1]
                if part[:-2] in PARTS:
                    c.parts[part[:-2]] = "half"
                c.off() if self.fault == "cable_out" else c.start()
                self.end, self.code = c.now + 1e9, 1
            elif brom and self.fault and c.mode == Mode.BROM:
                c.off() if self.fault == "cable_out" else c.start()
                self.text, self.end, self.code = "Detected regular mode\nTraceback: USBError", c.now + 30, 1
                self.out_file.write_text(self.text)
            elif not brom or c.mode == Mode.BROM:
                seconds, self.text, self.code = c.spawned(self.args, self.cwd)
                self.end = c.now + seconds
                self.out_file.write_text(self.text)
                if brom:
                    c.mode = Mode.DA
        if self.returncode is None and self.end is not None and c.now >= self.end:
            self.returncode = self.code
        return self.returncode

    wait = poll

    def kill(self):
        self.returncode = -9


class Runner:
    """Runs commands on the pretend clock. `fault` breaks the one numbered `at`."""

    def __init__(self, clock, fault=None, at=None):
        self.clock, self.fault, self.at, self.count = clock, fault, at, 0
        self.log: list = []

    def _due(self, args):
        if args[1:2] in (["devices"], ["start-server"], ["kill-server"], ["disconnect"]):
            return False
        self.count += 1
        return self.count == self.at

    def run(self, args, *, check=True, timeout=60, env=None, log_output=True, hide=()):
        args = [str(a) for a in args]
        self.log.append(" ".join(hidden(args, hide)))
        c, tool = self.clock, Path(args[0]).name
        c.sleep(0.05)
        garbled = self._due(args) and self._strike(args)
        try:
            out = c.adb(args[1:]) if tool == "adb" else c.fastboot(args[1:]) if tool == "fastboot" else c.helper(args[1:])
        except CommandFailed as e:
            if check:
                raise
            return e.result
        return Result(0, "\x00\ufffd<<<not what was asked>>>\n\n" if garbled else out)

    def spawn(self, args, *, out_file, cwd=None, env=None):
        args = [str(a) for a in args]
        self.log.append(" ".join(args))
        broken = self.fault if self._due(args) and self.fault in ("cable_out", "power_cut") else None
        return Proc(self.clock, args, cwd, broken, out_file)

    def finished(self, proc):
        return proc.text

    def _strike(self, args):
        c = self.clock
        if self.fault == "cable_out" and c.mode != Mode.NONE:
            c.off()
        elif self.fault == "power_cut":
            c.start()
            if Path(args[0]).name in ("adb", "fastboot"):
                raise CommandFailed(args, Result(1, "device not found"))
        elif self.fault == "timeout":
            raise subprocess.TimeoutExpired(args, 5)
        elif self.fault == "garbage":       # it was done, and only the answer is garbled
            return True
        elif self.fault == "disk_full":
            raise OSError(errno.ENOSPC, "No space left on device")
        elif self.fault == "blocked":
            raise PermissionError(errno.EACCES, "Access is denied")
        elif self.fault == "computer_slept":
            c.sleep(7200)
        elif self.fault == "new_address" and c.wifi:
            c.address = "192.0.2.77"
        elif self.fault == "other_device":
            c.other_usb = "phone"
        elif self.fault == "wrong_mode":
            c.clumsy = True
        return False


class Person:
    """The screen, and the person in front of it."""

    def __init__(self, clock, answers=None):
        self.clock, self.answers = clock, dict(answers or {})
        self.lines: list = []
        self.boxes: list = []
        self.asked: list = []

    @property
    def text(self):
        return "\n".join(self.lines)

    def say(self, text, log=True):
        self.lines.append(text)
        if "Unplug every one except" in text:
            self.clock.other_usb = False

    keep = alert = title = intro = status = ok = say

    def section(self, title, lines):
        self.say(f"[section] {title}: " + " | ".join(lines))

    def screen(self, titles, current, done, skipped=frozenset()):
        self.titles = titles
        self.lines.append(f"[screen] {titles[current - 1] if current <= len(titles) else 'end'}")

    def redraw(self):
        pass

    clear_status = redraw

    def failure(self, what, action):
        self.say(what)
        self.physical(action)

    def physical(self, text):
        self.lines.append(f"[box] {text}")
        self.boxes.append(text)
        c = self.clock
        c.cable |= "Plug a USB cable" in text
        if "Unplug every one except" in text:
            c.other_usb = False
        if "**fastboot mode**" in text or "**BROM mode**" in text:
            c.buttons(Mode.PRELOADER if c.__dict__.pop("clumsy", False) else
                      Mode.FASTBOOT if "**fastboot mode**" in text else Mode.BROM)
        elif "Tap **Allow**" in text:
            c.keys.add(KEY)
        elif "If its screen stays dark" in text:
            if c.is_lineage() and not c.wifi:
                c.wifi = "HomeNet"
            elif not c.running and not c.next:
                c.start()
        elif "Hold no buttons" in text:
            c.start()
        elif "unplug" in text.lower() and "power" in text:
            c.off()

    @contextlib.contextmanager
    def busy(self, text, interval=3.0):
        self.lines.append(f"[busy] {text}")
        yield Job()

    def ask(self, text, log_answer=True):
        self.lines.append(f"[ask] {text}")
        self.asked.append(text)
        self.clock.cable |= "USB cable" in text
        self.clock.sleep(5)
        for part, answer in self.answers.items():
            if part in text:
                if answer == "its address":
                    return self.clock.address
                if isinstance(answer, list):
                    return answer.pop(0) if answer else ""
                return answer
        if text.startswith("Type the clock's address"):
            if self.clock.reachable:
                return self.clock.address
            if "again" in text and not self.clock.running and not self.clock.next:
                return "again"
        return ""

    ask_secret = ask


class Job:
    def note(self, *_):
        pass

    done = pause = note


def context(clock, root, answers=None, fault=None, at=None) -> Context:
    ctx = Context(runner=Runner(clock, fault, at), ui=Person(clock, answers), paths=Paths(root), sleep=clock.sleep,
                  clock=clock.clock, usb_scan=clock.seen)
    ctx.state["tools"] = Tools(adb=Path("adb"), fastboot=Path("fastboot"))
    return ctx
