"""A copy of Lenovo's system over EDL, the only way back to it.

Reads every partition except userdata (about 2.5 GB). Device-specific
partitions come first, so even a cut-short run keeps the irreplaceable ones.
A rerun keeps every file already read in full. The backup holds unit-specific
data (persist, modemst, devinfo, keymaster) and must never be shared.

The old project's `lhk restore` puts it back, on the display it came from only.
"""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

from lenlin.firmware import gpt_signature, read_gpt

SECTOR = 512
PRIORITY = ["vbmeta_a", "vbmeta_b", "devinfo", "factory", "factory_bootloader", "keystore",
            "config", "oem_bootloader_a", "oem_bootloader_b", "keymaster_a", "keymaster_b",
            "cmnlib_a", "cmnlib_b", "limits", "dip", "syscfg", "mcfg", "apdp", "msadp", "dpo",
            "dsp_a", "dsp_b"]
SKIP = {"userdata"}
GPT_FILE = "gpt_main0.bin"


class BackupMismatch(Exception):
    pass


def _expected(parts_dir: Path) -> dict[str, int]:
    return {p.name: p.sectors * SECTOR for p in read_gpt(parts_dir / GPT_FILE) if p.name not in SKIP}


def missing(parts_dir: Path) -> list[str]:
    exp = _expected(parts_dir)
    todo = [n for n, size in exp.items()
            if not (parts_dir / f"{n}.bin").exists() or (parts_dir / f"{n}.bin").stat().st_size != size]
    return sorted(todo, key=lambda n: (PRIORITY.index(n) if n in PRIORITY else len(PRIORITY), list(exp).index(n)))


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def backup(ctx, out: Path, edl) -> None:
    parts = Path(out) / "partitions"
    parts.mkdir(parents=True, exist_ok=True)
    if not (parts / GPT_FILE).exists():
        edl.dump_gpt(parts)
    else:
        _require_same_display(edl, parts, "The copy in this folder is of another display. "
                                          "Move the folder lenovo-system somewhere else.")
    todo = missing(parts)
    if todo:
        with ctx.ui.busy("Copying Lenovo's system") as job:
            for i, name in enumerate(todo, 1):
                job.note(f"{i} of {len(todo)}: {name}", i - 1, len(todo))
                edl.read([name], parts)
            job.done(f"Copied {len(todo)} parts")
    left = missing(parts)
    if left:
        raise BackupMismatch(f"The copy is not complete, still missing: {', '.join(left)}.")
    lines = [f"{_sha(f)}  {f.name}" for f in sorted(parts.glob("*.bin"))]
    (Path(out) / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    ctx.ui.keep(f"Lenovo's system is copied to {out}. Keep it private: it holds data that only this display has.")


def _require_same_display(edl, parts: Path, message: str) -> None:
    """The display's disk GUID and partition layout must match the backup's.
    A/B slot bits and CRCs are ignored: they change on every boot and slot switch."""
    with tempfile.TemporaryDirectory() as tmp:
        edl.dump_gpt(tmp)
        if gpt_signature(Path(tmp) / GPT_FILE) != gpt_signature(parts / GPT_FILE):
            raise BackupMismatch(message)


def verify_backup(out: Path) -> list[str]:
    out = Path(out)
    parts = out / "partitions"
    sums = out / "SHA256SUMS"
    if not (parts / GPT_FILE).exists():
        return [f"no {GPT_FILE} in {parts}"]
    if not sums.exists():
        return ["no SHA256SUMS: the backup never finished"]
    problems = [f"{n} is missing or the wrong size" for n in missing(parts)]
    for line in sums.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, name = line.split(None, 1)
        f = parts / name.strip()
        if f.exists() and _sha(f) != digest:
            problems.append(f"{f.stem} doesn't match its checksum")
    return problems
