"""The clock's `misc` partition: which slot starts, and the note for the first start.

    0x800    the bootloader's slots: "\\0AB0", version 1.0, for each slot {priority, tries, successful, 0},
             12 bytes of nothing, and the big-endian CRC32 of the first 28 bytes
    0x820    the update channel of Lenovo's system. "none-channel" keeps it from updating itself.
    0x80000  the note for LineageOS (cube-setup.sh in the ROM), which reads it once and erases it

The clock is not on USB once Android runs, so the network has to be on it before its first start.
"""
from __future__ import annotations

import base64
import struct
import zlib
from dataclasses import dataclass

MISC_SIZE = 1 << 20
AB_OFFSET, AB_SIZE = 0x800, 32
CHANNEL_OFFSET, CHANNEL_SIZE = 0x820, 128
CHANNEL = "none-channel"
MAGIC = b"\0AB0"
NOTE_OFFSET, NOTE_SIZE = 128 * 4096, 2 * 4096
TRIES = 3


@dataclass(frozen=True)
class Slot:
    priority: int
    tries: int
    successful: bool


def ab_block(a: Slot, b: Slot) -> bytes:
    blob = MAGIC + bytes([1, 0, 0, 0])
    for s in (a, b):
        blob += bytes([s.priority, s.tries, int(s.successful), 0])
    blob += bytes(12)
    return blob + struct.pack(">I", zlib.crc32(blob))


def decode_ab(misc: bytes) -> tuple:
    blob = misc[AB_OFFSET:AB_OFFSET + AB_SIZE]
    if blob[:4] != MAGIC or struct.unpack(">I", blob[28:32])[0] != zlib.crc32(blob[:28]):
        raise ValueError("no slots in this misc image")
    return tuple(Slot(blob[o], blob[o + 1], bool(blob[o + 2])) for o in (8, 12))


def read_channel(misc: bytes) -> str:
    return misc[CHANNEL_OFFSET:CHANNEL_OFFSET + CHANNEL_SIZE].split(b"\0", 1)[0].decode()


def note(*, kiosk: bool = True, key: str = "", ssid: str = "", password: str = "") -> bytes:
    def word(text: str) -> str:
        return base64.b64encode(text.encode("utf-8")).decode()
    lines = ["LENLIN-CLOCK 1"]
    if not kiosk:
        lines.append("kiosk 0")
    if key:
        lines.append(f"adbkey {word(key)}")
    if ssid:
        lines.append(f"wifi {word(ssid)}" + (f" {word(password)}" if password else ""))
    return "\n".join([*lines, "end", ""]).encode()


def build(note: bytes) -> bytes:
    """Slot A, tried three times before slot B, which has worked before."""
    if len(note) > NOTE_SIZE:
        raise ValueError("the note does not fit")
    out = bytearray(MISC_SIZE)
    out[AB_OFFSET:AB_OFFSET + AB_SIZE] = ab_block(Slot(15, TRIES, False), Slot(14, 0, True))
    out[CHANNEL_OFFSET:CHANNEL_OFFSET + len(CHANNEL)] = CHANNEL.encode()
    out[NOTE_OFFSET:NOTE_OFFSET + len(note)] = note
    return bytes(out)
