"""The copy of Lenovo's system: whole, resumable, and never taken from another display."""
from pathlib import Path

import pytest

from lenlin import backup
from tests.gpt import make

LAYOUT = [("persist", 40, 47), ("devinfo", 48, 55), ("system_a", 56, 71), ("userdata", 72, 200)]


class Reader:
    def __init__(self):
        self.table = make(LAYOUT)[0]
        self.names: list = []

    def dump_gpt(self, folder):
        (Path(folder) / backup.GPT_FILE).write_bytes(self.table)

    def read(self, names, folder):
        for name in names:
            self.names.append(name)
            first, last = next((f, l) for n, f, l in LAYOUT if n == name)
            (folder / f"{name}.bin").write_bytes(name.encode().ljust((last - first + 1) * 512, b"\0"))


@pytest.fixture
def ctx(tmp_path):
    from tests.display import Display, context
    return context(Display(), tmp_path)


def test_everything_but_user_data_is_copied_and_checked(ctx, tmp_path):
    reader, out = Reader(), tmp_path / "copy"
    backup.backup(ctx, out, reader)
    assert sorted(reader.names) == ["devinfo", "persist", "system_a"]
    assert backup.verify_backup(out) == []
    (out / "partitions/persist.bin").write_bytes(b"x" * 4096)
    assert any("persist" in p for p in backup.verify_backup(out))
    (out / "partitions/devinfo.bin").unlink()
    assert any("devinfo" in p for p in backup.verify_backup(out))


def test_a_second_run_reads_only_what_is_missing(ctx, tmp_path):
    out = tmp_path / "copy"
    backup.backup(ctx, out, Reader())
    (out / "partitions/system_a.bin").write_bytes(b"half")
    reader = Reader()
    backup.backup(ctx, out, reader)
    assert reader.names == ["system_a"] and backup.verify_backup(out) == []


def test_a_copy_of_another_display_is_never_mixed(ctx, tmp_path):
    out = tmp_path / "copy"
    backup.backup(ctx, out, Reader())
    other = Reader()
    other.table = make(LAYOUT[:-1])[0]
    with pytest.raises(backup.BackupMismatch):
        backup.backup(ctx, out, other)
    assert other.names == []
