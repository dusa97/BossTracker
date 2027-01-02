"""Boss scan: reading the map title, the clock and the pickup lines, and when a boss counts as cleared."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np

import boss_watch as bw
import main


def put(img, text, x, y, color=235):
    m = main._tip_render(text)
    img[y + 1:y + 1 + m.shape[0], x + 1:x + 1 + m.shape[1]][m] = 20
    img[y:y + m.shape[0], x:x + m.shape[1]][m] = color


def screen():
    return np.full((150, 1920, 3), 60, np.uint8)


def clock(img, text):  # "19:58"
    on = {v: k for k, v in bw._SEG.items() if v is not None}
    x, y = 862, 70
    t = bw._time_left()
    img[y - 10:y + 40, x - 10:x + 190] = 10
    img[y:y + 9, x:x + 63][t] = 250
    for dx, c in zip(bw._DIGIT_X, text.replace(":", "")):
        for lit, (sx, sy) in zip(on[int(c)] if c != " " else "0" * 7, bw._SEG_AT):
            if lit == "1":
                img[y - 1 + sy - 1:y + 1 + sy, x + dx + sx - 1:x + dx + sx + 2] = (255, 200, 40)


# every map name in the list reads as its own boss and difficulty
for boss, name in bw._titles():
    for tier in bw.TIERS:
        s = screen()
        put(s, "Some Street", 50, 28, 170)
        put(s, f"{name} <{tier}>", 50, 44, 245)
        got = bw.read_title(s)
        assert got and got[:2] == (boss, tier), (name, tier, got)
s = screen()
put(s, "Henesys", 50, 44, 245)
assert bw.read_title(s) is None and bw.read_title(np.full((150, 1920, 3), 250, np.uint8)) is None
put(s, "Brand New Map Name <Hard>", 50, 24, 245)
assert bw.read_title(s)[:2] == ("?", "Hard")
for name in ("Cursed Temple of Thebes", "Old Horizon", "Temple", "of Tears", "Final Horizon Gate", "Another Fading Lights"):  # alike, but no boss map
    s = screen()
    put(s, f"{name} <Hard>", 50, 44, 245)
    assert bw.read_title(s)[:2] == ("?", "Hard"), (name, bw.read_title(s))

for t, secs in ((" 9:58", 598), ("19:07", 1147), ("23:46", 1426), (" 4:59", 299), (" 0:05", 5)):
    s = screen()
    clock(s, t)
    assert bw.read_timer(s) == secs, (t, bw.read_timer(s))
assert bw.read_timer(screen()) is None
s = screen()
clock(s, " 9:57")
assert bw.read_clock(s) == (597, False)
p = bw._practice()
s[70 + 49:70 + 49 + p.shape[0], 862 + 52:862 + 52 + p.shape[1]][p] = 240
assert bw.read_clock(s) == (597, True)
s = screen()
clock(s, " 9:57")
s[70 + 49:70 + 49 + p.shape[0], 862 + 77:862 + 77 + p.shape[1]][p] = 240  # "PHASE PRACTICE MODE"
assert bw.read_clock(s) == (597, True)

s = screen()
put(s, "Fort Asura", 48, 32, 170)
put(s, "Ritual Altar", 48, 50, 245)
assert bw.read_title(s) == ("akechi mitsuhide", "Normal", "Ritual Altar")
for name in ("Temple 5th Floor", "Temple 4th Floor", "Hieizan Temple Plaza", "Temple 1st Floor"):  # Princess No has no difficulty
    s = screen()
    put(s, f"Hieizan : {name}", 50, 12, 245)
    got = bw.read_title(s)
    assert (got == ("princess no", "Normal", name)) if "5th" in name else got is None, (name, got)

# every drop in the tracker is found under its game name, and no other drop of that boss with it
for (boss, tier), items in main.BOSS_DROPS.items():
    for item in items:
        for text in (f"You have gained an item ({bw.game_names(item)[0]}..)", f"{bw.game_names(item)[0]}.. x1 earned. (Equip)"):
            s = np.full((446, 430, 3), 70, np.uint8)
            m = main._tip_render(text)
            put(s, text, 424 - m.shape[1], 150)
            put(s, "Hard Cube x1 earned. (Use)", 250, 164)
            assert bw.read_loot(s, items) == {item}, (boss, tier, item, bw.read_loot(s, items))
s = np.full((446, 430, 3), 70, np.uint8)
put(s, "Damaged Black Heart x1 earned. (Etc)", 180, 150)
put(s, "Intense Power.. x1 earned. (Etc)", 200, 164)
assert bw.read_loot(s, ["Black Heart", "Berserked"]) == {bw.CRYSTAL}

# names that look alike are not taken for the drop (the first one really happened, on Seren)
for name, item in (("Mitra's Nodesto..", "Mitra Rage"), ("Dreamy Bait", "Dreamy Belt"), ("Dreamy Penda..", "Dreamy Belt"), ("Berserker Ring", "Berserked"), ("Black Heaven E..", "Black Heart"),
                   ("Black Heartbrea..", "Black Heart"), ("Exceptional Her..", "Exceptional Hammer (Belt)"), ("Genesis Banda..", "Genesis Badge"), ("Guardian Angel Slime..", "Slime Ring"),
                   ("Will's Spellbo..", "Cursed Red Spellbook")):
    for text in (f"{name} x1 earned. (Use)", f"You have gained an item ({name})"):
        s = np.full((446, 430, 3), 70, np.uint8)
        put(s, text, 424 - main._tip_render(text).shape[1], 150)
        assert bw.read_loot(s, [item]) == set(), (name, item)

# when a boss counts as cleared
D = {("will", "Hard"): ["Cursed Red Spellbook"]}


def play(steps):
    w, out = bw.Watcher(D), []
    for now, title, secs, seen in steps:
        w.title(title, now)
        out += w.timer(secs, now) + w.loot(seen)
    return out


W = ("will", "Hard", "x")
won = [("boss", "will", "Hard")]
lobby = [(0, W, 598, set()), (5, W, 593, set()), (10, W, 1198, set()), (11, W, 1197, set())]
assert play(lobby) == []
assert play(lobby + [(60, W, 298, set()), (61, W, 297, set()), (62, W, 296, set())]) == won
assert play(lobby + [(60, W, 298, set()), (61, W, 1147, set())]) == []  # one odd look isn't a clear
assert play(lobby + [(60, W, 5, set()), (64, W, 1, set()), (65, None, None, set()), (72, W, 1136, set())]) == []  # between two phases
slow = lobby + [(t, W, 1208 - t, set()) for t in range(12, 1000)]
assert play(slow) == []  # a long fight passes 5:00 by itself
assert play(slow + [(1100, W, 3, set()), (1103, W, 105, set())]) == []
assert play(slow + [(1001, W, 299, set()), (1002, W, 298, set())]) == won
assert play(lobby + [(60, W, None, {bw.CRYSTAL}), (61, W, None, {bw.CRYSTAL, "Cursed Red Spellbook"}), (62, W, None, {"Cursed Red Spellbook"})]) \
    == won + [("drop", "will", "Hard", "Cursed Red Spellbook")]
A = ("akechi mitsuhide", "Normal", "Ritual Altar")  # the same map name outside, in the waiting room and in the fight
outside = [(t, A, None, set()) for t in range(60)]
inside = [(60, A, 598, set()), (70, A, 1798, set()), (71, A, 1797, set())]
assert play(outside + inside) == []
assert play(outside + inside + [(90, A, 299, set()), (91, A, 298, set())] + [(t, A, None, set()) for t in range(92, 200)]) == [("boss", "akechi mitsuhide", "Normal")]
gone = lobby + [(t, None, None, set()) for t in range(12, 40)]
assert play(gone + [(40, None, None, {bw.CRYSTAL})]) == []  # left without a clear, then another boss's crystal
assert play([(0, (None, "Hard", "Gloomy Corridor"), 600, {bw.CRYSTAL})]) == []
B = ("?", "Hard", "")  # a map name that isn't in the list belongs to the boss you are in, and is nothing by itself
assert play([(t, B, 600 - t, set()) for t in range(4)] + [(50, B, 299, set()), (51, B, 298, set())]) == []
assert play(lobby + [(t, B, 1208 - t, set()) for t in range(12, 90)] + [(90, B, 299, set()), (91, B, 298, set())]) == won

w = bw.Watcher(D)  # a practice clear doesn't count, a real one of the same boss after it does
out = []
for now in range(0, 60):
    w.title(W, now)
    out += w.timer(1200 - now if now < 50 else 350 - now, now, practice=now % 7 != 3)
assert w.practice and out == [] and w.loot({bw.CRYSTAL}) == []
for now in range(60, 120):
    w.title(W, now)
    out += w.timer(1260 - now if now < 110 else 409 - now, now)
assert out == won
print("boss watch ok")
