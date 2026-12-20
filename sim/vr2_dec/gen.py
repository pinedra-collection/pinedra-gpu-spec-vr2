#!/usr/bin/env python3
"""Vectors for tex_decode's VR2 formats from the model (model/pinedra/vr2/texture.py px16, yuv, argb and the palette's
indexing in fetch_native): the palette (1,024 ARGB8888 words), then per line fmt, word, byte offset, sub, palette base,
the expected {a, b, g, r}. gen.py COUNT SEED"""
import os
import random
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "model"))
from pinedra.vr2.texture import px16, yuv, argb      # noqa: E402

count, seed = int(sys.argv[1]), int(sys.argv[2])
rnd = random.Random(seed)
pal = [rnd.getrandbits(32) for _ in range(1024)]
out = open("vectors.txt", "w")
out.write(" ".join("%08x" % p for p in pal) + "\n")
for _ in range(count):
    fmt = rnd.randrange(7)
    w = rnd.getrandbits(32)
    bo = rnd.choice((0, 2)) if fmt in (0, 1, 2, 4) else 0 if fmt == 3 else rnd.randrange(4)
    sub = rnd.randrange(2) if fmt in (3, 5) else 0
    pb = rnd.randrange(1024) if fmt in (5, 6) else 0
    if fmt in (0, 1, 2, 4):
        r, g, b, a = px16((w >> (8 * bo)) & 0xFFFF, fmt)
    elif fmt == 3:
        p0, p1 = w & 0xFFFF, w >> 16
        r, g, b, a = yuv(p1 >> 8 if sub else p0 >> 8, p0 & 255, p1 & 255)
    else:
        byte = (w >> (8 * bo)) & 255
        ix = ((byte >> 4) if sub else byte & 15) if fmt == 5 else byte
        r, g, b, a = argb(pal[(pb + ix) & 1023])
    out.write("%d %08x %d %d %d %08x\n" % (fmt, w, bo, sub, pb, (a << 24) | (b << 16) | (g << 8) | r))
print("%d vectors" % count)
