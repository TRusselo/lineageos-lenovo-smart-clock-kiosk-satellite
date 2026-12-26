"""Partition tables as a display has them, with IDs of our own."""
import struct
import zlib

DISK = 7405568


def make(layout, disk=DISK) -> tuple:
    entries = b""
    for number, (name, first, last) in enumerate(layout, 1):
        entries += (bytes([number]) * 16 + bytes([200, number]) * 8 + struct.pack("<QQQ", first, last, number << 48)
                    + name.encode("utf-16le").ljust(72, b"\0"))
    entries = entries.ljust(128 * 128, b"\0")

    def header(mine, other, where):
        head = struct.pack("<8sIIIIQQQQ16sQIII", b"EFI PART", 0x10000, 92, 0, 0, mine, other, 34, disk - 34, b"D" * 16,
                           where, 128, 128, zlib.crc32(entries))
        return (head[:16] + struct.pack("<I", zlib.crc32(head)) + head[20:]).ljust(512, b"\0")
    return b"\0" * 510 + b"\x55\xaa" + header(1, disk - 1, 2) + entries, entries + header(disk - 1, 1, disk - 33)
