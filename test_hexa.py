"""HEXA Matrix and skill ring levels: every digit in every place, drawn the way the game draws them."""
import numpy as np
import main

D = main._HEXA_DIGITS
for k, g in D.items():  # a stray pixel may leave a digit unread, but never turns it into another one
    for i in range(g.size):
        bad = g.copy()
        bad.flat[i] ^= True
        assert main._hexa_digit(bad) in (k, None), (k, i)

for text in (x + y for x in D for y in D):
    img = np.full((80, 80, 3), 40, np.uint8)
    x = 33
    for ch in text:
        g = D[ch]
        img[38:43, x:x + g.shape[1]][g] = 211
        x += g.shape[1] + 2
    assert main._hexa_pill_level(img, (0, 0), (40, 40)) == int(text), text
for k, g in main._RING_DIGITS.items():  # a ring picture: every pixel doubled, gold on a dark outline
    img = np.full((74, 74, 3), 51, np.uint8)
    img[51:67, 26:38][g.repeat(2, 0).repeat(2, 1)] = (255, 221, 85)
    assert main._ring_level(img) == k, k
    assert all(k == j or (g != o).sum() > 2 for j, o in main._RING_DIGITS.items()), k
assert main._ring_level(np.full((74, 74, 3), 51, np.uint8)) == main._ring_level(np.full((74, 74, 3), 200, np.uint8)) == ""
print("ok")
