import hashlib
import json
import zipfile

import pytest

from lenlin_clock import downloads, release, sparse


def listed(*tags):
    return [{"tag_name": t, "assets": [{"name": f"x-{t}-cube.zip", "browser_download_url": t, "size": 1},
                                       {"name": f"x-{t}-cube.zip.sig", "browser_download_url": t, "size": 1}]}
            for t in tags]


def test_the_newest_release_has_the_highest_number():
    for tags in (["cube-2026.12.8-r1", "cube-2026.12.8-r2"], ["cube-2026.12.8-r9", "cube-2026.12.8-r10"],
                 ["cube-2026.12.8-r12", "cube-2026.12.9-r1"]):
        for order in (tags, tags[::-1]):
            assert release.newest(listed(*order)).tag == tags[1]
    assert release.newest(listed("cube-2026.12.8-r1")).version == "2026.12.8-r1"


def test_other_tags_are_not_a_release():
    assert release.newest(listed("cube-2026.12.5", "installer", "amber-2026.12.9-r1", "cube-2026.12.8-test")
                          ).tag == "cube-2026.12.5"


def rom(path, device="cube", spoil=None, big=None, as_sparse=False, leave_out=None):
    images = {f"{n}.img": (n.encode() * 4096)[:4096 * 2] for n in release.IMAGES}
    if big:
        images[f"{big}.img"] = bytes(release.SIZES[big] + 4096)
    if as_sparse:
        (path.parent / "raw").write_bytes(images["system.img"])
        [whole] = sparse.write_pieces(path.parent / "raw", path.parent / "s", 1 << 30)
        images["system.img"] = open(whole, "rb").read()
    images.pop(f"{leave_out}.img", None)
    sums = {n: hashlib.sha256(d).hexdigest() for n, d in images.items()}
    if spoil:
        images[spoil] += b"x"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in images.items():
            z.writestr(n, d)
        z.writestr("release.json", json.dumps({"device": device, "release": "2026.12.8-r1", "sha256": sums}))
    return path


def test_the_images_come_out_raw(tmp_path):
    plain = release.unpack(rom(tmp_path / "a.zip"), tmp_path / "a")
    packed = release.unpack(rom(tmp_path / "b.zip", as_sparse=True), tmp_path / "b")
    assert set(plain) == set(release.IMAGES)
    assert plain["system"].read_bytes() == packed["system"].read_bytes()


@pytest.mark.parametrize("how", [{"spoil": "system.img"}, {"leave_out": "vbmeta"}])
def test_a_damaged_zip_is_refused(tmp_path, how):
    with pytest.raises((downloads.HashMismatch, KeyError)):
        release.unpack(rom(tmp_path / "a.zip", **how), tmp_path / "a")


@pytest.mark.parametrize("how", [{"device": "amber"}, {"big": "vendor"}])
def test_an_image_for_something_else_is_refused(tmp_path, how):
    from lenlin_clock.engine import Stop
    with pytest.raises(Stop):
        release.unpack(rom(tmp_path / "a.zip", **how), tmp_path / "a")


def test_pieces_of_an_earlier_build_are_not_used(tmp_path):
    from lenlin_clock import flash
    from tests.clock import Clock, context
    ctx = context(Clock(), tmp_path / "work")
    ctx.state["images"] = release.unpack(rom(tmp_path / "a.zip"), tmp_path / "out")
    flash.pieces(ctx)
    old = tmp_path / "out" / "pieces" / "list.json"
    assert old.is_file()
    release.unpack(rom(tmp_path / "b.zip"), tmp_path / "out")
    assert not old.exists()
