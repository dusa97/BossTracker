"""Reads the in-game Inventory (Equip and Etc tabs), the Use bag ("Bosses" tab) and the Trace Restoration window from a screenshot, and works out
how many spares that is. Pictures only: every item is compared with the game's own icon, so nothing has to be hovered."""
import base64
import io
import zlib

import numpy as np
from PIL import Image

# key: (name, maplestory.io item id)
RESOURCES = {
    "pitched_core": ("Pitched Star Core", "4037450"), "dawn_core": ("Dawn Star Core", "4037449"), "star_core": ("Star Core", "4037448"),
    "speck": ("Star Speck", "4037446"), "shining": ("Shining Star Speck", "4037447"),
    "dawn_crystal": ("Dawn Whisper Crystal", "4001955"), "pitched_crystal": ("Pitched Whisper Crystal", "4001956"),
}
PIECES = {  # 10 of one kind = one Eternal armor part; "upper" = hat, top, bottom or shoulder, "lower" = shoes, gloves or cape
    "kalos": ("Kalos's Residual Determination", "2634472", "upper"), "adversary": ("Echo of Ancient Resolve", "2830304", "upper"),
    "kaling": ("Ferocious Beast Entanglement Ring", "2635747", "upper"), "malefic": ("Blissful Fantasy Shard", "2831103", "upper"),
    "limbo": ("Distorted Ambition", "2638063", "lower"), "baldrix": ("Trace of Eternal Loyalty", "2639252", "lower"),
    "jupiter": ("Lingering Twisted Desire", "2831104", "lower"), "bellona": ("Enduring Vengeance", None, "lower"),
}
FRAGMENTS = {  # 2 of these = 1 piece
    "kalos_half": ("Kalos's Residual Determination Fragment", "2636606", "kalos"), "adversary_half": ("Whisper of Ancient Resolve", "2830305", "adversary"),
    "kaling_half": ("Ferocious Entanglement Ring Fragment", "2636607", "kaling"), "malefic_half": ("Blissful Fantasy Fragment", "2831408", "malefic"),
}
GEAR = {  # gear that is not in the Flame Calculator's picture list (the two Guardian Angel Rings look the same)
    "Dawn Guardian Angel Ring": "1113316", "Superior Gollux Ring": "1113075", "Reinforced Gollux Ring": "1113074", "Meister Ring": "1113055",
    "Kanna's Treasure": "1113155", "Endless Terror": "1113306", "Whisper of the Source": "1113341", "Blissful Nightmare": "1113360",
    "Estella Earrings": "1032330", "Black Heart": "1672076", "Total Control": "1672095", "Genesis Badge": "1182285",
    "Seven Days Badge": "1182200", "Royal Black Metal Shoulder": "1152170",
}
SHOULDERS = {"W": "1152212", "M": "1152213", "B": "1152214", "T": "1152215", "P": "1152216"}  # Eternal Shoulder per class
DAWN = ("Dawn Guardian Angel Ring", "Daybreak Pendant", "Estella Earrings", "Twilight Mark")
PITCHED = ("Berserked", "Magic Eye Patch", "Source of Suffering", "Commanding Force Earring", "Dreamy Belt", "Endless Terror",
           "Black Heart", "Total Control")
# Plain Star Cores restore gear up to Lv. 200 that belongs to a set. ponytail: only the sets that are sure; add others when they come up.
SET_GEAR = ("Absolab ", "Arcane Umbra ", "CRA ", "Chaos Vellum's Helm", "Superior Gollux ", "Reinforced Gollux ", "Dominator Pendant",
            "Papulatus Mark", "Golden Clover Belt", "Royal Black Metal Shoulder", "Meister Ring")
CRYSTALS = {"dawn": 65, "pitched": 130}  # Whisper Crystals for one item at Fabian
TOTAL_CONTROL_CRYSTALS = 480
POINTS = {  # Trace Restoration points for one restore (MapleStory Wiki, Star Force Enhancement); a name or the start of it
    "Kanna's Treasure": 392, "Dominator Pendant": 431, "Papulatus Mark": 462, "CRA ": 495, "Absolab ": 588, "Reinforced Gollux ": 607,
    "Daybreak Pendant": 646, "Superior Gollux ": 697, "Dawn Guardian Angel Ring": 844, "Arcane Umbra ": 960, "Eternal ": 2312,
    **dict.fromkeys(PITCHED, 1680), **dict.fromkeys(("Whisper of the Source", "Blissful Nightmare", "Oath of Death", "Original Sin of Pride"), 2500),
}
POINTS_BOX = (162, 244, 50, 15)  # the number, relative to the Trace Restoration window's title
# "553" in that window's font (dark on light). Windows reads a lone digit badly, so this goes in front of the number.
_POINTS_LEAD = (
    "eNpFzzEOwjAMBdB/tNyiR4C97Vx6BdSZrbCxMSLRKgOMcfLNdTDFLX95sfQdJYnMmpgcXUJSbHJENVn4q3Btiuib+sI3jsQOqCNvOKiokzrEiM"
    "ATRhU6tix37NkioKajKhWqJ9swX9A71uQZfSklE3AS7bBO4U/Jxg7TFcNKg2k05gY4FkceDcJQsq1JkhWLXSD2OPvtxhIuQ9pY8gHQL8sv")

_DIGITS = {  # the stack count in a slot's corner: "#" black outline, "o" the white to blue number, 11 rows
    "0": "..####.. .#oooo#. #o####o# #o#..#o# #o#..#o# #o#..#o# #o#..#o# #o#..#o# #o####o# .#oooo#. ..####..",
    "1": "...## .##o# #ooo# ###o# ..#o# ..#o# ..#o# ..#o# ..#o# ..#o# ..###",
    "2": "..####.. .#oooo#. #o####o# ##...#o# .....#o# ...##o#. ..#oo#.. .#o##... #o###### #oooooo# ########",
    "3": "..####.. .#oooo#. #o####o# ###..#o# ..####o# ..#ooo#. ..####o# ##...#o# #o####o# .#oooo#. ..####..",
    "4": ".....##. ....#o#. ...#oo#. ..#o#o#. .#o##o#. #o###o## #oooooo# #####o## ....#o#. ....#o#. ....###.",
    "5": "######## #oooooo# #o###### #o####.. #ooooo#. .#####o# .....#o# ##...#o# #o####o# .#oooo#. ..####..",
    "6": "...####. ..#ooo#. .#o####. #o####.. #ooooo#. #o####o# #o#..#o# #o#..#o# #o####o# .#oooo#. ..####..",
    "7": "######## #oooooo# ######o# ....#o#. ....#o#. ...#o#.. ...#o#.. ..#o#... ..#o#... .#o#.... .###....",
    "8": "..####.. .#oooo#. #o####o# #o#..#o# #o####o# .#oooo#. #o####o# #o#..#o# #o####o# .#oooo#. ..####..",
    "9": "..####o. .#oooo#. #o####o# #o#..#o# #o#..#o# #o####o# .#ooooo# ..####o# .#####o# .#oooo#. .#####..",
}
_TITLES = {  # the yellow window titles
    "inventory": "##..##...##.##....##.#####..###..##..######...###...######..#....# ##..###..##..#....#..#####..###..##..######.######..#######.##..## ##..###..##..#...##..##.....###..##....##...##...##.##...##..#..## ##..####.##..##..##..##.....####.##....##...##...##.##...##..##.#. ##..##.#.##..##..#...#####..##.#.##....##...##...##.##..###..####. ##..##.####...#.##...#####..##.####....##...##...##.######....##.. ##..##..###...####...##.....##..###....##...##...##.##..##....##.. ##..##..###...####...#####..##..###....##...######..##...##...##.. ##..##..###....##....#####..##...##....##.....###...##...##...##..",
    "bag": "#####.....##......####. ##.###....###....#####. ##..##...####...##..... ##..##...##.#...##..... #####....#..##..##..... ##.###..###.##..##...## ##..##..######..##...## ##.###..#....##..###### #####..##....##...####.",
    "points": "######.#####.....###....####...#####......#####...######..#####.######..####...######.....###..######..##...####..###...## ######.######....###....####...#####......######..#####..###.#..######.######..#######....###..######..##..######.###...## ..##...##..##...####...##......##.........##..##..##.....##.......##...##...##.##...##...####....##....##.##...##.####..## ..##...##..##...##.#...##......##.........##..##..##.....##.......##...##...##.##...##...##.#....##....##.##...##.##.#..## ..##...##.###...#..##..##......#####......##.###..#####...####....##...##...##.##.####...#..##...##....##.##...##.##.##.## ..##...#####...###.##..##......#####......#####...#####......##...##...##...##.######...###.##...##....##.##...##.##..#.## ..##...##.##...######..##......##.........##.##...##.........##...##...##...##.##..##...######...##....##.##...##.##..#### ..##...##..##..#....##..####...#####......##..##..#####..######...##...######..##...##..#....##..##....##..######.##...### ..##...##...#.##....##..####...#####......##...#..#####..#####....##.....###...##...##.##....##..##....##...###...##...###",
}
# Bellona's piece is newer than the public picture list, so its picture comes from a screenshot.
_BELLONA = (
    "iVBORw0KGgoAAAANSUhEUgAAACoAAAAqCAMAAADyHTlpAAAAwFBMVEXfQT2eKCXPDxk0GR3GPUS7kJe3d4CyQT2fPUz/vcf1oJ51P0B/Li3u7u"
    "76pKT+y8H5Z3f8mJ36trPvHiPrFRknAgZLBAz2hIrSRUr5WWfzRUzPVmWtCiPTOTWRBhnSh43OlprqOTmtR1BwAgu1d3ytNTgVAQPTpKnRZ3PT"
    "VFeUNTXzKC/4eYWuU1rLeIHtdnb3O0bDLCZ4Sk6vYmvUFiTxVVicW2EtJieUVVvRmaF7Nzq7VGK7g4iQQUHXdn6vCxdeKz/3AAAAQHRSTlP///"
    "//////////////AP//////////////////////////////////////////////////////////////////1XwHFwAAAgtJREFUeNrV1Gdv2zAQ"
    "BmDZ3YPHpUVta8t7r6z//69yTNwish25n1qUEDSAB6f3KJEG+eNh/G1aESJA3KJx7SdTP3aEcOA6TeK40lffdf34kW0gy8ARV+ih9nFsS1K7OD"
    "zAkW0ySC5pPEnvfPdjMfxiGAbCsiyzkcpg5Thn9JB+2JE8XYRh+F1DK+uPBoxlmxmlvE2nk92OkOEiHEAGlmVa5mg+ZxY0l7TOCfnxsxcCIHtC"
    "aY480wLPa9h5gGlOjr3FAN8cmZGpItOcK5TYmzhv6/OEaIkQpVRrJeXcBoiiSCRnNG8eeq+yrxgTkjEpmW2PxxFcUOoWGPPJVJJxRmccLbPlOA"
    "Avhrf0QEgaQqlTMsYFo9oGLBjLANyYwhvqp8tjiEX7kqMUaDlFKx0s6rar5ulyCBZOj5YUZ5Lima0ZUtc9z0o0VXPuaElRCsqR2pi5RfUDNjVQ"
    "rEU9pA6lrU+QrF6qtigVvyhvBVh9PWJVhVRHPR04aTrArOpYBfrtWAwpt2FC4sf36akoMA9pE1dJB+VaihdpuNOuZYgfQGkpkYZu54pdc6X4qx"
    "z8LnqdYjtcSvlNy7rqpNg6Sl0zbOiYdE0WD/Bf1TmLtFF+7dfv0wAD2CgfyPYOt4ZThuuUB7hWiiEh+/3qvurKGgQAblEsCVne2gkRTvZpusXb"
    "8gbN83s8f/rXu/b/TJ8BRI94PPolBsgAAAAASUVORK5CYII="
)
_FILL = np.array([(255, 255, 255)] * 5 + [(238, 255, 255), (221, 238, 255), (187, 221, 255), (170, 204, 255), (153, 204, 255), (0, 0, 0)])
_TAB_ON, _TAB_OFF = (54, 184, 208), (108, 119, 133)
SLOT = 42


def _rows(text):
    return np.array([list(r) for r in text.split()])


_DIGIT_MASKS = {k: ((t := _rows(v)) == "#", t == "o") for k, v in _DIGITS.items()}


def title_mask(which):
    """The title as a mask with empty space in front, so "INVENTORY" isn't found inside "EQUIPMENT INVENTORY"."""
    return np.pad(_rows(_TITLES[which]) == "#", ((0, 0), (24, 0))).astype(np.float32)


def yellow(rgb):
    a = rgb.astype(np.int16)
    return ((a[..., 0] > 170) & (a[..., 1] > 170) & (a[..., 2] < 110)).astype(np.float32)


def _is(rgb, x, y, color):
    return 0 <= y < rgb.shape[0] and 0 <= x < rgb.shape[1] and bool((np.abs(rgb[y, x].astype(int) - color) <= 12).all())


def open_tab(rgb, t):
    """Open tab of the wide Inventory window (0 Equip, 1 Use, 2 Etc. ... 5 Dec.) with its title at t; None if it isn't the wide one."""
    at = [(t[0] + 19 + 130 * k, t[1] + 23) for k in range(6)]
    on = [k for k, (x, y) in enumerate(at) if _is(rgb, x, y, _TAB_ON)]
    return on[0] if len(on) == 1 and sum(_is(rgb, x, y, _TAB_OFF) for x, y in at) == 5 else None


def bosses_tab(rgb, t):
    return _is(rgb, t[0] + 2, t[1] + 256, _TAB_ON)


def slots(rgb, t, which):
    """[slot picture] of the whole grid (only slots that are fully on the screen)."""
    at = ([(t[0] + 16 + 46 * c + c // 4 * 2, t[1] + 89 + 46 * r) for r in range(8) for c in range(16)] if which == "inventory" else
          [(t[0] + 107 + 46 * c, t[1] + 118 + 46 * r) for r in range(10) for c in range(4)])
    return [rgb[y:y + SLOT, x:x + SLOT].astype(np.int16) for x, y in at if x >= 0 and y >= 0 and x + SLOT <= rgb.shape[1] and y + SLOT <= rgb.shape[0]]


def _used(slot):
    return int((slot[6:36, 6:36].max(-1) - slot[6:36, 6:36].min(-1) > 24).sum() + (slot[6:36, 6:36].max(-1) < 120).sum()) > 25


def load_ref(name, source):
    """(name, colors, rows, columns) of an icon's solid pixels; source = a file, or the bytes of one. None if unusable."""
    try:
        with Image.open(source) as im:
            a = np.asarray(im.convert("RGBA")).astype(np.int16)
    except (OSError, ValueError):
        return None
    ys, xs = np.nonzero(a[..., 3] > 200)
    if len(ys) < 60 or np.ptp(ys) >= SLOT or np.ptp(xs) >= SLOT:
        return None
    return name, a[ys, xs, :3], ys - ys.min(), xs - xs.min()


def bellona_png():
    return io.BytesIO(base64.b64decode(_BELLONA))


def match(pictures, refs, worst):
    """Name of each slot picture: the icon with the fewest different pixels, if at most `worst` (a share) differ; else None."""
    best = [(1.0, None)] * len(pictures)
    use = [i for i, s in enumerate(pictures) if _used(s)]
    if not use:
        return [None] * len(pictures)
    grid = np.stack([pictures[i] for i in use])
    for name, col, ys, xs in refs:
        oy, ox = (o.ravel() for o in np.mgrid[:SLOT - ys.max(), :SLOT - xs.max()])
        p = np.linspace(0, len(ys) - 1, 32).astype(int)  # a few pixels at every position first, all of them where it looks right
        near = (np.abs(grid[:, ys[p][:, None] + oy, xs[p][:, None] + ox] - col[p][None, :, None]).max(-1) <= 24).mean(1)
        for n in np.flatnonzero(near.max(1) >= 0.5):
            k = near[n].argmax()
            off = float((np.abs(grid[n][ys + oy[k], xs + ox[k]] - col).max(-1) > 24).mean())
            if off <= worst and off < best[use[n]][0]:
                best[use[n]] = (off, name)
    return [name for _off, name in best]


def match_trace(slot, refs):
    """Item of a trace (the faded blue picture a boomed item leaves), by its light and dark parts; None if it isn't one."""
    r, _g, b = slot[8:34, 8:34].reshape(-1, 3).mean(0)
    if b - r < 15:
        return None
    gray, found = slot @ np.float32([0.299, 0.587, 0.114]), {}
    for name, col, ys, xs in refs:
        v = col @ np.float32([0.299, 0.587, 0.114])
        v = v - v.mean()
        oy, ox = (o.ravel() for o in np.mgrid[:SLOT - ys.max(), :SLOT - xs.max()])
        q = gray[ys[:, None] + oy, xs[:, None] + ox]
        q = q - q.mean(0)
        found[name] = max(found.get(name, 0), float((v @ q / (np.sqrt((v @ v) * (q * q).sum(0)) + 1e-6)).max()))
    top = sorted(found, key=found.get, reverse=True)[:2]
    return top[0] if top and found[top[0]] >= 0.7 and (len(top) < 2 or found[top[0]] - found[top[1]] > 0.06) else None


def tier(slot):
    """Potential tier by the slot's frame: "" (none), "Rare", "Epic", "Unique" or "Legendary"."""
    r, g, b = (int(v) for v in slot[0, SLOT // 2])
    return ("Legendary" if g > 220 and r < 60 and b < 60 else "Unique" if r > 200 and g > 140 and b < 120 else
            "Epic" if r > 150 and g < 140 and b > 220 else "Rare" if r < 130 and g < 200 and b > 220 else "")


def count(slot):
    """The stack count in the slot's lower left corner, or None."""
    for y in range(SLOT - 11, 19, -1):
        for x0 in range(3):
            x, text = x0, ""
            while len(text) < 5:
                hit = next((k for k, (black, fill) in _DIGIT_MASKS.items() if x + black.shape[1] <= SLOT and _digit_at(slot[y:y + 11, x:x + black.shape[1]], black, fill)), None)
                if hit is None:
                    break
                text, x = text + hit, x + _DIGIT_MASKS[hit][0].shape[1]
            if text:
                return int(text)
    return None


def _digit_at(g, black, fill):
    wrong = (g.max(-1) > 12)[black].sum() + (np.abs(g - _FILL[:, None]).max(-1) > 12)[fill].sum()
    return wrong <= 2  # a pixel or two: where two numbers touch


def read_equip(rgb, t, refs):
    """{item: {"copies" (no potential up to Epic), "good" (Unique or Legendary: probably gear in use), "traces"}}"""
    pictures, out = slots(rgb, t, "inventory"), {}
    for s, name in zip(pictures, match(pictures, refs, 0.12)):
        kind = "copies" if tier(s) in ("", "Rare", "Epic") else "good"
        if name is None and _used(s):
            name, kind = match_trace(s, refs), "traces"
        if name:
            out.setdefault(name, {"copies": 0, "good": 0, "traces": 0})[kind] += 1
    return out


def read_counts(rgb, t, which, refs):
    """{key: how many} of the materials on the page; the number is None when it couldn't be read."""
    pictures, out = slots(rgb, t, which), {}
    for s, name in zip(pictures, match(pictures, refs, 0.3)):
        if name:
            n = count(s)
            out[name] = None if n is None or out.get(name, 0) is None else out.get(name, 0) + n
    return out


def item_kind(item):
    """"upper" / "lower" (Eternal armor), "dawn", "pitched", "set" (a plain Star Core restores it) or None."""
    if item.startswith("Eternal "):
        return "lower" if item.split()[-1] in ("Shoes", "Gloves", "Cape") else "upper"
    return "dawn" if item in DAWN else "pitched" if item in PITCHED else "set" if item.startswith(SET_GEAR) else None


def points_picture(rgb, t):
    """The points number with "553" in front, dark on light, ready for text reading; None when there's nothing bright there."""
    x, y, w, h = POINTS_BOX
    g = 255 - rgb[t[1] + y:t[1] + y + h, t[0] + x:t[0] + x + w].min(-1)
    xs = np.flatnonzero((g < 90).any(0))
    if not len(xs) or g.shape != (h, w):
        return None
    lead = np.frombuffer(zlib.decompress(base64.b64decode(_POINTS_LEAD)), np.uint8).reshape(h, 21)
    g = np.concatenate([lead, g[:, max(0, xs.min() - 1):xs.max() + 2]], 1).astype(int)
    im = Image.fromarray(np.clip((g - 40) * 255 // 150, 0, 255).astype(np.uint8))
    sheet = Image.new("L", (im.width * 4 + 120, im.height * 4 + 120), 255)
    sheet.paste(im.resize((im.width * 4, im.height * 4), Image.LANCZOS), (60, 60))
    return sheet


def restores(item, have):
    """How many times the Trace Restoration points can restore this item (shared by everything you own)."""
    cost = next((n for name, n in POINTS.items() if item.startswith(name)), None)
    return (have.get("points") or 0) // cost if cost else 0


def extra_spares(item, have):
    """(Star Cores that restore this item, items you can get for crystals or pieces), from {key: how many}. Both are shared
    by every item of the same kind. Cores include the ones you can craft: 200 Star Specks = a Star Core, and with 25 / 50
    Shining Star Specks that becomes a Dawn / Pitched one."""
    n = lambda k: have.get(k) or 0
    kind, plain = item_kind(item), n("star_core") + n("speck") // 200
    if kind in ("upper", "lower"):
        half = {piece: n(k) // 2 for k, (_n, _i, piece) in FRAGMENTS.items()}
        return 0, sum((n(k) + half.get(k, 0)) // 10 for k, (_n, _i, part) in PIECES.items() if part == kind)
    if kind in ("dawn", "pitched"):
        cost = TOTAL_CONTROL_CRYSTALS if item == "Total Control" else CRYSTALS[kind]
        return n(kind + "_core") + min(plain, n("shining") // (25 if kind == "dawn" else 50)), n(kind + "_crystal") // cost
    return (plain if kind == "set" else 0), 0
