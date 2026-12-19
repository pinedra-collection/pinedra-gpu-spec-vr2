#!/usr/bin/env python3
"""Vectors for vr2_tex_tap from the model (model/pinedra/vr2/texture.py: _sample_level's indices and weights, wrap,
twiddled, fetch_native's addressing; SPEC_VR2 §5): per line the descriptor, the level-0 S32.16 coordinates, the level,
and the four taps' expected line, offset (rows: the row's parity in bit 0), sub-texel bit, and the weights.

gen.py COUNT SEED"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "model"))
from pinedra.texture import wrap                       # noqa: E402
from pinedra.vr2.texture import twiddled               # noqa: E402

count, seed = int(sys.argv[1]), int(sys.argv[2])
rnd = random.Random(seed)
out = open("vectors.txt", "w")
for _ in range(count):
    cls = rnd.choice((0, 0, 1, 2, 3, 4))
    if cls < 3:
        lw, lh = rnd.randrange(3, 11), rnd.randrange(3, 11)
        if rnd.random() < 0.5:
            lh = lw
        row = 0
    else:
        lw, lh = rnd.randrange(3, 11), rnd.randrange(3, 11)
        row = (1 << lw) if rnd.random() < 0.5 else 32 * rnd.randrange(1, 32)
        row = max(row, 1 << lw) if row % 32 else row
    level = rnd.randrange(0, (min(lw, lh) + 1) if (cls < 3 and lw == lh) else 1)
    linear = rnd.random() < 0.7
    ws, wt = rnd.randrange(3), rnd.randrange(3)
    base = rnd.choice((0x3000_0000, 0x3123_4560, 0x8000_0000 | (rnd.randrange(32) << 26))) + 8 * rnd.randrange(1 << 18)
    if cls == 1 and level > 0:
        base += 4 * rnd.randrange(2)
    W, H = 1 << max(0, lw - level), 1 << max(0, lh - level)
    rng = 4 << 16
    u = rnd.randrange(-rng, (1 << lw << 16) + rng)
    v = rnd.randrange(-rng, (1 << lh << 16) + rng)
    ul, vl = u >> level, v >> level
    if linear:
        ub, vb = ul - (1 << 15), vl - (1 << 15)
        i0, j0, fu, fv = ub >> 16, vb >> 16, (ub >> 8) & 255, (vb >> 8) & 255
    else:
        i0, j0, fu, fv = ul >> 16, vl >> 16, 0, 0
    taps = []
    for i, j in ((i0, j0), (i0 + 1, j0), (i0, j0 + 1), (i0 + 1, j0 + 1)):
        iw, jw = wrap(i, W, ws), wrap(j, H, wt)
        sub, jp = 0, 0
        if cls < 3:
            t = twiddled(iw, jw, W, H)
            b = 2 * t if cls == 0 else t if cls == 1 else t >> 1
            sub = t & 1 if cls == 2 else 0
        elif cls == 3:
            b, jp = 2 * (jw * row + iw), jw & 1
        else:
            b, jp, sub = 2 * (jw * row + (iw & ~1)), jw & 1, iw & 1
        a = (base + b) & 0xFFFFFFFF
        taps.append((a >> 6, (a & 63) | jp, sub))
    out.write("%d %d %d %d %d %d %d %d %08x %x %x" % (cls, lw, lh, row, level, int(linear), ws, wt, base,
                                                     u & ((1 << 48) - 1), v & ((1 << 48) - 1)))
    for ln, off, sub in taps:
        out.write(" %07x %02x %d" % (ln, off, sub))
    out.write(" %02x %02x\n" % (fu, fv))
print("%d vectors" % count)
