"""Meso optimizer: 180 crystals a week, 14 per character, Black Mages on top of the 14 but inside the 180."""
import itertools
import os
import random
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main

B = main._best_crystals


def total(x):
    return sum(v for got in x[0].values() for v, _b in got)


one = B({1: [(i, f"b{i}") for i in range(1, 18)]})
assert [v for v, _b in one[0][1]] == list(range(17, 3, -1)) and [v for v, _b in one[1][1]] == [3, 2, 1] and one[2] == {1: []}
full = {c: [(100 * c + i, f"b{i}") for i in range(14)] for c in range(13)}  # 182 crystals
x = B(full)
assert sum(map(len, x[0].values())) == 180 and x[2][0] == [(1, "b1"), (0, "b0")]
x = B(full, [(4_500, 3)] * 5)
assert sum(map(len, x[0].values())) == 175 and sum(map(len, x[2].values())) == 7 and len(x[0][3]) == 14  # the Black Mage is a 15th crystal
assert B({}, []) == ({}, {}, {})

# against trying out everything, on small limits
main.CRYSTALS_PER_WEEK, main.CRYSTALS_PER_CHAR = 5, 2
random.seed(1)
for _ in range(150):
    week = {c: [(random.randint(1, 9), f"{c}{i}") for i in range(random.randint(0, 4))] for c in range(3)}
    mages = [(9, 0)] * random.randint(0, 3)
    every = [(v, c) for c, x in week.items() for v, _b in x]
    best = max(sum(v for v, _c in pick) for n in range(len(every) + 1) for pick in itertools.combinations(every, n)
               if n + len(mages) <= 5 and all(sum(c == k for _v, c in pick) <= 2 for k in week))
    assert total(B(week, mages)) == best, (week, mages)
print("optimizer ok")
