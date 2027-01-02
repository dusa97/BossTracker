"""Exact Star Force math against starforce.tadeucci.dev (100,000 simulated runs each, 2027-01-01) and in-game costs."""
import main


def near(got, want, rel):
    assert abs(got - want) <= rel * want, (got, want)


def test_matches_simulations():
    for args, mesos, booms, luck, boom_luck in (
            (dict(start=17, target=22, level=200, plan=1), 31.32, 7.25, (11.21, 22.66, 42.28, 87.48), [2, 5, 10, 23]),
            (dict(start=18, target=22, level=160, plan=4), 49.58, 0, (29.91, 44.09, 63.23, 101.84), [0, 0, 0, 0]),
            (dict(start=15, target=21, level=250, plan=2, event="cost boom", mvp=0.1), 34.79, 1.51, (16.54, 27.28, 45.17, 86.23), [0, 1, 2, 5])):
        r = main._sf_solve(**args)
        near(r["mesos"] / 1e9, mesos, 0.01)
        near(r["booms"], booms, 0.01)
        m, b = main._sf_luck(args["start"], r["steps"])
        for got, want in zip(m, luck):
            near(got / 1e9, want, 0.015)
        assert b[:4] == boom_luck


def test_matches_mapleutil():  # exact results of mapleutil.tools/starforce, 2027-01-01
    for start, target, level, plan, event, mesos, booms in (
            (15, 18, 200, "SSS1111", "cost", 3_571_656_857, 0), (17, 22, 250, "SSS1144", "", 82_226_320_254, 1.19),
            (17, 22, 250, "SSS1144", "cost boom", 56_608_074_440, 0.79), (17, 22, 250, "1111111", "boom", 42_378_933_472, 3.72),
            (0, 22, 160, "2222222", "cost", 20_090_233_605, 4.93), (22, 24, 250, "1121133", "", 293_803_417_125, 22.11)):
        modes = tuple((15 + i, m if m == "S" else int(m)) for i, m in enumerate(plan))
        r = main._sf_solve(start, target, level, event, 0.0, modes)
        near(r["mesos"], mesos, 1e-7)
        assert abs(r["booms"] - booms) < 0.006


def test_in_game_costs():
    assert abs(main._sf_options(16, 200, "cost", 0.03)[1][0] - 57_035_729) < 2
    near(main._sf_options(18, 250, "", 0)[4][0], 4.114e9, 1e-3)
    near(main._sf_options(18, 250, "cost", 0)[4][0], 2.879e9, 1e-3)


def test_cheapest_mix_is_never_worse():
    for spare in (0, 1e9, 2e10):
        for start, target in ((0, 15), (15, 20), (17, 22), (22, 25)):
            total = lambda plan: (lambda r: r["mesos"] + r["booms"] * spare)(main._sf_solve(start, target, 250, spare=spare, plan=plan))
            assert all(total("auto") <= total(p) * (1 + 1e-9) for p in (1, 2, 3, 4)), (spare, start, target)


def test_simple_cases():
    r = main._sf_solve(0, 1, 150)
    near(r["mesos"], main._sf_base_cost(0, 150) / 0.9975, 1e-9)
    assert r["booms"] == 0 and r["safe"] == 1
    assert [main._sf_max_stars(lv) for lv in (100, 120, 130, 140, 250)] == [8, 15, 20, 30, 30]


def test_badges():
    weapon = main._sf_weapon_locked
    assert weapon("Destiny Weapon") and weapon("Genesis Bladecaster")
    assert not weapon("Arcane Umbra Weapon") and not weapon("")
    lock = main._badge_locked
    assert lock({"name": "Inspector's Mapae", "stars": 22, "pot": "Legendary"}, "stars")
    assert lock({"name": "Inspector's Mapae", "stars": 22, "pot": "Legendary"}, "pot")
    assert lock({"name": "Genesis Badge", "stars": None, "pot": None}, "stars") and lock({}, "pot")
    assert not lock({"name": "Sengoku Hakase Badge", "stars": 10, "pot": "Epic"}, "stars")


def test_ways_and_balanced():
    ways = main._sf_ways(17, 22, 250)
    assert all(a["mesos"] < b["mesos"] and a["booms"] > b["booms"] for a, b in zip(ways, ways[1:]))  # a real trade-off
    assert ways[0]["modes"] == main._sf_solve(17, 22, 250)["modes"] and ways[-1]["booms"] == 0
    free, pricey = main._sf_balanced(ways, 1), main._sf_balanced(ways, 1e15)
    assert free is ways[0] and pricey is ways[-1] and main._sf_balanced(ways) in ways[1:-1]
    for way in ways:  # a plan entered by hand gives the same numbers
        own = main._sf_solve(17, 22, 250, plan=tuple(way["modes"].items()))
        near(own["mesos"], way["mesos"], 1e-9)
    price = main._sf_balanced(ways)["price"]  # the same trade-off on every goal: more stars never cost less
    costs = [main._sf_solve(17, g, 250, spare=price) for g in range(18, 31)]
    assert costs[4]["modes"] == main._sf_balanced(ways)["modes"]
    assert all(a["mesos"] < b["mesos"] and a["booms"] <= b["booms"] + 1e-9 for a, b in zip(costs, costs[1:]))
    assert main._sf_plan_text({15: "S", 16: "S", 18: 1}) == "15-16★ Safeguard · 18★ Mode 1"
    assert main._sf_plan_text({21: 4}, 24) == "21★ Mode 4 · 22-23★ can boom (no safeguard)"
    assert main._sf_plan_text({21: 4}, 23).endswith("· 22★ can boom (no safeguard)")
    assert main._sf_plan_text({21: 4}, 22) == "21★ Mode 4"
    full = main._sf_full_modes
    safest = main._sf_solve(23, 24, 200, "", 0.0, 4)["modes"]
    assert main._sf_plan_text(full(safest, 24), 24) == "15-17★ Safeguard · 18-21★ Mode 4 · 22-23★ can boom (no safeguard)"
    assert full({17: "S"}, 18) == {17: "S"} and full({18: 4}, 24) == {18: 4}
    assert full({17: "S"}, 24, {"16": 2}) == {15: 1, 16: 2, 17: "S"}


def test_chance_with_spares():
    steps = main._sf_solve(23, 24, 200, "", 0.0, 4)["steps"]
    need = main._sf_luck(23, steps, 0, main._SF_PERCENT)[1]
    ok, boom = main._SF_RATES[23]
    assert main._sf_chance(need, 0) == int(100 * ok / (ok + boom))  # no spares: it has to work before the first boom
    chances = [main._sf_chance(need, n) for n in range(60)]
    assert chances == sorted(chances) and (chances[3], chances[10]) == (65, 91)  # (a simulation of 20,000 players: 65.2%, 91.1%)
    assert [main._sf_chance_text(x) for x in (0, 36, 99)] == ["under 1%", "36%", "99%+"]
    assert [main._sf_risk(x)[1] for x in (80, 79, 50, 49)] == ["safe", "a gamble", "a gamble", "a big gamble"]


def test_ladder():
    worn = main._sf_ladder({"stars": 23})
    assert (worn["ladder"], worn["from"]) == (False, 23)
    assert main._sf_ladder({"stars": 23, "ladder": True})["from"] == 0  # a fresh copy on the side
    assert main._sf_ladder({"stars": 23, "ladder": True, "side": 17})["from"] == 17
    assert main._sf_ladder({"stars": 20, "ladder": True, "side": 22})["from"] == 20  # never more than the worn item
    fresh, direct = main._sf_solve(0, 24, 200), main._sf_solve(23, 24, 200)
    assert fresh["mesos"] > direct["mesos"] and fresh["booms"] > direct["booms"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
