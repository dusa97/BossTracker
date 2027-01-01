"""Cubing math against results of the public calculator (brendonmay.github.io/cubingCalculator)."""
import math

import main

REFERENCE = [  # kind, tier, level, cube, goal, chance
    ("accessory", "Legendary", 140, "Bright", (("stat", "sum", 21),), 0.0339073),
    ("accessory", "Legendary", 140, "Glowing", (("stat", "sum", 33),), 0.000145518),
    ("accessory", "Legendary", 140, "Bright", (("mesodrop", "lines", 2),), 0.00608108),
    ("accessory", "Legendary", 140, "Glowing", (("mesodrop", "lines", 1), ("stat", "sum", 9)), 0.042689),
    ("accessory", "Unique", 140, "Glowing", (("stat", "sum", 15),), 0.0408838),
    ("cape", "Legendary", 150, "Glowing", (("stat", "sum", 24),), 0.00832666),
    ("bottom", "Legendary", 150, "Glowing", (("stat", "sum", 21),), 0.0291051),
    ("shoes", "Legendary", 150, "Glowing", (("stat", "sum", 21),), 0.0264245),
    ("top", "Legendary", 160, "Glowing", (("stat", "sum", 23),), 0.0204878),
    ("top", "Unique", 140, "Glowing", (("stat", "sum", 15),), 0.0236543),
    ("heart", "Legendary", 150, "Glowing", (("stat", "sum", 24),), 0.0142409),
    ("hat", "Legendary", 150, "Glowing", (("stat", "sum", 21),), 0.0228687),
    ("hat", "Legendary", 150, "Glowing", (("cdr", "sum", 2), ("stat", "lines", 1)), 0.0172231),
    ("hat", "Legendary", 150, "Glowing", (("cdr", "sum", 3),), 0.0010556),
    ("gloves", "Legendary", 160, "Bright", (("crit", "lines", 2),), 0.00258398),
    ("gloves", "Legendary", 160, "Glowing", (("crit", "lines", 1), ("stat", "lines", 1)), 0.03301),
    ("weapon", "Legendary", 150, "Bright", (("att", "sum", 21),), 0.00709796),
    ("weapon", "Legendary", 150, "Glowing", (("att", "lines", 2), ("boss", "lines", 1)), 0.00118435),
    ("weapon", "Unique", 150, "Glowing", (("useful", "lines", 2),), 0.0443021),
    ("secondary", "Legendary", 140, "Glowing", (("attboss", "lines", 2),), 0.0506135),
    ("secondary", "Unique", 140, "Glowing", (("useful", "lines", 2),), 0.0378793),
    ("emblem", "Legendary", 140, "Glowing", (("att", "lines", 1), ("ied", "lines", 1)), 0.0342371),
]


def test_chance_matches_public_calculator():
    for *args, chance in REFERENCE:
        got = main._cube_chance(*args)
        assert math.isclose(got, chance, rel_tol=2e-4), (args, got, chance)


def test_tier_up_cubes():
    assert math.isclose(main._cube_tier_cubes("Glowing", "Epic", "Legendary"), 1 / 0.06 + 1 / 0.025)
    assert math.isclose(main._cube_tier_cubes("Bright", "Unique", "Legendary", miracle=True), 10)
    assert main._cube_tier_cubes("Bright", "Legendary", "Legendary") == 0


def test_median():
    need = main._tries_needed
    for p in (1.0, 0.5, 0.2, 0.05, 0.001, 1e-6):  # one goal: the textbook formula
        for q in (0.5, 0.85, 0.95):
            want = 1 if p == 1 else math.ceil(math.log(1 - q) / math.log(1 - p) - 1e-9)
            assert need((p,), q) == want, (p, q, need((p,), q), want)
    for chances in ((0.06, 0.025), (0.14, 0.06, 0.025, 0.01), (0.1, 0.1)):  # several in a row: step by step
        for q in (0.5, 0.95):
            left, n = [1.0] + [0.0] * (len(chances) - 1), 0
            while sum(left) > 1 - q:
                left = [x * (1 - c) + (left[i - 1] * chances[i - 1] if i else 0) for i, (x, c) in enumerate(zip(left, chances))]
                n += 1
            assert need(chances, q) == n, (chances, q, need(chances, q), n)
    assert need(()) == 0


def test_every_slot_offers_possible_goals():
    for job in ("Adele", "Bishop", "Xenon"):
        for slot, kind in main.CUBE_KINDS.items():
            for tier in ("Unique", "Legendary"):
                for level in (150, 200):
                    goals = main._cube_goals(slot, tier, level, job)
                    assert len({g[0] for g in goals}) == len(goals)
                    for _id, label, goal in goals:
                        for cube in main.CUBES:
                            assert 0 < main._cube_chance(kind, tier, level, cube, goal) <= 1, (job, slot, tier, label)


def test_ways_add_up_to_the_goal():
    for job in ("Adele", "Bishop", "Night Lord", "Xenon"):
        for slot in ("Cape", "Hat", "Gloves", "Ring 1", "Weapon", "Emblem"):
            kind = main.CUBE_KINDS[slot]
            for _id, label, goal in main._cube_goals(slot, "Legendary", 250, job):
                if not goal:
                    continue
                ways = main._cube_ways(kind, "Legendary", 250, goal, job)
                for cube in main.CUBES:
                    got = sum(p[cube] for _l, p in ways)
                    assert math.isclose(got, main._cube_chance(kind, "Legendary", 250, cube, goal), rel_tol=1e-9), (job, slot, label, cube)
                assert len({main._way_text(ls) for ls, _p in ways}) == len(ways), (job, slot, label)
    ways = main._cube_ways("cape", "Legendary", 250, (("stat", "sum", 36),), "Bishop")
    texts = [main._way_text(ls) for ls, _p in ways]
    assert "INT 13/13/10%" in texts and "INT 13/13%, All 10%" in texts and not any("STR" in t for t in texts), texts
    assert main._way_text((("STR", 13),)) == "STR 13% + any 2 lines"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
