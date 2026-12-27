"""Android sparse images: the bootloader takes at most 96 MiB at once, so a big partition goes over in pieces."""
from __future__ import annotations

import os
import struct

SPARSE_MAGIC = 0xED26FF3A
HEADER = struct.Struct("<IHHHHIIII")

# Zero blocks, and any block that's one 32-bit value repeated, become FILL chunks, as img2simg makes
# them; everything else is RAW. Each piece covers the whole partition: the blocks other pieces write
# are DONT_CARE in it, so the pieces can be flashed one after another.
RAW, FILL, DONT_CARE, CRC32 = 0xCAC1, 0xCAC2, 0xCAC3, 0xCAC4
BLOCK = 4096
CHUNK_HDR = struct.Struct("<HHII")


def _runs(path, blocks: int):
    """(type, first block, count, fill value) for each run of the image, in order."""
    run = None
    with open(path, "rb") as f:
        for i in range(blocks):
            b = f.read(BLOCK)
            if len(b) < BLOCK:
                b = b + bytes(BLOCK - len(b))
            word = b[:4]
            if b == word * (BLOCK // 4):
                kind, value = FILL, word
            else:
                kind, value = RAW, None
            if run and run[0] == kind and (kind == RAW or run[3] == value):
                run[2] += 1
            else:
                if run:
                    yield tuple(run)
                run = [kind, i, 1, value]
    if run:
        yield tuple(run)


def write_pieces(path, prefix, limit: int, blocks: int | None = None) -> list:
    """Split the raw image at `path` into sparse pieces of at most `limit` bytes each, named
    prefix.0, prefix.1, … Returns their paths."""
    size = os.path.getsize(path)
    total = blocks if blocks is not None else size // BLOCK
    pieces, cur, cur_bytes = [], [], HEADER.size + 2 * CHUNK_HDR.size
    for kind, start, n, value in _runs(path, total):
        while n:
            room = limit - cur_bytes - CHUNK_HDR.size
            if kind == FILL:
                take, cost = n, CHUNK_HDR.size + 4
            else:
                take = min(n, max(room // BLOCK, 0))
                cost = CHUNK_HDR.size + take * BLOCK
            if take == 0 or cost > room:
                pieces.append(cur)
                cur, cur_bytes = [], HEADER.size + 2 * CHUNK_HDR.size
                continue
            cur.append((kind, start, take, value))
            cur_bytes += cost
            start += take
            n -= take
    if cur:
        pieces.append(cur)
    out = []
    with open(path, "rb") as src:
        for k, chunks in enumerate(pieces):
            name = f"{prefix}.{k}"
            _write_piece(src, name, chunks, total)
            out.append(name)
    return out


def _write_piece(src, name, chunks, total: int) -> None:
    body = []
    pos = 0
    for kind, start, n, value in chunks:
        if start > pos:
            body.append((DONT_CARE, start - pos, None))
        body.append((kind, n, (start, value)))
        pos = start + n
    if pos < total:
        body.append((DONT_CARE, total - pos, None))
    with open(name, "wb") as f:
        f.write(HEADER.pack(SPARSE_MAGIC, 1, 0, HEADER.size, CHUNK_HDR.size, BLOCK, total, len(body), 0))
        for kind, n, extra in body:
            if kind == DONT_CARE:
                f.write(CHUNK_HDR.pack(DONT_CARE, 0, n, CHUNK_HDR.size))
            elif kind == FILL:
                f.write(CHUNK_HDR.pack(FILL, 0, n, CHUNK_HDR.size + 4))
                f.write(extra[1])
            else:
                start = extra[0]
                f.write(CHUNK_HDR.pack(RAW, 0, n, CHUNK_HDR.size + n * BLOCK))
                src.seek(start * BLOCK)
                left = n * BLOCK
                while left:
                    data = src.read(min(left, 1 << 22))
                    if not data:
                        data = bytes(min(left, 1 << 22))
                    f.write(data)
                    left -= len(data)


def is_sparse(path) -> bool:
    with open(path, "rb") as f:
        return f.read(4) == struct.pack("<I", SPARSE_MAGIC)


def expand(path, out) -> None:
    """The raw image of a sparse one. What it leaves out becomes zeros. ValueError when it is damaged."""
    with open(path, "rb") as src, open(out, "wb") as dst:
        def read(n):
            data = src.read(n)
            if len(data) != n:
                raise ValueError("the sparse image is cut short")
            return data
        magic, major, _, header, chunk_header, block, total, chunks, _ = HEADER.unpack(read(HEADER.size))
        if magic != SPARSE_MAGIC or major != 1 or header != HEADER.size or chunk_header != CHUNK_HDR.size or block != BLOCK:
            raise ValueError("not a sparse image this tool knows")
        done = 0
        for _ in range(chunks):
            kind, _, count, size = CHUNK_HDR.unpack(read(CHUNK_HDR.size))
            size -= CHUNK_HDR.size
            if kind == RAW and size == count * BLOCK:
                while size:
                    dst.write(read(min(size, 1 << 22)))
                    size -= min(size, 1 << 22)
            elif kind == FILL and size == 4:
                value = read(4)
                if value == bytes(4):
                    dst.seek(count * BLOCK, os.SEEK_CUR)
                else:
                    for _ in range(count):
                        dst.write(value * (BLOCK // 4))
            elif kind == DONT_CARE and not size:
                dst.seek(count * BLOCK, os.SEEK_CUR)
            elif kind == CRC32 and size == 4 and not count:
                read(4)
            else:
                raise ValueError("a damaged part in the sparse image")
            done += count
        if done != total:
            raise ValueError("the sparse image does not add up")
        dst.truncate(total * BLOCK)
