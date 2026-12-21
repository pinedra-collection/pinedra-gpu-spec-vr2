#!/usr/bin/env python3
"""A frame of the start animation (view.c's dump) as the model draws it: what the core draws, to the bit.

    model_frame.py TADUMP.bin OUT.png"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "model"))
import tadump                                                       # noqa: E402
from pinedra import Memory                                          # noqa: E402
from pinedra.image import write_png                                 # noqa: E402
from pinedra.vr2 import ta as TA                                    # noqa: E402
from pinedra.vr2.render import Renderer, Options                    # noqa: E402


def main():
    _, ta, regs, vram, _, _ = tadump.load(sys.argv[1])
    frame = TA.parse(ta, regs, vram)
    assert frame.stats["unknown"] == 0
    vmem = Memory(len(vram))
    vmem.data[:] = vram
    rows = Renderer(vmem, None, 640, 480, Options(), frame=frame).render()
    write_png(sys.argv[2], rows)
    print("%s: %d bytes of parameters -> %s" % (sys.argv[1], len(ta), sys.argv[2]))


if __name__ == "__main__":
    main()
