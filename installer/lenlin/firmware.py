"""Read a partition table from a file."""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

SECTOR = 512

@dataclass(frozen=True)
class Partition:
    name: str
    first_lba: int
    sectors: int


def read_gpt(path: Path) -> list[Partition]:
    with open(path, "rb") as f:
        head = f.read(SECTOR * 2)
        i = head.find(b"EFI PART")
        if i < 0:
            raise ValueError(f"{path}: no GPT header")
        entries_lba, n, size = struct.unpack("<QII", head[i + 72:i + 88])
        # A disk image has the entries where the header says; a table dumped
        # on its own (gpt_main0.bin) may be shorter, with them right after it.
        f.seek(entries_lba * SECTOR)
        table = f.read(n * size)
        if len(table) < n * size:
            f.seek(i + SECTOR)
            table = f.read(n * size)
    parts = []
    for k in range(n):
        e = table[k * size:(k + 1) * size]
        if len(e) < 128 or e[:16] == bytes(16):
            continue
        first, last = struct.unpack("<QQ", e[32:48])
        parts.append(Partition(e[56:128].decode("utf-16le").rstrip("\0"), first, last - first + 1))
    return parts


def gpt_signature(path: Path) -> tuple:
    """What identifies a display's disk: its unique disk GUID plus each
    partition's name, start and size. Leaves out the attribute bits (A/B slot
    state) and CRCs, which the bootloader rewrites on every boot."""
    with open(path, "rb") as f:
        head = f.read(SECTOR * 2)
    i = head.find(b"EFI PART")
    if i < 0:
        raise ValueError(f"{path}: no GPT header")
    disk_guid = head[i + 56:i + 72]
    return disk_guid, tuple((p.name, p.first_lba, p.sectors) for p in read_gpt(path))
