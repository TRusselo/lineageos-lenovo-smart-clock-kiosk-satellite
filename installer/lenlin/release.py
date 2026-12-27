"""The newest LineageOS release for this display, checked before anything uses it."""
from __future__ import annotations

import base64
import hashlib
import re
import shutil
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path

import requests

from lenlin import REPO, downloads
from lenlin.engine import Trouble

API = f"https://api.github.com/repos/{REPO}/releases?per_page=100"
IMAGES = ("system", "vendor", "product", "boot", "vbmeta")
SHA256_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


@dataclass
class Release:
    tag: str
    zip_url: str
    sig_url: str
    size: int

    @property
    def version(self) -> str:
        return self.tag.removeprefix("amber-")


def _read_json(url: str):
    r = requests.get(url, timeout=60, headers={"Accept": "application/vnd.github+json"})
    r.raise_for_status()
    return r.json()


def newest(releases: list) -> Release:
    """The highest amber- version that has a zip and its signature: 2026.12.8-r2 is this project's second build of
    upstream's 2026.12.8. The installer's own release,
    drafts and tests do not count."""
    found = []
    for r in releases:
        m = re.fullmatch(r"amber-(\d+(?:\.\d+)*)(?:-r(\d+))?", r["tag_name"])
        if not m or r.get("draft") or r.get("prerelease"):
            continue
        assets = {a["name"]: a for a in r["assets"]}
        image = next((n for n in assets if n.endswith("-amber.zip")), None)
        if image and f"{image}.sig" in assets:
            found.append(((*map(int, m.group(1).split(".")), int(m.group(2) or 0)), Release(
                r["tag_name"], assets[image]["browser_download_url"], assets[f"{image}.sig"]["browser_download_url"],
                assets[image]["size"])))
    if not found:
        raise Trouble("There is no LineageOS release for this display to download right now.",
                      "Try again later, and check that you have the newest lenlin")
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
    """SHA256withRSA, as the display checks it. HashMismatch when it does not fit."""
    n, e = _public_key(pem)
    size = (n.bit_length() + 7) // 8
    tail = b"\0" + SHA256_INFO + _digest(image)
    want = b"\0\1" + b"\xff" * (size - 2 - len(tail)) + tail
    if len(signature) != size or pow(int.from_bytes(signature, "big"), e, n).to_bytes(size, "big") != want:
        raise downloads.HashMismatch(f"{image.name} does not have this project's signature")


def _pem() -> str:
    return downloads._repo_file("release-key.pem").read_text()


def unpack(image: Path, out: Path) -> dict:
    """The images of a checked zip, each compared with the list in it."""
    out.mkdir(parents=True, exist_ok=True)
    found = {}
    with zipfile.ZipFile(image) as z:
        listed = {}
        for line in z.read("images.txt").decode().splitlines():
            if line.strip():
                name, size, sha = line.split()
                listed[name.removesuffix(".img")] = (int(size), sha)
        for name in IMAGES:
            size, sha = listed[name]
            path = out / f"{name}.img"
            if not (path.is_file() and path.stat().st_size == size and _digest(path).hex() == sha):
                with z.open(f"{name}.img") as src, open(path, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                if path.stat().st_size != size or _digest(path).hex() != sha:
                    raise downloads.HashMismatch(f"{name}.img is damaged")
            found[name] = path
    return found


def get(ctx) -> dict:
    """The images of the release this run installs. A rerun keeps the one it began with."""
    local = ctx.state.get("zip")
    if local:
        image, signature = Path(local), Path(f"{local}.sig").read_bytes()
        with ctx.ui.busy(f"Checking {image.name}"):
            verify(image, signature, _pem())
        with zipfile.ZipFile(image) as z:
            text = z.read("META-INF/com/kiosk-satellite/release.prop").decode()
        version = re.search(r"^ro\.echo\.release=(\S+)", text, re.M).group(1)
        ctx.state["release"] = asdict(Release(f"amber-{version}", "", "", image.stat().st_size))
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
    return (ctx.state.get("release") or {}).get("tag", "").removeprefix("amber-")
