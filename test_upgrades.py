"""The Upgrades tab's math: what stars add, the whole potential distribution, and "any upgrade" odds."""
import math

import main


def test_star_stats_match_published_totals():
    # StrategyWiki totals from 15 stars on: level, {stars: (stat, ATT on a normal item, ATT on a weapon)}
    for level, rows in ((150, {20: (55, 55, 47), 25: (77, 145, 168)}), (160, {16: (13, 10, 9), 22: (91, 92, 78), 25: (91, 155, 177)}),
                        (200, {22: (105, 106, 102), 24: (105, 150, 171), 25: (105, 175, 207)}), (135, {20: (35, 45, 37)})):
        for stars, (stat, att, weapon) in rows.items():
            steps = [main._sf_star_stats(s, level, "Belt") for s in range(15, stars)]
            assert (sum(x for x, _a in steps), sum(a for _x, a in steps)) == (stat, att), (level, stars)
            assert sum(main._sf_star_stats(s, level, "Weapon")[1] for s in range(15, stars)) == weapon, (level, stars)
    assert sum(main._sf_star_stats(s, 250, "Hat")[1] for s in range(15, 25)) == 195
    assert sum(main._sf_star_stats(s, 250, "Gloves")[0] for s in range(15)) == 40
    assert sum(main._sf_star_stats(s, 250, "Gloves")[1] for s in range(15)) == 7
    assert main._sf_star_stats(25, 250, "Hat") is None


def test_cube_distribution():
    for kind in main.CUBE_LINES:
        for tier in ("Epic", "Unique", "Legendary"):
            for cube in main.CUBES:
                dist = main._cube_dist(kind, tier, 160, cube)
                assert math.isclose(sum(dist.values()), 1, rel_tol=1e-9), (kind, tier, cube)
    for kind, goal, test in (
            ("cape", (("stat", "sum", 30),), lambda ls: sum(v for ln, v in ls if ln in ("STR", "ALL")) >= 30),
            ("hat", (("cdr", "sum", 3),), lambda ls: sum(v for ln, v in ls if ln == "CDR") >= 3),
            ("secondary", (("att", "sum", 23),), lambda ls: sum(v for ln, v in ls if ln == "ATT") >= 23)):
        got = sum(p for ls, p in main._cube_dist(kind, "Legendary", 160, "Glowing").items() if test(ls))
        assert math.isclose(got, main._cube_chance(kind, "Legendary", 160, "Glowing", goal), rel_tol=1e-9), kind


def test_cube_better():
    better = lambda *a: main._cube_better(main._cube_rolls(*a))
    worth = {"STR": 1.0, "ALL": 1.1}
    dist = main._cube_dist("cape", "Legendary", 250, "Glowing")
    now = main._pot_lines(["STR: +13%", "STR: +13%", "STR: +13%"])
    assert now == [("STR", 13)] * 3 and better(dist, now, worth) == (0.0, 0.0)  # nothing beats three best lines
    now = main._pot_lines(["STR: +13%", "Max HP: +10%"])
    p, gain = better(dist, now, worth)
    assert math.isclose(p, sum(x for ls, x in dist.items() if sum(worth.get(ln, 0) * v for ln, v in ls) > 13 + 1e-9), rel_tol=1e-9) and gain > 0
    rolls = main._cube_rolls(dist, now, worth)
    assert rolls[0][0] == max(x[0] for x in rolls) and all(x[1] > 0 for x in rolls) and len({x[2] for x in rolls}) == len(rolls)
    # a cooldown hat only counts rolls that keep the cooldown
    hat = main._cube_dist("hat", "Legendary", 250, "Glowing")
    now = main._pot_lines(["Skill Cooldowns -2 sec", "Skill Cooldowns -2 sec", "All Stats +7%"])
    assert now == [("CDR", 2), ("CDR", 2), ("ALL", 7)]
    assert better(hat, now, worth)[0] <= main._cube_chance("hat", "Legendary", 250, "Glowing", (("cdr", "sum", 4),))
    assert main._pot_text(now) == "Cooldown -2/2s, All 7%" and main._pot_text([("STR", 12), ("junk", 0)]) == "STR 12%, 1 other line"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
