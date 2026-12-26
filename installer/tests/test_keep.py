"""More space with the owner's apps and settings kept: copied to this computer and put back."""
import pytest

from tests.display import Display
from tests.test_faults import BIG
from tests.test_flow import finished, writes

MORE = {"Type repartition": "repartition"}


def more_space(setup, d, answers=None, **how):
    return setup(d, {**MORE, **(answers or {})}, command="repartition", **how)


def copies(ctx):
    return sorted(ctx.paths.data.glob("*.tar"))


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
    assert len(copies(ctx)) == 1 and str(ctx.paths.data) in ctx.ui.text and "passwords" in ctx.ui.text


def test_a_full_disk_does_not_count_as_a_half_written_display(setup, monkeypatch):
    from lenlin import keep
    d = Display("lineage", **BIG)

    def full(*a):
        raise OSError(28, "No space left on device")
    with monkeypatch.context() as m:
        m.setattr(keep, "_to_text", full)
        ctx = more_space(setup, d)
    assert ctx.code == 1 and ctx.state.get("putback") is None
    ctx = more_space(setup, d)
    finished(ctx, d)
    assert d.data == "the owner's"


def test_only_the_copy_stays_on_the_computer(setup):
    """The text it travels as holds the same passwords."""
    d = Display("lineage", **BIG)
    ctx = more_space(setup, d)
    finished(ctx, d)
    assert [f.suffix for f in ctx.paths.data.iterdir()] == [".tar"]


def test_a_copy_that_is_not_whole_says_how_much_there_is(setup, monkeypatch):
    d = Display("lineage", **BIG)
    whole = d.stream
    monkeypatch.setattr(d, "stream", lambda args, save, feed, garbled: whole(args, save, feed, True))
    ctx = more_space(setup, d)
    assert "2 of 4 files" in ctx.ui.text and not (ctx.paths.data / "data.text").exists()


def test_text_that_was_changed_on_the_way_is_not_a_copy(tmp_path):
    from lenlin.keep import _from_text
    (tmp_path / "t").write_bytes(b"QUJD\r\nREVG")
    assert not _from_text(tmp_path / "t", tmp_path / "out")


@pytest.mark.parametrize("size", [0, 1, 2, 3, (3 << 20) - 1, 3 << 20, (3 << 20) + 1])
def test_every_size_travels_as_text_and_back(tmp_path, size):
    import os
    from lenlin.keep import _from_text, _to_text
    a, b, c = (tmp_path / n for n in "abc")
    a.write_bytes(os.urandom(size))
    _to_text(a, b)
    assert not set(b.read_bytes()) & set(b"\r\n\x1a")
    assert _from_text(b, c) and c.read_bytes() == a.read_bytes()


def test_a_fresh_start_is_still_possible(setup):
    d = Display("lineage", **BIG)
    ctx = more_space(setup, d, {"type erase": "erase"})
    finished(ctx, d)
    assert d.data == "fresh" and any("Wi-Fi name" in q for q in ctx.ui.asked)
    assert not copies(ctx)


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
            copy = next(d.copy.parent.glob("*.tar"))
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


def test_data_that_does_not_start_is_erased_only_with_a_word(setup):
    d = Display("lineage", **BIG)
    d.bad_data = True
    ctx = more_space(setup, d)
    assert ctx.code == 1 and erases(ctx) == 1 and d.data == "the owner's"
    ctx = more_space(setup, d, {"Type fresh": "fresh"})
    finished(ctx, d)
    assert d.data == "fresh" and "could not be put back" in ctx.ui.text and d.kiosk and d.owner
    assert copies(ctx)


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


def test_a_second_run_never_replaces_the_first_copy(setup):
    d = Display("lineage", **BIG)
    d.bad_data = True
    first = copies(more_space(setup, d, {"Type fresh": "fresh"}))
    before = first[0].read_bytes()
    d.data, d.bad_data = "the owner's", False       # what they have by now, and it runs
    ctx = more_space(setup, d)
    assert ctx.code == 0 and first[0].read_bytes() == before and len(copies(ctx)) == 2


def struck(setup, d, seen, kind="cable_out", times=1):
    """Something goes wrong at the commands that `seen` picks, so many times."""
    from tests import display
    left, run = [times], display.Runner.run

    def go(self, args, **k):
        if left[0] and seen([str(a) for a in args], k):
            left[0] -= 1
            d.plugged = False
        return run(self, args, **k)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(display.Runner, "run", go)
        ctx = more_space(setup, d)
    return ctx


def erases(ctx):
    return writes(ctx).count("erase userdata")


def test_a_cable_that_moves_is_not_the_datas_fault(setup):
    d = Display("lineage", **BIG)
    ctx = struck(setup, d, lambda a, k: any("tar -x" in w for w in a), times=2)
    if ctx.code:
        d.plugged = True
        ctx = more_space(setup, d)
    finished(ctx, d)
    assert d.data == "the owner's" and "could not be put back" not in ctx.ui.text


def test_data_that_is_back_is_never_erased_again(setup):
    d = Display("lineage", **BIG)
    ctx = struck(setup, d, lambda a, k: d.erased and d.data == "the owner's" and not d.stopped and d.mode.name == "ADB"
                 and "echo_service wifi status" in a)
    finished(ctx, d)
    assert erases(ctx) == 1 and d.data == "the owner's"


class Away(BaseException):
    """The computer sees no more of the display, and the tool is closed."""


def test_a_run_that_ended_during_the_start_leaves_newer_data_alone(setup):
    """The owner unplugs the display while it starts, uses it for a week, and runs the tool again."""
    d = Display("lineage", **BIG)
    start = d.start

    def away(*a, **k):
        start(*a, **k)
        if d.erased and d.data == "the owner's":
            raise Away
    d.start = away
    with pytest.raises(Away):
        more_space(setup, d)
    d.start = start
    ctx = more_space(setup, d)
    finished(ctx, d)
    assert d.data == "the owner's" and not any("tar -x" in c for c in ctx.runner.log) and erases(ctx) == 0


def test_the_way_back_is_tried_before_anything_is_erased(setup):
    d = Display("lineage", **BIG)
    d.changes_streams = True        # an adb that alters what it carries to the display
    ctx = more_space(setup, d)
    assert ctx.code == 1 and not d.erased and writes(ctx) == [] and "Nothing was erased" in ctx.ui.text
