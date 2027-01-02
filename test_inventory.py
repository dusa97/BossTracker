"""Inventory scan: counts, icon matching, traces, frames, window checks and the spare rules."""
import numpy as np

import inventory_scan as inv
import main

rng = np.random.default_rng(1)


def icon(seed, n=30):
    """A made-up icon: (name, colors, rows, columns)."""
    a = np.random.default_rng(seed).integers(0, 255, (n, n, 3)).astype(np.int16)
    ys, xs = np.nonzero(np.ones((n, n), bool))
    return f"item{seed}", a[ys, xs], ys, xs


def slot(ic=None, number="", frame=None, trace=False):
    s = np.full((inv.SLOT, inv.SLOT, 3), 226, np.int16)
    if ic:
        _n, col, ys, xs = ic
        gray = (col @ np.float32([0.299, 0.587, 0.114]))[:, None]
        s[ys + 5, xs + 7] = gray * [0.27, 0.30, 0.35] + [103, 111, 146] if trace else col
    x = 0
    for d in number:
        black, fill = inv._DIGIT_MASKS[d]
        g = s[27:38, x:x + black.shape[1]]
        g[black] = 0
        g[fill] = np.broadcast_to(inv._FILL[:, None], g.shape)[fill]
        x += black.shape[1]
    if frame:
        s[0] = s[-1] = s[:, 0] = s[:, -1] = frame
    return s


refs = [icon(k) for k in range(8)]
for n in ("0", "1", "7", "10", "51", "119", "493", "6375", "28940", "111"):
    assert inv.count(slot(number=n)) == int(n), n
    assert inv.count(slot(refs[3], n)) == int(n), n
assert inv.count(slot(refs[3])) is None
pics = [slot(refs[2]), slot(), slot(refs[5], "119"), slot(icon(99)), slot(refs[2])]
assert inv.match(pics, refs, 0.3) == ["item2", None, "item5", None, "item2"]
assert inv.match_trace(slot(refs[4], trace=True), refs) == "item4" and inv.match_trace(slot(icon(99), trace=True), refs) is None
assert inv.match_trace(slot(refs[4]), refs) is None
assert [inv.tier(slot(frame=f)) for f in (None, (92, 161, 255), (194, 97, 255), (255, 204, 0), (0, 255, 0))] == ["", "Rare", "Epic", "Unique", "Legendary"]

# a whole Inventory window on a screen, with an "EQUIPMENT INVENTORY" title next to it
scr = np.full((700, 1000, 3), 60, np.uint8)
title = inv._rows(inv._TITLES["inventory"]) == "#"
scr[40:49, 100:100 + title.shape[1]][title] = (220, 255, 0)
for k in range(6):
    scr[60:70, 110 + 130 * k:130 + 130 * k] = inv._TAB_ON if k == 2 else inv._TAB_OFF
scr[129:620, 110:880] = 226
at = main._inv_title(scr, "inventory")
assert at == (100, 40) and inv.open_tab(scr, at) == 2 and main._inv_title(scr, "bag") is None
scr[60:70, 700:900] = 60
assert inv.open_tab(scr, at) is None  # not the wide window
scr[40:49, 70:96] = (220, 255, 0)
assert main._inv_title(scr, "inventory") is None  # something yellow right in front: another title

have = {"star_core": 1, "speck": 6375, "shining": 188, "dawn_core": 5, "pitched_core": 1, "dawn_crystal": 493, "pitched_crystal": 119,
        "kalos": 51, "kaling": 29, "adversary": 30, "malefic": 92, "limbo": 7, "baldrix": 10, "jupiter": 3, "bellona": 2}
assert inv.extra_spares("Daybreak Pendant", have) == (5 + 7, 7)
assert inv.extra_spares("Berserked", have) == (1 + 3, 0)
assert inv.extra_spares("Total Control", {**have, "pitched_crystal": 500}) == (4, 1) and inv.extra_spares("Berserked", {"pitched_crystal": 500}) == (0, 3)
assert inv.extra_spares("Eternal Hat", have) == (0, 5 + 2 + 3 + 9) and inv.extra_spares("Eternal Cape", have) == (0, 1)
assert inv.extra_spares("Eternal Hat", {"kalos": 9, "kalos_half": 2}) == (0, 1)
assert inv.extra_spares("Arcane Umbra Hat", have) == (32, 0) and inv.extra_spares("Inspector's Mapae", have) == (0, 0)
assert inv.extra_spares("Berserked", {"speck": 400, "shining": 500}) == (2, 0)  # every core needs 200 Star Specks too
assert [inv.restores(i, {"points": 3507}) for i in ("Berserked", "Eternal Hat", "Dawn Guardian Angel Ring", "Superior Gollux Ring", "Oath of Death", "Genesis Badge")] == [2, 1, 4, 5, 1, 0]
assert inv.restores("Berserked", {}) == 0
print("ok")
