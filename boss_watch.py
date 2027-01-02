"""Watches the game while you do bosses: which boss you are in, when it is cleared and which drops you picked up.

It only looks at the screen. Three things tell everything:
  * the map title at the top left, such as "Final Horizon <Hard>": the boss and the difficulty
  * the timer at the top: when a boss dies, the fight timer jumps to 5 minutes
  * the pickup lines at the lower right, such as "Intense Power.. x1 earned. (Etc)"
Title and pickup lines are 12 px Arial without smoothing, so they are found by drawing the wanted text the same way
(`render`, given by main.py) and comparing shapes. Positions are at 100% UI size."""
import functools

import numpy as np

render = None  # main._tip_render

# boss -> names of its maps: the waiting room first (all of these from the game's own map list), then the fight maps
MAPS = {
    "zakum": ["Entrance to Zakum Altar"],
    "von bon": ["East Garden", "Temporal Crevasse", "Von Bon's Realm"],
    "pierre": ["West Garden", "Afternoon Tea Table"],
    "crimson queen": ["South Garden", "Castle Crimson"],
    "vellum": ["North Garden", "Abyssal Cave"],
    "papulatus": ["Deep Inside the Clocktower"],
    "magnus": ["Heliseum Heights Entry"],
    "guardian angel slime": ["Guardian Angel Slime Altar", "Ramuramu Temple", "Silent Altar"],
    "lotus": ["Core Entrance", "Guarding Core", "Liberated Core", "Frenzied Ship", "Silent Ship"],
    "damien": ["Path to the World Tree Summit", "World Tree Summit"],
    "lucid": ["Nightmare Clocktower", "Dreaming Forest", "Crumbling Clocktower"],
    "will": ["Radiant Throne", "Diffraction Hall", "The Deep Mirror", "Fading Light"],
    "gloom": ["Facing the Eye of the Void", "Eye of the Void"],
    "vhilla": ["Altar of Desire Entrance", "Altar of Desire"],
    "darknell": ["Final Horizon Fore", "Final Horizon"],
    "blackmage": ["Giant's Heart"],
    "seren": ["Palace Main Hall"],
    "kalos": ["Castle Wall"],
    "first adversary": ["From Whence Will Flows"],
    "kaling": ["Four Seasons Pavilion"],
    "limbo": ["Temple of Tears"],
    "baldrix": ["Phantasmal Night Sanctum"],
    "malefic star": ["Temple of the Radiant Star"],
    "jupiter": ["Cycle of Authority and Disorder"],
    "bellona": ["Exile's Gorge", "Cursed Temple of Thenia"],
}
# Bosses without a difficulty in the title: the map name alone, and the names of other maps that look almost the same.
PLAIN = {"Temple 5th Floor": ("princess no", "Normal", [f"Temple {n} Floor" for n in ("1st", "2nd", "3rd", "4th")]),
         "Ritual Altar": ("akechi mitsuhide", "Normal", [])}  # also the name of the map outside
NOT_TRACKED = ["Cygnus Garden", "Gloomy Corridor", "Forgotten Twilight"]  # other bosses with a difficulty in the title
TIERS = ("Easy", "Normal", "Hard", "Chaos", "Extreme")
CRYSTAL = "Intense Power"  # every boss drops its crystal
# How a drop is called in the game, where the tracker calls it differently. The game cuts long names ("Prototype Etheri..").
GAME_NAMES = {
    "daybreak": ["Daybreak Pend"],
    "slime ring": ["Guardian Angel R", "Guardian Angel.. x1"],  # not her soul shard, "Guardian Angel Slime.."
    "magic eye patch": ["Magic Eyepatch"],
    "mitra rage": ["Mitra's Rage"],
    "source of suffering": ["Source of Suff"],
    "cursed red spellbook": ["Will's Cursed", "Cursed Red Sp", "Cursed Blue Sp", "Cursed Green Sp", "Cursed Yellow S"],
    "eternal armor box (kalos)": ["Eternal Armor", "Eternal Twisted"],
    "eternal armor box (limbo)": ["Eternal Armor", "Eternal Twisted"],
}
# Other items with almost the same name: the one that fits better wins.
DECOYS = {"black heart": ["Damaged Black", "Black Heartb"], "dreamy belt": ["Dreamy Bait"],
          **{f"exceptional hammer ({x})": ["Exceptional He"] for x in ("belt", "earrings", "eye acc", "face acc", "medal")}}

TITLE_BOX = (0, 0, 620, 72)
TIMER_BOX = (-240, 40, 480, 110)  # from the middle of the top
LOOT_W = 430


def game_names(item):
    low = item.lower()
    return GAME_NAMES.get(low) or [item[:14].rstrip()]


def _ink(rgb, level):
    """Bright strokes that stand out from a darker pixel next to them (so a bright background doesn't count)."""
    v = rgb.min(-1).astype(np.int16)
    p = np.pad(v, 1, mode="edge")
    low = np.minimum.reduce([p[1:-1, :-2], p[1:-1, 2:], p[:-2, 1:-1], p[2:, 1:-1], p[2:, 2:]])
    return (v > level) & (v - low > 35)


class Finder:
    """Looks for many texts in one mask; the costly part is shared."""

    def __init__(self, mask):
        self.m = mask.astype(np.float32)
        self.size = tuple(1 << int(n + 15).bit_length() for n in mask.shape)
        self.f = np.fft.rfft2(self.m, self.size)
        self.ii = np.pad(self.m.astype(np.float64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))

    def best(self, text):
        """(score, x, y): 1.0 = every pixel, pixels that don't belong count against it."""
        t = _shape(text)
        (H, W), (h, w) = self.m.shape, t.shape
        if h > H or w > W:
            return 0.0, 0, 0
        hit = np.fft.irfft2(self.f * np.conj(_shape_fft(text, self.size)), self.size)[:H - h + 1, :W - w + 1]
        ii = self.ii
        score = (2 * hit - (ii[h:, w:] - ii[:-h, w:] - ii[h:, :-w] + ii[:-h, :-w])) / t.sum()
        y, x = np.unravel_index(np.argmax(score), score.shape)
        return float(score[y, x]), int(x), int(y)


    def has(self, text):
        """Is exactly this text there? Every letter has to fit: "Mitra's Nodesto.." looks a lot like "Mitra's Rage"."""
        score, x, y = self.best(text)
        if score < 0.65:
            return False
        t, drift = _shape(text), 0
        for a, b in _letters(text):
            fit, at = 0.0, 0
            for d in (drift, drift - 1, drift + 1):  # the game spaces words a little differently
                x0 = x + a + d
                got = self.m[y:y + t.shape[0], max(0, x0):x0 + b - a] > 0
                if got.shape == (t.shape[0], b - a):
                    f = (2 * (got & t[:, a:b]).sum() - got.sum()) / t[:, a:b].sum()
                    if f > fit + 0.01:
                        fit, at = f, d
            if fit < 0.6:
                return False
            drift = at
        return True


@functools.lru_cache(maxsize=None)
def _letters(text):
    """[(first, last + 1 column)] of the letters in the drawn text (touching ones together)."""
    edges = np.flatnonzero(np.diff(np.r_[0, _shape(text).any(0).astype(np.int8), 0]))
    return [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2])]


@functools.lru_cache(maxsize=None)
def _shape(text):
    m = render(text)
    rows = np.where(m.any(1))[0]
    return m[rows.min():rows.max() + 1]


@functools.lru_cache(maxsize=256)
def _shape_fft(text, size):
    return np.fft.rfft2(_shape(text).astype(np.float32), size)


@functools.lru_cache(maxsize=1)
def _titles():
    return [(boss, n) for boss, names in MAPS.items() for n in names] + [(None, n) for n in NOT_TRACKED]


def read_title(rgb):
    """(boss, difficulty, map name) from the top left of the game. Boss None = not a tracked boss, "?" = a map name that
    isn't in the list (a fight map of some boss). None when there is no difficulty in the title."""
    x, y, w, h = TITLE_BOX
    mask = _ink(rgb[y:y + h, x:x + w], 165)
    if not mask.any():
        return None
    f = Finder(mask)
    score, tier, tx, ty = max((s, t, x, y) for t in TIERS for s, x, y in (f.best(f"<{t}>"),))
    if score < 0.7:
        for name, (boss, tier, others) in PLAIN.items():
            s = f.best(name)[0]
            if s >= 0.8 and all(f.best(o)[0] < s for o in others):
                return boss, tier, name
        return None
    best = (0.0, None, None)
    for boss, name in _titles():
        s = _name_left_of(mask, name, tx, ty)
        if (round(s, 2), len(name)) > (round(best[0], 2), len(best[2] or "")):
            best = (s, boss, name)
    return (best[1], tier, best[2]) if best[0] >= 0.7 else ("?", tier, "")


def _name_left_of(mask, name, x1, y):
    """How well this map name fits right before x1, where the difficulty starts. Word by word from the right, because the
    game spaces words a little differently; every word has to be there."""
    total = 0.0
    for word in reversed(name.split()):
        m = render(word)[2:13]  # from the top of the capitals down to the tails
        h, w = m.shape
        fit = (0.0, 0)
        for y0 in (y - 1, y, y + 1):
            for x0 in range(x1 - w - 8, x1 - w):
                if x0 >= 0 and y0 >= 0:
                    got = mask[y0:y0 + h, x0:x0 + w]
                    if got.shape == m.shape:
                        fit = max(fit, (float((2 * (got & m).sum() - got.sum()) / m.sum()), x0))
        if fit[0] < 0.55:
            return 0.0
        total += fit[0] * len(word)
        x1 = fit[1]
    return total / len(name.replace(" ", ""))


_TIME_LEFT = """
..###.......#####.#.....................#............##..#.....
######........#.........................#...........#....#.....
###.###.......#.......###.##....###.....#......###.####.####...
###.####......#...#...#..#..#...#.#.....#.....##.#..#....#.....
###...##......#...#...#..#..#..#...#....#.....#..##.#....#....#
########......#...#...#..#..#..#####....#.....####..#....#.....
#######.......#...#...#..#..#..#........#.....#.....#....#.....
#######.......#...#...#..#..#..##.......#.....#.....#....#.....
..###.........#...#...#..#..#...###.....####...###..#.....##..#
""".split()
_PRACTICE = """
.######..######.....###....############..##..#####..#####........##....###..#####...######..######
.###.##..##..##....####...##...#..###...##..##.....###...........##....##..##...##..##..##..##.#..
##...##..##...#....##.#...##.......#....##..##.....##...........####..###..##...##..#...##..##....
##...##.##...##...##..#...##......##....##..#......#####........####..###..#....##.##...##..#####.
###.###.#######...##..##..#.......##....##.##......#####........####.####.##....#..##...##.######.
######..######....##..##..#.......##....##.##......##...........######.##.##....#..##...##.##.....
##......##..##...#######.##.......##....#..##......#...........##..###.##.##...##..##...#..##.....
#.......##..##...##...##.###......#.....#..###.#..######.......##..##..##.###.###..######..#####..
#.......#....##.##....##..#####...#....##...####..######.......##......##..#####...#####...#####..
""".split()  # the label under the clock
_DIGIT_X, _SEG_AT = (75, 95, 142, 163), ((8, 1), (2, 8), (15, 8), (8, 15), (2, 22), (15, 22), (8, 29))
_SEG = {"1110111": 0, "0010010": 1, "1011101": 2, "1011011": 3, "0111010": 4, "1101011": 5, "1101111": 6, "0101111": 6,
        "1010010": 7, "1110010": 7, "1111111": 8, "1111011": 9, "1111010": 9, "0000000": None}


@functools.lru_cache(maxsize=1)
def _time_left():
    return np.array([[c == "#" for c in r] for r in _TIME_LEFT])


@functools.lru_cache(maxsize=1)
def _practice():
    return np.array([[c == "#" for c in r] for r in _PRACTICE])


def read_clock(rgb):
    """(seconds on the game's "Time Left" clock at the top or None, is it practice mode)."""
    mid = rgb.shape[1] // 2
    x0, y0, w, h = mid + TIMER_BOX[0], *TIMER_BOX[1:]
    a = rgb[y0:y0 + h, max(0, x0):x0 + w]
    t = _time_left()
    f = Finder(a.min(-1) > 150)
    hit = np.fft.irfft2(f.f * np.conj(np.fft.rfft2(t.astype(np.float32), f.size)), f.size)[:a.shape[0] - 8, :a.shape[1] - 62]
    ii = f.ii
    score = (2 * hit - (ii[9:, 63:] - ii[:-9, 63:] - ii[9:, :-63] + ii[:-9, :-63])) / t.sum()
    y, x = np.unravel_index(np.argmax(score), score.shape)
    if score[y, x] < 0.7 or x + 182 > a.shape[1] or y + 32 > a.shape[0] or y < 1:
        return None, False
    p, practice = _practice(), False
    for dy in (48, 49, 50):
        for dx in range(45, 90):  # "PRACTICE MODE" or, further right, "PHASE PRACTICE MODE"
            got = a[y + dy:y + dy + p.shape[0], x + dx:x + dx + p.shape[1]].min(-1) > 150
            practice = practice or (got.shape == p.shape and (2 * (got & p).sum() - got.sum()) / p.sum() > 0.6)
    lit = (a[..., 0] > 150) & (a[..., 1] > 95)
    out = []
    for dx in _DIGIT_X:
        seg = "".join("1" if lit[y - 1 + sy - 1:y + 1 + sy, x + dx + sx - 1:x + dx + sx + 2].mean() > 0.5 else "0" for sx, sy in _SEG_AT)
        if seg not in _SEG:
            return None, practice
        out.append(_SEG[seg])
    m10, m, s10, s = out
    if m is None or s10 is None or s is None or s10 > 5:
        return None, practice
    return ((m10 or 0) * 10 + m) * 60 + s10 * 10 + s, practice


def read_timer(rgb):
    return read_clock(rgb)[0]


def read_loot(rgb, items):
    """Which of these drops (tracker names), and CRYSTAL, have a pickup line on the screen now. `rgb` is the part of the
    game where the lines are (see loot_box)."""
    f = Finder(_ink(rgb, 130))
    out = set()
    if f.best(CRYSTAL)[0] >= 0.65:  # nothing else a boss drops looks like it
        out.add(CRYSTAL)
    for item in items:
        fit = max((f.best(n)[0] for n in game_names(item) if f.has(n)), default=0)
        if fit and all(f.best(d)[0] < fit - 0.02 for d in DECOYS.get(item.lower(), ())):
            out.add(item)
    return out


def loot_box(w, h):
    """(x, y, w, h) of the pickup lines in a game picture of this size."""
    return w - LOOT_W, int(h * 0.55), LOOT_W, int(h * 0.35)


def read_boxes(w, h):
    """Every part of a game picture of this size that is read: nothing may cover these."""
    return [TITLE_BOX, (w // 2 + TIMER_BOX[0], *TIMER_BOX[1:]), loot_box(w, h)]


class Watcher:
    """Follows the run. `drops` is {(boss, difficulty): [item]}. look() takes what was read and returns what is new:
    ("boss", boss, difficulty) when a boss is cleared and ("drop", boss, difficulty, item) for a drop."""

    def __init__(self, drops):
        self.drops = drops
        self.run = None       # (boss, difficulty) you are in
        self.cleared = False  # this run is finished: picking up now
        self.ends = None      # when the fight timer runs out
        self.five = 0         # looks in a row with the 5 minute timer
        self.got = set()
        self.real = 10        # looks in a row at the clock without the practice mode label under it
        self.seen = None      # when a boss title or the clock was last seen

    def wants(self):
        """Items to look for in the pickup lines now."""
        return self.drops.get(self.run, []) if self.run else []

    def title(self, got, now):
        if got or self.seen is None:
            self.seen = now
        if not got:  # cutscenes and loading screens hide the title for a few seconds; longer = you left the boss
            if self.run and now - self.seen > 20:
                self.run, self.cleared, self.ends, self.five, self.got = None, False, None, 0, set()
            return
        boss, tier, _name = got
        if boss == "?":  # one more map of the boss you are in
            return
        run = (boss, tier) if boss else None
        if run != self.run:
            self.run, self.cleared, self.ends, self.five, self.got = run, False, None, 0, set()

    @property
    def practice(self):
        """Practice mode clears don't count. The label can be covered for a moment, so it holds for 10 looks."""
        return self.real < 10

    def timer(self, secs, now, practice=False):
        self.real = 0 if practice else self.real + (secs is not None)
        if secs is not None:
            self.seen = now
        if secs is None or not self.run or self.cleared or self.practice:
            return []
        if 240 < secs <= 300 and self.ends is not None and abs(self.ends - now - secs) > 20:
            self.five += 1
            return self._clear() if self.five >= 2 else []
        self.five = 0
        if secs > 60 or self.ends is None:  # the short clocks between two phases aren't the fight timer
            self.ends = now + secs
        return []

    def loot(self, seen):
        out = []
        if self.run and seen and not self.practice:
            out = [] if self.cleared else self._clear()
            for item in seen - self.got - {CRYSTAL}:
                self.got.add(item)
                out.append(("drop", *self.run, item))
        return out

    def _clear(self):
        self.cleared = True
        return [("boss", *self.run)]
