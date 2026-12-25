#!/usr/bin/env python3
"""Write the speaker amplifier's register table out of Lenovo's own app.

The Smart Display 8's amplifier (TI TAS5825M) keeps nothing without power.
Lenovo's app sets it up at every boot from a table compiled into the app.
This reads that table and writes it as pairs of bytes, register and value,
in the order the app writes them. amber-amp writes them at boot.

usage: scripts/extract-amber-amp.py <app.apk> <output>
"""
import struct
import sys
import zipfile

CLASS = "Lcom/google/android/things/sparrow/oemcustom/audio/AmpSetupValues;"


def decode(code: bytes):
    """The table a class initializer builds: [(register, value), ...]."""
    u = struct.unpack(f"<{len(code) // 2}H", code[:len(code) // 2 * 2])
    regs, rows, size, at = {}, {}, None, 0
    signed = lambda value, bits: value - (1 << bits) if value >> (bits - 1) else value
    while True:
        op, high = u[at] & 0xFF, u[at] >> 8
        if op == 0x00:                                   # nop
            at += 1
        elif op == 0x12:                                 # const/4
            regs[high & 15] = signed(high >> 4, 4)
            at += 1
        elif op == 0x13:                                 # const/16
            regs[high] = signed(u[at + 1], 16)
            at += 2
        elif op == 0x23:                                 # new-array
            regs[high & 15] = [None] * regs[high >> 4]
            at += 2
        elif op == 0x26:                                 # fill-array-data
            data = at + signed(u[at + 1] | u[at + 2] << 16, 32)
            if u[data] != 0x0300 or u[data + 1] != 2:
                raise ValueError(f"unknown array data at {data}")
            count = u[data + 2] | u[data + 3] << 16
            if count != len(regs[high]):
                raise ValueError(f"array of {len(regs[high])} filled with {count} values")
            regs[high][:] = u[data + 4:data + 4 + count]
            at += 3
        elif op == 0x4D:                                 # aput-object
            array, index = regs[u[at + 1] & 0xFF], regs[u[at + 1] >> 8]
            array[index] = regs[high]
            at += 2
        elif op == 0x69:                                 # sput-object
            size, rows = len(regs[high]), regs[high]
            at += 2
        elif op == 0x0E:                                 # return-void
            break
        else:
            raise ValueError(f"unknown instruction {op:#04x} at {at}")
    if not size:
        raise ValueError("no table")
    for index, row in enumerate(rows):
        if row is None or len(row) != 2 or any(v is None or v > 0xFF for v in row):
            raise ValueError(f"row {index} is not a register and a value: {row}")
    return [tuple(row) for row in rows]


def pack(pairs) -> bytes:
    return bytes(value for pair in pairs for value in pair)


def class_initializer(dex: bytes) -> bytes:
    """The bytecode of CLASS's <clinit>."""
    def uleb(at):
        result = shift = 0
        while True:
            byte = dex[at]
            at += 1
            result |= (byte & 0x7F) << shift
            shift += 7
            if not byte & 0x80:
                return result, at

    header = struct.unpack_from("<20I", dex, 32)
    string_ids, type_ids, method_ids, class_count, class_defs = (
        header[7], header[9], header[15], header[16], header[17])

    def string(index):
        _, at = uleb(struct.unpack_from("<I", dex, string_ids + 4 * index)[0])
        return dex[at:dex.index(b"\0", at)].decode("utf-8", "replace")

    for i in range(class_count):
        definition = struct.unpack_from("<8I", dex, class_defs + 32 * i)
        if string(struct.unpack_from("<I", dex, type_ids + 4 * definition[0])[0]) != CLASS:
            continue
        at, counts = definition[6], []
        for _ in range(4):
            count, at = uleb(at)
            counts.append(count)
        for _ in range(2 * (counts[0] + counts[1])):
            _, at = uleb(at)
        method = 0
        for _ in range(counts[2]):
            step, at = uleb(at)
            _, at = uleb(at)
            code, at = uleb(at)
            method += step
            if string(struct.unpack_from("<HHI", dex, method_ids + 8 * method)[2]) == "<clinit>":
                length = struct.unpack_from("<I", dex, code + 12)[0]
                return dex[code + 16:code + 16 + 2 * length]
    raise ValueError(f"no {CLASS} in this app")


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with zipfile.ZipFile(sys.argv[1]) as apk:
        table = decode(class_initializer(apk.read("classes.dex")))
    with open(sys.argv[2], "wb") as out:
        out.write(pack(table))
    print(f"{len(table)} amplifier registers")


if __name__ == "__main__":
    main()
