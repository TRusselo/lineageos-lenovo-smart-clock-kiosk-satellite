#!/usr/bin/env python3
"""Take partitions out of a whole disk image read from standard input.

usage: 7z x -so firmware.7z | scripts/extract-amber-stock.py <folder> <partition>...

Writes <folder>/<partition>.img for each. The image is read once from start
to end, so the 4 GB of it never have to be on the disk.
"""
import struct
import sys
from pathlib import Path

SECTOR = 512
CHUNK = 1 << 20


def read_exactly(source, size: int) -> bytes:
    parts = []
    while size > 0:
        part = source.read(min(size, CHUNK))
        if not part:
            raise ValueError("the image ends too early")
        parts.append(part)
        size -= len(part)
    return b"".join(parts)


def partitions(source):
    """The partition table as {name: (offset, size)}, and how far it read."""
    head = read_exactly(source, 2 * SECTOR)
    header = head[SECTOR:]
    if header[:8] != b"EFI PART":
        raise ValueError("no partition table in this image")
    entries_at = struct.unpack_from("<Q", header, 72)[0] * SECTOR
    count, size = struct.unpack_from("<II", header, 80)
    if entries_at < len(head) or size < 128 or count * size > CHUNK:
        raise ValueError("odd partition table")
    read_exactly(source, entries_at - len(head))
    table = read_exactly(source, count * size)
    found = {}
    for at in range(0, len(table), size):
        first, last = struct.unpack_from("<QQ", table, at + 32)
        name = table[at + 56:at + 128].decode("utf-16-le").split("\0")[0]
        if name:
            found[name] = (first * SECTOR, (last - first + 1) * SECTOR)
    return found, entries_at + len(table)


def extract(source, folder: Path, names) -> None:
    table, position = partitions(source)
    missing = [name for name in names if name not in table]
    if missing:
        raise ValueError(f"no such partition: {', '.join(missing)}")
    for name in sorted(names, key=lambda n: table[n][0]):
        offset, left = table[name]
        while position < offset:
            position += len(read_exactly(source, min(offset - position, CHUNK)))
        with open(folder / f"{name}.img", "wb") as out:
            while left > 0:
                part = read_exactly(source, min(left, CHUNK))
                out.write(part)
                left -= len(part)
                position += len(part)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    try:
        extract(sys.stdin.buffer, Path(sys.argv[1]), sys.argv[2:])
    except ValueError as error:
        sys.exit(f"ERROR: {error}")
