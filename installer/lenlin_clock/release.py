"""The newest LineageOS release for the clock, checked before anything uses it."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import shutil
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path

import requests

from lenlin_clock import REPO, downloads, sparse
from lenlin_clock.engine import Stop, Trouble

API = f"https://api.github.com/repos/{REPO}/releases?per_page=100"
# Image -> the size of its partition. They are the same on every clock.
SIZES = {"boot": 33554432, "vendor": 67108864, "vbmeta": 65536, "system": 536870912, "oem": 524288000}
IMAGES = tuple(SIZES)
SHA256_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


@dataclass
class Release:
    tag: str
    zip_url: str
    sig_url: str
    size: int

    @property
    def version(self) -> str:
        return self.tag.removeprefix("cube-")


def _read_json(url: str):
    r = requests.get(url, timeout=60, headers={"Accept": "application/vnd.github+json"})
    r.raise_for_status()
    return r.json()


def newest(releases: list) -> Release:
    """The highest cube- version that has a zip and its signature: 2026.12.8-r2 is this project's second build of
    upstream's 2026.12.8. The installer's own release,
    drafts and tests do not count."""
    found = []
    for r in releases:
        m = re.fullmatch(r"cube-(\d+(?:\.\d+)*)(?:-r(\d+))?", r["tag_name"])
        if not m or r.get("draft") or r.get("prerelease"):
            continue
        assets = {a["name"]: a for a in r["assets"]}
        image = next((n for n in assets if n.endswith("-cube.zip")), None)
        if image and f"{image}.sig" in assets:
            found.append(((*map(int, m.group(1).split(".")), int(m.group(2) or 0)), Release(
                r["tag_name"], assets[image]["browser_download_url"], assets[f"{image}.sig"]["browser_download_url"],
                assets[image]["size"])))
    if not found:
        raise Trouble("There is no LineageOS release for the clock to download right now.",
                      "Try again later, and check that you have the newest lenlin-clock")
    return max(found, key=lambda f: f[0])[1]


def _public_key(pem: str) -> tuple:
    """The two numbers of an RSA public key."""
    data = base64.b64decode("".join(line for line in pem.splitlines() if "-----" not in line))

    def item(at):
        size, at = data[at + 1], at + 2
        if size & 0x80:
            count = size & 0x7F
            size, at = int.from_bytes(data[at:at + count], "big"), at + count
        return at, size
    at, _ = item(0)                 # the whole
    start, size = item(at)          # what kind of key
    bits, _ = item(start + size)    # the key, as bits, after one byte
    inner, _ = item(bits + 1)
    n_at, n_size = item(inner)
    e_at, e_size = item(n_at + n_size)
    return int.from_bytes(data[n_at:n_at + n_size], "big"), int.from_bytes(data[e_at:e_at + e_size], "big")


def _digest(path: Path) -> bytes:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for data in iter(lambda: f.read(1 << 20), b""):
            h.update(data)
    return h.digest()


def verify(image: Path, signature: bytes, pem: str) -> None:
    """SHA256withRSA, as the clock would check it. HashMismatch when it does not fit."""
    n, e = _public_key(pem)
    size = (n.bit_length() + 7) // 8
    tail = b"\0" + SHA256_INFO + _digest(image)
    want = b"\0\1" + b"\xff" * (size - 2 - len(tail)) + tail
    if len(signature) != size or pow(int.from_bytes(signature, "big"), e, n).to_bytes(size, "big") != want:
        raise downloads.HashMismatch(f"{image.name} does not have this project's signature")


def _pem() -> str:
    return downloads._repo_file("release-key.pem").read_text()


def about(image: Path) -> dict:
    """What a zip says it is. Stop when it is not for this clock."""
    try:
        with zipfile.ZipFile(image) as z:
            said = json.loads(z.read("release.json"))
            device, version, sums = said["device"], str(said["release"]), dict(said["sha256"])
    except (KeyError, TypeError, ValueError):
        raise Stop(f"{image.name} is not a LineageOS release for the clock. Nothing was changed.") from None
    if device != "cube" or not re.fullmatch(r"[0-9A-Za-z.-]{1,40}", version):
        raise Stop(f"{image.name} is for another device ({device}), not for the Lenovo Smart Clock. Nothing was changed.")
    return {"release": version, "sha256": sums}


def unpack(image: Path, out: Path) -> dict:
    """The images of a zip as raw files, each compared with the list in it."""
    listed = about(image)["sha256"]
    out.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(out / "pieces", ignore_errors=True)       # cut from other images, maybe
    found = {}
    with zipfile.ZipFile(image) as z:
        for name, most in SIZES.items():
            path, want = out / f"{name}.img", listed[f"{name}.img"]
            with z.open(f"{name}.img") as src, open(path, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
            if _digest(path).hex() != want:
                raise downloads.HashMismatch(f"{name}.img is damaged")
            if sparse.is_sparse(path):
                raw = out / f"{name}.raw"
                try:
                    sparse.expand(path, raw)
                except ValueError as e:
                    raise downloads.HashMismatch(f"{name}.img: {e}") from None
                raw.replace(path)
            if path.stat().st_size > most:
                raise Stop(f"{name}.img of this release is too big for the clock. Nothing was changed. Please report it.")
            found[name] = path
    return found


def get(ctx) -> dict:
    """The images of the release this run installs. A rerun keeps the one it began with."""
    local = ctx.state.get("zip")
    if local:
        image, signature = Path(local), Path(f"{local}.sig")
        if signature.is_file():
            with ctx.ui.busy(f"Checking {image.name}"):
                verify(image, signature.read_bytes(), _pem())
        version = about(image)["release"]       # one without a signature was asked about before (plan.ask_all)
        ctx.state["release"] = asdict(Release(f"cube-{version}", "", "", image.stat().st_size))
    else:
        saved = ctx.state.get("release")
        chosen = Release(**saved) if saved and saved.get("zip_url") else newest(_read_json(API))
        ctx.state["release"] = asdict(chosen)
        folder = ctx.paths.cache / chosen.tag
        image = folder / chosen.zip_url.rsplit("/", 1)[-1]
        if not image.is_file():
            part = image.with_name(image.name + ".part")
            with ctx.ui.busy(f"Downloading LineageOS {chosen.version} ({downloads.human_size(chosen.size)})") as job:
                downloads._download_any([chosen.zip_url], part, ctx.ui, lambda got: job.note(
                    f"{round(got / 1024 ** 2)} of {round(chosen.size / 1024 ** 2)} MB", got, chosen.size))
                sig = image.with_name(image.name + ".sig")
                downloads._download_any([chosen.sig_url], sig, ctx.ui)
            try:
                verify(part, sig.read_bytes(), _pem())
            except downloads.HashMismatch:
                part.unlink(missing_ok=True)
                sig.unlink(missing_ok=True)
                raise
            part.replace(image)
    with ctx.ui.busy("Unpacking LineageOS"):
        try:
            return unpack(image, ctx.paths.cache / "images" / ctx.state["release"]["tag"])
        except (zipfile.BadZipFile, KeyError, downloads.HashMismatch):
            if not local:
                image.unlink(missing_ok=True)
            raise downloads.HashMismatch(f"{image.name} is damaged") from None


def version(ctx) -> str:
    return (ctx.state.get("release") or {}).get("tag", "").removeprefix("cube-")
