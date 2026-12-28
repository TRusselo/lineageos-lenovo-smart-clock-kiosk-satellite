#!/usr/bin/env python3
"""clocktouchd talks to apps. Its chip, pins and screen are stand-ins here: no device of this computer is opened."""
import os
import re
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "sources/device/lenovo/cube/touch"


class Service(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        root = Path(cls.folder.name)
        for name in ("cutils/sockets.h", "log/log.h"):
            (root / name).parent.mkdir()
        (root / "cutils/sockets.h").write_text("int android_get_control_socket(const char* name);\n")
        (root / "log/log.h").write_text("#include <stdio.h>\n#define ALOGE(...) (void)printf(__VA_ARGS__)\n")
        (root / "stand_in.c").write_text("#include <stdlib.h>\nint android_get_control_socket(const char* n) "
                                         "{ (void)n; return atoi(getenv(\"SERVER\")); }\n")
        zone = root / "sys/class/thermal/thermal_zone1"
        zone.mkdir(parents=True)
        (zone / "type").write_text("mtktscpu\n")
        (zone / "temp").write_text("48250\n")
        text = (SOURCE / "clocktouchd.c").read_text()
        text = re.sub(r'"/(dev|sys)/', f'"{root}/\\1/', text).replace("[64]", "[256]").replace("path[32]", "path[256]")
        # A pipe stands in for the chip's line. A read empties it, where the real one is only looked at.
        cls.line = root / "sys/class/gpio/gpio402/value"
        cls.line.parent.mkdir(parents=True)
        os.mkfifo(cls.line)
        text = text.replace("POLLPRI", "POLLIN").replace("pread(single, &value, 1, 0)", "(void)!read(single, &value, 1)")
        assert '"/dev' not in text and '"/sys' not in text
        (root / "service.c").write_text(text)
        cls.program = root / "service"
        subprocess.run(["cc", "-Wall", "-Werror", "-D_GNU_SOURCE", f"-I{root}", f"-I{SOURCE}", "-o", cls.program,
                        root / "service.c", SOURCE / "touch.c", root / "stand_in.c"], check=True)

    def setUp(self):
        self.chip = os.open(self.line, os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, self.chip)
        self.path = os.path.join(self.folder.name, "socket")
        if os.path.exists(self.path):
            os.unlink(self.path)
        server = socket.socket(socket.AF_UNIX)
        server.bind(self.path)
        self.process = subprocess.Popen([self.program], pass_fds=[server.fileno()], stdout=subprocess.DEVNULL,
                                        env={**os.environ, "SERVER": str(server.fileno())})
        server.close()
        self.addCleanup(self.process.wait)
        self.addCleanup(self.process.kill)

    def connect(self):
        for _ in range(100):
            app = socket.socket(socket.AF_UNIX)
            try:
                app.connect(self.path)
                break
            except OSError:
                app.close()
                time.sleep(0.02)
        app.settimeout(3)
        self.addCleanup(app.close)
        return app, app.makefile("r")

    def test_tells_the_temperature_and_that_the_chip_is_gone(self):
        app, lines = self.connect()
        self.assertEqual(lines.readline(), "temp 48250\n")
        app.sendall(b"set 5 3\nnonsense\ntouch 1\n")
        self.assertRegex(lines.readline(), r"^error apply -\d+\n")
        self.assertEqual(lines.readline(), "error bad-command\n")
        self.assertRegex(lines.readline(), r"^touch-unavailable -\d+\n")

    def test_tells_every_tap_at_once(self):
        """The plugin counts taps and compares their times with the screen's."""
        app, lines = self.connect()
        lines.readline()
        for _ in range(3):
            start = time.monotonic()
            os.write(self.chip, b"1")
            self.assertEqual(lines.readline(), "tap 0\n")
            self.assertLess(time.monotonic() - start, 0.15)

    def test_a_line_may_come_in_parts(self):
        app, lines = self.connect()
        lines.readline()
        app.sendall(b"set 5")
        time.sleep(0.05)
        app.sendall(b" 3\n")
        self.assertRegex(lines.readline(), r"^error apply")

    def test_apps_come_and_go(self):
        for _ in range(20):
            app, lines = self.connect()
            app.sendall(b"quit\n")
            lines.read()
        app, lines = self.connect()
        app.sendall(b"x" * 1000)  # no such command: it hangs up
        try:
            lines.read()
        except ConnectionResetError:
            pass
        _, lines = self.connect()
        self.assertEqual(lines.readline(), "temp 48250\n")
        self.assertIsNone(self.process.poll())


if __name__ == "__main__":
    unittest.main()
