"""lenlin repartition writes nothing on another model, also one with the same partitions and screen."""
import pytest

from tests.display import Display

GO = {"Type repartition": "repartition"}


@pytest.mark.parametrize("answers", [GO, {**GO, "type erase": "erase"}])
@pytest.mark.parametrize("slot", "ab")
def test_another_model_is_refused_before_anything_is_written(setup, answers, slot):
    d = Display("lineage", slot=slot)
    d.hash = "the 10-inch one"
    before, parts = list(d.table), dict(d.parts)
    ctx = setup(d, answers, command="repartition")
    assert ctx.code == 1 and "8-inch" in ctx.ui.text and "Nothing was changed" in ctx.ui.text
    assert d.table == before and d.parts == parts and not d.erased and d.forbidden == []
    d.sleep(60)
    assert d.running() == "2026.11.1" and d.mode.name == "ADB", "LineageOS starts again by itself"


def test_a_model_that_does_not_say_what_it_is_is_refused_too(setup):
    d = Display("lineage")
    d.hash = ""
    before = list(d.table)
    ctx = setup(d, GO, command="repartition")
    assert ctx.code == 1 and d.table == before and not d.erased


def test_the_8_inch_display_goes_on(setup):
    d = Display("lineage")
    ctx = setup(d, GO, command="repartition")
    assert ctx.code == 0 and d.data == "the owner's", ctx.ui.text


def test_one_that_was_caught_by_the_old_version_is_not_told_that_nothing_changed(setup, monkeypatch):
    from lenlin import repartition
    d = Display("lineage")
    monkeypatch.setattr(repartition.ModelStep, "run", lambda self, ctx: None)
    d.hash = "the 10-inch one"
    ctx = setup(d, GO, command="repartition")
    assert ctx.code == 1 and "Nothing was changed" not in ctx.ui.text and "partitions were changed" in ctx.ui.text
