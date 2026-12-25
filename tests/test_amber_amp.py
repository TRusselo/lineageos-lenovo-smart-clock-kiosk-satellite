#!/usr/bin/env python3
"""The amplifier table comes out of Lenovo's app in the order the app writes it."""
import importlib.util
import struct
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts/extract-amber-amp.py"
spec = importlib.util.spec_from_file_location("amp", SCRIPT)
amp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(amp)


def table_code(pairs, order=None, tail=()):
    """The bytecode javac/dx make of `static short[][] t = {{reg, value}, ...}`."""
    units, fills = [], []
    units += [0x0013, len(pairs), 0x0023, 1]  # const/16 v0, n; new-array v0, v0
    for index in order or range(len(pairs)):
        units += [0x0113, index]              # const/16 v1, index
        units += [0x2212, 0x2223, 2]          # const/4 v2, 2; new-array v2, v2
        fills.append((len(units), pairs[index]))
        units += [0x0226, 0, 0]               # fill-array-data v2, payload
        units += [0x024D, 0x0100]             # aput-object v2, v0, v1
    units += [0x0069, 3, *tail, 0x000E]       # sput-object v0; return-void
    if len(units) % 2:
        units.append(0)
    for at, (reg, value) in fills:
        offset = len(units) - at
        units[at + 1], units[at + 2] = offset & 0xFFFF, offset >> 16
        units += [0x0300, 2, 2, 0, reg, value]
    return struct.pack(f"<{len(units)}H", *units)


class AmpTable(unittest.TestCase):
    PAIRS = [(0x00, 0x00), (0x7F, 0x00), (0x02, 0x11), (0x03, 0xFF)]

    def test_reads_pairs(self):
        self.assertEqual(amp.decode(table_code(self.PAIRS)), self.PAIRS)

    def test_uses_the_array_index_not_the_code_order(self):
        self.assertEqual(amp.decode(table_code(self.PAIRS, order=[2, 0, 3, 1])), self.PAIRS)

    def test_stops_on_a_hole(self):
        with self.assertRaises(ValueError):
            amp.decode(table_code(self.PAIRS, order=[0, 1, 3]))

    def test_stops_on_a_value_that_is_no_byte(self):
        with self.assertRaises(ValueError):
            amp.decode(table_code([(0x00, 0x100)]))

    def test_stops_on_code_it_does_not_know(self):
        with self.assertRaises(ValueError):
            amp.decode(table_code(self.PAIRS, tail=(0x0071, 0, 0)))

    def test_output_is_one_pair_of_bytes_each(self):
        self.assertEqual(amp.pack(self.PAIRS), bytes([0, 0, 0x7F, 0, 2, 0x11, 3, 0xFF]))


if __name__ == "__main__":
    unittest.main()
