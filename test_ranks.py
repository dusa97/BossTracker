"""Connecting characters to Nexon's rankings, with made-up answers (no network)."""
import os
import tempfile

import main

LINE = {"characterName": "SomeOne", "level": 285, "worldID": 45, "jobName": "Bow Master", "rank": 999, "gap": 0, "legionLevel": 0,
        "raidPower": 0, "characterImgURL": "https://evil.example/x.png"}


def fake(rows):
    def row(region, kind, name, **query):
        key = (kind, query["id"])
        if isinstance(rows.get(key), Exception):
            raise rows[key]
        return rows.get(key)
    return row


def test_fetch():
    main._ICON_CACHE = tempfile.mkdtemp()
    main._rank_row = fake({("overall", "legendary"): LINE, ("world", 45): {**LINE, "rank": 50}, ("overall", "weekly"): {**LINE, "gap": 1234},
                           ("legion", 45): {**LINE, "rank": 7, "legionLevel": 9000, "raidPower": 55}})
    r = main._fetch_rank("someone")
    assert (r["name"], r["level"], r["job"], r["world"]) == ("SomeOne", 285, "Bowmaster", "Kronos")
    assert (r["overall"], r["world_rank"], r["legion"], r["legion_rank"], r["raid"], r["weekly"]) == (999, 50, 9000, 7, 55, 1234)
    assert not os.path.exists(main._avatar_path(r))  # only Nexon's own picture server is used
    assert "Lv. 285 Bowmaster" in main._rank_text(r)
    main._rank_row = fake({})
    assert main._fetch_rank("nobody") is None
    main._rank_row = fake({("overall", "legendary"): LINE, ("world", 45): OSError(), ("legion", 45): OSError()})
    assert main._fetch_rank("someone")["legion"] == 0  # a part that fails doesn't lose the rest


def test_names_and_files():
    main._ICON_CACHE = "x"
    a, b = (os.path.basename(main._avatar_path({"region": "na", "name": n})) for n in ("../Dögdög", "dogdog"))
    assert a != b and "/" not in a and ".." not in a.replace(".png", "")
    assert all(job in main.FLAME_JOBS for job in main._RANK_JOBS.values())


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
