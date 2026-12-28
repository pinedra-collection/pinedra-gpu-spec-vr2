#!/usr/bin/env python3
"""A captured frame's modifier volumes for tb_vr2_vol_walk: the model draws the frame (tools/vr2's tadump), its volume
triangles' records and the depth buffer at the volumes' time are taken, every tile with volume triangles written as
gen.py writes its tiles (tiles in raster order, the buffers in turn), the in-volume bits by the model's rule with the
depths as R5's codes.

gen_frame.py DUMP PREFIX"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools", "vr2"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "model"))
sys.argv, args = sys.argv[:1], sys.argv[1:]
import gen as G
import tadump
from pinedra.vr2 import render as RD
from pinedra.interp import eval_w

cap = {"on": False, "vol": 0, "set": False, "recs": [], "depth": None, "modes": {}}
orig_setup = RD.setup_triangle
def cap_setup(*a, **k):
    rec = orig_setup(*a, **k)
    if cap["on"] and rec is not None:
        cap["recs"].append((cap["vol"], cap["set"], rec))
    return rec
RD.setup_triangle = cap_setup
orig_mv = RD._modifier_volumes
def cap_mv(r, params):
    cap["depth"] = list(r.depth)
    cap["on"] = True
    vol = 0
    for pcw, isp, tris in params:
        mode, last = isp >> 29, (pcw >> 6) & 1
        cap["vol"], cap["set"] = vol, (not last and mode > 0)
        for tri in tris:
            for _ in RD._volume_pixels(r, tri, (isp >> 27) & 3):
                pass
        if mode in (1, 2):
            cap["modes"][vol] = mode
            vol += 1
    cap["on"] = False
    return orig_mv(r, params)
RD._modifier_volumes = cap_mv


def main():
    dump, prefix = args
    render, ta, regs, vram, flag, vram32 = tadump.load(dump)
    rows, r = RD.draw_ta_frame(ta, regs, vram, vram32, RD.Options())
    W, H = r.W, r.H
    depth = [G.code(z) if z > 0 else 0 for z in cap["depth"]]
    tiles = {}
    for vol, setf, rec in cap["recs"]:
        bx0, by0, bx1, by1 = rec.bbox
        for ty in range(by0 // 32, (by1 - 1) // 32 + 1):
            for tx in range(bx0 // 32, (bx1 - 1) // 32 + 1):
                tiles.setdefault((ty, tx), []).append((vol, setf, rec))
    fin = open(prefix + ".in", "w")
    fexp = open(prefix + ".exp", "w")
    nvol = max([v for v, _, _ in cap["recs"]] + list(cap["modes"]) + [-1]) + 1
    for v in range(nvol):
        fin.write("M %x %x\n" % (v, cap["modes"].get(v, 0)))
    nrec = 0
    for t, (ty, tx) in enumerate(sorted(tiles)):
        tx0, ty0 = 32 * tx, 32 * ty
        b = t & 1
        fin.write("T %x %x %x\n" % (b, tx0, ty0))
        td = [depth[(ty0 + y) * W + tx0 + x] if ty0 + y < H and tx0 + x < W else 0 for y in range(32) for x in range(32)]
        fin.write("D " + " ".join("%06x" % d for d in td) + "\n")
        inv = [0] * 1024
        par = [0] * 1024
        cur = None
        recs = tiles[(ty, tx)]
        for idx, (vol, setf, rec) in enumerate(recs):
            bx0, by0, bx1, by1 = rec.bbox
            x0, y0, x1, y1 = max(bx0, tx0), max(by0, ty0), min(bx1, tx0 + 32), min(by1, ty0 + 32)
            qx0, qy0 = x0 & ~1, y0 & ~1
            eo = [rec.er[e] + rec.dedx[e] * ((tx0 << 8) - rec.rx) + rec.dedy[e] * ((qy0 << 8) - rec.ry) for e in range(3)]
            dxq, dyq = (tx0 - bx0) * 16, (qy0 - by0) * 16
            pw = rec.w.c0 + rec.w.c1 * (dxq + 8) + rec.w.c2 * (dyq + 8)
            fin.write("R %x %x %x %x %x %x %s %s %s %x %x %x %x %x %x %x\n" % (
                b, qy0 - ty0, x0 - tx0, y0 - ty0, x1 - tx0, y1 - ty0,
                " ".join("%x" % G.s48(v) for v in eo), " ".join("%x" % (v & 0xFFFFFF) for v in rec.dedx),
                " ".join("%x" % (v & 0xFFFFFF) for v in rec.dedy),
                rec.top_left[0] | rec.top_left[1] << 1 | rec.top_left[2] << 2,
                pw & ((1 << 36) - 1), G.s48(rec.w.c1), G.s48(rec.w.c2), rec.ew & 0xFF, vol, int(setf)))
            nrec += 1
            for py, lo, hi in RD.spans_of(rec):
                if not ty0 <= py < ty0 + 32:
                    continue
                dy = ((py << 8) + 128 - rec.ry) >> 4
                for px in range(max(lo, tx0), min(hi, tx0 + 31) + 1):
                    dx = ((px << 8) + 128 - rec.rx) >> 4
                    k = (py - ty0) * 32 + px - tx0
                    if G.hits(eval_w(rec, dx, dy), rec.ew, td[k]):
                        par[k] = 1 if setf else par[k] ^ 1
            # the volume ends with its tile's last record of it
            if idx + 1 == len(recs) or recs[idx + 1][0] != vol:
                mode = cap["modes"].get(vol, 0)
                for k in range(1024):
                    if mode == 1:
                        inv[k] |= par[k]
                    elif mode == 2:
                        inv[k] &= par[k] ^ 1
                par = [0] * 1024
        fin.write("E\n")
        fexp.write("".join("%d" % v for v in inv) + "\n")
    print("%s: %d tiles with volumes, %d volumes, %d records" % (prefix, len(tiles), nvol, nrec))


if __name__ == "__main__":
    main()
