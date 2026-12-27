"""Errors in words."""
import errno
from types import SimpleNamespace

import pytest

from lenlin_clock import downloads
from lenlin_clock.engine import explain


def test_a_full_disk_says_how_full_and_where(tmp_path, monkeypatch):
    monkeypatch.setattr(downloads.shutil, "disk_usage", lambda p: SimpleNamespace(free=1536 << 20))
    with pytest.raises(downloads.DiskTooFull) as e:
        downloads.require_free_space(tmp_path / "work", 6 << 30)
    told = explain(e.value)
    assert "1.5 GB" in told.what and str(tmp_path) in told.what and "6 GB" in told.action


def test_a_disk_that_fills_up_on_the_way():
    assert "full" in explain(OSError(errno.ENOSPC, "No space left on device")).what
