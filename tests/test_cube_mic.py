"""The microphones' converter sends the 16-bit samples Android reads."""
import pathlib
import subprocess
import tempfile
import unittest

SOURCE = pathlib.Path(__file__).resolve().parent.parent / "sources/device/lenovo/cube/smartclockd"

# The converter's registers, kept by a stand-in for the I2C bus. Its reset pin
# puts them back to 0.
HARNESS = r"""
#include <assert.h>
#include <fcntl.h>
#include <linux/i2c-dev.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
static unsigned char regs[256][256];
static int page, address;
static int fake_open(const char* path, int flags, ...) { (void)flags; return strstr(path, "/i2c-1") ? 100 : 101; }
static int fake_close(int fd) { (void)fd; return 0; }
static int fake_ioctl(int fd, unsigned long request, ...) {
    va_list ap; va_start(ap, request);
    if (fd == 100 && request == I2C_SLAVE) address = va_arg(ap, int);
    va_end(ap); return 0;
}
static ssize_t fake_write(int fd, const void* data, size_t size) {
    const unsigned char* b = data;
    if (fd == 100 && address == 0x1b && size == 2) { if (b[0]) regs[page][b[0]] = b[1]; else page = b[1]; }
    return size;
}
static int fake_access(const char* path, int mode) { (void)path; (void)mode; return 0; }
#define open fake_open
#define close fake_close
#define ioctl fake_ioctl
#define write fake_write
#define access fake_access
#define main smartclockd_main
#include "smartclockd.c"
#undef main
int main(void) {
    mic_init();
    printf("%d %d %d\n", regs[0][27], regs[0][18], page);
    return 0;
}
"""


class MicrophoneTest(unittest.TestCase):
    """Lenovo's setup sends 32 bits a channel, for its own system. The 16 of Android's
    recorder then hold one microphone's top half and the end of the other's as noise."""

    def test_the_converter_sends_16_bits(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            (folder / "log").mkdir()
            (folder / "log/log.h").write_text("#define ALOGE(...) ((void)0)\n#define ALOGI(...) ((void)0)\n"
                                              "#define ALOGW(...) ((void)0)\n")
            (folder / "tables.h").write_text(
                "#include <stdint.h>\n"
                "static const uint8_t amp_mute[][2] = {{0, 0}};\nstatic const uint8_t amp_setup[][2] = {{0, 0}};\n"
                "static const uint8_t mic_setup[][2] = {{0, 0}, {27, 49}, {18, 130}, {0, 1}, {51, 40}};\n")
            (folder / "harness.c").write_text(HARNESS)
            subprocess.run(["cc", "-Wall", "-Wno-unused", "-Werror", "-I", str(folder), "-I", str(SOURCE), "-o",
                            str(folder / "harness"), str(folder / "harness.c")], check=True)
            word, clock, page = map(int, subprocess.check_output([str(folder / "harness")]).split())
        self.assertEqual(word & 0x30, 0, "not 16-bit samples")
        self.assertEqual(word & 0xCF, 1, "the rest of the register is not Lenovo's")
        self.assertEqual(clock, 130)
        self.assertEqual(page, 0)


if __name__ == "__main__":
    unittest.main()
