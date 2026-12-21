#!/usr/bin/env python3
"""A live frame of a game's port drawn by a SPEC VR2 core against the model.

The port's runtime saved the frame twice (Crazy Taxi's port, its pnd_vr2.c, PND_TADUMP and PND_VR2_SHOT with the same
frame numbers): what the chip would read (tadump_N.bin: the TA's parameters, the register block, texture memory) and
what the core drew (vr2shot_N.raw: the framebuffer, 640 x 480 words). The model draws the first as it draws a
VR2_TA_FRAME (model/pinedra/vr2/render.py, the options of sim/vr2_core/gen.py) and the pixels are compared.

    shot_check.py TADUMP.bin SHOT.raw [OUT_PREFIX]      differing pixels; with OUT_PREFIX the pictures as PNGs

A shot of 640 x 240 words is a field (SPEC_VR2 §6.13, the port's PND_VR2_FIELD): the model draws both fields and the
one with fewer differing pixels is reported (the port's log says which the core was given).
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "model"))
import tadump                                                       # noqa: E402
from pinedra import Memory                                          # noqa: E402
from pinedra.image import write_png                                 # noqa: E402
from pinedra.vr2 import ta as TA                                    # noqa: E402
from pinedra.vr2.host import mirror_object_area                     # noqa: E402
from pinedra.vr2.render import Renderer, Options                    # noqa: E402

W, H = 640, 480


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    _, ta, regs, vram, _, vram32 = tadump.load(sys.argv[1])
    if vram32 is not None:
        vram = mirror_object_area(regs, vram, vram32)
    frame = TA.parse(ta, regs, vram)
    vmem = Memory(len(vram))
    vmem.data[:] = vram
    raw = open(sys.argv[2], "rb").read()
    global H
    if len(raw) == 4 * W * H // 2:                                  # a field
        H //= 2
        core = [list(struct.unpack_from("<%dI" % W, raw, 4 * W * y)) for y in range(H)]
        best = None
        for p in (0, 1):
            vmem.data[:] = vram
            m = Renderer(vmem, None, W, H, Options(), frame=frame, field=p).render()
            b = [(x, y) for y in range(H) for x in range(W) if core[y][x] != m[y][x]]
            print("as the field of the %s lines: %d of %d pixels differ from the model" % ("odd" if p else "even", len(b), W * H))
            if best is None or len(b) < len(best[1]):
                best = (m, b)
        model, bad = best
    else:
        model = Renderer(vmem, None, W, H, Options(), frame=frame).render()
        core = [list(struct.unpack_from("<%dI" % W, raw, 4 * W * y)) for y in range(H)]
        bad = [(x, y) for y in range(H) for x in range(W) if core[y][x] != model[y][x]]
    print("%d of %d pixels differ from the model" % (len(bad), W * H))
    if bad:
        xs, ys = [p[0] for p in bad], [p[1] for p in bad]
        print("  within x %d-%d, y %d-%d" % (min(xs), max(xs), min(ys), max(ys)))
    if len(sys.argv) > 3:
        out = sys.argv[3]
        write_png(out + "_core.png", core)
        write_png(out + "_model.png", model)
        if bad:
            diff = [[0xFF000000] * W for _ in range(H)]
            for x, y in bad:
                diff[y][x] = 0xFFFFFFFF
            write_png(out + "_diff.png", diff)


if __name__ == "__main__":
    main()
