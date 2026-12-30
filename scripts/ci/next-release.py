#!/usr/bin/env python3
"""Give CHANGELOG-cube.md its next release, or print a release's notes.

usage: scripts/ci/next-release.py release <new upstream tag or ""> <upstream tag that was in before>
       scripts/ci/next-release.py notes

A release has the number of the upstream release in it and -r with a count of
the builds of it here: 2026.12.8-r1, 2026.12.8-r2, then 2026.12.9-r1. The r
is for Home Assistant, which puts a plain -10 before -9. A build that was not
published keeps its number too: a clock may run it.

Upstream's changes come from its changelog of the Echo Show 8 (1st gen), crown.
"""
import datetime
import os
import re
import sys
from pathlib import Path

CHANGELOG = Path("CHANGELOG-cube.md")
UPSTREAM = "https://github.com/jxlarrea/lineageos-echo-kiosk-satellite"


def entries(text: str):
    """(release, section, entry) for every entry of an upstream changelog."""
    for part in re.split(r"^## ", text, flags=re.M)[1:]:
        for section in re.split(r"^### ", part, flags=re.M)[1:]:
            for entry in re.findall(r"^- (.*(?:\n(?!- |#).+)*)", section, re.M):
                yield part.split()[0], section.split("\n")[0].strip(), entry


def title(entry: str) -> str:
    bold = re.match(r"\*\*(.+?)\*\*", entry)
    return (bold[1] if bold else entry.split(". ")[0]).strip(" .")


def issues(entry: str) -> set:
    return set(re.findall(r"/(?:issues|pull)/\d+", entry))


def upstream_changes(crown: str, athena: str, old: str, new: str) -> str:
    """What crown's releases after old, up to new, changed. The Echo Show 8 (2nd gen), athena, has another chip, so
    what both have is not about Amazon's hardware and is in this image too. The rest is only named."""
    def number(tag):
        return tuple(int(n) for n in re.findall(r"\d+", tag))
    shared = [(title(e).lower(), issues(e)) for _, _, e in entries(athena)]
    taken, left = [], []
    for release_, section, entry in entries(crown):
        if not number(old) < number(release_) <= number(new) or re.search(r"\bguides?\b", title(entry)):
            continue
        if any(title(entry).lower() == name or issues(entry) & numbers for name, numbers in shared):
            text = re.sub(r"(?<!Echo )\bShow\b", "clock", entry)
            text = re.sub(r"\]\((?!https?:|#)", f"]({UPSTREAM}/blob/main/", text)
            taken.append(f"- {section}: {text}\n")
        else:
            left.append(title(entry))
    if left:
        taken = taken or ["- Nothing in it changes this clock.\n"]
        taken.append(f"- Left out, as they are for the Echo Show 8 itself: {'; '.join(left)}.\n")
    return "".join(taken) or "- Nothing in it changes this clock.\n"


def built(folder: str) -> list:
    """The numbers of the builds the pipeline has kept, published or not."""
    return [path.name for path in Path(folder, "cube").glob("*-r*")] if folder else []


def release(text: str, date: str, upstream: str, new: bool, changes: str = "", built: list = ()):
    """upstream is the release that is in, new says whether this release brings it."""
    base = upstream.rpartition("-")[2]
    if not re.fullmatch(r"\d+\.\d+\.\d+", base):
        raise ValueError(f"no upstream release to number after: {upstream!r}")
    used = [int(n) for n in re.findall(rf"^## {re.escape(base)}-r(\d+) ", text, re.M)]
    used += [int(m[1]) for m in (re.fullmatch(rf"{re.escape(base)}-r(\d+)", name) for name in built) if m]
    number = f"{base}-r{max(used, default=0) + 1}"
    heading = f"## {number} - {date}\n"
    if new:
        heading += (f"\n### From upstream's [{upstream}]({UPSTREAM}/releases/tag/{upstream})\n"
                    + (changes or "- Everything in it that applies to the Lenovo Smart Clock.\n"))
    if re.search(r"^## Unreleased\n", text, re.M):
        return re.sub(r"^## Unreleased\n", lambda _: heading, text, count=1, flags=re.M), number
    first = re.search(r"^## ", text, re.M)
    at = first.start() if first else len(text)
    return text[:at] + heading + "\n" + text[at:], number


def notes(text: str) -> str:
    """The newest release's part of the changelog, without its heading."""
    return re.split(r"^## .*\n", text, flags=re.M)[1].strip() + "\n"


def main() -> None:
    if sys.argv[1:] == ["notes"]:
        print(notes(CHANGELOG.read_text()), end="")
    elif len(sys.argv) == 4 and sys.argv[1] == "release":
        tag, old = sys.argv[2:]
        changes = ""
        if tag and old:
            crown, athena = (Path(f"CHANGELOG-{name}.md") for name in ("crown", "athena"))
            if crown.exists() and athena.exists():
                changes = upstream_changes(crown.read_text(), athena.read_text(), old, tag)
        text, number = release(CHANGELOG.read_text(), datetime.date.today().isoformat(), tag or old, bool(tag), changes,
                               built(os.environ.get("RELEASES", "")))
        CHANGELOG.write_text(text)
        print(number)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
