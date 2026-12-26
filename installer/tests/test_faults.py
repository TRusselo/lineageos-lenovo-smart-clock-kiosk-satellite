"""One thing goes wrong, at every command of a run. The run must finish by itself or end in words, and
a second run must always bring the display to LineageOS."""
import pytest

from tests.display import Display

KINDS = ("cable_out", "power_cut", "timeout", "garbage", "disk_full", "blocked", "computer_slept", "other_device",
         "wrong_mode")
RUNS = {"stock": ("stock", {}), "first": ("first", {}), "repartition": ("first", {"Type repartition": "repartition"}),
        "tablet": ("first", {})}


def argv(name):
    return ["--no-kiosk"] if name == "tablet" else []


PARTS = 6       # so that they can run next to each other


@pytest.mark.parametrize("part", range(PARTS))
@pytest.mark.parametrize("name", RUNS)
@pytest.mark.parametrize("fault", KINDS)
def test_every_fault_at_every_command(setup, name, fault, part):
    start, answers = RUNS[name]
    total = setup(Display(start), answers, argv=argv(name), folder="count").runner.count
    bad = []
    for at in range(1 + part, total + 1, PARTS):
        d = Display(start)
        ctx = setup(d, answers, fault, at, argv(name), folder=f"at{at}")
        first = ctx.code
        if first != 0:
            d.plugged, d.phone = True, False
            ctx = setup(d, answers, argv=argv(name), folder=f"at{at}")
        text = ctx.ui.text
        if len(bad) == 2:
            break
        what = [w for w, wrong in (("did not finish", ctx.code != 0), ("wrote what it must not", d.forbidden),
                                   ("wrong system", d.running() != "2026.12.1"),
                                   ("Traceback", "Traceback" in text)) if wrong]
        if what:
            bad.append((at, first, what, d.forbidden, text[-300:]))
    assert not bad, f"{len(bad)} of {total}: {bad[:3]}"


