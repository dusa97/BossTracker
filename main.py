# Build: run build.bat, or: pyinstaller --onefile --noconsole --noupx --name BossTracker --icon=icon.ico main.py
import copy
import ctypes
from ctypes import wintypes
import functools
import io
import itertools
import math
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from datetime import date, datetime, timedelta
import numpy as np
from PIL import Image, ImageEnhance, ImageOps
from PyQt6.QtCore import (
    Qt, QMimeData, QTimer, QPoint, QEvent, QRect, QSize, QThread, pyqtSignal,
    QBuffer, QIODevice,
)
from PyQt6.QtGui import QDrag, QPixmap, QPainter, QColor, QIcon, QLinearGradient, QFont, QPen, QImage
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGridLayout, QLabel, QScrollArea, QFrame, QPushButton, QInputDialog,
    QStackedWidget, QTableWidget, QTableWidgetItem, QHeaderView, QCalendarWidget,
    QDialog, QDialogButtonBox, QMessageBox, QTabWidget, QListWidget, QCheckBox,
    QComboBox, QSpinBox, QLineEdit, QFileDialog, QPlainTextEdit, QProgressDialog, QDoubleSpinBox, QMenu, QToolButton, QFormLayout
)

if getattr(sys, 'frozen', False):
    _BASE_DIR = os.path.dirname(sys.executable)
else:
    _BASE_DIR = os.path.dirname(os.path.abspath(__file__))

ITEMS_ASSETS_DIR  = os.path.join(_BASE_DIR, "assets")
BOSS_ASSETS_DIR   = os.path.join(_BASE_DIR, "boss")
SOURCES_ASSETS_DIR = os.path.join(_BASE_DIR, "sources")
DATA_FILE        = os.path.join(_BASE_DIR, "boss_tracker_data.json")
_BM_PATH = os.path.join(BOSS_ASSETS_DIR, "BlackMage.png")
_SEREN_PATH = os.path.join(BOSS_ASSETS_DIR, "Seren.png")
SEREN_AUTO_COMPLETE_MAX_PARTY = 1  # Complete All / Mark Done only tick Seren off for parties this size or smaller
NUM_WEEKS_TO_SHOW = 4
APP_VERSION = "v1.46"
GITHUB_REPO = "dusa97/BossTracker"
_ASSET_DIRS = ("assets", "boss", "sources")


def _version_tuple(v):
    return tuple(int(n) for n in re.findall(r"\d+", v or ""))


def _fetch_latest_release():
    req = urllib.request.Request(
        f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest",
        headers={"User-Agent": "BossTracker", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


class _UpdateCheckThread(QThread):
    """Launch-time check off the UI thread; emits the release only if it's newer. Offline = silent."""
    found = pyqtSignal(dict)

    def run(self):
        try:
            rel = _fetch_latest_release()
        except Exception:
            return
        if _version_tuple(rel.get("tag_name", "")) > _version_tuple(APP_VERSION):
            self.found.emit(rel)


def _install_mode():
    """'source' (python main.py), 'folder' (unzipped BossTracker.zip) or 'exe' (single-file exe)."""
    if not getattr(sys, 'frozen', False):
        return "source"
    return "folder" if os.path.isdir(os.path.join(_BASE_DIR, "_internal")) else "exe"


def _updater_script(work, target_dir, exe_path, new_exe=None, src_root=None, dirs=()):
    """Batch file run after the app exits: swap in the new files, relaunch, delete the temp dir.
    new_exe: single-file exe to copy over exe_path (retried until the old one is unlocked).
    src_root/dirs: folders from the extracted zip to copy over target_dir ('.' = everything).
    Never deletes anything in target_dir, so boss_tracker_data.json and extra images stay."""
    lines = ["@echo off", "chcp 65001 >nul"]
    if new_exe:
        lines += ["set n=0", ":retry", f'copy /y "{new_exe}" "{exe_path}" >nul 2>&1 && goto copied',
                  "set /a n+=1", "if %n% geq 60 goto launch", "timeout /t 1 /nobreak >nul", "goto retry",
                  ":copied"]
    for d in dirs:
        src = src_root if d == "." else os.path.join(src_root, d)
        dst = target_dir if d == "." else os.path.join(target_dir, d)
        lines.append(f'robocopy "{src}" "{dst}" /E /R:60 /W:1 /NFL /NDL /NJH /NJS /NP >nul')
    lines += [":launch", f'start "" "{exe_path}"', f'(goto) 2>nul & rmdir /s /q "{work}"']
    return "\r\n".join(lines) + "\r\n"

# Item Scanner (F9 tooltip capture/OCR) is built but hidden from the UI for now — flip to True
# to bring back the tab and the F9 global hotkey. Nothing else needs to change.
ENABLE_ITEM_SCANNER = False

# --- Boss difficulty tiers with 1-member crystal meso values ---
BOSS_DIFFICULTY_MAP = {
    "zakum":     {"Chaos":    81_000_000},
    "pierre":    {"Chaos":    81_000_000},
    "von bon":   {"Chaos":    81_000_000},
    "crimson queen": {"Chaos": 81_000_000},
    "princess no":   {"Normal": 81_000_000},
    "magnus":    {"Hard":     95_062_500},
    "vellum":    {"Chaos":   105_062_500},
    "papulatus": {"Chaos":   132_250_000},
    "akechi mitsuhide": {"Normal": 144_000_000},
    "damien":    {"Normal":   169_000_000, "Hard":    421_875_000},
    "lotus":     {"Normal":   162_562_500, "Hard":    444_675_000, "Extreme":  1_397_500_000},
    "kalos":     {"Easy":     937_500_000, "Normal": 1_300_000_000, "Chaos":  2_600_000_000, "Extreme": 5_200_000_000},
    "kaling":    {"Easy":   1_031_250_000, "Normal": 1_506_500_000, "Hard":   2_990_000_000, "Extreme": 6_026_000_000},
    "gloom":     {"Normal":   297_675_000, "Chaos":    563_945_000},
    "darknell":  {"Normal":   316_875_000, "Hard":     667_920_000},
    "lucid":     {"Easy":     237_009_375, "Normal":   253_828_125, "Hard":     504_000_000},
    "will":      {"Easy":     246_744_750, "Normal":   279_075_000, "Hard":     621_810_000},
    "seren":     {"Normal":   889_021_875, "Hard":   1_096_562_500, "Extreme": 4_235_000_000},
    "vhilla":    {"Normal":   581_880_000, "Hard":     762_105_000},
    "limbo":     {"Normal": 2_100_000_000, "Hard":   3_745_000_000},
    "baldrix":   {"Normal": 2_800_000_000, "Hard":   4_200_000_000},
    "blackmage": {"Hard":   4_500_000_000, "Extreme": 18_000_000_000},
    "first adversary": {"Easy": 985_000_000, "Normal": 1_365_000_000, "Hard": 2_940_000_000, "Extreme": 5_880_000_000},
    "guardian angel slime": {"Normal": 231_673_500, "Chaos": 600_578_125},
    "malefic star": {"Normal": 1_452_000_000, "Hard": 3_990_000_000},
    "jupiter":   {"Normal": 2_965_000_000, "Hard": 5_953_000_000},
    "bellona":   {"Easy":   1_165_000_000, "Normal": 1_730_400_000, "Hard":   4_135_000_000},
}

MONTHLY_BOSSES = {"blackmage"}

# Boss Info tab: (level, required force, total HP over all phases) per (boss, difficulty).
# From the MapleStory Wiki (Dec 2026); many HP values are the wiki's own estimates.
BOSS_STATS = {
    ("zakum", "Chaos"): (180, "—", 140_700_000_000),
    ("pierre", "Chaos"): (190, "—", 80_000_000_000),
    ("von bon", "Chaos"): (190, "—", 100_000_000_000),
    ("crimson queen", "Chaos"): (190, "—", 140_000_000_000),
    ("vellum", "Chaos"): (190, "—", 200_000_000_000),
    ("papulatus", "Chaos"): (190, "—", 346_248_000_000),
    ("magnus", "Hard"): (190, "—", 81_960_000_000),
    ("princess no", "Normal"): (180, "—", 500_000_000_000),
    ("akechi mitsuhide", "Normal"): (210, "—", 700_000_000_000),
    ("guardian angel slime", "Normal"): (220, "—", 3_430_000_000_000),
    ("guardian angel slime", "Chaos"): (250, "—", 61_740_000_000_000),
    ("lotus", "Normal"): (210, "—", 1_073_700_000_000),
    ("lotus", "Hard"): (210, "—", 22_800_000_000_000),
    ("lotus", "Extreme"): (285, "—", 1_227_200_000_000_000),
    ("damien", "Normal"): (210, "—", 822_000_000_000),
    ("damien", "Hard"): (210, "—", 24_660_000_000_000),
    ("lucid", "Easy"): (230, "ARC 360", 8_220_000_000_000),
    ("lucid", "Normal"): (230, "ARC 360", 16_440_000_000_000),
    ("lucid", "Hard"): (230, "ARC 360", 87_732_000_000_000),
    ("will", "Easy"): (235, "ARC 560", 11_272_800_000_000),
    ("will", "Normal"): (250, "ARC 760", 16_909_200_000_000),
    ("will", "Hard"): (250, "ARC 760", 84_546_000_000_000),
    ("gloom", "Normal"): (255, "ARC 730", 17_197_000_000_000),
    ("gloom", "Chaos"): (255, "ARC 730", 86_000_000_000_000),
    ("vhilla", "Normal"): (250, "ARC 820", 61_225_500_000_000),
    ("vhilla", "Hard"): (250, "ARC 900", 122_451_000_000_000),
    ("darknell", "Normal"): (265, "ARC 850", 17_800_000_000_000),
    ("darknell", "Hard"): (265, "ARC 850", 108_200_000_000_000),
    ("blackmage", "Hard"): (275, "ARC 1320", 165_847_500_000_000),
    ("blackmage", "Extreme"): (280, "ARC 1320", 3_257_047_000_000_000),
    ("seren", "Normal"): (270, "SAC 150/200", 141_200_000_000_000),
    ("seren", "Hard"): (275, "SAC 150/200", 328_000_000_000_000),
    ("seren", "Extreme"): (280, "SAC 150/200", 3_949_900_000_000_000),
    ("kalos", "Easy"): (270, "SAC 200", 238_300_000_000_000),
    ("kalos", "Normal"): (280, "SAC 250/300", 704_800_000_000_000),
    ("kalos", "Chaos"): (285, "SAC 330", 3_420_000_000_000_000),
    ("kalos", "Extreme"): (285, "SAC 440", 14_408_700_000_000_000),
    ("first adversary", "Easy"): (270, "SAC 220", 386_500_000_000_000),
    ("first adversary", "Normal"): (280, "SAC 320", 1_115_200_000_000_000),
    ("first adversary", "Hard"): (285, "SAC 340", 7_177_900_000_000_000),
    ("first adversary", "Extreme"): (290, "SAC 460", 22_753_200_000_000_000),
    ("kaling", "Easy"): (275, "SAC 230", 531_085_000_000_000),
    ("kaling", "Normal"): (285, "SAC 330", 2_254_100_000_000_000),
    ("kaling", "Hard"): (285, "SAC 350", 6_873_300_000_000_000),
    ("kaling", "Extreme"): (285, "SAC 480", 31_915_400_000_000_000),
    ("malefic star", "Normal"): (280, "SAC 400", 2_235_840_000_000_000),
    ("malefic star", "Hard"): (280, "SAC 550", 10_023_200_000_000_000),
    ("limbo", "Normal"): (285, "SAC 500", 4_359_000_000_000_000),
    ("limbo", "Hard"): (285, "SAC 500", 8_391_000_000_000_000),
    ("baldrix", "Normal"): (290, "SAC 700", 5_621_800_000_000_000),
    ("baldrix", "Hard"): (290, "SAC 700", 12_629_700_000_000_000),
    ("jupiter", "Normal"): (295, "SAC 810", 6_980_800_000_000_000),
    ("jupiter", "Hard"): (295, "SAC 810", 32_000_000_000_000_000),
    ("bellona", "Easy"): (280, "SAC 400", 779_000_000_000_000),
    ("bellona", "Normal"): (280, "SAC 450", 4_122_000_000_000_000),
    ("bellona", "Hard"): (280, "SAC 550", 13_716_000_000_000_000),
}


def _max_force(force):
    """Force needed for the damage cap: ARC ×1.5 → ×1.5 damage, SAC +50 → ×1.25 damage.
    Handles per-phase values ("SAC 150/200" → "SAC 200/250"). None when there's no requirement."""
    kind, _, nums = (force or "").partition(" ")
    if kind not in ("ARC", "SAC"):
        return None
    step = (lambda n: n * 3 // 2) if kind == "ARC" else (lambda n: n + 50)
    return f"{kind} " + "/".join(str(step(int(n))) for n in nums.split("/")), "×1.5" if kind == "ARC" else "×1.25"


# ── Flame calculator ────────────────────────────────────────────────────────
# Boss-drop (flame-advantaged) items only: always 4 different lines, tiers 3-7.
FLAME_TIER_PROBS = {
    "Powerful Flame": {3: 0.20, 4: 0.30, 5: 0.36, 6: 0.14},
    "Eternal Flame":  {4: 0.29, 5: 0.45, 6: 0.25, 7: 0.01},
    "Abyssal Flame":  {5: 0.63, 6: 0.34, 7: 0.03},  # KMS official: 63/34/3 at tiers 3-5, +2 on boss items
}
FLAME_TIERS = (3, 4, 5, 6, 7)
# Gollux gear isn't "flame-advantaged" boss gear (Nexon notice: same as Sweetwater/Terminus/Sengoku):
# tiers are 2 lower and it rolls 1-4 lines (KMS official: 40/40/16/4%).
FLAME_NONBOSS_TIERS = (1, 2, 3, 4, 5)
FLAME_NONBOSS_LINES = {1: 0.40, 2: 0.40, 3: 0.16, 4: 0.04}


def _flame_nonboss(item):
    return "Gollux" in (item or "")


def _flame_tiers(item):
    """Tiers a flame can give this item (the calculator table's columns)."""
    return FLAME_NONBOSS_TIERS if _flame_nonboss(item) else FLAME_TIERS
# Values follow StrategyWiki "MapleStory/Bonus Stats" (flame-advantage tables).
_PURE = ("STR", "DEX", "INT", "LUK")
_MIXED = tuple(f"{a}+{b}" for i, a in enumerate(_PURE) for b in _PURE[i + 1:])
FLAME_LINES_ARMOR = _PURE + _MIXED + ("Max HP", "Max MP", "ATT", "MATT", "DEF", "Speed", "Jump",
                                      "All Stats%", "Level Reduction")
FLAME_LINES_WEAPON = _PURE + _MIXED + ("Max HP", "Max MP", "ATT", "MATT", "DEF", "Boss%", "Damage%",
                                       "All Stats%", "Level Reduction")
FLAME_DEFAULT_WEIGHTS = (0.125, 4.0, 10.0, 12.0)  # secondary, ATT, 1% all stat, 1% dmg/boss (whackybeanz defaults)

_JOB_GROUPS = (
    (("STR",), ("DEX",), False, ("Adele", "Aran", "Ark", "Blaster", "Buccaneer", "Cannoneer", "Dark Knight",
                                 "Dawn Warrior", "Demon Slayer", "Erel Light", "Hayato", "Hero", "Kaiser", "Len",
                                 "Mihile", "Paladin", "Shade", "Thunder Breaker", "Zero")),
    (("DEX",), ("STR",), False, ("Angelic Buster", "Bowmaster", "Corsair", "Kain", "Marksman", "Mechanic",
                                 "Mercedes", "Pathfinder", "Wild Hunter", "Wind Archer")),
    (("INT",), ("LUK",), True, ("Arch Mage (F/P)", "Arch Mage (I/L)", "Battle Mage", "Beast Tamer", "Bishop",
                                "Blaze Wizard", "Evan", "Illium", "Kanna", "Kinesis", "Lara", "Luminous", "Lynn")),
    (("LUK",), ("DEX",), False, ("Hoyoung", "Khali", "Night Lord", "Night Walker", "Phantom")),
    (("LUK",), ("DEX", "STR"), False, ("Cadena", "Dual Blade", "Shadower")),  # two secondary stats
    (("STR", "DEX", "LUK"), (), False, ("Xenon",)),
)
FLAME_JOBS = {job: (main, sec, matt) for main, sec, matt, jobs in _JOB_GROUPS for job in jobs}

FLAME_SLOTS = ("Hat", "Face Accessory", "Eye Accessory", "Earrings",
               "Top / Overall", "Bottom", "Shoes", "Gloves",
               "Cape", "Belt", "Pendant 1", "Pendant 2",
               "Weapon", "Pocket Item", "Medal")  # equip-window order
# full-scan walk through the equip window: left accessory column down, Belt/Pocket, Weapon,
# then the right side column by column, so each next item sits next to the last one
FLAME_SCAN_ORDER = ("Face Accessory", "Eye Accessory", "Earrings", "Pendant 2", "Pendant 1",
                    "Belt", "Pocket Item", "Weapon",
                    "Hat", "Top / Overall", "Bottom", "Cape", "Gloves", "Shoes", "Medal")
assert sorted(FLAME_SCAN_ORDER) == sorted(FLAME_SLOTS)
_PENDANTS = [("Oath of Death", 250), ("Source of Suffering", 160), ("Superior Gollux Pendant", 150),
             ("Daybreak Pendant", 140), ("Dominator Pendant", 140), ("Reinforced Gollux Pendant", 140)]
_ESA = (("Eternal", 250), ("Arcane Umbra", 200), ("Absolab", 160))
FLAME_ITEMS = {  # slot: [(item, level)] — boss drops Lv 140+ only; levels are the items' fixed levels
    "Weapon": [("Destiny Weapon", 250), ("Genesis Weapon", 200), ("Arcane Umbra Weapon", 200),
               ("Absolab Weapon", 160), ("Fafnir Weapon", 150)],
    "Hat": [(f"{n} Hat", lv) for n, lv in _ESA] + [("CRA Hat", 150), ("Chaos Vellum's Helm", 140)],
    "Top / Overall": [("Eternal Top", 250), ("Arcane Umbra Overall", 200), ("Absolab Overall", 160), ("CRA Top", 150)],
    "Bottom": [("Eternal Bottom", 250), ("CRA Bottom", 150)],
    **{s: [(f"{n} {s}", lv) for n, lv in _ESA] for s in ("Shoes", "Gloves", "Cape")},
    "Belt": [("Dreamy Belt", 200), ("Superior Gollux Belt", 150), ("Enraged Zakum Belt", 150),
             ("Reinforced Gollux Belt", 140), ("Golden Clover Belt", 140)],
    "Pendant 1": _PENDANTS, "Pendant 2": _PENDANTS,
    "Earrings": [("Commanding Force Earring", 200), ("Superior Gollux Earrings", 150), ("Reinforced Gollux Earrings", 140)],
    "Face Accessory": [("Original Sin of Pride", 250), ("Berserked", 160), ("Twilight Mark", 140)],
    "Eye Accessory": [("Starving Blood-Red Wraith", 250), ("Magic Eye Patch", 160), ("Papulatus Mark", 145)],
    "Medal": [("Immortal Legacy", 250)],  # the only medal that can be flamed (rolls like a Lv 250 item)
    "Pocket Item": [("Cursed Red Spellbook", 160), ("Cursed Blue Spellbook", 160), ("Cursed Green Spellbook", 160),
                    ("Cursed Yellow Spellbook", 160)],
}


def _flame_item_level(slot, item):
    return dict(FLAME_ITEMS.get(slot, ())).get(item, 0)


# In-game equip window, 5 x 6. Flameable slots are clickable; the rest are shown greyed for the familiar look.
# New (2025) in-game equip window: 2 columns each side, the character in the middle ("@" = portrait,
# 3 wide x 4 tall; "~" = covered by it), Weapon / Secondary / Emblem under the portrait.
FLAME_EQUIP_GRID = (
    ("Ring", "Face Accessory", "@", "~", "~", "Hat", "Cape"),
    ("Ring", "Eye Accessory", "~", "~", "~", "Top / Overall", "Gloves"),
    ("Ring", "Earrings", "~", "~", "~", "Bottom", "Shoes"),
    ("Ring", "Pendant 2", "~", "~", "~", "Shoulder", "Medal"),
    ("Belt", "Pendant 1", "Weapon", "Secondary", "Emblem", "Android", "Heart"),
    ("Pocket Item", "Badge", None, None, None, None, None),
)
_FLAME_SLOT_SHORT = {"Face Accessory": "FACE", "Eye Accessory": "EYE", "Top / Overall": "TOP", "Pocket Item": "POCKET",
                     "Pendant 1": "PENDANT", "Pendant 2": "PENDANT", "Earrings": "EARRING", "Secondary": "SUB"}


def _flame_icon(item):
    """Icon path for a flame-calculator item: assets/flame/ first, then the shared assets/ folder."""
    for d in (os.path.join(ITEMS_ASSETS_DIR, "flame"), ITEMS_ASSETS_DIR):
        p = os.path.join(d, item + ".png")
        if item and os.path.exists(p):
            return p
    return None


FLAME_ICON_IDS = {  # item -> 'classes:maplestory.io id[:weapon type = id // 1000]' (W/M/B/T/P = Warrior/Magician/Bowman/Thief/Pirate)
    "Absolab Cape": "W:1102775 M:1102794 B:1102795 T:1102796 P:1102797",
    "Absolab Gloves": "W:1082636 M:1082637 B:1082638 T:1082639 P:1082640",
    "Absolab Hat": "W:1004422 M:1004423 B:1004424 T:1004425 P:1004426",
    "Absolab Overall": "W:1052882 M:1052887 B:1052888 T:1052889 P:1052890",
    "Absolab Shoes": "W:1073030 M:1073032 B:1073033 T:1073034 P:1073035",
    "Absolab Weapon": "M:1212115:1212 W:1213017:1213 B:1214017:1214 W:1215021:1215 P:1222109:1222 W:1232109:1232 "
        "TP:1242116:1242 M:1252093:1252 M:1253017:1253 M:1254025:1254 M:1262017:1262 T:1272016:1272 "
        "T:1272038:1272 M:1282016:1282 M:1282038:1282 T:1292017:1292 W:1302333:1302 W:1312199:1312 "
        "W:1322250:1322 T:1332274:1332 T:1362135:1362 M:1372222:1372 M:1382259:1382 W:1402251:1402 "
        "P:1403017:1403 T:1404017:1404 W:1412177:1412 W:1422184:1422 W:1432214:1432 W:1433021:1433 "
        "W:1442268:1442 B:1452252:1452 B:1462239:1462 T:1472261:1472 T:1472266:1472 P:1482216:1482 "
        "P:1492231:1492 B:1522138:1522 P:1532144:1532 W:1542108:1542 M:1552110:1552 W:1582017:1582 "
        "B:1592019:1592",
    "Arcane Umbra Cape": "W:1102940 M:1102941 B:1102942 T:1102943 P:1102944",
    "Arcane Umbra Gloves": "W:1082695 M:1082696 B:1082697 T:1082698 P:1082699",
    "Arcane Umbra Hat": "W:1004808 M:1004809 B:1004810 T:1004811 P:1004812",
    "Arcane Umbra Overall": "W:1053063 M:1053064 B:1053065 T:1053066 P:1053067",
    "Arcane Umbra Shoes": "W:1073158 M:1073159 B:1073160 T:1073161 P:1073162",
    "Arcane Umbra Weapon": "M:1212120:1212 W:1213018:1213 B:1214018:1214 W:1215022:1215 P:1222113:1222 W:1232113:1232 "
        "TP:1242121:1242 M:1252098:1252 M:1253018:1253 M:1254026:1254 M:1262039:1262 T:1272017:1272 "
        "M:1282017:1282 T:1292018:1292 W:1302343:1302 W:1312203:1312 W:1322255:1322 T:1332279:1332 "
        "T:1362140:1362 M:1372228:1372 M:1382265:1382 W:1402259:1402 P:1403018:1403 T:1404018:1404 "
        "W:1412181:1412 W:1422189:1422 W:1432218:1432 W:1433022:1433 W:1442274:1442 B:1452257:1452 "
        "B:1462243:1462 T:1472265:1472 P:1482221:1482 P:1482234:1482 P:1492235:1492 B:1522143:1522 "
        "P:1532150:1532 W:1542117:1542 M:1552119:1552 W:1582023:1582 B:1592020:1592",
    "CRA Bottom": "W:1062165 M:1062166 B:1062167 T:1062168 P:1062169",
    "CRA Hat": "W:1003797 M:1003798 B:1003799 T:1003800 P:1003801",
    "CRA Top": "W:1042254 M:1042255 B:1042256 T:1042257 P:1042258",
    "Destiny Weapon": "M:1212142:1212 M:1212145:1212 W:1213053:1213 W:1213054:1213 B:1214049:1214 B:1214050:1214 "
        "W:1215025:1215 W:1215041:1215 P:1222135:1222 P:1222136:1222 W:1232135:1232 W:1232136:1232 "
        "TP:1242160:1242 TP:1242161:1242 M:1252129:1252 M:1252131:1252 M:1253029:1253 M:1253040:1253 "
        "M:1254029:1254 M:1254090:1254 M:1262065:1262 M:1262066:1262 T:1272054:1272 T:1272055:1272 "
        "M:1282054:1282 M:1282056:1282 T:1292050:1292 T:1292051:1292 W:1302373:1302 W:1302376:1302 "
        "W:1312226:1312 W:1312227:1312 W:1322279:1322 W:1322283:1322 T:1332303:1332 T:1332305:1332 "
        "T:1362161:1362 T:1362165:1362 M:1372251:1372 M:1372252:1372 M:1382287:1382 M:1382289:1382 "
        "W:1402290:1402 W:1402295:1402 P:1403052:1403 P:1403054:1403 T:1404046:1404 T:1404047:1404 "
        "W:1412197:1412 W:1412198:1412 W:1422208:1422 W:1422210:1422 W:1432240:1432 W:1432242:1432 "
        "W:1433025:1433 W:1433026:1433 W:1442299:1442 W:1442301:1442 B:1452285:1452 B:1452287:1452 "
        "B:1462268:1462 B:1462270:1462 T:1472288:1472 T:1472290:1472 P:1482245:1482 P:1482247:1482 "
        "P:1492259:1492 P:1492261:1492 B:1522164:1522 B:1522167:1522 P:1532170:1532 P:1532172:1532 "
        "W:1542149:1542 W:1542151:1542 M:1552152:1552 W:1562011:1562 W:1562012:1562 W:1572011:1572 "
        "W:1572012:1572 W:1582058:1582 W:1582060:1582 B:1592049:1592 B:1592051:1592",
    "Eternal Bottom": "W:1062285 M:1062286 B:1062287 T:1062288 P:1062289",
    "Eternal Cape": "W:1103433 M:1103434 B:1103435 T:1103436 P:1103437",
    "Eternal Gloves": "W:1082760 M:1082761 B:1082762 T:1082763 P:1082764",
    "Eternal Hat": "W:1005980 M:1005981 B:1005982 T:1005983 P:1005984",
    "Eternal Shoes": "W:1073629 M:1073630 B:1073631 T:1073632 P:1073633",
    "Eternal Top": "W:1042433 M:1042434 B:1042435 T:1042436 P:1042437",
    "Fafnir Weapon": "M:1212063:1212 W:1213016:1213 B:1214016:1214 W:1215019:1215 P:1222058:1222 W:1232057:1232 "
        "TP:1242060:1242 M:1252015:1252 M:1253016:1253 M:1254023:1254 M:1262016:1262 T:1272015:1272 "
        "M:1282015:1282 T:1292016:1292 W:1302275:1302 W:1312153:1312 W:1322203:1322 T:1332225:1332 "
        "T:1362090:1362 T:1362147:1362 M:1372177:1372 M:1382208:1382 W:1402196:1402 P:1403016:1403 "
        "T:1404016:1404 W:1412135:1412 W:1422140:1422 W:1432167:1432 W:1433019:1433 W:1442223:1442 "
        "B:1452205:1452 B:1462193:1462 T:1472214:1472 P:1482168:1482 P:1492179:1492 B:1522094:1522 "
        "P:1532098:1532 W:1542063:1542 M:1552063:1552 W:1582016:1582 B:1592018:1592",
    "Genesis Weapon": "M:1212129:1212 W:1213022:1213 B:1214022:1214 W:1215024:1215 P:1222122:1222 W:1232122:1232 "
        "TP:1242139:1242 M:1252106:1252 M:1253021:1253 M:1254028:1254 M:1262051:1262 T:1272040:1272 "
        "M:1282040:1282 T:1292022:1292 W:1302355:1302 W:1312213:1312 W:1322264:1322 T:1332289:1332 "
        "T:1362149:1362 M:1372237:1372 M:1382274:1382 W:1402268:1402 P:1403022:1403 T:1404022:1404 "
        "W:1412189:1412 W:1422197:1422 W:1432227:1432 W:1433024:1433 W:1442285:1442 B:1452266:1452 "
        "B:1462252:1462 T:1472275:1472 P:1482232:1482 P:1492245:1492 B:1522152:1522 P:1532157:1532 "
        "W:1542128:1542 M:1552130:1552 W:1562010:1562 W:1572010:1572 W:1582044:1582 B:1592022:1592",
}
# Accessories (every class): official in-game icons, so the scans match them exactly — e.g. our bundled Daybreak
# Pendant picture was an older variant, and the full scan never recognised it.
FLAME_ICON_IDS.update({
    "Berserked": "WMBTP:1012632",
    "Chaos Vellum's Helm": "WMBTP:1003722",
    "Commanding Force Earring": "WMBTP:1032316",
    "Cursed Blue Spellbook": "WMBTP:1162081",
    "Cursed Green Spellbook": "WMBTP:1162082",
    "Cursed Red Spellbook": "WMBTP:1162080",
    "Cursed Yellow Spellbook": "WMBTP:1162083",
    "Daybreak Pendant": "WMBTP:1122443",
    "Dominator Pendant": "WMBTP:1122150 WMBTP:1122372 WMBTP:1122373",
    "Dreamy Belt": "WMBTP:1132308",
    "Enraged Zakum Belt": "WMBTP:1132296",
    "Golden Clover Belt": "WMBTP:1132272 WMBTP:1132326 WMBTP:1132327",
    "Immortal Legacy": "WMBTP:1143471",
    "Magic Eye Patch": "WMBTP:1022278",
    "Oath of Death": "WMBTP:1122447",
    "Original Sin of Pride": "WMBTP:1012911",
    "Papulatus Mark": "WMBTP:1022277",
    "Reinforced Gollux Belt": "WMBTP:1132245",
    "Reinforced Gollux Earrings": "WMBTP:1032222",
    "Reinforced Gollux Pendant": "WMBTP:1122266",
    "Source of Suffering": "WMBTP:1122430",
    "Superior Gollux Belt": "WMBTP:1132246",
    "Superior Gollux Earrings": "WMBTP:1032223",
    "Superior Gollux Pendant": "WMBTP:1122267",
    "Twilight Mark": "WMBTP:1012757",
})
FLAME_SINGLE_CARD = ("Weapon", "Medal", "Pocket Item")  # slots with only an "Equipped" card (no second item)
FLAME_JOB_CLASS = {job: ("W" if main == ("STR",) else "B" if main == ("DEX",) else "M" if main == ("INT",)
                         else "T" if main == ("LUK",) else "TP") for job, (main, _s, _m) in FLAME_JOBS.items()}
FLAME_JOB_CLASS.update({j: "P" for j in ("Buccaneer", "Cannoneer", "Shade", "Ark", "Thunder Breaker",
                                         "Corsair", "Mechanic", "Angelic Buster")})
# job -> weapon type (item id // 1000) shown on the Weapon slot. The scan uses every weapon of the class anyway.
FLAME_JOB_WEAPON = {
    "Hero": "1402", "Paladin": "1322", "Dark Knight": "1432", "Dawn Warrior": "1402", "Mihile": "1302", "Aran": "1442",
    "Kaiser": "1402", "Blaster": "1582", "Adele": "1213", "Zero": "1572", "Hayato": "1542", "Demon Slayer": "1322",
    "Erel Light": "1215", "Len": "1433",  # by elimination: the only warrior weapon types no other job uses
    "Bowmaster": "1452", "Marksman": "1462", "Pathfinder": "1592", "Wind Archer": "1452", "Mercedes": "1522",
    "Wild Hunter": "1462", "Kain": "1214",
    "Arch Mage (F/P)": "1382", "Arch Mage (I/L)": "1382", "Bishop": "1382", "Blaze Wizard": "1382", "Evan": "1382",
    "Battle Mage": "1382", "Luminous": "1212", "Beast Tamer": "1252", "Kanna": "1552", "Illium": "1282", "Kinesis": "1262",
    "Lara": "1254", "Lynn": "1253",  # by elimination (Spirit Walker Fan / Celestial Light)
    "Night Lord": "1472", "Night Walker": "1472", "Shadower": "1332", "Dual Blade": "1332", "Phantom": "1362",
    "Cadena": "1272", "Hoyoung": "1292", "Khali": "1404", "Xenon": "1242",
    "Buccaneer": "1482", "Shade": "1482", "Thunder Breaker": "1482", "Ark": "1482", "Corsair": "1492", "Mechanic": "1492",
    "Cannoneer": "1532", "Angelic Buster": "1222",
}
_ICON_API = "https://maplestory.io/api/GMS/270/item/{}/icon"
_ICON_CACHE = os.path.join(os.environ.get("LOCALAPPDATA") or _BASE_DIR, "BossTracker", "icons")


def _flame_class_icon_ids(job):
    """[(item, id, weapon type)] for every class-specific item icon this job can wear."""
    cls = set(FLAME_JOB_CLASS.get(job, "WMBTP"))
    out = []
    for item, spec in FLAME_ICON_IDS.items():
        for c, iid, tag in re.findall(r"([WMBTP]+):(\d+)(?::(.*?))?(?=\s+[WMBTP]+:\d|\s*$)", spec):
            if cls & set(c):
                out.append((item, iid, tag))
    return out


def _cached_icon(iid):
    p = os.path.join(_ICON_CACHE, f"{iid}.png")
    return p if os.path.exists(p) else None


def _fetch_class_icons(job, progress=None):
    """Download (once) this job's class icons from maplestory.io into the local cache. Returns how many are missing."""
    todo = [iid for _item, iid, _t in _flame_class_icon_ids(job) if not _cached_icon(iid)]
    if not todo:
        return 0
    os.makedirs(_ICON_CACHE, exist_ok=True)

    def get(iid):
        try:
            req = urllib.request.Request(_ICON_API.format(iid), headers={"User-Agent": "BossTracker"})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
            if data[:8] == b"\x89PNG\r\n\x1a\n":
                tmp = os.path.join(_ICON_CACHE, f"{iid}.{threading.get_ident()}.tmp")  # unique: prefetch may run too
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, os.path.join(_ICON_CACHE, f"{iid}.png"))
                return True
        except Exception:
            pass
        return False
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(8) as pool:
        for k, _ok in enumerate(pool.map(get, todo), 1):
            if progress:
                progress(k, len(todo))
    _flame_icon_refs.cache_clear()
    return sum(1 for iid in todo if not _cached_icon(iid))


def _weapon_base_att(item, job):
    """Base ATT (MATT for mage weapons) of this job's version of a weapon, from maplestory.io item data;
    cached in icons/weapon_att.json. None if unknown or offline."""
    want = FLAME_JOB_WEAPON.get(job, "")
    ids = [iid for it, iid, tag in _flame_class_icon_ids(job) if it == item and (not want or tag == want)]
    if not ids:
        return None
    path = os.path.join(_ICON_CACHE, "weapon_att.json")
    try:
        with open(path, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    iid = ids[0]
    if iid not in cache:
        try:
            req = urllib.request.Request(f"https://maplestory.io/api/GMS/270/item/{iid}", headers={"User-Agent": "BossTracker"})
            with urllib.request.urlopen(req, timeout=10) as r:
                meta = json.load(r).get("metaInfo", {})
        except (OSError, ValueError):
            return None
        cache[iid] = max(int(meta.get("incPAD", 0) or 0), int(meta.get("incMAD", 0) or 0))
        try:
            os.makedirs(_ICON_CACHE, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cache, f)
        except OSError:
            pass
    return cache[iid] or None


def _flame_display_icon(item, job):
    """This job's version of the item (e.g. Eternal Mage Hat for a mage, Bladecaster for Adele) if it's cached,
    otherwise the bundled picture."""
    want = FLAME_JOB_WEAPON.get(job, "")
    best = None
    for it, iid, tag in _flame_class_icon_ids(job):
        if it == item and _cached_icon(iid):
            if not want or tag == want:
                return _cached_icon(iid)
            best = best or _cached_icon(iid)
    return best or _flame_icon(item)


class _IconFetchThread(QThread):
    done = pyqtSignal()

    def __init__(self, job, parent=None):
        super().__init__(parent)
        self.job = job

    def run(self):
        _fetch_class_icons(self.job)
        self.done.emit()


# Equip-window scan: find each known item icon in a screenshot by template matching (no OCR needed).
# Real matches score < 50 (mean squared RGB error per pixel); wrong icons score > 3000.
_FLAME_MATCH_MAX = 500


@functools.lru_cache(maxsize=4)
def _flame_icon_refs(job):
    """[(item, gray, rgb, mask)] for every game-size icon: the bundled picture of each item plus this job's
    class versions from the maplestory.io cache. Upscaled pictures (> 48 px) can't match 1:1 game icons."""
    by_item = {}
    for item in dict.fromkeys(n for items in FLAME_ITEMS.values() for n, _lv in items):
        by_item[item] = [_flame_icon(item)]
    for item, iid, _t in _flame_class_icon_ids(job):
        by_item.setdefault(item, []).append(_cached_icon(iid))
    refs = []
    for item, paths in by_item.items():
        for p in filter(None, paths):
            try:
                im = np.asarray(Image.open(p).convert("RGBA"), dtype=np.float32)
            except OSError:
                continue
            ys, xs = np.where(im[..., 3] > 200)
            if len(ys) < 30 or max(im.shape[:2]) > 48:
                continue
            im = im[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            mask = (im[..., 3] > 200).astype(np.float32)
            refs.append((item, im[..., :3] @ np.float32([0.299, 0.587, 0.114]), im[..., :3], mask))
    return refs


def _scan_equip_items(shot, job, progress=None):
    """{slot: item} found in an RGB screenshot (H, W, 3) of the in-game equip window."""
    shot = shot.astype(np.float32)
    gray = shot @ np.float32([0.299, 0.587, 0.114])
    H, W = gray.shape
    Hp, Wp = 1 << (H + 64).bit_length(), 1 << (W + 64).bit_length()
    fi, fi2 = np.fft.rfft2(gray, (Hp, Wp)), np.fft.rfft2(gray * gray, (Hp, Wp))
    refs = _flame_icon_refs(job)
    dets = []
    for k, (item, g, rgb, mk) in enumerate(refs):
        if progress and k % 25 == 0:
            progress(k, len(refs))
        h, w = g.shape
        if h > H or w > W:
            continue
        n = mk.sum()
        s_i2 = np.fft.irfft2(fi2 * np.conj(np.fft.rfft2(mk, (Hp, Wp))), (Hp, Wp))[:H - h + 1, :W - w + 1]
        s_it = np.fft.irfft2(fi * np.conj(np.fft.rfft2(mk * g, (Hp, Wp))), (Hp, Wp))[:H - h + 1, :W - w + 1]
        ssd = s_i2 - 2 * s_it + (mk * g * g).sum()
        for _ in range(2):  # two best spots, so two identical pendants are both found
            y, x = np.unravel_index(np.argmin(ssd), ssd.shape)
            mse = float((((shot[y:y + h, x:x + w] - rgb) ** 2).sum(-1) * mk).sum() / n / 3)
            if mse <= _FLAME_MATCH_MAX:
                dets.append((mse, item, int(x), int(y), w, h))
            ssd[max(0, y - h // 2):y + h // 2 + 1, max(0, x - w // 2):x + w // 2 + 1] = np.inf
    found, taken = [], []
    for mse, item, x, y, w, h in sorted(dets):
        if not any(abs(x - tx) < w / 2 and abs(y - ty) < h / 2 for tx, ty in taken):
            taken.append((x, y))
            found.append((y, item))
    out, pendants = {}, []
    for y, item in found:
        slots = [s for s, v in FLAME_ITEMS.items() if item in dict(v)]
        if "Pendant 1" in slots:
            pendants.append((y, item))
        elif slots and slots[0] not in out:
            out[slots[0]] = item
    for slot, (_y, item) in zip(("Pendant 2", "Pendant 1"), sorted(pendants)):  # Pendant 2 sits above Pendant 1
        out[slot] = item
    return out


# in-game window box around its yellow title, measured on screenshots at 100% UI size: (dx, dy, w, h).
# Bonus Stat: just the item icon, its name and the Bonus Stats lines (stops above "Combat Power Change").
_GAME_WINDOW_BOX = {"bonus": (-10, -10, 414, 410), "equip": (-12, -10, 365, 435)}


def _details_on(rgb):
    """Is the "Details" toggle on in a Bonus Stat box found by _find_game_window? (off = no tier badges)"""
    a = rgb[260:300, 300:].astype(np.int16)
    return int(((a[..., 0] > 150) & (a[..., 1] > 180) & (a[..., 2] < 80)).sum()) > 50


@functools.lru_cache(maxsize=1)
def _title_refs():
    return {k: np.asarray(Image.open(os.path.join(ITEMS_ASSETS_DIR, "flame", f"title_{k}.png")).convert("L")) > 127
            for k in _GAME_WINDOW_BOX}


def _find_game_window(rgb, which):
    """(x, y, w, h) of the in-game Bonus Stat ("bonus") or equipment ("equip") window in an RGB screenshot,
    found by the yellow title text; None if it isn't there."""
    t = _title_refs()[which].astype(np.float32)
    a = rgb.astype(np.int16)
    yel = ((a[..., 0] > 170) & (a[..., 1] > 170) & (a[..., 2] < 110)).astype(np.float32)
    H, W = yel.shape
    h, w = t.shape
    if h > H or w > W:
        return None
    Hp, Wp = 1 << (H + 64).bit_length(), 1 << (W + 64).bit_length()
    hit = np.fft.irfft2(np.fft.rfft2(yel, (Hp, Wp)) * np.conj(np.fft.rfft2(t, (Hp, Wp))), (Hp, Wp))[:H - h + 1, :W - w + 1]
    ii = np.pad(yel.cumsum(0).cumsum(1), ((1, 0), (1, 0)))  # integral image: yellow pixels per template-sized box
    allp = ii[h:, w:] - ii[:-h, w:] - ii[h:, :-w] + ii[:-h, :-w]
    score = (2 * hit - allp) / t.sum()  # title pixels hit minus stray yellow: 1.0 = exact, other windows ~0.1
    y, x = np.unravel_index(np.argmax(score), score.shape)
    if score[y, x] < 0.8:
        return None
    dx, dy, bw, bh = _GAME_WINDOW_BOX[which]
    x0, y0 = max(0, int(x) + dx), max(0, int(y) + dy)
    return x0, y0, min(bw, W - x0), min(bh, H - y0)


def _maple_window_center():
    """Physical-pixel centre of the MapleStory window, or None if it isn't open (or is minimised)."""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW("MapleStoryClass", None) or user32.FindWindowW(None, "MapleStory")
        if not hwnd or user32.IsIconic(hwnd):
            return None
        r = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
            return None
        return (r.left + r.right) // 2, (r.top + r.bottom) // 2
    except (AttributeError, OSError):
        return None


def _maple_window_rect():
    """(left, top, right, bottom) of the MapleStory window in physical pixels, or None."""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW("MapleStoryClass", None) or user32.FindWindowW(None, "MapleStory")
        if not hwnd or user32.IsIconic(hwnd):
            return None
        r = wintypes.RECT()
        return (r.left, r.top, r.right, r.bottom) if user32.GetWindowRect(hwnd, ctypes.byref(r)) else None
    except (AttributeError, OSError):
        return None


def _screen_for_physical_point(x, y):
    """QScreen containing a physical-pixel point (screens' top-left is native; size scales with DPI)."""
    for sc in QApplication.screens():
        g, d = sc.geometry(), sc.devicePixelRatio()
        if g.x() <= x < g.x() + g.width() * d and g.y() <= y < g.y() + g.height() * d:
            return sc
    return None


# ── Flame OCR: read the in-game "Bonus Stat" window (Details on) ────────────────────────
# Windows OCR (no install) on the game's pixel font: it reads names and most numbers but drops values ending in
# "%". So each text line is read twice in ONE OCR call — as-is and with its last glyph cut off — and every value is
# checked against the real flame table for the item's level before it's accepted.
_FLAME_OCR_SCRIPT = r'''
param([string]$ImagePath)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime] | Out-Null
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { Write-Output "__OCR_ENGINE_UNAVAILABLE__"; exit }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
foreach ($line in $result.Lines) { $ys = @($line.Words | ForEach-Object { $_.BoundingRect.Y }); $y = [int]$ys[0]; Write-Output ("$y|" + $line.Text) }
'''


def _ocr_lines(img):
    """[(y, text)] from Windows OCR for a PIL image; None if OCR isn't available."""
    d = tempfile.mkdtemp(prefix="bt_ocr_")
    ip, sp = os.path.join(d, "img.png"), os.path.join(d, "ocr.ps1")
    try:
        img.save(ip)
        with open(sp, "w", encoding="utf-8") as f:
            f.write(_FLAME_OCR_SCRIPT)
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-File", sp, "-ImagePath", ip], capture_output=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        for p in (ip, sp):
            try:
                os.remove(p)
            except OSError:
                pass
        try:
            os.rmdir(d)
        except OSError:
            pass
    out = r.stdout.decode("utf-8", "replace")
    if r.returncode != 0 or "__OCR_ENGINE_UNAVAILABLE__" in out:
        return None
    lines = []
    for ln in out.splitlines():
        y, _, t = ln.partition("|")
        if y.strip().lstrip("-").isdigit() and t.strip():
            lines.append((int(y), t.strip()))
    return lines


def _flame_text_lines(rgb):
    """Crops (x0, x1, y0, y1) of each light-grey text line, skipping the green tier badges."""
    f = rgb.astype(np.int16)
    mx, mn = f.max(-1), f.min(-1)
    text = (mn > 120) & (mx - mn < 45)  # light grey, unsaturated = game text
    green = (f[..., 1] - f[..., 0] > 40) & (f[..., 1] - f[..., 2] > 15) & (f[..., 1] > 90)  # badge teal, not the blue glow
    for x in np.where(text.sum(0) > 20)[0]:  # erase window borders: vertical runs taller than any glyph
        col = text[:, x]
        edges = np.flatnonzero(np.diff(np.r_[0, col.astype(np.int8), 0]))
        for a, b in zip(edges[::2], edges[1::2]):
            if b - a > 20:
                text[a:b, x] = False
    rows = np.where(text.sum(1) > 0)[0]
    lines, start = [], None
    for y in range(rgb.shape[0] + 1):
        on = y < rgb.shape[0] and text[y].any()
        if on and start is None:
            start = y
        elif not on and start is not None:
            if 6 <= y - start <= 30:  # game text is 9-14 px tall; taller blocks are artwork, not stat lines
                lines.append((start, y))
            start = None
    out = []
    for y0, y1 in lines:
        band = text[y0:y1].copy()
        gcols = green[y0:y1].sum(0) >= 3
        if gcols.any():  # drop the badge (first green block from the left) and everything left of it
            g = np.where(gcols)[0]
            end = g[0]
            while end + 1 < len(gcols) and gcols[end + 1]:
                end += 1
            band[:, :end + 1] = False
        cols = np.where(band.any(0))[0]
        if len(cols):
            out.append((int(cols.min()), int(cols.max()) + 1, y0, y1, band))
    return out


_OCR_FIX = (("LI-JK", "LUK"), ("LIJK", "LUK"), ("LJK", "LUK"), ("LUX", "LUK"), ("INIT", "INT"), ("1NT", "INT"),
            ("|NT", "INT"), ("5TR", "STR"), ("$TR", "STR"), ("0EX", "DEX"), ("DFX", "DEX"))


_DIGIT_FIX = str.maketrans({"S": "5", "O": "0", "D": "0", "I": "1", "L": "1", "|": "1", "B": "8", "Z": "2", "G": "6"})


def _parse_flame_line(text):
    """(stat, number) from one OCR'd line like 'STR. LUK +42' or 'All Stats +5', else (None, None)."""
    import difflib
    t = text.upper().replace(" T ", "T ")
    for a, b in _OCR_FIX:
        t = t.replace(a, b)
    t = re.sub(r"\bIN\s+T\b", "INT", t)
    # value: what follows "+"/"-", with letters OCR confuses for digits fixed ("+3S" -> 35)
    m = re.findall(r"[+-]\s*([0-9SOILBZG|]{1,4})", t)
    raw = m[-1].translate(_DIGIT_FIX) if m else (re.findall(r"(\d+)", t) or [""])[-1]
    num = int(raw) if raw.isdigit() else None
    words = re.findall(r"[A-Z0-9$|]{2,5}", t.split("+")[0])
    base = []
    for wd in words:  # fuzzy stat names: DFX/0EX -> DEX, LJK -> LUK, 5TR -> STR
        hit = wd if wd in _PURE else (difflib.get_close_matches(wd, _PURE, n=1, cutoff=0.6) or [None])[0]
        if hit and hit not in base:
            base.append(hit)
    if "ALL STAT" in t:
        stat = "All Stats%"
    elif "BOSS" in t:
        stat = "Boss%"
    elif "LEVEL" in t or "REQ" in t:
        stat = "Level Reduction"
    elif "DAMAGE" in t or "DMG" in t:
        stat = "Damage%"
    elif "MAGIC" in t:
        stat = "MATT"
    elif "ATT" in t:
        stat = "ATT"
    elif "HP" in t:
        stat = "Max HP"
    elif "MP" in t:
        stat = "Max MP"
    elif "DEF" in t:
        stat = "DEF"
    elif "SPEED" in t:
        stat = "Speed"
    elif "JUMP" in t:
        stat = "Jump"
    elif len(base) == 2:
        stat = "+".join(sorted(base, key=_PURE.index))
    elif len(base) == 1:
        stat = base[0]
    else:
        return None, None
    return stat, num


def _flame_tier_for(stat, value, level, base_att=0, weapon=False):
    """Tier (1-7) whose flame value equals `value` for this item, else None."""
    if value is None:
        return None
    for t in range(7, 0, -1):
        if _flame_value(stat, t, level, base_att, weapon) == value:
            return t
    return None


def _read_flame_window(rgb, level, weapon=False, base_att=0):
    """Read the Bonus Stat window. Returns (flame {stat: tier}, item-name text lines, lines we couldn't place)."""
    found = _flame_text_lines(rgb)
    if not found:
        return {}, [], []
    gray = 255 - rgb.astype(np.float32).mean(-1)  # dark text on white for OCR
    # Windows OCR is unstable on this font (the same line came back as "INT +35", "DEXI INT +35", "DEX, INT +35"
    # depending on margin/scale), so every line is read in 3 layouts plus once with its last glyph ("%") cut.
    # ponytail: a 4th layout costs ~0 (it's one OCR call either way) if a line still slips through.
    LAYOUTS = ((3.0, 24), (3.0, 120), (4.5, 60))
    KINDS = len(LAYOUTS) + 1
    tallest = max(y1 - y0 for _x0, _x1, y0, y1, _b in found)
    widest = max(x1 - x0 for x0, x1, *_ in found)
    slot_h = int(tallest * 4.5) + 80
    sheet = Image.new("L", (int(widest * 4.5) + 260, slot_h * KINDS * len(found)), 255)
    for k, (x0, x1, y0, y1, band) in enumerate(found):
        crop = ImageOps.autocontrast(Image.fromarray(np.clip(gray[y0:y1, x0:x1], 0, 255).astype(np.uint8)))
        for j, (sc, pad) in enumerate(LAYOUTS):
            im = crop.resize((int(crop.width * sc), int(crop.height * sc)), Image.LANCZOS)
            sheet.paste(im, (pad, (k * KINDS + j) * slot_h + 30))
        cols = np.where(band[:, x0:x1].any(0))[0]  # glyph gaps -> cut the last glyph (usually "%")
        gaps = [i for i in range(1, len(cols)) if cols[i] - cols[i - 1] > 1]
        if gaps:
            cut = int(cols[gaps[-1] - 1]) + 1
            im = crop.crop((0, 0, cut, crop.height))
            sheet.paste(im.resize((im.width * 3, im.height * 3), Image.LANCZOS), (24, (k * KINDS + KINDS - 1) * slot_h + 30))
    ocr, per = [], max(1, 9000 // (slot_h * KINDS))  # Windows OCR silently fails on images > ~10000 px
    for c0 in range(0, len(found), per):
        part = _ocr_lines(sheet.crop((0, c0 * KINDS * slot_h, sheet.width, min(len(found), c0 + per) * KINDS * slot_h)))
        if part is None:
            return None, [], []
        ocr += [(y + c0 * KINDS * slot_h, t) for y, t in part]
    reads = {}  # line -> [(kind, text)]
    for y, t in ocr:
        idx = int(y // slot_h)
        reads.setdefault(idx // KINDS, []).append((idx % KINDS, t))

    flame, names, unknown = {}, [], []
    for k in range(len(found)):
        texts = reads.get(k, [])
        votes = {}
        for kind, txt in texts:
            stat, num = _parse_flame_line(txt)
            if stat is None or num is None:
                continue
            tier = _flame_tier_for(stat, num, level, base_att, weapon)
            if tier is None and kind == KINDS - 1 and stat.endswith("%") and num >= 10:
                tier = _flame_tier_for(stat, num // 10, level, base_att, weapon)  # "+59": a sliver of "%" was left
            if tier is None or (kind == KINDS - 1 and not stat.endswith("%")):
                continue  # the cut copy is only trusted for % values
            votes[(stat, tier)] = votes.get((stat, tier), 0) + 1 + ("+" in stat)  # two-stat reads win ties
        if votes:
            stat, tier = max(votes, key=votes.get)
            if stat not in flame:
                flame[stat] = tier
            continue
        shown = next((t for kind, t in texts if kind == 0), texts[0][1] if texts else "")
        if not shown:
            continue
        (unknown if re.search(r"[+-]\s*\d", shown) else names).append(shown)  # only "+value" lines are reported
    return flame, names, unknown


def _icon_match_mse(rgb, refs, scale=2):
    """Best mean squared RGB error of any of `refs` (from _flame_icon_refs) anywhere in `rgb`, icons drawn at
    `scale`x (the Bonus Stat window shows the item icon at 2x). Real matches score < 100, other items > 2000."""
    shot = rgb.astype(np.float32)
    gray = shot @ np.float32([0.299, 0.587, 0.114])
    H, W = gray.shape
    Hp, Wp = 1 << (H + 128).bit_length(), 1 << (W + 128).bit_length()
    fi, fi2 = np.fft.rfft2(gray, (Hp, Wp)), np.fft.rfft2(gray * gray, (Hp, Wp))
    best = float("inf")
    for _item, _g, col, mk in refs:
        col = np.kron(col, np.ones((scale, scale, 1), np.float32))
        mk = np.kron(mk, np.ones((scale, scale), np.float32))
        h, w = mk.shape
        if h > H or w > W:
            continue
        g = col @ np.float32([0.299, 0.587, 0.114])
        s2 = np.fft.irfft2(fi2 * np.conj(np.fft.rfft2(mk, (Hp, Wp))), (Hp, Wp))[:H - h + 1, :W - w + 1]
        st = np.fft.irfft2(fi * np.conj(np.fft.rfft2(mk * g, (Hp, Wp))), (Hp, Wp))[:H - h + 1, :W - w + 1]
        y, x = np.unravel_index(np.argmin(s2 - 2 * st + (mk * g * g).sum()), s2.shape)
        best = min(best, float((((shot[y:y + h, x:x + w] - col) ** 2).sum(-1) * mk).sum() / mk.sum() / 3))
    return best


def _qpixmap_to_rgb(pix):
    img = pix.toImage().convertToFormat(QImage.Format.Format_RGB888)
    w, h = img.width(), img.height()
    ptr = img.constBits()
    ptr.setsize(img.sizeInBytes())
    return np.frombuffer(ptr, np.uint8).reshape(h, img.bytesPerLine())[:, :w * 3].reshape(h, w, 3).copy()


def _flame_value(stat, tier, level, base_att=0, weapon=False):
    """Stat a flame line of this tier gives on an item of this level."""
    if stat in _PURE or stat == "DEF":  # 8/tier at 140-159 … 11 at 200-229, 12 at 230+
        return (level // 20 + 1 if level < 200 else 11 if level < 230 else 12) * tier
    if stat in _MIXED:  # 4 at 120-159, 5 at 160-199, 6 at 200-249, 7 at 250+
        return (level // 40 + 1 if level < 200 else 6 if level < 250 else 7) * tier
    if stat in ("Max HP", "Max MP"):  # 30 per 10 levels up to 199, then 20 per 10 levels (600 at 200, 700 at 250)
        return (level // 10 * 30 if level < 200 else 600 + (level - 200) // 10 * 20) * tier
    if stat in ("ATT", "MATT"):
        if not weapon:
            return tier
        # flame-advantage weapons: % of base ATT = band × tier × 1.1^(tier-3), band = level/40 + 1, rounded up
        # (StrategyWiki's table stops at "200+ = 6"; Lv 250 Destiny weapons use 7, as in mafhcow's calculator)
        pct = (level // 40 + 1) * tier * 1.1 ** (tier - 3)
        return math.ceil(round(base_att * pct / 100, 6))
    if stat == "Boss%":
        return 2 * tier
    if stat == "Level Reduction":
        return 5 * tier
    return tier  # Speed, Jump, All Stats%, Damage%


def _flame_weights(job, w_sec, w_att, w_all, w_dmg):
    """Main-stat value of 1 point of each flame stat for this job."""
    main, sec, matt = FLAME_JOBS[job]
    wt = {s: 1.0 if s in main else (w_sec if s in sec else 0.0) for s in _PURE}
    for m in _MIXED:
        a, b = m.split("+")
        wt[m] = wt[a] + wt[b]
    wt["MATT" if matt else "ATT"] = w_att
    wt["All Stats%"] = w_all * len(main)
    wt["Boss%"] = wt["Damage%"] = w_dmg
    return wt


_TOTAL_ORDER = ("Max HP", "Max MP", "ATT", "MATT", "DEF", "Speed", "Jump", "All Stats%", "Boss%", "Damage%",
                "Level Reduction")


def _flame_totals(flame, level, base_att=0, weapon=False):
    """What the flame adds in total, like the game shows it: 'STR +144 · LUK +42 · All Stats +5%'."""
    tot = {}
    for stat, tier in flame.items():
        if not tier:
            continue
        v = _flame_value(stat, tier, level, base_att, weapon)
        for part in (stat.split("+") if stat in _MIXED else [stat]):
            tot[part] = tot.get(part, 0) + v
    out = [f"{p} +{tot[p]}" for p in _PURE if p in tot]
    for k in _TOTAL_ORDER:
        if k in tot:
            out.append(f"Required Level -{tot[k]}" if k == "Level Reduction"
                       else f"{k[:-1]} +{tot[k]}%" if k.endswith("%") else f"{k} +{tot[k]}")
    return " · ".join(out)


def _flame_score(flame, level, weights, base_att=0, weapon=False):
    return sum(_flame_value(s, t, level, base_att, weapon) * weights.get(s, 0)
               for s, t in flame.items() if t)


@functools.lru_cache(maxsize=16)
def _flame_score_dist(level, weapon, base_att, weights_key, flame_type, nonboss=False):
    """Exact distribution of the flame score for one reroll: (sorted unique scores, their probabilities).
    ponytail: assumes every line type is equally likely to be picked (KMS line weights not public)."""
    w = dict(weights_key)
    probs = FLAME_TIER_PROBS[flame_type]
    if nonboss:
        probs = {t - 2: p for t, p in probs.items()}
    tiers = list(probs)
    p = np.array([probs[t] for t in tiers])
    lines = FLAME_LINES_WEAPON if weapon else FLAME_LINES_ARMOR
    s = np.array([[_flame_value(st, t, level, base_att, weapon) * w.get(st, 0) for t in tiers] for st in lines])
    tots, prs = [], []
    for k, pk in (FLAME_NONBOSS_LINES if nonboss else {4: 1.0}).items():
        c = np.array(list(itertools.combinations(range(len(lines)), k)))
        tot, pr = np.zeros((len(c), 1)), np.ones(1)
        for j in range(k):  # add one line at a time: every tier of every line in the combination
            tot = (tot[:, :, None] + s[c[:, j]][:, None, :]).reshape(len(c), -1)
            pr = np.outer(pr, p).ravel()
        tots.append(tot.ravel())
        prs.append(np.tile(pr, len(c)) * pk / len(c))
    uniq, inv = np.unique(np.round(np.concatenate(tots), 6), return_inverse=True)
    return uniq, np.bincount(inv, weights=np.concatenate(prs))


def _flame_beat_chance(cur, level, weights, flame_type, base_att=0, weapon=False, nonboss=False):
    """(chance one reroll scores higher than `cur`, average reroll score, expected score gained per flame
    when you only keep better results — mafhcow's E[gain])."""
    scores, pr = _flame_score_dist(level, weapon, base_att, tuple(sorted(weights.items())), flame_type, nonboss)
    better = scores > cur + 1e-6
    return float(pr[better].sum()), float((scores * pr).sum()), float(((scores - cur) * pr)[better].sum())


def _fmt_hp(n):
    for size, unit in ((1e15, "Q"), (1e12, "T"), (1e9, "B"), (1e6, "M")):
        if n >= size:
            return f"{n / size:.2f}".rstrip("0").rstrip(".") + unit
    return f"{n:,}"

# Items whose loot icon has only a 2-way left-click toggle instead of the normal
# 3-way state cycle: click once to stamp the mapped overlay icon on top (e.g. the
# ring box was converted into its grindstone), click again to go back to plain.
SPECIAL_ITEM_OVERLAYS = {
    "life boss ring box": "Grindstone of Life",
}

LABEL_FONT_SIZE = 11

ITEM_CATEGORIES = [
    ("Pitched", "#bf55ec", {
        "black heart", "berserked", "total control", "commanding force earring",
        "cursed red spellbook", "dreamy belt", "endless terror", "genesis badge",
        "mitra rage", "magic eye patch", "source of suffering",
    }),
    ("Dawn", "#f0c040", {
        "daybreak", "slime ring",
    }),
    ("Brilliant", "#3498db", {
        "blissful nightmare", "whisper of the source", "oath of death", "immortal legacy",
        "original sin of pride", "sanguinary spirit",
    }),
    # Filled in from the user's own saved items — see BossTrackerApp._apply_custom_items.
    ("Custom", "#2ecc71", set()),
    ("Others", "#888888", set()),
]
CUSTOM_CATEGORY_NAMES = ITEM_CATEGORIES[-2][2]


def _hidden_from_shelf(name):
    """The Eternal gear pieces clutter the main page's Item Inventory — only the two
    Eternal Armor Boxes belong there. The files stay put, so every other screen that
    reads the assets folder still sees them."""
    n = name.lower()
    return n.startswith("eternal ") and "box" not in n

PITCHED_ITEMS = [
    ("Berserked", "Berserked.png"),
    ("Total Control", "Total Control.png"),
    ("Commanding Force Earring", "Commanding Force Earring.png"),
    ("Dreamy Belt", "Dreamy Belt.png"),
    ("Endless Terror", "Endless Terror.png"),
    ("Magic Eye Patch", "Magic Eye Patch.png"),
    ("Source Of Suffering", "Source Of Suffering.png"),
    ("Blissful Nightmare", "Blissful Nightmare.png"),
    ("Whisper of the Source", "Whisper of the Source.png"),
    ("Oath of Death", "Oath of Death.png"),
    ("Immortal Legacy", "Immortal Legacy.png"),
    ("Original Sin of Pride", "Original Sin of Pride.png"),
    ("Sanguinary Spirit", "Sanguinary Spirit.png"),
    ("DayBreak", "DayBreak.png"),
    ("Slime Ring", "Slime Ring.png"),
    ("Eternal Hat", "Eternal Hat.png"),
    ("Eternal Top", "Eternal Top.png"),
    ("Eternal Bottom", "Eternal Bottom.png"),
    ("Eternal Shoulder", "Eternal Shoulder.png"),
    ("Eternal Cape", "Eternal Cape.png"),
    ("Eternal Glove", "Eternal Glove.png"),
    ("Eternal Boots", "Eternal Boots.png"),
]

PITCHED_SOURCE_COUNT = 5
PITCHED_SOURCE_COLORS = ["#4fd1c5", "#e74c3c", "#9b59b6", "#8e44ad", "#f0c040"]
PITCHED_SOURCE_ICONS = ["Source 1.png", "Source 2.png", "Source 3.png", "Source 4.png", "Source 5.png"]
PITCHED_SOURCE_NAMES = ["Drops", "Trace Restoration", "Pitched Star Core", "Pitched Whispers", "Pitched Box"]

BOSS_DROPS = {
    ("lotus", "Hard"):              ["Black Heart", "Berserked"],
    ("lotus", "Extreme"):           ["Black Heart", "Berserked", "Total Control"],
    ("darknell", "Hard"):           ["Commanding Force Earring"],
    ("will", "Hard"):               ["Cursed Red Spellbook"],
    ("lucid", "Hard"):              ["Dreamy Belt"],
    ("gloom", "Chaos"):             ["Endless Terror"],
    ("blackmage", "Hard"):          ["Genesis Badge"],
    ("blackmage", "Extreme"):       ["Genesis Badge", "Exceptional Hammer (Belt)"],
    ("seren", "Normal"):            ["DayBreak"],
    ("seren", "Hard"):              ["DayBreak", "Mitra Rage"],
    ("seren", "Extreme"):           ["DayBreak", "Mitra Rage", "Exceptional Hammer (Face Acc)"],
    ("kalos", "Normal"):            ["Grindstone of Life"],
    ("kalos", "Chaos"):             ["Grindstone of Life", "Eternal Armor Box (Kalos)", "Life Boss Ring Box"],
    ("kalos", "Extreme"):           ["Grindstone of Life", "Exceptional Hammer (Eye Acc)", "Eternal Armor Box (Kalos)", "Life Boss Ring Box"],
    ("first adversary", "Normal"):  ["Grindstone of Life"],
    ("first adversary", "Hard"):    ["Grindstone of Life", "Immortal Legacy", "Eternal Armor Box (Kalos)", "Life Boss Ring Box"],
    ("first adversary", "Extreme"): ["Grindstone of Life", "Immortal Legacy", "Exceptional Hammer (Medal)", "Eternal Armor Box (Kalos)", "Life Boss Ring Box"],
    ("damien", "Hard"):             ["Magic Eye Patch"],
    ("baldrix", "Normal"):          ["Grindstone of Faith", "Life Boss Ring Box"],
    ("baldrix", "Hard"):            ["Grindstone of Faith", "Oath of Death", "Eternal Armor Box (Limbo)", "Life Boss Ring Box"],
    ("guardian angel slime", "Normal"): ["Slime Ring"],
    ("guardian angel slime", "Chaos"):  ["Slime Ring"],
    ("vhilla", "Normal"):           ["DayBreak"],
    ("vhilla", "Hard"):             ["DayBreak", "Source Of Suffering"],
    ("kaling", "Normal"):           ["Grindstone of Life"],
    ("kaling", "Hard"):             ["Grindstone of Faith", "Eternal Armor Box (Kalos)", "Life Boss Ring Box"],
    ("kaling", "Extreme"):          ["Grindstone of Faith", "Exceptional Hammer (Earrings)", "Eternal Armor Box (Kalos)", "Life Boss Ring Box"],
    ("limbo", "Normal"):            ["Grindstone of Faith", "Life Boss Ring Box"],
    ("limbo", "Hard"):              ["Grindstone of Faith", "Eternal Armor Box (Limbo)", "Life Boss Ring Box", "Whisper of the Source"],
    ("malefic star", "Normal"):     ["Grindstone of Life"],
    ("malefic star", "Hard"):       ["Grindstone of Faith", "Eternal Armor Box (Kalos)", "Life Boss Ring Box", "Blissful Nightmare"],
    ("jupiter", "Normal"):          ["Grindstone of Faith", "Life Boss Ring Box"],
    ("jupiter", "Hard"):            ["Grindstone of Faith", "Eternal Armor Box (Limbo)", "Life Boss Ring Box", "Original Sin of Pride"],
    ("bellona", "Normal"):          ["Grindstone of Life"],
    ("bellona", "Hard"):            ["Grindstone of Faith", "Eternal Armor Box (Limbo)", "Life Boss Ring Box", "Sanguinary Spirit"],
}

# Pristine copy of the built-in drop table. Custom items are merged on top of this each
# time they change, so removing one actually takes its drops back out.
_BUILTIN_BOSS_DROPS = {k: list(v) for k, v in BOSS_DROPS.items()}


def _item_state(item):
    if "state" in item:
        return item["state"]
    return 2 if item.get("checked", False) else 0


def _new_pitched_entry(name, icon_path=None):
    return {"name": name, "icon_path": icon_path, "sources": [0] * PITCHED_SOURCE_COUNT,
            "star": 0, "destructions": 0,
            "sessions": [{"star": 0, "entries": [], "destructions": 0}]}


def _default_difficulty(boss_name):
    tiers = list(BOSS_DIFFICULTY_MAP.get(boss_name, {"Normal": 0, "Hard": 0}).keys())
    for preferred in ("Hard", "Chaos"):
        if preferred in tiers:
            return preferred
    return tiers[-1]


LOWER_PRICE_THRESHOLD = 200_000_000


def _boss_worth(boss_name):
    """Highest crystal meso value across this boss's difficulty tiers."""
    tiers = BOSS_DIFFICULTY_MAP.get(boss_name)
    if not tiers:
        return 0
    return max(tiers.values())


def _fmt_meso_short(n):
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.2f}B"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    return f"{n:,}"


def _item_category(item_name):
    """Inventory category (Pitched / Dawn / Brilliant / Others) for an item display name."""
    name_lower = item_name.lower()
    for cat, _color, names in ITEM_CATEGORIES[:-1]:
        if name_lower in names:
            return cat
    return "Others"


@functools.lru_cache(maxsize=None)
def _boss_files():
    """(full_path, lowercase_key, display_name) for every boss PNG, sorted by filename."""
    if not os.path.isdir(BOSS_ASSETS_DIR):
        return ()
    return tuple(
        (os.path.join(BOSS_ASSETS_DIR, f), os.path.splitext(f)[0].lower(), os.path.splitext(f)[0])
        for f in sorted(os.listdir(BOSS_ASSETS_DIR)) if f.lower().endswith('.png')
    )


@functools.lru_cache(maxsize=512)
def _scaled_pixmap(path, size):
    return QPixmap(path).scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation)


class DraggableAssetItem(QLabel):
    def __init__(self, name, image_path, show_price=False):
        super().__init__()
        self.name = name
        self.image_path = image_path

        self.setFixedSize(70, 80)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet("background-color: #2b2b2b; color: white; border-radius: 6px; border: 1px solid #3e3e3e;")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

        if show_price:
            tiers = BOSS_DIFFICULTY_MAP.get(name.lower())
            if tiers:
                self.setToolTip("\n".join(f"{diff}: {_fmt_meso_short(meso)}" for diff, meso in tiers.items()))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        self.img_label = QLabel()
        self.img_label.setPixmap(_scaled_pixmap(image_path, 32))
        self.img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.img_label)

        self.txt_label = QLabel(self.name)
        self.txt_label.setStyleSheet("font-size: 8px; font-weight: bold;")
        self.txt_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.txt_label.setWordWrap(True)
        layout.addWidget(self.txt_label)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            drag = QDrag(self)
            mime_data = QMimeData()
            mime_data.setText(f"{self.image_path}|{self.name}")
            drag.setMimeData(mime_data)
            drag.setPixmap(self.img_label.pixmap())
            drag.exec(Qt.DropAction.CopyAction)


class ClickableCellIcon(QWidget):
    def __init__(self, item_index, image_path, item_state, difficulty_text, party_size, is_inherited, left_click_cb,
                 right_click_cb, party_click_cb=None, boss_key=None, is_converted=False):
        super().__init__()
        self.item_index = item_index
        self.left_click_cb = left_click_cb
        self.right_click_cb = right_click_cb
        self.party_click_cb = party_click_cb

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.img_label = QLabel()
        self.img_label.setFixedSize(35, 35)
        self.img_label.setCursor(Qt.CursorShape.PointingHandCursor)

        base_pixmap = _scaled_pixmap(image_path, 35)

        item_stem = os.path.splitext(os.path.basename(image_path))[0].lower()
        overlay_name = SPECIAL_ITEM_OVERLAYS.get(item_stem)

        # FIXED: Translucent visual treatment for inherited scrolling timeline entries
        if is_inherited:
            inherited_pixmap = QPixmap(base_pixmap.size())
            inherited_pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(inherited_pixmap)
            painter.setOpacity(0.60)
            painter.drawPixmap(0, 0, base_pixmap)
            painter.end()
            self.img_label.setPixmap(inherited_pixmap)
            self.img_label.setToolTip(
                "Rolling Rollover Clear\nLeft-click icon: Modify difficulty here\nRight-click: Break chain")
        else:
            if item_state == 2:
                final_pixmap = QPixmap(base_pixmap.size())
                final_pixmap.fill(Qt.GlobalColor.transparent)
                painter = QPainter(final_pixmap)
                painter.setOpacity(0.4)
                painter.drawPixmap(0, 0, base_pixmap)
                painter.setOpacity(0.3)
                painter.setBrush(QColor(50, 50, 50))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRect(0, 0, 35, 35)
                painter.end()
            elif item_state == 1:
                final_pixmap = QPixmap(base_pixmap.size())
                final_pixmap.fill(Qt.GlobalColor.transparent)
                painter = QPainter(final_pixmap)
                painter.setOpacity(0.85)
                painter.drawPixmap(0, 0, base_pixmap)
                painter.setOpacity(0.38)
                painter.setBrush(QColor(180, 55, 20))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRect(0, 0, 35, 35)
                painter.end()
            else:
                final_pixmap = base_pixmap

            if is_converted and overlay_name:
                overlay_path = os.path.join(ITEMS_ASSETS_DIR, f"{overlay_name}.png")
                if os.path.exists(overlay_path):
                    final_pixmap = QPixmap(final_pixmap)
                    overlay_pixmap = _scaled_pixmap(overlay_path, 18)
                    painter = QPainter(final_pixmap)
                    painter.drawPixmap(35 - overlay_pixmap.width(), 35 - overlay_pixmap.height(), overlay_pixmap)
                    painter.end()

            self.img_label.setPixmap(final_pixmap)

            if difficulty_text is None:
                if boss_key:
                    bparts = boss_key.split("|", 1)
                    bname = bparts[0].replace("_", " ").title()
                    bdiff = bparts[1].title() if len(bparts) > 1 else ""
                    boss_line = f"\nFrom: {bname} ({bdiff})" if bdiff else f"\nFrom: {bname}"
                else:
                    boss_line = ""
                if overlay_name:
                    self.img_label.setToolTip(
                        f"Item Drop{boss_line}\nLeft-click: Toggle\n"
                        f"  Normal  = obtained & counted\n"
                        f"  With badge = converted into {overlay_name}\n"
                        "Right-click: Remove item")
                else:
                    self.img_label.setToolTip(
                        f"Item Drop{boss_line}\nLeft-click: Cycle state\n"
                        "  Normal  = obtained & counted\n"
                        "  Red tint = dropped, not collected (not counted)\n"
                        "  Grey    = ignored / won't count\n"
                        "Right-click: Remove item")
            else:
                self.img_label.setToolTip(
                    "Explicit Week Entry\nLeft-click icon: Cycle Difficulty\nRight-click: Delete configuration stamp")

        layout.addWidget(self.img_label)

        if difficulty_text:
            text_hbox = QHBoxLayout()
            text_hbox.setContentsMargins(0, 0, 0, 0)
            text_hbox.setSpacing(2)
            text_hbox.setAlignment(Qt.AlignmentFlag.AlignCenter)

            self.diff_label = QLabel(difficulty_text)
            fs = LABEL_FONT_SIZE
            if difficulty_text == "Extreme":
                self.diff_label.setStyleSheet(
                    f"font-size: {fs}px; color: #bf55ec; font-weight: bold; background: transparent;")
            elif difficulty_text == "Chaos":
                self.diff_label.setStyleSheet(
                    f"font-size: {fs}px; color: #ff9900; font-weight: bold; background: transparent;")
            elif difficulty_text == "Hard":
                self.diff_label.setStyleSheet(
                    f"font-size: {fs}px; color: #ff3333; font-weight: bold; background: transparent;")
            elif difficulty_text == "Easy":
                self.diff_label.setStyleSheet(
                    f"font-size: {fs}px; color: #2ecc71; font-weight: bold; background: transparent;")
            else:
                self.diff_label.setStyleSheet(
                    f"font-size: {fs}px; color: #a0a0a0; font-weight: bold; background: transparent;")
            self.diff_label.setCursor(Qt.CursorShape.PointingHandCursor)
            self.diff_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text_hbox.addWidget(self.diff_label)

            self.party_label = QLabel(f"({party_size})")
            self.party_label.setStyleSheet(
                f"font-size: {fs}px; color: #3498db; font-weight: bold; background: transparent; padding-left: 1px;")
            self.party_label.setCursor(Qt.CursorShape.PointingHandCursor)
            self.party_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text_hbox.addWidget(self.party_label)

            self.party_label.mousePressEvent = self.handle_party_label_click

            container_widget = QWidget()
            container_widget.setLayout(text_hbox)
            layout.addWidget(container_widget)

    def handle_party_label_click(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.party_click_cb is not None:
            self.party_click_cb(self.item_index)
            event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self.left_click_cb is not None:
                self.left_click_cb(self.item_index)
        elif event.button() == Qt.MouseButton.RightButton:
            if self.right_click_cb is not None:
                self.right_click_cb(self.item_index)
            event.accept()


class BlackMageToggle(QLabel):
    """Checkbox icon for a boss tracked on the Overview card (monthly Black Mage, weekly Seren)."""
    def __init__(self, image_path, is_done, difficulty_text, click_cb, right_click_cb,
                 done_tip=None, todo_tip=None, todo_style=None):
        super().__init__()
        self.click_cb = click_cb
        self.remove_cb = right_click_cb
        self.setFixedSize(35, 35)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        base_pixmap = _scaled_pixmap(image_path, 35)
        if is_done:
            self.setPixmap(base_pixmap)
            self.setStyleSheet("border: 2px solid #2ecc71; border-radius: 4px;")
            self.setToolTip(done_tip or (f"Black Mage ({difficulty_text}) — Monthly\n"
                                         "Left-click: Uncheck\nRight-click: Edit difficulty / party size"))
        else:
            dim_pixmap = QPixmap(base_pixmap.size())
            dim_pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(dim_pixmap)
            painter.setOpacity(0.35)
            painter.drawPixmap(0, 0, base_pixmap)
            painter.end()
            self.setPixmap(dim_pixmap)
            self.setStyleSheet(todo_style or "border: 1px dashed #888888; border-radius: 4px;")
            self.setToolTip(todo_tip or "Black Mage (Monthly)\nClick to mark done this month")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.click_cb()
        elif event.button() == Qt.MouseButton.RightButton:
            self.remove_cb()
        event.accept()


class DynamicCalendarCell(QFrame):
    def __init__(self, char_id, week_key, is_current_week, drop_cb, left_click_cb, right_click_cb,
                 party_click_cb=None, wrap_cols=None, min_size=None):
        super().__init__()
        self.char_id = char_id
        self.week_key = week_key
        self.is_current_week = is_current_week
        self.drop_cb = drop_cb
        self.left_click_cb = left_click_cb
        self.right_click_cb = right_click_cb
        self.party_click_cb = party_click_cb
        self.wrap_cols = wrap_cols
        self._icon_count = 0

        self.setFrameShape(QFrame.Shape.Box)
        self.default_style = "background-color: #221c16; border: 1px dashed #ff9900; border-radius: 4px;" if self.is_current_week else "background-color: #1c1c1c; border: 1px solid #2d2d2d; border-radius: 4px;"
        self.setStyleSheet(self.default_style)
        self.setAcceptDrops(True)

        if wrap_cols:
            mw, mh = min_size if min_size else (220, 280)
            self.setMinimumSize(mw, mh)
            self.main_layout = QGridLayout(self)
            self.main_layout.setContentsMargins(6, 6, 6, 6)
            self.main_layout.setSpacing(8)
            self.main_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        else:
            self.setMinimumSize(140, 95)
            self.main_layout = QHBoxLayout(self)
            self.main_layout.setContentsMargins(4, 4, 4, 4)
            self.main_layout.setSpacing(6)
            self.main_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    def add_icon(self, index, image_path, item_state=0, difficulty_text=None, party_size=1, is_inherited=False, boss_key=None, is_converted=False):
        if image_path and os.path.exists(image_path):
            l_wrapper = lambda idx=index: self.left_click_cb(self.char_id, self.week_key, idx)
            r_wrapper = lambda idx=index: self.right_click_cb(self.char_id, self.week_key, idx)
            p_wrapper = (lambda idx=index: self.party_click_cb(self.char_id, self.week_key,
                                                               idx)) if self.party_click_cb else None

            icon_widget = ClickableCellIcon(index, image_path, item_state, difficulty_text, party_size, is_inherited,
                                            l_wrapper, r_wrapper, p_wrapper, boss_key=boss_key, is_converted=is_converted)
            if self.wrap_cols:
                row = self._icon_count // self.wrap_cols
                col = self._icon_count % self.wrap_cols
                self.main_layout.addWidget(icon_widget, row, col)
                self._icon_count += 1
            else:
                self.main_layout.addWidget(icon_widget)
            return icon_widget

    def add_custom_widget(self, widget):
        if self.wrap_cols:
            row = self._icon_count // self.wrap_cols
            col = self._icon_count % self.wrap_cols
            self.main_layout.addWidget(widget, row, col)
            self._icon_count += 1
        else:
            self.main_layout.addWidget(widget)

    def dragEnterEvent(self, event):
        if event.mimeData().hasText():
            event.acceptProposedAction()
            self.setStyleSheet("background-color: #2a2a2a; border: 2px solid #e67e22; border-radius: 4px;")

    def dragLeaveEvent(self, event):
        self.setStyleSheet(self.default_style)

    def dropEvent(self, event):
        data = event.mimeData().text()
        if "|" in data:
            image_path, _ = data.split("|")
            self.drop_cb(self.char_id, self.week_key, image_path)
            event.acceptProposedAction()
        self.setStyleSheet(self.default_style)


class BossHoverPreview(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("background-color: #1e1e1e; border: 1px solid #e67e22; border-radius: 6px;")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 8, 10, 10)
        outer.setSpacing(5)

        self._title = QLabel("")
        self._title.setStyleSheet("color: #e67e22; font-size: 13px; font-weight: bold; background: transparent; border: none;")
        outer.addWidget(self._title)

        self._sub = QLabel("")
        self._sub.setStyleSheet("color: #888888; font-size: 10px; background: transparent; border: none;")
        outer.addWidget(self._sub)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #333333; background-color: #333333; border: none;")
        sep.setFixedHeight(1)
        outer.addWidget(sep)

        self._grid_container = QWidget()
        self._grid_container.setStyleSheet("background: transparent; border: none;")
        self._grid = QGridLayout(self._grid_container)
        self._grid.setSpacing(8)
        outer.addWidget(self._grid_container)

    def populate(self, char_name, boss_entries, week_label, crystal_count=0, weekly_meso=0):
        self._title.setText(char_name)
        self._sub.setText(f"This Week  •  {week_label}")

        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        diff_colors = {
            "Extreme": "#bf55ec", "Chaos": "#ff9900",
            "Hard": "#ff3333", "Easy": "#2ecc71", "Normal": "#a0a0a0",
        }

        if not boss_entries:
            lbl = QLabel("No bosses set for this week")
            lbl.setStyleSheet("color: #666666; font-size: 10px; background: transparent; border: none;")
            self._grid.addWidget(lbl, 0, 0)
        else:
            cols = 3
            for idx, (img_path, difficulty, party_size, is_inherited) in enumerate(boss_entries):
                r, c = divmod(idx, cols)
                cell = QWidget()
                cell.setStyleSheet("background: transparent; border: none;")
                cl = QVBoxLayout(cell)
                cl.setContentsMargins(2, 2, 2, 2)
                cl.setSpacing(2)
                cl.setAlignment(Qt.AlignmentFlag.AlignCenter)

                img_lbl = QLabel()
                img_lbl.setFixedSize(42, 42)
                pix = _scaled_pixmap(img_path, 42)
                if is_inherited:
                    faded = QPixmap(pix.size())
                    faded.fill(Qt.GlobalColor.transparent)
                    p = QPainter(faded)
                    p.setOpacity(0.55)
                    p.drawPixmap(0, 0, pix)
                    p.end()
                    img_lbl.setPixmap(faded)
                    img_lbl.setToolTip("Inherited from previous week")
                else:
                    img_lbl.setPixmap(pix)
                img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                img_lbl.setStyleSheet("background: transparent; border: none;")
                cl.addWidget(img_lbl)

                color = diff_colors.get(difficulty, "#a0a0a0")
                diff_lbl = QLabel(difficulty)
                diff_lbl.setStyleSheet(f"color: {color}; font-size: 9px; font-weight: bold; background: transparent; border: none;")
                diff_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cl.addWidget(diff_lbl)

                if party_size > 1:
                    p_lbl = QLabel(f"({party_size}p)")
                    p_lbl.setStyleSheet("color: #777777; font-size: 8px; background: transparent; border: none;")
                    p_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    cl.addWidget(p_lbl)

                self._grid.addWidget(cell, r, c)

        # Separator + crystal/meso footer
        num_rows = (max(len(boss_entries), 1) + 2) // 3
        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet("color: #333333; background-color: #333333; border: none;")
        sep2.setFixedHeight(1)
        self._grid.addWidget(sep2, num_rows, 0, 1, 3)

        crystal_color = "#2ecc71" if crystal_count <= 14 else "#ff3333"
        crystal_lbl = QLabel(f"Crystals: {crystal_count}/14")
        crystal_lbl.setStyleSheet(f"color: {crystal_color}; font-size: 10px; font-weight: bold; background: transparent; border: none;")
        crystal_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._grid.addWidget(crystal_lbl, num_rows + 1, 0, 1, 2)

        meso_lbl = QLabel(f"Meso: {_fmt_meso_short(weekly_meso)}")
        meso_lbl.setStyleSheet("color: #f0c040; font-size: 10px; font-weight: bold; background: transparent; border: none;")
        meso_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._grid.addWidget(meso_lbl, num_rows + 1, 2)

        self.adjustSize()


class CharacterProfileCard(QFrame):
    def __init__(self, char_data, click_callback, delete_callback, rename_callback,
                 move_up_callback=None, move_down_callback=None, hover_callback=None,
                 toggle_meso_cb=None, reorder_cb=None, is_completed=False, complete_cb=None,
                 task_summary=None, blackmage_done=False, blackmage_difficulty=None,
                 blackmage_click_cb=None, blackmage_edit_cb=None, drop_rate=None, drop_rate_cb=None,
                 seren_state=None, seren_done=False, seren_click_cb=None,
                 seren_auto=False, seren_auto_cb=None):
        super().__init__()
        self.char_id = char_data["id"]
        self.click_callback = click_callback
        self.hover_callback = hover_callback
        self.toggle_meso_cb = toggle_meso_cb
        self.reorder_cb = reorder_cb
        self._drag_start_pos = None

        is_retired = char_data.get("retired", False)
        is_excluded = char_data.get("meso_excluded", False) or is_retired
        self._is_excluded = is_excluded

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(self._normal_style())
        self.setFixedWidth(160)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Left-click / drag: open or reorder\n" + (
            "Right-click: bring back to the Weekly Tracker" if is_retired else
            "Right-click: retire (move to the Retired tab — past runs still count)" if is_excluded else
            "Right-click: move to CW (meso excluded from statistics)"))
        self.setAcceptDrops(True)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        name_lbl = QLabel(char_data["name"])
        name_color = "#666666" if is_excluded else "#ffffff"
        name_lbl.setStyleSheet(
            f"font-weight: bold; color: {name_color}; font-size: 15px; background: transparent; border:none;")
        name_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_lbl.setToolTip(char_data["name"])
        name_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(name_lbl)
        if char_data.get("job"):
            job_lbl = QLabel(char_data["job"])
            job_lbl.setStyleSheet("color: #e67e22; font-size: 11px; background: transparent; border: none;")
            job_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            job_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            layout.addWidget(job_lbl)

        # Boss checkmarks (Black Mage, Seren) get their own row so they never squeeze the name.
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name_row.setContentsMargins(0, 0, 0, 0)
        name_row.addStretch()

        if blackmage_click_cb is not None:
            if os.path.exists(_BM_PATH):
                bm_toggle = BlackMageToggle(_BM_PATH, blackmage_done, blackmage_difficulty,
                                            click_cb=blackmage_click_cb,
                                            right_click_cb=blackmage_edit_cb or (lambda: None))
                name_row.addWidget(bm_toggle)

        if seren_state is not None and seren_click_cb is not None and os.path.exists(_SEREN_PATH):
            diff, party = seren_state.get("difficulty", "?"), seren_state.get("party_size", 1)
            who = "solo" if party == 1 else f"{party} people"
            if seren_auto:
                rule = ("\nSkip ON: 'Complete All' / 'Mark Done' check this off even in a party."
                        "\nRight-click: undo skip")
            elif party > SEREN_AUTO_COMPLETE_MAX_PARTY:
                rule = ("\nParty run: 'Complete All' / 'Mark Done' leave this for you to click."
                        "\nRight-click: skip this step for this character")
            else:
                rule = "\n'Complete All' / 'Mark Done' also check this off.\nRight-click: skip this step for this character"
            name_row.addWidget(BlackMageToggle(
                _SEREN_PATH, seren_done, diff, click_cb=seren_click_cb,
                right_click_cb=seren_auto_cb or (lambda: None),
                done_tip=f"Seren ({diff}, {who}) — Weekly\nDone this week. Left-click: Uncheck{rule}",
                todo_tip=f"Seren ({diff}, {who}) — Weekly\nLeft-click: mark done this week{rule}",
                todo_style="border: 1px dashed #3498db; border-radius: 4px;" if seren_auto else None))

        name_row.addStretch()
        layout.addLayout(name_row)

        if task_summary:
            task_lbl = QLabel(task_summary)
            task_lbl.setStyleSheet("color: #888888; font-size: 10px; background: transparent; border: none;")
            task_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            layout.addWidget(task_lbl)

        if is_excluded:
            excl_lbl = QLabel("retired" if is_retired else "CW · meso excluded")
            excl_lbl.setStyleSheet("color: #444444; font-size: 10px; background: transparent; border:none;")
            excl_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            layout.addWidget(excl_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(4)

        btn_rename = QPushButton("Edit")
        btn_rename.setToolTip("Change the name or class")
        btn_rename.setStyleSheet(
            "QPushButton { background-color: #1a3a5a; color: #66aaff; border-radius: 3px; padding: 2px 6px; font-size: 11px; border: none; }"
            "QPushButton:hover { background-color: #1f5080; color: white; }")
        btn_rename.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rename.clicked.connect(lambda: rename_callback(self.char_id, char_data["name"]))
        btn_row.addWidget(btn_rename)

        btn_delete = QPushButton("Delete")
        btn_delete.setStyleSheet(
            "QPushButton { background-color: #5a1a1a; color: #ff6666; border-radius: 3px; padding: 2px 6px; font-size: 11px; border: none; }"
            "QPushButton:hover { background-color: #7b2222; color: white; }")
        btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_delete.clicked.connect(lambda: delete_callback(self.char_id, char_data["name"]))
        btn_row.addWidget(btn_delete)

        layout.addLayout(btn_row)

        order_row = QHBoxLayout()
        order_row.setSpacing(4)

        btn_up = QPushButton("▲")
        btn_up.setStyleSheet(
            "QPushButton { background-color: #2a2a4a; color: #8888ff; border-radius: 3px; padding: 2px 8px; font-size: 11px; border: none; }"
            "QPushButton:hover { background-color: #3a3a6a; color: white; }")
        btn_up.setCursor(Qt.CursorShape.PointingHandCursor)
        if move_up_callback:
            btn_up.clicked.connect(lambda: move_up_callback(self.char_id))
        order_row.addWidget(btn_up)

        btn_down = QPushButton("▼")
        btn_down.setStyleSheet(
            "QPushButton { background-color: #2a2a4a; color: #8888ff; border-radius: 3px; padding: 2px 8px; font-size: 11px; border: none; }"
            "QPushButton:hover { background-color: #3a3a6a; color: white; }")
        btn_down.setCursor(Qt.CursorShape.PointingHandCursor)
        if move_down_callback:
            btn_down.clicked.connect(lambda: move_down_callback(self.char_id))
        order_row.addWidget(btn_down)

        btn_dr = QPushButton(f"DR {drop_rate}%" if drop_rate is not None else "DR —")
        btn_dr.setToolTip("Item drop rate % — used by Statistics → Drop Rate Brackets")
        btn_dr.setStyleSheet(
            "QPushButton { background-color: #2a3a2a; color: #88cc88; border-radius: 3px; padding: 2px 6px; font-size: 11px; border: none; }"
            "QPushButton:hover { background-color: #3a4a3a; color: white; }")
        btn_dr.setCursor(Qt.CursorShape.PointingHandCursor)
        if drop_rate_cb:
            btn_dr.clicked.connect(lambda: drop_rate_cb(self.char_id))
        order_row.addWidget(btn_dr)

        layout.addLayout(order_row)

        if (seren_state is not None and seren_auto_cb is not None
                and (seren_auto or seren_state.get("party_size", 1) > SEREN_AUTO_COMPLETE_MAX_PARTY)):
            btn_seren_skip = QPushButton("Undo Seren skip" if seren_auto else "Skip Seren click")
            btn_seren_skip.setToolTip(
                "Seren skip is ON: 'Complete All' / 'Mark Done' tick this party Seren automatically.\nClick to undo."
                if seren_auto else
                "Seren is a party run, so 'Complete All' / 'Mark Done' leave it for you to click.\n"
                "Click to skip that step: tick it automatically for this character from now on.")
            btn_seren_skip.setStyleSheet(
                ("QPushButton { background-color: #1a2a3a; color: #3498db; border: 1px solid #3498db;"
                 if seren_auto else
                 "QPushButton { background-color: #2a2a2a; color: #888888; border: 1px solid #3a3a3a;")
                + " border-radius: 3px; padding: 2px 6px; font-size: 10px; }"
                  "QPushButton:hover { background-color: #253545; color: white; }")
            btn_seren_skip.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_seren_skip.clicked.connect(lambda: seren_auto_cb())
            layout.addWidget(btn_seren_skip)

        done_row = QHBoxLayout()
        done_row.setSpacing(4)
        btn_done = QPushButton("✓ Done" if is_completed else "Mark Done")
        if is_completed:
            btn_done.setStyleSheet(
                "QPushButton { background-color: #1a5c1a; color: #2ecc71; border-radius: 3px; padding: 3px 6px;"
                " font-size: 11px; font-weight: bold; border: 1px solid #2ecc71; }"
                "QPushButton:hover { background-color: #1e7a1e; color: white; }")
        else:
            btn_done.setStyleSheet(
                "QPushButton { background-color: #2a2a2a; color: #666666; border-radius: 3px; padding: 3px 6px;"
                " font-size: 11px; border: 1px solid #3a3a3a; }"
                "QPushButton:hover { background-color: #333333; color: #aaaaaa; }")
        btn_done.setCursor(Qt.CursorShape.PointingHandCursor)
        if complete_cb:
            btn_done.clicked.connect(lambda: complete_cb(self.char_id))
        done_row.addWidget(btn_done)
        layout.addLayout(done_row)

    def _normal_style(self):
        if self._is_excluded:
            return ("QFrame { background-color: #111111; padding: 6px; border-radius: 4px; border: 1px solid #1e1e1e; }"
                    " QFrame:hover { background-color: #1a1a1a; border: 1px solid #666666; }")
        return ("QFrame { background-color: #1a1a1a; padding: 6px; border-radius: 4px; border: 1px solid #252525; }"
                " QFrame:hover { background-color: #252525; border: 1px solid #e67e22; }")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_pos = event.pos()
        elif event.button() == Qt.MouseButton.RightButton:
            if self.toggle_meso_cb:
                self.toggle_meso_cb(self.char_id)

    def mouseMoveEvent(self, event):
        if not (event.buttons() & Qt.MouseButton.LeftButton) or self._drag_start_pos is None:
            return
        if (event.pos() - self._drag_start_pos).manhattanLength() < QApplication.startDragDistance():
            return
        self._drag_start_pos = None
        drag = QDrag(self)
        mime = QMimeData()
        mime.setText(f"char_drag:{self.char_id}")
        drag.setMimeData(mime)
        pix = self.grab()
        drag.setPixmap(pix)
        drag.setHotSpot(event.pos())
        drag.exec(Qt.DropAction.MoveAction)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._drag_start_pos is not None:
            self._drag_start_pos = None
            self.click_callback(self.char_id)

    def dragEnterEvent(self, event):
        if event.mimeData().hasText() and event.mimeData().text().startswith("char_drag:"):
            dragged_id = int(event.mimeData().text().split(":")[1])
            if dragged_id != self.char_id:
                event.acceptProposedAction()
                self.setStyleSheet(
                    "QFrame { background-color: #1a2a3a; padding: 6px; border-radius: 4px; border: 2px solid #2980b9; }")

    def dragLeaveEvent(self, event):
        self.setStyleSheet(self._normal_style())

    def dropEvent(self, event):
        self.setStyleSheet(self._normal_style())
        if event.mimeData().hasText() and event.mimeData().text().startswith("char_drag:"):
            dragged_id = int(event.mimeData().text().split(":")[1])
            if dragged_id != self.char_id and self.reorder_cb:
                self.reorder_cb(dragged_id, self.char_id)
            event.acceptProposedAction()

    def enterEvent(self, event):
        if self.hover_callback:
            self.hover_callback(self.char_id, True, self)
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self.hover_callback:
            self.hover_callback(self.char_id, False, None)
        super().leaveEvent(event)


class MesoBarChart(QWidget):
    """Bar chart. Optional `fmt` formats value labels; optional `ref_line` draws a dashed
    reference line at that value and colors bars green above it / red below it."""
    def __init__(self, parent=None, fmt=None, ref_line=None):
        super().__init__(parent)
        self._data = []
        self._ref = ref_line
        if fmt is not None:
            self._fmt = fmt
        self.setMinimumHeight(120)

    def set_data(self, data):
        self._data = data
        self.update()

    def set_ref_line(self, value):
        self._ref = value
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#1a1a1a"))

        if not self._data or all(v == 0 for _, v in self._data):
            painter.setPen(QColor("#555555"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No data")
            painter.end()
            return

        W, H = self.width(), self.height()
        ml, mr, mt, mb = 8, 8, 22, 28
        cw = W - ml - mr
        ch = H - mt - mb
        n = len(self._data)
        max_val = max([v for _, v in self._data] + ([self._ref * 1.1] if self._ref else [])) or 1

        slot_w = cw / n
        bar_w = slot_w * 0.55
        f_val = QFont("Segoe UI", 7)
        f_val.setBold(True)
        f_lbl = QFont("Segoe UI", 8)

        for i, (label, val) in enumerate(self._data):
            x = ml + i * slot_w + (slot_w - bar_w) / 2
            bh = (val / max_val) * ch
            y = mt + ch - bh

            if self._ref is None:
                top, bottom = "#f0c040", "#c0782a"
            else:
                top, bottom = ("#2ecc71", "#1e8449") if val >= self._ref else ("#ff6666", "#a02828")
            grad = QLinearGradient(x, y, x, y + bh)
            grad.setColorAt(0, QColor(top))
            grad.setColorAt(1, QColor(bottom))
            painter.setBrush(grad)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(int(x), int(y), int(bar_w), int(bh) + 1, 3, 3)

            painter.setFont(f_val)
            painter.setPen(QColor(top))
            painter.drawText(int(x - 4), int(y) - 16, int(bar_w + 8), 16,
                             Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, self._fmt(val))

            painter.setFont(f_lbl)
            painter.setPen(QColor("#b3b3b3"))
            painter.drawText(int(x - 4), mt + ch + 4, int(bar_w + 8), mb - 4,
                             Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, label)

        if self._ref is not None:
            ry = int(mt + ch - (self._ref / max_val) * ch)
            pen = QPen(QColor("#888888"))
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawLine(ml, ry, W - mr, ry)
            painter.setFont(f_lbl)
            painter.drawText(ml + 2, ry - 3, f"average ({self._fmt(self._ref)})")

        painter.end()

    @staticmethod
    def _fmt(n):
        if n >= 1_000_000_000:
            return f"{n / 1_000_000_000:.1f}B"
        if n >= 1_000_000:
            return f"{n / 1_000_000:.0f}M"
        return f"{n:,}"


class _NumItem(QTableWidgetItem):
    """QTableWidgetItem that sorts numerically instead of lexicographically."""
    def __init__(self, num_val, display=""):
        super().__init__(display if display else str(num_val))
        self._num = num_val

    def __lt__(self, other):
        if isinstance(other, _NumItem):
            return self._num < other._num
        return super().__lt__(other)


# --- Item Scanner: Windows built-in OCR (Windows.Media.Ocr via PowerShell/WinRT), no extra install needed ---
_OCR_POWERSHELL_SCRIPT = r'''
param([string]$ImagePath)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime] | Out-Null
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { Write-Output "__OCR_ENGINE_UNAVAILABLE__"; exit }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
foreach ($line in $result.Lines) { Write-Output $line.Text }
'''

# --- Global hotkey (F9) so capture can fire while hovering an item, without moving the mouse ---
_WM_HOTKEY = 0x0312
_WM_QUIT = 0x0012
_MOD_NOREPEAT = 0x4000
_VK_F9 = 0x78
_SCAN_HOTKEY_ID = 1


class _GlobalHotkeyListener(QThread):
    """Registers a system-wide hotkey (default F9) and emits `triggered` on every press.

    Runs its own Win32 message loop on this thread (RegisterHotKey requires a message
    pump on the registering thread) and posts WM_QUIT to itself in stop() to exit cleanly.
    """
    triggered = pyqtSignal()

    def __init__(self, modifiers=_MOD_NOREPEAT, vk=_VK_F9):
        super().__init__()
        self._modifiers = modifiers
        self._vk = vk
        self._thread_id = None
        self._registered = False

    def run(self):
        user32 = ctypes.windll.user32
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        self._registered = bool(user32.RegisterHotKey(None, _SCAN_HOTKEY_ID, self._modifiers, self._vk))
        if not self._registered:
            return
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                if msg.message == _WM_HOTKEY and msg.wParam == _SCAN_HOTKEY_ID:
                    self.triggered.emit()
        finally:
            user32.UnregisterHotKey(None, _SCAN_HOTKEY_ID)

    def stop(self):
        if self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0)
        self.wait(1000)


def _get_cursor_pos():
    pt = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def _pixmap_to_rgb_array(pixmap: QPixmap) -> np.ndarray:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    png_bytes = bytes(buffer.data())
    buffer.close()
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    return np.array(img)


def _find_robust_seed(brightness: np.ndarray, cx: int, cy: int, dark_thr: int = 110,
                       patch: int = 5, patch_min_mean: float = 0.7, max_radius: int = 60):
    """Spiral outward from (cx, cy) for a pixel that's dark AND sits in a locally-dark
    neighborhood — avoids latching onto a stray noisy/anti-aliased pixel right at an icon edge."""
    h, w = brightness.shape
    r_ = patch // 2

    def patch_ok(x, y):
        y0, y1 = max(0, y - r_), min(h, y + r_ + 1)
        x0, x1 = max(0, x - r_), min(w, x + r_ + 1)
        local = brightness[y0:y1, x0:x1]
        return (local <= dark_thr).mean() >= patch_min_mean

    if 0 <= cy < h and 0 <= cx < w and brightness[cy, cx] <= dark_thr and patch_ok(cx, cy):
        return cx, cy
    for r in range(1, max_radius):
        candidates = [(cx + dx, cy + dy) for dx in range(-r, r + 1) for dy in (-r, r)]
        candidates += [(cx + dx, cy + dy) for dy in range(-r + 1, r) for dx in (-r, r)]
        for x, y in candidates:
            if 0 <= y < h and 0 <= x < w and brightness[y, x] <= dark_thr and patch_ok(x, y):
                return x, y
    return None


def _grow_dark_rect(brightness: np.ndarray, seed_x: int, seed_y: int, mean_thr: int = 115, max_iter: int = 3000):
    """Grow a rectangle from a seed pixel while each new edge's MEAN brightness stays below
    mean_thr — robust to per-pixel JPEG/compression noise, unlike a hard per-pixel threshold."""
    h, w = brightness.shape
    left = right = seed_x
    top = bottom = seed_y
    changed = True
    it = 0
    while changed and it < max_iter:
        changed = False
        it += 1
        if left > 0:
            col = brightness[top:bottom + 1, left - 1]
            if col.size and col.mean() <= mean_thr:
                left -= 1
                changed = True
        if right < w - 1:
            col = brightness[top:bottom + 1, right + 1]
            if col.size and col.mean() <= mean_thr:
                right += 1
                changed = True
        if top > 0:
            row = brightness[top - 1, left:right + 1]
            if row.size and row.mean() <= mean_thr:
                top -= 1
                changed = True
        if bottom < h - 1:
            row = brightness[bottom + 1, left:right + 1]
            if row.size and row.mean() <= mean_thr:
                bottom += 1
                changed = True
    return left, top, right, bottom


def _detect_tooltip_region(full_pixmap: QPixmap, cursor_x: int, cursor_y: int):
    """Best-effort auto-crop of a game tooltip near the cursor. Returns a QRect in full-screen
    coordinates, or None if nothing confident was found (caller should fall back to manual select).

    Heuristic, not exact — tuned and validated against a sample tooltip, but can still return a
    wrong-but-"confident" crop on unusual layouts (e.g. a lighter seam splitting the tooltip in
    two blocks growth). Always show the thumbnail so the user can catch a bad auto-crop."""
    win_half_w, win_half_h = 480, 480
    x0 = max(0, cursor_x - win_half_w)
    y0 = max(0, cursor_y - win_half_h)
    x1 = min(full_pixmap.width(), cursor_x + win_half_w)
    y1 = min(full_pixmap.height(), cursor_y + win_half_h)
    if x1 - x0 < 20 or y1 - y0 < 20:
        return None

    crop = full_pixmap.copy(QRect(x0, y0, x1 - x0, y1 - y0))
    arr = _pixmap_to_rgb_array(crop)
    brightness = arr.max(axis=2).astype(np.int16)
    local_cx, local_cy = cursor_x - x0, cursor_y - y0

    seed = _find_robust_seed(brightness, local_cx, local_cy)
    if seed is None:
        return None
    seed_x, seed_y = seed
    left, top, right, bottom = _grow_dark_rect(brightness, seed_x, seed_y)
    width, height = right - left + 1, bottom - top + 1
    crop_w, crop_h = arr.shape[1], arr.shape[0]

    if width < 100 or height < 100:
        return None
    if width > 0.9 * crop_w or height > 0.9 * crop_h:
        return None

    pad = 3
    final_left = max(0, x0 + left - pad)
    final_top = max(0, y0 + top - pad)
    final_right = min(full_pixmap.width(), x0 + right + pad)
    final_bottom = min(full_pixmap.height(), y0 + bottom + pad)
    return QRect(final_left, final_top, final_right - final_left, final_bottom - final_top)


def _count_star_icons(pixmap: QPixmap, band_frac: float = 0.10, min_area: int = 8):
    """Count filled (gold) star icons in the top band of a MapleStory item tooltip — Star Force
    level is shown as a grid of star icons there (gold = filled, dark outline = empty), not as a
    printed number, so this can't be read by OCR at all. Validated against two real tooltips
    (both counted correctly) via gold-color blob counting rather than text recognition.

    Returns None if no confident gold blobs of consistent size are found."""
    arr = _pixmap_to_rgb_array(pixmap)
    h, w = arr.shape[:2]
    band_h = max(1, int(h * band_frac))
    band = arr[:band_h, :, :].astype(np.int16)
    r, g, b = band[:, :, 0], band[:, :, 1], band[:, :, 2]
    mask = (r > 140) & (g > 110) & (b < r - 50) & (b < g - 30)
    if not mask.any():
        return None

    visited = np.zeros_like(mask, dtype=bool)
    bh, bw = mask.shape
    count = 0
    for y in range(bh):
        for x in range(bw):
            if mask[y, x] and not visited[y, x]:
                stack = [(y, x)]
                visited[y, x] = True
                area = 0
                while stack:
                    cy, cx = stack.pop()
                    area += 1
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            ny, nx = cy + dy, cx + dx
                            if 0 <= ny < bh and 0 <= nx < bw and mask[ny, nx] and not visited[ny, nx]:
                                visited[ny, nx] = True
                                stack.append((ny, nx))
                if area >= min_area:
                    count += 1
    return count if count > 0 else None


class _ScanBox(QWidget):
    """Coloured square drawn just outside the area a scan looks at, with a label above it (click-through):
    blue while searching, orange on the window being read, red where nothing was found."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._color, self._text = "#e67e22", ""
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

    def place(self, screen, rect, color="#e67e22", text=""):
        """rect is in `screen`'s screenshot pixels; the border sits outside it so it's never in the capture."""
        g, d = screen.geometry(), screen.devicePixelRatio() or 1.0
        self._color, self._text = color, text
        want = QRect(int(g.x() + rect.x() / d) - 5, int(g.y() + rect.y() / d) - 27,
                     int(rect.width() / d) + 10, int(rect.height() / d) + 32)
        self.setGeometry(want.intersected(QRect(g.x(), g.y(), g.width(), g.height())))
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        pen = QPen(QColor(self._color))
        pen.setWidth(3)
        p.setPen(pen)
        box = self.rect().adjusted(1, 23, -2, -2) if self.height() > 40 else self.rect().adjusted(1, 1, -2, -2)
        p.drawRect(box)
        if self._text:
            f = p.font()
            f.setBold(True)
            f.setPointSize(10)
            p.setFont(f)
            w = p.fontMetrics().horizontalAdvance(self._text) + 16
            p.fillRect(QRect(box.x(), box.y() - 22, w, 22), QColor(self._color))
            p.setPen(QColor("#ffffff"))
            p.drawText(QRect(box.x(), box.y() - 22, w, 22), Qt.AlignmentFlag.AlignCenter, self._text)


class _RegionCaptureOverlay(QWidget):
    """Full-screen frozen-screenshot overlay for drag-selecting a capture region."""

    def __init__(self, screenshot: QPixmap, on_selected, on_cancel, geometry=None):
        super().__init__()
        self._pixmap = screenshot
        self._dpr = screenshot.devicePixelRatio() or 1.0
        self._on_selected = on_selected
        self._on_cancel = on_cancel
        self._origin = None
        self._current_rect = QRect()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setGeometry(geometry or QRect(0, 0, int(screenshot.width() / self._dpr), int(screenshot.height() / self._dpr)))

    def _px(self, r):
        """Widget (logical) rect -> screenshot pixel rect."""
        d = self._dpr
        return QRect(int(r.x() * d), int(r.y() * d), int(r.width() * d), int(r.height() * d))
        self.setCursor(Qt.CursorShape.CrossCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._pixmap)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 110))
        if not self._current_rect.isNull():
            painter.drawPixmap(self._current_rect, self._pixmap, self._px(self._current_rect))
            painter.setPen(QColor("#e67e22"))
            painter.drawRect(self._current_rect.adjusted(0, 0, -1, -1))

    def mousePressEvent(self, e):
        self._origin = e.position().toPoint()
        self._current_rect = QRect(self._origin, QSize())
        self.update()

    def mouseMoveEvent(self, e):
        if self._origin is not None:
            self._current_rect = QRect(self._origin, e.position().toPoint()).normalized()
            self.update()

    def mouseReleaseEvent(self, e):
        if self._origin is None:
            return
        rect = self._current_rect
        self._finished = True  # the selection (or the cancel below) handles getting BossTracker back
        self.close()
        if rect.width() > 5 and rect.height() > 5:
            self.selected_rect = self._px(rect)
            self._on_selected(self._pixmap.copy(self.selected_rect))
        else:
            self._on_cancel()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close()

    def closeEvent(self, e):
        super().closeEvent(e)
        if not getattr(self, "_finished", False):
            self._finished = True
            self._on_cancel()


class BossTrackerApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MapleStory Weekly Boss Drop Tracker")
        self.setGeometry(50, 50, 1400, 850)
        self.setStyleSheet("background-color: #121212; color: #e0e0e0; font-family: Segoe UI, Arial, sans-serif;")
        self.setWindowIcon(QIcon(os.path.join(ITEMS_ASSETS_DIR, "Genesis Badge.png")))

        self.characters = []
        self.char_id_counter = 0
        self.saved_item_drops = {}
        self.saved_boss_clears = {}
        self.boss_presets = []
        self.custom_items = []
        self.items_shelf_layout = None
        self.selected_char_id = None
        self._resolve_cache = {}
        self._stats_dirty = True
        self.char_completed_weeks = set()
        self.seren_completed_weeks = set()
        self.char_tasks = {}
        self.global_tasks = []
        self.char_item_results = {}
        self.char_pitched_tracker = {}
        self.pitched_tracked_chars = []
        self._pitched_expanded = set()
        self._pitched_log_expanded = set()
        self.char_exclusion_history = {}
        self.char_flame_setups = {}
        self.flame_scan_area = None  # where the Bonus Stat window is: {"rel": bool, "x", "y", "w", "h"} (physical px)
        self.char_drop_rate_history = {}
        self._all_tasks_update_in_progress = False
        self._task_drag_state = None
        self.tasks_sort_mode = "manual"
        self.item_results_sort_mode = "manual"

        today = datetime.now().date()
        offset = (today.weekday() - 3) % 7
        self.actual_current_thursday = today - timedelta(days=offset)
        self.actual_current_week_key = self.actual_current_thursday.strftime("%Y-%m-%d")

        self.base_thursday = self.actual_current_thursday
        self.view_week_offset = 0

        self.view_stack = QStackedWidget()
        self._boss_hover_preview = BossHoverPreview()
        self._pending_hover = None
        self._hover_timer = QTimer()
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(250)
        self._hover_timer.timeout.connect(self._fire_hover_preview)

        self.setup_global_tab_bar()
        self.build_overview_page()
        self.build_boss_schedule_page()
        self.build_statistics_dashboard_page()
        self.build_version_history_page()
        self.build_all_tasks_page()
        self.build_item_results_page()
        self.build_pitched_items_page()
        self.build_boss_info_page()  # stack index 7 — must stay right before the scanner (8)
        if ENABLE_ITEM_SCANNER:
            self.build_item_scanner_page()
        self.build_flame_calc_page()  # appended last; its stack index is stored in self._flame_idx

        self.view_stack.setCurrentIndex(0)
        self.load_data()
        self._font_size_display.setText(str(LABEL_FONT_SIZE))
        if getattr(self, '_loaded_last_seen_week', '') != self.actual_current_week_key:
            self._auto_populate_new_week()
        self.update_overview_calendar()

        if _install_mode() != "source":
            self._update_thread = _UpdateCheckThread(self)
            self._update_thread.found.connect(self.check_for_updates)
            self._update_thread.start()

        if ENABLE_ITEM_SCANNER:
            self._scan_hotkey_listener = _GlobalHotkeyListener()
            self._scan_hotkey_listener.triggered.connect(self._start_item_scan)
            self._scan_hotkey_listener.start()

    def closeEvent(self, event):
        listener = getattr(self, '_scan_hotkey_listener', None)
        if listener is not None:
            listener.stop()
        super().closeEvent(event)

    def check_for_updates(self, rel=None):
        """Button: fetch and compare. Launch check: called with an already-fetched newer release."""
        title = "Check for updates"
        if not isinstance(rel, dict):
            try:
                rel = _fetch_latest_release()
            except Exception as e:
                QMessageBox.warning(self, title, f"Couldn't reach GitHub:\n{e}")
                return
        latest = rel.get("tag_name", "")
        if _version_tuple(latest) <= _version_tuple(APP_VERSION):
            QMessageBox.information(self, title, f"You're on the newest version ({APP_VERSION}).")
            return
        notes = (rel.get("body") or "").strip()[:1500]
        if QMessageBox.question(
                self, title,
                f"{latest} is out (you have {APP_VERSION}).\n\n{notes}\n\n"
                "Download and install it now? BossTracker will close and reopen.\n"
                "Your saved data is kept.") != QMessageBox.StandardButton.Yes:
            return

        mode = _install_mode()
        if mode == "source":
            QMessageBox.information(self, title, "You're running from source. Use git pull to update.")
            return
        if not os.access(_BASE_DIR, os.W_OK):
            QMessageBox.warning(self, title, f"Can't write to {_BASE_DIR}.\nDownload the update from GitHub manually.")
            return
        urls = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
        exe_path = sys.executable
        work = tempfile.mkdtemp(prefix="BossTrackerUpdate_")
        # exe users who keep image folders next to the exe also get those refreshed from the zip
        asset_dirs = [d for d in _ASSET_DIRS if os.path.isdir(os.path.join(_BASE_DIR, d))]
        need_zip = mode == "folder" or bool(asset_dirs)
        try:
            new_exe = None
            if mode == "exe":
                new_exe = os.path.join(work, "BossTracker.exe")
                if not self._download_file(urls["BossTracker.exe"], new_exe, f"Downloading {latest}…"):
                    return
            src_root, dirs = None, ()
            if need_zip:
                zpath = os.path.join(work, "BossTracker.zip")
                if not self._download_file(urls["BossTracker.zip"], zpath, f"Downloading {latest} files…"):
                    return
                ex = os.path.join(work, "x")
                with zipfile.ZipFile(zpath) as z:
                    if mode == "folder":
                        z.extractall(ex)
                    else:
                        z.extractall(ex, [n for n in z.namelist()
                                          if n.split("/")[1:2] and n.split("/")[1] in asset_dirs])
                src_root = os.path.join(ex, "BossTracker")
                dirs = (".",) if mode == "folder" else asset_dirs
            bat = os.path.join(work, "update.bat")
            with open(bat, "w", encoding="utf-8") as f:
                f.write(_updater_script(work, _BASE_DIR, exe_path, new_exe, src_root, dirs))
        except Exception as e:
            QMessageBox.warning(self, title, f"Update failed:\n{e}")
            return

        # Drop PyInstaller's runtime vars so the relaunched exe starts clean.
        env = {k: v for k, v in os.environ.items() if not k.startswith(("_MEI", "_PYI"))}
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        subprocess.Popen(["cmd", "/c", bat], env=env, close_fds=True,
                         creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
        self.save_data()
        QApplication.quit()

    def _download_file(self, url, dest, label):
        dlg = QProgressDialog(label, "Cancel", 0, 100, self)
        dlg.setWindowTitle("Updating BossTracker")
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.show()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "BossTracker"})
            with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:
                total, got = int(r.headers.get("Content-Length") or 0), 0
                while chunk := r.read(256 * 1024):
                    f.write(chunk)
                    got += len(chunk)
                    if total:
                        dlg.setValue(int(got * 100 / total))
                    QApplication.processEvents()
                    if dlg.wasCanceled():
                        return False
        finally:
            dlg.close()
        return True

    def _active_bosses(self, cid, wkey, include_monthly=False):
        """[(path, key, display_name, state, inherited)] for every boss live on this week."""
        out = []
        for path, key, raw in _boss_files():
            if not include_monthly and key in MONTHLY_BOSSES:
                continue
            state, inherited = self.resolve_boss_state_at_week(cid, wkey, path)
            if state and not state.get("is_deleted_marker", False):
                out.append((path, key, raw, state, inherited))
        return out

    def get_current_week_bosses(self, char_id):
        return [(p, s["difficulty"], s.get("party_size", 1), inh)
                for p, _k, _r, s, inh in self._active_bosses(char_id, self.actual_current_week_key, include_monthly=True)]

    def _fire_hover_preview(self):
        char_id, card_widget = self._pending_hover
        char = next((c for c in self.characters if c["id"] == char_id), None)
        if char is None:
            return
        bosses = self.get_current_week_bosses(char_id)
        week_label = datetime.strptime(self.actual_current_week_key, "%Y-%m-%d").strftime("%b %d, %Y")
        crystal_count = sum(
            1 for path, diff, ps, inh in bosses
            if os.path.splitext(os.path.basename(path))[0].lower() not in MONTHLY_BOSSES
        )
        weekly_meso = self.calculate_weekly_crystal_meso(char_id, self.actual_current_week_key, ignore_completion=True)
        self._boss_hover_preview.populate(char["name"], bosses, week_label, crystal_count, weekly_meso)
        global_pos = card_widget.mapToGlobal(QPoint(card_widget.width() + 8, 0))
        self._boss_hover_preview.move(global_pos)
        self._boss_hover_preview.show()
        self._boss_hover_preview.raise_()

    def show_boss_hover_preview(self, char_id, show, card_widget):
        self._hover_timer.stop()
        if not show:
            self._boss_hover_preview.hide()
            return
        self._pending_hover = (char_id, card_widget)
        self._hover_timer.start()

    def save_data(self):
        data = {
            "characters": self.characters,
            "char_id_counter": self.char_id_counter,
            "boss_presets": self.boss_presets,
            "custom_items": self.custom_items,
            "last_seen_week": self.actual_current_week_key,
            "label_font_size": LABEL_FONT_SIZE,
            "char_completed_weeks": list(self.char_completed_weeks),
            "seren_completed_weeks": sorted(self.seren_completed_weeks),
            "char_tasks": {str(k): v for k, v in self.char_tasks.items()},
            "global_tasks": self.global_tasks,
            "char_item_results": {str(k): v for k, v in self.char_item_results.items()},
            "char_pitched_tracker": {str(k): v for k, v in self.char_pitched_tracker.items()},
            "pitched_tracked_chars": self.pitched_tracked_chars,
            "char_exclusion_history": {str(k): v for k, v in self.char_exclusion_history.items()},
            "char_drop_rate_history": {str(k): v for k, v in self.char_drop_rate_history.items()},
            "char_flame_setups": {str(k): v for k, v in self.char_flame_setups.items()},
            "flame_scan_area": self.flame_scan_area,
            "saved_item_drops": {
                f"{k[0]}|{k[1]}": v for k, v in self.saved_item_drops.items()
            },
            "saved_boss_clears": {
                f"{k[0]}|{k[1]}": v for k, v in self.saved_boss_clears.items()
            },
        }
        tmp = DATA_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, DATA_FILE)
        self._resolve_cache.clear()
        self._stats_dirty = True

    def load_data(self):
        if not os.path.exists(DATA_FILE):
            return
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.characters = data.get("characters", [])
            self.char_id_counter = data.get("char_id_counter", 0)
            self.boss_presets = data.get("boss_presets", [])
            self.custom_items = data.get("custom_items", [])
            self.saved_item_drops = {
                (int(k.split("|")[0]), k.split("|")[1]): v
                for k, v in data.get("saved_item_drops", {}).items()
            }
            self.saved_boss_clears = {
                (int(k.split("|")[0]), k.split("|")[1]): v
                for k, v in data.get("saved_boss_clears", {}).items()
            }
            self._loaded_last_seen_week = data.get("last_seen_week", "")
            self.char_completed_weeks = set(data.get("char_completed_weeks", []))
            self.seren_completed_weeks = set(data.get("seren_completed_weeks", []))
            self.char_tasks = {int(k): v for k, v in data.get("char_tasks", {}).items()}
            self.global_tasks = data.get("global_tasks", [])
            self.char_item_results = {int(k): v for k, v in data.get("char_item_results", {}).items()}
            self.char_pitched_tracker = {int(k): v for k, v in data.get("char_pitched_tracker", {}).items()}
            for cid, val in list(self.char_pitched_tracker.items()):
                if isinstance(val, dict):
                    # Legacy format: a dict pre-populated with all known items keyed by stem.
                    # Migrate to the opt-in list format, dropping untouched (all-zero) entries.
                    known_by_stem = {name.lower(): (name, fname) for name, fname in PITCHED_ITEMS}
                    migrated = []
                    for stem, entry in val.items():
                        sources = entry.get("sources", [0] * PITCHED_SOURCE_COUNT)
                        star = entry.get("star", 0)
                        destructions = entry.get("destructions", 0)
                        if not (any(sources) or star or destructions):
                            continue
                        display_name, fname = known_by_stem.get(stem, (stem.title(), None))
                        icon_path = os.path.join(ITEMS_ASSETS_DIR, fname) if fname else None
                        migrated.append({"name": display_name, "icon_path": icon_path,
                                          "sources": sources, "star": star, "destructions": destructions})
                    self.char_pitched_tracker[cid] = migrated
            if "pitched_tracked_chars" in data:
                self.pitched_tracked_chars = [int(c) for c in data.get("pitched_tracked_chars", [])]
            else:
                # First load under the opt-in system: keep whoever already had real data tracked.
                self.pitched_tracked_chars = [cid for cid, items in self.char_pitched_tracker.items() if items]
            self.char_exclusion_history = {int(k): v for k, v in data.get("char_exclusion_history", {}).items()}
            self.char_drop_rate_history = {int(k): v for k, v in data.get("char_drop_rate_history", {}).items()}
            self.char_flame_setups = {int(k): v for k, v in data.get("char_flame_setups", {}).items()}
            self.flame_scan_area = data.get("flame_scan_area")
            global LABEL_FONT_SIZE
            LABEL_FONT_SIZE = data.get("label_font_size", 11)
            self._backfill_missing_dates()
        except Exception as e:
            backup = DATA_FILE + ".corrupt"
            try:
                os.replace(DATA_FILE, backup)
            except OSError:
                pass
            QMessageBox.critical(
                self, "Data file unreadable",
                f"Could not read {os.path.basename(DATA_FILE)}:\n{e}\n\n"
                f"It was moved to {os.path.basename(backup)} so it won't be overwritten. Starting empty.")

    def _backfill_missing_dates(self):
        today = self._today_str()
        for entries in list(self.char_tasks.values()) + [self.global_tasks]:
            for entry in entries:
                if not entry.get("opened"):
                    entry["opened"] = today
                if entry.get("done") and not entry.get("closed"):
                    entry["closed"] = today
                elif "closed" not in entry:
                    entry["closed"] = None
        for cid, entries in list(self.char_item_results.items()):
            migrated = []
            for entry in entries:
                if "upgrades" not in entry:
                    # Legacy flat schema (item/upgrade_type/amount/result/done at top level) -> grouped schema
                    opened = entry.get("opened") or today
                    done = entry.get("done", False)
                    closed = entry.get("closed") or (today if done else None)
                    entry = {
                        "item": entry.get("item", ""),
                        "opened": opened,
                        "upgrades": [{
                            "upgrade_type": entry.get("upgrade_type", ""),
                            "amount": entry.get("amount", 0),
                            "result": entry.get("result", ""),
                            "target": entry.get("target", ""),
                            "done": done,
                            "opened": opened,
                            "closed": closed,
                        }],
                    }
                else:
                    if not entry.get("opened"):
                        entry["opened"] = today
                    for u in entry.get("upgrades", []):
                        if not u.get("opened"):
                            u["opened"] = today
                        if u.get("done") and not u.get("closed"):
                            u["closed"] = today
                        elif "closed" not in u:
                            u["closed"] = None
                        if "target" not in u:
                            u["target"] = ""
                migrated.append(entry)
            self.char_item_results[cid] = migrated
        self._apply_custom_items()
        self.save_data()

    def _populate_items_shelf(self):
        """(Re)fill the main page's Item Inventory from the assets folder, grouped by category."""
        while self.items_shelf_layout.count():
            w = self.items_shelf_layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        if not os.path.exists(ITEMS_ASSETS_DIR):
            return

        all_items = [
            (os.path.splitext(f)[0], f)
            for f in sorted(os.listdir(ITEMS_ASSETS_DIR))
            if f.lower().endswith('.png') and not _hidden_from_shelf(os.path.splitext(f)[0])
        ]
        buckets = {cat: [] for cat, _, _ in ITEM_CATEGORIES}
        for name, file in all_items:
            name_lower = name.lower()
            placed = False
            for cat, _, names in ITEM_CATEGORIES[:-1]:
                if name_lower in names:
                    buckets[cat].append((name, file))
                    placed = True
                    break
            if not placed:
                buckets["Others"].append((name, file))

        row_idx = 0
        for cat, color, _ in ITEM_CATEGORIES:
            items = buckets[cat]
            if not items:
                continue
            sep = QLabel(cat)
            sep.setStyleSheet(
                f"color: {color}; font-size: 11px; font-weight: bold;"
                " padding: 4px 2px 2px 4px; background: transparent;")
            self.items_shelf_layout.addWidget(sep, row_idx, 0, 1, 3)
            row_idx += 1
            col_idx = 0
            for name, file in items:
                item_widget = DraggableAssetItem(name, os.path.join(ITEMS_ASSETS_DIR, file))
                self.items_shelf_layout.addWidget(item_widget, row_idx, col_idx)
                col_idx += 1
                if col_idx >= 3:
                    col_idx = 0
                    row_idx += 1
            if col_idx != 0:
                row_idx += 1

    # ==========================================
    # USER-DEFINED ITEMS
    # ==========================================
    def _apply_custom_items(self):
        """Fold the user's own items into the built-in drop table, then refresh the shelf.

        Everything downstream (drop-rate stats, the boss totals table, and the "which boss
        did this come from?" picker) reads BOSS_DROPS, so merging here is all that's needed
        to make custom items behave like built-in ones. A custom item is tied to whole
        bosses rather than single difficulties, so it is registered on every tier."""
        BOSS_DROPS.clear()
        BOSS_DROPS.update({k: list(v) for k, v in _BUILTIN_BOSS_DROPS.items()})
        CUSTOM_CATEGORY_NAMES.clear()

        for item in self.custom_items:
            CUSTOM_CATEGORY_NAMES.add(item["name"].lower())
            for boss_key in item.get("bosses", []):
                for diff in BOSS_DIFFICULTY_MAP.get(boss_key, {"Normal": 0}):
                    drops = BOSS_DROPS.setdefault((boss_key, diff), [])
                    if item["name"] not in drops:
                        drops.append(item["name"])

        self._resolve_cache.clear()
        self._stats_dirty = True
        if self.items_shelf_layout is not None:
            self._populate_items_shelf()

    def _custom_item_path(self, item):
        return os.path.join(ITEMS_ASSETS_DIR, item["file"])

    def add_custom_item_dialog(self):
        """Name + image + the bosses that drop it. Also lists existing custom items so a
        mistake can be taken back out without hand-editing the save file."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Custom Items")
        dialog.setMinimumWidth(460)
        dialog.setStyleSheet("background-color: #1c1c1c; color: #e0e0e0;")
        outer = QVBoxLayout(dialog)

        form = QHBoxLayout()
        preview = QLabel("no\nimage")
        preview.setFixedSize(64, 64)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview.setStyleSheet("border: 1px dashed #444; color: #666; font-size: 10px; border-radius: 4px;")
        form.addWidget(preview)

        right = QVBoxLayout()
        name_edit = QLineEdit()
        name_edit.setPlaceholderText("Item name")
        name_edit.setStyleSheet("background-color: #232323; border: 1px solid #333; border-radius: 3px; padding: 5px;")
        right.addWidget(name_edit)

        chosen = {"path": None}

        def pick_image():
            path, _ = QFileDialog.getOpenFileName(
                dialog, "Choose Item Image", "", "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
            if path:
                chosen["path"] = path
                preview.setPixmap(QPixmap(path).scaled(
                    60, 60, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

        btn_img = QPushButton("Choose Image…")
        btn_img.setStyleSheet(
            "QPushButton { background-color: #2a3a4a; color: #88bbff; border-radius: 3px; padding: 5px; border: none; }"
            "QPushButton:hover { background-color: #33506e; color: white; }")
        btn_img.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_img.clicked.connect(pick_image)
        right.addWidget(btn_img)
        form.addLayout(right)
        outer.addLayout(form)

        lbl = QLabel("Dropped by (tick every boss that drops it):")
        lbl.setStyleSheet("color: #e67e22; font-size: 12px; font-weight: bold; padding-top: 6px;")
        outer.addWidget(lbl)

        boss_scroll = QScrollArea()
        boss_scroll.setWidgetResizable(True)
        boss_scroll.setFixedHeight(200)
        boss_scroll.setStyleSheet("background-color: #181818; border: 1px solid #2a2a2a; border-radius: 4px;")
        boss_holder = QWidget()
        boss_col = QVBoxLayout(boss_holder)
        boss_col.setSpacing(2)
        boxes = {}
        for _path, key, display in _boss_files():
            cb = QCheckBox(display)
            cb.setStyleSheet("color: #cccccc; font-size: 12px;")
            boxes[key] = cb
            boss_col.addWidget(cb)
        boss_col.addStretch()
        boss_scroll.setWidget(boss_holder)
        outer.addWidget(boss_scroll)

        existing = QListWidget()
        existing.setStyleSheet("background-color: #181818; border: 1px solid #2a2a2a; border-radius: 4px;")
        existing.setFixedHeight(90)

        def refresh_existing():
            existing.clear()
            for it in self.custom_items:
                names = [d for _p, k, d in _boss_files() if k in it.get("bosses", [])]
                existing.addItem(f"{it['name']}  —  {', '.join(names) if names else 'no boss'}")

        refresh_existing()
        outer.addWidget(QLabel("Your custom items:"))
        outer.addWidget(existing)

        def remove_selected():
            row = existing.currentRow()
            if row < 0 or row >= len(self.custom_items):
                return
            item = self.custom_items[row]
            if QMessageBox.question(dialog, "Remove Item",
                                    f"Remove \"{item['name']}\"?\n\nIts image file stays in the assets folder.",
                                    ) != QMessageBox.StandardButton.Yes:
                return
            self.custom_items.pop(row)
            self._apply_custom_items()
            self.save_data()
            refresh_existing()

        btn_remove = QPushButton("Remove Selected")
        btn_remove.setStyleSheet(
            "QPushButton { background-color: #5a1a1a; color: #ff6666; border-radius: 3px; padding: 4px 8px; border: none; }"
            "QPushButton:hover { background-color: #7b2222; color: white; }")
        btn_remove.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_remove.clicked.connect(remove_selected)
        outer.addWidget(btn_remove)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Add Item")
        outer.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)

        def commit():
            name = name_edit.text().strip()
            bosses = [k for k, cb in boxes.items() if cb.isChecked()]
            if not name:
                QMessageBox.warning(dialog, "Missing Name", "Give the item a name.")
                return
            if not chosen["path"]:
                QMessageBox.warning(dialog, "Missing Image", "Choose an image for the item.")
                return
            if not bosses:
                QMessageBox.warning(dialog, "No Boss", "Tick at least one boss that drops this item.")
                return
            dest_name = f"{name}.png"
            dest = os.path.join(ITEMS_ASSETS_DIR, dest_name)
            if os.path.exists(dest):
                QMessageBox.warning(dialog, "Name Taken",
                                    f"An item image named \"{dest_name}\" already exists. Pick another name.")
                return
            try:
                Image.open(chosen["path"]).convert("RGBA").save(dest)
            except (OSError, ValueError) as e:
                QMessageBox.critical(dialog, "Image Error", f"Could not read that image:\n{e}")
                return

            self.custom_items.append({"name": name, "file": dest_name, "bosses": bosses})
            _scaled_pixmap.cache_clear()
            self._apply_custom_items()
            self.save_data()
            self.update_overview_calendar()
            refresh_existing()
            name_edit.clear()
            chosen["path"] = None
            preview.setPixmap(QPixmap())
            preview.setText("no\nimage")
            for cb in boxes.values():
                cb.setChecked(False)

        buttons.accepted.connect(commit)
        dialog.exec()

    def _auto_populate_new_week(self):
        current_week_key = self.actual_current_week_key
        prev_week_key = (self.actual_current_thursday - timedelta(weeks=1)).strftime("%Y-%m-%d")

        changed = False
        for char in self.characters:
            cid = char["id"]
            if char.get("retired") or self.saved_boss_clears.get((cid, current_week_key)):
                continue
            # Monthly bosses (Black Mage) never auto-carry forward — they're marked done
            # explicitly, once per run, on whichever week the user checks them off.
            new_entries = [
                {"path": p, "difficulty": s["difficulty"], "party_size": s.get("party_size", 1), "cleared": False}
                for p, _k, _r, s, _i in self._active_bosses(cid, prev_week_key)
            ]
            if new_entries:
                self.saved_boss_clears[(cid, current_week_key)] = new_entries
                changed = True

        if changed:
            self.save_data()

    def setup_global_tab_bar(self):
        menu_frame = QFrame()
        menu_frame.setStyleSheet("background-color: #1a1a1a; border-bottom: 2px solid #282828;")
        menu_hbox = QHBoxLayout(menu_frame)
        menu_hbox.setContentsMargins(15, 10, 15, 10)
        menu_hbox.setSpacing(10)

        btn_style = """
            QPushButton {
                background-color: #282828; color: #b3b3b3; font-weight: bold; font-size: 13px;
                border: 1px solid #333; border-radius: 4px; padding: 6px 16px;
            }
            QPushButton:hover { background-color: #333; color: white; }
            QPushButton:checked { background-color: #e67e22; color: white; border: 1px solid #d35400; }
        """

        self.tab_tracker = QPushButton("Weekly Tracker")
        self.tab_tracker.setStyleSheet(btn_style)
        self.tab_tracker.setCheckable(True)
        self.tab_tracker.setChecked(True)

        self.tab_stats = QPushButton("Statistics")
        self.tab_stats.setStyleSheet(btn_style)
        self.tab_stats.setCheckable(True)

        self.tab_version_history = QPushButton("Version History")
        self.tab_version_history.setStyleSheet(btn_style)
        self.tab_version_history.setCheckable(True)

        self.tab_all_tasks = QPushButton("Tasks")
        self.tab_all_tasks.setStyleSheet(btn_style)
        self.tab_all_tasks.setCheckable(True)

        self.tab_item_results = QPushButton("Item Results")
        self.tab_item_results.setStyleSheet(btn_style)
        self.tab_item_results.setCheckable(True)

        self.tab_pitched_items = QPushButton("Star Force")
        self.tab_pitched_items.setStyleSheet(btn_style)
        self.tab_pitched_items.setCheckable(True)

        self.tab_boss_info = QPushButton("Boss Info")
        self.tab_boss_info.setStyleSheet(btn_style)
        self.tab_boss_info.setCheckable(True)

        self.tab_flame = QPushButton("Flame Calculator")
        self.tab_flame.setStyleSheet(btn_style)
        self.tab_flame.setCheckable(True)

        self.tab_item_scanner = QPushButton("Item Scanner")
        self.tab_item_scanner.setStyleSheet(btn_style)
        self.tab_item_scanner.setCheckable(True)

        self._tab_buttons = {
            0: self.tab_tracker, 2: self.tab_stats, 3: self.tab_version_history, 4: self.tab_all_tasks,
            5: self.tab_item_results, 6: self.tab_pitched_items, 7: self.tab_boss_info, 8: self.tab_item_scanner,
        }
        for idx, btn in self._tab_buttons.items():
            btn.clicked.connect(lambda _checked, i=idx: self.switch_global_tab(i))

        menu_hbox.addWidget(self.tab_tracker)
        menu_hbox.addWidget(self.tab_stats)
        menu_hbox.addWidget(self.tab_all_tasks)
        # Item Results / Star Force tabs hidden (little use); pages and data still exist, re-add these two lines to bring them back.
        menu_hbox.addWidget(self.tab_flame)
        menu_hbox.addWidget(self.tab_boss_info)
        if ENABLE_ITEM_SCANNER:
            menu_hbox.addWidget(self.tab_item_scanner)
        menu_hbox.addWidget(self.tab_version_history)
        menu_hbox.addStretch()

        font_size_lbl = QLabel("Label size:")
        font_size_lbl.setStyleSheet("color: #666666; font-size: 11px; padding-right: 2px;")
        menu_hbox.addWidget(font_size_lbl)

        btn_fs_minus = QPushButton("−")
        btn_fs_minus.setFixedSize(24, 24)
        btn_fs_minus.setStyleSheet(
            "QPushButton { background-color: #2a2a2a; color: #aaaaaa; border: 1px solid #3a3a3a; border-radius: 3px; font-size: 14px; font-weight: bold; }"
            "QPushButton:hover { background-color: #3a3a3a; color: white; }")
        btn_fs_minus.clicked.connect(lambda: self._change_label_font_size(-1))
        menu_hbox.addWidget(btn_fs_minus)

        self._font_size_display = QLabel(str(LABEL_FONT_SIZE))
        self._font_size_display.setStyleSheet("color: #e0e0e0; font-size: 12px; font-weight: bold; min-width: 22px; text-align: center;")
        self._font_size_display.setAlignment(Qt.AlignmentFlag.AlignCenter)
        menu_hbox.addWidget(self._font_size_display)

        btn_fs_plus = QPushButton("+")
        btn_fs_plus.setFixedSize(24, 24)
        btn_fs_plus.setStyleSheet(
            "QPushButton { background-color: #2a2a2a; color: #aaaaaa; border: 1px solid #3a3a3a; border-radius: 3px; font-size: 14px; font-weight: bold; }"
            "QPushButton:hover { background-color: #3a3a3a; color: white; }")
        btn_fs_plus.clicked.connect(lambda: self._change_label_font_size(1))
        menu_hbox.addWidget(btn_fs_plus)
        menu_hbox.addSpacing(10)

        ver_lbl = QLabel(APP_VERSION)
        ver_lbl.setStyleSheet("color: #444444; font-size: 10px; font-weight: bold; padding: 2px 6px;")
        menu_hbox.addWidget(ver_lbl)

        btn_update = QPushButton("⟳ Check for updates")
        btn_update.setStyleSheet(
            "QPushButton { background-color: #2a2a2a; color: #aaaaaa; border: 1px solid #3a3a3a; border-radius: 3px; font-size: 11px; padding: 3px 8px; }"
            "QPushButton:hover { background-color: #3a3a3a; color: white; }")
        btn_update.clicked.connect(self.check_for_updates)
        menu_hbox.addWidget(btn_update)

        central_container = QWidget()
        self.setCentralWidget(central_container)
        self.root_vbox = QVBoxLayout(central_container)
        self.root_vbox.setContentsMargins(0, 0, 0, 0)
        self.root_vbox.setSpacing(0)
        self.root_vbox.addWidget(menu_frame)

        self.inline_calendar_drawer = QCalendarWidget()
        self.inline_calendar_drawer.setGridVisible(True)
        self.inline_calendar_drawer.setStyleSheet("""
            QCalendarWidget QWidget { alternate-background-color: #252525; background-color: #1c1c1c; }
            QCalendarWidget QAbstractItemView:enabled { color: #e0e0e0; background-color: #1c1c1c; selection-background-color: #e67e22; selection-color: white; }
            QCalendarWidget QMenu { background-color: #1a1a1a; color: white; }
            QCalendarWidget #qt_calendar_navigationbar { background-color: #1a1a1a; padding: 4px; }
            QCalendarWidget QToolButton { color: #e0e0e0; background-color: #2a2a2a; border: 1px solid #3a3a3a; border-radius: 4px; padding: 3px 8px; font-weight: bold; font-size: 13px; }
            QCalendarWidget QToolButton:hover { background-color: #e67e22; color: white; }
            QCalendarWidget QSpinBox { color: #e0e0e0; background-color: #2a2a2a; border: 1px solid #3a3a3a; border-radius: 4px; padding: 2px; font-size: 13px; }
        """)
        self.inline_calendar_drawer.setFixedHeight(220)
        self.inline_calendar_drawer.setVisible(False)
        self.inline_calendar_drawer.activated.connect(self.handle_inline_date_jump)

        self.root_vbox.addWidget(self.inline_calendar_drawer)
        self.root_vbox.addWidget(self.view_stack)

    def switch_global_tab(self, stack_idx):
        self.inline_calendar_drawer.setVisible(False)
        for idx, btn in self._tab_buttons.items():
            btn.setChecked(idx == stack_idx)
        if stack_idx == 0:
            self._show_retired = False
            self.return_to_overview()
            return
        self.view_stack.setCurrentIndex(stack_idx)
        refresh = {
            2: self.update_statistics_charts, 4: self.update_all_tasks_page,
            5: self.update_item_results_page, 6: self.update_pitched_items_page,
            7: self.update_boss_info_page, getattr(self, "_flame_idx", -1): self.update_flame_page,
        }.get(stack_idx)
        if refresh:
            refresh()

    def _change_label_font_size(self, delta):
        global LABEL_FONT_SIZE
        LABEL_FONT_SIZE = max(8, min(24, LABEL_FONT_SIZE + delta))
        self._font_size_display.setText(str(LABEL_FONT_SIZE))
        self.save_data()
        self.refresh_active_view()

    def toggle_inline_calendar(self):
        self.inline_calendar_drawer.setVisible(not self.inline_calendar_drawer.isVisible())

    def handle_inline_date_jump(self, qdate):
        selected_date = qdate.toPyDate()
        target_thursday = selected_date - timedelta(days=(selected_date.weekday() - 3) % 7)
        delta_days = (target_thursday - self.base_thursday).days
        self.view_week_offset = delta_days // 7
        self.inline_calendar_drawer.setVisible(False)
        self.refresh_active_view()

    def build_overview_page(self):
        page = QWidget()
        main_hbox = QHBoxLayout(page)
        left_vbox = QVBoxLayout()
        header = QHBoxLayout()

        title = QLabel("Weekly Boss Drop Tracker")
        title.setStyleSheet("color: #e67e22; font-size: 20px; font-weight: bold;")
        self._overview_title = title
        header.addWidget(title)
        header.addSpacing(12)

        self.char_search = QLineEdit()
        self.char_search.setPlaceholderText("🔍 Search character…")
        self.char_search.setClearButtonEnabled(True)
        self.char_search.setFixedWidth(200)
        self.char_search.setStyleSheet(
            "QLineEdit { background-color: #222222; color: #e0e0e0; border: 1px solid #3a3a3a;"
            " border-radius: 4px; padding: 4px 8px; font-size: 13px; }"
            "QLineEdit:focus { border: 1px solid #e67e22; }")
        self.char_search.textChanged.connect(lambda _t: self.update_overview_calendar())
        header.addWidget(self.char_search)
        header.addStretch()

        nav_style = "QPushButton { background-color: #e67e22; color: white; border-radius: 4px; padding: 5px 14px; font-weight: bold; font-size: 14px; } QPushButton:hover { background-color: #d35400; }"
        btn_p = QPushButton("<")
        btn_p.setStyleSheet(nav_style)
        btn_p.clicked.connect(lambda: self.shift_weeks(-1))
        header.addWidget(btn_p)

        btn_n = QPushButton(">")
        btn_n.setStyleSheet(nav_style)
        btn_n.clicked.connect(lambda: self.shift_weeks(1))
        header.addWidget(btn_n)

        btn_jump = QPushButton("Jump to Date")
        btn_jump.setStyleSheet(
            "QPushButton { background-color: #e67e22; color: white; border-radius: 4px; padding: 5px 12px; font-weight: bold; font-size: 13px; } QPushButton:hover { background-color: #d35400; }")
        btn_jump.clicked.connect(self.toggle_inline_calendar)
        header.addWidget(btn_jump)

        btn_this_week = QPushButton("This Week")
        btn_this_week.setStyleSheet(
            "QPushButton { background-color: #2980b9; color: white; border-radius: 4px; padding: 5px 12px; font-weight: bold; font-size: 13px; } QPushButton:hover { background-color: #1f6391; }")
        btn_this_week.clicked.connect(self.jump_to_current_week)
        header.addWidget(btn_this_week)
        header.addSpacing(10)

        btn_add = QPushButton("+ New Character")
        btn_add.setStyleSheet(
            "QPushButton { background-color: #3a3a3a; color: white; border-radius: 4px; padding: 6px 12px; font-weight: bold; font-size: 13px; } QPushButton:hover { background-color: #4a4a4a; }")
        btn_add.clicked.connect(self.add_character_dialog)
        header.addWidget(btn_add)

        btn_clear_items = QPushButton("Clear All Items")
        btn_clear_items.setStyleSheet(
            "QPushButton { background-color: #7b2222; color: white; border-radius: 4px; padding: 6px 12px; font-weight: bold; font-size: 13px; } QPushButton:hover { background-color: #a02828; }")
        btn_clear_items.clicked.connect(self.handle_clear_all_items)
        header.addWidget(btn_clear_items)

        btn_complete_all = QPushButton("Complete All")
        btn_complete_all.setStyleSheet(
            "QPushButton { background-color: #1a5c1a; color: #2ecc71; border-radius: 4px; padding: 6px 12px; font-weight: bold; font-size: 13px; border: 1px solid #2ecc71; } QPushButton:hover { background-color: #1e7a1e; color: white; }")
        btn_complete_all.clicked.connect(self.complete_all_characters)
        header.addWidget(btn_complete_all)
        left_vbox.addLayout(header)

        self.completed_summary_label = QLabel("")
        self.completed_summary_label.setStyleSheet("color: #2ecc71; font-size: 12px; font-weight: bold; padding: 2px 0 4px 2px;")
        left_vbox.addWidget(self.completed_summary_label)

        self.crystals_sold_label = QLabel("")
        self.crystals_sold_label.setStyleSheet("color: #f0c040; font-size: 12px; font-weight: bold; padding: 0 0 4px 2px;")
        left_vbox.addWidget(self.crystals_sold_label)

        self.completed_summary_excluded_label = QLabel("")
        self.completed_summary_excluded_label.setStyleSheet("color: #999999; font-size: 12px; font-weight: bold; padding: 0 0 4px 2px;")
        self.completed_summary_excluded_label.setVisible(False)
        left_vbox.addWidget(self.completed_summary_excluded_label)

        small_btn = ("QPushButton { background-color: #222222; color: #999999; border: 1px solid #333333;"
                     " border-radius: 3px; padding: 2px 10px; font-size: 11px; }"
                     "QPushButton:hover { color: white; border: 1px solid #666666; }"
                     "QPushButton:checked { background-color: #3a3a3a; color: #e0e0e0; border: 1px solid #888888; }")
        small_row = QHBoxLayout()
        small_row.setContentsMargins(2, 0, 0, 4)
        self.btn_retired_toggle = QPushButton("Retired (0)")
        self.btn_retired_toggle.setCheckable(True)
        self.btn_retired_toggle.setStyleSheet(small_btn)
        self.btn_retired_toggle.setToolTip("Show the characters you don't run anymore (2nd right-click on a card)")
        self.btn_retired_toggle.clicked.connect(self._toggle_retired_view)
        small_row.addWidget(self.btn_retired_toggle)
        btn_drop_search = QPushButton("🔎 Drop Search")
        btn_drop_search.setStyleSheet(small_btn)
        btn_drop_search.setToolTip("Search item drops — all characters or one, by item or by category")
        btn_drop_search.clicked.connect(self.open_drop_search)
        small_row.addWidget(btn_drop_search)
        small_row.addStretch()
        left_vbox.addLayout(small_row)

        _ov_container = QWidget()
        _ov_container.setStyleSheet("background-color: transparent;")
        self.overview_grid = QGridLayout(_ov_container)
        self.overview_grid.setSpacing(8)
        self.overview_grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        _ov_scroll = QScrollArea()
        _ov_scroll.setWidgetResizable(True)
        _ov_scroll.setStyleSheet("background-color: transparent; border: none;")
        _ov_scroll.setWidget(_ov_container)
        left_vbox.addWidget(_ov_scroll)
        main_hbox.addLayout(left_vbox, stretch=4)

        right_panel = QFrame()
        right_panel.setFixedWidth(260)
        right_panel.setStyleSheet("background-color: #181818; border: 1px solid #232323; border-radius: 6px;")
        panel_layout = QVBoxLayout(right_panel)

        tray_head = QHBoxLayout()
        lbl_tray = QLabel("Item Inventory")
        lbl_tray.setStyleSheet("color: #e67e22; font-size: 14px; font-weight: bold; padding: 2px;")
        tray_head.addWidget(lbl_tray)
        tray_head.addStretch()
        btn_custom = QPushButton("＋ Custom")
        btn_custom.setToolTip("Add your own item with an image and the bosses that drop it")
        btn_custom.setStyleSheet(
            "QPushButton { background-color: #1a4a2a; color: #2ecc71; border-radius: 3px;"
            " padding: 3px 8px; font-size: 11px; border: none; }"
            "QPushButton:hover { background-color: #216b3c; color: white; }")
        btn_custom.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_custom.clicked.connect(self.add_custom_item_dialog)
        tray_head.addWidget(btn_custom)
        panel_layout.addLayout(tray_head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background-color: transparent; border: none;")

        self.items_shelf_layout = QGridLayout()
        self.items_shelf_layout.setSpacing(6)
        self.items_shelf_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        self._populate_items_shelf()

        tray_widget = QWidget()
        tray_widget.setLayout(self.items_shelf_layout)
        scroll.setWidget(tray_widget)
        panel_layout.addWidget(scroll)
        main_hbox.addWidget(right_panel, stretch=1)
        self.view_stack.addWidget(page)

    def build_boss_schedule_page(self):
        page = QWidget()
        main_hbox = QHBoxLayout(page)
        left_vbox = QVBoxLayout()
        header = QHBoxLayout()

        self.boss_page_title = QLabel("Character Schedule")
        self.boss_page_title.setStyleSheet("color: #ff9900; font-size: 20px; font-weight: bold;")
        header.addWidget(self.boss_page_title)
        header.addStretch()

        nav_style = "QPushButton { background-color: #e67e22; color: white; border-radius: 4px; padding: 5px 14px; font-weight: bold; font-size: 14px; } QPushButton:hover { background-color: #d35400; }"
        btn_p = QPushButton("<")
        btn_p.setStyleSheet(nav_style)
        btn_p.clicked.connect(lambda: self.shift_weeks(-1))
        header.addWidget(btn_p)

        btn_n = QPushButton(">")
        btn_n.setStyleSheet(nav_style)
        btn_n.clicked.connect(lambda: self.shift_weeks(1))
        header.addWidget(btn_n)

        btn_jump = QPushButton("Jump to Date")
        btn_jump.setStyleSheet(
            "QPushButton { background-color: #e67e22; color: white; border-radius: 4px; padding: 5px 12px; font-weight: bold; font-size: 13px; } QPushButton:hover { background-color: #d35400; }")
        btn_jump.clicked.connect(self.toggle_inline_calendar)
        header.addWidget(btn_jump)

        btn_this_week = QPushButton("This Week")
        btn_this_week.setStyleSheet(
            "QPushButton { background-color: #2980b9; color: white; border-radius: 4px; padding: 5px 12px; font-weight: bold; font-size: 13px; } QPushButton:hover { background-color: #1f6391; }")
        btn_this_week.clicked.connect(self.jump_to_current_week)
        header.addWidget(btn_this_week)

        btn_add_all = QPushButton("+ Add All Bosses to Week")
        btn_add_all.setStyleSheet(
            "QPushButton { background-color: #27ae60; color: white; border-radius: 4px; padding: 5px 12px; font-weight: bold; font-size: 13px; } QPushButton:hover { background-color: #1e8449; }")
        btn_add_all.clicked.connect(self.handle_add_all_bosses_to_date)
        header.addWidget(btn_add_all)

        btn_clear_bosses = QPushButton("Clear All Bosses")
        btn_clear_bosses.setStyleSheet(
            "QPushButton { background-color: #7b2222; color: white; border-radius: 4px; padding: 5px 12px; font-weight: bold; font-size: 13px; } QPushButton:hover { background-color: #a02828; }")
        btn_clear_bosses.clicked.connect(self.handle_clear_all_bosses)
        header.addWidget(btn_clear_bosses)

        btn_presets = QPushButton("Presets")
        btn_presets.setStyleSheet(
            "QPushButton { background-color: #6a3a8a; color: white; border-radius: 4px; padding: 5px 12px; font-weight: bold; font-size: 13px; } QPushButton:hover { background-color: #7b4a9a; }")
        btn_presets.clicked.connect(self.handle_presets_dialog)
        header.addWidget(btn_presets)
        header.addSpacing(15)

        btn_back = QPushButton("← Back to Overview")
        btn_back.setStyleSheet(
            "QPushButton { background-color: #3a3a3a; color: white; border-radius: 4px; padding: 6px 14px; font-weight: bold; } QPushButton:hover { background-color: #4a4a4a; }")
        btn_back.clicked.connect(self.return_to_overview)
        header.addWidget(btn_back)
        left_vbox.addLayout(header)

        self.boss_grid = QGridLayout()
        self.boss_grid.setSpacing(8)
        left_vbox.addLayout(self.boss_grid)

        stats_tabs = QTabWidget()
        self.boss_schedule_stats_tabs = stats_tabs
        stats_tabs.setStyleSheet(
            "QTabWidget::pane { background: #181818; border: 1px solid #232323; border-radius: 4px; }"
            "QTabBar::tab { background: #2a2a2a; color: #aaaaaa; padding: 4px 12px; font-size: 12px; }"
            "QTabBar::tab:selected { background: #181818; color: #f0c040; border-bottom: 2px solid #f0c040; }"
        )

        history_widget = QWidget()
        history_layout = QVBoxLayout(history_widget)
        history_layout.setContentsMargins(6, 6, 6, 4)
        history_layout.setSpacing(4)
        lbl_history = QLabel("Monthly Crystal Meso — Last 6 Months")
        lbl_history.setStyleSheet("color: #e67e22; font-size: 12px; font-weight: bold;")
        history_layout.addWidget(lbl_history)
        self.meso_chart = MesoBarChart()
        history_layout.addWidget(self.meso_chart)
        stats_tabs.addTab(history_widget, "Meso History")

        totals_widget = QWidget()
        totals_layout = QVBoxLayout(totals_widget)
        totals_layout.setContentsMargins(6, 6, 6, 4)
        totals_layout.setSpacing(4)
        self.char_grindstone_label = QLabel("Grindstones from Ring Boxes: 0")
        self.char_grindstone_label.setStyleSheet("color: #66ccff; font-size: 12px; font-weight: bold;")
        totals_layout.addWidget(self.char_grindstone_label)
        self.boss_totals_table = QTableWidget(0, 3)
        self.boss_totals_table.setHorizontalHeaderLabels(["Boss", "Clears", "Items Earned"])
        self.boss_totals_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.boss_totals_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.boss_totals_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.boss_totals_table.horizontalHeader().setStyleSheet("color: #aaaaaa; font-size: 12px;")
        self.boss_totals_table.verticalHeader().setVisible(False)
        self.boss_totals_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.boss_totals_table.setStyleSheet(
            "QTableWidget { background-color: #1a1a1a; color: white; border: none; gridline-color: #2a2a2a; font-size: 12px; }"
            "QHeaderView::section:hover { background-color: #555555; }"
            "QTableWidget::item { padding: 2px 6px; }"
        )
        self.boss_totals_table.setSortingEnabled(True)
        self.boss_totals_table.horizontalHeader().setSectionsClickable(True)
        totals_layout.addWidget(self.boss_totals_table)
        stats_tabs.addTab(totals_widget, "Boss Totals")

        rates_widget = QWidget()
        rates_layout = QVBoxLayout(rates_widget)
        rates_layout.setContentsMargins(6, 6, 6, 4)
        rates_layout.setSpacing(4)
        char_filter_widget, self.char_drop_cat_cbs = self._make_cat_filter_row()
        rates_layout.addWidget(char_filter_widget)
        self.drop_rates_table = QTableWidget(0, 4)
        self.drop_rates_table.setHorizontalHeaderLabels(["Item", "Boss (Diff)", "Got / Clears", "Rate %"])
        self.drop_rates_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.drop_rates_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.drop_rates_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.drop_rates_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.drop_rates_table.horizontalHeader().setStyleSheet("color: #aaaaaa; font-size: 12px;")
        self.drop_rates_table.verticalHeader().setVisible(False)
        self.drop_rates_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.drop_rates_table.setStyleSheet(
            "QTableWidget { background-color: #1a1a1a; color: white; border: none; gridline-color: #2a2a2a; font-size: 12px; }"
            "QHeaderView::section:hover { background-color: #555555; }"
            "QTableWidget::item { padding: 2px 6px; }"
        )
        self.drop_rates_table.setSortingEnabled(True)
        self.drop_rates_table.horizontalHeader().setSectionsClickable(True)
        rates_layout.addWidget(self.drop_rates_table)
        for _cb in self.char_drop_cat_cbs.values():
            _cb.stateChanged.connect(lambda _: self._apply_drop_filter(self.drop_rates_table, self.char_drop_cat_cbs))
        stats_tabs.addTab(rates_widget, "Drop Rates")

        tasks_widget = QWidget()
        tasks_layout = QVBoxLayout(tasks_widget)
        tasks_layout.setContentsMargins(6, 6, 6, 4)
        tasks_layout.setSpacing(6)

        self.char_tasks_header = QLabel("Tasks")
        self.char_tasks_header.setStyleSheet("color: #e67e22; font-size: 12px; font-weight: bold;")
        tasks_layout.addWidget(self.char_tasks_header)

        task_btn_row = QHBoxLayout()
        btn_add_task = QPushButton("+ Add Task")
        btn_add_task.setStyleSheet(
            "QPushButton { background-color: #27ae60; color: white; border-radius: 3px; padding: 3px 10px; font-size: 12px; font-weight: bold; }"
            "QPushButton:hover { background-color: #1e8449; }")
        btn_add_task.clicked.connect(self._add_char_task)
        task_btn_row.addWidget(btn_add_task)
        task_btn_row.addStretch()
        self._char_tasks_sort_combo = self._make_sort_combo(self.tasks_sort_mode, self._set_tasks_sort_mode)
        task_btn_row.addWidget(self._char_tasks_sort_combo)
        tasks_layout.addLayout(task_btn_row)

        self._char_tasks_tabs = QTabWidget()
        self._char_tasks_tabs.setStyleSheet(
            "QTabWidget::pane { border: 1px solid #2d2d2d; background: #1a1a1a; }"
            "QTabBar::tab { background: #222222; color: #aaaaaa; padding: 4px 12px; font-size: 12px; }"
            "QTabBar::tab:selected { background: #1a1a1a; color: #e67e22; border-bottom: 2px solid #e67e22; }"
            "QTabBar::tab:hover { background: #2a2a2a; }")
        for lay_attr, cont_attr, label in (
            ("_char_todo_layout", "_char_todo_container", "To Do"),
            ("_char_done_layout", "_char_done_container", "Completed"),
        ):
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setStyleSheet("background: transparent; border: none;")
            cont = QWidget()
            cont.setStyleSheet("background-color: #1a1a1a;")
            lay = QVBoxLayout(cont)
            lay.setContentsMargins(8, 6, 8, 6)
            lay.setSpacing(4)
            lay.setAlignment(Qt.AlignmentFlag.AlignTop)
            sc.setWidget(cont)
            setattr(self, lay_attr, lay)
            setattr(self, cont_attr, cont)
            cont.installEventFilter(self)
            self._char_tasks_tabs.addTab(sc, label)
        tasks_layout.addWidget(self._char_tasks_tabs)
        stats_tabs.addTab(tasks_widget, "Tasks")

        item_results_widget = QWidget()
        item_results_layout = QVBoxLayout(item_results_widget)
        item_results_layout.setContentsMargins(6, 6, 6, 4)
        item_results_layout.setSpacing(6)

        self.char_item_results_header = QLabel("Item Results")
        self.char_item_results_header.setStyleSheet("color: #5599cc; font-size: 12px; font-weight: bold;")
        item_results_layout.addWidget(self.char_item_results_header)

        result_btn_row = QHBoxLayout()
        btn_add_result = QPushButton("+ Add Result")
        btn_add_result.setStyleSheet(
            "QPushButton { background-color: #1a2a3a; color: #5599cc; border-radius: 3px; padding: 3px 10px; font-size: 12px; font-weight: bold; border: 1px solid #5599cc; }"
            "QPushButton:hover { background-color: #253545; }")
        btn_add_result.clicked.connect(self._add_char_item_result)
        result_btn_row.addWidget(btn_add_result)
        result_btn_row.addStretch()
        self._char_items_sort_combo = self._make_sort_combo(self.item_results_sort_mode, self._set_item_results_sort_mode)
        result_btn_row.addWidget(self._char_items_sort_combo)
        item_results_layout.addLayout(result_btn_row)

        self._char_item_results_tabs = QTabWidget()
        self._char_item_results_tabs.setStyleSheet(
            "QTabWidget::pane { border: 1px solid #2d2d2d; background: #1a1a1a; }"
            "QTabBar::tab { background: #222222; color: #aaaaaa; padding: 4px 12px; font-size: 12px; }"
            "QTabBar::tab:selected { background: #1a1a1a; color: #5599cc; border-bottom: 2px solid #5599cc; }"
            "QTabBar::tab:hover { background: #2a2a2a; }")
        for lay_attr, cont_attr, label in (
            ("_char_item_results_todo_layout", "_char_item_results_todo_container", "Uncompleted"),
            ("_char_item_results_done_layout", "_char_item_results_done_container", "Completed"),
        ):
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setStyleSheet("background: transparent; border: none;")
            cont = QWidget()
            cont.setStyleSheet("background-color: #1a1a1a;")
            lay = QVBoxLayout(cont)
            lay.setContentsMargins(8, 6, 8, 6)
            lay.setSpacing(4)
            lay.setAlignment(Qt.AlignmentFlag.AlignTop)
            sc.setWidget(cont)
            setattr(self, lay_attr, lay)
            setattr(self, cont_attr, cont)
            self._char_item_results_tabs.addTab(sc, label)
        item_results_layout.addWidget(self._char_item_results_tabs)
        stats_tabs.addTab(item_results_widget, "Item Results")

        left_vbox.addWidget(stats_tabs, stretch=1)
        main_hbox.addLayout(left_vbox, stretch=4)

        self.boss_panel_frame = QFrame()
        self.boss_panel_frame.setFixedWidth(260)
        self.boss_panel_frame.setStyleSheet("background-color: #181818; border: 1px solid #232323; border-radius: 6px;")
        panel_layout = QVBoxLayout(self.boss_panel_frame)

        lbl_tray = QLabel("Boss Listing")
        lbl_tray.setStyleSheet("color: #ff9900; font-size: 14px; font-weight: bold; padding: 2px;")
        panel_layout.addWidget(lbl_tray)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background-color: transparent; border: none;")

        self.boss_shelf_layout = QGridLayout()
        self.boss_shelf_layout.setSpacing(6)
        self.boss_shelf_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        tray_widget = QWidget()
        tray_widget.setLayout(self.boss_shelf_layout)
        scroll.setWidget(tray_widget)
        panel_layout.addWidget(scroll)

        meso_frame = QFrame()
        meso_frame.setStyleSheet("background-color: #1c1c1c; border: 1px solid #333333; border-radius: 4px;")
        meso_layout = QVBoxLayout(meso_frame)
        meso_layout.setContentsMargins(10, 8, 10, 8)
        meso_layout.setSpacing(4)
        lbl_meso_title = QLabel("Monthly Crystal Meso")
        lbl_meso_title.setStyleSheet("color: #e67e22; font-size: 12px; font-weight: bold; background: transparent; border: none;")
        meso_layout.addWidget(lbl_meso_title)
        self.lbl_monthly_meso = QLabel("—")
        self.lbl_monthly_meso.setStyleSheet("color: #f0c040; font-size: 15px; font-weight: bold; background: transparent; border: none;")
        meso_layout.addWidget(self.lbl_monthly_meso)
        panel_layout.addWidget(meso_frame)

        main_hbox.addWidget(self.boss_panel_frame, stretch=1)
        self.view_stack.addWidget(page)

    def build_statistics_dashboard_page(self):
        page = QWidget()
        page.setStyleSheet("background-color: #121212;")

        tab_widget = QTabWidget()
        tab_widget.setStyleSheet(
            "QTabWidget::pane { background: #121212; border: none; }"
            "QTabBar::tab { background: #2a2a2a; color: #aaaaaa; padding: 6px 20px; font-size: 13px; }"
            "QTabBar::tab:selected { background: #121212; color: #f0c040; border-bottom: 2px solid #f0c040; }"
        )

        table_style = (
            "QTableWidget { background-color: #1c1c1c; color: #e0e0e0; gridline-color: #2d2d2d;"
            " border: 1px solid #2d2d2d; border-radius: 4px; font-size: 13px; }"
            "QHeaderView::section { background-color: #e67e22; color: white; font-weight: bold;"
            " border: 1px solid #2d2d2d; padding: 5px; font-size: 13px; }"
            "QHeaderView::section:hover { background-color: #d35400; }"
            "QTableWidget::item { padding: 4px; }"
        )

        # ── Tab 1: Meso Income ──────────────────────────────────────────
        meso_scroll = QScrollArea()
        meso_scroll.setWidgetResizable(True)
        meso_scroll.setStyleSheet("background: transparent; border: none;")
        meso_content = QWidget()
        meso_content.setStyleSheet("background-color: #121212;")
        meso_layout = QVBoxLayout(meso_content)
        meso_layout.setContentsMargins(20, 15, 120, 20)  # empty right strip: wheel there scrolls the page, not a table
        meso_layout.setSpacing(20)

        lbl_weekly = QLabel("Weekly Crystal Meso — All Characters (Last 8 Weeks)")
        lbl_weekly.setStyleSheet("color: #e67e22; font-size: 15px; font-weight: bold;")
        meso_layout.addWidget(lbl_weekly)
        self.stats_weekly_chart = MesoBarChart()
        self.stats_weekly_chart.setFixedHeight(180)
        meso_layout.addWidget(self.stats_weekly_chart)
        self.stats_weekly_table = QTableWidget(0, 3)
        self.stats_weekly_table.setHorizontalHeaderLabels(["Week", "Total Crystals (All Chars)", "Total Meso (All Chars)"])
        self.stats_weekly_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_weekly_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_weekly_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.stats_weekly_table.verticalHeader().setVisible(False)
        self.stats_weekly_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.stats_weekly_table.setFixedHeight(220)
        self.stats_weekly_table.setStyleSheet(table_style)
        self._add_table_search(meso_layout, self.stats_weekly_table)
        meso_layout.addWidget(self.stats_weekly_table)

        lbl_monthly = QLabel("Monthly Crystal Meso — All Characters (Last 6 Months)")
        lbl_monthly.setStyleSheet("color: #e67e22; font-size: 15px; font-weight: bold;")
        meso_layout.addWidget(lbl_monthly)
        self.stats_monthly_chart = MesoBarChart()
        self.stats_monthly_chart.setFixedHeight(180)
        meso_layout.addWidget(self.stats_monthly_chart)
        self.stats_monthly_table = QTableWidget(0, 3)
        self.stats_monthly_table.setHorizontalHeaderLabels(["Month", "Total Crystals (All Chars)", "Total Meso (All Chars)"])
        self.stats_monthly_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_monthly_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_monthly_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.stats_monthly_table.verticalHeader().setVisible(False)
        self.stats_monthly_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.stats_monthly_table.setFixedHeight(180)
        self.stats_monthly_table.setStyleSheet(table_style)
        self._add_table_search(meso_layout, self.stats_monthly_table)
        meso_layout.addWidget(self.stats_monthly_table)

        lbl_bm_monthly = QLabel("Monthly Black Mage Meso — All Characters (Last 6 Months)")
        lbl_bm_monthly.setStyleSheet("color: #bf55ec; font-size: 15px; font-weight: bold;")
        meso_layout.addWidget(lbl_bm_monthly)
        self.stats_bm_monthly_chart = MesoBarChart()
        self.stats_bm_monthly_chart.setFixedHeight(180)
        meso_layout.addWidget(self.stats_bm_monthly_chart)
        self.stats_bm_monthly_table = QTableWidget(0, 2)
        self.stats_bm_monthly_table.setHorizontalHeaderLabels(["Month", "Total Meso (All Chars)"])
        self.stats_bm_monthly_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_bm_monthly_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.stats_bm_monthly_table.verticalHeader().setVisible(False)
        self.stats_bm_monthly_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.stats_bm_monthly_table.setFixedHeight(180)
        self.stats_bm_monthly_table.setStyleSheet(table_style)
        self._add_table_search(meso_layout, self.stats_bm_monthly_table)
        meso_layout.addWidget(self.stats_bm_monthly_table)

        meso_scroll.setWidget(meso_content)
        tab_widget.addTab(meso_scroll, "Meso Income")

        # ── Tab 2: Boss Clears ──────────────────────────────────────────
        clears_scroll = QScrollArea()
        clears_scroll.setWidgetResizable(True)
        clears_scroll.setStyleSheet("background: transparent; border: none;")
        clears_content = QWidget()
        clears_content.setStyleSheet("background-color: #121212;")
        clears_layout = QVBoxLayout(clears_content)
        clears_layout.setContentsMargins(20, 15, 120, 20)  # empty right strip: wheel there scrolls the page, not a table
        clears_layout.setSpacing(20)

        lbl_totals = QLabel("Total Boss Clears — All Characters")
        lbl_totals.setStyleSheet("color: #e67e22; font-size: 15px; font-weight: bold;")
        clears_layout.addWidget(lbl_totals)
        self.stats_boss_totals_table = QTableWidget(0, 3)
        self.stats_boss_totals_table.setHorizontalHeaderLabels(["Boss", "Clears", "Items Earned"])
        self.stats_boss_totals_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_boss_totals_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_boss_totals_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.stats_boss_totals_table.verticalHeader().setVisible(False)
        self.stats_boss_totals_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.stats_boss_totals_table.setStyleSheet(table_style)
        self.stats_boss_totals_table.setMinimumHeight(480)
        self.stats_boss_totals_table.setSortingEnabled(True)
        self.stats_boss_totals_table.horizontalHeader().setSectionsClickable(True)
        self._add_table_search(clears_layout, self.stats_boss_totals_table)
        clears_layout.addWidget(self.stats_boss_totals_table)

        lbl_rates = QLabel("Item Drop Rates — All Characters")
        lbl_rates.setStyleSheet("color: #e67e22; font-size: 15px; font-weight: bold;")
        clears_layout.addWidget(lbl_rates)
        stats_filter_widget, self.stats_drop_cat_cbs = self._make_cat_filter_row()
        clears_layout.addWidget(stats_filter_widget)
        self.stats_drop_rates_table = QTableWidget(0, 4)
        self.stats_drop_rates_table.setHorizontalHeaderLabels(["Item", "Boss (Diff)", "Got / Clears", "Rate %"])
        self.stats_drop_rates_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_drop_rates_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_drop_rates_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_drop_rates_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.stats_drop_rates_table.verticalHeader().setVisible(False)
        self.stats_drop_rates_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.stats_drop_rates_table.setStyleSheet(table_style)
        self.stats_drop_rates_table.setMinimumHeight(480)
        self.stats_drop_rates_table.setSortingEnabled(True)
        self.stats_drop_rates_table.horizontalHeader().setSectionsClickable(True)
        self._add_table_search(clears_layout, self.stats_drop_rates_table)
        clears_layout.addWidget(self.stats_drop_rates_table)
        for _cb in self.stats_drop_cat_cbs.values():
            _cb.stateChanged.connect(lambda _: self._apply_drop_filter(self.stats_drop_rates_table, self.stats_drop_cat_cbs))

        lbl_grindstone = QLabel("Grindstone of Life — Converted from Ring Boxes")
        lbl_grindstone.setStyleSheet("color: #66ccff; font-size: 15px; font-weight: bold;")
        clears_layout.addWidget(lbl_grindstone)
        self.stats_grindstone_table = QTableWidget(0, 4)
        self.stats_grindstone_table.setHorizontalHeaderLabels(["Character", "Ring Boxes", "Grindstones", "% Converted"])
        self.stats_grindstone_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.stats_grindstone_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_grindstone_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_grindstone_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.stats_grindstone_table.verticalHeader().setVisible(False)
        self.stats_grindstone_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.stats_grindstone_table.setStyleSheet(table_style)
        self.stats_grindstone_table.setMinimumHeight(360)
        self._add_table_search(clears_layout, self.stats_grindstone_table)
        clears_layout.addWidget(self.stats_grindstone_table)

        clears_scroll.setWidget(clears_content)
        tab_widget.addTab(clears_scroll, "Boss Clears")

        # ── Tab 3: Drop Rate Brackets ───────────────────────────────────
        dr_content = QWidget()
        dr_content.setStyleSheet("background-color: #121212;")
        dr_layout = QVBoxLayout(dr_content)
        dr_layout.setContentsMargins(20, 15, 120, 20)  # empty right strip: wheel there scrolls the page, not a table
        dr_layout.setSpacing(12)
        lbl_dr = QLabel("Item Drop Rates by Character Drop Rate % (brackets of 20)")
        lbl_dr.setStyleSheet("color: #e67e22; font-size: 15px; font-weight: bold;")
        dr_layout.addWidget(lbl_dr)
        hint_dr = QLabel("Each cell: % of clears that dropped the item, for weeks the character's drop rate was in "
                         "that bracket. Change = highest bracket minus lowest bracket, counting only brackets that got at "
                         "least one drop (percentage points). Hover a Change cell to see which two were compared.")
        hint_dr.setStyleSheet("color: #888888; font-size: 11px;")
        hint_dr.setWordWrap(True)
        dr_layout.addWidget(hint_dr)
        self.dr_members_label = QLabel("")
        self.dr_members_label.setStyleSheet("color: #cccccc; font-size: 12px;")
        self.dr_members_label.setWordWrap(True)
        dr_layout.addWidget(self.dr_members_label)
        dr_filter_widget, self.dr_cat_cbs = self._make_cat_filter_row()
        dr_layout.addWidget(dr_filter_widget)

        lbl_per_item = QLabel("Per Item")
        lbl_per_item.setStyleSheet("color: #e67e22; font-size: 14px; font-weight: bold;")
        dr_layout.addWidget(lbl_per_item)
        self.dr_brackets_table = QTableWidget(0, 0)
        self.dr_brackets_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.dr_brackets_table.verticalHeader().setVisible(False)
        self.dr_brackets_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.dr_brackets_table.setStyleSheet(table_style)
        self.dr_brackets_table.horizontalHeader().setSectionsClickable(True)
        self.dr_brackets_table.setMinimumHeight(420)
        self._add_table_search(dr_layout, self.dr_brackets_table)
        dr_layout.addWidget(self.dr_brackets_table, stretch=1)

        self.dr_overall_title = QLabel("Overall Luck by Drop Rate")
        self.dr_overall_title.setStyleSheet("color: #e67e22; font-size: 14px; font-weight: bold; padding-top: 8px;")
        dr_layout.addWidget(self.dr_overall_title)
        hint_overall = QLabel("Uses the same Pitched / Dawn / Brilliant / Others checkboxes as the table above. "
                              "Each bar = actual drops ÷ expected drops in that bracket. Expected uses each item's own "
                              "average drop rate across all brackets, so brackets that farmed different bosses still "
                              "compare fairly. 100% = your average; green above, red below.")
        hint_overall.setStyleSheet("color: #888888; font-size: 11px;")
        hint_overall.setWordWrap(True)
        dr_layout.addWidget(hint_overall)
        self.dr_overall_chart = MesoBarChart(fmt=lambda v: f"{v:.0f}%", ref_line=100)
        self.dr_overall_chart.setFixedHeight(220)
        dr_layout.addWidget(self.dr_overall_chart)
        self.dr_overall_table = QTableWidget(0, 4)
        self.dr_overall_table.setHorizontalHeaderLabels(["Bracket", "Drops", "Expected", "Luck vs average"])
        self.dr_overall_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.dr_overall_table.verticalHeader().setVisible(False)
        self.dr_overall_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.dr_overall_table.setStyleSheet(table_style)
        self._add_table_search(dr_layout, self.dr_overall_table)
        dr_layout.addWidget(self.dr_overall_table)

        lbl_item_cmp = QLabel("Compare a Specific Drop")
        lbl_item_cmp.setStyleSheet("color: #e67e22; font-size: 14px; font-weight: bold; padding-top: 8px;")
        dr_layout.addWidget(lbl_item_cmp)
        hint_item_cmp = QLabel("Pick one item (or one item across all bosses that drop it) and tick the drop-rate "
                               "brackets to compare. Bars = that item's real drop % in each bracket; dashed line = its "
                               "average over the ticked brackets.")
        hint_item_cmp.setStyleSheet("color: #888888; font-size: 11px;")
        hint_item_cmp.setWordWrap(True)
        dr_layout.addWidget(hint_item_cmp)
        self.dr_item_combo = QComboBox()
        self.dr_item_combo.setMinimumWidth(360)
        self.dr_item_combo.setStyleSheet(
            "QComboBox { background-color: #2a2a2a; color: white; border: 1px solid #3a3a3a;"
            " border-radius: 4px; padding: 3px 8px; font-size: 12px; }"
            "QComboBox QAbstractItemView { background-color: #2a2a2a; color: white;"
            " selection-background-color: #3a4a5a; }")
        self.dr_item_combo.currentIndexChanged.connect(lambda _: self._refresh_dr_item())
        item_row = QHBoxLayout()
        lbl_item = QLabel("Item:")
        lbl_item.setStyleSheet("color: #aaaaaa; font-size: 12px;")
        item_row.addWidget(lbl_item)
        item_row.addWidget(self.dr_item_combo)
        item_row.addStretch()
        dr_layout.addLayout(item_row)
        self.dr_bracket_cb_row = QHBoxLayout()
        self.dr_bracket_cb_row.setSpacing(12)
        self._dr_bracket_cbs = {}
        self._dr_unticked_brackets = set()
        dr_layout.addLayout(self.dr_bracket_cb_row)
        self.dr_item_chart = MesoBarChart(fmt=lambda v: f"{v:.1f}%", ref_line=0)
        self.dr_item_chart.setFixedHeight(220)
        dr_layout.addWidget(self.dr_item_chart)
        self.dr_item_table = QTableWidget(0, 5)
        self.dr_item_table.setHorizontalHeaderLabels(["Bracket", "Drops", "Clears", "Drop %", "vs average"])
        self.dr_item_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.dr_item_table.verticalHeader().setVisible(False)
        self.dr_item_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.dr_item_table.setStyleSheet(table_style)
        self._add_table_search(dr_layout, self.dr_item_table)
        dr_layout.addWidget(self.dr_item_table)

        def _on_dr_filter(_):
            self._apply_drop_filter(self.dr_brackets_table, self.dr_cat_cbs)
            self._refresh_dr_overall()
        for _cb in self.dr_cat_cbs.values():
            _cb.stateChanged.connect(_on_dr_filter)
        dr_scroll = QScrollArea()
        dr_scroll.setWidgetResizable(True)
        dr_scroll.setStyleSheet("background: transparent; border: none;")
        dr_scroll.setWidget(dr_content)
        tab_widget.addTab(dr_scroll, "Drop Rate Brackets")

        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(tab_widget)
        self.view_stack.addWidget(page)

    def build_version_history_page(self):
        page = QWidget()
        page.setStyleSheet("background-color: #121212;")

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background: transparent; border: none;")

        content = QWidget()
        content.setStyleSheet("background-color: #121212;")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(30, 20, 30, 30)
        layout.setSpacing(24)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        title = QLabel("Version History")
        title.setStyleSheet("color: #e67e22; font-size: 22px; font-weight: bold;")
        layout.addWidget(title)

        versions = [
            ("v1.46", "2026-12-31", [
                "Flame Calculator: right-click an item to remove it — works on the equip window slots, the Equipped / Other item boxes and the \"what to flame next\" icons.",
                "Removing your equipped item equips your other item for that slot, if you have one (its flame comes with it).",
                "Scan flame goes back to the \"what to flame next\" page after reading, so you see the new order straight away.",
            ]),
            ("v1.45", "2026-12-29", [
                "Flame Calculator: scans find the game windows by themselves — Scan equip window, Scan flame and Full scan look for the in-game window titles, so there's no box to drag. A blue square shows where it's searching, orange what it reads, red if nothing was found. Falls back to your saved area, then to dragging.",
                "Scan flame / Full scan ask you to turn on \"Details\" in the Bonus Stat window when it's off (without it the tier of each line can't be read).",
                "Full scan goes through your items in a fixed order around the equip window (left accessories, Belt, Pocket, Weapon, then the right side) instead of jumping across it.",
                "Weapon base ATT (Magic ATT for mages) is filled in automatically when a scan finds your weapon, from the game data of your class's version.",
                "Gollux items use their real (weaker) flame rules: tiers 1-5 and 1-4 lines, so their odds are much lower and the table shows Tier 1-5.",
                "Characters have a class: pick it when adding one, change it with Edit on the card (the Rename button) or with Job in the Flame Calculator — both stay in step. The class shows under the name.",
                "Flame Calculator shows your class's artwork in the middle of the equip window, and the page grows with the window when maximised.",
            ]),
            ("v1.44", "2026-12-29", [
                "Crystal prices checked against the in-game Intense Power Crystal list: fixed Hard Bellona (4.135B), Normal Bellona (1.7304B), Hard Seren (1,096,562,500), Chaos Guardian Angel Slime (600,578,125) and Normal Lotus (162,562,500). Everything else already matched.",
                "Removed Cygnus, Pink Bean and Hard Hilla from the boss list (your old clears for them stay in the save file).",
            ]),
            ("v1.43", "2026-12-29", [
                "Removed the Item Results and Star Force tabs from the top bar. Your saved item results and Star Force data are kept.",
                "Flame Calculator: accessories (belts, pendants, earrings, face/eye, pocket, medal) now use the official in-game icons from maplestory.io, so the scans recognise them — the full scan could get stuck on Daybreak Pendant before.",
                "Flame Calculator: the equip window uses the new in-game layout — two columns of slots on each side, your character in the middle and Weapon / Secondary / Emblem underneath.",
                "Flame Calculator: the Bonus Stat box is remembered (relative to the MapleStory window), so 📷 Scan flame and ▶ Full scan start right away — 'Change area' to redo it. Medal and Pocket item have a single card like the weapon.",
                "Flame Calculator: '▶ Full scan' — drag a box around the Bonus Stat window once, then put each equipped item in it one by one; a small window shows where you are and it reads every flame by itself. The 'What to flame next' chart is bigger.",
                "Flame Calculator: every class's items — 345 class/weapon icons from maplestory.io (downloaded for your class only), including newer weapons (Chakram, Martial Brace, Celestial Light, Spirit Walker Fan…), and each job's Weapon slot shows its own weapon type.",
                "Flame Calculator: with no slot selected (or clicking the selected slot again) the side panel shows 'What to flame next' — every item you have, equipped ones outlined in orange, sorted by the chance one more flame improves it (Powerful / Eternal / Abyssal). Removed the rating line.",
                "Flame Calculator: shows the flame's total stats under the score (e.g. STR +144 · LUK +42 · All Stats +5%), and adds Abyssal Flames (tiers 5-7 at 63/34/3%, KMS official odds) next to Powerful and Eternal.",
                "Flame Calculator: '📷 Scan flame' — drag a box around an item's Bonus Stat window (Details ON) and it reads the flame lines with Windows' built-in text recognition and fills them in (weapons too — the ATT line needs the weapon's base ATT). The weapon slot has a single card.",
                "Flame Calculator: clicking a slot opens a side panel with two cards — the item you have equipped and another item for that slot. Click a card to edit its flame, see how much better or worse the other one is, and press '⇄ Equip this' to swap them.",
                "Flame Calculator: Lv 250 (Destiny) weapon ATT lines fixed, Dual Blade / Shadower / Cadena count both DEX and STR as secondary, and each flame type now shows the expected score gained per flame (ideas from mafhcow's flame calculator).",
                "Flame Calculator: added Daybreak Pendant, Dominator Pendant, Twilight Mark and the Medal slot (Immortal Legacy, the only medal that can be flamed).",
                "Flame Calculator: '📷 Scan equip window' — drag a box around your in-game Equipment window and it recognises the items by their icons and fills the slots for you. Item icons for your class come from maplestory.io (downloaded once, then cached).",
                "New Flame Calculator tab (based on whackybeanz): pick a character and job, click each slot in the equip window to choose its boss item (levels are fixed), then click your flame lines. It shows your flame score in main stat and the exact chance a Powerful or Eternal Flame beats it.",
            ]),
            ("v1.42", "2026-12-25", [
                "Statistics: every table now has its own search box. Type a boss, item, character, week or month to show only the matching rows. It works together with the Pitched / Dawn / Brilliant / Others checkboxes.",
                "Boss Clears tables are taller again, so you see about 15 rows at once instead of 3.",
                "Statistics tables leave an empty strip on the right: scroll with the mouse there to move the page without scrolling a table.",
                "BossTracker now checks for updates when it opens. If a newer version is out, it asks whether to install it; otherwise you see nothing.",
            ]),
            ("v1.41", "2026-12-18", [
                "New '⟳ Check for updates' button (top right): compares your version with the latest GitHub release and, if there's a newer one, downloads it, closes BossTracker, swaps in the new files and reopens it. Works for both the single exe and the unzipped folder; your saved data is never touched.",
                "Black Mage icon is back to the old one.",
            ]),
            ("v1.40", "2026-12-17", [
                "New boss pictures: every boss now uses its official MapleStory guide portrait, all the same size and style (no more blurry crops or tiny full-body sprites).",
                "Original Sin of Pride icon replaced with a clean version.",
            ]),
            ("v1.39", "2026-12-17", [
                "Boss Info has a new 'Max Force' column: the Arcane / Sacred power needed for the damage cap. Arcane bosses: 1.5× the required ARC deals 1.5× damage. Sacred bosses: required SAC + 50 deals 1.25× damage. Two-phase bosses (e.g. Seren) show it per phase.",
            ]),
            ("v1.38", "2026-12-17", [
                "New 'Boss Info' tab: a card for every boss in the app (most valuable first) showing, per difficulty, the boss level, required Arcane / Sacred power, total HP, 5% of that HP, the 1-person crystal price and the tracked drops (picture + name). The search box at the top filters by boss name or drop name (e.g. 'ring box').",
                "Stats come from the MapleStory Wiki; many HP values are the wiki's estimates. Hover HP / 5% HP / Crystal for the exact number.",
            ]),
            ("v1.37", "2026-12-17", [
                "New boss: Bellona (Easy / Normal / Hard, weekly, one shared clear). Reboot crystals: Easy 1.165B, Normal 1.73B, Hard 4.435B.",
                "Bellona drops: Normal — Grindstone of Life; Hard — Grindstone of Faith, Eternal Armor Box (Limbo), Life Boss Ring Box and the new Brilliant eye accessory Sanguinary Spirit (also added to the Brilliant category and the Star Force tracker).",
            ]),
            ("v1.36", "2026-11-21", [
                "Normal Jupiter can now drop Life Boss Ring Box (already on Hard Jupiter), so it counts in drop rates, statistics and Drop Search.",
            ]),
            ("v1.35", "2026-10-28", [
                "Right-clicking a character card now cycles through 3 states: 1st right-click moves it to CW (meso excluded, stays on the Weekly Tracker), 2nd right-click retires it.",
                "Retired characters (ones you don't run anymore) leave the Weekly Tracker and are shown with the small 'Retired (N)' button under the weekly totals. Their past runs, drops and meso still count in Statistics; they're skipped by 'Complete All', new-week auto-fill and the 'Completed this week' lines. Right-click a retired card to bring it back.",
                "New '🔎 Drop Search' button under the weekly totals: list every logged item drop for all characters or one, filtered by category and/or a specific item, with obtained / logged totals.",
                "New search box on the Weekly Tracker (and Retired tab): type part of a name to show only matching characters.",
            ]),
            ("v1.34", "2026-10-19", [
                "On a character's boss schedule, bosses that don't count toward the weekly crystals (outside your 14 most valuable, by crystal price ÷ party size) now get a small red X in the corner. Hover the icon to see why.",
            ]),
            ("v1.33", "2026-10-10", [
                "Seren now has its own checkmark icon on each character card (next to Black Mage), shown whenever Seren is on that character's schedule this week. Click it to mark Seren done; it resets every week.",
                "'Complete All' and a card's 'Mark Done' also tick Seren off — but only when Seren is run solo (1 person). With 2+ people it stays open until you click the Seren icon yourself.",
                "This week's Seren crystal now counts toward the meso and 'Crystals sold' totals only once its checkmark is ticked — like Black Mage, it counts even before the character is marked Done, and a party Seren that isn't ticked doesn't count yet. Past weeks are unaffected.",
                "Un-marking a character's Done also unticks their Seren when it was the automatic kind (solo, or skip ON); a party Seren you ticked yourself stays ticked.",
                "Party-Seren characters get a 'Skip Seren click' button on their card (or right-click the Seren icon) to skip that manual step for them: Complete All / Mark Done will then tick Seren off even in a party (blue dashed border while it's on). Click 'Undo Seren skip' (or right-click again) to undo.",
                "New 'Compare a Specific Drop' section at the bottom of Statistics → Drop Rate Brackets: pick one item (or one item across all bosses that drop it) and tick which drop-rate brackets to compare — shows that item's real drop % per bracket against its average over the ticked brackets.",
            ]),
            ("v1.32", "2026-10-02", [
                "Each character card now has a 'DR' button to set that character's item drop rate %. It's recorded per week, so raising it later doesn't relabel your earlier drops.",
                "New Statistics → 'Drop Rate Brackets' tab: every item drop is compared across drop-rate brackets of 20 (0-20%, 21-40%, … 341-360%, 361-380% …), with a 'Change' column showing how much the drop rate moves between the lowest and highest bracket that got at least one drop (brackets with 0 drops are skipped; hover the cell to see which two were compared).",
                "The Drop Rate Brackets tab also has an 'Overall Luck by Drop Rate' bar chart: for each bracket, actual drops ÷ expected drops across all items (100% = your average, green above / red below), with a table of the raw drop counts underneath. It follows the Pitched / Dawn / Brilliant / Others filters.",            ]),
            ("v1.31", "2026-09-23", [
                "All five Brilliant items are now consistent everywhere. Immortal Legacy and Original Sin of Pride were missing from the Pitched Items '+ Add Item' list, so only three of the five could be tracked there.",
            ]),
            ("v1.30", "2026-09-23", [
                "Original Sin of Pride is now grouped under Brilliant in the Item Inventory and the drop-rate category filters, instead of falling into Others.",
            ]),
            ("v1.29", "2026-09-23", [
                "Added Hard Jupiter (5,953,000,000 crystal meso), dropping Grindstone of Faith, Eternal Armor Box (Limbo), Life Boss Ring Box and the new Original Sin of Pride. Normal Jupiter is unchanged and still drops Grindstone of Faith only.",
                "Replaced Jupiter's boss icon with its in-game portrait.",
            ]),
            ("v1.28", "2026-09-23", [
                "Added '+ Custom' next to the Item Inventory: add your own item with a name, an image and a tick list of the bosses that drop it — one item can be tied to several bosses. Custom items show up in drop-rate statistics, the boss totals table and the drop-source picker exactly like built-in ones, and can be removed again from the same dialog.",
                "The Eternal gear pieces no longer crowd the Item Inventory — only the two Eternal Armor Boxes are listed. The files are untouched, so icons already placed on a calendar still show.",
                "Removed the white inventory-tile background from DayBreak, Slime Ring, Mitra Rage, Blissful Nightmare, both Eternal Armor Boxes and Life Boss Ring Box.",
            ]),
            ("v1.27", "2026-09-22", [
                "Changing a boss's difficulty or party size, or removing it, in a past week now asks first whether the change applies to that week only or to every week through today. Previously it always silently carried forward. Current and future weeks are unaffected and never ask.",
            ]),
            ("v1.26", "2026-09-15", [
                "Internal cleanup: boss icons and the boss file listing are now cached, so redrawing the calendar does less work.",
            ]),
            ("v1.25", "2026-08-22", [
                "Added an 'Item Scanner' tab: press F9 anywhere (e.g. while hovering an item's tooltip in-game) to capture the screen instantly, without needing to move the mouse off the item first — the old flow required clicking a button, which meant the tooltip was already gone by the time the screenshot happened.",
                "The captured screenshot is auto-scanned for the tooltip's region near the cursor and cropped automatically; when it isn't confident, it falls back to letting you drag a box manually over the (already frozen) screenshot.",
                "Stats (STR/DEX/INT/LUK, All Stats, Max HP, Attack Power, Magic ATT, Defense, Potential, Required Job/Level) are read out with Windows' built-in OCR (no extra installs) and shown in the tab alongside the captured thumbnail and the raw OCR text, since OCR on small game fonts isn't perfect.",
            ]),
            ("v1.24", "2026-08-18", [
                "Added 7 new Star Force items — Eternal Hat, Eternal Top, Eternal Bottom, Eternal Shoulder, Eternal Cape, Eternal Glove, Eternal Boots — with their own extracted icons, selectable from '+ Add Item' with the full existing source/star/log system.",
            ]),
            ("v1.23", "2026-08-16", [
                "Dropping an item into the calendar with no matching boss on that week's roster now grey's it out automatically (ignored / won't count) instead of leaving it as a normal counted drop with no source.",
                "Fixed Black Mage's monthly Crystal Meso total being stuck at 0 (or not updating) on the Statistics dashboard whenever that character's current week hadn't been marked 'Done' yet — checking Black Mage is itself the confirmation, so it no longer waits on an unrelated weekly completion flag.",
                "Right-clicking the Black Mage checkmark on the Overview page now opens an edit dialog to change that month's difficulty/party size, instead of removing the check.",
                "Added a new 'Star Force' tab (top nav, next to Item Results) for tracking pitched items per character: opt-in — pick which characters to track with '+ Add Character', and which items to track per character with '+ Add Item' (choose from known pitched items or add a custom one with an optional custom icon).",
                "Each tracked item shows 5 source counters (Drops, Trace Restoration, Pitched Star Core, Pitched Whispers, Pitched Box — icons pulled from the reference image provided) and a star-level tracker, all with +/- steppers; item names can be renamed in place (e.g. for tracking two copies of the same item).",
                "Added 'Reset' and '→ 22' buttons next to each item's star box to jump straight to 0 or 22 stars.",
                "Adding any of the 5 sources now counts as a destruction (shown as a skull count under the star box) without resetting the star or interrupting the current attempt; right-clicking the star box still logs a full destruction that resets the star to 0.",
                "Added a per-item change log (📜 Log button) grouped by star level — everything logged while sitting at a given star collects under that star's heading, and successfully advancing to the next star seals that heading with its final destruction count and opens a fresh one. Individual log lines can be deleted (e.g. to undo a misclick).",
                "Removed the redundant per-item and per-character Σ total displays on the Star Force tab now that every source addition already counts 1:1 toward the destruction total.",
            ]),
            ("v1.22", "2026-08-16", [
                "Item drop assignment: the boss picker no longer lets the same boss be credited with more than one copy of the same item in the same week — bosses drop out of the list as they're used up, and once every matching boss has already been credited, adding another copy is blocked with a 'No Bosses Left' warning instead of guessing.",
                "When only one boss can still be credited for an item drop, it's now assigned automatically without a confirmation dialog — the dialog only appears when there's an actual choice to make.",
                "Black Mage is no longer draggable from the boss panel. It's now marked done from a checkmark next to each character's name on the Overview page: checking it for the first time ever asks for difficulty and party size, and every time after that it silently reuses whatever was used last time.",
                "Black Mage clears are now capped at once per real calendar month instead of once per week, and each clear remembers exactly which month it belongs to — so a clear made on, say, the 30th and another made on the 1st are tracked as two separate months' clears even when both land in the same displayed week, and both are shown there correctly.",
                "Once checked, Black Mage now only appears in the exact week(s) it was actually cleared (no more placeholder icon sitting in every week), and looks and behaves exactly like any other boss there — left-click cycles difficulty, clicking the party-size number edits it, right-click removes it.",
                "Black Mage's monthly Crystal Meso total on the Statistics dashboard is now computed from each clear's own tagged month instead of inferring the month from the storage week's Thursday, fixing incorrect attribution near month boundaries.",
            ]),
            ("v1.21", "2026-08-04", [
                "The Overview calendar's item-drop cells now wrap extra icons onto a new lane underneath instead of squeezing them all into one row as more items are added to a week.",
                "Hovering a boss in the Boss Listing drag-and-drop panel now shows a tooltip with its crystal meso value for every difficulty tier.",
            ]),
            ("v1.20", "2026-07-26", [
                "The 'Completed this week: X/Y characters' counter on the Overview page now also shows the total Crystal Meso earned so far from the characters already marked Done this week.",
                "Meso-excluded (greyed) characters no longer count toward the main 'Completed this week' line — they now get their own 'CW Completed this week: X/Y' line underneath, with its own Meso total, shown only when at least one character is meso-excluded.",
                "Fixed a bug where toggling a character's meso-exclusion twice in the same week (grey it, then un-grey it) could leave it stuck reading as excluded, because the exclusion history lookup picked the first same-week entry instead of the most recent one.",
                "Added a 'Target' field to each Item Results upgrade row, to the right of Result — freed up the space for it by shrinking the oversized Upgrade Type text box.",
                "Tasks and Item Results now record the exact time (not just the date) an entry was Opened/Closed, so 'Sort by Date' orders same-day entries by earliest-to-latest instead of leaving them in an arbitrary order.",
                "Fixed the Tasks and Item Results rows so the Opened/Closed label no longer sits behind a large stretched gap — the extra space is now reserved right before the action buttons instead.",
                "Added an optional 🔗 link button on every character task row: link a task to one of that same character's Item Results upgrades (Item → Upgrade Type), and checking either one off now completes both. Linking is entirely optional, always same-character only, and can be toggled off any time. General (character-less) tasks don't get a link button, since there's no owning character to restrict the link to.",
                "The linked-item text shown on a linked task row is now clickable — it jumps straight to the global Item Results page (Uncompleted or Completed, whichever the upgrade currently belongs to), instead of the character's Boss Schedule view.",
                "Added Jupiter as a trackable boss (Normal difficulty, Grindstone of Faith drop).",
            ]),
            ("v1.19", "2026-07-10", [
                "Hovering a character card now shows the real projected Crystal Meso for the current week based on the bosses already checked off, instead of showing 0 until 'Mark Done' is clicked.",
                "The 'Crystal Meso' row in a character's Boss Schedule view now shows an italic 'Estimated: X' figure for the current/future week until it's marked Done, then switches to the locked-in total.",
                "Tasks and Item Results now record an 'Opened' date when created and a 'Closed' date when checked off (cleared again if unchecked), shown as a small label on each row — in both the per-character tabs and the global Tasks / Item Results pages.",
                "Any existing Tasks or Item Results that didn't have dates yet were backfilled with today's date.",
                "Fixed a bug in the Item Results tab where clicking anywhere on the item description text (not just the checkbox) would toggle it complete.",
            ]),
            ("v1.18", "2026-07-10", [
                "Added a 'Complete All' button on the Overview page that marks every character as done for the current week in one click, plus a live 'Completed this week: X/Y characters' counter under the header.",
                "Each week column in a character's Boss Schedule view now has its own 'Mark Done' button, so past weeks that were missed can be marked (or unmarked) complete — this was previously locked to only the real current week.",
                "Future weeks can no longer be marked complete — the per-week 'Mark Done' button is disabled (with a tooltip) for any week after the current one.",
                "Added a new 'Item Results' tab (both a global page next to Tasks, and a per-character tab next to Tasks in the Boss Schedule view) for logging item upgrade attempts with Item, Upgrade Type, Amount, and Result fields.",
                "Item Results entries have a checkbox and are split into 'Uncompleted' / 'Completed' tabs, mirroring the Tasks feature.",
                "The Amount field in the Item Results dialog is a directly-editable number box plus a separate 'Add' button to bump it, instead of spinner arrows.",
                "Life Boss Ring Box now has a special 2-state left-click toggle in the Weekly Tracker calendar: plain icon, or the icon stamped with a small Grindstone of Life badge to mark it as converted — instead of the normal 3-state cycle.",
                "Added Grindstone of Life stats: a 'Ring Boxes / Grindstones / % Converted' label on each character's Boss Totals tab, and a matching table (per character plus an all-characters Total row) at the bottom of the Statistics → Boss Clears tab.",
            ]),
            ("v1.17", "2026-07-01", [
                "The 'Boss Listing' drag-and-drop panel (used to drag bosses onto the calendar) is now split into two groups instead of one long list.",
                "Bosses worth 200m or more crystal meso (at their highest difficulty) are listed first; bosses worth less than 200m are grouped under a 'Lower Price Bosses' divider below.",
            ]),
            ("v1.16", "2026-06-29", [
                "Meso and crystal counts for the current week (and any future week) are now 0 until the character is marked as Done.",
                "Clicking 'Mark Done' on a character card locks in their meso and crystal totals for that week in all statistics views.",
                "Past weeks are unaffected — they continue to count all configured bosses as before.",
            ]),
            ("v1.15", "2026-06-29", [
                "Crystal counts in all statistics tables now exclude meso-excluded (greyed) characters, matching meso totals.",
                "Exclusion is now tracked per-week: when you grey a character, only weeks from that point forward stop counting. Ungreying later resumes counting from that week onward.",
                "All stat sections (weekly meso, weekly crystals, monthly meso, monthly crystals, Black Mage monthly) respect the per-week exclusion history.",
            ]),
            ("v1.14", "2026-06-29", [
                "Black Mage is no longer counted in the Weekly Crystal Meso totals (weekly chart, table, hover preview, and boss schedule meso row).",
                "Added a new 'Monthly Black Mage Meso' section at the bottom of the Meso Income statistics tab.",
                "The new section shows a bar chart and table of Black Mage crystal meso grouped by month (last 6 months), across all non-excluded characters.",
            ]),
            ("v1.13", "2026-06-28", [
                "Character cards in the Overview now only show the task summary label when there are open (undone) tasks.",
                "If all tasks are completed or a character has no tasks, the label is hidden entirely.",
            ]),
            ("v1.12", "2026-06-28", [
                "Marking a character as done now pushes them to the bottom of the Overview, while undone characters stay on top.",
                "Within each group (undone / done), the original character order is preserved.",
                "Unmarking a character instantly moves them back up to the undone section.",
            ]),
            ("v1.11", "2026-06-25", [
                "Tasks now support editing: a ✎ button on each row opens a pre-filled text dialog.",
                "Tasks can be reordered with ▲ / ▼ arrow buttons on each row (moves within the same To Do or Completed group).",
                "Tasks can also be reordered by dragging the ⠿ handle up or down with the mouse.",
                "Added a General Tasks section at the top of the global Tasks page. These tasks are not tied to any character and support the same add, check, edit, move, and drag functionality.",
                "Clicking a character's name/header in the global Tasks page navigates directly to that character's boss schedule view.",
                "Character task rows in the global Tasks page now also have ▲ ▼ ✎ × buttons, matching the individual character tab.",
                "The General Tasks section now hides automatically in each tab when that tab has no general tasks to show.",
                "Fixed a bug where tasks would drift further down the page each time a task was checked or unchecked.",
                "Added a '+ Add Character Task' button in the global Tasks page that lets you pick a character from a dropdown and add a task to them.",
                "Each character's task section in the global Tasks page now has an inline '+ Add Task' link at the bottom for quick task entry without leaving the page.",
            ]),
            ("v1.10", "2026-06-25", [
                "Hovering over a dropped item in the Weekly Tracker now shows which boss it came from.",
                "The tooltip displays the boss name and difficulty (e.g. 'From: Zakum (Hard)') when a source was recorded.",
                "Items dropped from a single matching boss are attributed automatically; multi-boss items show the boss chosen at drop time.",
            ]),
            ("v1.9", "2026-06-25", [
                "Fixed crash that occurred when adding a task or entering a character's boss schedule view with existing tasks.",
                "Per-character Tasks tab now has two sub-tabs: 'To Do' (uncompleted) and 'Completed'. Checking a task moves it to Completed instantly; unchecking moves it back.",
                "The global Tasks page (top nav) also uses To Do / Completed tabs. Each tab groups tasks by character and shows a placeholder when empty.",
                "Renamed the top-nav tab from 'All Tasks' to 'Tasks' and moved it before 'Version History' in the navigation bar.",
                "Delete (×) button appears inline on each task row in both the character view and the global Tasks page.",
            ]),
            ("v1.8", "2026-06-25", [
                "Added per-character task lists. Inside a character's boss schedule view, a new 'Tasks' tab appears after 'Drop Rates'.",
                "Click '+ Add Task' to create a task for that character. Check the checkbox to mark it done; uncheck to undo.",
                "Click 'Delete Selected' to remove the highlighted task.",
                "Task completion progress (e.g. '2/5 tasks') is shown on each character card in the Weekly Tracker overview.",
                "Added a new global 'All Tasks' tab in the top navigation bar. It lists every character's tasks with checkboxes — tasks can be toggled from here without entering a character's schedule view.",
                "The character header in All Tasks turns green when all tasks for that character are complete.",
                "Task data is saved across sessions and cleaned up automatically when a character is deleted.",
            ]),
            ("v1.7", "2026-06-25", [
                "Added per-character weekly completion mark ('Mark Done' / '✓ Done' button) on each character card in the Overview.",
                "Click 'Mark Done' to mark a character as completed for the current week — the button turns green and shows '✓ Done'.",
                "Click again to unmark. Marks are week-keyed and automatically disappear at the start of each new week.",
                "Completion marks are saved across sessions and restored on app launch.",
            ]),
            ("v1.6", "2026-06-21", [
                "Right-click a character card in the Overview to toggle meso exclusion.",
                "Excluded characters are greyed out and labelled 'meso excluded' on their card.",
                "Their meso income is removed from all Statistics totals (weekly and monthly meso charts and tables).",
                "Boss clears, crystal counts, item drops, and drop rates still count normally for excluded characters.",
                "Toggle is persistent across sessions. Right-click again to re-include the character.",
                "Drag-and-drop character reordering: hold and drag a character card onto another to move it to that position.",
            ]),
            ("v1.5", "2026-06-21", [
                "Boss Totals and Drop Rates tables in the character boss schedule view now expand to fill available vertical space instead of being capped at a fixed height.",
                "Boss Clears and Item Drop Rates tables in the Statistics dashboard no longer have fixed heights — they grow to show all rows, with the tab's scroll area handling overflow.",
            ]),
            ("v1.4", "2026-06-21", [
                "Added sortable column headers to the Boss Clears and Drop Rates tables in the Statistics dashboard.",
                "Added sortable column headers to the Boss Totals and Drop Rates tabs inside the character boss schedule view.",
                "Boss column sorts alphabetically (A→Z / Z→A). Clears and Rate % columns sort numerically (high→low / low→high). Click a header once to sort ascending, again to sort descending.",
                "Added category filter checkboxes (Pitched, Dawn, Brilliant, Others) above the Item Drop Rates table in both the Statistics dashboard and the character boss schedule view.",
                "Unchecking a category instantly hides those items from the drop rates table; filter state persists across data refreshes.",
            ]),
            ("v1.3", "2026-06-20", [
                "Fixed Eternal Armor Box (Kalos) and Eternal Armor Box (Limbo) not triggering the boss picker dialog when dragged onto a week cell.",
                "Root cause: asset filenames were missing a space before the parenthesis (e.g. 'Eternal Armor Box(kalos).png') causing a mismatch with BOSS_DROPS entries ('Eternal Armor Box (Kalos)'). No boss was ever matched so the dialog was skipped.",
                "Renamed both files in assets/ and dist/assets/ to include the space, aligning them with BOSS_DROPS.",
            ]),
            ("v1.2", "2026-06-18", [
                "Added Version History tab.",
                "Added label font size control (−/+ buttons) in the top bar — adjustable from 8px to 24px, default 11px.",
                "Font size preference is saved and restored between sessions.",
                "Fixed syntax error in Chaos difficulty stylesheet (stray token and typo in 'transparent').",
                "Added Malefic Star boss (Normal / Hard) with placeholder meso values.",
                "Malefic Star Normal drops: Grindstone of Life.",
                "Malefic Star Hard drops: Grindstone of Faith, Eternal Armor Box (Kalos), Life Boss Ring Box, Blissful Nightmare.",
                "Added item category divisions in the Item Inventory panel: Pitched, Dawn, Brilliant, Others.",
                "Updated Limbo Hard drops to include Whisper of the Source.",
            ]),
            ("v1.1", "2025-?-?", [
                "Fixed translucent visual treatment for inherited (rolling rollover) timeline entries.",
                "Rewrote boss state resolution engine as non-recursive chronological timeline scan.",
                "Monthly boss (Black Mage) now correctly inherits only from the most recent monthly week.",
            ]),
            ("v1.0", "2025-?-?", [
                "Initial release.",
                "Weekly boss drop tracker with drag-and-drop item inventory.",
                "Character profiles with rename, delete, and reorder support.",
                "Boss schedule page with difficulty and party size per week.",
                "Statistics dashboard with meso income charts and boss clear history.",
                "Auto-population of boss schedule from previous week on app startup.",
            ]),
        ]

        entry_style = "background-color: #1a1a1a; border: 1px solid #2a2a2a; border-radius: 6px;"

        for ver, rel_date, changes in versions:
            entry = QFrame()
            entry.setStyleSheet(entry_style)
            entry_layout = QVBoxLayout(entry)
            entry_layout.setContentsMargins(16, 12, 16, 14)
            entry_layout.setSpacing(6)

            header_row = QHBoxLayout()
            ver_lbl = QLabel(ver)
            ver_lbl.setStyleSheet("color: #f0c040; font-size: 16px; font-weight: bold; background: transparent; border: none;")
            header_row.addWidget(ver_lbl)
            date_lbl = QLabel(rel_date)
            date_lbl.setStyleSheet("color: #555555; font-size: 12px; background: transparent; border: none;")
            header_row.addWidget(date_lbl)
            header_row.addStretch()
            entry_layout.addLayout(header_row)

            sep = QFrame()
            sep.setFrameShape(QFrame.Shape.HLine)
            sep.setStyleSheet("background-color: #2a2a2a; border: none;")
            sep.setFixedHeight(1)
            entry_layout.addWidget(sep)

            for change in changes:
                lbl = QLabel(f"• {change}")
                lbl.setStyleSheet("color: #cccccc; font-size: 13px; background: transparent; border: none;")
                lbl.setWordWrap(True)
                entry_layout.addWidget(lbl)

            layout.addWidget(entry)

        layout.addStretch()
        scroll.setWidget(content)

        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)
        self.view_stack.addWidget(page)

    # ==========================================
    # FIXED PERSISTENT TIMELINE EVALUATION ENGINE (NON-RECURSIVE)
    # ==========================================
    def resolve_boss_state_at_week(self, char_id, target_week_str, boss_image_path):
        """(state, inherited) for this boss on this week: the explicit stamp if there is one,
        else the most recent earlier stamp (inherited), else None. Week keys are ISO dates, so
        plain string comparison orders them correctly."""
        _cache_key = (char_id, target_week_str, boss_image_path)
        if _cache_key in self._resolve_cache:
            return self._resolve_cache[_cache_key]
        result = self._resolve_cache[_cache_key] = self._resolve_uncached(char_id, target_week_str, boss_image_path)
        return result

    def _resolve_uncached(self, char_id, target_week_str, boss_image_path):
        for b in self.saved_boss_clears.get((char_id, target_week_str), []):
            if b["path"] == boss_image_path:
                return b, False

        # Monthly bosses (e.g. Black Mage) are marked done once per run, on whichever exact
        # week the user checks it off — they never roll forward into other weeks.
        # Future weeks never inherit either — bosses must be manually added each week.
        fname_key = os.path.splitext(os.path.basename(boss_image_path))[0].lower()
        if fname_key in MONTHLY_BOSSES or target_week_str > self.actual_current_week_key:
            return None, False

        best_wk, best = None, None
        for (c, wk), stored_list in self.saved_boss_clears.items():
            if c != char_id or wk >= target_week_str or (best_wk is not None and wk < best_wk):
                continue
            for b in stored_list:
                if b["path"] == boss_image_path:
                    best_wk, best = wk, b
                    break

        if best is not None and not best.get("is_deleted_marker", False):
            return best, True
        return None, False

    def _today_str(self):
        return datetime.now().strftime("%Y-%m-%d %H:%M")

    def _fmt_dt_short(self, s):
        if not s:
            return s
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(s, fmt)
            except ValueError:
                continue
            return dt.strftime("%b %d, %H:%M") if fmt == "%Y-%m-%d %H:%M" else dt.strftime("%b %d")
        return s

    def _sync_linked_upgrade_from_task(self, task, done):
        """When a task with an optional Item Result link is checked/unchecked, mirror the state onto the linked upgrade."""
        link = task.get("linked")
        if not link:
            return
        upg = self._upgrade_at(link.get("char_id"), link.get("item_idx", -1), link.get("upg_idx", -1))
        if upg is None:
            return
        upg["done"] = done
        upg["closed"] = self._today_str() if done else None

    def _sync_linked_tasks_from_upgrade(self, char_id, item_idx, upg_idx, done):
        """When an Item Result upgrade is checked/unchecked, mirror the state onto any task linked to it."""
        for tasks in list(self.char_tasks.values()) + [self.global_tasks]:
            for task in tasks:
                link = task.get("linked")
                if (link and link.get("char_id") == char_id
                        and link.get("item_idx") == item_idx and link.get("upg_idx") == upg_idx):
                    task["done"] = done
                    task["closed"] = self._today_str() if done else None

    def _clear_or_shift_task_links(self, char_id, item_idx, upg_idx=None):
        """Keep task links valid after an Item Result upgrade (or whole item) is deleted."""
        for tasks in list(self.char_tasks.values()) + [self.global_tasks]:
            for task in tasks:
                link = task.get("linked")
                if not link or link.get("char_id") != char_id:
                    continue
                if upg_idx is None:
                    if link["item_idx"] == item_idx:
                        task["linked"] = None
                    elif link["item_idx"] > item_idx:
                        link["item_idx"] -= 1
                else:
                    if link["item_idx"] != item_idx:
                        continue
                    if link["upg_idx"] == upg_idx:
                        task["linked"] = None
                    elif link["upg_idx"] > upg_idx:
                        link["upg_idx"] -= 1

    def _prompt_pick_item_upgrade_link(self, default_char_id):
        """Item -> Upgrade Type picker within a single (fixed) character's Item Results. Returns
        {"char_id","item_idx","upg_idx"} or None if cancelled. Tasks can only link within their own character."""
        char = next((c for c in self.characters if c["id"] == default_char_id), None)
        if char is None:
            return None
        entries = self.char_item_results.get(char["id"], [])
        if not entries:
            QMessageBox.information(self, "No Item Results", f"{char['name']} has no item results yet.")
            return None
        item_labels = [e.get("item", "") for e in entries]
        item_name, ok = QInputDialog.getItem(self, "Link Task", "Item:", item_labels, 0, False)
        if not ok:
            return None
        item_idx = item_labels.index(item_name)
        upgrades = entries[item_idx].get("upgrades", [])
        if not upgrades:
            QMessageBox.information(self, "No Upgrades", f"{item_name} has no upgrade types yet.")
            return None
        upg_labels = [u.get("upgrade_type") or f"Upgrade {i + 1}" for i, u in enumerate(upgrades)]
        upg_name, ok = QInputDialog.getItem(self, "Link Task", "Upgrade Type:", upg_labels, 0, False)
        if not ok:
            return None
        upg_idx = upg_labels.index(upg_name)
        return {"char_id": char["id"], "item_idx": item_idx, "upg_idx": upg_idx}

    def _sort_indexed(self, indexed_items, mode, name_key, date_key="opened"):
        if mode == "name":
            return sorted(indexed_items, key=lambda p: (p[1].get(name_key) or "").lower())
        if mode == "date":
            return sorted(indexed_items, key=lambda p: p[1].get(date_key) or "")
        return list(indexed_items)

    def _make_sort_combo(self, current_mode, on_change):
        combo = QComboBox()
        combo.addItem("Manual Order", "manual")
        combo.addItem("Sort by Date", "date")
        combo.addItem("Sort by Name", "name")
        combo.setCurrentIndex({"manual": 0, "date": 1, "name": 2}.get(current_mode, 0))
        combo.setStyleSheet(
            "QComboBox { background-color: #2a2a2a; color: white; border: 1px solid #3a3a3a;"
            " border-radius: 4px; padding: 3px 8px; font-size: 11px; }"
            "QComboBox QAbstractItemView { background-color: #2a2a2a; color: white;"
            " selection-background-color: #3a4a5a; }")
        combo.currentIndexChanged.connect(lambda i: on_change(combo.itemData(i)))
        return combo

    def _sync_sort_combo(self, combo, mode):
        if combo is None:
            return
        combo.blockSignals(True)
        combo.setCurrentIndex({"manual": 0, "date": 1, "name": 2}.get(mode, 0))
        combo.blockSignals(False)

    def _set_tasks_sort_mode(self, mode):
        if mode == self.tasks_sort_mode:
            return
        self.tasks_sort_mode = mode
        self._sync_sort_combo(getattr(self, '_char_tasks_sort_combo', None), mode)
        self._sync_sort_combo(getattr(self, '_global_tasks_sort_combo', None), mode)
        self._refresh_char_tasks_tab()
        if hasattr(self, '_all_todo_layout'):
            self.update_all_tasks_page()

    def _set_item_results_sort_mode(self, mode):
        if mode == self.item_results_sort_mode:
            return
        self.item_results_sort_mode = mode
        self._sync_sort_combo(getattr(self, '_char_items_sort_combo', None), mode)
        self._sync_sort_combo(getattr(self, '_global_items_sort_combo', None), mode)
        self._refresh_char_item_results_tab()
        if hasattr(self, '_all_item_results_todo_layout'):
            self.update_item_results_page()

    def _recent_months(self, n=6):
        """(year, month) for the last n calendar months, oldest first, ending with the current one."""
        base = self.actual_current_thursday.year * 12 + self.actual_current_thursday.month - 1
        return [((base - i) // 12, (base - i) % 12 + 1) for i in range(n - 1, -1, -1)]

    def _month_week_keys(self, year, month):
        """Week keys for every Thursday in this month that isn't in the future."""
        first = date(year, month, 1)
        thu = first + timedelta(days=(3 - first.weekday()) % 7)
        keys = []
        while thu.month == month and thu <= self.actual_current_thursday:
            keys.append(thu.strftime("%Y-%m-%d"))
            thu += timedelta(days=7)
        return keys

    def _refresh_meso_history(self):
        if self.selected_char_id is None:
            return
        self.meso_chart.set_data([
            (date(y, m, 1).strftime("%b"), self.calculate_monthly_crystal_meso(self.selected_char_id, y, m))
            for y, m in self._recent_months()
        ])

    def _count_ring_box_stats(self, char_id=None):
        """Returns (ring_boxes_obtained, converted_to_grindstone) for one character, or all if char_id is None."""
        boxes = 0
        grindstones = 0
        for (cid, wkey), items in self.saved_item_drops.items():
            if char_id is not None and cid != char_id:
                continue
            for it in items:
                stem = os.path.splitext(os.path.basename(it["path"]))[0].lower()
                if stem in SPECIAL_ITEM_OVERLAYS:
                    boxes += 1
                    if it.get("converted", False):
                        grindstones += 1
        return boxes, grindstones

    def _tally_boss_clears(self, char_ids, bucket_of=None):
        """Walk every week from each boss's first stamp through today. Returns
        (boss_counts, boss_items, rates):
          boss_counts[(display, key, diff)] = clears
          boss_items[(display, key, diff)][item_stem] = copies obtained (state 0 only)
          rates[(item_display, "Display (Diff)")] = (weeks_obtained, clears)
        With bucket_of(cid, wkey) -> bucket, rates keys gain a third element (the bucket)
        and weeks where it returns None are skipped."""
        boss_counts, boss_items, rates = {}, {}, {}
        for cid in char_ids:
            first_week = {}
            for (c, wkey), boss_list in self.saved_boss_clears.items():
                if c != cid:
                    continue
                for b in boss_list:
                    if wkey < first_week.get(b["path"], "9"):
                        first_week[b["path"]] = wkey
            for path, key, raw in _boss_files():
                start = first_week.get(path)
                if start is None:
                    continue
                cursor = datetime.strptime(start, "%Y-%m-%d").date()
                while cursor <= self.actual_current_thursday:
                    wkey = cursor.strftime("%Y-%m-%d")
                    cursor += timedelta(days=7)
                    state, _ = self.resolve_boss_state_at_week(cid, wkey, path)
                    if not state or state.get("is_deleted_marker", False):
                        continue
                    extra = ()
                    if bucket_of is not None:
                        bucket = bucket_of(cid, wkey)
                        if bucket is None:
                            continue
                        extra = (bucket,)
                    diff = state.get("difficulty", "Normal")
                    bkey = (raw, key, diff)
                    boss_counts[bkey] = boss_counts.get(bkey, 0) + 1
                    possible = {d.lower(): d for d in BOSS_DROPS.get((key, diff), [])}
                    if not possible:
                        continue
                    this_boss_key = f"{key}|{diff}"
                    obtained = set()
                    for it in self.saved_item_drops.get((cid, wkey), []):
                        s = _item_state(it)
                        if s == 2:
                            continue
                        stem = os.path.splitext(os.path.basename(it["path"]))[0].lower()
                        if stem in possible and it.get("boss_key") in (None, this_boss_key):
                            obtained.add(stem)
                            if s == 0:
                                bi = boss_items.setdefault(bkey, {})
                                bi[stem] = bi.get(stem, 0) + 1
                    label = f"{raw} ({diff})"
                    for stem, display in possible.items():
                        rk = (display, label) + extra
                        ob, cl = rates.get(rk, (0, 0))
                        rates[rk] = (ob + (stem in obtained), cl + 1)
        return boss_counts, boss_items, rates

    def _fill_drop_rate_brackets(self):
        """Rows = item drop, columns = drop-rate brackets, cell = rate % in that bracket."""
        def bucket_of(cid, wkey):
            rate = self._drop_rate_at_week(cid, wkey)
            return None if rate is None else self._drop_rate_bracket(rate)

        _, _, rates = self._tally_boss_clears([c["id"] for c in self.characters], bucket_of)
        brackets = sorted({k[2] for k in rates})
        self._dr_rates, self._dr_brackets = rates, brackets
        self._refresh_dr_overall()
        self._rebuild_dr_item_controls()

        members = {}
        for c in self.characters:
            rate = self._drop_rate_at_week(c["id"], self.actual_current_week_key)
            if rate is not None:
                members.setdefault(self._drop_rate_bracket(rate), []).append(f"{c['name']} ({rate}%)")
        lines = [f"<b>{b[1]}</b>: {', '.join(members.get(b, [])) or '(none now)'}" for b in brackets]
        unset = [c["name"] for c in self.characters if c["id"] not in self.char_drop_rate_history]
        if unset:
            lines.append(f"<span style='color:#666666'>No drop rate set (not counted): {', '.join(unset)}</span>")
        self.dr_members_label.setText("<br>".join(lines) if lines else
                                      "Set a drop rate on a character card (DR button) to see brackets here.")

        table = self.dr_brackets_table
        table.setSortingEnabled(False)
        table.clear()
        table.setRowCount(0)
        table.setColumnCount(len(brackets) + 3)
        table.setHorizontalHeaderLabels(["Item", "Boss (Diff)"] + [b[1] for b in brackets] + ["Change"])
        for row_key in sorted({k[:2] for k in rates}):
            row = table.rowCount()
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(row_key[0]))
            table.setItem(row, 1, QTableWidgetItem(row_key[1]))
            with_drops = []  # (pct, bracket label) — brackets with 0 drops don't count toward Change
            for col, b in enumerate(brackets, start=2):
                ob, cl = rates.get(row_key + (b,), (0, 0))
                if cl:
                    pct = ob / cl * 100
                    if ob:
                        with_drops.append((pct, b[1]))
                    table.setItem(row, col, _NumItem(pct, f"{pct:.1f}%  ({ob}/{cl})"))
                else:
                    table.setItem(row, col, _NumItem(-1.0, "—"))
            if len(with_drops) >= 2:
                (lo_pct, lo_lbl), (hi_pct, hi_lbl) = with_drops[0], with_drops[-1]
                delta = hi_pct - lo_pct
                cell = _NumItem(delta, f"{delta:+.1f} pts")
                cell.setForeground(QColor("#2ecc71" if delta > 0 else "#ff6666" if delta < 0 else "#aaaaaa"))
                cell.setToolTip(f"{hi_lbl}: {hi_pct:.1f}%  vs  {lo_lbl}: {lo_pct:.1f}%")
            else:
                cell = _NumItem(-1000.0, "—")
                cell.setToolTip("Needs at least 2 brackets that actually got a drop")
            table.setItem(row, len(brackets) + 2, cell)
        table.setSortingEnabled(True)
        self._apply_drop_filter(table, self.dr_cat_cbs)

    @staticmethod
    def _drop_rate_luck(rates, brackets, include_item=lambda name: True):
        """Observed vs expected drops per bracket. Expected = clears in that bracket × the item's
        own average rate across all brackets, summed over items. Returns
        [(bracket, drops, expected)] for brackets with expected > 0."""
        item_totals = {}
        for (item, boss, _b), (ob, cl) in rates.items():
            if include_item(item):
                o, c = item_totals.get((item, boss), (0, 0))
                item_totals[(item, boss)] = (o + ob, c + cl)
        drops, expected = {}, {}
        for (item, boss, b), (ob, cl) in rates.items():
            if (item, boss) not in item_totals:
                continue
            tot_ob, tot_cl = item_totals[(item, boss)]
            drops[b] = drops.get(b, 0) + ob
            expected[b] = expected.get(b, 0.0) + cl * tot_ob / tot_cl
        return [(b, drops[b], expected[b]) for b in brackets if expected.get(b, 0) > 0]

    def _rebuild_dr_item_controls(self):
        """Refill the item dropdown and bracket checkboxes from the latest tally, keeping the
        user's current item choice and unticked brackets."""
        by_item = {}
        for item, boss, _b in self._dr_rates:
            by_item.setdefault(item, set()).add(boss)
        combo = self.dr_item_combo
        prev = combo.currentText()
        combo.blockSignals(True)
        combo.clear()
        for item in sorted(by_item):
            bosses = sorted(by_item[item])
            if len(bosses) > 1:
                combo.addItem(f"{item} — all bosses", (item, None))
            for boss in bosses:
                combo.addItem(f"{item} — {boss}", (item, boss))
        idx = combo.findText(prev) if prev else -1
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.blockSignals(False)

        while self.dr_bracket_cb_row.count():
            w = self.dr_bracket_cb_row.takeAt(0).widget()
            if w:
                w.deleteLater()
        lbl = QLabel("Brackets:")
        lbl.setStyleSheet("color: #aaaaaa; font-size: 12px;")
        self.dr_bracket_cb_row.addWidget(lbl)
        self._dr_bracket_cbs = {}
        for b in self._dr_brackets:
            cb = QCheckBox(b[1])
            cb.setChecked(b[1] not in self._dr_unticked_brackets)
            cb.setStyleSheet("QCheckBox { color: #cccccc; font-size: 12px; background: transparent; }")
            cb.stateChanged.connect(lambda state, lbl_=b[1]: self._on_dr_bracket_toggled(lbl_, state))
            self.dr_bracket_cb_row.addWidget(cb)
            self._dr_bracket_cbs[b] = cb
        self.dr_bracket_cb_row.addStretch()
        self._refresh_dr_item()

    def _on_dr_bracket_toggled(self, label, state):
        (self._dr_unticked_brackets.discard if state else self._dr_unticked_brackets.add)(label)
        self._refresh_dr_item()

    def _refresh_dr_item(self):
        choice = self.dr_item_combo.currentData()
        rows = []
        if choice is not None:
            item, boss = choice
            for b in self._dr_brackets:
                cb = self._dr_bracket_cbs.get(b)
                if cb is None or not cb.isChecked():
                    continue
                ob = cl = 0
                for (it, bs, bk), (o, c) in self._dr_rates.items():
                    if it == item and bk == b and (boss is None or bs == boss):
                        ob += o
                        cl += c
                if cl:
                    rows.append((b[1], ob, cl))
        tot_ob, tot_cl = sum(r[1] for r in rows), sum(r[2] for r in rows)
        avg = tot_ob / tot_cl * 100 if tot_cl else 0
        self.dr_item_chart.set_ref_line(avg if rows else None)
        self.dr_item_chart.set_data([(lbl, ob / cl * 100) for lbl, ob, cl in rows])
        t = self.dr_item_table
        t.setRowCount(0)
        for lbl, ob, cl in rows:
            pct = ob / cl * 100
            r = t.rowCount()
            t.insertRow(r)
            t.setItem(r, 0, QTableWidgetItem(lbl))
            t.setItem(r, 1, QTableWidgetItem(str(ob)))
            t.setItem(r, 2, QTableWidgetItem(str(cl)))
            t.setItem(r, 3, QTableWidgetItem(f"{pct:.1f}%"))
            diff = QTableWidgetItem(f"{pct - avg:+.1f} pts")
            diff.setForeground(QColor("#2ecc71" if pct >= avg else "#ff6666"))
            t.setItem(r, 4, diff)
        t.setFixedHeight(t.horizontalHeader().sizeHint().height()
                         + sum(t.rowHeight(r) for r in range(t.rowCount())) + 6)

    def _refresh_dr_overall(self):
        visible = {cat for cat, cb in self.dr_cat_cbs.items() if cb.isChecked()}
        shown = [cat for cat, _c, _n in ITEM_CATEGORIES if cat in visible]
        self.dr_overall_title.setText("Overall Luck by Drop Rate — " + (
            "all items" if len(shown) == len(ITEM_CATEGORIES) else " + ".join(shown) or "nothing selected"))
        rows = self._drop_rate_luck(getattr(self, "_dr_rates", {}), getattr(self, "_dr_brackets", []),
                                    lambda name: _item_category(name) in visible)
        self.dr_overall_chart.set_data([(b[1], d / e * 100) for b, d, e in rows])
        t = self.dr_overall_table
        t.setRowCount(0)
        for b, d, e in rows:
            luck = d / e * 100
            r = t.rowCount()
            t.insertRow(r)
            t.setItem(r, 0, QTableWidgetItem(b[1]))
            t.setItem(r, 1, QTableWidgetItem(str(d)))
            t.setItem(r, 2, QTableWidgetItem(f"{e:.1f}"))
            cell = QTableWidgetItem(f"{luck:.0f}%  ({luck - 100:+.0f}%)")
            cell.setForeground(QColor("#2ecc71" if luck >= 100 else "#ff6666"))
            t.setItem(r, 3, cell)
        t.setFixedHeight(t.horizontalHeader().sizeHint().height()
                         + sum(t.rowHeight(r) for r in range(t.rowCount())) + 6)

    def _fill_boss_totals_table(self, table, boss_counts, boss_items):
        table.setSortingEnabled(False)
        table.setRowCount(0)
        for (raw_name, key, diff), total in sorted(boss_counts.items(), key=lambda x: -x[1]):
            drops = BOSS_DROPS.get((key, diff), [])
            ic = boss_items.get((raw_name, key, diff), {})
            items_str = ",  ".join(f"{item} ×{ic.get(item.lower(), 0)}" for item in drops) if drops else "—"
            row = table.rowCount()
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(f"{raw_name} ({diff})"))
            table.setItem(row, 1, _NumItem(total))
            table.setItem(row, 2, QTableWidgetItem(items_str))
        table.setSortingEnabled(True)

    def _fill_drop_rates_table(self, table, rates, cat_cbs):
        table.setSortingEnabled(False)
        table.setRowCount(0)
        for (item_display, boss_label), (obtained, clears) in sorted(rates.items()):
            pct_num = obtained / clears * 100 if clears else -1.0
            row = table.rowCount()
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(item_display))
            table.setItem(row, 1, QTableWidgetItem(boss_label))
            table.setItem(row, 2, QTableWidgetItem(f"{obtained} / {clears}"))
            table.setItem(row, 3, _NumItem(pct_num, f"{pct_num:.1f}%" if clears else "—"))
        table.setSortingEnabled(True)
        self._apply_drop_filter(table, cat_cbs)

    def _refresh_char_clear_tables(self):
        if self.selected_char_id is None:
            return
        cid = self.selected_char_id
        boxes, grindstones = self._count_ring_box_stats(cid)
        pct = f"{grindstones / boxes * 100:.0f}%" if boxes else "—"
        self.char_grindstone_label.setText(f"Ring Boxes: {boxes}   •   Grindstones: {grindstones} ({pct})")
        boss_counts, boss_items, rates = self._tally_boss_clears([cid])
        self._fill_boss_totals_table(self.boss_totals_table, boss_counts, boss_items)
        self._fill_drop_rates_table(self.drop_rates_table, rates, self.char_drop_cat_cbs)

    def _make_cat_filter_row(self):
        container = QWidget()
        container.setStyleSheet("background: transparent;")
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 2, 0, 4)
        row.setSpacing(14)
        cbs = {}
        for cat, color, _ in ITEM_CATEGORIES:
            cb = QCheckBox(cat)
            cb.setChecked(True)
            cb.setStyleSheet(
                f"QCheckBox {{ color: {color}; font-size: 12px; font-weight: bold; background: transparent; }}"
                "QCheckBox::indicator { width: 14px; height: 14px; }"
            )
            row.addWidget(cb)
            cbs[cat] = cb
        row.addStretch()
        return container, cbs

    def _apply_drop_filter(self, table, cat_cbs):
        table._cat_cbs = cat_cbs
        self._filter_table(table)

    def _filter_table(self, table):
        """Hide rows that fail the table's category checkboxes or don't match its search box."""
        cats = getattr(table, "_cat_cbs", None)
        visible = {cat for cat, cb in cats.items() if cb.isChecked()} if cats else None
        box = getattr(table, "_search_box", None)
        q = box.text().strip().lower() if box else ""
        for r in range(table.rowCount()):
            cells = [table.item(r, c) for c in range(table.columnCount())]
            hide = visible is not None and cells[0] is not None and _item_category(cells[0].text()) not in visible
            if q and not hide:
                hide = not any(q in it.text().lower() for it in cells if it is not None)
            table.setRowHidden(r, hide)

    def _add_table_search(self, layout, table):
        box = QLineEdit()
        box.setPlaceholderText("🔍 Search this table…")
        box.setClearButtonEnabled(True)
        box.setFixedWidth(260)
        box.setStyleSheet(
            "QLineEdit { background-color: #222222; color: #e0e0e0; border: 1px solid #3a3a3a;"
            " border-radius: 4px; padding: 4px 8px; font-size: 13px; }"
            "QLineEdit:focus { border: 1px solid #e67e22; }")
        table._search_box = box
        box.textChanged.connect(lambda _t: self._filter_table(table))
        # Re-filter after every refill; the deferred call runs once the filler has set the cell texts.
        table.model().rowsInserted.connect(lambda *_: QTimer.singleShot(0, lambda: self._filter_table(table)))
        layout.addWidget(box)

    def handle_clear_all_bosses(self):
        if self.selected_char_id is None:
            return
        reply = QMessageBox.question(
            self, "Clear All Bosses",
            "Are you sure you want to clear all boss clears for this character? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        cid = self.selected_char_id
        keys_to_del = [k for k in self.saved_boss_clears if k[0] == cid]
        for k in keys_to_del:
            del self.saved_boss_clears[k]
        self.save_data()
        self.update_boss_schedule_calendar()

    def handle_clear_all_items(self):
        reply = QMessageBox.question(
            self, "Clear All Items",
            "Are you sure you want to clear all item drops for all characters? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.saved_item_drops.clear()
        self.save_data()
        self.update_overview_calendar()

    def _get_monthly_thursday(self, year, month):
        """The Thursday on or before the 1st — the week whose exclusion state governs that month's Black Mage."""
        first = date(year, month, 1)
        return first - timedelta(days=(first.weekday() - 3) % 7)

    def _week_is_locked(self, char_id, week_key):
        """Current/future weeks only count once the character is marked Done; past weeks always count."""
        return week_key < self.actual_current_week_key or f"{char_id}|{week_key}" in self.char_completed_weeks

    def _counted_bosses(self, char_id, week_key, ignore_completion=False):
        """Active bosses whose crystal counts this week. Past weeks: all of them. Current/future
        weeks: the regular bosses once the character is marked Done, and Seren — tracked on its
        own like Black Mage — only once its Overview checkmark is ticked."""
        active = self._active_bosses(char_id, week_key)
        if ignore_completion or week_key < self.actual_current_week_key:
            return active
        char_done = f"{char_id}|{week_key}" in self.char_completed_weeks
        seren_done = f"{char_id}|{week_key}" in self.seren_completed_weeks
        return [b for b in active if (seren_done if b[0] == _SEREN_PATH else char_done)]

    def calculate_weekly_crystal_meso(self, char_id, week_key, ignore_completion=False):
        meso_values = sorted(
            (BOSS_DIFFICULTY_MAP.get(key, {}).get(s["difficulty"], 0) // max(s.get("party_size", 1), 1)
             for _p, key, _r, s, _i in self._counted_bosses(char_id, week_key, ignore_completion)),
            reverse=True)
        return sum(meso_values[:14])

    def calculate_weekly_crystal_count(self, char_id, week_key):
        return min(len(self._counted_bosses(char_id, week_key)), 14)

    def calculate_blackmage_monthly_meso(self, char_id, year, month):
        """Sum Black Mage crystal meso for this character's clear(s) tagged to this calendar month.

        Tagged by calendar month rather than by week's Thursday, so a clear made on the
        30th and one made on the 1st — even when both land in the same displayed week —
        are correctly split across their own months instead of being conflated.
        """
        target_month = f"{year:04d}-{month:02d}"
        total = 0
        for (c, wk), stored in self.saved_boss_clears.items():
            if c != char_id or wk > self.actual_current_week_key:
                continue
            for b in stored:
                if (b["path"] == _BM_PATH and not b.get("is_deleted_marker", False)
                        and self._blackmage_entry_month(wk, b) == target_month):
                    meso = BOSS_DIFFICULTY_MAP.get("blackmage", {}).get(b["difficulty"], 0)
                    total += meso // max(b.get("party_size", 1), 1)
        return total

    def calculate_monthly_crystal_meso(self, char_id, year, month):
        """Sum weekly crystal meso (excl. Black Mage) for all Thursdays in this month, plus Black Mage for this month."""
        return (sum(self.calculate_weekly_crystal_meso(char_id, wk) for wk in self._month_week_keys(year, month))
                + self.calculate_blackmage_monthly_meso(char_id, year, month))

    def calculate_monthly_crystal_count(self, char_id, year, month):
        return sum(self.calculate_weekly_crystal_count(char_id, wk) for wk in self._month_week_keys(year, month))

    def _included_chars(self, week_key):
        return [c["id"] for c in self.characters if not self._is_char_excluded_at_week(c["id"], week_key)]

    def update_statistics_charts(self):
        if not self._stats_dirty:
            return
        self._stats_dirty = False
        # ── Meso Income tab ─────────────────────────────────────────────
        weekly_data = []
        self.stats_weekly_table.setRowCount(0)
        for i in range(7, -1, -1):
            thu = self.actual_current_thursday - timedelta(weeks=i)
            wkey = thu.strftime("%Y-%m-%d")
            included = self._included_chars(wkey)
            total = sum(self.calculate_weekly_crystal_meso(cid, wkey) for cid in included)
            crystals = sum(self.calculate_weekly_crystal_count(cid, wkey) for cid in included)
            label = thu.strftime("%b %d")
            weekly_data.append((label, total))
            row = self.stats_weekly_table.rowCount()
            self.stats_weekly_table.insertRow(row)
            self.stats_weekly_table.setItem(row, 0, QTableWidgetItem(label))
            self.stats_weekly_table.setItem(row, 1, QTableWidgetItem(str(crystals)))
            self.stats_weekly_table.setItem(row, 2, QTableWidgetItem(_fmt_meso_short(total)))
        self.stats_weekly_chart.set_data(weekly_data)

        monthly_data, bm_monthly_data = [], []
        self.stats_monthly_table.setRowCount(0)
        self.stats_bm_monthly_table.setRowCount(0)
        for year, month in self._recent_months():
            total = crystals = 0
            for wkey_m in self._month_week_keys(year, month):
                for cid in self._included_chars(wkey_m):
                    total += self.calculate_weekly_crystal_meso(cid, wkey_m)
                    crystals += self.calculate_weekly_crystal_count(cid, wkey_m)
            # Black Mage counts in the monthly total; use the monthly week's Thursday for exclusion check
            bm_wkey = self._get_monthly_thursday(year, month).strftime("%Y-%m-%d")
            bm_total = sum(self.calculate_blackmage_monthly_meso(cid, year, month)
                           for cid in self._included_chars(bm_wkey))
            total += bm_total
            short, long = date(year, month, 1).strftime("%b"), date(year, month, 1).strftime("%b %Y")
            monthly_data.append((short, total))
            bm_monthly_data.append((short, bm_total))
            row = self.stats_monthly_table.rowCount()
            self.stats_monthly_table.insertRow(row)
            self.stats_monthly_table.setItem(row, 0, QTableWidgetItem(long))
            self.stats_monthly_table.setItem(row, 1, QTableWidgetItem(str(crystals)))
            self.stats_monthly_table.setItem(row, 2, QTableWidgetItem(_fmt_meso_short(total)))
            row = self.stats_bm_monthly_table.rowCount()
            self.stats_bm_monthly_table.insertRow(row)
            self.stats_bm_monthly_table.setItem(row, 0, QTableWidgetItem(long))
            self.stats_bm_monthly_table.setItem(row, 1, QTableWidgetItem(_fmt_meso_short(bm_total)))
        self.stats_monthly_chart.set_data(monthly_data)
        self.stats_bm_monthly_chart.set_data(bm_monthly_data)

        # ── Boss Clears tab ─────────────────────────────────────────────
        boss_counts, boss_items, rates = self._tally_boss_clears([c["id"] for c in self.characters])
        self._fill_boss_totals_table(self.stats_boss_totals_table, boss_counts, boss_items)
        self._fill_drop_rates_table(self.stats_drop_rates_table, rates, self.stats_drop_cat_cbs)
        self._fill_drop_rate_brackets()

        self.stats_grindstone_table.setRowCount(0)
        boxes_total = 0
        grindstone_total = 0
        for char in self.characters:
            char_boxes, char_grindstones = self._count_ring_box_stats(char["id"])
            boxes_total += char_boxes
            grindstone_total += char_grindstones
            char_pct = char_grindstones / char_boxes * 100 if char_boxes else -1.0
            char_pct_str = f"{char_pct:.0f}%" if char_boxes else "—"
            row = self.stats_grindstone_table.rowCount()
            self.stats_grindstone_table.insertRow(row)
            self.stats_grindstone_table.setItem(row, 0, QTableWidgetItem(char["name"]))
            self.stats_grindstone_table.setItem(row, 1, _NumItem(char_boxes))
            self.stats_grindstone_table.setItem(row, 2, _NumItem(char_grindstones))
            self.stats_grindstone_table.setItem(row, 3, _NumItem(char_pct, char_pct_str))
        row = self.stats_grindstone_table.rowCount()
        self.stats_grindstone_table.insertRow(row)
        total_pct = grindstone_total / boxes_total * 100 if boxes_total else -1.0
        total_pct_str = f"{total_pct:.0f}%" if boxes_total else "—"
        total_cells = (
            QTableWidgetItem("Total (All Characters)"),
            _NumItem(boxes_total),
            _NumItem(grindstone_total),
            _NumItem(total_pct, total_pct_str),
        )
        for col, cell in enumerate(total_cells):
            cell.setForeground(QColor("#66ccff"))
            self.stats_grindstone_table.setItem(row, col, cell)

    def shift_weeks(self, delta):
        self.view_week_offset += delta
        self.refresh_active_view()

    def jump_to_current_week(self):
        self.view_week_offset = 0
        self.inline_calendar_drawer.setVisible(False)
        self.refresh_active_view()

    def refresh_active_view(self):
        if self.view_stack.currentIndex() == 0:
            self.update_overview_calendar()
        elif self.view_stack.currentIndex() == 1:
            self.update_boss_schedule_calendar()

    def return_to_overview(self):
        self.selected_char_id = None
        self.view_stack.setCurrentIndex(0)
        self.update_overview_calendar()

    def enter_character_boss_view(self, char_id):
        # FIXED SWITCH FLOW: Assign character configurations properties before executing drawing steps
        self.selected_char_id = char_id
        char_match = next((c for c in self.characters if c["id"] == char_id), None)
        if char_match:
            self.boss_page_title.setText(f"{char_match['name']} — Boss Clear Plan")
        self.view_stack.setCurrentIndex(1)
        self.update_boss_schedule_calendar()

    def calculate_visible_weeks_data(self):
        weeks = []
        adjusted_thursday = self.base_thursday + timedelta(weeks=self.view_week_offset)
        for i in range(NUM_WEEKS_TO_SHOW):
            start = adjusted_thursday + timedelta(weeks=i)
            end = start + timedelta(days=6)
            key = start.strftime("%Y-%m-%d")
            weeks.append({"key": key, "header": start.strftime("%b %d, %Y"), "sub": f"to {end.strftime('%b %d, %Y')}",
                          "is_current": (key == self.actual_current_week_key)})
        return weeks

    def update_overview_calendar(self):
        self._hover_timer.stop()
        self._boss_hover_preview.hide()
        while self.overview_grid.count():
            w = self.overview_grid.takeAt(0).widget()
            if w: w.deleteLater()

        weeks = self.calculate_visible_weeks_data()
        self.overview_grid.addWidget(QLabel("Character Profile"), 0, 0, Qt.AlignmentFlag.AlignLeft)
        for col, w in enumerate(weeks, start=1):
            self.overview_grid.addWidget(self.create_week_header_widget(w), 0, col, Qt.AlignmentFlag.AlignCenter)

        show_retired = getattr(self, "_show_retired", False)
        query = self.char_search.text().strip().lower() if hasattr(self, "char_search") else ""
        self._overview_title.setText("Retired Characters" if show_retired else "Weekly Boss Drop Tracker")
        active = [c for c in self.characters if not c.get("retired")]
        self.btn_retired_toggle.setChecked(show_retired)
        self.btn_retired_toggle.setText(f"Retired ({len(self.characters) - len(active)})")
        shown = [c for c in self.characters if bool(c.get("retired")) == show_retired
                 and query in c["name"].lower()]
        undone = [c for c in shown if f"{c['id']}|{self.actual_current_week_key}" not in self.char_completed_weeks]
        done   = [c for c in shown if f"{c['id']}|{self.actual_current_week_key}" in self.char_completed_weeks]
        sorted_chars = undone + done

        if hasattr(self, 'completed_summary_label'):
            done_ids = {c["id"] for c in active if f"{c['id']}|{self.actual_current_week_key}" in self.char_completed_weeks}
            included_chars = [c for c in active if not self._is_char_excluded_at_week(c["id"], self.actual_current_week_key)]
            excluded_chars = [c for c in active if self._is_char_excluded_at_week(c["id"], self.actual_current_week_key)]
            done_included = [c for c in included_chars if c["id"] in done_ids]
            done_excluded = [c for c in excluded_chars if c["id"] in done_ids]

            # Per-character totals already include only what counts (Done bosses + a ticked Seren),
            # so sum everyone — a ticked Seren counts even before its character is marked Done.
            week_meso = sum(self.calculate_weekly_crystal_meso(c["id"], self.actual_current_week_key) for c in included_chars)
            bm_week_meso = sum(self.calculate_weekly_blackmage_meso(c["id"], self.actual_current_week_key) for c in included_chars)
            self.completed_summary_label.setText(
                f"Completed this week: {len(done_included)}/{len(included_chars)} characters  •  Meso: {_fmt_meso_short(week_meso + bm_week_meso)}")

            week_crystal_count = sum(self.calculate_weekly_crystal_count(c["id"], self.actual_current_week_key) for c in included_chars)
            bm_week_count = sum(len(self._blackmage_entries_for_week(c["id"], self.actual_current_week_key)) for c in included_chars)
            self.crystals_sold_label.setText(
                f"Crystals sold this week: {week_crystal_count + bm_week_count}")

            if excluded_chars:
                excluded_meso = sum(self.calculate_weekly_crystal_meso(c["id"], self.actual_current_week_key) for c in excluded_chars)
                self.completed_summary_excluded_label.setText(
                    f"CW Completed this week: {len(done_excluded)}/{len(excluded_chars)} characters  •  Meso: {_fmt_meso_short(excluded_meso)}")
                self.completed_summary_excluded_label.setVisible(True)
            else:
                self.completed_summary_excluded_label.setVisible(False)

        bm_current_month = datetime.now().strftime("%Y-%m")
        for row, char in enumerate(sorted_chars, start=1):
            is_completed = f"{char['id']}|{self.actual_current_week_key}" in self.char_completed_weeks
            tasks = self.char_tasks.get(char["id"], [])
            total_t = len(tasks)
            done_t = sum(1 for t in tasks if t["done"])
            open_t = total_t - done_t
            task_summary = f"Tasks: {done_t}/{total_t}" if open_t > 0 else None
            _, bm_entry = self._find_blackmage_entry_for_month(char["id"], bm_current_month)
            bm_done = bm_entry is not None
            bm_diff = bm_entry["difficulty"] if bm_entry else None
            self.overview_grid.addWidget(CharacterProfileCard(
                char, self.enter_character_boss_view, self.delete_character, self.rename_character,
                self.move_character_up, self.move_character_down, hover_callback=self.show_boss_hover_preview,
                toggle_meso_cb=self.toggle_meso_exclude, reorder_cb=self.reorder_character_to,
                is_completed=is_completed, complete_cb=self.toggle_char_complete, task_summary=task_summary,
                blackmage_done=bm_done, blackmage_difficulty=bm_diff,
                blackmage_click_cb=(lambda cid=char["id"]: self.toggle_blackmage_week(cid, self.actual_current_week_key)),
                blackmage_edit_cb=(lambda cid=char["id"]: self.edit_blackmage_month(cid)),
                drop_rate=self._drop_rate_at_week(char["id"], self.actual_current_week_key),
                drop_rate_cb=self.set_char_drop_rate,
                seren_state=self._seren_state(char["id"]),
                seren_done=f"{char['id']}|{self.actual_current_week_key}" in self.seren_completed_weeks,
                seren_click_cb=(lambda cid=char["id"]: self.toggle_seren_done(cid)),
                seren_auto=char.get("seren_auto", False),
                seren_auto_cb=(lambda cid=char["id"]: self.toggle_seren_auto(cid)),
            ), row, 0)
            for col, w in enumerate(weeks, start=1):
                cell = DynamicCalendarCell(char["id"], w["key"], w["is_current"], self.drop_loot_callback,
                                           self.toggle_loot_greyout, self.delete_loot_callback,
                                           wrap_cols=4, min_size=(140, 95))
                for idx, item in enumerate(self.saved_item_drops.get((char["id"], w["key"]), [])):
                    cell.add_icon(idx, item["path"], _item_state(item), boss_key=item.get("boss_key"), is_converted=item.get("converted", False))
                self.overview_grid.addWidget(cell, row, col)

        self.overview_grid.setColumnStretch(0, 0)
        for col in range(1, len(weeks) + 1):
            self.overview_grid.setColumnStretch(col, 1)

    def update_boss_schedule_calendar(self):
        while self.boss_grid.count():
            w = self.boss_grid.takeAt(0).widget()
            if w: w.deleteLater()

        if self.selected_char_id is None: return
        weeks = self.calculate_visible_weeks_data()
        self.boss_grid.addWidget(QLabel("Tracking Metric"), 0, 0, Qt.AlignmentFlag.AlignLeft)
        for col, w in enumerate(weeks, start=1):
            self.boss_grid.addWidget(self.create_week_header_widget(w), 0, col, Qt.AlignmentFlag.AlignCenter)

        char_match = next((c for c in self.characters if c["id"] == self.selected_char_id), None)
        self.boss_grid.addWidget(QLabel(f"➔ {char_match['name']}\nBoss Runs"), 1, 0)

        boss_count_by_week = {}
        for col, w in enumerate(weeks, start=1):
            cell = DynamicCalendarCell(char_match["id"], w["key"], w["is_current"], self.drop_boss_callback,
                                       self.toggle_boss_difficulty, self.delete_boss_callback,
                                       party_click_cb=self.handle_party_size_click, wrap_cols=4)

            active = self._active_bosses(char_match["id"], w["key"])
            boss_count_by_week[w["key"]] = len(active)
            # Same ranking as calculate_weekly_crystal_meso: only the 14 priciest crystals sell.
            by_value = sorted(range(len(active)), reverse=True, key=lambda i: (
                BOSS_DIFFICULTY_MAP.get(active[i][1], {}).get(active[i][3]["difficulty"], 0)
                // max(active[i][3].get("party_size", 1), 1)))
            not_counted = set(by_value[14:])
            for idx, (path, _k, _r, state, is_inherited) in enumerate(active):
                icon = cell.add_icon(idx, path, False, state["difficulty"], state.get("party_size", 1), is_inherited)
                if icon and idx in not_counted:
                    pix = QPixmap(icon.img_label.pixmap())
                    p = QPainter(pix)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing)
                    x0, x1 = pix.width() - 12, pix.width() - 2
                    for color, width in (("#000000", 4), ("#ff3333", 2)):  # dark outline, red on top
                        p.setPen(QPen(QColor(color), width))
                        p.drawLine(x0, 2, x1, 12)
                        p.drawLine(x1, 2, x0, 12)
                    p.end()
                    icon.img_label.setPixmap(pix)
                    icon.img_label.setToolTip("Not counted: outside your 14 most valuable crystals this week\n"
                                              + icon.img_label.toolTip())

            # Black Mage is rendered separately (not through the generic single-entry resolver)
            # since the same week can legitimately hold two clears — one for each of two
            # different calendar months — near a month boundary.
            for bm_idx, bm_entry in enumerate(self._blackmage_entries_for_week(char_match["id"], w["key"])):
                bm_l_cb = lambda cid=char_match["id"], wk=w["key"], i=bm_idx: self.toggle_blackmage_entry_difficulty(cid, wk, i)
                bm_r_cb = lambda cid=char_match["id"], wk=w["key"], i=bm_idx: self.delete_blackmage_entry(cid, wk, i)
                bm_p_cb = lambda cid=char_match["id"], wk=w["key"], i=bm_idx: self.handle_blackmage_entry_party_click(cid, wk, i)
                bm_icon = ClickableCellIcon(bm_idx, bm_entry["path"], False, bm_entry["difficulty"],
                                            bm_entry.get("party_size", 1), False, bm_l_cb, bm_r_cb, bm_p_cb)
                cell.add_custom_widget(bm_icon)

            self.boss_grid.addWidget(cell, 1, col)

        meso_row_lbl = QLabel("Crystal\nMeso")
        meso_row_lbl.setStyleSheet("color: #f0c040; font-size: 10px; font-weight: bold;")
        self.boss_grid.addWidget(meso_row_lbl, 2, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for col, w in enumerate(weeks, start=1):
            wm = self.calculate_weekly_crystal_meso(self.selected_char_id, w["key"], ignore_completion=True)
            if self._week_is_locked(self.selected_char_id, w["key"]):
                wm_lbl = QLabel(_fmt_meso_short(wm))
                wm_lbl.setStyleSheet("color: #f0c040; font-size: 12px; font-weight: bold; padding: 4px;")
            else:
                wm_lbl = QLabel(f"Estimated:\n{_fmt_meso_short(wm)}")
                wm_lbl.setStyleSheet("color: #a08030; font-size: 11px; font-style: italic; font-weight: bold; padding: 4px;")
            wm_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.boss_grid.addWidget(wm_lbl, 2, col)

        count_row_lbl = QLabel("Bosses\n/14")
        count_row_lbl.setStyleSheet("color: #aaaaaa; font-size: 10px; font-weight: bold;")
        self.boss_grid.addWidget(count_row_lbl, 3, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for col, w in enumerate(weeks, start=1):
            boss_count = boss_count_by_week[w["key"]]
            color = "#2ecc71" if boss_count <= 14 else "#ff3333"
            count_lbl = QLabel(f"{boss_count}/14")
            count_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            count_lbl.setStyleSheet(f"color: {color}; font-size: 12px; font-weight: bold; padding: 4px;")
            self.boss_grid.addWidget(count_lbl, 3, col)

        complete_row_lbl = QLabel("Weekly\nComplete")
        complete_row_lbl.setStyleSheet("color: #aaaaaa; font-size: 10px; font-weight: bold;")
        self.boss_grid.addWidget(complete_row_lbl, 4, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for col, w in enumerate(weeks, start=1):
            is_done = f"{self.selected_char_id}|{w['key']}" in self.char_completed_weeks
            is_future = w["key"] > self.actual_current_week_key
            btn_week_done = QPushButton("✓ Done" if is_done else "Mark Done")
            if is_future:
                btn_week_done.setEnabled(False)
                btn_week_done.setToolTip("Future weeks can't be marked complete yet")
                btn_week_done.setStyleSheet(
                    "QPushButton { background-color: #202020; color: #444444; border-radius: 3px; padding: 3px 8px;"
                    " font-size: 11px; border: 1px solid #2a2a2a; }")
            elif is_done:
                btn_week_done.setStyleSheet(
                    "QPushButton { background-color: #1a5c1a; color: #2ecc71; border-radius: 3px; padding: 3px 8px;"
                    " font-size: 11px; font-weight: bold; border: 1px solid #2ecc71; }"
                    "QPushButton:hover { background-color: #1e7a1e; color: white; }")
            else:
                btn_week_done.setStyleSheet(
                    "QPushButton { background-color: #2a2a2a; color: #666666; border-radius: 3px; padding: 3px 8px;"
                    " font-size: 11px; border: 1px solid #3a3a3a; }"
                    "QPushButton:hover { background-color: #333333; color: #aaaaaa; }")
            btn_week_done.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_week_done.clicked.connect(lambda checked, wk=w["key"]: self.toggle_char_complete_for_week(self.selected_char_id, wk))
            self.boss_grid.addWidget(btn_week_done, 4, col, Qt.AlignmentFlag.AlignCenter)

        self.refresh_bottom_boss_shelf()
        monthly = self.calculate_monthly_crystal_meso(
            self.selected_char_id,
            self.actual_current_thursday.year,
            self.actual_current_thursday.month,
        )
        self.lbl_monthly_meso.setText(_fmt_meso_short(monthly))
        self._refresh_meso_history()
        self._refresh_char_clear_tables()
        self._refresh_char_tasks_tab()
        self._refresh_char_item_results_tab()

    def refresh_bottom_boss_shelf(self):
        while self.boss_shelf_layout.count():
            widget = self.boss_shelf_layout.takeAt(0).widget()
            if widget: widget.deleteLater()

        boss_files = [b for b in _boss_files() if b[1] not in MONTHLY_BOSSES]
        higher_value_files = [b for b in boss_files if _boss_worth(b[1]) >= LOWER_PRICE_THRESHOLD]
        lower_value_files = [b for b in boss_files if _boss_worth(b[1]) < LOWER_PRICE_THRESHOLD]

        row_idx = 0

        def add_boss_widget(boss, row, col):
            path, _key, raw = boss
            self.boss_shelf_layout.addWidget(DraggableAssetItem(raw, path, show_price=True), row, col)

        col_idx = 0
        for boss in higher_value_files:
            add_boss_widget(boss, row_idx, col_idx)
            col_idx += 1
            if col_idx >= 3: col_idx, row_idx = 0, row_idx + 1

        if lower_value_files:
            if col_idx != 0: col_idx, row_idx = 0, row_idx + 1
            sep_lbl = QLabel("Lower Price Bosses (< 200m)")
            sep_lbl.setStyleSheet("color: #888888; font-size: 11px; font-weight: bold; padding: 4px 2px;")
            self.boss_shelf_layout.addWidget(sep_lbl, row_idx, 0, 1, 3)
            row_idx += 1
            col_idx = 0
            for boss in lower_value_files:
                add_boss_widget(boss, row_idx, col_idx)
                col_idx += 1
                if col_idx >= 3: col_idx, row_idx = 0, row_idx + 1

    def _find_matching_bosses_for_item(self, cid, wkey, path):
        """Bosses on the calendar this week whose current difficulty drops this item."""
        item_stem = os.path.splitext(os.path.basename(path))[0].lower()
        matching_bosses = []
        for _p, key, raw, state, _i in self._active_bosses(cid, wkey, include_monthly=True):
            diff = state["difficulty"]
            if item_stem in (d.lower() for d in BOSS_DROPS.get((key, diff), [])):
                matching_bosses.append((key, diff, f"{raw} ({diff})"))
        return matching_bosses

    def _exclude_claimed_bosses(self, cid, wkey, item_stem, candidates):
        """Drop bosses already credited with a copy of this same item this week — each boss only drops one copy per week."""
        used_boss_keys = set()
        for it in self.saved_item_drops.get((cid, wkey), []):
            stem = os.path.splitext(os.path.basename(it["path"]))[0].lower()
            if stem == item_stem and it.get("boss_key"):
                used_boss_keys.add(it["boss_key"])
        return [b for b in candidates if f"{b[0]}|{b[1]}" not in used_boss_keys]

    def _prompt_pick_boss_dialog(self, candidates):
        """Shows the boss picker. Returns a boss_key string, or None if cancelled."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Which boss dropped this item?")
        dialog.setStyleSheet("background-color: #1c1c1c; color: #e0e0e0;")
        dlg_layout = QVBoxLayout(dialog)

        lbl = QLabel("Select the boss that dropped this item:")
        lbl.setStyleSheet("color: #e0e0e0; font-size: 12px; font-weight: bold; padding-bottom: 4px;")
        dlg_layout.addWidget(lbl)

        list_widget = QListWidget()
        list_widget.setStyleSheet(
            "QListWidget { background-color: #2a2a2a; color: white; border: 1px solid #3a3a3a; font-size: 13px; }"
            "QListWidget::item { padding: 6px; }"
            "QListWidget::item:selected { background-color: #e67e22; }")
        for _fk, _d, display in candidates:
            list_widget.addItem(display)
        list_widget.setCurrentRow(0)
        dlg_layout.addWidget(list_widget)

        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btn_box.button(QDialogButtonBox.StandardButton.Ok).setStyleSheet(
            "background-color: #e67e22; color: white; font-weight: bold; padding: 4px 14px; border-radius: 4px;")
        btn_box.button(QDialogButtonBox.StandardButton.Cancel).setStyleSheet(
            "background-color: #3a3a3a; color: white; font-weight: bold; padding: 4px 14px; border-radius: 4px;")
        btn_box.accepted.connect(dialog.accept)
        btn_box.rejected.connect(dialog.reject)
        dlg_layout.addWidget(btn_box)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        row = list_widget.currentRow()
        if 0 <= row < len(candidates):
            fk, d, _ = candidates[row]
            return f"{fk}|{d}"
        return None

    def drop_loot_callback(self, cid, wkey, path):
        item_stem = os.path.splitext(os.path.basename(path))[0].lower()
        all_matching = self._find_matching_bosses_for_item(cid, wkey, path)
        available = self._exclude_claimed_bosses(cid, wkey, item_stem, all_matching)

        boss_key = None
        if len(available) == 1:
            boss_key = f"{available[0][0]}|{available[0][1]}"
        elif len(available) > 1:
            picked = self._prompt_pick_boss_dialog(available)
            if picked is None:
                return
            boss_key = picked

        new_item = {"path": path, "checked": False, "boss_key": boss_key}
        if boss_key is None:
            # No boss available to credit this copy to — either nothing on the calendar
            # drops it, or every matching boss already has a copy this week — so grey it
            # out by default rather than silently counting an item with nothing behind it.
            new_item["state"] = 2
        self.saved_item_drops.setdefault((cid, wkey), []).append(new_item)
        self.save_data()
        self.update_overview_calendar()

    def toggle_loot_greyout(self, cid, wkey, idx):
        items = self.saved_item_drops.get((cid, wkey), [])
        if 0 <= idx < len(items):
            stem = os.path.splitext(os.path.basename(items[idx]["path"]))[0].lower()
            if stem in SPECIAL_ITEM_OVERLAYS:
                items[idx]["converted"] = not items[idx].get("converted", False)
                items[idx]["state"] = 0
                items[idx]["checked"] = False
            else:
                current = _item_state(items[idx])
                new_state = (current + 1) % 3
                items[idx]["state"] = new_state
                items[idx]["checked"] = new_state == 2
            self.save_data()
            self.update_overview_calendar()

    def delete_loot_callback(self, cid, wkey, idx):
        items = self.saved_item_drops.get((cid, wkey), [])
        if 0 <= idx < len(items):
            items.pop(idx)
            self.save_data()
            self.update_overview_calendar()

    # --- BOSS ENGINE CONSTRUCTS ---
    def _upsert_stamp(self, cid, wkey, path, base=None, **updates):
        """Apply `updates` to this week's explicit stamp for `path`, creating it (from `base` over
        the defaults) if there isn't one yet."""
        explicit_list = self.saved_boss_clears.setdefault((cid, wkey), [])
        match = next((b for b in explicit_list if b["path"] == path), None)
        if match is None:
            match = {"path": path, "difficulty": "Normal", "party_size": 1, "is_deleted_marker": False, **(base or {})}
            explicit_list.append(match)
        match.update(updates)

    def _forward_run(self, cid, wkey, path, state):
        """This week plus each following week (through today) where `path` still resolves to the
        same difficulty — the contiguous run a difficulty/party/delete edit applies to."""
        run = [(wkey, state)]
        cursor = datetime.strptime(wkey, "%Y-%m-%d").date() + timedelta(days=7)
        while cursor <= self.actual_current_thursday:
            k = cursor.strftime("%Y-%m-%d")
            ws, _ = self.resolve_boss_state_at_week(cid, k, path)
            if not ws or ws.get("is_deleted_marker", False) or ws["difficulty"] != state["difficulty"]:
                break
            run.append((k, ws))
            cursor += timedelta(days=7)
        return run

    def _edit_scope(self, cid, wkey, path, state):
        """Weeks an edit applies to. An edit to a past week normally bleeds forward through the
        whole inherited run, so ask first; "this week only" pins the next week to its current
        state, which stops the inheritance there."""
        run = self._forward_run(cid, wkey, path, state)
        if wkey >= self.actual_current_week_key or len(run) < 2:
            return run

        box = QMessageBox(self)
        box.setWindowTitle("Apply Change")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("This is a past week.")
        box.setInformativeText(
            f"This boss carries the same setting through {len(run)} weeks, up to the current week."
            "\n\n"
            "Apply the change to just this week, or to all of them?")
        only_btn = box.addButton("This Week Only", QMessageBox.ButtonRole.AcceptRole)
        all_btn = box.addButton(f"All {len(run)} Weeks", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setStyleSheet("QLabel { color: #e0e0e0; } QMessageBox { background-color: #1c1c1c; }")
        box.exec()

        clicked = box.clickedButton()
        if clicked is all_btn:
            return run
        if clicked is not only_btn:
            return []
        next_wkey, next_state = run[1]
        self._upsert_stamp(cid, next_wkey, path, dict(next_state))
        return run[:1]

    def drop_boss_callback(self, cid, wkey, path):
        filename_clean = os.path.splitext(os.path.basename(path))[0].lower()
        self._upsert_stamp(cid, wkey, path, difficulty=_default_difficulty(filename_clean),
                           party_size=1, is_deleted_marker=False)

        # Clear cascaded deletion markers in all subsequent weeks so inheritance flows forward
        cursor = datetime.strptime(wkey, "%Y-%m-%d").date() + timedelta(days=7)
        while cursor <= self.actual_current_thursday:
            cursor_wkey = cursor.strftime("%Y-%m-%d")
            cursor_list = self.saved_boss_clears.get((cid, cursor_wkey))
            if cursor_list:
                cursor_list[:] = [b for b in cursor_list if not (b["path"] == path and b.get("is_deleted_marker", False))]
                if not cursor_list:
                    del self.saved_boss_clears[(cid, cursor_wkey)]
            cursor += timedelta(days=7)

        self.save_data()
        self.update_boss_schedule_calendar()

    def _blackmage_entry_month(self, wkey, entry):
        """The calendar month (YYYY-MM) a Black Mage entry belongs to.

        New entries are tagged explicitly with the real month at the moment they were
        checked off, since the boundary week (containing both e.g. the 30th and the 1st)
        can legitimately hold one clear for each of two different months. Legacy entries
        without a tag fall back to their storage week's own Thursday.
        """
        return entry.get("month") or wkey[:7]

    def _last_blackmage_record(self, cid):
        """Most recent past Black Mage clear for this character, across any week."""
        last_record, last_wk = None, ""
        for (c, wk), stored in self.saved_boss_clears.items():
            if c != cid or wk <= last_wk:
                continue
            for b in stored:
                if b["path"] == _BM_PATH and not b.get("is_deleted_marker", False):
                    last_wk, last_record = wk, b
        return last_record

    def _find_blackmage_entry_for_month(self, cid, target_month):
        """Returns (wkey, entry) for this character's clear tagged with target_month, or (None, None)."""
        for (c, wk), stored in self.saved_boss_clears.items():
            if c != cid:
                continue
            for b in stored:
                if b["path"] == _BM_PATH and not b.get("is_deleted_marker", False):
                    if self._blackmage_entry_month(wk, b) == target_month:
                        return wk, b
        return None, None

    def _blackmage_entries_for_week(self, cid, wkey):
        return [b for b in self.saved_boss_clears.get((cid, wkey), [])
                if b["path"] == _BM_PATH and not b.get("is_deleted_marker", False)]

    def calculate_weekly_blackmage_meso(self, char_id, week_key):
        """Black Mage crystal meso from clear(s) actually recorded in this week."""
        total = 0
        for b in self._blackmage_entries_for_week(char_id, week_key):
            difficulty = b["difficulty"]
            party_size = max(b.get("party_size", 1), 1)
            meso = BOSS_DIFFICULTY_MAP.get("blackmage", {}).get(difficulty, 0)
            total += meso // party_size
        return total

    def toggle_blackmage_week(self, cid, wkey):
        """Toggle this real calendar month's Black Mage clear — once per month, wherever it lives.

        Checking it for the first time ever asks for difficulty and party size. Every
        time after that, checking it just reuses whatever was used last time. `wkey` is
        only where a brand-new clear gets recorded — an existing one is found and
        toggled off from wherever it actually is, since that can be a different week
        than "today" if the month hasn't rolled over since it was checked.
        """
        if not os.path.exists(_BM_PATH):
            return
        current_month = datetime.now().strftime("%Y-%m")
        found_wkey, found_entry = self._find_blackmage_entry_for_month(cid, current_month)

        if found_entry is not None:
            explicit_list = self.saved_boss_clears.get((cid, found_wkey), [])
            explicit_list.remove(found_entry)
            if not explicit_list:
                del self.saved_boss_clears[(cid, found_wkey)]
            self.save_data()
            self.update_boss_schedule_calendar()
            self.update_overview_calendar()
            return

        last_record = self._last_blackmage_record(cid)
        if last_record is not None:
            difficulty = last_record["difficulty"]
            party_size = last_record.get("party_size", 1)
        else:
            tiers = list(BOSS_DIFFICULTY_MAP.get("blackmage", {"Hard": 0, "Extreme": 0}).keys())
            difficulty, ok = QInputDialog.getItem(self, "Black Mage Difficulty", "Select the difficulty cleared:",
                                                  tiers, 0, editable=False)
            if not ok:
                return
            party_size, ok2 = QInputDialog.getInt(self, "Black Mage Party Size", "Enter runners amount:",
                                                   value=1, min=1, max=6)
            if not ok2:
                return

        explicit_list = self.saved_boss_clears.setdefault((cid, wkey), [])
        explicit_list.append({"path": _BM_PATH, "difficulty": difficulty, "party_size": party_size,
                              "is_deleted_marker": False, "month": current_month})
        self.save_data()
        self.update_boss_schedule_calendar()
        self.update_overview_calendar()

    def edit_blackmage_month(self, cid):
        """Right-click on the Overview checkmark — edit this real calendar month's difficulty/party size."""
        current_month = datetime.now().strftime("%Y-%m")
        found_wkey, found_entry = self._find_blackmage_entry_for_month(cid, current_month)
        if found_entry is None:
            QMessageBox.information(self, "Not Marked Yet",
                                     "Black Mage hasn't been marked done this month yet — left-click the checkmark first.")
            return

        tiers = list(BOSS_DIFFICULTY_MAP.get("blackmage", {"Hard": 0, "Extreme": 0}).keys())
        current_idx = tiers.index(found_entry["difficulty"]) if found_entry["difficulty"] in tiers else 0
        difficulty, ok = QInputDialog.getItem(self, "Black Mage Difficulty", "Select the difficulty cleared:",
                                              tiers, current_idx, editable=False)
        if not ok:
            return
        party_size, ok2 = QInputDialog.getInt(self, "Black Mage Party Size", "Enter runners amount:",
                                               value=found_entry.get("party_size", 1), min=1, max=6)
        if not ok2:
            return

        found_entry["difficulty"] = difficulty
        found_entry["party_size"] = party_size
        self.save_data()
        self.update_boss_schedule_calendar()
        self.update_overview_calendar()

    def toggle_blackmage_entry_difficulty(self, cid, wkey, idx):
        entries = self._blackmage_entries_for_week(cid, wkey)
        if not (0 <= idx < len(entries)):
            return
        entry = entries[idx]
        tiers = list(BOSS_DIFFICULTY_MAP.get("blackmage", {"Hard": 0, "Extreme": 0}).keys())
        current_i = tiers.index(entry["difficulty"]) if entry["difficulty"] in tiers else 0
        entry["difficulty"] = tiers[(current_i + 1) % len(tiers)]
        self.save_data()
        self.update_boss_schedule_calendar()
        self.update_overview_calendar()

    def handle_blackmage_entry_party_click(self, cid, wkey, idx):
        entries = self._blackmage_entries_for_week(cid, wkey)
        if not (0 <= idx < len(entries)):
            return
        entry = entries[idx]
        new_size, ok = QInputDialog.getInt(self, "Party Setup", "Enter runners amount:",
                                           value=entry.get("party_size", 1), min=1, max=6)
        if not ok:
            return
        entry["party_size"] = new_size
        self.save_data()
        self.update_boss_schedule_calendar()
        self.update_overview_calendar()

    def delete_blackmage_entry(self, cid, wkey, idx):
        entries = self._blackmage_entries_for_week(cid, wkey)
        if not (0 <= idx < len(entries)):
            return
        entry = entries[idx]
        explicit_list = self.saved_boss_clears.get((cid, wkey), [])
        explicit_list.remove(entry)
        if not explicit_list:
            del self.saved_boss_clears[(cid, wkey)]
        self.save_data()
        self.update_boss_schedule_calendar()
        self.update_overview_calendar()

    def _clicked_boss(self, cid, wkey, idx):
        """(path, key, state) for the idx-th visible (non-monthly) boss icon in a week cell, or None."""
        active = self._active_bosses(cid, wkey)
        if not (0 <= idx < len(active)):
            return None
        path, key, _raw, state, _inh = active[idx]
        return path, key, state

    def toggle_boss_difficulty(self, cid, wkey, idx):
        hit = self._clicked_boss(cid, wkey, idx)
        if hit is None:
            return
        target_path, key, current_state = hit
        allowed_tiers = list(BOSS_DIFFICULTY_MAP.get(key, {"Normal": 0, "Hard": 0}).keys())
        new_difficulty = allowed_tiers[(allowed_tiers.index(current_state["difficulty"]) + 1) % len(allowed_tiers)]

        for apply_wkey, ws in self._edit_scope(cid, wkey, target_path, current_state):
            self._upsert_stamp(cid, apply_wkey, target_path, {"party_size": ws.get("party_size", 1)},
                               difficulty=new_difficulty, is_deleted_marker=False)
        self.save_data()
        self.update_boss_schedule_calendar()

    def handle_party_size_click(self, cid, wkey, idx):
        hit = self._clicked_boss(cid, wkey, idx)
        if hit is None:
            return
        target_path, key, current_state = hit
        max_allowed = 3 if key in ("limbo", "baldrix") else 6
        new_size, ok = QInputDialog.getInt(self, "Party Setup", "Enter runners amount:",
                                           value=current_state.get("party_size", 1), min=1, max=max_allowed)
        if not ok:
            return

        for apply_wkey, ws in self._edit_scope(cid, wkey, target_path, current_state):
            self._upsert_stamp(cid, apply_wkey, target_path, {"difficulty": ws.get("difficulty", "Normal")},
                               party_size=new_size, is_deleted_marker=False)
        self.save_data()
        self.update_boss_schedule_calendar()

    def delete_boss_callback(self, cid, wkey, idx):
        hit = self._clicked_boss(cid, wkey, idx)
        if hit is None:
            return
        target_path, _key, clicked_state = hit
        for apply_wkey, _ws in self._edit_scope(cid, wkey, target_path, clicked_state):
            self._upsert_stamp(cid, apply_wkey, target_path, is_deleted_marker=True)
        self.save_data()
        self.update_boss_schedule_calendar()

    def handle_presets_dialog(self):
        if self.selected_char_id is None:
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Boss Presets")
        dialog.setMinimumWidth(480)
        dialog.setMinimumHeight(360)
        dialog.setStyleSheet("background-color: #1c1c1c; color: #e0e0e0;")

        layout = QVBoxLayout(dialog)
        layout.setSpacing(10)

        lbl = QLabel("Saved Presets")
        lbl.setStyleSheet("color: #e67e22; font-size: 13px; font-weight: bold;")
        layout.addWidget(lbl)

        preset_list = QListWidget()
        preset_list.setStyleSheet(
            "QListWidget { background-color: #2a2a2a; color: white; border: 1px solid #3a3a3a; font-size: 12px; }"
            "QListWidget::item:selected { background-color: #6a3a8a; }")
        for p in self.boss_presets:
            preset_list.addItem(p["name"])
        layout.addWidget(preset_list)

        detail_lbl = QLabel("")
        detail_lbl.setStyleSheet("color: #aaaaaa; font-size: 11px;")
        detail_lbl.setWordWrap(True)
        layout.addWidget(detail_lbl)

        def on_selected():
            row = preset_list.currentRow()
            if 0 <= row < len(self.boss_presets):
                parts = [
                    f"{os.path.splitext(os.path.basename(b['path']))[0]} ({b['difficulty']})"
                    for b in self.boss_presets[row]["bosses"]
                ]
                detail_lbl.setText("  •  ".join(parts))
            else:
                detail_lbl.setText("")

        preset_list.currentRowChanged.connect(lambda _: on_selected())

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        btn_save = QPushButton("Save Current Week as Preset")
        btn_save.setStyleSheet(
            "QPushButton { background-color: #27ae60; color: white; font-weight: bold; padding: 5px 10px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #1e8449; }")
        btn_row.addWidget(btn_save)

        btn_apply = QPushButton("Apply to Week…")
        btn_apply.setStyleSheet(
            "QPushButton { background-color: #2980b9; color: white; font-weight: bold; padding: 5px 10px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #1f6391; }")
        btn_row.addWidget(btn_apply)

        btn_rename = QPushButton("Rename")
        btn_rename.setStyleSheet(
            "QPushButton { background-color: #1a3a5a; color: #66aaff; font-weight: bold; padding: 5px 10px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #1f5080; color: white; }")
        btn_row.addWidget(btn_rename)

        btn_edit = QPushButton("Edit Bosses")
        btn_edit.setStyleSheet(
            "QPushButton { background-color: #3a2a5a; color: #aa88ff; font-weight: bold; padding: 5px 10px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #4a3a6a; color: white; }")
        btn_row.addWidget(btn_edit)

        btn_dup = QPushButton("Duplicate")
        btn_dup.setStyleSheet(
            "QPushButton { background-color: #2a3a2a; color: #88cc88; font-weight: bold; padding: 5px 10px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #3a4a3a; color: white; }")
        btn_row.addWidget(btn_dup)

        btn_del = QPushButton("Delete")
        btn_del.setStyleSheet(
            "QPushButton { background-color: #7b2222; color: white; font-weight: bold; padding: 5px 10px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #a02828; }")
        btn_row.addWidget(btn_del)

        layout.addLayout(btn_row)

        def do_rename():
            row = preset_list.currentRow()
            if not (0 <= row < len(self.boss_presets)):
                QMessageBox.warning(dialog, "No Preset Selected", "Select a preset first.")
                return
            old_name = self.boss_presets[row]["name"]
            new_name, ok = QInputDialog.getText(dialog, "Rename Preset", "New name:", text=old_name)
            if not ok or not new_name.strip():
                return
            self.boss_presets[row]["name"] = new_name.strip()
            self.save_data()
            preset_list.item(row).setText(new_name.strip())

        def do_edit_bosses():
            row = preset_list.currentRow()
            if not (0 <= row < len(self.boss_presets)):
                QMessageBox.warning(dialog, "No Preset Selected", "Select a preset first.")
                return
            preset = self.boss_presets[row]

            edit_dlg = QDialog(dialog)
            edit_dlg.setWindowTitle(f"Edit Bosses — {preset['name']}")
            edit_dlg.setMinimumWidth(540)
            edit_dlg.setMinimumHeight(500)
            edit_dlg.setStyleSheet("background-color: #1c1c1c; color: #e0e0e0;")
            ed_layout = QVBoxLayout(edit_dlg)
            ed_layout.setSpacing(8)

            hdr = QLabel("Check bosses to include, then pick difficulty and party size.")
            hdr.setStyleSheet("color: #aaaaaa; font-size: 11px;")
            ed_layout.addWidget(hdr)

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setStyleSheet("background: transparent; border: none;")
            content = QWidget()
            content.setStyleSheet("background: transparent;")
            grid = QGridLayout(content)
            grid.setSpacing(6)
            grid.setContentsMargins(4, 4, 4, 4)

            all_boss_files = [b for b in _boss_files() if b[1] not in MONTHLY_BOSSES]

            preset_by_path = {b["path"]: b for b in preset["bosses"]}
            row_widgets = []

            diff_colors = {
                "Extreme": "#bf55ec", "Chaos": "#ff9900",
                "Hard": "#ff3333", "Easy": "#2ecc71", "Normal": "#a0a0a0",
            }

            combo_style = (
                "QComboBox { background-color: #2a2a2a; color: white; border: 1px solid #3a3a3a;"
                " border-radius: 3px; padding: 2px 6px; font-size: 11px; }"
                "QComboBox QAbstractItemView { background-color: #2a2a2a; color: white; }"
            )
            spin_style = (
                "QSpinBox { background-color: #2a2a2a; color: white; border: 1px solid #3a3a3a;"
                " border-radius: 3px; padding: 2px 4px; font-size: 11px; }"
            )

            for i, (fpath, boss_key, boss_name) in enumerate(all_boss_files):
                in_preset = fpath in preset_by_path
                existing = preset_by_path.get(fpath, {})

                cb = QCheckBox()
                cb.setChecked(in_preset)
                cb.setStyleSheet("QCheckBox { color: white; }")

                img_lbl = QLabel()
                img_lbl.setPixmap(_scaled_pixmap(fpath, 28))
                img_lbl.setFixedSize(32, 32)

                name_lbl = QLabel(boss_name)
                name_lbl.setStyleSheet("color: #e0e0e0; font-size: 12px;")
                name_lbl.setMinimumWidth(140)

                diff_combo = QComboBox()
                diff_combo.setStyleSheet(combo_style)
                diffs = list(BOSS_DIFFICULTY_MAP.get(boss_key, {"Normal": 0}).keys())
                if not diffs:
                    diffs = ["Normal"]
                diff_combo.addItems(diffs)
                cur_diff = existing.get("difficulty", _default_difficulty(boss_key))
                if cur_diff in diffs:
                    diff_combo.setCurrentText(cur_diff)
                diff_combo.setEnabled(in_preset)

                party_spin = QSpinBox()
                party_spin.setRange(1, 6)
                party_spin.setValue(existing.get("party_size", 1))
                party_spin.setStyleSheet(spin_style)
                party_spin.setEnabled(in_preset)
                party_spin.setFixedWidth(52)

                def _toggle(state, dc=diff_combo, ps=party_spin):
                    dc.setEnabled(bool(state))
                    ps.setEnabled(bool(state))
                cb.stateChanged.connect(_toggle)

                grid.addWidget(cb, i, 0)
                grid.addWidget(img_lbl, i, 1)
                grid.addWidget(name_lbl, i, 2)
                grid.addWidget(diff_combo, i, 3)
                grid.addWidget(QLabel("×"), i, 4)
                grid.addWidget(party_spin, i, 5)

                row_widgets.append((fpath, cb, diff_combo, party_spin))

            scroll.setWidget(content)
            ed_layout.addWidget(scroll)

            ed_btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            ed_btns.button(QDialogButtonBox.StandardButton.Ok).setStyleSheet(
                "background-color: #6a3a8a; color: white; font-weight: bold; padding: 4px 14px; border-radius: 4px;")
            ed_btns.button(QDialogButtonBox.StandardButton.Cancel).setStyleSheet(
                "background-color: #3a3a3a; color: white; font-weight: bold; padding: 4px 14px; border-radius: 4px;")
            ed_btns.accepted.connect(edit_dlg.accept)
            ed_btns.rejected.connect(edit_dlg.reject)
            ed_layout.addWidget(ed_btns)

            if edit_dlg.exec() != QDialog.DialogCode.Accepted:
                return

            new_bosses = []
            for fpath, cb, diff_combo, party_spin in row_widgets:
                if cb.isChecked():
                    new_bosses.append({
                        "path": fpath,
                        "difficulty": diff_combo.currentText(),
                        "party_size": party_spin.value(),
                    })
            preset["bosses"] = new_bosses
            self.save_data()
            on_selected()

        def do_duplicate():
            row = preset_list.currentRow()
            if not (0 <= row < len(self.boss_presets)):
                QMessageBox.warning(dialog, "No Preset Selected", "Select a preset first.")
                return
            src = self.boss_presets[row]
            new_name, ok = QInputDialog.getText(dialog, "Duplicate Preset", "Name for the copy:",
                                                text=f"Copy of {src['name']}")
            if not ok or not new_name.strip():
                return
            new_preset = {"name": new_name.strip(), "bosses": copy.deepcopy(src["bosses"])}
            self.boss_presets.append(new_preset)
            self.save_data()
            preset_list.addItem(new_name.strip())
            preset_list.setCurrentRow(len(self.boss_presets) - 1)

        def do_save():
            bosses = [{"path": p, "difficulty": s["difficulty"], "party_size": s.get("party_size", 1)}
                      for p, _k, _r, s, _i in self._active_bosses(self.selected_char_id, self.actual_current_week_key)]
            if not bosses:
                QMessageBox.warning(dialog, "No Bosses", "No bosses are set for the current week.")
                return
            name, ok = QInputDialog.getText(dialog, "Preset Name", "Name for this preset:")
            if not ok or not name.strip():
                return
            self.boss_presets.append({"name": name.strip(), "bosses": bosses})
            self.save_data()
            preset_list.addItem(name.strip())

        def do_apply():
            row = preset_list.currentRow()
            if not (0 <= row < len(self.boss_presets)):
                QMessageBox.warning(dialog, "No Preset Selected", "Select a preset first.")
                return
            preset = self.boss_presets[row]
            cid = self.selected_char_id

            cal_dlg = QDialog(dialog)
            cal_dlg.setWindowTitle("Pick a week to apply the preset")
            cal_dlg.setStyleSheet("background-color: #1c1c1c; color: #e0e0e0;")
            cal_layout = QVBoxLayout(cal_dlg)
            cal = QCalendarWidget()
            cal.setGridVisible(True)
            cal.setStyleSheet("""
                QCalendarWidget QWidget { alternate-background-color: #252525; background-color: #1c1c1c; }
                QCalendarWidget QAbstractItemView:enabled { color: #e0e0e0; background-color: #1c1c1c;
                    selection-background-color: #6a3a8a; selection-color: white; }
                QCalendarWidget QMenu { background-color: #1a1a1a; color: white; }
                QCalendarWidget #qt_calendar_navigationbar { background-color: #1a1a1a; padding: 4px; }
                QCalendarWidget QToolButton { color: #e0e0e0; background-color: #2a2a2a; border: 1px solid #3a3a3a; border-radius: 4px; padding: 3px 8px; font-weight: bold; font-size: 13px; }
                QCalendarWidget QToolButton:hover { background-color: #6a3a8a; color: white; }
                QCalendarWidget QSpinBox { color: #e0e0e0; background-color: #2a2a2a; border: 1px solid #3a3a3a; border-radius: 4px; padding: 2px; font-size: 13px; }
            """)
            cal_layout.addWidget(cal)
            cal_btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            cal_btns.button(QDialogButtonBox.StandardButton.Ok).setStyleSheet(
                "background-color: #6a3a8a; color: white; font-weight: bold; padding: 4px 14px; border-radius: 4px;")
            cal_btns.button(QDialogButtonBox.StandardButton.Cancel).setStyleSheet(
                "background-color: #3a3a3a; color: white; font-weight: bold; padding: 4px 14px; border-radius: 4px;")
            cal_btns.accepted.connect(cal_dlg.accept)
            cal_btns.rejected.connect(cal_dlg.reject)
            cal_layout.addWidget(cal_btns)
            if cal_dlg.exec() != QDialog.DialogCode.Accepted:
                return

            selected_date = cal.selectedDate().toPyDate()
            target_thursday = selected_date - timedelta(days=(selected_date.weekday() - 3) % 7)
            wkey = target_thursday.strftime("%Y-%m-%d")

            for b in preset["bosses"]:
                self._upsert_stamp(cid, wkey, b["path"], difficulty=b["difficulty"],
                                   party_size=b.get("party_size", 1), is_deleted_marker=False)
            self.save_data()
            self.update_boss_schedule_calendar()
            dialog.accept()

        def do_delete():
            row = preset_list.currentRow()
            if not (0 <= row < len(self.boss_presets)):
                return
            self.boss_presets.pop(row)
            self.save_data()
            preset_list.takeItem(row)
            detail_lbl.setText("")

        btn_save.clicked.connect(do_save)
        btn_apply.clicked.connect(do_apply)
        btn_rename.clicked.connect(do_rename)
        btn_edit.clicked.connect(do_edit_bosses)
        btn_dup.clicked.connect(do_duplicate)
        btn_del.clicked.connect(do_delete)

        dialog.exec()

    def handle_add_all_bosses_to_date(self):
        if self.selected_char_id is None:
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Pick a week — all bosses will be added to it")
        dialog.setStyleSheet("background-color: #1c1c1c; color: #e0e0e0;")
        layout = QVBoxLayout(dialog)

        cal = QCalendarWidget()
        cal.setGridVisible(True)
        cal.setStyleSheet("""
            QCalendarWidget QWidget { alternate-background-color: #252525; background-color: #1c1c1c; }
            QCalendarWidget QAbstractItemView:enabled { color: #e0e0e0; background-color: #1c1c1c;
                selection-background-color: #27ae60; selection-color: white; }
            QCalendarWidget QMenu { background-color: #1a1a1a; color: white; }
            QCalendarWidget #qt_calendar_navigationbar { background-color: #1a1a1a; padding: 4px; }
            QCalendarWidget QToolButton { color: #e0e0e0; background-color: #2a2a2a; border: 1px solid #3a3a3a; border-radius: 4px; padding: 3px 8px; font-weight: bold; font-size: 13px; }
            QCalendarWidget QToolButton:hover { background-color: #27ae60; color: white; }
            QCalendarWidget QSpinBox { color: #e0e0e0; background-color: #2a2a2a; border: 1px solid #3a3a3a; border-radius: 4px; padding: 2px; font-size: 13px; }
        """)
        layout.addWidget(cal)

        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btn_box.button(QDialogButtonBox.StandardButton.Ok).setStyleSheet(
            "background-color: #27ae60; color: white; font-weight: bold; padding: 4px 14px; border-radius: 4px;")
        btn_box.button(QDialogButtonBox.StandardButton.Cancel).setStyleSheet(
            "background-color: #3a3a3a; color: white; font-weight: bold; padding: 4px 14px; border-radius: 4px;")
        btn_box.accepted.connect(dialog.accept)
        btn_box.rejected.connect(dialog.reject)
        layout.addWidget(btn_box)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        selected_date = cal.selectedDate().toPyDate()
        target_thursday = selected_date - timedelta(days=(selected_date.weekday() - 3) % 7)
        wkey = target_thursday.strftime("%Y-%m-%d")
        cid = self.selected_char_id

        # Stamp every week from the selected date up to and including the current week
        cursor = target_thursday
        while cursor <= self.actual_current_thursday:
            apply_wkey = cursor.strftime("%Y-%m-%d")
            for path, key, _raw in _boss_files():
                if key in MONTHLY_BOSSES:
                    continue
                self._upsert_stamp(cid, apply_wkey, path, difficulty=_default_difficulty(key),
                                   party_size=1, is_deleted_marker=False)
            cursor += timedelta(days=7)

        self.save_data()
        self.update_boss_schedule_calendar()

    def create_week_header_widget(self, winfo):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        m_lbl = QLabel(winfo["header"])
        m_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s_lbl = QLabel(winfo["sub"])
        s_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if winfo["is_current"]:
            m_lbl.setStyleSheet("font-weight: bold; color: #ff9900; font-size: 13px;")
            s_lbl.setStyleSheet("color: #ffb366; font-size: 11px; font-weight: bold;")
            tag = QLabel("[ CURRENT ]")
            tag.setStyleSheet("color: #ff9900; font-size: 9px; font-weight: bold;")
            tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(m_lbl)
            layout.addWidget(s_lbl)
            layout.addWidget(tag)
        else:
            m_lbl.setStyleSheet("font-weight: bold; color: #b3b3b3; font-size: 13px;")
            s_lbl.setStyleSheet("color: #666666; font-size: 11px;")
            layout.addWidget(m_lbl)
            layout.addWidget(s_lbl)
        return widget

    def _character_dialog(self, title, name="", job=None):
        """(name, class or None) from a small Name + Class dialog; None if cancelled."""
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        form = QFormLayout(dlg)
        name_edit = QLineEdit(name)
        job_combo = QComboBox()
        job_combo.addItems(["— not set —"] + sorted(FLAME_JOBS))
        if job in FLAME_JOBS:
            job_combo.setCurrentText(job)
        form.addRow("Name:", name_edit)
        form.addRow("Class:", job_combo)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() != QDialog.DialogCode.Accepted or not name_edit.text().strip():
            return None
        return name_edit.text().strip(), (job_combo.currentText() if job_combo.currentIndex() else None)

    def add_character_dialog(self):
        res = self._character_dialog("New Character")
        if res:
            self.char_id_counter += 1
            self.characters.append({"id": self.char_id_counter, "name": res[0], "job": res[1]})
            self.save_data()
            self.update_overview_calendar()

    def rename_character(self, char_id, current_name):
        """Edit button on a character card: name and class."""
        c = next((c for c in self.characters if c["id"] == char_id), None)
        if c is None:
            return
        res = self._character_dialog("Edit Character", c["name"], c.get("job"))
        if not res:
            return
        c["name"], c["job"] = res
        self.save_data()
        self.update_overview_calendar()

    def move_character_up(self, char_id):
        idx = next((i for i, c in enumerate(self.characters) if c["id"] == char_id), None)
        if idx is not None and idx > 0:
            self.characters[idx], self.characters[idx - 1] = self.characters[idx - 1], self.characters[idx]
            self.save_data()
            self.update_overview_calendar()

    def move_character_down(self, char_id):
        idx = next((i for i, c in enumerate(self.characters) if c["id"] == char_id), None)
        if idx is not None and idx < len(self.characters) - 1:
            self.characters[idx], self.characters[idx + 1] = self.characters[idx + 1], self.characters[idx]
            self.save_data()
            self.update_overview_calendar()

    def reorder_character_to(self, dragged_id, target_id):
        dragged_idx = next((i for i, c in enumerate(self.characters) if c["id"] == dragged_id), None)
        target_idx = next((i for i, c in enumerate(self.characters) if c["id"] == target_id), None)
        if dragged_idx is None or target_idx is None or dragged_idx == target_idx:
            return
        char = self.characters.pop(dragged_idx)
        if dragged_idx < target_idx:
            target_idx -= 1
        self.characters.insert(target_idx, char)
        self.save_data()
        self.update_overview_calendar()

    def _seren_state(self, char_id):
        """Seren's schedule entry for this character this week, or None if Seren isn't on it."""
        state, _ = self.resolve_boss_state_at_week(char_id, self.actual_current_week_key, _SEREN_PATH)
        return None if not state or state.get("is_deleted_marker", False) else state

    def _auto_complete_seren(self, char_id):
        """Tick Seren off this week if it's scheduled with a small party (bigger parties are checked by hand)."""
        if self._seren_follows_done(char_id):
            self.seren_completed_weeks.add(f"{char_id}|{self.actual_current_week_key}")

    def _seren_follows_done(self, char_id):
        """True when this character's Seren is ticked/unticked together with Mark Done (solo, or skip ON).
        Party Seren without skip is only ever changed by clicking its icon."""
        state = self._seren_state(char_id)
        if not state:
            return False
        char = next((c for c in self.characters if c["id"] == char_id), {})
        return bool(char.get("seren_auto")) or state.get("party_size", 1) <= SEREN_AUTO_COMPLETE_MAX_PARTY

    def toggle_seren_auto(self, char_id):
        """Per-character 'skip the manual Seren step': Complete All / Mark Done tick Seren off whatever the party size."""
        for c in self.characters:
            if c["id"] == char_id:
                c["seren_auto"] = not c.get("seren_auto", False)
                break
        self.save_data()
        self.update_overview_calendar()

    def toggle_seren_done(self, char_id):
        key = f"{char_id}|{self.actual_current_week_key}"
        if key in self.seren_completed_weeks:
            self.seren_completed_weeks.discard(key)
        else:
            self.seren_completed_weeks.add(key)
        self.save_data()
        self.update_overview_calendar()

    def toggle_char_complete(self, char_id):
        key = f"{char_id}|{self.actual_current_week_key}"
        if key in self.char_completed_weeks:
            self.char_completed_weeks.discard(key)
            if self._seren_follows_done(char_id):
                self.seren_completed_weeks.discard(key)
        else:
            self.char_completed_weeks.add(key)
            self._auto_complete_seren(char_id)
        self.save_data()
        self.update_overview_calendar()

    def complete_all_characters(self):
        for char in self.characters:
            if char.get("retired"):
                continue
            self.char_completed_weeks.add(f"{char['id']}|{self.actual_current_week_key}")
            self._auto_complete_seren(char["id"])
        self.save_data()
        self.update_overview_calendar()

    def toggle_char_complete_for_week(self, char_id, week_key):
        if week_key > self.actual_current_week_key:
            return
        key = f"{char_id}|{week_key}"
        if key in self.char_completed_weeks:
            self.char_completed_weeks.discard(key)
        else:
            self.char_completed_weeks.add(key)
        self.save_data()
        self.update_boss_schedule_calendar()
        self.update_overview_calendar()

    def _is_char_excluded_at_week(self, char_id, week_key):
        """Return whether a character was meso-excluded during a given week, using recorded history."""
        history = self.char_exclusion_history.get(char_id, [])
        if not history:
            char = next((c for c in self.characters if c["id"] == char_id), None)
            return bool(char and char.get("meso_excluded", False))
        relevant = [h for h in history if h["week_key"] <= week_key]
        if not relevant:
            return False
        return relevant[-1]["excluded"]

    def _drop_rate_at_week(self, char_id, week_key):
        """Drop rate % in effect that week, from recorded history. Weeks before the first
        entry use the first recorded rate. None if never set."""
        history = self.char_drop_rate_history.get(char_id)
        if not history:
            return None
        relevant = [h for h in history if h["week_key"] <= week_key]
        return (relevant[-1] if relevant else history[0])["rate"]

    @staticmethod
    def _drop_rate_bracket(rate):
        """Bracket of 20: 0-20, 21-40, 41-60, … Returns (sort_key, label)."""
        b = max(rate - 1, 0) // 20
        return b, f"{0 if b == 0 else b * 20 + 1}-{(b + 1) * 20}%"

    def set_char_drop_rate(self, char_id):
        current = self._drop_rate_at_week(char_id, self.actual_current_week_key)
        if current is None:
            prompt = "Item drop rate %\n(first time: also counts for ALL your past weeks)"
        else:
            prompt = (f"Item drop rate %\n(applies from this week on — earlier weeks keep what they had, "
                      f"currently {current}%)")
        rate, ok = QInputDialog.getInt(self, "Drop Rate", prompt,
                                       value=current if current is not None else 0, min=0, max=2000)
        if not ok:
            return
        history = self.char_drop_rate_history.setdefault(char_id, [])
        history[:] = [h for h in history if h["week_key"] != self.actual_current_week_key]
        history.append({"week_key": self.actual_current_week_key, "rate": rate})
        history.sort(key=lambda h: h["week_key"])
        self.save_data()
        self.update_overview_calendar()

    def _toggle_retired_view(self):
        self._show_retired = not getattr(self, "_show_retired", False)
        self.return_to_overview()

    def open_drop_search(self):
        """Every logged item drop, filtered by character / category / item."""
        names = {c["id"]: c["name"] + (" (retired)" if c.get("retired") else "") for c in self.characters}
        boss_names = {key: disp for _p, key, disp in _boss_files()}
        state_text = {0: "Obtained", 1: "Not collected", 2: "Ignored"}
        rows = []  # (week, char_id, item, category, boss, state)
        for (cid, wkey), items in self.saved_item_drops.items():
            if cid not in names:
                continue
            for it in items:
                item = os.path.splitext(os.path.basename(it["path"]))[0]
                bkey, _, diff = (it.get("boss_key") or "").partition("|")
                boss = f"{boss_names.get(bkey, bkey)} ({diff})" if bkey else "—"
                rows.append((wkey, cid, item, _item_category(item), boss, _item_state(it)))
        rows.sort(key=lambda r: r[0], reverse=True)

        dlg = QDialog(self)
        dlg.setWindowTitle("Drop Search")
        dlg.resize(820, 560)
        dlg.setStyleSheet("QDialog { background-color: #161616; } QLabel { color: #e0e0e0; }"
                          " QComboBox { background-color: #222222; color: #e0e0e0; border: 1px solid #3a3a3a;"
                          " border-radius: 3px; padding: 3px 6px; min-width: 150px; }")
        lay = QVBoxLayout(dlg)
        filters = QHBoxLayout()
        cb_char, cb_cat, cb_item = QComboBox(), QComboBox(), QComboBox()
        cb_char.addItem("All characters", None)
        for c in self.characters:
            cb_char.addItem(names[c["id"]], c["id"])
        cb_cat.addItem("All categories", None)
        for cat, _color, _n in ITEM_CATEGORIES:
            cb_cat.addItem(cat, cat)
        for label, cb in (("Character:", cb_char), ("Category:", cb_cat), ("Item:", cb_item)):
            filters.addWidget(QLabel(label))
            filters.addWidget(cb)
        filters.addStretch()
        lay.addLayout(filters)
        summary = QLabel("")
        summary.setStyleSheet("color: #2ecc71; font-weight: bold; padding: 4px 0;")
        lay.addWidget(summary)
        table = QTableWidget(0, 5)
        table.setHorizontalHeaderLabels(["Week", "Character", "Item", "Boss", "Status"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setStyleSheet("QTableWidget { background-color: #1a1a1a; color: #e0e0e0; gridline-color: #2a2a2a; }"
                            " QHeaderView::section { background-color: #252525; color: #e67e22; font-weight: bold; }")
        lay.addWidget(table)

        def fill_items():
            cat, keep = cb_cat.currentData(), cb_item.currentData()
            cb_item.blockSignals(True)
            cb_item.clear()
            cb_item.addItem("All items", None)
            for item in sorted({r[2] for r in rows if cat is None or r[3] == cat}, key=str.lower):
                cb_item.addItem(item, item)
            cb_item.setCurrentIndex(max(cb_item.findData(keep), 0))
            cb_item.blockSignals(False)

        def refresh():
            cid, cat, item = cb_char.currentData(), cb_cat.currentData(), cb_item.currentData()
            hits = [r for r in rows if (cid is None or r[1] == cid) and (cat is None or r[3] == cat)
                    and (item is None or r[2] == item)]
            got = sum(1 for r in hits if r[5] == 0)
            summary.setText(f"{got} obtained  •  {len(hits)} drops logged"
                            f"  •  {len({(r[0], r[1]) for r in hits})} character-weeks")
            table.setRowCount(len(hits))
            for i, (wkey, rcid, it, _cat, boss, st) in enumerate(hits):
                for col, text in enumerate((wkey, names[rcid], it, boss, state_text.get(st, "?"))):
                    table.setItem(i, col, QTableWidgetItem(text))

        cb_cat.currentIndexChanged.connect(lambda _i: (fill_items(), refresh()))
        cb_char.currentIndexChanged.connect(lambda _i: refresh())
        cb_item.currentIndexChanged.connect(lambda _i: refresh())
        fill_items()
        refresh()
        dlg.exec()

    def toggle_meso_exclude(self, char_id):
        """Right-click cycle: normal → CW (meso excluded) → retired → normal.
        Retired chars stay in self.characters so their past runs still count in statistics."""
        for c in self.characters:
            if c["id"] == char_id:
                if c.get("retired"):
                    c["retired"] = False
                    new_state = False
                elif c.get("meso_excluded", False):
                    c["retired"] = True
                    break
                else:
                    new_state = True
                if new_state != c.get("meso_excluded", False):
                    c["meso_excluded"] = new_state
                    history = self.char_exclusion_history.setdefault(char_id, [])
                    history.append({"week_key": self.actual_current_week_key, "excluded": new_state})
                break
        self.save_data()
        self._stats_dirty = True
        self.update_overview_calendar()

    def _refresh_char_tasks_tab(self):
        if not hasattr(self, '_char_todo_layout') or self.selected_char_id is None:
            return
        for layout in (self._char_todo_layout, self._char_done_layout):
            while layout.count():
                item = layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
        tasks = self.char_tasks.get(self.selected_char_id, [])
        done_count = sum(1 for t in tasks if t["done"])
        char = next((c for c in self.characters if c["id"] == self.selected_char_id), None)
        name = char["name"] if char else "Character"
        self.char_tasks_header.setText(f"Tasks for {name}  —  {done_count}/{len(tasks)} done")
        allow_reorder = (self.tasks_sort_mode == "manual")
        undone = self._sort_indexed([(i, t) for i, t in enumerate(tasks) if not t["done"]], self.tasks_sort_mode, "text")
        done = self._sort_indexed([(i, t) for i, t in enumerate(tasks) if t["done"]], self.tasks_sort_mode, "text")
        for idx, task in undone + done:
            is_done = task["done"]
            target_layout = self._char_done_layout if is_done else self._char_todo_layout
            container = self._char_done_container if is_done else self._char_todo_container
            move_fn = lambda ii, dd: self._move_char_task(ii, dd)
            row = self._make_task_row(
                task,
                on_check=lambda state, i=idx: self._on_char_task_check(i, state),
                on_up=lambda _, i=idx: self._move_char_task(i, -1),
                on_down=lambda _, i=idx: self._move_char_task(i, 1),
                on_edit=lambda _, i=idx: self._edit_char_task(i),
                on_delete=lambda _, i=idx: self._delete_char_task(i),
                on_link=lambda _, i=idx: self._link_char_task(i),
                on_drag_press=lambda e, i=idx, mf=move_fn, c=container: self._task_drag_start(e, i, mf, c),
                allow_reorder=allow_reorder,
            )
            target_layout.addWidget(row)

    def _on_char_task_check(self, task_idx, state):
        if self.selected_char_id is None:
            return
        tasks = self.char_tasks.get(self.selected_char_id, [])
        if 0 <= task_idx < len(tasks):
            done = (state != 0)
            task = tasks[task_idx]
            task["done"] = done
            task["closed"] = self._today_str() if done else None
            self._sync_linked_upgrade_from_task(task, done)
            self.save_data()
            self._refresh_char_tasks_tab()

    def _link_char_task(self, task_idx):
        tasks = self.char_tasks.get(self.selected_char_id, [])
        if not (0 <= task_idx < len(tasks)):
            return
        task = tasks[task_idx]
        if task.get("linked"):
            task["linked"] = None
        else:
            link = self._prompt_pick_item_upgrade_link(default_char_id=self.selected_char_id)
            if link is None:
                return
            task["linked"] = link
        self.save_data()
        self._refresh_char_tasks_tab()

    def _add_char_task(self):
        if self.selected_char_id is None:
            return
        text, ok = QInputDialog.getText(self, "Add Task", "Task description:")
        if not ok or not text.strip():
            return
        self.char_tasks.setdefault(self.selected_char_id, []).append(
            {"text": text.strip(), "done": False, "opened": self._today_str(), "closed": None})
        self.save_data()
        self._refresh_char_tasks_tab()

    def _delete_char_task(self, idx):
        if self.selected_char_id is None:
            return
        tasks = self.char_tasks.get(self.selected_char_id, [])
        if 0 <= idx < len(tasks):
            tasks.pop(idx)
            self.save_data()
            self._refresh_char_tasks_tab()

    def _make_task_row(self, task, on_check, on_up, on_down, on_edit, on_delete, on_link=None, on_drag_press=None, allow_reorder=True):
        row_w = QWidget()
        row_w.setStyleSheet("background: transparent;")
        row_l = QHBoxLayout(row_w)
        row_l.setContentsMargins(2, 1, 0, 1)
        row_l.setSpacing(2)
        if on_drag_press is not None and allow_reorder:
            handle = QLabel("⠿")
            handle.setFixedWidth(14)
            handle.setCursor(Qt.CursorShape.SizeVerCursor)
            handle.setStyleSheet("color: #555566; font-size: 13px; background: transparent;")
            handle.mousePressEvent = on_drag_press
            row_l.addWidget(handle)
        cb = QCheckBox(task["text"])
        cb.setChecked(task["done"])
        tc = "#888888" if task["done"] else "#cccccc"
        cb.setStyleSheet(
            f"QCheckBox {{ color: {tc}; font-size: 13px; background: transparent; }}"
            "QCheckBox::indicator { width: 16px; height: 16px; }")
        cb.stateChanged.connect(on_check)
        row_l.addWidget(cb)
        opened = task.get("opened")
        closed = task.get("closed")
        if opened or closed:
            date_text = f"Opened {self._fmt_dt_short(opened)}" if opened else ""
            if task["done"] and closed:
                closed_text = f"Closed {self._fmt_dt_short(closed)}"
                date_text = f"{date_text}  ·  {closed_text}" if date_text else closed_text
            date_lbl = QLabel(date_text)
            date_lbl.setStyleSheet("color: #666666; font-size: 10px; background: transparent;")
            row_l.addWidget(date_lbl)

        link = task.get("linked")
        if link:
            entries = self.char_item_results.get(link.get("char_id"), [])
            item_idx, upg_idx = link.get("item_idx", -1), link.get("upg_idx", -1)
            item_name = entries[item_idx].get("item", "?") if 0 <= item_idx < len(entries) else "?"
            upgrades = entries[item_idx].get("upgrades", []) if 0 <= item_idx < len(entries) else []
            upg_type = upgrades[upg_idx].get("upgrade_type", "?") if 0 <= upg_idx < len(upgrades) else "?"
            link_lbl = QPushButton(f"🔗 {item_name} ({upg_type})")
            link_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
            link_lbl.setToolTip("Go to this Item Result")
            link_lbl.setStyleSheet(
                "QPushButton { color: #5599cc; font-size: 10px; background: transparent; border: none; padding: 0; }"
                "QPushButton:hover { color: #7fb8e0; text-decoration: underline; }")
            link_lbl.clicked.connect(lambda _, ln=link: self._goto_linked_item_result(ln))
            row_l.addWidget(link_lbl)

        row_l.addStretch(1)
        if allow_reorder:
            nav_s = ("QPushButton { background-color: #252535; color: #7777aa; border-radius: 3px;"
                     " font-size: 9px; border: none; }"
                     "QPushButton:hover { background-color: #353555; color: #aaaadd; }")
            for sym, fn in (("▲", on_up), ("▼", on_down)):
                b = QPushButton(sym)
                b.setFixedSize(18, 18)
                b.setStyleSheet(nav_s)
                b.clicked.connect(fn)
                row_l.addWidget(b)
        if on_link is not None:
            link_b = QPushButton("🔗")
            link_b.setFixedSize(20, 18)
            if link:
                link_b.setToolTip("Linked to an Item Result upgrade — click to unlink")
                link_b.setStyleSheet(
                    "QPushButton { background-color: #1a3a1a; color: #2ecc71; border-radius: 3px;"
                    " font-size: 11px; border: none; }"
                    "QPushButton:hover { background-color: #1e5c1e; }")
            else:
                link_b.setToolTip("Link to an Item Result upgrade (optional)")
                link_b.setStyleSheet(
                    "QPushButton { background-color: #2a2a2a; color: #666666; border-radius: 3px;"
                    " font-size: 11px; border: none; }"
                    "QPushButton:hover { background-color: #3a3a3a; color: #aaaaaa; }")
            link_b.clicked.connect(on_link)
            row_l.addWidget(link_b)
        edit_b = QPushButton("✎")
        edit_b.setFixedSize(20, 18)
        edit_b.setStyleSheet(
            "QPushButton { background-color: #1a2535; color: #5599cc; border-radius: 3px;"
            " font-size: 12px; border: none; }"
            "QPushButton:hover { background-color: #253545; }")
        edit_b.clicked.connect(on_edit)
        row_l.addWidget(edit_b)
        del_b = QPushButton("×")
        del_b.setFixedSize(20, 18)
        del_b.setStyleSheet(
            "QPushButton { background-color: #3a1a1a; color: #ff6666; border-radius: 3px;"
            " font-size: 13px; font-weight: bold; border: none; }"
            "QPushButton:hover { background-color: #5a2222; }")
        del_b.clicked.connect(on_delete)
        row_l.addWidget(del_b)
        return row_w

    def _move_char_task(self, actual_idx, direction):
        if self.selected_char_id is None:
            return None
        tasks = self.char_tasks.get(self.selected_char_id, [])
        if not (0 <= actual_idx < len(tasks)):
            return None
        done = tasks[actual_idx]["done"]
        same_cat = [i for i, t in enumerate(tasks) if t["done"] == done]
        if actual_idx not in same_cat:
            return None
        pos = same_cat.index(actual_idx)
        target_pos = pos + direction
        if not (0 <= target_pos < len(same_cat)):
            return None
        target_idx = same_cat[target_pos]
        tasks[actual_idx], tasks[target_idx] = tasks[target_idx], tasks[actual_idx]
        self.save_data()
        self._refresh_char_tasks_tab()
        return target_idx

    def _edit_char_task(self, actual_idx):
        if self.selected_char_id is None:
            return
        tasks = self.char_tasks.get(self.selected_char_id, [])
        if not (0 <= actual_idx < len(tasks)):
            return
        text, ok = QInputDialog.getText(self, "Edit Task", "Task description:", text=tasks[actual_idx]["text"])
        if ok and text.strip():
            tasks[actual_idx]["text"] = text.strip()
            self.save_data()
            self._refresh_char_tasks_tab()

    def _task_drag_start(self, event, actual_idx, move_fn, container):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        event.accept()
        self._task_drag_state = {
            "actual_idx": actual_idx,
            "last_y": event.globalPosition().y(),
            "move_fn": move_fn,
            "container": container,
        }
        container.grabMouse()

    def _task_drag_move(self, event):
        state = self._task_drag_state
        if not state:
            return
        delta = event.globalPosition().y() - state["last_y"]
        if abs(delta) < 22:
            return
        direction = -1 if delta < 0 else 1
        new_idx = state["move_fn"](state["actual_idx"], direction)
        if new_idx is not None:
            state["actual_idx"] = new_idx
        state["last_y"] = event.globalPosition().y()

    def _task_drag_end(self):
        if self._task_drag_state:
            try:
                self._task_drag_state["container"].releaseMouse()
            except Exception:
                pass
        self._task_drag_state = None

    def eventFilter(self, obj, event):
        tracked = {
            getattr(self, '_char_todo_container', None),
            getattr(self, '_char_done_container', None),
            getattr(self, '_global_todo_rows_container', None),
            getattr(self, '_global_done_rows_container', None),
            getattr(self, '_all_todo_container', None),
            getattr(self, '_all_done_container', None),
        }
        tracked.discard(None)
        if obj in tracked and self._task_drag_state:
            t = event.type()
            if t == QEvent.Type.MouseMove:
                self._task_drag_move(event)
                return True
            if t == QEvent.Type.MouseButtonRelease:
                self._task_drag_end()
                return True
        return super().eventFilter(obj, event)

    def build_all_tasks_page(self):
        page = QWidget()
        page.setStyleSheet("background-color: #121212;")
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        btn_bar = QWidget()
        btn_bar.setStyleSheet("background-color: #1a1a1a; border-bottom: 1px solid #2a2a2a;")
        bbl = QHBoxLayout(btn_bar)
        bbl.setContentsMargins(16, 8, 16, 8)
        btn_add_g = QPushButton("+ Add General Task")
        btn_add_g.setStyleSheet(
            "QPushButton { background-color: #1a3a2a; color: #2ecc71; border-radius: 3px;"
            " padding: 4px 14px; font-size: 12px; font-weight: bold; border: 1px solid #2ecc71; }"
            "QPushButton:hover { background-color: #2a4a3a; }")
        btn_add_g.clicked.connect(self._add_global_task)
        bbl.addWidget(btn_add_g)
        bbl.addSpacing(8)
        btn_add_c = QPushButton("+ Add Character Task")
        btn_add_c.setStyleSheet(
            "QPushButton { background-color: #1a2a3a; color: #5599cc; border-radius: 3px;"
            " padding: 4px 14px; font-size: 12px; font-weight: bold; border: 1px solid #5599cc; }"
            "QPushButton:hover { background-color: #253545; }")
        btn_add_c.clicked.connect(self._add_char_task_from_global)
        bbl.addWidget(btn_add_c)
        bbl.addStretch()
        self._global_tasks_sort_combo = self._make_sort_combo(self.tasks_sort_mode, self._set_tasks_sort_mode)
        bbl.addWidget(self._global_tasks_sort_combo)
        root.addWidget(btn_bar)

        tab_bar = QTabWidget()
        tab_bar.setStyleSheet(
            "QTabWidget::pane { border: none; background: #121212; }"
            "QTabBar::tab { background: #1a1a1a; color: #aaaaaa; padding: 8px 24px; font-size: 13px; }"
            "QTabBar::tab:selected { background: #121212; color: #e67e22; border-bottom: 2px solid #e67e22; }"
            "QTabBar::tab:hover { background: #222222; }")

        for main_lay_attr, main_cont_attr, frame_attr, rows_lay_attr, rows_cont_attr, label in (
            ("_all_todo_layout", "_all_todo_container", "_global_todo_frame", "_global_todo_rows_layout", "_global_todo_rows_container", "To Do"),
            ("_all_done_layout", "_all_done_container", "_global_done_frame", "_global_done_rows_layout", "_global_done_rows_container", "Completed"),
        ):
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setStyleSheet("background: transparent; border: none;")
            main_cont = QWidget()
            main_cont.setStyleSheet("background-color: #121212;")
            main_lay = QVBoxLayout(main_cont)
            main_lay.setContentsMargins(24, 18, 24, 24)
            main_lay.setSpacing(16)
            main_lay.setAlignment(Qt.AlignmentFlag.AlignTop)
            setattr(self, main_lay_attr, main_lay)
            setattr(self, main_cont_attr, main_cont)
            main_cont.installEventFilter(self)

            gframe = QFrame()
            gframe.setStyleSheet("background-color: #1a1a2a; border: 1px solid #2a2a3a; border-radius: 6px;")
            gfl = QVBoxLayout(gframe)
            gfl.setContentsMargins(16, 12, 16, 14)
            gfl.setSpacing(6)
            ghdr = QLabel("General Tasks")
            ghdr.setStyleSheet("color: #7777cc; font-size: 14px; font-weight: bold; background: transparent; border: none;")
            gfl.addWidget(ghdr)
            gsep = QFrame()
            gsep.setFrameShape(QFrame.Shape.HLine)
            gsep.setStyleSheet("background-color: #2a2a3a; border: none;")
            gsep.setFixedHeight(1)
            gfl.addWidget(gsep)
            rows_cont = QWidget()
            rows_cont.setStyleSheet("background: transparent;")
            rows_lay = QVBoxLayout(rows_cont)
            rows_lay.setContentsMargins(0, 2, 0, 2)
            rows_lay.setSpacing(4)
            rows_lay.setAlignment(Qt.AlignmentFlag.AlignTop)
            setattr(self, frame_attr, gframe)
            setattr(self, rows_lay_attr, rows_lay)
            setattr(self, rows_cont_attr, rows_cont)
            rows_cont.installEventFilter(self)
            gfl.addWidget(rows_cont)

            sc.setWidget(main_cont)
            tab_bar.addTab(sc, label)

        root.addWidget(tab_bar)
        self.view_stack.addWidget(page)

    def update_all_tasks_page(self):
        self._all_tasks_update_in_progress = True
        for layout, gframe in (
            (self._all_todo_layout, self._global_todo_frame),
            (self._all_done_layout, self._global_done_frame),
        ):
            while layout.count():
                item = layout.takeAt(0)
                w = item.widget()
                if w and w is not gframe:
                    w.deleteLater()
            layout.addWidget(gframe)

        self._refresh_global_tasks_section()

        any_todo = any_done = False
        for char in self.characters:
            cid = char["id"]
            tasks = self.char_tasks.get(cid, [])
            done_total = sum(1 for t in tasks if t["done"])
            total = len(tasks)
            uncompleted = self._sort_indexed([(i, t) for i, t in enumerate(tasks) if not t["done"]], self.tasks_sort_mode, "text")
            completed_t = self._sort_indexed([(i, t) for i, t in enumerate(tasks) if t["done"]], self.tasks_sort_mode, "text")
            for layout, items, drag_cont in (
                (self._all_todo_layout, uncompleted, self._all_todo_container),
                (self._all_done_layout, completed_t, self._all_done_container),
            ):
                if not items:
                    continue
                if layout is self._all_todo_layout:
                    any_todo = True
                else:
                    any_done = True
                frame = QFrame()
                frame.setStyleSheet("background-color: #1a1a1a; border: 1px solid #2a2a2a; border-radius: 6px;")
                fl = QVBoxLayout(frame)
                fl.setContentsMargins(16, 12, 16, 14)
                fl.setSpacing(6)
                hdr_color = "#2ecc71" if total > 0 and done_total == total else "#e67e22"
                hdr_btn = QPushButton(f"➔ {char['name']}  —  {done_total}/{total} done")
                hdr_btn.setStyleSheet(
                    f"QPushButton {{ color: {hdr_color}; font-size: 14px; font-weight: bold;"
                    " background: transparent; border: none; text-align: left; padding: 0; }}"
                    "QPushButton:hover { text-decoration: underline; }")
                hdr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                hdr_btn.clicked.connect(lambda _, c=cid: self._goto_char_from_tasks(c))
                fl.addWidget(hdr_btn)
                sep = QFrame()
                sep.setFrameShape(QFrame.Shape.HLine)
                sep.setStyleSheet("background-color: #2a2a2a; border: none;")
                sep.setFixedHeight(1)
                fl.addWidget(sep)
                for idx, task in items:
                    move_fn = lambda ii, dd, c=cid: self._move_char_task_global(c, ii, dd)
                    row = self._make_task_row(
                        task,
                        on_check=lambda state, c=cid, i=idx: self._toggle_all_tasks_item(c, i, state),
                        on_up=lambda _, c=cid, i=idx: self._move_char_task_global(c, i, -1),
                        on_down=lambda _, c=cid, i=idx: self._move_char_task_global(c, i, 1),
                        on_edit=lambda _, c=cid, i=idx: self._edit_char_task_global(c, i),
                        on_delete=lambda _, c=cid, i=idx: self._delete_char_task_global(c, i),
                        on_link=lambda _, c=cid, i=idx: self._link_char_task_global(c, i),
                        on_drag_press=lambda e, i=idx, mf=move_fn, dc=drag_cont: self._task_drag_start(e, i, mf, dc),
                        allow_reorder=(self.tasks_sort_mode == "manual"),
                    )
                    fl.addWidget(row)
                if layout is self._all_todo_layout:
                    btn_inline = QPushButton("+ Add Task")
                    btn_inline.setStyleSheet(
                        "QPushButton { background: transparent; color: #555555; border: none;"
                        " font-size: 11px; text-align: left; padding: 2px 0; }"
                        "QPushButton:hover { color: #aaaaaa; }")
                    btn_inline.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn_inline.clicked.connect(lambda _, c=cid, n=char["name"]: self._add_task_inline(c, n))
                    fl.addWidget(btn_inline)
                layout.addWidget(frame)

        if not any_todo and not any(not t["done"] for t in self.global_tasks):
            e = QLabel("No pending tasks")
            e.setStyleSheet("color: #444444; font-size: 14px; background: transparent;")
            self._all_todo_layout.addWidget(e)
        if not any_done and not any(t["done"] for t in self.global_tasks):
            e = QLabel("No completed tasks yet")
            e.setStyleSheet("color: #444444; font-size: 14px; background: transparent;")
            self._all_done_layout.addWidget(e)
        self._all_tasks_update_in_progress = False

    def _toggle_all_tasks_item(self, char_id, task_idx, state):
        if self._all_tasks_update_in_progress:
            return
        tasks = self.char_tasks.get(char_id, [])
        if 0 <= task_idx < len(tasks):
            done = (state != 0)
            task = tasks[task_idx]
            task["done"] = done
            task["closed"] = self._today_str() if done else None
            self._sync_linked_upgrade_from_task(task, done)
            self.save_data()
            self.update_all_tasks_page()

    def _link_char_task_global(self, cid, task_idx):
        tasks = self.char_tasks.get(cid, [])
        if not (0 <= task_idx < len(tasks)):
            return
        task = tasks[task_idx]
        if task.get("linked"):
            task["linked"] = None
        else:
            link = self._prompt_pick_item_upgrade_link(default_char_id=cid)
            if link is None:
                return
            task["linked"] = link
        self.save_data()
        self.update_all_tasks_page()

    def _refresh_global_tasks_section(self):
        if not hasattr(self, '_global_todo_rows_layout'):
            return
        for layout in (self._global_todo_rows_layout, self._global_done_rows_layout):
            while layout.count():
                item = layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
        todo_items = self._sort_indexed([(i, t) for i, t in enumerate(self.global_tasks) if not t["done"]], self.tasks_sort_mode, "text")
        done_items = self._sort_indexed([(i, t) for i, t in enumerate(self.global_tasks) if t["done"]], self.tasks_sort_mode, "text")
        self._global_todo_frame.setVisible(bool(todo_items))
        self._global_done_frame.setVisible(bool(done_items))
        allow_reorder = (self.tasks_sort_mode == "manual")
        for layout, items, container in (
            (self._global_todo_rows_layout, todo_items, self._global_todo_rows_container),
            (self._global_done_rows_layout, done_items, self._global_done_rows_container),
        ):
            for idx, task in items:
                move_fn = lambda ii, dd: self._move_global_task(ii, dd)
                row = self._make_task_row(
                    task,
                    on_check=lambda state, i=idx: self._toggle_global_task(i, state),
                    on_up=lambda _, i=idx: self._move_global_task(i, -1),
                    on_down=lambda _, i=idx: self._move_global_task(i, 1),
                    on_edit=lambda _, i=idx: self._edit_global_task(i),
                    on_delete=lambda _, i=idx: self._delete_global_task(i),
                    on_drag_press=lambda e, i=idx, mf=move_fn, c=container: self._task_drag_start(e, i, mf, c),
                    allow_reorder=allow_reorder,
                )
                layout.addWidget(row)

    def _add_task_inline(self, cid, char_name):
        text, ok = QInputDialog.getText(self, "Add Task", f"Task for {char_name}:")
        if not ok or not text.strip():
            return
        self.char_tasks.setdefault(cid, []).append(
            {"text": text.strip(), "done": False, "opened": self._today_str(), "closed": None})
        self.save_data()
        self.update_all_tasks_page()

    def _add_char_task_from_global(self):
        if not self.characters:
            return
        names = [c["name"] for c in self.characters]
        name, ok = QInputDialog.getItem(self, "Select Character", "Add task to:", names, 0, False)
        if not ok:
            return
        char = next((c for c in self.characters if c["name"] == name), None)
        if not char:
            return
        text, ok2 = QInputDialog.getText(self, "Add Task", f"Task for {name}:")
        if not ok2 or not text.strip():
            return
        self.char_tasks.setdefault(char["id"], []).append(
            {"text": text.strip(), "done": False, "opened": self._today_str(), "closed": None})
        self.save_data()
        self.update_all_tasks_page()

    def _add_global_task(self):
        text, ok = QInputDialog.getText(self, "Add General Task", "Task description:")
        if not ok or not text.strip():
            return
        self.global_tasks.append({"text": text.strip(), "done": False, "opened": self._today_str(), "closed": None})
        self.save_data()
        self._refresh_global_tasks_section()

    def _toggle_global_task(self, idx, state):
        if 0 <= idx < len(self.global_tasks):
            done = (state != 0)
            task = self.global_tasks[idx]
            task["done"] = done
            task["closed"] = self._today_str() if done else None
            self._sync_linked_upgrade_from_task(task, done)
            self.save_data()
            self._refresh_global_tasks_section()

    def _move_global_task(self, actual_idx, direction):
        if not (0 <= actual_idx < len(self.global_tasks)):
            return None
        done = self.global_tasks[actual_idx]["done"]
        same_cat = [i for i, t in enumerate(self.global_tasks) if t["done"] == done]
        if actual_idx not in same_cat:
            return None
        pos = same_cat.index(actual_idx)
        target_pos = pos + direction
        if not (0 <= target_pos < len(same_cat)):
            return None
        target_idx = same_cat[target_pos]
        self.global_tasks[actual_idx], self.global_tasks[target_idx] = (
            self.global_tasks[target_idx], self.global_tasks[actual_idx])
        self.save_data()
        self._refresh_global_tasks_section()
        return target_idx

    def _edit_global_task(self, idx):
        if not (0 <= idx < len(self.global_tasks)):
            return
        text, ok = QInputDialog.getText(
            self, "Edit Task", "Task description:", text=self.global_tasks[idx]["text"])
        if ok and text.strip():
            self.global_tasks[idx]["text"] = text.strip()
            self.save_data()
            self._refresh_global_tasks_section()

    def _delete_global_task(self, idx):
        if 0 <= idx < len(self.global_tasks):
            self.global_tasks.pop(idx)
            self.save_data()
            self._refresh_global_tasks_section()

    def _move_char_task_global(self, cid, actual_idx, direction):
        tasks = self.char_tasks.get(cid, [])
        if not (0 <= actual_idx < len(tasks)):
            return None
        done = tasks[actual_idx]["done"]
        same_cat = [i for i, t in enumerate(tasks) if t["done"] == done]
        if actual_idx not in same_cat:
            return None
        pos = same_cat.index(actual_idx)
        target_pos = pos + direction
        if not (0 <= target_pos < len(same_cat)):
            return None
        ti = same_cat[target_pos]
        tasks[actual_idx], tasks[ti] = tasks[ti], tasks[actual_idx]
        self.save_data()
        self.update_all_tasks_page()
        return ti

    def _edit_char_task_global(self, cid, actual_idx):
        tasks = self.char_tasks.get(cid, [])
        if not (0 <= actual_idx < len(tasks)):
            return
        text, ok = QInputDialog.getText(self, "Edit Task", "Task description:", text=tasks[actual_idx]["text"])
        if ok and text.strip():
            tasks[actual_idx]["text"] = text.strip()
            self.save_data()
            self.update_all_tasks_page()

    def _delete_char_task_global(self, cid, actual_idx):
        tasks = self.char_tasks.get(cid, [])
        if 0 <= actual_idx < len(tasks):
            tasks.pop(actual_idx)
            self.save_data()
            self.update_all_tasks_page()

    def _goto_char_from_tasks(self, char_id):
        for idx, btn in self._tab_buttons.items():
            btn.setChecked(idx == 0)
        self.inline_calendar_drawer.setVisible(False)
        self.enter_character_boss_view(char_id)
        self.boss_schedule_stats_tabs.setCurrentIndex(0)

    def _goto_linked_item_result(self, link):
        if not link:
            return
        char_id = link.get("char_id")
        if not any(c["id"] == char_id for c in self.characters):
            return
        entries = self.char_item_results.get(char_id, [])
        item_idx, upg_idx = link.get("item_idx", -1), link.get("upg_idx", -1)
        is_done = False
        if 0 <= item_idx < len(entries):
            upgrades = entries[item_idx].get("upgrades", [])
            if 0 <= upg_idx < len(upgrades):
                is_done = upgrades[upg_idx].get("done", False)
        self.switch_global_tab(5)
        if hasattr(self, '_item_results_tabs'):
            self._item_results_tabs.setCurrentIndex(1 if is_done else 0)

    def _prompt_add_item_dialog(self, title):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setStyleSheet("background-color: #1c1c1c; color: #e0e0e0;")
        layout = QVBoxLayout(dialog)
        layout.setSpacing(8)

        def add_row(label_text, widget):
            row = QHBoxLayout()
            lbl = QLabel(label_text)
            lbl.setFixedWidth(90)
            lbl.setStyleSheet("color: #aaaaaa; font-size: 12px;")
            row.addWidget(lbl)
            row.addWidget(widget, 1)
            layout.addLayout(row)

        field_style = "QLineEdit { background-color: #2a2a2a; color: white; border: 1px solid #3a3a3a; border-radius: 4px; padding: 4px 6px; }"

        item_field = QLineEdit()
        item_field.setStyleSheet(field_style)
        add_row("Item:", item_field)

        upgrade_field = QLineEdit()
        upgrade_field.setPlaceholderText("e.g. Bonus Stats")
        upgrade_field.setStyleSheet(field_style)

        upgrade_list = QListWidget()
        upgrade_list.setStyleSheet(
            "QListWidget { background-color: #2a2a2a; color: white; border: 1px solid #3a3a3a; border-radius: 4px; }"
            "QListWidget::item { padding: 2px 4px; }"
            "QListWidget::item:selected { background-color: #3a4a5a; }")
        upgrade_list.setFixedHeight(90)

        btn_add_upgrade = QPushButton("+ Add")
        btn_add_upgrade.setStyleSheet(
            "QPushButton { background-color: #27ae60; color: white; border-radius: 4px; padding: 4px 12px; font-weight: bold; }"
            "QPushButton:hover { background-color: #1e8449; }")

        def add_upgrade_type():
            text = upgrade_field.text().strip()
            if not text:
                return
            upgrade_list.addItem(text)
            upgrade_field.clear()
            upgrade_field.setFocus()

        btn_add_upgrade.clicked.connect(add_upgrade_type)
        upgrade_field.returnPressed.connect(add_upgrade_type)

        upgrade_add_row = QWidget()
        upgrade_add_hbox = QHBoxLayout(upgrade_add_row)
        upgrade_add_hbox.setContentsMargins(0, 0, 0, 0)
        upgrade_add_hbox.setSpacing(4)
        upgrade_add_hbox.addWidget(upgrade_field, 1)
        upgrade_add_hbox.addWidget(btn_add_upgrade)
        add_row("Upgrade Type:", upgrade_add_row)

        layout.addWidget(upgrade_list)

        btn_remove_upgrade = QPushButton("Remove Selected")
        btn_remove_upgrade.setStyleSheet(
            "QPushButton { background-color: #3a1a1a; color: #ff6666; border-radius: 4px; padding: 3px 10px; font-size: 11px; }"
            "QPushButton:hover { background-color: #5a2222; }")

        def remove_selected():
            for it in upgrade_list.selectedItems():
                upgrade_list.takeItem(upgrade_list.row(it))

        btn_remove_upgrade.clicked.connect(remove_selected)
        rm_row = QHBoxLayout()
        rm_row.addStretch()
        rm_row.addWidget(btn_remove_upgrade)
        layout.addLayout(rm_row)

        hint = QLabel("Add as many upgrade types as you want, then save. You can add more later too.")
        hint.setStyleSheet("color: #666666; font-size: 10px;")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btn_box.button(QDialogButtonBox.StandardButton.Ok).setStyleSheet(
            "background-color: #27ae60; color: white; font-weight: bold; padding: 4px 14px; border-radius: 4px;")
        btn_box.button(QDialogButtonBox.StandardButton.Cancel).setStyleSheet(
            "background-color: #3a3a3a; color: white; font-weight: bold; padding: 4px 14px; border-radius: 4px;")
        btn_box.accepted.connect(dialog.accept)
        btn_box.rejected.connect(dialog.reject)
        layout.addWidget(btn_box)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        item_name = item_field.text().strip()
        if not item_name:
            return None
        upgrade_types = [upgrade_list.item(i).text() for i in range(upgrade_list.count())]
        leftover = upgrade_field.text().strip()
        if leftover:
            upgrade_types.append(leftover)
        if not upgrade_types:
            return None
        return {"item": item_name, "upgrade_types": upgrade_types}

    def _prompt_upgrade_type_text(self, item_name):
        text, ok = QInputDialog.getText(self, "Add Upgrade Type", f"Upgrade type for {item_name}:")
        if not ok or not text.strip():
            return None
        return text.strip()

    def _make_upgrade_row(self, upgrade, on_check, on_amount_add, on_amount_set, on_type_change, on_result_change, on_target_change, on_delete):
        row_w = QWidget()
        row_w.setStyleSheet("background: transparent;")
        row_l = QHBoxLayout(row_w)
        row_l.setContentsMargins(18, 1, 0, 1)
        row_l.setSpacing(4)

        is_done = upgrade.get("done", False)
        cb = QCheckBox()
        cb.setChecked(is_done)
        cb.setStyleSheet("QCheckBox { background: transparent; } QCheckBox::indicator { width: 16px; height: 16px; }")
        cb.stateChanged.connect(on_check)
        row_l.addWidget(cb)

        tc = "#888888" if is_done else "#cccccc"
        type_edit = QLineEdit(upgrade.get("upgrade_type", ""))
        type_edit.setMaximumWidth(110)
        type_edit.setStyleSheet(
            f"QLineEdit {{ color: {tc}; font-size: 13px; background: transparent; border: 1px solid transparent;"
            " border-radius: 3px; padding: 1px 3px; }"
            "QLineEdit:hover { border: 1px solid #3a3a3a; background-color: #202020; }"
            "QLineEdit:focus { border: 1px solid #5599cc; background-color: #202020; }")
        type_edit.editingFinished.connect(lambda: on_type_change(type_edit.text().strip()))
        row_l.addWidget(type_edit)

        amount_x_lbl = QLabel("x")
        amount_x_lbl.setStyleSheet("color: #f0c040; font-size: 12px; font-weight: bold; background: transparent;")
        row_l.addWidget(amount_x_lbl)

        amount_edit = QLineEdit(str(upgrade.get("amount", 0)))
        amount_edit.setFixedWidth(38)
        amount_edit.setStyleSheet(
            "QLineEdit { background-color: #2a2a2a; color: #f0c040; font-weight: bold; border: 1px solid #3a3a3a;"
            " border-radius: 3px; padding: 2px 4px; font-size: 12px; }")

        def apply_set():
            try:
                value = int(amount_edit.text().strip())
            except ValueError:
                amount_edit.setText(str(upgrade.get("amount", 0)))
                return
            on_amount_set(value)

        amount_edit.editingFinished.connect(apply_set)
        row_l.addWidget(amount_edit)

        amount_input = QLineEdit()
        amount_input.setPlaceholderText("+n")
        amount_input.setFixedWidth(46)
        amount_input.setStyleSheet(
            "QLineEdit { background-color: #2a2a2a; color: white; border: 1px solid #3a3a3a;"
            " border-radius: 3px; padding: 2px 4px; font-size: 11px; }")

        def apply_add():
            try:
                delta = int(amount_input.text().strip())
            except ValueError:
                return
            amount_input.clear()
            on_amount_add(delta)

        amount_input.returnPressed.connect(apply_add)
        row_l.addWidget(amount_input)

        btn_add_amt = QPushButton("+")
        btn_add_amt.setFixedSize(20, 18)
        btn_add_amt.setStyleSheet(
            "QPushButton { background-color: #1a3a1a; color: #2ecc71; border-radius: 3px;"
            " font-size: 12px; font-weight: bold; border: none; }"
            "QPushButton:hover { background-color: #1e5c1e; }")
        btn_add_amt.clicked.connect(apply_add)
        row_l.addWidget(btn_add_amt)

        result_field = QLineEdit(upgrade.get("result", ""))
        result_field.setPlaceholderText("Result...")
        result_field.setFixedWidth(130)
        result_field.setStyleSheet(
            "QLineEdit { background-color: #2a2a2a; color: white; border: 1px solid #3a3a3a;"
            " border-radius: 3px; padding: 2px 4px; font-size: 11px; }")
        result_field.editingFinished.connect(lambda: on_result_change(result_field.text().strip()))
        row_l.addWidget(result_field)

        target_field = QLineEdit(upgrade.get("target", ""))
        target_field.setPlaceholderText("Target...")
        target_field.setFixedWidth(100)
        target_field.setStyleSheet(
            "QLineEdit { background-color: #2a2a2a; color: #e0a030; border: 1px solid #3a3a3a;"
            " border-radius: 3px; padding: 2px 4px; font-size: 11px; }")
        target_field.editingFinished.connect(lambda: on_target_change(target_field.text().strip()))
        row_l.addWidget(target_field)

        opened = upgrade.get("opened")
        closed = upgrade.get("closed")
        if opened or closed:
            date_text = f"Opened {self._fmt_dt_short(opened)}" if opened else ""
            if is_done and closed:
                closed_text = f"Closed {self._fmt_dt_short(closed)}"
                date_text = f"{date_text}  ·  {closed_text}" if date_text else closed_text
            date_lbl = QLabel(date_text)
            date_lbl.setStyleSheet("color: #666666; font-size: 9px; background: transparent;")
            row_l.addWidget(date_lbl)

        row_l.addStretch(1)

        del_b = QPushButton("×")
        del_b.setFixedSize(18, 18)
        del_b.setStyleSheet(
            "QPushButton { background-color: #3a1a1a; color: #ff6666; border-radius: 3px;"
            " font-size: 12px; font-weight: bold; border: none; }"
            "QPushButton:hover { background-color: #5a2222; }")
        del_b.clicked.connect(on_delete)
        row_l.addWidget(del_b)
        return row_w

    def _make_item_group_frame(self, item_entry, upg_rows, on_toggle, on_amount_add, on_amount_set, on_type_change,
                                on_result_change, on_target_change, on_delete_upgrade, on_add_upgrade, on_delete_item, on_rename_item):
        frame = QFrame()
        frame.setStyleSheet("background-color: #1a1a1a; border: 1px solid #2a2a2a; border-radius: 6px;")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(14, 10, 14, 12)
        fl.setSpacing(4)

        upgrades = item_entry.get("upgrades", [])
        total = len(upgrades)
        done_n = sum(1 for u in upgrades if u.get("done"))

        hdr_row = QHBoxLayout()
        hdr_lbl = QLabel(f"{item_entry.get('item', '')}  —  {done_n}/{total} done")
        hdr_lbl.setStyleSheet("color: #5599cc; font-size: 13px; font-weight: bold; background: transparent;")
        hdr_row.addWidget(hdr_lbl, 1)

        rename_b = QPushButton("✎")
        rename_b.setFixedSize(20, 18)
        rename_b.setStyleSheet(
            "QPushButton { background-color: #1a2535; color: #5599cc; border-radius: 3px;"
            " font-size: 12px; border: none; }"
            "QPushButton:hover { background-color: #253545; }")
        rename_b.clicked.connect(on_rename_item)
        hdr_row.addWidget(rename_b)

        add_upg_b = QPushButton("+ Upgrade Type")
        add_upg_b.setStyleSheet(
            "QPushButton { background-color: #1a2a3a; color: #5599cc; border-radius: 3px; padding: 2px 8px;"
            " font-size: 10px; font-weight: bold; border: 1px solid #5599cc; }"
            "QPushButton:hover { background-color: #253545; }")
        add_upg_b.clicked.connect(on_add_upgrade)
        hdr_row.addWidget(add_upg_b)

        del_item_b = QPushButton("🗑")
        del_item_b.setFixedSize(22, 18)
        del_item_b.setStyleSheet(
            "QPushButton { background-color: #3a1a1a; color: #ff6666; border-radius: 3px;"
            " font-size: 11px; border: none; }"
            "QPushButton:hover { background-color: #5a2222; }")
        del_item_b.clicked.connect(on_delete_item)
        hdr_row.addWidget(del_item_b)

        fl.addLayout(hdr_row)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("background-color: #2a2a2a; border: none;")
        sep.setFixedHeight(1)
        fl.addWidget(sep)

        for upg_idx, upgrade in upg_rows:
            row = self._make_upgrade_row(
                upgrade,
                on_check=lambda state, i=upg_idx: on_toggle(i, state),
                on_amount_add=lambda delta, i=upg_idx: on_amount_add(i, delta),
                on_amount_set=lambda value, i=upg_idx: on_amount_set(i, value),
                on_type_change=lambda text, i=upg_idx: on_type_change(i, text),
                on_result_change=lambda text, i=upg_idx: on_result_change(i, text),
                on_target_change=lambda text, i=upg_idx: on_target_change(i, text),
                on_delete=lambda _, i=upg_idx: on_delete_upgrade(i),
            )
            fl.addWidget(row)

        return frame

    def _refresh_char_item_results_tab(self):
        if not hasattr(self, '_char_item_results_todo_layout') or self.selected_char_id is None:
            return
        for layout in (self._char_item_results_todo_layout, self._char_item_results_done_layout):
            while layout.count():
                item = layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
        entries = self.char_item_results.get(self.selected_char_id, [])
        char = next((c for c in self.characters if c["id"] == self.selected_char_id), None)
        name = char["name"] if char else "Character"
        total_upg = sum(len(e.get("upgrades", [])) for e in entries)
        done_upg = sum(1 for e in entries for u in e.get("upgrades", []) if u.get("done"))
        self.char_item_results_header.setText(f"Item Results for {name}  —  {done_upg}/{total_upg} completed")
        undone_layout, done_layout = self._char_item_results_todo_layout, self._char_item_results_done_layout
        any_undone = any_done = False
        sorted_entries = self._sort_indexed(list(enumerate(entries)), self.item_results_sort_mode, "item")
        for idx, entry in sorted_entries:
            upgrades = entry.get("upgrades", [])
            undone_rows = [(i, u) for i, u in enumerate(upgrades) if not u.get("done")]
            done_rows = [(i, u) for i, u in enumerate(upgrades) if u.get("done")]
            common_kwargs = self._item_group_kwargs(self.selected_char_id, idx, self._refresh_char_item_results_tab)
            if undone_rows:
                any_undone = True
                undone_layout.addWidget(self._make_item_group_frame(entry, undone_rows, **common_kwargs))
            if done_rows:
                any_done = True
                done_layout.addWidget(self._make_item_group_frame(entry, done_rows, **common_kwargs))
        if not any_undone:
            e = QLabel("No uncompleted item results")
            e.setStyleSheet("color: #444444; font-size: 12px; background: transparent;")
            undone_layout.addWidget(e)
        if not any_done:
            e = QLabel("No completed item results yet")
            e.setStyleSheet("color: #444444; font-size: 12px; background: transparent;")
            done_layout.addWidget(e)

    def update_pitched_items_page(self):
        if not hasattr(self, 'pitched_items_layout'):
            return
        while self.pitched_items_layout.count():
            w = self.pitched_items_layout.takeAt(0).widget()
            if w: w.deleteLater()

        overall_total = 0
        any_chars = False
        valid_ids = {c["id"] for c in self.characters}
        self.pitched_tracked_chars = [cid for cid in self.pitched_tracked_chars if cid in valid_ids]
        tracked_chars = [c for c in self.characters if c["id"] in self.pitched_tracked_chars]
        for char in tracked_chars:
            cid = char["id"]
            items = self.char_pitched_tracker.setdefault(cid, [])
            any_chars = True
            is_expanded = cid in self._pitched_expanded

            char_total = sum(sum(entry["sources"]) for entry in items)
            overall_total += char_total

            char_frame = QFrame()
            char_frame.setStyleSheet("background-color: #161616; border: 1px solid #2a2a2a; border-radius: 6px;")
            char_fl = QVBoxLayout(char_frame)
            char_fl.setContentsMargins(16, 12, 16, 14)
            char_fl.setSpacing(10)

            char_header = QHBoxLayout()
            toggle_btn = QPushButton("▼" if is_expanded else "▶")
            toggle_btn.setFixedSize(20, 20)
            toggle_btn.setStyleSheet(
                "QPushButton { background: transparent; color: #f0c040; border: none; font-size: 12px; }"
                "QPushButton:hover { color: white; }")
            toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle_btn.clicked.connect(lambda _, c=cid: self._toggle_pitched_char_expanded(c))
            char_header.addWidget(toggle_btn)

            hdr_btn = QPushButton(char['name'])
            hdr_btn.setStyleSheet(
                "QPushButton { color: #f0c040; font-size: 14px; font-weight: bold;"
                " background: transparent; border: none; text-align: left; padding: 0; }"
                "QPushButton:hover { text-decoration: underline; }")
            hdr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            hdr_btn.clicked.connect(lambda _, c=cid: self._goto_char_from_tasks(c))
            char_header.addWidget(hdr_btn)
            char_header.addStretch()

            btn_remove_char = QPushButton("✕")
            btn_remove_char.setToolTip("Remove this character from Star Force (keeps their tracked items)")
            btn_remove_char.setFixedSize(20, 20)
            btn_remove_char.setStyleSheet(
                "QPushButton { background: transparent; color: #664444; border: none; font-size: 12px; font-weight: bold; }"
                "QPushButton:hover { color: #ff6666; }")
            btn_remove_char.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_remove_char.clicked.connect(lambda _, c=cid: self._remove_pitched_char(c))
            char_header.addWidget(btn_remove_char)

            char_fl.addLayout(char_header)

            if is_expanded:
                sep = QFrame()
                sep.setFrameShape(QFrame.Shape.HLine)
                sep.setStyleSheet("background-color: #2a2a2a; border: none;")
                sep.setFixedHeight(1)
                char_fl.addWidget(sep)

                for idx, entry in enumerate(items):
                    row_frame = QFrame()
                    row_frame.setStyleSheet("background-color: #1f1f1f; border-radius: 4px;")
                    row_hbox = QHBoxLayout(row_frame)
                    row_hbox.setContentsMargins(8, 6, 8, 6)
                    row_hbox.setSpacing(10)

                    icon_path = entry.get("icon_path")
                    icon_lbl = QLabel()
                    icon_lbl.setFixedSize(35, 35)
                    if icon_path and os.path.exists(icon_path):
                        icon_lbl.setPixmap(_scaled_pixmap(icon_path, 35))
                    else:
                        icon_lbl.setText(entry["name"][:1].upper())
                        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                        icon_lbl.setStyleSheet(
                            "background-color: #333333; color: #888888; font-size: 15px; font-weight: bold;"
                            " border-radius: 4px;")
                    row_hbox.addWidget(icon_lbl)

                    name_vbox = QVBoxLayout()
                    name_vbox.setSpacing(0)
                    name_btn = QPushButton(entry["name"].upper())
                    name_btn.setToolTip("Click to rename")
                    name_btn.setStyleSheet(
                        "QPushButton { color: #cccccc; font-size: 11px; font-weight: bold;"
                        " background: transparent; border: none; text-align: left; padding: 0; }"
                        "QPushButton:hover { color: white; text-decoration: underline; }")
                    name_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    name_btn.clicked.connect(lambda _, c=cid, i=idx: self._rename_pitched_item(c, i))
                    name_vbox.addWidget(name_btn)
                    name_container = QWidget()
                    name_container.setLayout(name_vbox)
                    name_container.setFixedWidth(150)
                    row_hbox.addWidget(name_container)

                    for src_idx in range(PITCHED_SOURCE_COUNT):
                        row_hbox.addWidget(self._make_pitched_source_box(cid, idx, src_idx, entry["sources"][src_idx]))

                    row_hbox.addStretch()
                    row_hbox.addWidget(self._make_pitched_star_box(cid, idx, entry["star"], entry["destructions"]))

                    star_action_vbox = QVBoxLayout()
                    star_action_vbox.setSpacing(2)
                    btn_reset_star = QPushButton("Reset")
                    btn_reset_star.setToolTip("Reset stars to 0")
                    btn_jump_22 = QPushButton("→ 22")
                    btn_jump_22.setToolTip("Jump to 22 stars")
                    for b in (btn_reset_star, btn_jump_22):
                        b.setFixedSize(48, 18)
                        b.setStyleSheet(
                            "QPushButton { background-color: #333333; color: #cccccc; font-size: 10px; border: none; border-radius: 2px; }"
                            "QPushButton:hover { background-color: #444444; }")
                        b.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn_reset_star.clicked.connect(lambda _, c=cid, i=idx: self._set_pitched_star(c, i, 0, "Star Reset"))
                    btn_jump_22.clicked.connect(lambda _, c=cid, i=idx: self._set_pitched_star(c, i, 22, "Jumped to Star"))
                    star_action_vbox.addWidget(btn_reset_star)
                    star_action_vbox.addWidget(btn_jump_22)
                    row_hbox.addLayout(star_action_vbox)

                    log_expanded = (cid, idx) in self._pitched_log_expanded
                    btn_log = QPushButton("📜 Log")
                    btn_log.setToolTip("View this item's history, grouped by star level —\n"
                                       "shows every source/star change and how many\n"
                                       "destructions happened at each star before it\n"
                                       "advanced to the next one.")
                    btn_log.setFixedSize(52, 20)
                    btn_log.setStyleSheet(
                        "QPushButton { background: transparent; color: " + ("#f0c040" if log_expanded else "#666666") +
                        "; border: none; font-size: 11px; }"
                        "QPushButton:hover { color: #f0c040; }")
                    btn_log.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn_log.clicked.connect(lambda _, c=cid, i=idx: self._toggle_pitched_item_log(c, i))
                    row_hbox.addWidget(btn_log)

                    btn_remove = QPushButton("✕")
                    btn_remove.setToolTip("Remove this item")
                    btn_remove.setFixedSize(20, 20)
                    btn_remove.setStyleSheet(
                        "QPushButton { background: transparent; color: #664444; border: none; font-size: 12px; font-weight: bold; }"
                        "QPushButton:hover { color: #ff6666; }")
                    btn_remove.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn_remove.clicked.connect(lambda _, c=cid, i=idx: self._delete_pitched_item(c, i))
                    row_hbox.addWidget(btn_remove)

                    char_fl.addWidget(row_frame)

                    if log_expanded:
                        log_frame = QFrame()
                        log_frame.setStyleSheet("background-color: #17171c; border-radius: 4px;")
                        log_vbox = QVBoxLayout(log_frame)
                        log_vbox.setContentsMargins(12, 6, 12, 6)
                        log_vbox.setSpacing(6)

                        sessions = entry.get("sessions") or [{"star": entry.get("star", 0), "entries": [], "destructions": 0}]
                        for s_idx in range(len(sessions) - 1, -1, -1):
                            session = sessions[s_idx]
                            is_current = (s_idx == len(sessions) - 1)

                            session_box = QVBoxLayout()
                            session_box.setSpacing(2)

                            if is_current:
                                title_text = f"★ {session['star']}  (current)"
                                if session.get("destructions"):
                                    title_text += f"   •   Destructions so far: {session['destructions']}"
                                title_style = "color: #f0c040; font-size: 11px; font-weight: bold; background: transparent;"
                            else:
                                next_star = sessions[s_idx + 1]['star']
                                title_text = f"★ {session['star']} → {next_star}   •   Destructions: {session.get('destructions', 0)}"
                                title_style = "color: #777777; font-size: 11px; font-weight: bold; background: transparent;"
                            title_lbl = QLabel(title_text)
                            title_lbl.setStyleSheet(title_style)
                            session_box.addWidget(title_lbl)

                            entries = session.get("entries", [])
                            if entries:
                                for e_idx in range(len(entries) - 1, -1, -1):
                                    le = entries[e_idx]
                                    line_row = QHBoxLayout()
                                    line_row.setSpacing(6)
                                    line = QLabel(f"    {le['time']}  —  {le['text']}")
                                    line.setStyleSheet("color: #888888; font-size: 10px; background: transparent;")
                                    line_row.addWidget(line)
                                    line_row.addStretch()
                                    btn_del_log = QPushButton("✕")
                                    btn_del_log.setToolTip("Remove this log entry")
                                    btn_del_log.setFixedSize(14, 14)
                                    btn_del_log.setStyleSheet(
                                        "QPushButton { background: transparent; color: #553333; border: none; font-size: 9px; }"
                                        "QPushButton:hover { color: #ff6666; }")
                                    btn_del_log.setCursor(Qt.CursorShape.PointingHandCursor)
                                    btn_del_log.clicked.connect(
                                        lambda _, c=cid, i=idx, si=s_idx, ei=e_idx: self._delete_pitched_log_entry(c, i, si, ei))
                                    line_row.addWidget(btn_del_log)
                                    session_box.addLayout(line_row)
                            else:
                                e = QLabel("    No changes yet")
                                e.setStyleSheet("color: #444444; font-size: 10px; background: transparent;")
                                session_box.addWidget(e)

                            log_vbox.addLayout(session_box)

                        char_fl.addWidget(log_frame)

                btn_add = QPushButton("+ Add Item")
                btn_add.setStyleSheet(
                    "QPushButton { background-color: #27ae60; color: white; border-radius: 3px; padding: 4px 12px;"
                    " font-size: 12px; font-weight: bold; }"
                    "QPushButton:hover { background-color: #1e8449; }")
                btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_add.clicked.connect(lambda _, c=cid: self._add_pitched_item(c))
                char_fl.addWidget(btn_add, alignment=Qt.AlignmentFlag.AlignLeft)

            self.pitched_items_layout.addWidget(char_frame)

        if not any_chars:
            e = QLabel("No characters added yet — click + Add Character above")
            e.setStyleSheet("color: #444444; font-size: 14px; background: transparent;")
            self.pitched_items_layout.addWidget(e)

        self.pitched_grand_total_lbl.setText(f"GRAND TOTAL   Σ {overall_total}")

    def _add_pitched_char(self):
        available = [c for c in self.characters if c["id"] not in self.pitched_tracked_chars]
        if not available:
            QMessageBox.information(self, "No Characters Available",
                                     "Every character is already added to Star Force.")
            return
        names = [c["name"] for c in available]
        name, ok = QInputDialog.getItem(self, "Add Character", "Choose a character:", names, 0, editable=False)
        if not ok:
            return
        char = next((c for c in available if c["name"] == name), None)
        if not char:
            return
        self.pitched_tracked_chars.append(char["id"])
        self._pitched_expanded.add(char["id"])
        self.save_data()
        self.update_pitched_items_page()

    def _remove_pitched_char(self, cid):
        if cid in self.pitched_tracked_chars:
            self.pitched_tracked_chars.remove(cid)
        self._pitched_expanded.discard(cid)
        self.save_data()
        self.update_pitched_items_page()

    def _toggle_pitched_char_expanded(self, cid):
        if cid in self._pitched_expanded:
            self._pitched_expanded.discard(cid)
        else:
            self._pitched_expanded.add(cid)
        self.update_pitched_items_page()

    def _add_pitched_item(self, cid):
        dialog = QDialog(self)
        dialog.setWindowTitle("Add Pitched Item")
        dialog.setStyleSheet("background-color: #1c1c1c; color: #e0e0e0;")
        layout = QVBoxLayout(dialog)

        lbl = QLabel("Pick a known item, or add a custom one:")
        lbl.setStyleSheet("color: #e0e0e0; font-size: 12px; font-weight: bold; padding-bottom: 4px;")
        layout.addWidget(lbl)

        combo = QComboBox()
        combo.addItem("— Custom Item —")
        for display_name, _fname in PITCHED_ITEMS:
            combo.addItem(display_name)
        layout.addWidget(combo)

        name_edit = QLineEdit()
        name_edit.setPlaceholderText("Item name")
        layout.addWidget(name_edit)

        icon_row = QHBoxLayout()
        btn_browse = QPushButton("Browse Icon...")
        icon_status_lbl = QLabel("(no icon)")
        icon_status_lbl.setStyleSheet("color: #888888; font-size: 11px;")
        chosen_icon = {"path": None}

        def do_browse():
            path, _ = QFileDialog.getOpenFileName(dialog, "Choose Icon Image", "", "Images (*.png *.jpg *.jpeg)")
            if path:
                chosen_icon["path"] = path
                icon_status_lbl.setText(os.path.basename(path))

        btn_browse.clicked.connect(do_browse)
        icon_row.addWidget(btn_browse)
        icon_row.addWidget(icon_status_lbl)
        layout.addLayout(icon_row)

        def on_combo_change(combo_idx):
            is_custom = combo_idx == 0
            name_edit.setEnabled(is_custom)
            btn_browse.setEnabled(is_custom)
            if is_custom:
                name_edit.clear()
                chosen_icon["path"] = None
                icon_status_lbl.setText("(no icon)")
            else:
                display_name, known_fname = PITCHED_ITEMS[combo_idx - 1]
                name_edit.setText(display_name)
                chosen_icon["path"] = os.path.join(ITEMS_ASSETS_DIR, known_fname)
                icon_status_lbl.setText("(built-in icon)")

        combo.currentIndexChanged.connect(on_combo_change)
        on_combo_change(0)

        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btn_box.button(QDialogButtonBox.StandardButton.Ok).setStyleSheet(
            "background-color: #e67e22; color: white; font-weight: bold; padding: 4px 14px; border-radius: 4px;")
        btn_box.button(QDialogButtonBox.StandardButton.Cancel).setStyleSheet(
            "background-color: #3a3a3a; color: white; font-weight: bold; padding: 4px 14px; border-radius: 4px;")
        btn_box.accepted.connect(dialog.accept)
        btn_box.rejected.connect(dialog.reject)
        layout.addWidget(btn_box)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name = name_edit.text().strip()
        if not name:
            return

        self.char_pitched_tracker.setdefault(cid, []).append(_new_pitched_entry(name, chosen_icon["path"]))
        self.save_data()
        self.update_pitched_items_page()

    def _rename_pitched_item(self, cid, idx):
        items = self.char_pitched_tracker.get(cid, [])
        if not (0 <= idx < len(items)):
            return
        current_name = items[idx]["name"]
        new_name, ok = QInputDialog.getText(self, "Rename Item", "Item name:", text=current_name)
        if not ok or not new_name.strip():
            return
        items[idx]["name"] = new_name.strip()
        self.save_data()
        self.update_pitched_items_page()

    def _delete_pitched_item(self, cid, idx):
        items = self.char_pitched_tracker.get(cid, [])
        if not (0 <= idx < len(items)):
            return
        items.pop(idx)
        # Indices shift after a removal, so drop this character's stale log-expand keys.
        self._pitched_log_expanded = {k for k in self._pitched_log_expanded if k[0] != cid}
        self.save_data()
        self.update_pitched_items_page()

    def _make_pitched_source_box(self, cid, idx, src_idx, value):
        color = PITCHED_SOURCE_COLORS[src_idx % len(PITCHED_SOURCE_COLORS)]
        source_name = PITCHED_SOURCE_NAMES[src_idx] if src_idx < len(PITCHED_SOURCE_NAMES) else f"Source {src_idx + 1}"
        box = QFrame()
        box.setFixedWidth(46)
        box.setToolTip(source_name)
        box.setStyleSheet(f"QFrame {{ background-color: #242424; border: 1px solid {color}; border-radius: 4px; }}")
        vbox = QVBoxLayout(box)
        vbox.setContentsMargins(3, 3, 3, 3)
        vbox.setSpacing(1)

        icon_fname = PITCHED_SOURCE_ICONS[src_idx] if src_idx < len(PITCHED_SOURCE_ICONS) else None
        icon_path = os.path.join(SOURCES_ASSETS_DIR, icon_fname) if icon_fname else None
        if icon_path and os.path.exists(icon_path):
            icon_lbl = QLabel()
            icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_lbl.setPixmap(_scaled_pixmap(icon_path, 22))
            vbox.addWidget(icon_lbl)

        num_lbl = QLabel(str(value))
        num_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        num_lbl.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: bold; border: none; background: transparent;")
        vbox.addWidget(num_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(2)
        btn_minus = QPushButton("−")
        btn_plus = QPushButton("+")
        for b in (btn_minus, btn_plus):
            b.setFixedSize(18, 16)
            b.setStyleSheet(
                "QPushButton { background-color: #333333; color: #cccccc; font-size: 10px; border: none; border-radius: 2px; }"
                "QPushButton:hover { background-color: #444444; }")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_minus.clicked.connect(lambda: self._adjust_pitched_source(cid, idx, src_idx, -1))
        btn_plus.clicked.connect(lambda: self._adjust_pitched_source(cid, idx, src_idx, 1))
        btn_row.addWidget(btn_minus)
        btn_row.addWidget(btn_plus)
        vbox.addLayout(btn_row)
        return box

    def _make_pitched_star_box(self, cid, idx, star, destructions):
        box = QFrame()
        box.setFixedWidth(74)
        box.setToolTip(f"Destructions: {destructions}\nRight-click: Log a destruction (resets stars to 0)")
        box.setStyleSheet("QFrame { background-color: #242424; border: 1px solid #f0c040; border-radius: 4px; }")
        box.mousePressEvent = lambda event, cid=cid, idx=idx: self._handle_pitched_star_box_click(event, cid, idx)
        vbox = QVBoxLayout(box)
        vbox.setContentsMargins(3, 3, 3, 3)
        vbox.setSpacing(1)

        star_lbl = QLabel(f"★ {star}")
        star_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        star_lbl.setStyleSheet("color: #f0c040; font-size: 13px; font-weight: bold; border: none; background: transparent;")
        vbox.addWidget(star_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(2)
        btn_minus = QPushButton("−")
        btn_plus = QPushButton("+")
        for b in (btn_minus, btn_plus):
            b.setFixedSize(18, 16)
            b.setStyleSheet(
                "QPushButton { background-color: #333333; color: #cccccc; font-size: 10px; border: none; border-radius: 2px; }"
                "QPushButton:hover { background-color: #444444; }")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_minus.clicked.connect(lambda: self._adjust_pitched_star(cid, idx, -1))
        btn_plus.clicked.connect(lambda: self._adjust_pitched_star(cid, idx, 1))
        btn_row.addWidget(btn_minus)
        btn_row.addWidget(btn_plus)
        vbox.addLayout(btn_row)

        d_lbl = QLabel(f"💀 {destructions}")
        d_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        d_lbl.setStyleSheet("color: #888888; font-size: 9px; border: none; background: transparent;")
        vbox.addWidget(d_lbl)

        return box

    def _handle_pitched_star_box_click(self, event, cid, idx):
        if event.button() == Qt.MouseButton.RightButton:
            self._log_pitched_destruction(cid, idx)
        event.accept()

    def _current_pitched_session(self, entry):
        sessions = entry.setdefault("sessions", [{"star": entry.get("star", 0), "entries": [], "destructions": 0}])
        return sessions[-1]

    def _append_pitched_log(self, entry, text):
        session = self._current_pitched_session(entry)
        session["entries"].append({
            "text": text,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
        })

    def _adjust_pitched_source(self, cid, idx, src_idx, delta):
        items = self.char_pitched_tracker.get(cid, [])
        if not (0 <= idx < len(items)):
            return
        entry = items[idx]
        old = entry["sources"][src_idx]
        new = max(0, old + delta)
        entry["sources"][src_idx] = new
        if new != old:
            source_name = PITCHED_SOURCE_NAMES[src_idx] if src_idx < len(PITCHED_SOURCE_NAMES) else f"Source {src_idx + 1}"
            sign = "+1" if new > old else "-1"
            self._append_pitched_log(entry, f"{source_name} {sign} (now {new})")
            if new > old:
                # Adding any of the 5 sources means the item was just destroyed and this
                # material was used for it — count the destruction, but don't reset star
                # or seal the current session (unlike a real, unrevived destruction).
                entry["destructions"] += 1
                self._current_pitched_session(entry)["destructions"] += 1
        self.save_data()
        self.update_pitched_items_page()

    def _adjust_pitched_star(self, cid, idx, delta):
        items = self.char_pitched_tracker.get(cid, [])
        if not (0 <= idx < len(items)):
            return
        entry = items[idx]
        old = entry["star"]
        new = max(0, min(25, old + delta))
        entry["star"] = new
        if new != old:
            sign = "+1" if new > old else "-1"
            self._append_pitched_log(entry, f"Star {sign} (now {new})")
            if new > old:
                # A successful upgrade seals the session for the old star level (its
                # destruction total becomes final) and opens a fresh one for the new level.
                entry.setdefault("sessions", []).append({"star": new, "entries": [], "destructions": 0})
        self.save_data()
        self.update_pitched_items_page()

    def _set_pitched_star(self, cid, idx, new_star, action_label):
        items = self.char_pitched_tracker.get(cid, [])
        if not (0 <= idx < len(items)):
            return
        entry = items[idx]
        old = entry["star"]
        if new_star == old:
            return
        entry["star"] = new_star
        self._append_pitched_log(entry, f"{action_label} (now {new_star})")
        # Jumping/resetting moves to a genuinely different attempt level, so seal the
        # old session and start a fresh one for the new star, same as a normal upgrade.
        entry.setdefault("sessions", []).append({"star": new_star, "entries": [], "destructions": 0})
        self.save_data()
        self.update_pitched_items_page()

    def _log_pitched_destruction(self, cid, idx):
        items = self.char_pitched_tracker.get(cid, [])
        if not (0 <= idx < len(items)):
            return
        entry = items[idx]
        entry["destructions"] += 1
        old_star = entry["star"]
        entry["star"] = 0
        session = self._current_pitched_session(entry)
        session["destructions"] += 1
        self._append_pitched_log(entry, f"Destruction (star reset to 0, total destructions: {entry['destructions']})")
        if old_star != 0:
            entry.setdefault("sessions", []).append({"star": 0, "entries": [], "destructions": 0})
        self.save_data()
        self.update_pitched_items_page()

    def _toggle_pitched_item_log(self, cid, idx):
        key = (cid, idx)
        if key in self._pitched_log_expanded:
            self._pitched_log_expanded.discard(key)
        else:
            self._pitched_log_expanded.add(key)
        self.update_pitched_items_page()

    def _delete_pitched_log_entry(self, cid, idx, session_idx, entry_idx):
        items = self.char_pitched_tracker.get(cid, [])
        if not (0 <= idx < len(items)):
            return
        sessions = items[idx].get("sessions", [])
        if not (0 <= session_idx < len(sessions)):
            return
        entries = sessions[session_idx].get("entries", [])
        if not (0 <= entry_idx < len(entries)):
            return
        entries.pop(entry_idx)
        self.save_data()
        self.update_pitched_items_page()

    # --- Item Results: one handler set shared by the per-character tab and the global page.
    #     `refresh` is whichever view the edit came from; defaults to the global page.

    def _new_upgrade(self, upgrade_type, opened=None):
        return {"upgrade_type": upgrade_type, "amount": 0, "result": "", "target": "", "done": False,
                "opened": opened or self._today_str(), "closed": None}

    def _item_entry(self, cid, item_idx):
        entries = self.char_item_results.get(cid, [])
        return entries[item_idx] if 0 <= item_idx < len(entries) else None

    def _upgrade_at(self, cid, item_idx, upg_idx):
        entry = self._item_entry(cid, item_idx)
        upgrades = entry.get("upgrades", []) if entry else []
        return upgrades[upg_idx] if 0 <= upg_idx < len(upgrades) else None

    def _commit_item_results(self, refresh):
        self.save_data()
        (refresh or self.update_item_results_page)()

    def _add_item_result(self, cid, title, refresh=None):
        data = self._prompt_add_item_dialog(title)
        if data is None:
            return
        today = self._today_str()
        self.char_item_results.setdefault(cid, []).append({
            "item": data["item"], "opened": today,
            "upgrades": [self._new_upgrade(ut, today) for ut in data["upgrade_types"]],
        })
        self._commit_item_results(refresh)

    def _add_char_item_result(self):
        if self.selected_char_id is not None:
            self._add_item_result(self.selected_char_id, "Add Item Result", self._refresh_char_item_results_tab)

    def _add_char_result_from_global(self):
        if not self.characters:
            return
        names = [c["name"] for c in self.characters]
        name, ok = QInputDialog.getItem(self, "Select Character", "Add item result to:", names, 0, False)
        if not ok:
            return
        char = next((c for c in self.characters if c["name"] == name), None)
        if char:
            self._add_item_result(char["id"], f"Add Item Result — {name}")

    def _toggle_item_upgrade_done(self, cid, item_idx, upg_idx, state, refresh=None):
        upg = self._upgrade_at(cid, item_idx, upg_idx)
        if upg is None:
            return
        done = (state != 0)
        upg["done"] = done
        upg["closed"] = self._today_str() if done else None
        self._sync_linked_tasks_from_upgrade(cid, item_idx, upg_idx, done)
        self._commit_item_results(refresh)

    def _add_item_upgrade_amount(self, cid, item_idx, upg_idx, delta, refresh=None):
        upg = self._upgrade_at(cid, item_idx, upg_idx)
        if upg is not None:
            upg["amount"] = upg.get("amount", 0) + delta
            self._commit_item_results(refresh)

    def _set_item_upgrade_field(self, cid, item_idx, upg_idx, field, value, refresh=None):
        if field == "upgrade_type" and not value:
            (refresh or self.update_item_results_page)()
            return
        upg = self._upgrade_at(cid, item_idx, upg_idx)
        if upg is not None:
            upg[field] = value
            self._commit_item_results(refresh)

    def _delete_item_upgrade(self, cid, item_idx, upg_idx, refresh=None):
        entry = self._item_entry(cid, item_idx)
        upgrades = entry.get("upgrades", []) if entry else []
        if not (0 <= upg_idx < len(upgrades)):
            return
        self._clear_or_shift_task_links(cid, item_idx, upg_idx)
        upgrades.pop(upg_idx)
        if not upgrades:
            self.char_item_results[cid].pop(item_idx)
            self._clear_or_shift_task_links(cid, item_idx, None)
        self._commit_item_results(refresh)

    def _add_upgrade_type_to_item(self, cid, item_idx, refresh=None):
        entry = self._item_entry(cid, item_idx)
        if entry is None:
            return
        text = self._prompt_upgrade_type_text(entry.get("item", ""))
        if text is None:
            return
        entry.setdefault("upgrades", []).append(self._new_upgrade(text))
        self._commit_item_results(refresh)

    def _delete_item_entry(self, cid, item_idx, refresh=None):
        if self._item_entry(cid, item_idx) is None:
            return
        self.char_item_results[cid].pop(item_idx)
        self._clear_or_shift_task_links(cid, item_idx, None)
        self._commit_item_results(refresh)

    def _rename_item_entry(self, cid, item_idx, refresh=None):
        entry = self._item_entry(cid, item_idx)
        if entry is None:
            return
        text, ok = QInputDialog.getText(self, "Rename Item", "Item name:", text=entry.get("item", ""))
        if ok and text.strip():
            entry["item"] = text.strip()
            self._commit_item_results(refresh)

    def _item_group_kwargs(self, cid, idx, refresh=None):
        """Callback set for one item's group frame, bound to (cid, item idx) and the originating view."""
        R = refresh
        return dict(
            on_toggle=lambda ui, state: self._toggle_item_upgrade_done(cid, idx, ui, state, R),
            on_amount_add=lambda ui, delta: self._add_item_upgrade_amount(cid, idx, ui, delta, R),
            on_amount_set=lambda ui, value: self._set_item_upgrade_field(cid, idx, ui, "amount", value, R),
            on_type_change=lambda ui, text: self._set_item_upgrade_field(cid, idx, ui, "upgrade_type", text, R),
            on_result_change=lambda ui, text: self._set_item_upgrade_field(cid, idx, ui, "result", text, R),
            on_target_change=lambda ui, text: self._set_item_upgrade_field(cid, idx, ui, "target", text, R),
            on_delete_upgrade=lambda ui: self._delete_item_upgrade(cid, idx, ui, R),
            on_add_upgrade=lambda _: self._add_upgrade_type_to_item(cid, idx, R),
            on_delete_item=lambda _: self._delete_item_entry(cid, idx, R),
            on_rename_item=lambda _: self._rename_item_entry(cid, idx, R),
        )

    def build_item_results_page(self):
        page = QWidget()
        page.setStyleSheet("background-color: #121212;")
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        btn_bar = QWidget()
        btn_bar.setStyleSheet("background-color: #1a1a1a; border-bottom: 1px solid #2a2a2a;")
        bbl = QHBoxLayout(btn_bar)
        bbl.setContentsMargins(16, 8, 16, 8)
        btn_add = QPushButton("+ Add Item Result")
        btn_add.setStyleSheet(
            "QPushButton { background-color: #1a2a3a; color: #5599cc; border-radius: 3px;"
            " padding: 4px 14px; font-size: 12px; font-weight: bold; border: 1px solid #5599cc; }"
            "QPushButton:hover { background-color: #253545; }")
        btn_add.clicked.connect(self._add_char_result_from_global)
        bbl.addWidget(btn_add)
        bbl.addStretch()
        self._global_items_sort_combo = self._make_sort_combo(self.item_results_sort_mode, self._set_item_results_sort_mode)
        bbl.addWidget(self._global_items_sort_combo)
        root.addWidget(btn_bar)

        tab_bar = QTabWidget()
        self._item_results_tabs = tab_bar
        tab_bar.setStyleSheet(
            "QTabWidget::pane { border: none; background: #121212; }"
            "QTabBar::tab { background: #1a1a1a; color: #aaaaaa; padding: 8px 24px; font-size: 13px; }"
            "QTabBar::tab:selected { background: #121212; color: #5599cc; border-bottom: 2px solid #5599cc; }"
            "QTabBar::tab:hover { background: #222222; }")

        for lay_attr, label in (
            ("_all_item_results_todo_layout", "Uncompleted"),
            ("_all_item_results_done_layout", "Completed"),
        ):
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setStyleSheet("background: transparent; border: none;")
            main_cont = QWidget()
            main_cont.setStyleSheet("background-color: #121212;")
            main_lay = QVBoxLayout(main_cont)
            main_lay.setContentsMargins(24, 18, 24, 24)
            main_lay.setSpacing(16)
            main_lay.setAlignment(Qt.AlignmentFlag.AlignTop)
            setattr(self, lay_attr, main_lay)
            sc.setWidget(main_cont)
            tab_bar.addTab(sc, label)

        root.addWidget(tab_bar)
        self.view_stack.addWidget(page)

    def build_pitched_items_page(self):
        page = QWidget()
        page.setStyleSheet("background-color: #121212;")
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        btn_bar = QWidget()
        btn_bar.setStyleSheet("background-color: #1a1a1a; border-bottom: 1px solid #2a2a2a;")
        bbl = QHBoxLayout(btn_bar)
        bbl.setContentsMargins(16, 8, 16, 8)
        self.pitched_grand_total_lbl = QLabel("GRAND TOTAL   Σ 0")
        self.pitched_grand_total_lbl.setStyleSheet("color: #f0c040; font-size: 14px; font-weight: bold;")
        bbl.addWidget(self.pitched_grand_total_lbl)
        bbl.addStretch()
        btn_add_char = QPushButton("+ Add Character")
        btn_add_char.setStyleSheet(
            "QPushButton { background-color: #1a2a3a; color: #5599cc; border-radius: 3px;"
            " padding: 4px 14px; font-size: 12px; font-weight: bold; border: 1px solid #5599cc; }"
            "QPushButton:hover { background-color: #253545; }")
        btn_add_char.clicked.connect(self._add_pitched_char)
        bbl.addWidget(btn_add_char)
        root.addWidget(btn_bar)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setStyleSheet("background: transparent; border: none;")
        main_cont = QWidget()
        main_cont.setStyleSheet("background-color: #121212;")
        self.pitched_items_layout = QVBoxLayout(main_cont)
        self.pitched_items_layout.setContentsMargins(24, 18, 24, 24)
        self.pitched_items_layout.setSpacing(16)
        self.pitched_items_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        sc.setWidget(main_cont)
        root.addWidget(sc)

        self.view_stack.addWidget(page)

    # ── Flame Calculator page ───────────────────────────────────────────
    _FLAME_COMBO_CSS = (
        "QComboBox, QSpinBox, QDoubleSpinBox { background-color: #2a2a2a; color: white; border: 1px solid #3a3a3a;"
        " border-radius: 4px; padding: 3px 6px; font-size: 12px; }"
        "QComboBox QAbstractItemView { background-color: #2a2a2a; color: white; selection-background-color: #3a4a5a; }")
    _FLAME_SLOT_CSS = (
        "QToolButton {{ background-color: #3a3f47; color: #8a909a; border: {b}; border-radius: 6px;"
        " font-size: 9px; font-weight: bold; }}"
        "QToolButton:hover {{ background-color: #4a505a; border: 2px solid #e67e22; }}")

    def build_flame_calc_page(self):
        self._flame_loading = False
        self._flame_slot = None  # None = side panel shows the "what to flame next" overview
        self._flame_target = "eq"
        self._flame_overview_type = "Eternal Flame"
        self._full = None  # full-scan state while one is running
        self._flame_scan_mode = "equip"  # which card the calculator edits: "eq" (equipped) or "spare" (other item)
        page = QWidget()
        page.setStyleSheet("background-color: #121212;")
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setStyleSheet("background: transparent; border: none;")
        cont = QWidget()
        cont.setStyleSheet("background-color: #121212;")
        lay = QVBoxLayout(cont)
        lay.setContentsMargins(20, 14, 40, 20)
        lay.setSpacing(12)

        def h(text):
            lbl = QLabel(text)
            lbl.setStyleSheet("color: #e67e22; font-size: 15px; font-weight: bold;")
            lay.addWidget(lbl)

        def small(text, wrap=False):
            lbl = QLabel(text)
            lbl.setStyleSheet("color: #aaaaaa; font-size: 12px;")
            lbl.setWordWrap(wrap)  # long hints wrap so the page fits a non-maximised window
            return lbl

        # 1) character + job + stat equivalence
        h("1) Character")
        row = QHBoxLayout()
        self.flame_char_combo = QComboBox()
        self.flame_char_combo.setMinimumWidth(200)
        self.flame_job_combo = QComboBox()
        self.flame_job_combo.addItems(sorted(FLAME_JOBS))
        for w in (self.flame_char_combo, self.flame_job_combo):
            w.setStyleSheet(self._FLAME_COMBO_CSS)
        self.flame_job_combo.setToolTip("The character's class — same as Edit on its card in the main tab")
        row.addWidget(small("Character:"))
        row.addWidget(self.flame_char_combo)
        row.addSpacing(16)
        row.addWidget(small("Job:"))
        row.addWidget(self.flame_job_combo)
        self.flame_stats_lbl = small("")
        row.addSpacing(12)
        row.addWidget(self.flame_stats_lbl)
        row.addStretch()
        lay.addLayout(row)
        wg = QGridLayout()
        wg.setHorizontalSpacing(8)
        wg.setVerticalSpacing(6)
        self.flame_weight_spins = []
        for i, label in enumerate(("1 Secondary =", "1 ATT/MATT =", "1% All Stats =", "1% Dmg/Boss =")):
            sp = QDoubleSpinBox()
            sp.setRange(0, 100)
            sp.setDecimals(3)
            sp.setSingleStep(0.5)
            sp.setStyleSheet(self._FLAME_COMBO_CSS)
            sp.valueChanged.connect(lambda _v: self._flame_changed())
            r, c = divmod(i, 2)
            wg.addWidget(small(label), r, c * 4)
            wg.addWidget(sp, r, c * 4 + 1)
            wg.addWidget(small("main stat"), r, c * 4 + 2)
            wg.setColumnMinimumWidth(c * 4 + 3, 18)
            self.flame_weight_spins.append(sp)
        self.flame_att_lbl = small("Weapon base ATT/MATT:")
        self.flame_att_spin = QSpinBox()
        self.flame_att_spin.setRange(0, 1000)
        self.flame_att_spin.setStyleSheet(self._FLAME_COMBO_CSS)
        self.flame_att_spin.setToolTip("The white (base) ATT/MATT number on your weapon's tooltip — needed for weapon ATT flame lines")
        self.flame_att_spin.valueChanged.connect(lambda _v: self._flame_changed())
        wg.addWidget(self.flame_att_lbl, 2, 0)
        wg.addWidget(self.flame_att_spin, 2, 1)
        wg.setColumnStretch(8, 1)
        lay.addLayout(wg)

        # 2) equip window (same layout as in game)
        h("2) Equipment")
        lay.addWidget(small("Click a slot and pick its item, or scan your in-game equip window to fill them all. "
                            "Hover a slot to see its item and flame score.", wrap=True))
        scan_row = QHBoxLayout()
        self.flame_scan_btn = QPushButton("📷 Scan equip window")
        self.flame_scan_btn.setStyleSheet(
            "QPushButton { background-color: #e67e22; color: white; border: none; border-radius: 4px;"
            " padding: 6px 14px; font-size: 12px; font-weight: bold; } QPushButton:hover { background-color: #d35400; }")
        self.flame_scan_btn.setToolTip("Open the Equipment window in MapleStory (100% scale), click this, "
                                       "then drag a box around the window.")
        self.flame_scan_btn.clicked.connect(lambda _c: self._flame_auto_scan("equip"))
        self.flame_scan_status = small("")
        scan_row.addWidget(self.flame_scan_btn)
        self.flame_full_btn = QPushButton("▶ Full scan (all flames)")
        self.flame_full_btn.setStyleSheet(self.flame_scan_btn.styleSheet())
        self.flame_full_btn.setToolTip("Goes through every equipped item: drag a box around the Bonus Stat window once, "
                                       "then put each item it asks for in the window — it reads the flame by itself.")
        self.flame_full_btn.clicked.connect(lambda _c: self._full_scan_start())
        scan_row.addWidget(self.flame_full_btn)
        scan_row.addWidget(self.flame_scan_status)
        scan_row.addStretch()
        lay.addLayout(scan_row)
        win = QFrame()
        win.setStyleSheet("QFrame { background-color: #23262b; border: 1px solid #3a3f47; border-radius: 10px; }")
        grid = QGridLayout(win)
        grid.setContentsMargins(12, 12, 12, 12)
        grid.setSpacing(6)
        self.flame_slot_btns, self._flame_spacers, self._flame_k = {}, [], 1.0
        for r, cells in enumerate(FLAME_EQUIP_GRID):
            for c, slot in enumerate(cells):
                if slot == "~":
                    continue
                if slot == "@":  # character portrait: class artwork, name and job
                    por = QFrame()
                    por.setObjectName("flamePortrait")
                    por.setStyleSheet("QFrame#flamePortrait { background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
                                      " stop:0 #3a2a30, stop:1 #1c1a1e); border: 1px solid #4a3a40; border-radius: 8px; }"
                                      " QLabel { background: transparent; border: none; }")
                    pv = QVBoxLayout(por)
                    pv.setContentsMargins(6, 10, 6, 10)
                    pv.addStretch()
                    self.flame_portrait_icon = QLabel()
                    self.flame_portrait_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    pv.addWidget(self.flame_portrait_icon)
                    self.flame_portrait_name = QLabel("")
                    self.flame_portrait_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.flame_portrait_name.setWordWrap(True)
                    self.flame_portrait_name.setStyleSheet("color: #ffffff; font-size: 14px; font-weight: bold;")
                    pv.addWidget(self.flame_portrait_name)
                    self.flame_portrait_job = QLabel("")
                    self.flame_portrait_job.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.flame_portrait_job.setStyleSheet("color: #e67e22; font-size: 12px;")
                    pv.addWidget(self.flame_portrait_job)
                    pv.addStretch()
                    grid.addWidget(por, r, c, 4, 3)
                    continue
                if slot is None:
                    spacer = QWidget()
                    spacer.setFixedSize(56, 56)
                    self._flame_spacers.append(spacer)
                    spacer.setStyleSheet("background: transparent; border: none;")
                    grid.addWidget(spacer, r, c)
                    continue
                b = QToolButton()
                b.setFixedSize(56, 56)
                b.setIconSize(QSize(44, 44))
                self._flame_spacers.append(b)  # (resized together with the spacers)
                if slot in FLAME_SLOTS:
                    b.clicked.connect(lambda _c, s=slot: self._flame_select_slot(s))
                    b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                    b.customContextMenuRequested.connect(lambda _p, s=slot: self._flame_remove(s, "eq"))
                    self.flame_slot_btns[slot] = b
                else:
                    b.setEnabled(False)
                    b.setText(_FLAME_SLOT_SHORT.get(slot, slot.upper()))
                    b.setToolTip(f"{slot} — can't be flamed")
                    b.setStyleSheet("QToolButton { background-color: #2b2f35; color: #555a62; border: 1px solid #33373d;"
                                    " border-radius: 6px; font-size: 9px; font-weight: bold; }")
                grid.addWidget(b, r, c)
        side = QFrame()
        side.setObjectName("flameSide")
        side.setStyleSheet("QFrame#flameSide { background-color: #1a1c20; border: 1px solid #3a3f47; border-radius: 10px; }"
                           " QLabel { background: transparent; border: none; }")
        side.setFixedWidth(350)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 12, 14, 12)
        sl.setSpacing(10)
        self.flame_side_title = QLabel("")
        self.flame_side_title.setStyleSheet("color: #e67e22; font-size: 14px; font-weight: bold; border: none;")
        sl.addWidget(self.flame_side_title)
        btn_css = ("QPushButton { background-color: #2a2a2a; color: #e0e0e0; border: 1px solid #3a3a3a; border-radius: 4px;"
                   " padding: 4px 10px; font-size: 12px; } QPushButton:hover { background-color: #e67e22; color: white; }"
                   " QPushButton:disabled { color: #555555; }")
        self.flame_cards = {}
        self.flame_cards_box = QWidget()
        cards_l = QVBoxLayout(self.flame_cards_box)
        cards_l.setContentsMargins(0, 0, 0, 0)
        cards_l.setSpacing(10)
        sl.addWidget(self.flame_cards_box)
        # overview: every item (equipped + other) by chance that one more flame improves it
        self.flame_overview = QWidget()
        ov = QVBoxLayout(self.flame_overview)
        ov.setContentsMargins(0, 0, 0, 0)
        orow = QHBoxLayout()
        orow.addWidget(QLabel("Chance one flame improves it —"))
        self.flame_overview_combo = QComboBox()
        self.flame_overview_combo.addItems(list(FLAME_TIER_PROBS))
        self.flame_overview_combo.setCurrentText("Eternal Flame")
        self.flame_overview_combo.setStyleSheet(self._FLAME_COMBO_CSS)
        self.flame_overview_combo.currentTextChanged.connect(lambda t: (setattr(self, "_flame_overview_type", t),
                                                                       self._flame_refresh()))
        orow.addWidget(self.flame_overview_combo)
        orow.addStretch()
        ov.addLayout(orow)
        legend = QLabel("<span style='color:#e67e22'>■</span> equipped   <span style='color:#6a707a'>■</span> other item"
                        " · click one to open it")
        legend.setTextFormat(Qt.TextFormat.RichText)
        legend.setStyleSheet("color: #888888; font-size: 11px;")
        ov.addWidget(legend)
        self.flame_overview_grid = QGridLayout()
        self.flame_overview_grid.setHorizontalSpacing(2)
        self.flame_overview_grid.setVerticalSpacing(8)
        ov.addLayout(self.flame_overview_grid)
        sl.addWidget(self.flame_overview)
        for target, label in (("eq", "Equipped"), ("spare", "Other item")):
            card = QFrame()
            card.setObjectName("flameCard")
            card.setFixedWidth(320)
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setToolTip("Click to edit this item's flame in the calculator below")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 8, 10, 8)
            head = QLabel(label)
            head.setStyleSheet("color: #aaaaaa; font-size: 11px; font-weight: bold; border: none;")
            cl.addWidget(head)
            r = QHBoxLayout()
            icon = QLabel()
            icon.setFixedSize(44, 44)
            icon.setStyleSheet("border: none;")
            name = QLabel("")
            name.setWordWrap(True)
            name.setStyleSheet("color: #e0e0e0; font-size: 13px; font-weight: bold; border: none;")
            r.addWidget(icon)
            r.addWidget(name, 1)
            cl.addLayout(r)
            info = QLabel("")
            info.setTextFormat(Qt.TextFormat.RichText)
            info.setWordWrap(True)
            info.setStyleSheet("color: #cccccc; font-size: 12px; border: none;")
            info.setMinimumHeight(40)
            cl.addWidget(info)
            br = QHBoxLayout()
            change = QPushButton("Change item")
            change.setStyleSheet(btn_css)
            change.clicked.connect(lambda _c, t=target: self._flame_pick_item(self._flame_slot, t))
            br.addWidget(change)
            equip = None
            if target == "spare":
                equip = QPushButton("⇄ Equip this")
                equip.setStyleSheet(btn_css)
                equip.setToolTip("Swap: this becomes your equipped item and the equipped one moves here")
                equip.clicked.connect(lambda _c: self._flame_swap())
                br.addWidget(equip)
            br.addStretch()
            cl.addLayout(br)
            card.mousePressEvent = lambda e, t=target: (
                self._flame_remove(self._flame_slot, t) if e is not None and e.button() == Qt.MouseButton.RightButton
                else self._flame_select_target(t))
            cards_l.addWidget(card)
            self.flame_cards[target] = {"frame": card, "icon": icon, "name": name, "info": info, "equip": equip}
        sl.addStretch()
        self._flame_side = side
        wrow = QHBoxLayout()
        wrow.addWidget(win, alignment=Qt.AlignmentFlag.AlignTop)
        wrow.addSpacing(16)
        wrow.addWidget(side, alignment=Qt.AlignmentFlag.AlignTop)
        wrow.addStretch()
        lay.addLayout(wrow)

        # 3) calculator
        h("3) Flame Calculator")
        row = QHBoxLayout()
        self.flame_calc_title = QLabel("")
        self.flame_calc_title.setStyleSheet("color: #e0e0e0; font-size: 14px; font-weight: bold;")
        self.flame_calc_title.setWordWrap(True)
        row.addWidget(self.flame_calc_title)
        row.addSpacing(20)
        row.addSpacing(16)
        self.flame_ocr_btn = QPushButton("📷 Scan flame")
        self.flame_ocr_btn.setStyleSheet(
            "QPushButton { background-color: #e67e22; color: white; border: none; border-radius: 4px;"
            " padding: 5px 12px; font-size: 12px; font-weight: bold; } QPushButton:hover { background-color: #d35400; }"
            " QPushButton:disabled { background-color: #3a3a3a; color: #777777; }")
        self.flame_ocr_btn.setToolTip("Open the item's Bonus Stat window in MapleStory with Details ON, click this, "
                                      "then drag a box around the window. Fills this card's flame.")
        self.flame_ocr_btn.clicked.connect(lambda _c: self._flame_quick_scan())
        row.addWidget(self.flame_ocr_btn)
        area_btn = QPushButton("Change area")
        area_btn.setStyleSheet("QPushButton { background-color: #2a2a2a; color: #cccccc; border: 1px solid #3a3a3a;"
                               " border-radius: 4px; padding: 5px 10px; font-size: 12px; }"
                               " QPushButton:hover { background-color: #3a3a3a; color: white; }")
        area_btn.setToolTip("Drag a new box around the Bonus Stat window (if you moved it in the game)")
        area_btn.clicked.connect(lambda _c: self._flame_start_scan("flame"))
        row.addWidget(area_btn)
        self.flame_ocr_status = QLabel("")
        self.flame_ocr_status.setStyleSheet("color: #aaaaaa; font-size: 12px;")
        self.flame_ocr_status.setWordWrap(True)
        row.addWidget(self.flame_ocr_status)
        row.addStretch()
        lay.addLayout(row)
        lay.addWidget(small("Click the value your item has on each line (click again to clear). Boss items have "
                            "exactly 4 lines. Tier chances: Powerful 3-6, Eternal 4-7, Abyssal 5-7.", wrap=True))
        self.flame_result_lbl = QLabel("")
        self.flame_result_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.flame_result_lbl.setStyleSheet("color: #e0e0e0; font-size: 13px; padding: 10px 14px; background-color: #1c1c1c;"
                                            " border: 1px solid #e67e22; border-radius: 6px;")
        self.flame_result_lbl.setWordWrap(True)
        self.flame_table = QTableWidget(0, 2 + len(FLAME_TIERS))
        self.flame_table.setHorizontalHeaderLabels(["Stat"] + [f"Tier {t}" for t in FLAME_TIERS] + ["Worth"])
        self.flame_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.flame_table.verticalHeader().setVisible(False)
        self.flame_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.flame_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.flame_table.setMinimumHeight(560)
        self.flame_table.setStyleSheet(
            "QTableWidget { background-color: #1c1c1c; color: #e0e0e0; gridline-color: #2d2d2d;"
            " border: 1px solid #2d2d2d; font-size: 13px; }"
            "QHeaderView::section { background-color: #e67e22; color: white; font-weight: bold;"
            " border: 1px solid #2d2d2d; padding: 4px; }")
        self.flame_table.cellClicked.connect(self._flame_cell_clicked)
        lay.addWidget(self.flame_result_lbl)  # odds right above the table, so they're visible while clicking lines
        lay.addWidget(self.flame_table)
        lay.addStretch()

        self.flame_char_combo.currentIndexChanged.connect(lambda _i: self._flame_load_char())
        self.flame_job_combo.currentTextChanged.connect(lambda _t: self._flame_changed())
        sc.setWidget(cont)
        self._flame_scroll = sc
        QVBoxLayout(page).addWidget(sc)
        page.layout().setContentsMargins(0, 0, 0, 0)
        def page_resized(e):
            QWidget.resizeEvent(page, e)
            self._flame_rescale(e.size().width())
        page.resizeEvent = page_resized
        self._flame_idx = self.view_stack.count()
        self.view_stack.addWidget(page)
        self._tab_buttons[self._flame_idx] = self.tab_flame
        self.tab_flame.clicked.connect(lambda _c: self.switch_global_tab(self._flame_idx))

    def _flame_start_scan(self, mode="equip"):
        if self.flame_char_combo.currentData() is None:
            return
        self._flame_scan_mode = mode
        if mode == "flame":
            self.flame_ocr_status.setText("Drag a box around the Bonus Stat window (Esc to cancel)…")
        else:
            self.flame_scan_status.setText("Drag a box around your equip window (Esc to cancel)…")
        self.showMinimized()  # out of the screenshot, but the taskbar button stays
        QTimer.singleShot(350, self._flame_grab_screen)

    def _find_on_screen(self, which):
        """(screen, rect) of the in-game window, MapleStory's monitor first; None if it isn't showing."""
        c = _maple_window_center()
        first = _screen_for_physical_point(*c) if c else None
        for screen in ([first] if first else []) + [s for s in QApplication.screens() if s is not first]:
            r = _find_game_window(_qpixmap_to_rgb(screen.grabWindow(0)), which)
            if r:
                return screen, QRect(*r)
        return None

    def _show_scan_box(self, screen, rect, hold=False, color="#e67e22", text="Reading this window"):
        if getattr(self, "_scan_box", None) is None:
            self._scan_box = _ScanBox()
        self._scan_box.place(screen, rect, color, text)
        if hold:
            self._scan_box.timer.stop()
        else:
            self._scan_box.timer.start(5000)

    @staticmethod
    def _maple_area():
        """(screen, rect) of the MapleStory window in that screen's pixels, or None."""
        mw = _maple_window_rect()
        screen = _screen_for_physical_point((mw[0] + mw[2]) // 2, (mw[1] + mw[3]) // 2) if mw else None
        if screen is None:
            return None
        g = screen.geometry()
        return screen, QRect(mw[0] - g.x(), mw[1] - g.y(), mw[2] - mw[0], mw[3] - mw[1])

    def _flame_auto_scan(self, mode):
        """Find the game window by itself (equip window or Bonus Stat window); fall back to the remembered box,
        then to dragging one."""
        if self.flame_char_combo.currentData() is None or (mode == "flame" and self._flame_slot is None):
            return
        self._flame_scan_mode = mode
        (self.flame_ocr_status if mode == "flame" else self.flame_scan_status).setText("Looking for the game window…")
        self.showMinimized()  # out of the screenshot, but the taskbar button stays

        def searching():
            area = self._maple_area()
            if area:  # blue box: where it's searching
                self._show_scan_box(*area, hold=True, color="#3498db",
                                    text="Looking for the " + ("equip window…" if mode == "equip" else "Bonus Stat window…"))
            QTimer.singleShot(250, lambda: self._flame_auto_found(mode))
        QTimer.singleShot(350, searching)

    def _flame_auto_found(self, mode):
        status = self.flame_ocr_status if mode == "flame" else self.flame_scan_status
        try:
            where = self._find_on_screen("equip" if mode == "equip" else "bonus")
            auto = where is not None
            if auto:
                self._show_scan_box(*where, hold=mode == "full")
            elif mode != "equip":
                where = self._scan_area_now()  # the box remembered from last time
            if where is None:
                what = "equip window" if mode == "equip" else "Bonus Stat window"
                status.setText(f"Couldn't find the {what} — drag a box around it (Esc to cancel)…")
                area = self._maple_area()
                if area:  # red box: searched here, nothing found
                    self._show_scan_box(*area, hold=True, color="#e74c3c", text=f"No {what} found here")
                QTimer.singleShot(1500, lambda: (self._scan_box.hide() if getattr(self, "_scan_box", None) else None,
                                                 self._flame_grab_screen()))
                return
            if not auto:
                self._show_scan_box(*where, hold=mode == "full", text="Reading the saved area")
            screen, rect = where
            if mode == "full":
                self._save_scan_area(rect, screen)
                self._full_scan_begin(rect, screen)
                self._full and self._full.update(auto=auto)
                return
            pix = screen.grabWindow(0).copy(rect)
            if auto and mode == "flame" and not _details_on(_qpixmap_to_rgb(pix)):
                self.showNormal()
                status.setText("Turn on \"Details\" in the Bonus Stat window (top right of Bonus Stats), then scan again.")
                return
        except Exception as e:
            self.showNormal()
            status.setText(f"Scan failed: {e}")
            return
        self._flame_scan_region(pix, where)

    def _flame_grab_screen(self):
        from PyQt6.QtGui import QCursor
        c = _maple_window_center()  # open the box on the monitor MapleStory is on
        screen = ((_screen_for_physical_point(*c) if c else None)
                  or QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen())
        self._capture_overlay = _RegionCaptureOverlay(
            screen.grabWindow(0), self._flame_scan_region, self._flame_scan_cancelled, screen.geometry())
        self._capture_overlay.show()
        self._capture_overlay.activateWindow()

    def _flame_scan_cancelled(self):
        self.showNormal()
        if getattr(self, "_flame_scan_mode", "") == "full":
            self.flame_scan_status.setText("Full scan cancelled.")
            return
        (self.flame_ocr_status if getattr(self, "_flame_scan_mode", "equip") == "flame"
         else self.flame_scan_status).setText("Scan cancelled.")

    def _flame_scan_region(self, pix, where=None):
        """where: (screen, rect) the picture came from; None = the box just dragged on the capture overlay."""
        self.showNormal()
        self.activateWindow()
        ov = getattr(self, "_capture_overlay", None)
        if where is None and getattr(ov, "selected_rect", None) is not None:
            where = (ov.screen(), ov.selected_rect)
        if self._flame_scan_mode in ("flame", "full") and where is not None:
            self._save_scan_area(where[1], where[0])
        if self._flame_scan_mode == "flame":
            self._flame_ocr_region(pix)
            return
        if self._flame_scan_mode == "full" and where is not None:
            self._full_scan_begin(where[1], where[0])
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            job = self._flame_setup()["job"]

            def dl(k, n):
                self.flame_scan_status.setText(f"Downloading {job} item icons (first time only)… {k}/{n}")
                QApplication.processEvents()
            failed = _fetch_class_icons(job, dl)

            def progress(k, n):
                self.flame_scan_status.setText(f"Looking for items… {k * 100 // n}%")
                QApplication.processEvents()
            found = _scan_equip_items(_qpixmap_to_rgb(pix), job, progress)
        finally:
            QApplication.restoreOverrideCursor()
        if not found:
            self.flame_scan_status.setText(("Couldn't download item icons (no internet?). " if failed else "") + "No items found. Make sure the whole equip window is in the box "
                                           "and the game UI is at 100% size.")
            return
        slots = self._flame_setup()["slots"]
        for slot, item in found.items():
            s = slots.setdefault(slot, {})
            if s.get("item") != item:
                s["item"], s["flame"] = item, {}
        if "Weapon" in found:
            self._flame_fill_base_att(slots["Weapon"])
        self.save_data()
        self._flame_refresh()
        missing = [s for s in FLAME_SLOTS if s not in found]
        self.flame_scan_status.setText(f"Found {len(found)} of {len(FLAME_SLOTS)} items."
                                       + (f" Not recognised: {', '.join(missing)} (pick those by hand)." if missing else "")
                                       + (f" ({failed} icons couldn't be downloaded — check your internet.)" if failed else ""))

    def _save_scan_area(self, rect, screen):
        """Remember the dragged Bonus Stat box, relative to the MapleStory window when it's open."""
        g = screen.geometry()
        x, y = g.x() + rect.x(), g.y() + rect.y()
        mw = _maple_window_rect()
        self.flame_scan_area = ({"rel": True, "x": x - mw[0], "y": y - mw[1]} if mw else {"rel": False, "x": x, "y": y})
        self.flame_scan_area.update(w=rect.width(), h=rect.height())
        self.save_data()

    def _scan_area_now(self):
        """(screen, rect inside that screen) for the remembered box, or None if there isn't one."""
        a = self.flame_scan_area
        if not a:
            return None
        x, y = a["x"], a["y"]
        if a.get("rel"):
            mw = _maple_window_rect()
            if not mw:
                return None
            x, y = x + mw[0], y + mw[1]
        screen = _screen_for_physical_point(x + a["w"] // 2, y + a["h"] // 2)
        if screen is None:
            return None
        g = screen.geometry()
        return screen, QRect(x - g.x(), y - g.y(), a["w"], a["h"])

    def _flame_quick_scan(self):
        """Scan flame: finds the Bonus Stat window by itself — no box to drag."""
        self._flame_auto_scan("flame")

    # ── Full scan: every equipped item, one after another ──
    def _full_scan_start(self):
        if self.flame_char_combo.currentData() is None:
            return
        slots = self._flame_setup()["slots"]
        queue = [sl for sl in FLAME_SCAN_ORDER if slots.get(sl, {}).get("item")]
        if not queue:
            self.flame_scan_status.setText("Nothing equipped yet — pick items or use 📷 Scan equip window first.")
            return
        self._full = {"queue": queue, "i": 0, "done": [], "skipped": [], "last": None, "same": 0}
        self._flame_auto_scan("full")

    def _full_scan_begin(self, rect, screen):
        try:
            self._full_scan_begin_inner(rect, screen)
        except Exception as e:
            self._full = None
            self.showNormal()
            self.flame_scan_status.setText(f"Full scan couldn't start: {e}")

    def _full_scan_begin_inner(self, rect, screen):
        self.showMinimized()  # stay out of the way; the small progress window does the talking
        f = self._full
        f["rect"], f["screen"] = rect, screen
        _fetch_class_icons(self._flame_setup()["job"])
        panel = QWidget(None, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        panel.setWindowTitle("BossTracker — Full flame scan")
        panel.setStyleSheet("QWidget { background-color: #1a1c20; color: #e0e0e0; font-size: 12px; }"
                            "QPushButton { background-color: #2a2a2a; border: 1px solid #3a3a3a; border-radius: 4px;"
                            " padding: 4px 10px; } QPushButton:hover { background-color: #e67e22; }")
        pl = QVBoxLayout(panel)
        top = QHBoxLayout()
        f["icon"] = QLabel()
        f["icon"].setFixedSize(72, 72)
        f["icon"].setAlignment(Qt.AlignmentFlag.AlignCenter)
        f["icon"].setStyleSheet("border: 2px solid #e67e22; border-radius: 8px; background-color: #23262b;")
        top.addWidget(f["icon"])
        f["now"] = QLabel("")
        f["now"].setWordWrap(True)
        f["now"].setStyleSheet("font-size: 13px; font-weight: bold; color: #f0c040;")
        top.addWidget(f["now"], 1)
        pl.addLayout(top)
        f["list"] = QLabel("")
        f["list"].setTextFormat(Qt.TextFormat.RichText)
        pl.addWidget(f["list"])
        br = QHBoxLayout()
        skip, stop = QPushButton("Skip this item"), QPushButton("Stop")
        skip.clicked.connect(lambda _c: self._full_scan_next(skipped=True))
        stop.clicked.connect(lambda _c: self._full_scan_finish(stopped=True))
        br.addWidget(skip)
        br.addWidget(stop)
        pl.addLayout(br)
        panel.resize(340, 150 + 18 * len(f["queue"]))
        g = screen.geometry()
        panel.move(g.x() + g.width() - panel.width() - 30, g.y() + 60)
        panel.closeEvent = lambda e: (e.accept(), self._full_scan_finish(stopped=True) if self._full else None)
        f["panel"] = panel
        panel.show()
        self._full_scan_show()
        f["timer"] = QTimer(self)
        f["timer"].setSingleShot(True)
        f["timer"].timeout.connect(self._full_scan_poll)
        f["timer"].start(600)

    def _full_scan_show(self, note=""):
        f = self._full
        rows = []
        for k, sl in enumerate(f["queue"]):
            mark = ("<span style='color:#2ecc71'>✓</span>" if sl in f["done"] else
                    "<span style='color:#e74c3c'>–</span>" if sl in f["skipped"] else
                    "<span style='color:#f0c040'>▶</span>" if k == f["i"] else "<span style='color:#666'>·</span>")
            item = self._flame_setup()["slots"][sl]["item"]
            style = "color:#ffffff;font-weight:bold" if k == f["i"] else "color:#aaaaaa"
            rows.append(f"{mark} <span style='{style}'>{sl}: {item}</span>")
        f["list"].setText("<br>".join(rows))
        if f["i"] < len(f["queue"]):
            sl = f["queue"][f["i"]]
            path = _flame_display_icon(self._flame_setup()["slots"][sl]["item"], self._flame_setup()["job"])
            f["icon"].setPixmap(_scaled_pixmap(path, 60) if path else QPixmap())
            f["now"].setText(f"{f['i'] + 1}/{len(f['queue'])} — put your {sl} "
                             f"({self._flame_setup()['slots'][sl]['item']}) in the Bonus Stat window" + (f"\n{note}" if note else ""))

    def _full_scan_poll(self):
        try:
            self._full_scan_poll_inner()
        except Exception as e:  # never leave the user stuck with a minimised app and a dead progress window
            if self._full:
                self._full_scan_show(f"Problem reading the screen: {e}")
                self._full["timer"].start(1500)

    def _full_scan_poll_inner(self):
        f = self._full
        if not f or f["i"] >= len(f["queue"]):
            return
        slot = f["queue"][f["i"]]
        st = self._flame_setup()
        card = st["slots"][slot]
        item = card["item"]
        rgb = _qpixmap_to_rgb(f["screen"].grabWindow(0).copy(f["rect"]))
        if f.get("auto") and _find_game_window(rgb, "bonus") is None:  # window moved or closed: look for it again
            where = self._find_on_screen("bonus")
            if where is None:
                f["last"], f["same"] = None, 0
                self._full_scan_show("Open the Bonus Stat window…")
                f["timer"].start(1000)
                return
            f["screen"], f["rect"] = where
            self._show_scan_box(*where, hold=True)
            rgb = _qpixmap_to_rgb(f["screen"].grabWindow(0).copy(f["rect"]))
        if f.get("auto") and not _details_on(rgb):
            f["last"], f["same"] = None, 0
            self._full_scan_show("Turn on \"Details\" in the Bonus Stat window")
            f["timer"].start(1000)
            return
        refs = [r for r in _flame_icon_refs(st["job"]) if r[0] == item]
        if refs and _icon_match_mse(rgb, refs) < 500:
            weapon = slot == "Weapon"
            if weapon and not f.get("att_done"):
                f["att_done"] = True
                self._flame_fill_base_att(card)
            flame, _n, _u = _read_flame_window(rgb, _flame_item_level(slot, item), weapon, card.get("base_att", 0) if weapon else 0)
            if flame:
                # accept once the same reading shows up twice (the window may still be animating the first time)
                f["same"] = f["same"] + 1 if flame == f["last"] else 1
                f["last"] = flame
                if f["same"] >= 2 and (len(flame) == 4 or f["same"] >= 3):
                    card["flame"] = flame
                    self.save_data()
                    f["done"].append(slot)
                    self._full_scan_next()
                    return
                self._full_scan_show("Reading the flame…")
        else:
            f["last"], f["same"] = None, 0
            self._full_scan_show("Waiting for it to show up…")
        f["timer"].start(700)

    def _full_scan_next(self, skipped=False):
        f = self._full
        if not f:
            return
        if skipped and f["i"] < len(f["queue"]):
            f["skipped"].append(f["queue"][f["i"]])
        f["i"] += 1
        f["last"], f["same"] = None, 0
        if f["i"] >= len(f["queue"]):
            self._full_scan_finish()
            return
        self._full_scan_show()
        f["timer"].start(700)

    def _full_scan_finish(self, stopped=False):
        f, self._full = self._full, None
        if not f:
            return
        if f.get("timer"):
            f["timer"].stop()
        if f.get("panel"):
            f["panel"].closeEvent = lambda e: e.accept()
            f["panel"].close()
        if getattr(self, "_scan_box", None) is not None:
            self._scan_box.hide()
        self.showNormal()
        self.activateWindow()
        self._flame_refresh()
        self.flame_scan_status.setText(("Full scan stopped. " if stopped else "Full scan done. ")
                                       + f"Read {len(f['done'])} of {len(f['queue'])} flames"
                                       + (f" (skipped: {', '.join(f['skipped'])})." if f["skipped"] else "."))

    def _flame_ocr_region(self, pix):
        slot = self._flame_slot
        if slot is None:
            return
        card = self._flame_card()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.flame_ocr_status.setText("Reading the flame…")
        QApplication.processEvents()
        try:
            rgb = _qpixmap_to_rgb(pix)
            # item: the name in the window if it's one of this slot's items, else the card's current item
            first = _read_flame_window(rgb, 0)
            names = [n.lower() for n in (first[1] if first[0] is not None else [])]
            item = next((it for it, _lv in FLAME_ITEMS[slot] for n in names
                         if it.lower() in n or (len(n) >= 6 and n in it.lower())), "")
            if not item and slot == "Weapon":  # "Destiny Bladecaster" -> Destiny Weapon (game names are per weapon type)
                item = next((it for it, _lv in FLAME_ITEMS[slot] for n in names
                             if n.startswith(it.rsplit(" ", 1)[0].lower())), "")
            item = item or card.get("item", "")
            if not item:
                self.flame_ocr_status.setText(f"Pick the {slot} item first (the window's item name wasn't recognised).")
                return
            weapon = slot == "Weapon"
            if weapon:
                self._flame_fill_base_att(card, item)
            flame, _names, unknown = _read_flame_window(rgb, _flame_item_level(slot, item), weapon,
                                                        card.get("base_att", 0) if weapon else 0)
        finally:
            QApplication.restoreOverrideCursor()
        if flame is None:
            self.flame_ocr_status.setText("Windows text recognition isn't available on this PC.")
            return
        if not flame:
            self.flame_ocr_status.setText("No flame lines found — make sure Details is ON and the whole list is in the box.")
            return
        if card.get("item") != item:
            card["item"] = item
        card["flame"] = flame
        self.save_data()
        self._flame_slot = None  # back to the "what to flame next" overview
        self._flame_refresh()
        msg = f"Read {len(flame)} line{'s' if len(flame) != 1 else ''} for {item}."
        if len(flame) != 4:
            msg += " Boss items have 4 — fix the missing one in the table."
        if unknown:
            msg += f" Couldn't place: {'; '.join(unknown[:3])}."
            if slot == "Weapon" and not card.get("base_att"):
                msg += " Fill in the weapon's base ATT at the top (step 1) and scan again for the ATT line."
        self.flame_ocr_status.setText(msg)
        self.flame_scan_status.setText(f"{slot}: {msg}")  # (the calculator's status is hidden on the overview)

    def _flame_fill_base_att(self, card, item=None):
        """Set the weapon card's base ATT from the game data of this job's version of the weapon."""
        att = _weapon_base_att(item or card.get("item", ""), self._flame_setup()["job"])
        if att:
            card["base_att"] = att
            if card is self._flame_card("eq", "Weapon"):
                self._flame_load_att()

    def _flame_rescale(self, width):
        """Grow the equip window, side panel and tiles with the window (1.0 at ~1400 px wide, up to 1.7)."""
        k = min(1.7, max(1.0, round(width / 1400, 1)))
        if k == self._flame_k:
            return
        self._flame_k = k
        for w in self._flame_spacers:
            w.setFixedSize(int(56 * k), int(56 * k))
            if isinstance(w, QToolButton):
                w.setIconSize(QSize(int(44 * k), int(44 * k)))
        for c in self.flame_cards.values():
            c["frame"].setFixedWidth(int(320 * k))
        if self.flame_char_combo.currentData() is not None:
            self._flame_refresh()

    def _flame_setup(self, cid=None):
        cid = self.flame_char_combo.currentData() if cid is None else cid
        c = next((c for c in self.characters if c["id"] == cid), None)
        if c is not None and not c.get("job") and cid in self.char_flame_setups:
            c["job"] = self.char_flame_setups[cid]["job"]  # older saves: the class was picked in the flame calculator
        st = self.char_flame_setups.setdefault(cid, {"job": "Hero", "weights": list(FLAME_DEFAULT_WEIGHTS), "slots": {}})
        if c is not None and c.get("job"):
            st["job"] = c["job"]
        return st

    def update_flame_page(self):
        cur = self.flame_char_combo.currentData()
        self._flame_loading = True
        self.flame_char_combo.clear()
        for c in self.characters:
            self.flame_char_combo.addItem(c["name"] + (" (retired)" if c.get("retired") else ""), c["id"])
        i = self.flame_char_combo.findData(cur)
        self.flame_char_combo.setCurrentIndex(max(i, 0))
        self._flame_loading = False
        self._flame_load_char()

    def _flame_load_char(self):
        if self._flame_loading or self.flame_char_combo.currentData() is None:
            return
        st = self._flame_setup()
        self._flame_loading = True
        self.flame_job_combo.setCurrentText(st["job"])
        for sp, v in zip(self.flame_weight_spins, st["weights"]):
            sp.setValue(v)
        self._flame_loading = False
        self._flame_load_att()
        self._flame_refresh()

    def _flame_card(self, target=None, slot=None):
        """Saved data of one card: the equipped item lives in slots[slot], the other item in slots[slot]["spare"]."""
        s = self._flame_setup()["slots"].setdefault(slot or self._flame_slot, {})
        return s if (target or self._flame_target) == "eq" else s.setdefault("spare", {})

    def _flame_load_att(self):
        self._flame_loading = True
        self.flame_att_spin.setValue(self._flame_card("eq", "Weapon").get("base_att", 0))
        self._flame_loading = False

    def _flame_select_slot(self, slot):
        if slot == self._flame_slot:  # clicking the selected slot again goes back to the overview
            slot = None
        self._flame_slot, self._flame_target = slot, "eq"  # (Weapon has only the Equipped card)
        self._flame_load_att()
        self._flame_refresh()

    def _flame_select_target(self, target):
        self._flame_target = "eq" if self._flame_slot in FLAME_SINGLE_CARD else target
        self._flame_load_att()
        self._flame_refresh()

    def _flame_remove(self, slot, target):
        """Right-click: clear that item (and its flame). Removing the equipped one equips the other item, if any."""
        if slot is None or self.flame_char_combo.currentData() is None:
            return
        c = self._flame_card(target, slot)
        if not c.get("item"):
            return
        gone = c["item"]
        c["item"], c["flame"] = "", {}
        spare = self._flame_card("spare", slot)
        if target == "eq" and spare.get("item"):  # the other item moves up into the equipped spot
            for k in ("item", "flame", "base_att"):
                if k in spare:
                    c[k] = spare.pop(k)
            spare.clear()
        if self._flame_slot == slot:
            self._flame_target = "eq"
        self.save_data()
        self._flame_refresh()
        self.flame_scan_status.setText(f"Removed {gone} from {slot}." + (f" Equipped {c['item']} instead." if c.get("item") else ""))

    def _flame_swap(self):
        """Equip the other item: swap item, flame and base ATT between the two cards."""
        eq, spare = self._flame_card("eq"), self._flame_card("spare")
        if not spare.get("item"):
            return
        for k in ("item", "flame", "base_att"):
            eq[k], spare[k] = spare.get(k, {} if k == "flame" else ("" if k == "item" else 0)), \
                eq.get(k, {} if k == "flame" else ("" if k == "item" else 0))
        self._flame_target = "eq"
        self._flame_load_att()
        self.save_data()
        self._flame_refresh()

    def _flame_changed(self):
        """Copy job, weights and weapon base ATT into the character's saved setup, save, redraw."""
        if self._flame_loading or self.flame_char_combo.currentData() is None:
            return
        st = self._flame_setup()
        st["job"] = self.flame_job_combo.currentText()
        c = next((c for c in self.characters if c["id"] == self.flame_char_combo.currentData()), None)
        if c is not None and c.get("job") != st["job"]:  # the class lives on the character: keep both in step
            c["job"] = st["job"]
            self.update_overview_calendar()
        st["weights"] = [sp.value() for sp in self.flame_weight_spins]
        self._flame_card("eq", "Weapon")["base_att"] = self.flame_att_spin.value()
        self.save_data()
        self._flame_refresh()

    def _flame_pick_item(self, slot, target="eq"):
        """Item list for one card of a slot. Picking a different item clears that card's flame."""
        if slot != self._flame_slot or target != self._flame_target:
            self._flame_slot, self._flame_target = slot, target
            self._flame_load_att()
        self._flame_refresh()
        if self.flame_char_combo.currentData() is None:
            return
        menu = QMenu(self)
        menu.setStyleSheet("QMenu { background-color: #1c1c1c; color: #e0e0e0; border: 1px solid #3a3a3a; }"
                           "QMenu::item { padding: 6px 18px; } QMenu::item:selected { background-color: #e67e22; }")
        menu.addAction("— None —").setData("")
        for name, lv in FLAME_ITEMS[slot]:
            path = _flame_display_icon(name, self._flame_setup()["job"])
            act = menu.addAction(f"{name}    Lv. {lv}")
            act.setData(name)
            if path:
                act.setIcon(QIcon(_scaled_pixmap(path, 32)))
        from PyQt6.QtGui import QCursor
        chosen = menu.exec(QCursor.pos())
        if chosen is not None:
            s = self._flame_card(target, slot)
            if s.get("item", "") != chosen.data():
                s["item"] = chosen.data()
                s["flame"] = {}
                self.save_data()
        self._flame_refresh()

    def _flame_cell_clicked(self, row, col):
        if not 1 <= col <= len(FLAME_TIERS) or self.flame_char_combo.currentData() is None or self._flame_slot is None:
            return
        s = self._flame_card()
        if not s.get("item"):
            return
        stat = self.flame_table.item(row, 0).text()
        flame = s.setdefault("flame", {})
        tier = _flame_tiers(s["item"])[col - 1]
        if flame.get(stat) == tier:
            flame.pop(stat)
        else:
            flame[stat] = tier
        self.save_data()
        self._flame_refresh()

    def _flame_prefetch_icons(self, job):
        if getattr(self, "_icon_thread", None) is not None and self._icon_thread.isRunning():
            return
        if all(_cached_icon(iid) for _i, iid, _t in _flame_class_icon_ids(job)):
            return
        self._icon_thread = _IconFetchThread(job, self)
        self._icon_thread.done.connect(self._flame_refresh)
        self._icon_thread.start()

    def _flame_refresh(self):
        if self.flame_char_combo.currentData() is None:
            self.flame_calc_title.setText("Add a character on the main page first.")
            return
        st = self._flame_setup()
        self._flame_prefetch_icons(st["job"])
        weights = _flame_weights(st["job"], *st["weights"])
        main, sec, _m = FLAME_JOBS[st["job"]]
        self.flame_stats_lbl.setText(f"Main: {'/'.join(main)}" + (f"   Secondary: {'/'.join(sec)}" if sec else ""))
        base_att = st["slots"].get("Weapon", {}).get("base_att", 0)  # equipped weapon (for the tiles)
        self.flame_portrait_name.setText(self.flame_char_combo.currentText())
        self.flame_portrait_job.setText(st["job"])
        art = os.path.join(ITEMS_ASSETS_DIR, "classes", st["job"].replace("/", "-") + ".png")  # class artwork
        wp = art if os.path.exists(art) else _flame_display_icon(st["slots"].get("Weapon", {}).get("item", ""), st["job"])
        self.flame_portrait_icon.setPixmap(_scaled_pixmap(wp, int((150 if wp == art else 72) * self._flame_k)) if wp else QPixmap())
        for slot, b in self.flame_slot_btns.items():
            s = st["slots"].get(slot, {})
            item = s.get("item", "")
            level = _flame_item_level(slot, item)
            path = _flame_display_icon(item, st["job"])
            b.setIcon(QIcon(_scaled_pixmap(path, int(44 * self._flame_k))) if path else QIcon())
            short = _FLAME_SLOT_SHORT.get(slot, slot.upper())
            b.setText("" if path else (item[:14] if item else short))
            if item:
                sc = _flame_score(s.get("flame", {}), level, weights, base_att, slot == "Weapon")
                b.setToolTip(f"{slot}: {item} (Lv. {level})" + (f"\nFlame score: {sc:g}" if s.get("flame") else "\nNo flame entered"))
            else:
                b.setToolTip(f"{slot}: empty — click to pick an item")
            b.setStyleSheet(self._FLAME_SLOT_CSS.format(
                b="2px solid #e67e22" if slot == self._flame_slot else "1px solid #3a3a3a"))

        slot = self._flame_slot
        overview = slot is None
        self.flame_cards_box.setVisible(not overview)
        self.flame_overview.setVisible(overview)
        self._flame_side.setFixedWidth(int((620 if overview else 350) * self._flame_k))
        for wdg in (self.flame_table, self.flame_ocr_btn, self.flame_ocr_status):
            wdg.setVisible(not overview)
        if overview:
            self.flame_side_title.setText("What to flame next")
            self.flame_result_lbl.setVisible(False)
            self.flame_calc_title.setText("Click a slot in the equip window to see its items and edit a flame.")
            self._flame_fill_overview(st, weights)
            return
        weapon = slot == "Weapon"
        self.flame_ocr_btn.setToolTip("Open the item's Bonus Stat window in MapleStory with Details ON, click this, "
                                      "then drag a box around the window (only the first time — it remembers where). Fills this card's flame."
                                      + (" The ATT line needs the weapon's base ATT filled in." if weapon else ""))
        single = slot in FLAME_SINGLE_CARD  # weapon / medal / pocket: just the equipped one
        self.flame_cards["spare"]["frame"].setVisible(not single)
        if single:
            self._flame_target = "eq"

        # side panel: the slot's equipped item and the other item
        self.flame_side_title.setText(slot)
        scores = {}
        for target, w in self.flame_cards.items():
            c = st["slots"].get(slot, {}) if target == "eq" else st["slots"].get(slot, {}).get("spare", {})
            it, lv = c.get("item", ""), _flame_item_level(slot, c.get("item", ""))
            p = _flame_display_icon(it, st["job"]) if it else None
            w["icon"].setPixmap(_scaled_pixmap(p, 44) if p else QPixmap())
            w["name"].setText(it or "(empty)")
            if it:
                sc = _flame_score(c.get("flame", {}), lv, weights, c.get("base_att", 0), weapon)
                scores[target] = sc
                txt = f"Lv. {lv} · " + (f"flame score <b style='color:#f0c040'>{sc:g}</b>" if c.get("flame") else "no flame entered")
                if c.get("flame"):  # full totals, mixed lines merged into each stat (STR+DEX 40 -> STR +40, DEX +40)
                    txt += f"<br><span style='color:#7fd4ff'>{_flame_totals(c['flame'], lv, c.get('base_att', 0), weapon)}</span>"
            else:
                txt = "Click <b>Change item</b> to pick one" if target == "spare" else "Nothing equipped"
            w["info"].setText(txt)
            sel = target == self._flame_target
            w["frame"].setStyleSheet("QFrame#flameCard { background-color: %s; border: %s; border-radius: 8px; }"
                                     % ("#262a30" if sel else "#202328", "2px solid #e67e22" if sel else "1px solid #3a3f47"))
            if w["equip"] is not None:
                w["equip"].setEnabled(bool(it))
        if "eq" in scores and "spare" in scores:
            d = scores["spare"] - scores["eq"]
            col = "#2ecc71" if d > 0 else "#e74c3c" if d < 0 else "#aaaaaa"
            self.flame_cards["spare"]["info"].setText(self.flame_cards["spare"]["info"].text()
                                                      + f"<br><b style='color:{col}'>{d:+g}</b> vs equipped")

        s = self._flame_card()
        item = s.get("item", "")
        level = _flame_item_level(slot, item)
        flame = s.get("flame", {})
        base_att = s.get("base_att", 0) if weapon else 0
        which = "Equipped" if self._flame_target == "eq" else "Other item"
        self.flame_calc_title.setText(f"{slot} · {which}: {item}  (Lv. {level})" if item
                                      else f"{slot} · {which}: pick an item in the panel above")
        lines = FLAME_LINES_WEAPON if weapon else FLAME_LINES_ARMOR
        t = self.flame_table
        t.setRowCount(len(lines))
        tiers = _flame_tiers(item)
        t.setHorizontalHeaderLabels(["Stat"] + [f"Tier {x}" for x in tiers] + ["Worth"])
        for r, stat in enumerate(lines):
            t.setItem(r, 0, QTableWidgetItem(stat))
            for c, tier in enumerate(tiers, start=1):
                v = _flame_value(stat, tier, level, base_att, weapon) if item else ""
                cell = QTableWidgetItem(f"{v}%" if item and stat.endswith("%") else str(v))
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if item and flame.get(stat) == tier:
                    cell.setBackground(QColor("#e67e22"))
                    cell.setForeground(QColor("white"))
                t.setItem(r, c, cell)
            wv = weights.get(stat, 0)
            worth = QTableWidgetItem(f"×{wv:g}" if wv else "—")
            worth.setForeground(QColor("#888888"))
            t.setItem(r, len(FLAME_TIERS) + 1, worth)

        self.flame_result_lbl.setVisible(bool(item))
        if not item:
            self.flame_result_lbl.setText("")
            return
        note = ("<br><span style='color:#e74c3c'>Enter the weapon's base ATT at the top (step 1) for ATT lines to count.</span>"
                if weapon and not base_att else "")
        cur = _flame_score(flame, level, weights, base_att, weapon)
        n = sum(1 for v in flame.values() if v)
        nb = _flame_nonboss(item)
        warn = ("" if nb or n == 4 else f" <span style='color:#e74c3c'>({n} lines picked — boss items have 4)</span>")
        if nb:
            warn += (" <span style='color:#e67e22'>(Gollux gear: not boss-flame gear — 1-4 lines, tiers 1-5,"
                     " so flames are much weaker here)</span>")
        parts = [f"<b>Your flame score: <span style='color:#f0c040'>{cur:g}</span></b> main stat · {n} lines{warn}"]
        if flame:
            parts.append(f"<b>Total stats:</b> <span style='color:#7fd4ff'>{_flame_totals(flame, level, base_att, weapon)}</span>")
        for ftype in FLAME_TIER_PROBS:
            p, avg, gain = _flame_beat_chance(cur, level, weights, ftype, base_att, weapon, nb)
            tries = f"~{1 / p:,.0f} flames on average" if p else "can't be beaten"
            per_pt = f" · +{gain:.3g} score per flame (~{1 / gain:,.0f} flames per +1 score)" if gain else ""
            parts.append(f"<b>{ftype}:</b> {p * 100:.3g}% chance to beat it ({tries}) · average roll {avg:.0f}{per_pt}")
        self.flame_result_lbl.setText("<br>".join(parts) + note)

    def _flame_fill_overview(self, st, weights):
        """Icons of every item you have (equipped + other), highest chance to improve first, like whackybeanz."""
        g = self.flame_overview_grid
        while g.count():
            w = g.takeAt(0).widget()
            if w:
                w.setParent(None)  # detach now so stale tiles never linger
                w.deleteLater()
        ftype = self._flame_overview_type
        entries = []
        for slot in FLAME_SLOTS:
            s = st["slots"].get(slot, {})
            for target, c in (("eq", s), ("spare", s.get("spare", {}))):
                item = c.get("item", "")
                if not item or (slot in FLAME_SINGLE_CARD and target == "spare"):
                    continue
                lv, weapon = _flame_item_level(slot, item), slot == "Weapon"
                ba = c.get("base_att", 0) if weapon else 0
                p = _flame_beat_chance(_flame_score(c.get("flame", {}), lv, weights, ba, weapon), lv, weights, ftype, ba,
                                       weapon, _flame_nonboss(item))[0]
                entries.append((p, slot, target, item))
        if not entries:
            lbl = QLabel("No items yet — click a slot or use 📷 Scan equip window.")
            lbl.setStyleSheet("color: #888888; font-size: 12px;")
            g.addWidget(lbl, 0, 0)
            return
        per_row = 6
        for i, (p, slot, target, item) in enumerate(sorted(entries, key=lambda e: -e[0])):
            r, c = divmod(i, per_row)
            tile = QToolButton()
            k = self._flame_k
            tile.setFixedSize(int(76 * k), int(76 * k))
            tile.setIconSize(QSize(int(56 * k), int(56 * k)))
            path = _flame_display_icon(item, st["job"])
            if path:
                tile.setIcon(QIcon(_scaled_pixmap(path, int(56 * k))))
            else:
                tile.setText(item[:8])
            eq = target == "eq"
            tile.setToolTip(f"{slot} · {'Equipped' if eq else 'Other item'}: {item}\n"
                            f"{p * 100:.3f}% chance one {self._flame_overview_type} improves it")
            tile.setStyleSheet("QToolButton { background-color: #23262b; border: %s; border-radius: 6px; color: #aaaaaa;"
                               " font-size: 9px; } QToolButton:hover { background-color: #30343b; }"
                               % ("2px solid #e67e22" if eq else "1px solid #4a505a"))
            tile.clicked.connect(lambda _c, s=slot, t=target: (self._flame_select_slot(s), self._flame_select_target(t)))
            tile.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            tile.customContextMenuRequested.connect(lambda _p, s=slot, t=target: self._flame_remove(s, t))
            pct = QLabel(f"{p * 100:.3f}%")
            pct.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pct.setStyleSheet(f"color: {'#e0e0e0' if eq else '#9aa0aa'}; font-size: 13px; font-weight: bold;")
            box = QWidget()
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(2)
            bl.addWidget(tile, alignment=Qt.AlignmentFlag.AlignHCenter)
            bl.addWidget(pct)
            g.addWidget(box, r, c * 2)
            if c < per_row - 1 and i < len(entries) - 1:
                arrow = QLabel("›")
                arrow.setStyleSheet("color: #8a909a; font-size: 24px; font-weight: bold;")
                g.addWidget(arrow, r, c * 2 + 1, alignment=Qt.AlignmentFlag.AlignVCenter)

    def build_boss_info_page(self):
        page = QWidget()
        page.setStyleSheet("background-color: #121212;")
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        bar = QWidget()
        bar.setStyleSheet("background-color: #1a1a1a; border-bottom: 1px solid #2a2a2a;")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(24, 8, 24, 8)
        self.boss_info_search = QLineEdit()
        self.boss_info_search.setPlaceholderText("🔍 Search boss or drop…")
        self.boss_info_search.setClearButtonEnabled(True)
        self.boss_info_search.setFixedWidth(260)
        self.boss_info_search.setStyleSheet(
            "QLineEdit { background-color: #222222; color: #e0e0e0; border: 1px solid #3a3a3a;"
            " border-radius: 4px; padding: 4px 8px; font-size: 13px; }"
            "QLineEdit:focus { border: 1px solid #e67e22; }")
        self.boss_info_search.textChanged.connect(lambda _t: self.update_boss_info_page())
        bl.addWidget(self.boss_info_search)
        bl.addStretch()
        root.addWidget(bar)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setStyleSheet("background: transparent; border: none;")
        cont = QWidget()
        cont.setStyleSheet("background-color: #121212;")
        self.boss_info_layout = QVBoxLayout(cont)
        self.boss_info_layout.setContentsMargins(24, 18, 24, 24)
        self.boss_info_layout.setSpacing(12)
        self.boss_info_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        sc.setWidget(cont)
        root.addWidget(sc)
        self.view_stack.addWidget(page)

    def update_boss_info_page(self):
        """One card per boss (most valuable first): difficulties, solo crystal meso and drops.
        Rebuilt on every visit because custom items can change BOSS_DROPS."""
        lay = self.boss_info_layout
        while lay.count():
            w = lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        title = QLabel("Boss Info")
        title.setStyleSheet("color: #e67e22; font-size: 22px; font-weight: bold;")
        lay.addWidget(title)
        note = QLabel("Crystal prices are for 1 person — they're split by party size.")
        note.setStyleSheet("color: #777777; font-size: 11px; padding-bottom: 4px;")
        lay.addWidget(note)

        txt = "background: transparent; border: none;"
        query = self.boss_info_search.text().strip().lower()
        for path, key, display in sorted(_boss_files(), key=lambda b: -_boss_worth(b[1])):
            tiers = BOSS_DIFFICULTY_MAP.get(key)
            if not tiers:
                continue
            drop_names = {i.lower() for d in tiers for i in BOSS_DROPS.get((key, d), [])}
            if query and query not in display.lower() and not any(query in n for n in drop_names):
                continue
            card = QFrame()
            card.setStyleSheet("QFrame { background-color: #1a1a1a; border: 1px solid #252525; border-radius: 6px; }")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 10, 12, 10)

            head = QHBoxLayout()
            icon = QLabel()
            icon.setPixmap(_scaled_pixmap(path, 44))
            icon.setStyleSheet(txt)
            head.addWidget(icon)
            name = QLabel(display)
            name.setStyleSheet(f"color: #ffffff; font-size: 16px; font-weight: bold; {txt}")
            head.addWidget(name)
            monthly = key in MONTHLY_BOSSES
            tag = QLabel("Monthly" if monthly else "Weekly")
            tag.setStyleSheet(f"color: {'#bf55ec' if monthly else '#3498db'}; font-size: 11px; font-weight: bold;"
                              f" padding: 1px 6px; border: 1px solid {'#bf55ec' if monthly else '#3498db'}; border-radius: 3px;")
            head.addWidget(tag, alignment=Qt.AlignmentFlag.AlignVCenter)
            head.addStretch()
            cl.addLayout(head)

            grid = QGridLayout()
            grid.setHorizontalSpacing(18)
            grid.setVerticalSpacing(6)
            for col, h in enumerate(("Difficulty", "Level", "Force", "Max Force", "HP", "5% HP", "Crystal", "Drops")):
                hl = QLabel(h)
                hl.setStyleSheet(f"color: #666666; font-size: 10px; font-weight: bold; {txt}")
                grid.addWidget(hl, 0, col)

            def cell(text, color, row, col, tip=None):
                lbl = QLabel(text)
                lbl.setStyleSheet(f"color: {color}; font-weight: bold; font-size: 12px; {txt}")
                if tip:
                    lbl.setToolTip(tip)
                grid.addWidget(lbl, row, col)

            for row, (diff, meso) in enumerate(tiers.items(), start=1):
                level, force, hp = BOSS_STATS.get((key, diff), (None, None, None))
                cell(diff, "#e67e22", row, 0)
                cell(str(level) if level else "?", "#e0e0e0", row, 1)
                cell(force or "?", "#3498db" if force and force.startswith("ARC") else "#bf55ec"
                     if force and force.startswith("SAC") else "#888888", row, 2,
                     "ARC = Arcane Power, SAC = Sacred Power (two numbers = phase 1 / phase 2)")
                mx = _max_force(force)
                cell(f"{mx[0]}  ({mx[1]} dmg)" if mx else "—", "#2ecc71" if mx else "#888888", row, 3,
                     "Arcane: 1.5× the required ARC → 1.5× damage\nSacred: required SAC + 50 → 1.25× damage"
                     if mx else None)
                cell(_fmt_hp(hp) if hp else "?", "#e74c3c", row, 4, f"{hp:,} HP (all phases)" if hp else None)
                cell(_fmt_hp(hp // 20) if hp else "?", "#ff8a80", row, 5, f"{hp // 20:,}" if hp else None)
                cell(_fmt_meso_short(meso), "#f0c040", row, 6, f"{meso:,} meso (1 person)")
                drops = QHBoxLayout()
                drops.setSpacing(10)
                items = BOSS_DROPS.get((key, diff), [])
                for item in items:
                    ip = os.path.join(ITEMS_ASSETS_DIR, f"{item}.png")
                    if os.path.exists(ip):
                        il = QLabel()
                        il.setPixmap(_scaled_pixmap(ip, 22))
                        il.setStyleSheet(txt)
                        drops.addWidget(il)
                    nl = QLabel(item)
                    nl.setToolTip(_item_category(item))
                    nl.setStyleSheet(f"color: #cccccc; font-size: 11px; {txt}")
                    drops.addWidget(nl)
                if not items:
                    none = QLabel("no tracked drops")
                    none.setStyleSheet(f"color: #555555; font-size: 11px; {txt}")
                    drops.addWidget(none)
                drops.addStretch()
                grid.addLayout(drops, row, 7)
            grid.setColumnStretch(7, 1)
            cl.addLayout(grid)
            lay.addWidget(card)

    def build_item_scanner_page(self):
        page = QWidget()
        page.setStyleSheet("background-color: #121212;")

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background: transparent; border: none;")

        content = QWidget()
        content.setStyleSheet("background-color: #121212;")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(30, 20, 30, 30)
        layout.setSpacing(14)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        title = QLabel("Item Scanner")
        title.setStyleSheet("color: #e67e22; font-size: 22px; font-weight: bold;")
        layout.addWidget(title)

        subtitle = QLabel(
            "Hover an item tooltip anywhere on screen (e.g. in-game) and press F9 — no need to move "
            "your mouse off the item first. The screenshot is grabbed instantly and the tooltip region "
            "is auto-detected. Windows' built-in OCR reads the stats; it isn't perfect on small game "
            "fonts, so the raw text is always shown below to double-check."
        )
        subtitle.setStyleSheet("color: #888888; font-size: 12px;")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        capture_btn = QPushButton("\U0001F4F7  Capture Now (or press F9 anywhere)")
        capture_btn.setStyleSheet("""
            QPushButton { background-color: #e67e22; color: white; font-weight: bold; font-size: 14px;
                          border-radius: 6px; padding: 10px 20px; border: none; }
            QPushButton:hover { background-color: #d35400; }
        """)
        capture_btn.clicked.connect(self._start_item_scan)
        layout.addWidget(capture_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        self._scanner_status_label = QLabel("Hover a tooltip and press F9, or click Capture Now.")
        self._scanner_status_label.setStyleSheet("color: #666666; font-size: 12px;")
        layout.addWidget(self._scanner_status_label)

        row = QHBoxLayout()
        row.setSpacing(16)

        self._scanner_thumb = QLabel("No capture yet")
        self._scanner_thumb.setFixedSize(240, 240)
        self._scanner_thumb.setStyleSheet("background-color: #1a1a1a; border: 1px solid #333; border-radius: 4px; color: #555555;")
        self._scanner_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self._scanner_thumb)

        self._scanner_result_frame = QFrame()
        self._scanner_result_frame.setStyleSheet("background-color: #1a1a1a; border: 1px solid #333; border-radius: 4px;")
        self._scanner_result_layout = QVBoxLayout(self._scanner_result_frame)
        self._scanner_result_layout.setContentsMargins(16, 16, 16, 16)
        self._scanner_result_layout.setSpacing(6)
        self._scanner_result_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        placeholder = QLabel("No capture yet.")
        placeholder.setStyleSheet("color: #555555;")
        self._scanner_result_layout.addWidget(placeholder)
        row.addWidget(self._scanner_result_frame, stretch=1)

        layout.addLayout(row)

        raw_label = QLabel("Raw OCR text")
        raw_label.setStyleSheet("color: #888888; font-size: 12px; margin-top: 8px;")
        layout.addWidget(raw_label)

        self._scanner_raw_text = QPlainTextEdit()
        self._scanner_raw_text.setReadOnly(True)
        self._scanner_raw_text.setStyleSheet(
            "background-color: #1a1a1a; color: #999999; border: 1px solid #333; "
            "border-radius: 4px; font-family: Consolas, monospace; font-size: 11px;"
        )
        self._scanner_raw_text.setFixedHeight(120)
        layout.addWidget(self._scanner_raw_text)

        scroll.setWidget(content)
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.addWidget(scroll)

        self.view_stack.addWidget(page)

    def _start_item_scan(self):
        cursor_x, cursor_y = _get_cursor_pos()
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            self._scanner_status_label.setText("Could not access a screen to capture.")
            return
        full_pixmap = screen.grabWindow(0)
        detected_rect = _detect_tooltip_region(full_pixmap, cursor_x, cursor_y)
        if detected_rect is not None:
            self._scanner_status_label.setText(
                "Auto-detected tooltip region (best-effort — check the thumbnail) — reading text…"
            )
            QApplication.processEvents()
            self._process_captured_region(full_pixmap.copy(detected_rect))
        else:
            self._scanner_status_label.setText(
                "Couldn't confidently auto-detect the tooltip — drag a box around it."
            )
            self.showNormal()
            self.activateWindow()
            self._capture_overlay = _RegionCaptureOverlay(
                full_pixmap, self._on_scan_region_selected, self._on_scan_cancelled
            )
            self._capture_overlay.showFullScreen()

    def _on_scan_cancelled(self):
        self.showNormal()
        self._scanner_status_label.setText("Capture cancelled.")

    def _on_scan_region_selected(self, cropped_pixmap: QPixmap):
        self.showNormal()
        self._scanner_status_label.setText("Reading text…")
        QApplication.processEvents()
        self._process_captured_region(cropped_pixmap)

    def _process_captured_region(self, cropped_pixmap: QPixmap):
        self._scanner_thumb.setPixmap(
            cropped_pixmap.scaled(
                self._scanner_thumb.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        QApplication.processEvents()
        text = self._run_windows_ocr(cropped_pixmap)
        if text is None:
            self._scanner_status_label.setText(
                "OCR failed — Windows OCR language pack may not be installed on this system."
            )
            return
        parsed = self._parse_item_stats(text)
        parsed["stars"] = _count_star_icons(cropped_pixmap)
        self._render_scan_result(parsed, text)
        self._scanner_status_label.setText("Done. Press F9 (while hovering an item) to scan another.")

    def _run_windows_ocr(self, pixmap: QPixmap):
        tmp_dir = tempfile.gettempdir()
        tmp_image_path = os.path.join(tmp_dir, f"boss_scan_{os.getpid()}.png")
        tmp_script_path = os.path.join(tmp_dir, f"boss_scan_ocr_{os.getpid()}.ps1")
        # Small in-game fonts OCR far better upscaled + contrast/sharpness boosted — validated
        # directly (4x LANCZOS + contrast 1.4 + sharpness 2.0 recovered several stat lines and
        # the potential grade word that a plain 3x Qt-scaled image missed entirely).
        arr = _pixmap_to_rgb_array(pixmap)
        img = Image.fromarray(arr)
        img = img.resize((img.width * 4, img.height * 4), Image.LANCZOS)
        img = ImageEnhance.Contrast(img).enhance(1.4)
        img = ImageEnhance.Sharpness(img).enhance(2.0)
        img.save(tmp_image_path, "PNG")
        with open(tmp_script_path, "w", encoding="utf-8") as f:
            f.write(_OCR_POWERSHELL_SCRIPT)
        try:
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-File", tmp_script_path, "-ImagePath", tmp_image_path],
                capture_output=True, text=True, timeout=20,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        finally:
            for p in (tmp_image_path, tmp_script_path):
                try:
                    os.remove(p)
                except OSError:
                    pass
        if proc.returncode != 0:
            return None
        text = proc.stdout.strip()
        if not text or text == "__OCR_ENGINE_UNAVAILABLE__":
            return None
        return text

    _STAT_NAMES_ALT = r"STR|DEX|INT|LUK|All\s*Stats?|Max\s*HP|Max\s*MP|Attack\s*Power|Magic\s*ATT|Defense"
    # Stat lines look like "STR +217 (40 +117 +60)": base 40, +117 from Star Force/Potential,
    # +60 from Flame — the LAST number in the parens is the flame contribution for that stat.
    # The gap before "(" must not cross into another stat's name — otherwise, when OCR drops a
    # stat's own numbers entirely (common), this would silently grab the NEXT stat's parenthetical
    # and report it as this stat's value instead of correctly finding nothing.
    _STAT_LINE_RE = re.compile(
        r"\b(" + _STAT_NAMES_ALT + r")\b"
        r"(?:(?!\b(?:" + _STAT_NAMES_ALT + r")\b).){0,20}?\(([^)]*)\)",
        re.IGNORECASE,
    )
    _KNOWN_EQUIP_SLOTS = {
        "HAT", "CAPE", "GLOVES", "GLOVE", "SHOES", "TOP", "BOTTOM", "OVERALL", "SHOULDER",
        "BELT", "FACE", "EYE", "EARRINGS", "PENDANT", "RING", "BADGE", "MEDAL", "POCKET",
        "EMBLEM", "WEAPON", "SHIELD", "ARMOR",
    }
    _FLAME_STAT_NAMES = {"STR", "DEX", "INT", "LUK", "ALL STATS", "ALL STAT"}
    # Windows OCR occasionally emits stray box/bullet/private-use glyphs this font can't render
    # (shown as tofu boxes) — strip anything outside plain printable text before parsing/display.
    _STRAY_GLYPH_RE = re.compile(r"[^A-Za-z0-9%/:.,+\-()'\s]")

    def _parse_item_stats(self, text: str) -> dict:
        # This is the real native MapleStory tooltip (STR/DEX/.../Potential), not literal
        # "STARS/FLAME/POTENTIAL" label text — those never appear in the actual game tooltip.
        flat = re.sub(r"\s+", " ", text.replace("•", " ")).strip()
        flat = self._STRAY_GLYPH_RE.sub(" ", flat)
        flat = re.sub(r"\s+", " ", flat).strip()
        parsed = {"category": None, "name": None, "stars": None, "flame_lines": [],
                  "potential_grade": None, "potential_lines": []}
        if not flat:
            return parsed

        name_match = re.match(r"^(.*?)(?:\bUntradable\b|\bDuration\b|\bCombat Power\b)", flat, re.IGNORECASE)
        parsed["name"] = (name_match.group(1).strip() if name_match else flat).strip() or None

        # Only accept a slot word from a known whitelist — OCR often drops the real slot word
        # entirely, and blindly grabbing "the next word" then latches onto unrelated text
        # (e.g. "Required" from "Required Job") instead of failing safely.
        for word_m in re.finditer(r"\b([A-Za-z]+)\b", flat[:flat.upper().find("REQUIRED") if "REQUIRED" in flat.upper() else 200]):
            if word_m.group(1).upper() in self._KNOWN_EQUIP_SLOTS:
                parsed["category"] = word_m.group(1).upper()

        # Flame only applies to primary stats (STR/DEX/INT/LUK/All Stats) for what's tracked here —
        # Max HP/MP, Attack Power, Magic ATT, and Defense are excluded even though they also have
        # a parenthetical breakdown, since they aren't the "flame" values wanted.
        for stat_m in self._STAT_LINE_RE.finditer(flat):
            stat_name = re.sub(r"\s+", " ", stat_m.group(1)).strip().upper()
            if stat_name not in self._FLAME_STAT_NAMES:
                continue
            nums = re.findall(r"[+\-]?\d[\d.,]*%?", stat_m.group(2))
            if nums:
                parsed["flame_lines"].append((stat_name, nums[-1]))

        pot_match = re.search(
            r"Potential\s*:?\s*(Legendary|Unique|Epic|Rare|Exceptional)?\s*:?\s*(.*)$",
            flat, re.IGNORECASE,
        )
        if pot_match:
            parsed["potential_grade"] = pot_match.group(1)
            rest = pot_match.group(2).strip()
            # Strip flavor notes like "(Fully Enhanced)" — not an actual potential stat line.
            rest = re.sub(r"\([^)]*Enhance[^)]*\)", "", rest, flags=re.IGNORECASE).strip()
            # Each real potential line is "<effect text><trailing +N%/-N sec/N>" — split by
            # taking the shortest chunk ending in a number each time, since OCR gives one flat
            # string with no reliable line breaks between the 2-3 bullet lines.
            parsed["potential_lines"] = re.findall(
                r"[A-Za-z][A-Za-z\s:]*?[+\-]?\d+(?:\.\d+)?\s*%?(?:\s*sec)?", rest
            )

        # STARS (Star Force level) isn't in the tooltip text at all — it's a grid of star icons
        # (gold=filled / dark outline=empty) at the top of the tooltip. Counted separately via
        # image analysis in _count_star_icons, not from OCR text — set by the caller.
        return parsed

    def _clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())
                item.layout().deleteLater()

    def _render_scan_result(self, parsed: dict, raw_text: str):
        layout = self._scanner_result_layout
        self._clear_layout(layout)

        header_row = QHBoxLayout()
        if parsed.get("category"):
            cat_lbl = QLabel(parsed["category"].upper())
            cat_lbl.setStyleSheet("color: #7c8cff; font-size: 12px; font-weight: bold;")
            header_row.addWidget(cat_lbl)
        name_lbl = QLabel(parsed.get("name") or "(name not detected)")
        name_lbl.setStyleSheet("color: #f0f0f0; font-size: 15px; font-weight: bold;")
        name_lbl.setWordWrap(True)
        header_row.addWidget(name_lbl)
        badge_lbl = QLabel("stats read")
        badge_lbl.setStyleSheet(
            "background-color: #1e3a2a; color: #4ade80; font-size: 10px; font-weight: bold; "
            "border-radius: 8px; padding: 2px 10px;"
        )
        header_row.addWidget(badge_lbl)
        header_row.addStretch()
        layout.addLayout(header_row)

        def add_row(label_text, value_text, value_color):
            row = QHBoxLayout()
            lbl = QLabel(label_text)
            lbl.setFixedWidth(70)
            lbl.setStyleSheet("color: #777777; font-size: 11px; font-weight: bold;")
            row.addWidget(lbl)
            val = QLabel(value_text)
            val.setStyleSheet(f"color: {value_color}; font-size: 13px;")
            val.setWordWrap(True)
            row.addWidget(val, stretch=1)
            layout.addLayout(row)

        if parsed.get("stars") is not None:
            add_row("STARS", f"★ {parsed['stars']}", "#f1c40f")
        else:
            add_row("STARS", "not detected", "#555555")

        flame_lines = parsed.get("flame_lines") or []
        if flame_lines:
            flame_text = "  ".join(f"{name} {val}" for name, val in flame_lines)
            add_row("FLAME", flame_text, "#4ade80")
        else:
            add_row("FLAME", "not detected", "#555555")

        potential_lines = parsed.get("potential_lines") or []
        if potential_lines:
            grade = parsed.get("potential_grade")
            first_label = f"POTENTIAL ({grade})" if grade else "POTENTIAL"
            add_row(first_label, potential_lines[0].strip(), "#c9a8f0")
            for extra_line in potential_lines[1:]:
                add_row("", extra_line.strip(), "#c9a8f0")
        else:
            add_row("POTENTIAL", "not detected", "#555555")

        self._scanner_raw_text.setPlainText(raw_text)

    def update_item_results_page(self):
        for layout in (self._all_item_results_todo_layout, self._all_item_results_done_layout):
            while layout.count():
                item = layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()

        any_undone = any_done = False
        for char in self.characters:
            cid = char["id"]
            entries = self.char_item_results.get(cid, [])
            if not entries:
                continue
            total_upg = sum(len(e.get("upgrades", [])) for e in entries)
            done_upg = sum(1 for e in entries for u in e.get("upgrades", []) if u.get("done"))

            undone_frames, done_frames = [], []
            sorted_entries = self._sort_indexed(list(enumerate(entries)), self.item_results_sort_mode, "item")
            for idx, entry in sorted_entries:
                upgrades = entry.get("upgrades", [])
                undone_rows = [(i, u) for i, u in enumerate(upgrades) if not u.get("done")]
                done_rows = [(i, u) for i, u in enumerate(upgrades) if u.get("done")]
                common_kwargs = self._item_group_kwargs(cid, idx)
                if undone_rows:
                    undone_frames.append(self._make_item_group_frame(entry, undone_rows, **common_kwargs))
                if done_rows:
                    done_frames.append(self._make_item_group_frame(entry, done_rows, **common_kwargs))

            for layout, group_frames in (
                (self._all_item_results_todo_layout, undone_frames),
                (self._all_item_results_done_layout, done_frames),
            ):
                if not group_frames:
                    continue
                if layout is self._all_item_results_todo_layout:
                    any_undone = True
                else:
                    any_done = True
                frame = QFrame()
                frame.setStyleSheet("background-color: #161616; border: 1px solid #2a2a2a; border-radius: 6px;")
                fl = QVBoxLayout(frame)
                fl.setContentsMargins(16, 12, 16, 14)
                fl.setSpacing(10)
                hdr_btn = QPushButton(f"➔ {char['name']}  —  {done_upg}/{total_upg} completed")
                hdr_btn.setStyleSheet(
                    "QPushButton { color: #5599cc; font-size: 14px; font-weight: bold;"
                    " background: transparent; border: none; text-align: left; padding: 0; }"
                    "QPushButton:hover { text-decoration: underline; }")
                hdr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                hdr_btn.clicked.connect(lambda _, c=cid: self._goto_char_from_tasks(c))
                fl.addWidget(hdr_btn)
                sep = QFrame()
                sep.setFrameShape(QFrame.Shape.HLine)
                sep.setStyleSheet("background-color: #2a2a2a; border: none;")
                sep.setFixedHeight(1)
                fl.addWidget(sep)
                for group_frame in group_frames:
                    fl.addWidget(group_frame)
                layout.addWidget(frame)

        if not any_undone:
            e = QLabel("No uncompleted item results")
            e.setStyleSheet("color: #444444; font-size: 14px; background: transparent;")
            self._all_item_results_todo_layout.addWidget(e)
        if not any_done:
            e = QLabel("No completed item results yet")
            e.setStyleSheet("color: #444444; font-size: 14px; background: transparent;")
            self._all_item_results_done_layout.addWidget(e)

    def delete_character(self, char_id, char_name):
        reply = QMessageBox.question(
            self, "Delete Character",
            f"Are you sure you want to permanently delete \"{char_name}\" and all their data?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.characters = [c for c in self.characters if c["id"] != char_id]
        for d in (self.saved_boss_clears, self.saved_item_drops):
            for k in [k for k in d if k[0] == char_id]:
                del d[k]
        self.char_tasks.pop(char_id, None)
        self.char_item_results.pop(char_id, None)
        self.char_pitched_tracker.pop(char_id, None)
        self.char_drop_rate_history.pop(char_id, None)
        if char_id in self.pitched_tracked_chars:
            self.pitched_tracked_chars.remove(char_id)
        self.char_completed_weeks = {k for k in self.char_completed_weeks if not k.startswith(f"{char_id}|")}
        self.seren_completed_weeks = {k for k in self.seren_completed_weeks if not k.startswith(f"{char_id}|")}
        for tasks in list(self.char_tasks.values()) + [self.global_tasks]:
            for task in tasks:
                link = task.get("linked")
                if link and link.get("char_id") == char_id:
                    task["linked"] = None
        self.save_data()
        self.update_overview_calendar()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = BossTrackerApp()
    window.show()
    sys.exit(app.exec())