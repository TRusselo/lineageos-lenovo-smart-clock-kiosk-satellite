"""More space with the owner's apps and settings kept: copied to this computer and put back."""
import pytest

from tests.display import Display
from tests.test_faults import BIG
from tests.test_flow import finished, writes

MORE = {"Type repartition": "repartition"}


def more_space(setup, d, answers=None, **how):
    return setup(d, {**MORE, **(answers or {})}, command="repartition", **how)


def test_everything_is_kept(setup):
    from lenlin import table
    d = Display("lineage", **BIG)
    d.props["persist.sys.timezone"] = "Europe/Paris"
    ctx = more_space(setup, d)
    finished(ctx, d)
    assert table.is_done(*d.table) == "a" and d.erased
    assert d.data == "the owner's" and d.kiosk and d.owner and d.props["persist.sys.timezone"] == "Europe/Paris"
    assert not any(w in q for q in ctx.ui.asked for w in ("Wi-Fi", "Fixed address", "F-Droid", "file"))
    assert "Import your exported settings" not in ctx.ui.text
    clear = next(c for c in ctx.runner.log if "-delete" in c)
    assert ">/dev/null 2>&1" in clear         # it names every file, and the log may end up in a report
    copy = ctx.paths.data / "data.tar"
    assert copy.exists() and str(ctx.paths.data) in ctx.ui.text and "passwords" in ctx.ui.text


def test_a_fresh_start_is_still_possible(setup):
    d = Display("lineage", **BIG)
    ctx = more_space(setup, d, {"type erase": "erase"})
    finished(ctx, d)
    assert d.data == "fresh" and any("Wi-Fi name" in q for q in ctx.ui.asked)
    assert not (ctx.paths.data / "data.tar").exists()


def test_a_tablet_keeps_its_data_and_stays_one(setup):
    d = Display("lineage", **BIG)
    d.kiosk = d.owner = False
    d.props["persist.echo.ks_install"] = "0"
    ctx = more_space(setup, d)
    finished(ctx, d)
    assert d.data == "the owner's" and not d.kiosk and d.props["persist.echo.ks_install"] == "0"


def test_encrypted_storage_is_not_offered(setup):
    d = Display("lineage", **BIG)
    d.crypto = "encrypted"
    ctx = more_space(setup, d)
    finished(ctx, d)
    assert d.data == "fresh" and not any("type erase" in q for q in ctx.ui.asked)


def test_nothing_is_erased_when_the_copy_is_not_whole(setup, monkeypatch):
    from tests import display
    d = Display("lineage", **BIG)
    whole = d.stream
    monkeypatch.setattr(d, "stream", lambda args, save, feed, garbled: whole(args, save, feed, True))
    ctx = more_space(setup, d)
    assert ctx.code == 1 and not d.erased and writes(ctx) == [] and d.data == "the owner's" and not d.stopped
    assert display.MINE and "not whole" in ctx.ui.text


def test_a_damaged_copy_is_never_put_back(setup):
    d = Display("lineage", **BIG)
    start = d.start

    def spoil(*a, **k):
        if d.erased and d.data == "fresh":
            copy = d.copy.with_name("data.tar")
            copy.write_bytes(copy.read_bytes()[:-1] + b"x")
        return start(*a, **k)
    from pathlib import Path
    stream = d.stream

    def remember(args, save, feed, garbled):
        d.copy = Path(save or feed)
        return stream(args, save, feed, garbled)
    d.stream, d.start = remember, spoil
    ctx = more_space(setup, d)
    finished(ctx, d)
    assert d.data == "fresh" and "could not be put back" in ctx.ui.text


def test_data_that_does_not_start_ends_in_a_fresh_start(setup):
    d = Display("lineage", **BIG)
    d.bad_data = True
    ctx = more_space(setup, d)
    finished(ctx, d)
    assert d.data == "fresh" and "could not be put back" in ctx.ui.text and d.kiosk and d.owner
    assert (ctx.paths.data / "data.tar").exists()


def test_a_newer_system_than_the_download_keeps_its_data(setup):
    d = Display("lineage", **BIG)
    d.parts = {k: "2027.01.1" if v == "2026.11.1" else v for k, v in d.parts.items()}
    ctx = more_space(setup, d)
    assert ctx.code != 0 and not d.erased and "newer" in ctx.ui.text


def test_a_refused_table_changes_nothing(setup):
    from lenlin import table
    from tests.gpt import make
    d = Display("lineage")
    d.table = list(make([(n, f, l + 8 if n == "limits" else l)
                         for n, f, l in table.LAYOUTS["userdata in the middle"].old]))
    ctx = more_space(setup, d)
    assert ctx.code == 0 and not d.erased and writes(ctx) == [] and d.data == "the owner's" and not d.stopped
