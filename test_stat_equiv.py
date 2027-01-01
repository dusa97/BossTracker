"""Stat equivalence: what 1 ATT, 1% boss etc. are worth in main stat, against MathBro's calculator and by brute force."""
import math

import main

ADELE = {"mainStatBase": "7960", "mainStatPer": "617", "mainStatAbs": "31920", "subStatBase": "4746", "subStatPer": "201",
         "subStatAbs": "500", "atkBase": "4755", "atkPercent": "130", "atkAbs": "0", "dmg": "109", "bossDmg": "559",
         "criticalDmg": "167.05", "ignoreDef": "98.22", "str": "88993", "dex": "14785"}


ALL_ON = main._table_buffs(main.BUFF_DEFAULT)  # every buff and link that is on by default
NO_LINKS = main._table_buffs({k: n for k, n in main.BUFF_DEFAULT.items() if k not in {r[0] for r in dict(main.BUFF_TABLE)["Links"]}})


def damage(v):
    v = {k: float(x) for k, x in v.items()}
    st = lambda p: v[p + "Base"] * (1 + v[p + "Per"] / 100) + v[p + "Abs"]
    return ((4 * st("mainStat") + st("subStat")) * st_att(v) * (1 + (v["dmg"] + v["bossDmg"]) / 100)
            * (1.35 + v["criticalDmg"] / 100) * (1 - 3 * (1 - v["ignoreDef"] / 100)))


def st_att(v):
    return v["atkBase"] * (1 + v["atkPercent"] / 100) + v["atkAbs"]


def test_worth_is_the_real_damage_change():
    got = main._stat_equiv("Adele", ADELE)
    plus = lambda **more: damage({**ADELE, **{k: float(ADELE[k]) + n for k, n in more.items()}}) / damage(ADELE) - 1
    unit = plus(mainStatBase=1)
    for name, gain in (("1 DEX", plus(subStatBase=1)), ("1 ATT", plus(atkBase=1)), ("1% Dmg/Boss", plus(bossDmg=1)),
                       ("1% All Stats", plus(mainStatPer=1, subStatPer=1)), ("1% Crit Damage", plus(criticalDmg=1)),
                       ("1% STR", plus(mainStatPer=1)), ("1% Final Damage", 0.01), ("1 STR", unit),
                       ("1% Ignore DEF", plus(ignoreDef=0.01 * (100 - 98.22))), ("1% ATT", plus(atkPercent=1))):
        assert math.isclose(got[name][0], gain / unit, rel_tol=1e-6), (name, got[name], gain / unit)
        assert math.isclose(got[name][1], gain * 100, rel_tol=1e-6), name
    assert main._stat_equiv_weights("Adele", got) == [0.105, 2.719, 12.757, 16.833]


# maplescouter's Stat Efficiency for ADELE (screenshot, 2027-01-01): (amount, points of main stat)
SCOUTER = {"boss": (1, 11.05), "att": (30, 75.80), "attPer": (12, 538.98), "crit": (8, 300.49), "ied": (40, 93.68),
           "mainPer": (12, 135.15)}


def test_matches_maplescouter():
    buffs = main._buffs_from_scouter("Adele", ADELE, {k: pts for k, (_n, pts) in SCOUTER.items()})
    for use in (buffs, main._add_buffs(main.CLASS_BOSS_BUFFS["Adele"], ALL_ON)):
        v = main._with_buffs(ADELE, use)
        got = {k: x[0] for k, x in main._stat_equiv("Adele", v).items()}
        for name, amount, points in (("1% Dmg/Boss", 1, 11.05), ("1 ATT", 30, 75.80), ("1% ATT", 12, 538.98),
                                     ("1% Crit Damage", 8, 300.49), ("1% STR", 12, 135.15), ("1 DEX", 30, 3.15),
                                     ("1% All Stats", 9, 116.62)):
            assert math.isclose(got[name] * amount, points, rel_tol=2e-3), (name, got[name] * amount, points)
        for defense, points in ((3, 93.68), (3.8, 119.23)):  # 40% ignore defense at once
            left = defense * (1 - v["ignoreDef"] / 100)
            gain = ((1 - left * 0.6) / (1 - left) - 1) * 100
            unit = main._stat_equiv("Adele", v)["1 STR"][1]
            assert math.isclose(gain / unit, points, rel_tol=1e-2), (defense, gain / unit, points)
    assert main._buffs_from_scouter("Adele", ADELE, {**{k: p for k, (_n, p) in SCOUTER.items()}, "boss": 30}) is None


def test_list_like_maplescouter():
    rows = {k: (n, gain) for k, _l, n, gain in main._stat_rows("Adele", main._with_buffs(
        ADELE, main._add_buffs(main.CLASS_BOSS_BUFFS["Adele"], ALL_ON)))}
    want = {"boss": 11.05, "att": 75.80, "attPer": 538.98, "crit": 300.49, "ied300": 93.68, "ied380": 119.23, "main": 30.00,
            "mainPer": 135.15, "mainFlat": 27.89, "sec0": 3.15, "sec0Per": 20.34, "sec0Flat": 6.97, "all": 116.62}
    for key, points in want.items():
        n, gain = rows[key]
        assert math.isclose(n * gain / rows["main"][1], points, rel_tol=3e-3), (key, n * gain / rows["main"][1], points)
    for job in main.FLAME_JOBS:  # every class gets a full list
        v = {**ADELE, "ssubStatBase": "3000", "ssubStatPer": "200", "ssubStatAbs": "0"}
        rows = main._stat_rows(job, v)
        assert len({r[0] for r in rows}) == len(rows) >= 11 and all(r[3] > 0 for r in rows), job
    assert main._stat_rows("Adele", {}) == []


def test_class_plus_buffs():
    """Scouter's Final Damage column for the same stats: every buff and link off, and (Night Walker) buffs on without links."""
    keys = ("boss", "att", "attPer", "crit", "ied300", "ied380", "main", "mainPer", "mainFlat", "sec0", "sec0Per", "sec0Flat", "all")
    flat = (0.232, 1.031, 0.216, 0.024, 0.154, 0.054, 0.888)
    for job, extra, want in (
            ("Adele", {}, (4.471, 0.618, 4.338, 2.649, 1.448, 1.852) + flat),
            ("Night Walker", {}, (4.466, 0.612, 4.286, 2.640, 1.188, 1.517) + flat),
            ("Night Walker", NO_LINKS, (3.825, 0.575, 4.081, 2.295, 0.701, 0.892, 0.230, 1.035, 0.214, 0.024, 0.156, 0.053, 0.893))):
        rows = {k: (n, g) for k, _l, n, g in main._stat_rows(job, main._with_buffs(ADELE, main._add_buffs(main.CLASS_BOSS_BUFFS[job], extra)))}
        for key, percent in zip(keys, want):
            n = 40 if key == "boss" else rows[key][0]
            got = n * rows[key][1]
            assert abs(got - percent) < 0.0035, (job, bool(extra), key, got, percent)


# what maplescouter says 1 of each stat adds, in %, for ADELE's stats as every class, all buffs and links off (2027-01-01)
SCOUTER_CLASSES = {  # main, main%, flat main, sec, sec%, flat sec, all%, att, att%, dmg, crit, ignore def (300), (380)
    "Adele": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020610, 0.361472, 0.111769, 0.331071, 0.036205, 0.046306),
    "Angelic Buster": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.019552, 0.364462, 0.102614, 0.329979, 0.039639, 0.050746),
    "Aran": (0.007356, 0.088505, 0.001026, 0.000772, 0.012174, 0.000257, 0.100679, 0.020588, 0.358940, 0.109854, 0.331071, 0.030259, 0.038639),
    "Arch Mage (F/P)": (0.007394, 0.088245, 0.001031, 0.000776, 0.012236, 0.000258, 0.100480, 0.020942, 0.366167, 0.110873, 0.331071, 0.042589, 0.054566),
    "Arch Mage (I/L)": (0.007327, 0.088705, 0.001022, 0.000769, 0.012125, 0.000255, 0.100831, 0.020942, 0.354359, 0.109039, 0.317410, 0.043557, 0.055820),
    "Ark": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.019774, 0.359838, 0.101065, 0.331071, 0.027435, 0.035007),
    "Battle Mage": (0.007379, 0.088349, 0.001029, 0.000774, 0.012211, 0.000257, 0.100560, 0.020654, 0.368406, 0.113478, 0.331071, 0.036212, 0.046315),
    "Bishop": (0.007329, 0.088698, 0.001022, 0.000769, 0.012128, 0.000256, 0.100826, 0.020899, 0.355923, 0.106042, 0.331071, 0.025206, 0.032143),
    "Blaster": (0.007415, 0.088097, 0.001034, 0.000778, 0.012271, 0.000259, 0.100368, 0.020803, 0.367025, 0.115708, 0.331071, 0.028880, 0.036865),
    "Blaze Wizard": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020741, 0.363515, 0.106135, 0.331071, 0.035042, 0.044805),
    "Bowmaster": (0.007327, 0.088705, 0.001022, 0.000769, 0.012126, 0.000255, 0.100831, 0.020512, 0.346186, 0.108467, 0.306239, 0.047257, 0.060622),
    "Buccaneer": (0.006993, 0.091026, 0.000975, 0.000734, 0.011571, 0.000244, 0.102598, 0.019641, 0.367634, 0.106119, 0.315408, 0.035889, 0.045899),
    "Cadena": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020912, 0.357481, 0.114281, 0.279291, 0.033598, 0.042942),
    "Cannoneer": (0.007041, 0.090689, 0.000982, 0.000739, 0.011652, 0.000246, 0.102341, 0.019467, 0.366421, 0.115231, 0.331071, 0.033464, 0.042769),
    "Corsair": (0.006951, 0.091313, 0.000969, 0.000730, 0.011503, 0.000242, 0.102816, 0.019477, 0.370431, 0.110436, 0.325680, 0.031126, 0.039756),
    "Dark Knight": (0.007374, 0.088384, 0.001028, 0.000774, 0.012202, 0.000257, 0.100586, 0.020654, 0.373864, 0.111205, 0.331071, 0.029179, 0.037250),
    "Dawn Warrior": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020657, 0.362830, 0.109114, 0.331071, 0.029695, 0.037914),
    "Demon Slayer": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020812, 0.361621, 0.108601, 0.331071, 0.020471, 0.026072),
    "Dual Blade": (0.007343, 0.088596, 0.001024, 0.000771, 0.012152, 0.000256, 0.100747, 0.020864, 0.362978, 0.116086, 0.331071, 0.024588, 0.031350),
    "Erel Light": (0.007386, 0.088301, 0.001030, 0.000775, 0.012222, 0.000258, 0.100523, 0.020768, 0.356514, 0.112461, 0.323572, 0.028273, 0.036085),
    "Evan": (0.007378, 0.088356, 0.001029, 0.000774, 0.012209, 0.000257, 0.100566, 0.020767, 0.374618, 0.112267, 0.331071, 0.039768, 0.050913),
    "Hayato": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020710, 0.333156, 0.109027, 0.307550, 0.018492, 0.023539),
    "Hero": (0.007327, 0.088711, 0.001022, 0.000769, 0.012124, 0.000255, 0.100836, 0.020670, 0.359161, 0.111265, 0.331071, 0.043140, 0.055280),
    "Hoyoung": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020799, 0.356823, 0.110431, 0.331071, 0.034989, 0.044736),
    "Illium": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020437, 0.366174, 0.110656, 0.331071, 0.037633, 0.048152),
    "Kain": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020551, 0.357124, 0.110934, 0.304309, 0.046770, 0.059990),
    "Kaiser": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020819, 0.370223, 0.109109, 0.331071, 0.036297, 0.046426),
    "Kanna": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020713, 0.344940, 0.109987, 0.313430, 0.011888, 0.015106),
    "Khali": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020627, 0.357338, 0.110582, 0.331071, 0.046963, 0.060240),
    "Kinesis": (0.007281, 0.089025, 0.001016, 0.000764, 0.012049, 0.000254, 0.101074, 0.020572, 0.359062, 0.117758, 0.325680, 0.039731, 0.050865),
    "Lara": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020825, 0.367372, 0.108566, 0.327334, 0.043284, 0.055466),
    "Luminous": (0.007347, 0.088572, 0.001025, 0.000771, 0.012157, 0.000256, 0.100729, 0.020747, 0.363081, 0.109106, 0.331071, 0.029441, 0.037587),
    "Lynn": (0.007378, 0.088357, 0.001029, 0.000774, 0.012209, 0.000257, 0.100566, 0.020640, 0.365527, 0.113611, 0.327334, 0.033101, 0.042301),
    "Marksman": (0.007315, 0.088795, 0.001020, 0.000768, 0.012104, 0.000255, 0.100900, 0.020743, 0.363020, 0.112779, 0.306951, 0.030861, 0.039415),
    "Mechanic": (0.007332, 0.088672, 0.001023, 0.000770, 0.012134, 0.000256, 0.100806, 0.019751, 0.368472, 0.114141, 0.331071, 0.045223, 0.057982),
    "Mercedes": (0.007261, 0.089166, 0.001013, 0.000762, 0.012015, 0.000253, 0.101182, 0.020708, 0.356973, 0.111008, 0.301437, 0.023099, 0.029440),
    "Mihile": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020597, 0.358549, 0.109439, 0.331071, 0.031096, 0.039718),
    "Night Lord": (0.007300, 0.088896, 0.001018, 0.000766, 0.012080, 0.000255, 0.100976, 0.020899, 0.357085, 0.112750, 0.331071, 0.032679, 0.041757),
    "Night Walker": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020400, 0.357125, 0.111644, 0.329979, 0.029704, 0.037925),
    "Paladin": (0.007356, 0.088508, 0.001026, 0.000772, 0.012173, 0.000256, 0.100681, 0.020467, 0.368866, 0.111617, 0.331071, 0.017368, 0.022102),
    "Pathfinder": (0.007327, 0.088708, 0.001022, 0.000769, 0.012125, 0.000255, 0.100833, 0.020721, 0.355529, 0.112156, 0.293684, 0.046512, 0.059655),
    "Phantom": (0.007337, 0.088638, 0.001023, 0.000770, 0.012142, 0.000256, 0.100780, 0.020589, 0.367385, 0.109949, 0.326614, 0.035792, 0.045774),
    "Ren": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020942, 0.356692, 0.116196, 0.331071, 0.038043, 0.048681),
    "Shade": (0.007333, 0.088667, 0.001023, 0.000770, 0.012135, 0.000256, 0.100802, 0.019828, 0.364155, 0.107156, 0.331071, 0.034889, 0.044607),
    "Shadower": (0.007361, 0.088470, 0.001027, 0.000773, 0.012182, 0.000257, 0.100652, 0.020812, 0.364557, 0.113057, 0.327556, 0.027795, 0.035470),
    "Sia": (0.007361, 0.088470, 0.001027, 0.000773, 0.012182, 0.000257, 0.100652, 0.020851, 0.361564, 0.110351, 0.315408, 0.027432, 0.035004),
    "Thunder Breaker": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.019713, 0.365126, 0.105016, 0.331071, 0.021035, 0.026795),
    "Wild Hunter": (0.007318, 0.088774, 0.001021, 0.000768, 0.012109, 0.000255, 0.100884, 0.020942, 0.357545, 0.113625, 0.303861, 0.047056, 0.060362),
    "Wind Archer": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020829, 0.358775, 0.112293, 0.305059, 0.043933, 0.056309),
    "Zero": (0.007736, 0.085878, 0.001079, 0.000812, 0.012801, 0.000270, 0.098679, 0.020537, 0.366481, 0.119732, 0.307882, 0.016706, 0.021255),
}


def test_every_class_matches_scouter():
    assert set(SCOUTER_CLASSES) == set(main.CLASS_BOSS_BUFFS) - {"Xenon"} == set(main.FLAME_JOBS) - {"Xenon", "Beast Tamer"}
    two = {**ADELE, "ssubStatBase": "0", "ssubStatPer": "0", "ssubStatAbs": "0"}  # (the thieves with two secondary stats)
    keys = ("main", "mainPer", "mainFlat", "sec0", "sec0Per", "sec0Flat", "all", "att", "attPer", "boss", "crit", "ied300", "ied380")
    for job, want in SCOUTER_CLASSES.items():
        rows = {k: g for k, _l, _n, g in main._stat_rows(job, main._with_buffs(two, main.CLASS_BOSS_BUFFS[job]))}
        for key, percent in zip(keys, want):
            assert math.isclose(rows[key], percent, rel_tol=2.5e-3), (job, key, rows[key], percent)
        # and typing Scouter's points back in finds the same buffs
        g = {k: w for k, w in zip(keys, want)}
        eff = {k: n * g["ied300" if k == "ied" else k] / g["main"] for k, _l, n in main.SCOUTER_EFF}
        back = main._buffs_from_scouter(job, two, eff)
        for k in main.BOSS_BUFFS:
            assert abs(back[k] - main.CLASS_BOSS_BUFFS[job].get(k, 0)) <= (1.5 if k in ("stat", "main", "att") else 0.15), (job, k, back)


def test_xenon_matches_scouter():
    """Three main stats: Scouter shows each one on its own, the app shows them together."""
    v = main._with_buffs({**ADELE, "ssubStatBase": "0", "ssubStatPer": "0", "ssubStatAbs": "0"}, main.CLASS_BOSS_BUFFS["Xenon"])
    got = {k: g for k, (_pts, g) in main._stat_equiv("Xenon", v).items()}
    for name, percent in (("1 STR/DEX/LUK", (0.0066956 + 0.0028108 + 0.0009338) / 3), ("1% STR/DEX/LUK", 0.0778673 + 0.0457063 + 0.0013867),
                          ("1% All Stats", 0.1249603), ("1 ATT", 0.0194080), ("1% ATT", 0.3591690), ("1% Dmg/Boss", 0.1091332),
                          ("1% Crit Damage", 0.3310710), ("1 STR not affected by %", 0.0009338)):
        assert math.isclose(got[name], percent, rel_tol=2.5e-3), (name, got[name], percent)
    assert math.isclose({r[0]: r[3] for r in main._stat_rows("Xenon", v)}["ied300"], 0.0348132, rel_tol=3e-3)


def test_buffs_split_and_join():
    total = main._add_buffs(main.CLASS_BOSS_BUFFS["Adele"], ALL_ON)
    back = main._take_buffs(total, main.CLASS_BOSS_BUFFS["Adele"])
    assert all(abs(back[k] - ALL_ON.get(k, 0)) < 0.11 for k in back), back


def test_buff_table():
    """The table against what Scouter gave: champions alone, Sayram + stat potion, and the whole account."""
    t = main._table_buffs
    five = t({"cStat": 5, "cAtt": 5, "cBoss": 5, "cCrit": 5, "cIed": 5})
    assert (five["stat"], five["att"], five["boss"], five["crit"], five["ied"]) == (50, 25, 10, 2.5, 10)
    s = t({"sayram": 1, "statpot": 30})
    assert (s["stat"], s["att"], s["attPer"], s["boss"], s["crit"]) == (30, 30, 10, 10, 8)
    for got, want in ((ALL_ON, {"stat": 115, "att": 315, "attPer": 14.05, "boss": 286.7, "crit": 45.5, "ied": 49.5}),
                      (NO_LINKS, {"att": 315, "attPer": 14.05, "boss": 150.1, "crit": 45.5, "ied": 40.3})):
        for k, x in want.items():
            assert abs(got[k] - x) <= (0.5 if k in ("att", "boss") else 0.15), (k, got[k], x)
    links = t({k: n for k, n in main.BUFF_DEFAULT.items() if k in {r[0] for r in dict(main.BUFF_TABLE)["Links"]}})
    assert abs(links["boss"] - 136.6) < 0.1  # each link read on its own in Scouter; together they give the account's total
    assert not any(t({}).values()) and not any(t({k: 0 for k in main.BUFF_ROWS}).values())


def test_ignore_defense_depends_on_the_boss():
    worth = lambda d: main._stat_equiv("Adele", ADELE, d).get("1% Ignore DEF", (None, None))[1]
    assert worth(0) == 0 and worth(300) < worth(380)
    assert main._stat_equiv("Adele", {**ADELE, "ignoreDef": "50"}, 300).get("1% Ignore DEF") is None  # no damage at all


def test_missing_or_wrong_stats():
    assert main._stat_equiv("Adele", {}) is None
    assert main._stat_equiv("Adele", {**ADELE, "dmg": ""}) is None
    assert main._stat_equiv("Adele", {**ADELE, "dmg": "abc"}) is None
    assert main._stat_equiv("Xenon", ADELE) is None  # needs its third stat
    assert main._stat_mismatch("Adele", ADELE) == []
    assert main._stat_mismatch("Adele", {**ADELE, "str": "70000"}) == ["STR"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
