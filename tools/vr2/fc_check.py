#!/usr/bin/env python3
"""A frame saved from Flycast (its PND_TADUMP patch: tadump_N.bin, and its own picture of the render, tadump_N.ppm)
drawn by the model of SPEC VR2 and set against Flycast's picture. The texture memory is as large as the capture's
(8 MB from a Dreamcast, 16 MB from a NAOMI board: SPEC_VR2 §2, PV22).

    fc_check.py TADUMP.bin [...] [-j N] [-o DIR]     per frame: the share of pixels within 2, 8 and 32 levels of
                                                     Flycast's (the largest channel difference); with -o the model's
                                                     picture and the pixels more than 32 apart as PNGs

Flycast is not the chip: its texture filter and its fog differ in the last bits (doc/VR2_VARIANT.md section 14), so
"within 32 levels" is the measure of a frame drawn right, and "within 2" is never all of them."""
import os
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "model"))
W, H = 640, 480


def job(arg):
    path, out = arg
    import tadump
    from pinedra import Memory
    from pinedra.image import write_png
    from pinedra.vr2 import ta as TA
    from pinedra.vr2.host import mirror_object_area
    from pinedra.vr2.render import Renderer, Options
    n, ta, regs, vram, _, vram32 = tadump.load(path)
    if vram32 is not None:
        vram = mirror_object_area(regs, vram, vram32)
    frame = TA.parse(ta, regs, vram)
    vmem = Memory(len(vram))
    vmem.data[:] = vram
    model = Renderer(vmem, None, W, H, Options(), frame=frame).render()
    d = open(os.path.splitext(path)[0] + ".ppm", "rb").read().split(b"\n", 3)[3]
    w2 = w8 = w32 = 0
    diff = [[0xFF000000] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            p = model[y][x]
            i = 3 * (y * W + x)
            m = max(abs(((p >> 16) & 255) - d[i]), abs(((p >> 8) & 255) - d[i + 1]), abs((p & 255) - d[i + 2]))
            w2 += m <= 2
            w8 += m <= 8
            w32 += m <= 32
            if m > 32:
                diff[y][x] = 0xFFFFFFFF
    if out:
        write_png(os.path.join(out, "fc_%d_model.png" % n), model)
        write_png(os.path.join(out, "fc_%d_diff.png" % n), diff)
    t = W * H / 100.0
    return "render %5d (%2d MB): within 2 levels %5.1f %%, within 8 %5.1f %%, within 32 %5.1f %%" % (
        n, len(vram) >> 20, w2 / t, w8 / t, w32 / t)


def main():
    a = sys.argv[1:]
    jobs, out = 4, None
    if "-j" in a:
        i = a.index("-j"); jobs = int(a[i + 1]); del a[i:i + 2]
    if "-o" in a:
        i = a.index("-o"); out = a[i + 1]; del a[i:i + 2]
        os.makedirs(out, exist_ok=True)
    if not a:
        print(__doc__)
        sys.exit(2)
    with Pool(jobs) as pool:
        for line in pool.imap(job, [(p, out) for p in a]):
            print(line, flush=True)


if __name__ == "__main__":
    main()
