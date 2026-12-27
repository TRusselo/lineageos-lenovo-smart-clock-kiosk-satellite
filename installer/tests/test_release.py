from lenlin import release


def listed(*tags):
    return [{"tag_name": t, "assets": [{"name": f"x-{t}-amber.zip", "browser_download_url": t, "size": 1},
                                       {"name": f"x-{t}-amber.zip.sig", "browser_download_url": t, "size": 1}]}
            for t in tags]


def test_the_newest_release_has_the_highest_number():
    for tags in (["amber-2026.12.5", "amber-2026.12.8-r1"], ["amber-2026.12.8-r1", "amber-2026.12.8-r2"],
                 ["amber-2026.12.8-r9", "amber-2026.12.8-r10"], ["amber-2026.12.8-r12", "amber-2026.12.9-r1"],
                 ["amber-2026.12.4", "amber-2026.12.5"]):
        want = tags[1]
        for order in (tags, tags[::-1]):
            assert release.newest(listed(*order)).tag == want


def test_the_version_keeps_our_build_number():
    assert release.newest(listed("amber-2026.12.8-r1")).version == "2026.12.8-r1"


def test_other_tags_are_not_a_release():
    assert release.newest(listed("amber-2026.12.5", "installer", "amber-2026.12.8-test", "amber-2026.12.9-r1-dev")
                          ).tag == "amber-2026.12.5"
