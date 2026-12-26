"""One thing goes wrong, at every command of a run. The run must finish by itself or end in words, and
a second run must always bring the display to LineageOS."""
import pytest

from lenlin import table
from tests.display import Display

KINDS = ("cable_out", "power_cut", "timeout", "garbage", "disk_full", "blocked", "computer_slept", "other_device",
         "wrong_mode")
RUNS = {"stock": ("stock", {}), "first": ("first", {}), "repartition": ("first", {"Type repartition": "repartition"}),
        "tablet": ("first", {}), "more space": ("lineage", {"Type repartition": "repartition"})}
BIG = {"layout": "userdata at the end", "chip": 7634944}       # the kitchen display


def display(name):
    return Display(RUNS[name][0], **(BIG if name == "more space" else {}))


def command(name):
    return "repartition" if name == "more space" else "setup"


def argv(name):
    return ["--no-kiosk"] if name == "tablet" else []


PARTS = 6       # so that they can run next to each other


@pytest.mark.parametrize("part", range(PARTS))
@pytest.mark.parametrize("name", RUNS)
@pytest.mark.parametrize("fault", KINDS)
def test_every_fault_at_every_command(setup, name, fault, part):
    answers = RUNS[name][1]
    how = {"argv": argv(name), "command": command(name)}
    total = setup(display(name), answers, folder="count", **how).runner.count
    bad = []
    for at in range(1 + part, total + 1, PARTS):
        d = display(name)
        ctx = setup(d, answers, fault, at, folder=f"at{at}", **how)
        first = ctx.code
        if first != 0:
            d.plugged, d.phone = True, False
            ctx = setup(d, answers, folder=f"at{at}", **how)
        text = ctx.ui.text
        if len(bad) == 2:
            break
        what = [w for w, wrong in (("did not finish", ctx.code != 0), ("wrote what it must not", d.forbidden),
                                   ("wrong system", d.running() != "2026.12.1"),
                                   ("no more space", bool(answers) and not table.is_done(*d.table)),
                                   ("lost their data", name == "more space" and d.data != "the owner's"
                                    and "could not be put back" not in text),
                                   ("Traceback", "Traceback" in text)) if wrong]
        if what:
            bad.append((at, first, what, d.forbidden, text[-300:]))
    assert not bad, f"{len(bad)} of {total}: {bad[:3]}"


