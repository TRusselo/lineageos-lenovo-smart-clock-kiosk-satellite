"""The adapter for Lenovo's audio library passes its log calls on."""
import ctypes
import os
import pathlib
import subprocess
import tempfile
import unittest

SOURCE = pathlib.Path(__file__).resolve().parent.parent / "sources/device/lenovo/cube/shims/log_message.c"


class LogMessageTest(unittest.TestCase):
    """Lenovo's audio library logs with Android 8's call, which took no tag."""
    def test_passes_everything_on_without_a_tag(self):
        with tempfile.TemporaryDirectory() as folder:
            fake, library = os.path.join(folder, "base.c"), os.path.join(folder, "shim.so")
            with open(fake, "w") as f:
                f.write("""long seen[7];
void* _ZN7android4base10LogMessageC1EPKcjNS0_5LogIdENS0_11LogSeverityES3_i(void* a, const char* b, unsigned c, int d, int e,
                                                                        const char* f, int g) {
    seen[0] = (long)a; seen[1] = (long)b; seen[2] = c; seen[3] = d; seen[4] = e; seen[5] = (long)f; seen[6] = g; return a; }""")
            subprocess.run(["cc", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror", "-o", library, fake,
                            str(SOURCE)], check=True)
            shim = ctypes.CDLL(library)
            call = shim._ZN7android4base10LogMessageC1EPKcjNS0_5LogIdENS0_11LogSeverityEi
            call.restype = ctypes.c_void_p
            call.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_int]
            self.assertEqual(call(11, 12, 13, 14, 15, 16), 11)
            self.assertEqual(list((ctypes.c_long * 7).in_dll(shim, "seen")), [11, 12, 13, 14, 15, 0, 16])


if __name__ == "__main__":
    unittest.main()
