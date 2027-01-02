"""Scanned item names: misread ones become the real name, everything else stays as it was read."""
import main

for read, real in (("source ot suttenng", "Source of Suffering"), ("Oath ot Death", "Oath of Death"),
                   ("11 Continuous Ring", "Continuous Ring"), ("Guardian Angel Ring", "Guardian Angel Ring"), ("Black Heart Special Item", "Black Heart"),
                   ("Dawn Guardian Angel Rlng", "Dawn Guardian Angel Ring"), ("Cursed Blue Spellbook", "Cursed Blue Spellbook")):
    assert main._item_name(read) == real, (read, main._item_name(read))
for n in main._ITEM_NAMES + ["Eternal Knight Helm", "Eternal Mage Hat", "Destiny Bladecaster", "Astra Bladebinder", "Mitra's Rage: Warrior",
                             "Solid Gollux Ring", "Cracked Gollux Belt", "Chaos Vellum Crusher", "Limit Ring", "Swift Ring", ""]:
    assert main._item_name(n) == n, (n, main._item_name(n))
assert main._item_name(None) == ""
print("ok")
