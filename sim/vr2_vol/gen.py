#!/usr/bin/env python3
"""Tiles of modifier volumes for tb_vr2_vol_walk, and the in-volume bits they must leave, by the model's rule
(model/pinedra/vr2/render.py: _modifier_volumes, _parity), the triangles set up by the model (setup_triangle), their
pixels its spans (spans_of) and 1/w its W plane (eval_w), against stored depths as R5's 24-bit codes.

gen.py SEED TILES PREFIX: PREFIX.in (the frame's volumes' modes, then per tile its depths and its volume triangles'
records as record_prep gives them with the tile's first column as the first quad's), PREFIX.exp (per tile the 1,024 in-volume bits)."""
import os
import random
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "model"))
from pinedra import f32 as F
from pinedra.setup import setup_triangle
from pinedra.interp import eval_w
from pinedra.state import RESET_VALUES, NUM_REGS, StateSnapshot, FramebufferConfig
from pinedra.vr2.render import spans_of

W, H = 640, 480
SNAP = StateSnapshot([RESET_VALUES.get(i, 0) for i in range(NUM_REGS)], (None, None), FramebufferConfig(0, W, H, W * 4))


def code(v):
    """R5: a positive 1/w as binary32 bits 30-7 (rounded down)"""
    return (struct.unpack("<I", struct.pack("<f", v))[0] >> 7) & 0xFFFFFF


def hits(wm, ew, z):
    """wm x 2^(ew - 26) > the value of code z, exactly"""
    e8, f = z >> 16, z & 0xFFFF
    if e8 == 0:
        return wm > 0
    b = 400
    return (wm << (ew + 117 + b)) > ((65536 + f) << (e8 + b))


def tri(rnd, tx0, ty0, cluster=None):
    kind = rnd.random()
    if cluster is not None:                           # tiny, in one block
        cx, cy = cluster
        pts = [(cx + rnd.uniform(0, 7), cy + rnd.uniform(0, 2)) for _ in range(3)]
    elif kind < 0.15:                                   # large: across the screen
        pts = [(rnd.uniform(-600, 1300), rnd.uniform(-500, 1000)) for _ in range(3)]
    elif kind < 0.3:                                  # a sliver
        a = (rnd.uniform(tx0 - 200, tx0 + 230), rnd.uniform(ty0 - 200, ty0 + 230))
        b = (a[0] + rnd.uniform(-400, 400), a[1] + rnd.uniform(-60, 60))
        c = (b[0] + rnd.uniform(-3, 3), b[1] + rnd.uniform(-3, 3))
        pts = [a, b, c]
    elif kind < 0.4:                                  # axis-aligned edges
        x0, y0 = rnd.uniform(tx0 - 20, tx0 + 40), rnd.uniform(ty0 - 20, ty0 + 40)
        x1, y1 = x0 + rnd.uniform(-40, 40), y0 + rnd.uniform(-40, 40)
        pts = [(x0, y0), (x1, y0), (x0, y1)]
    else:
        pts = [(rnd.uniform(tx0 - 40, tx0 + 72), rnd.uniform(ty0 - 40, ty0 + 72)) for _ in range(3)]
    if rnd.random() < 0.3:                            # pixel corners and centers: ties on the edges
        pts = [(round(x * 2) / 2, round(y * 2) / 2) for x, y in pts]
    base = 2.0 ** rnd.uniform(-8, 4)
    rhw = [F.f32(base * rnd.uniform(0.3, 3.0)) for _ in range(3)]
    return [{"x": round(x * 256), "y": round(y * 256), "z": 0, "rhw": r, "fog": 0, "r": 0, "g": 0, "b": 0, "a": 0,
             "s": (0.0, 0.0), "t": (0.0, 0.0)} for (x, y), r in zip(pts, rhw)], base


def s48(v, bits=48):
    assert -(1 << (bits - 1)) <= v < (1 << (bits - 1)), v
    return v & ((1 << bits) - 1)


def main():
    seed, ntiles, prefix = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    simple = len(sys.argv) > 4 and sys.argv[4] == "simple"     # depths 0, one inside volume of one triangle a tile
    rnd = random.Random(seed)
    modes = {}
    nvol = 0
    fin = open(prefix + ".in", "w")
    fexp = open(prefix + ".exp", "w")
    nrec = 0
    tiles = []
    for t in range(ntiles):
        tx0, ty0 = 32 * rnd.randrange(W // 32), 32 * rnd.randrange(H // 32)
        vols = []
        cluster = None
        if not simple and rnd.random() < 0.25:
            cluster = (tx0 + 8 * rnd.randrange(4), ty0 + 2 * rnd.randrange(16))
        # a row's last block hit right after a record whose last block row spans the tile (the walk's forwarding)
        fwd = not simple and cluster is None and rnd.random() < 0.25
        for v in range(1 if simple else rnd.choice((1, 2, 3, 5, 9, 12))):
            mode = 1 if simple else rnd.choice((1, 1, 2, 0))
            modes[nvol] = mode
            n = 1 if simple else (rnd.randrange(4, 12) if cluster else rnd.randrange(1, 7))
            if fwd:
                ts = []
                for _ in range(n):
                    yb = ty0 + 2 * rnd.randrange(16)
                    wide = [(tx0 - 6, yb + 0.2), (tx0 + 40, yb + 0.6), (tx0 + 40, yb + 1.9)]
                    tiny = [(tx0 + 28.1, yb + 0.1), (tx0 + 31.9, yb + 0.3), (tx0 + 30, yb + 1.9)]
                    for pts in (wide, tiny):
                        base = 2.0 ** rnd.uniform(-8, 4)
                        mv = [{"x": round(x * 256), "y": round(y * 256), "z": 0, "rhw": F.f32(base * rnd.uniform(0.5, 2.0)),
                               "fog": 0, "r": 0, "g": 0, "b": 0, "a": 0, "s": (0.0, 0.0), "t": (0.0, 0.0)} for x, y in pts]
                        ts.append((mv, base, rnd.random() < 0.1))
                vols.append((nvol, mode, ts))
            else:
                vols.append((nvol, mode, [tri(rnd, tx0, ty0, cluster) + (not simple and rnd.random() < 0.1,) for _ in range(n)]))
            nvol += 1
        tiles.append((tx0, ty0, vols))
    for v in range(nvol):
        fin.write("M %x %x\n" % (v, modes[v]))
    for t, (tx0, ty0, vols) in enumerate(tiles):
        b = t & 1
        # the stored depths: around the triangles' 1/w, and some extremes
        bases = [base for _, _, ts in vols for _, base, _ in ts]
        depth = []
        for _ in range(1024):
            r = rnd.random()
            if r < 0.03 or simple:
                depth.append(0)
            elif r < 0.06:
                depth.append(rnd.choice((rnd.randrange(1, 12), rnd.randrange(240, 255))) << 16 | rnd.getrandbits(16))
            else:
                depth.append(code(rnd.choice(bases) * rnd.uniform(0.2, 4.0)))
        if not simple and rnd.random() < 0.5:
            for vol, mode, ts in vols:
                for mv, _, setf in ts:
                    rec = setup_triangle(mv, SNAP, W, H, 0, (False, False))
                    if rec is None:
                        continue
                    for py, lo, hi in spans_of(rec):
                        if not ty0 <= py < ty0 + 32:
                            continue
                        dy = ((py << 8) + 128 - rec.ry) >> 4
                        for px in range(max(lo, tx0), min(hi, tx0 + 31) + 1):
                            if rnd.random() < 0.3:
                                dx = ((px << 8) + 128 - rec.rx) >> 4
                                wm = eval_w(rec, dx, dy)
                                if wm == 0:
                                    continue
                                c = code(F.f32(wm * 2.0 ** (rec.ew - 26))) if wm < (1 << 24) else \
                                    (((wm.bit_length() - 1 + rec.ew - 26 + 127) << 16) | ((wm << (27 - wm.bit_length())) >> 10 & 0xFFFF))
                                depth[(py - ty0) * 32 + px - tx0] = max(1, c + rnd.choice((-1, 0, 0, 0, 1))) & 0xFFFFFF
        fin.write("T %x %x %x\n" % (b, tx0, ty0))
        fin.write("D " + " ".join("%06x" % d for d in depth) + "\n")
        inv = [0] * 1024
        for vol, mode, ts in vols:
            par = [0] * 1024
            for mv, _, setf in ts:
                rec = setup_triangle(mv, SNAP, W, H, 0, (False, False))
                if rec is None:
                    continue
                bx0, by0, bx1, by1 = rec.bbox
                x0, y0, x1, y1 = max(bx0, tx0), max(by0, ty0), min(bx1, tx0 + 32), min(by1, ty0 + 32)
                if x0 >= x1 or y0 >= y1:
                    continue
                qx0, qy0 = x0 & ~1, y0 & ~1
                eo = [rec.er[e] + rec.dedx[e] * ((tx0 << 8) - rec.rx) + rec.dedy[e] * ((qy0 << 8) - rec.ry) for e in range(3)]
                dxq, dyq = (tx0 - bx0) * 16, (qy0 - by0) * 16
                pw = rec.w.c0 + rec.w.c1 * (dxq + 8) + rec.w.c2 * (dyq + 8)
                for e in range(3):
                    assert -(1 << 23) <= rec.dedx[e] < (1 << 23) and -(1 << 23) <= rec.dedy[e] < (1 << 23)
                fin.write("R %x %x %x %x %x %x %s %s %s %x %x %x %x %x %x %x\n" % (
                    b, qy0 - ty0, x0 - tx0, y0 - ty0, x1 - tx0, y1 - ty0,
                    " ".join("%x" % s48(v) for v in eo), " ".join("%x" % (v & 0xFFFFFF) for v in rec.dedx),
                    " ".join("%x" % (v & 0xFFFFFF) for v in rec.dedy),
                    rec.top_left[0] | rec.top_left[1] << 1 | rec.top_left[2] << 2,
                    pw & ((1 << 36) - 1), s48(rec.w.c1), s48(rec.w.c2), rec.ew & 0xFF, vol, int(setf)))
                nrec += 1
                for py, lo, hi in spans_of(rec):
                    if not ty0 <= py < ty0 + 32:
                        continue
                    dy = ((py << 8) + 128 - rec.ry) >> 4
                    for px in range(max(lo, tx0), min(hi, tx0 + 31) + 1):
                        dx = ((px << 8) + 128 - rec.rx) >> 4
                        k = (py - ty0) * 32 + px - tx0
                        if hits(eval_w(rec, dx, dy), rec.ew, depth[k]):
                            par[k] = 1 if setf else par[k] ^ 1
            for k in range(1024):
                inv[k] = (inv[k] | par[k]) if mode == 1 else (inv[k] & (par[k] ^ 1)) if mode == 2 else inv[k]
        fin.write("E\n")
        fexp.write("".join("%d" % v for v in inv) + "\n")
    print("%s: %d tiles, %d volumes, %d records" % (prefix, ntiles, nvol, nrec))


if __name__ == "__main__":
    main()
