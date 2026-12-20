#!/usr/bin/env python3
"""The differing pixels of a VR2 core run (tb_core_ring +allerr, its output on stdin): how many, where (bounding box,
per 32 x 32 tile), and by how much per channel.   diffmap.py < run.txt"""
import sys
from collections import Counter

FB, W = 0x2200_0000, 640
px, tiles, mag = [], Counter(), Counter()
for line in sys.stdin:
    if not line.startswith("ERROR: word"):
        continue
    f = line.split()
    a, got, exp = int(f[2].rstrip(":"), 16), int(f[4], 16), int(f[6], 16)
    for h in range(2):
        g, e = (got >> (32 * h)) & 0xFFFFFFFF, (exp >> (32 * h)) & 0xFFFFFFFF
        if g != e:
            off = (a * 8 + 4 * h) - FB
            y, x = off // (4 * W), (off % (4 * W)) // 4
            px.append((x, y, g, e))
            tiles[(x // 32, y // 32)] += 1
            mag[max(abs(((g >> s) & 255) - ((e >> s) & 255)) for s in (0, 8, 16, 24))] += 1
print("%d pixels differ" % len(px))
if px:
    print("box x %d-%d y %d-%d" % (min(p[0] for p in px), max(p[0] for p in px), min(p[1] for p in px),
                                   max(p[1] for p in px)))
    print("tiles:", ", ".join("(%d,%d) %d" % (t[0], t[1], n) for t, n in tiles.most_common(12)))
    print("largest channel difference:", ", ".join("%d: %d" % (d, n) for d, n in sorted(mag.items())[-8:]))
    for x, y, g, e in px[:12]:
        print("  (%d, %d) got %08x model %08x" % (x, y, g, e))
