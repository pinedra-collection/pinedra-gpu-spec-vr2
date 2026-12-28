#!/usr/bin/env python3
"""Saved frames of gibletto's ports drawn by the model of Pinedra GPU SPEC VR2 (model/pinedra/vr2), each
picture set against his software renderer's (the PowerVR2's rules, the reference) and his GL path's on the
device (Pinedra's driver and core today). 2026-12-01.

    model_frames.py OUT DIR [DIR ...] [-j N] [-c CONFIG,...]

DIR holds rdframe_N.bin, shot_F.bmp and shot_F_soft.bmp (tools/vr2/rdframe.py; the N-th saved frame is the
N-th shot by frame number). Every frame is written into memory as doc/SPEC_VR2.md lays it out and drawn by
running the ring's packets. Configurations (model/pinedra/vr2/render.py's Options):
    spec      doc/SPEC_VR2.md: colours screen-linear, fog at the vertices, translucency sorted per pixel in a
              buffer of four fragments
    exact     the PowerVR2's rules as his software renderer follows them: colours perspective-correct, the fog
              table at every pixel, translucency sorted per pixel without a bound; with the clock estimates
    bufK      exact, sorted in a buffer of K fragments a pixel (K = 2, 3, 4, 6, 8); a full pixel blends its
              farthest fragment at once
    tri       exact, translucency sorted per triangle by one key (sum of the corners' 1/w)
    order     exact, translucency in the order sent
    linear    exact with Pinedra's screen-linear colours (D28)
    vfog      exact with the fog table taken at the vertices
Writes OUT/<dir>_<frame>_<config>.png and a sheet per frame (his software | model | difference, x4), and
prints for each picture the share of pixels that are the same, within 2 and 8 levels, and more than 8 apart
(the largest channel difference)."""
import os, sys, time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "model"))

EXACT = dict(persp_color=True, fog="pixel", sort="pixel")
CONFIGS = {
    "spec": dict(),
    "exact": dict(EXACT, clocks=True),
    "tri": dict(EXACT, sort="triangle"),
    "order": dict(EXACT, sort="order"),
    "linear": dict(EXACT, persp_color=False),
    "vfog": dict(EXACT, fog="vertex"),
}
for _k in (2, 3, 4, 6, 8):
    CONFIGS["buf%d" % _k] = dict(EXACT, sort="buffer", layers=_k)


def frames_of(d):
    shots = sorted(int(n[5:-4]) for n in os.listdir(d) if n.startswith("shot_") and n.endswith(".bmp")
                   and "_soft" not in n)
    return [(i + 1, f) for i, f in enumerate(shots)]


def job(args):
    d, n, fr, cfg, out = args
    import rdframe
    from pinedra.vr2.render import Options, draw_frame
    from PIL import Image
    t0 = time.time()
    frame = rdframe.to_frame(rdframe.load(os.path.join(d, "rdframe_%d.bin" % n)))
    rows, r = draw_frame(frame, Options(**CONFIGS[cfg]))
    im = Image.new("RGB", (frame.width, frame.height))
    im.putdata([((p >> 16) & 255, (p >> 8) & 255, p & 255) for row in rows for p in row])
    name = "%s_%d_%s" % (os.path.basename(d.rstrip("/")), fr, cfg)
    im.save(os.path.join(out, name + ".png"))
    st = dict(r.stats)
    if r.o.clocks:
        st["clocks"] = r.clock_estimates()
    return name, time.time() - t0, st


def stats(a, b):
    pa, pb = a.getdata(), b.getdata()
    n = len(pa)
    same = w2 = w8 = 0
    for x, y in zip(pa, pb):
        m = max(abs(x[0] - y[0]), abs(x[1] - y[1]), abs(x[2] - y[2]))
        same += m == 0
        w2 += m <= 2
        w8 += m <= 8
    return 100.0 * same / n, 100.0 * w2 / n, 100.0 * w8 / n, 100.0 * (n - w8) / n


def sheet(soft, model, path):
    from PIL import Image, ImageChops
    w, h = soft.size
    diff = ImageChops.difference(soft, model).point(lambda v: min(255, v * 4))
    s = Image.new("RGB", (3 * w, h))
    s.paste(soft, (0, 0)), s.paste(model, (w, 0)), s.paste(diff, (2 * w, 0))
    s.save(path)


def main():
    args = sys.argv[1:]
    jobs_n, cfgs = 8, list(CONFIGS)
    if "-j" in args:
        i = args.index("-j"); jobs_n = int(args[i + 1]); del args[i:i + 2]
    if "-c" in args:
        i = args.index("-c"); cfgs = args[i + 1].split(","); del args[i:i + 2]
    if len(args) < 2:
        sys.exit(__doc__)
    out, dirs = args[0], args[1:]
    os.makedirs(out, exist_ok=True)
    work = [(d, n, fr, c, out) for d in dirs for n, fr in frames_of(d) for c in cfgs]
    with Pool(jobs_n) as p:
        done = {name: (sec, st) for name, sec, st in p.imap_unordered(job, work)}
    from PIL import Image
    print("%-16s %-7s %22s   %22s   %s" % ("frame", "config", "against his software", "against his GL path",
                                          "model's time, translucent fragments, deepest pixel"))
    print("%-16s %-7s %22s   %22s" % ("", "", "same <=2 <=8  >8 %", "same <=2 <=8  >8 %"))
    for d in dirs:
        g = os.path.basename(d.rstrip("/"))
        for n, fr in frames_of(d):
            soft = Image.open(os.path.join(d, "shot_%d_soft.bmp" % fr)).convert("RGB")
            gl = Image.open(os.path.join(d, "shot_%d.bmp" % fr)).convert("RGB")
            b = stats(soft, gl)
            print("%-16s %-7s %22s   %4.1f %4.1f %4.1f %4.1f   (his GL path against his software)" % (
                "%s %d" % (g, fr), "", "", *b))
            for c in cfgs:
                name = "%s_%d_%s" % (g, fr, c)
                m = Image.open(os.path.join(out, name + ".png")).convert("RGB")
                a, b = stats(soft, m), stats(gl, m)
                sec, st = done[name]
                print("%-16s %-7s %4.1f %4.1f %4.1f %4.1f   %4.1f %4.1f %4.1f %4.1f   %4.0f s, %d, %d%s" % (
                    "", c, *a, *b, sec, st["fragments"], st["max_layers"],
                    ", sorted in passes: %d pixel visits, %d tile passes" % (st["peel_visits"], st["peel_passes"])
                    if "peel_visits" in st else ""))
                if c == cfgs[0]:
                    sheet(soft, m, os.path.join(out, "%s_%d_sheet.png" % (g, fr)))
                if st.get("overflow"):
                    print("%-16s %-7s %d fragments blended early (the pixel's buffer full)" % ("", "", st["overflow"]))
    if "exact" in cfgs:
        print()
        print("renderer clocks (millions; ms at 100 MHz = clocks / 100,000), doc/VR2_VARIANT.md")
        print("%-16s %9s %9s %9s %9s %9s  %s" % ("frame", "unsorted", "buffer", "buffer2", "passes", "passes4",
                                                 "deepest tile, setup"))
        for d in dirs:
            g = os.path.basename(d.rstrip("/"))
            for n, fr in frames_of(d):
                sec, st = done["%s_%d_exact" % (g, fr)]
                k = st["clocks"]
                print("%-16s %9.3f %9.3f %9.3f %9.3f %9.3f  %d passes, %d triangles x 150 = %.3f" % (
                    "%s %d" % (g, fr), k["unsorted"] / 1e6, k["buffer"] / 1e6, k["buffer2"] / 1e6, k["passes"] / 1e6,
                    k["passes4"] / 1e6,
                    k["deepest_tile_passes"], st["triangles"], st["triangles"] * 150 / 1e6))


if __name__ == "__main__":
    main()
