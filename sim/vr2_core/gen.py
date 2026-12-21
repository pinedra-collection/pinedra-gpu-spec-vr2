#!/usr/bin/env python3
"""A saved Crazy Taxi frame (tools/vr2/tadump.py) for the whole VR2 core in tb_core_ring.sv: the memory
image (the TA's parameters, the register block, texture memory's 64-bit view with the object area the port keeps apart,
the frame descriptor), the ring (SET_FB, VR2_TA_FRAME, FRAME_END, FENCE) and the model's picture of the frame
(model/pinedra/vr2/render.py, as its execute() draws a VR2_TA_FRAME) with the options of what the core draws so far
(doc/VR2_RTL.md step 7).

    gen.py DUMP.bin [SUFFIX]       writes mem, info, ring, expect SUFFIX.txt

PND_VR2_DEV=1: the layout for the MiSTer (tools/core/pack_ring_frame.py, tools/core/run_ring.py): the framebuffer in
Pinedra's framebuffer region, the parameters, registers, descriptor and texture memory in the texture heap's, every
word of them in the image (zeros too: the packer writes those regions whole up to their last word, and the device's
memory holds whatever an earlier session left).

PND_VR2_STREAM=1: the descriptor in its streamed form (SPEC_VR2 §2, PV18): length 0, a fill word at FILL_AT, 0 in the
image; the bench raises it (tb_core_ring +fill=, printed here). PND_VR2_REGSB=1: a render's register block of its own,
the frame's with FPU_SHAD_SCALE's scale 0x40, which the model's picture takes too. PND_VR2_FIELD=0 or 1: the frame drawn
as a field (SPEC_VR2 §6.13): its even or odd lines, the framebuffer 640 x 240. With PND_VR2_WEAVE=1 (2: bob) the
field goes into every other line of a framebuffer of 480 lines with rows of 4096 bytes (doc/VR2_RTL.md section 7,
"Progressive screens": SET_FB's address bits 0 and 1), the odd field a row above the even one.

The frame need not be a title's: tools/vr2/synth_frames.py writes frames in the same file, and make syn runs them all.
build() is the frame's image for other tools too (tools/vr2/selftest_pack.py)."""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools", "vr2"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "model"))
import ring_layout as R                                             # noqa: E402
import tadump                                                       # noqa: E402
from pinedra import Memory                                          # noqa: E402
from pinedra.vr2 import ta as TA                                    # noqa: E402
from pinedra.vr2.host import mirror_object_area                     # noqa: E402
from pinedra.vr2.render import Renderer, Options                    # noqa: E402

DEV = os.environ.get("PND_VR2_DEV") == "1"
STREAM = os.environ.get("PND_VR2_STREAM") == "1"
REGSB = os.environ.get("PND_VR2_REGSB") == "1"
FIELD = int(os.environ["PND_VR2_FIELD"]) if os.environ.get("PND_VR2_FIELD", "") != "" else None
WEAVE = int(os.environ.get("PND_VR2_WEAVE", "0")) if FIELD is not None else 0
FENCE_AT, FENCE_V = R.CTRL + 0x1000, 0x1234_5678
OPTS = dict()


def build(ta, regs, vram, vram32=None, dev=DEV, field=FIELD, weave=WEAVE, stream=STREAM, regsb=REGSB, model=True):
    """A frame's memory image, ring and picture: (words by 64-bit word address, the ring's words, the model's rows or
    None without model, a dict of where things lie: fb, w, h, stride, fill_at, ta_bytes, vram_at). The switches as the
    environment's (above); dev: the MiSTer's layout."""
    if dev:
        TA_AT, REGS_AT, DESC_AT, VRAM_AT = 0x3500_0000, 0x3540_0000, 0x3541_0000, 0x3580_0000   # (16 MB: below)
        FB, W, H = 0x3000_0000, 640, 480
    else:
        TA_AT, REGS_AT, DESC_AT, VRAM_AT = 0x2000_0000, 0x2040_0000, 0x2041_0000, 0x2080_0000
        FB, W, H = 0x2200_0000, 640, 480
    FILL_AT, REGS_B_AT = DESC_AT + 0x40, REGS_AT + 0x4000
    if field is not None:
        H //= 2
    else:
        weave = 0
    STRIDE = 8192 if weave else 4 * W
    FB_AT = FB + (4096 * field if weave else 0)
    if vram32 is not None:
        vram = mirror_object_area(regs, vram, vram32)
    big = TA.vram_mask(vram) == 0xFFFFFF                # a NAOMI board's 16 MB (PV22): the field word's bit 3
    vram_at = 0x3600_0000 if dev and big else VRAM_AT   # (the device's 8 MB place ends at the next thing)
    words = {}

    def put(at, data):
        data = bytes(data) + b"\0" * (-len(data) % 8)
        for k in range(0, len(data), 8):
            v = struct.unpack_from("<Q", data, k)[0]
            if v or dev:
                words[(at + k) // 8] = v

    put(TA_AT, ta)
    put(REGS_AT, regs)
    put(vram_at, vram)
    regs_b = None
    if regsb:
        regs_b = bytearray(regs)
        struct.pack_into("<I", regs_b, TA.FPU_SHAD_SCALE, (struct.unpack_from("<I", regs, TA.FPU_SHAD_SCALE)[0] & ~0xFF) | 0x40)
        put(REGS_B_AT, bytes(regs_b))
    put(DESC_AT, struct.pack("<7I", TA_AT, 0 if stream else len(ta), REGS_AT, vram_at, FILL_AT if stream else 0,
                             REGS_B_AT if regsb else 0,
                             (0 if field is None else 1 | (field << 1)) | (TA.FIELD_VRAM16 if big else 0)))
    if stream:
        words[FILL_AT // 8] = 0
    ring = [0x07 << 24, FB_AT | (1 if weave else 0) | (2 if weave == 2 else 0), W | (H << 16), STRIDE,   # SET_FB
            0x09 << 24, DESC_AT,                                     # VR2_TA_FRAME
            0x04 << 24,                                              # FRAME_END
            0x05 << 24, FENCE_AT, FENCE_V]                           # FENCE
    for i in range(0, len(ring), 2):
        words[(R.RING + 4 * i) // 8] = ring[i] | ((ring[i + 1] if i + 1 < len(ring) else 0) << 32)
    words.pop(FENCE_AT // 8, None)
    rows = None
    if model:                                           # the model's picture (as execute() draws a VR2_TA_FRAME)
        frame = TA.parse(ta, regs, vram)
        if regs_b is not None:
            TA.with_render_registers(frame, bytes(regs_b), vram)
        vmem = Memory(len(vram))
        vmem.data[:] = vram
        rows = Renderer(vmem, None, W, H, Options(**OPTS), frame=frame, field=field).render()
    return words, ring, rows, dict(fb=FB_AT, w=W, h=H, stride=STRIDE, fill_at=FILL_AT, ta_bytes=len(ta), vram_at=vram_at,
                                   ta_at=TA_AT, regs_at=REGS_AT, desc_at=DESC_AT)


def main():
    path = sys.argv[1]
    sfx = sys.argv[2] if len(sys.argv) > 2 else ""
    _, ta, regs, vram, _, vram32 = tadump.load(path)
    words, ring, rows, at = build(ta, regs, vram, vram32)
    W, H, FB_AT, STRIDE = at["w"], at["h"], at["fb"], at["stride"]
    if STREAM:
        print("fill word at %x, %d bytes: tb_core_ring +fill=%x:%d:STEP:PERIOD"
              % (at["fill_at"], len(ta), at["fill_at"], len(ta)))
    with open("mem%s.txt" % sfx, "w") as f:
        for a in sorted(words):
            f.write("%07x %016x\n" % (a, words[a]))
        f.write("%07x %016x\n" % ((R.CTRL + 0x20) // 8, R.RING | (R.ring_size(len(ring)) << 32)))
        f.write("%07x %016x\n" % ((R.CTRL + 0x28) // 8, R.HEAP | (R.HEAP_SIZE << 32)))
    with open("expect%s.txt" % sfx, "w") as f:
        for y in range(H):
            for x in range(0, W, 2):
                f.write("%07x %016x\n" % ((FB_AT + y * STRIDE + 4 * x) // 8, rows[y][x] | (rows[y][x + 1] << 32)))
    with open("ring%s.txt" % sfx, "w") as f:
        for w in ring:
            f.write("%08x\n" % w)
    with open("info%s.txt" % sfx, "w") as f:
        f.write("%d %x %x\n" % (len(ring), FENCE_AT, FENCE_V))
    print("%s: %d image words, %d ring words, %d x %d" % (os.path.basename(path), len(words), len(ring), W, H))


if __name__ == "__main__":
    main()
