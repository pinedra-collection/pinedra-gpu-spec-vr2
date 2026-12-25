#!/usr/bin/env python3
"""Frames of a Dreamcast game saved as the PowerVR2 receives them (tools/vr2/tadump.py: the TA's command words, the
registers, the texture memory) drawn by the model of Pinedra GPU SPEC VR2 through its command-word front end
(model/pinedra/vr2/ta.py), each picture set against the port's own screenshot of the same frame (its OpenGL renderer:
no mip levels, no fog, translucent polygons sorted whole). 2026-12-01, Crazy Taxi's native port.

    ta_frames.py OUT DUMPDIR SHOTDIR [-j N] [-c CONFIG,...] [-r RENDER,...]

DUMPDIR holds tadump_N.bin, SHOTDIR sNNNNNN.ppm (the port's --screenshot-every, at twice the size: scaled down to
640 x 480 by area) or tadump_N.ppm (Flycast's picture of the same render, 640 x 480, from its patch). Configurations (render.py's Options): spec (doc/SPEC_VR2.md), exact (the PowerVR2's rules, with
the clock estimates), order (translucency as sent), tri (one key a triangle), smooth (the spec with the
Gouraud bit ignored, as the port draws). The clock table's "volumes": the modifier volumes' depth-only walks (the parity
pass and the covering pass at each volume's end), a quad a clock, and a record fetch of 20 clocks a triangle."""
import os, sys, time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "model"))

EXACT = dict(persp_color=True, fog="pixel", sort="pixel")
CONFIGS = {"spec": dict(), "exact": dict(EXACT, clocks=True), "order": dict(EXACT, sort="order"),
           "tri": dict(EXACT, sort="triangle"), "smooth": dict(smooth=True)}


def job(args):
    path, cfg, out = args
    import tadump
    from pinedra.memory import Memory
    from pinedra.vr2 import ta as TA
    from pinedra.vr2.render import Renderer, Options
    from PIL import Image
    t0 = time.time()
    from pinedra.vr2.render import draw_ta_frame
    render, ta, regs, vram, flag, vram32 = tadump.load(path)
    rows, r = draw_ta_frame(ta, regs, vram, vram32, Options(**CONFIGS[cfg]))   # through VR2_TA_FRAME (SPEC_VR2 §2)
    f = r.f
    im = Image.new("RGB", (640, 480))
    im.putdata([((p >> 16) & 255, (p >> 8) & 255, p & 255) for row in rows for p in row])
    im.save(os.path.join(out, "ct_%d_%s.png" % (render, cfg)))
    st = dict(r.stats)
    st["ta"] = f.stats
    st["lists"] = [len(l) for l in f.lists]
    if r.o.clocks:
        st["clocks"] = r.clock_estimates()
    return render, cfg, time.time() - t0, st


def compare(a, b):
    n = 640 * 480
    same = w8 = w32 = 0
    for x, y in zip(a.getdata(), b.getdata()):
        m = max(abs(x[0] - y[0]), abs(x[1] - y[1]), abs(x[2] - y[2]))
        same += m <= 2
        w8 += m <= 8
        w32 += m <= 32
    return 100.0 * same / n, 100.0 * w8 / n, 100.0 * w32 / n, 100.0 * (n - w32) / n


def main():
    args = sys.argv[1:]
    jobs_n, cfgs, renders = 12, ["spec", "exact", "order"], None
    for flag in ("-j", "-c", "-r"):
        if flag in args:
            i = args.index(flag)
            v = args[i + 1]
            del args[i:i + 2]
            if flag == "-j":
                jobs_n = int(v)
            elif flag == "-c":
                cfgs = v.split(",")
            else:
                renders = [int(x) for x in v.split(",")]
    if len(args) != 3:
        sys.exit(__doc__)
    out, dumps, shots = args
    os.makedirs(out, exist_ok=True)
    files = sorted((int(n[7:-4]), os.path.join(dumps, n)) for n in os.listdir(dumps)
                   if n.startswith("tadump_") and n.endswith(".bin"))
    files = [(r, p) for r, p in files if renders is None or r in renders]
    with Pool(jobs_n) as pool:
        done = {(r, c): (sec, st) for r, c, sec, st in pool.imap_unordered(job, [(p, c, out) for _, p in files
                                                                               for c in cfgs])}
    from PIL import Image
    print("%-6s %-28s %-6s %25s   %s" % ("render", "triangles opaque/pt/trans, mv", "config",
                                         "against the port's picture", "model: s, fragments, deepest pixel, shadowed"))
    print("%-6s %-28s %-6s %25s" % ("", "", "", "<=2  <=8  <=32  >32 %"))
    for r, _ in files:
        ref = os.path.join(shots, "s%06d.ppm" % r)
        if not os.path.exists(ref):                      # Flycast's picture beside its capture (tadump_N.ppm, 640 x 480)
            ref = os.path.join(shots, "tadump_%d.ppm" % r)
        ref = Image.open(ref).convert("RGB").resize((640, 480), Image.BOX) if os.path.exists(ref) else None
        for k, c in enumerate(cfgs):
            sec, st = done[(r, c)]
            m = Image.open(os.path.join(out, "ct_%d_%s.png" % (r, c))).convert("RGB")
            cmp = "%5.1f %5.1f %5.1f %5.1f" % compare(ref, m) if ref else "(no screenshot)"
            head = ("%d" % r, "%d/%d/%d, %d" % (*st["lists"], st["ta"]["modvol_triangles"][0] +
                                                 st["ta"]["modvol_triangles"][1])) if k == 0 else ("", "")
            print("%-6s %-28s %-6s %25s   %4.0f, %d, %d, %d" % (*head, c, cmp, sec, st["fragments"], st["max_layers"],
                                                                st["shadowed"]))
    if "exact" in cfgs:
        print()
        print("renderer clocks (millions; ms at 100 MHz = clocks / 100,000), doc/VR2_VARIANT.md")
        print("%-6s %9s %9s %9s %9s %9s %9s  %s" % ("render", "unsorted", "buffer", "buffer2", "passes", "passes4",
                                                    "volumes", "deepest tile, setup"))
        for r, _ in files:
            sec, st = done[(r, "exact")]
            k = st["clocks"]
            n = sum(st["lists"])
            print("%-6d %9.3f %9.3f %9.3f %9.3f %9.3f %9.3f  %d passes, %d triangles x 150 = %.3f" % (
                r, k["unsorted"] / 1e6, k["buffer"] / 1e6, k["buffer2"] / 1e6, k["passes"] / 1e6, k["passes4"] / 1e6,
                (st["volume_pixels"] / 4 + 20 * st["volume_triangles"]) / 1e6,
                k["deepest_tile_passes"], n, n * 150 / 1e6))


if __name__ == "__main__":
    main()
