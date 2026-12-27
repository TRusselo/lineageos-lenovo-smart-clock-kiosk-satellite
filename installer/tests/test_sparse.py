"""Images in pieces the bootloader takes, from raw and from sparse files."""
import os
import struct

import pytest

from lenlin_clock import sparse

BLOCK = 4096


def put_together(pieces, size):
    """What the pieces leave on the partition, one after another."""
    disk = bytearray(b"\xee" * size)
    for piece in pieces:
        data = open(piece, "rb").read()
        total, count = struct.unpack("<II", data[16:24])
        assert total * BLOCK == size
        at, block = 28, 0
        for _ in range(count):
            kind, _, n, length = struct.unpack("<HHII", data[at:at + 12])
            body = data[at + 12:at + length]
            if kind == sparse.RAW:
                disk[block * BLOCK:(block + n) * BLOCK] = body
            elif kind == sparse.FILL:
                disk[block * BLOCK:(block + n) * BLOCK] = body * (n * BLOCK // 4)
            at, block = at + length, block + n
        assert block == total
    return bytes(disk)


@pytest.fixture
def raw(tmp_path):
    data = b"".join([os.urandom(BLOCK * 5), bytes(BLOCK * 20), b"abcd" * (BLOCK // 4) * 3, os.urandom(BLOCK * 9), bytes(BLOCK * 3)])
    path = tmp_path / "system.img"
    path.write_bytes(data)
    return path, data


def test_every_byte_is_written_also_the_zeros(raw, tmp_path):
    path, data = raw
    pieces = sparse.write_pieces(path, tmp_path / "piece", BLOCK * 6)
    assert len(pieces) > 1 and all(os.path.getsize(p) <= BLOCK * 6 for p in pieces)
    assert put_together(pieces, len(data)) == data


def test_a_sparse_image_becomes_the_raw_one(raw, tmp_path):
    path, data = raw
    [whole] = sparse.write_pieces(path, tmp_path / "whole", 1 << 30)
    assert sparse.is_sparse(whole) and not sparse.is_sparse(path)
    sparse.expand(whole, tmp_path / "again.img")
    assert (tmp_path / "again.img").read_bytes() == data


def test_what_a_sparse_image_leaves_out_becomes_zeros(tmp_path):
    chunk = struct.pack("<HHII", sparse.DONT_CARE, 0, 4, 12)
    (tmp_path / "a").write_bytes(sparse.HEADER.pack(sparse.SPARSE_MAGIC, 1, 0, 28, 12, BLOCK, 4, 1, 0) + chunk)
    sparse.expand(tmp_path / "a", tmp_path / "b")
    assert (tmp_path / "b").read_bytes() == bytes(4 * BLOCK)


@pytest.mark.parametrize("damage", [lambda d: d[:-10], lambda d: d[:16] + b"\xff" + d[17:]])
def test_a_damaged_sparse_image_is_refused(raw, tmp_path, damage):
    [whole] = sparse.write_pieces(raw[0], tmp_path / "whole", 1 << 30)
    data = open(whole, "rb").read()
    open(whole, "wb").write(damage(data))
    with pytest.raises(ValueError):
        sparse.expand(whole, tmp_path / "again.img")
