#!/usr/bin/env python3
"""Sign a whole zip the way Android's RecoverySystem.verifyPackage wants it.

usage: scripts/sign-whole-zip.py <zip> <private key> <certificate>

The signature covers the file up to its comment and is kept in that comment,
as signapk -w does: some words, the signature, and six bytes that say where it
starts and how long the comment is. LineageOS's Updater checks it against the
certificate in /system/etc/security/otacerts.zip. A zip that already has one
is left as it is.
"""
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

WORDS = b"signed by SignApk\0"
END = b"PK\5\6"


def main() -> None:
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    image, key, certificate = map(Path, sys.argv[1:])
    size = image.stat().st_size
    with image.open("rb") as f:
        f.seek(-6, os.SEEK_END)
        if struct.unpack("<3H", f.read(6))[1] == 0xFFFF:
            print("The zip is already signed as a whole")
            return
        f.seek(-22, os.SEEK_END)
        tail = f.read(22)
    if tail[:4] != END or tail[-2:] != b"\0\0":
        sys.exit("ERROR: the zip has a comment or is damaged")
    with tempfile.TemporaryDirectory(dir=str(image.resolve().parent)) as folder:
        signature = Path(folder) / "signature"
        signing = subprocess.Popen(
            ["openssl", "cms", "-sign", "-binary", "-noattr", "-md", "sha256", "-outform", "DER", "-signer", str(certificate),
             "-inkey", str(key), "-out", str(signature)], stdin=subprocess.PIPE)
        with image.open("rb") as f:
            left = size - 2
            while left:
                data = f.read(min(left, 1 << 20))
                signing.stdin.write(data)
                left -= len(data)
        signing.stdin.close()
        if signing.wait():
            sys.exit("ERROR: openssl could not sign the zip")
        body = signature.read_bytes()
    total = len(WORDS) + len(body) + 6
    comment = WORDS + body + struct.pack("<3H", len(body) + 6, 0xFFFF, total)
    if END in comment:
        sys.exit("ERROR: the signature looks like the end of a zip. Sign again")
    with image.open("r+b") as f:
        f.seek(size - 2)
        f.write(struct.pack("<H", total) + comment)
    print("Signed the whole zip")


if __name__ == "__main__":
    main()
