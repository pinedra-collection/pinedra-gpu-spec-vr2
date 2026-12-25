#!/usr/bin/env python3
"""The VR2 front end's traces (doc/VR2_RTL.md §6 step 1): a frame's TA parameters as 64-bit beats, and the decoder's
tokens as the model gives them (model/pinedra/vr2/ta.py parse(trace=...)), for the bench in sim/vr2_fe.

  fe_trace.py frame DUMP.bin OUT       a saved frame (tools/vr2/tadump.py)
  fe_trace.py random N SEED OUT        N synthetic parameters: every vertex kind, header size, sprites, volumes,
                                       skipped parameters, colours at their edges (NaN, infinities, negatives,
                                       denormals, values next to the rounding's steps)

Writes OUT.draw and OUT.frame (write_draw: the model's front-end output, for the arithmetic's bench), OUT.beats (the count, then a beat a line in hex, the first word in the low half) and OUT.tokens (a token a
line in hex: tag, the number of words, the words; tags EOL 0, HDR 1, MVH 2, TRI 3, MVT 4, SPR 5)."""

import os
import random
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "model"))
sys.path.insert(0, HERE)

from pinedra.vr2 import ta as TA  # noqa: E402

TAGS = {"EOL": 0, "HDR": 1, "MVH": 2, "TRI": 3, "MVT": 4, "SPR": 5}


def bits(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def write(out, ta, regs, vram, vram32=None):
    tokens = []
    TA.parse(ta, regs, vram, vram32, trace=lambda tag, words: tokens.append((TAGS[tag], words)))
    words = struct.unpack("<%dI" % (len(ta) // 4), ta)
    with open(out + ".beats", "w") as f:
        f.write("%d\n" % (len(words) // 2))
        for k in range(0, len(words) - 1, 2):
            f.write("%016x\n" % ((words[k + 1] << 32) | words[k]))
    with open(out + ".tokens", "w") as f:
        for tag, ws in tokens:
            f.write(" ".join("%x" % w for w in (tag, len(ws)) + tuple(w & 0xFFFFFFFF for w in ws)) + "\n")
    return len(tokens)


def write_draw(out, ta, regs, vram, vram32=None):
    """The model's front-end output (render.py's fe_trace, doc/VR2_RTL.md §6 step 1): OUT.draw, a line a drawn triangle
    in hex ("DRAW", then its TA list, PCW, ISP, TSP, TCW and per corner x, y, 1/w, u, v, base, offset, fog; "VDRAW", a
    volume triangle's x, y, 1/w per corner), and OUT.frame, the frame's constants the front end reads (the culling
    threshold and the fog density as binary32 words, the fog table's 128 words)"""
    from pinedra.memory import Memory
    from pinedra.vr2 import render as R
    from pinedra.vr2.host import mirror_object_area
    from pinedra import f32 as F
    if vram32 is not None:
        vram = mirror_object_area(regs, vram, vram32)
    frame = TA.parse(ta, regs, vram)
    vmem = Memory(len(vram))
    vmem.data[:] = vram
    r = R.Renderer(vmem, None, 640, 480, R.Options(), frame=frame)
    toks = []
    r.fe_trace = lambda tag, words: toks.append((tag, words))
    r.raster = lambda *a, **k: None                     # the front end only: no pixels
    spans, setup = R.spans_of, R.setup_triangle
    R.spans_of = lambda rec: []
    R.setup_triangle = lambda *a, **k: None             # setup is not the front end's (and takes what it can draw)
    try:
        r.render()
    finally:
        R.spans_of, R.setup_triangle = spans, setup
    with open(out + ".draw", "w") as f:
        for tag, ws in toks:
            f.write(tag + " " + " ".join("%x" % (w & 0xFFFFFFFF) for w in ws) + "\n")
    with open(out + ".frame", "w") as f:
        f.write("%x %x\n" % (bits(r.tiny), bits(F.f32(frame.fog_density))))
        f.write(" ".join("%x" % (w & 0xFFFF) for w in frame.fog_table) + "\n")
    return len(toks)


def write_loader(out, regs, vram, vram32=None):
    """the frame loader's input and output (rtl/vr2/vr2_frame_loader.sv): OUT.mem, the register block's beats ("R offset
    beat") and the texture memory's 64-bit view around the background polygon and the region array ("V offset beat");
    OUT.fl, what the loader gives, from the model's frame: the culling threshold and the fog density as binary32, the fog
    table in pairs (64 words), the palette as ARGB8888 (1,024 words), the background's three colours and depth,
    FOG_COL_RAM, TEXT_CONTROL, PT_ALPHA_REF, FPU_SHAD_SCALE, ISP_FEED_CFG bit 0, the volumes' sharing"""
    from pinedra.vr2.host import mirror_object_area
    from pinedra import f32 as F
    if vram32 is not None:
        vram = mirror_object_area(regs, vram, vram32)
    f = TA.parse(b"", regs, vram)
    reg = lambda o: struct.unpack_from("<I", regs, o)[0]
    with open(out + ".mem", "w") as m:
        for k in range(0, 0x2000, 8):
            m.write("R %x %016x\n" % (k, struct.unpack_from("<Q", regs, k)[0]))
        tag = reg(TA.ISP_BACKGND_T)
        mask = TA.vram_mask(vram)
        bg = ((reg(TA.PARAM_BASE) & 0xF00000) + ((tag >> 3) & 0x1FFFFF) * 4) & mask
        beats = set()
        for a in list(range(bg, bg + 400, 4)) + list(range(reg(TA.REGION_BASE), reg(TA.REGION_BASE) + 24, 4)):
            beats.add(TA.map32(a & mask, mask) & ~7)
        for b in sorted(beats):
            m.write("V %x %016x\n" % (b, struct.unpack_from("<Q", vram, b)[0]))
    tiny = bits(F.f32(TA.f32(reg(TA.FPU_CULL_VAL))))
    dens = bits(F.f32(f.fog_density))
    words = [tiny, dens]
    words += [(f.fog_table[2 * k + 1] & 0xFFFF) << 16 | (f.fog_table[2 * k] & 0xFFFF) for k in range(64)]
    words += list(f.palette)
    words += [v.base for v in f.background] + [reg(TA.ISP_BACKGND_D)]
    words += [f.fog_color, f.text_control, f.alpha_ref, reg(TA.FPU_SHAD_SCALE) & 0x1FF, int(f.presort),
              int(f.volumes_shared)]
    with open(out + ".fl", "w") as o:
        o.write(" ".join("%x" % (w & 0xFFFFFFFF) for w in words) + "\n")


def rand_float(rng):
    r = rng.random()
    if r < 0.05:
        return rng.choice([0, 0x80000000, 0x7F800000, 0xFF800000, 0x7FC00000, 0x7F800001, 0x3F800000, 0xBF800000])
    if r < 0.10:
        return rng.randrange(1, 0x800000) | (rng.random() < 0.2) << 31          # denormals
    if r < 0.25:                                                                # next to a step of v x 255 + 0.5
        n = rng.randrange(1, 256)
        return (bits((n - 0.5) / 255.0) + rng.randrange(-3, 4)) & 0xFFFFFFFF
    if r < 0.70:
        return bits(rng.random())                                               # (0, 1)
    if r < 0.85:
        return bits(rng.uniform(-2.0, 4.0))
    return rng.getrandbits(32)


def synthetic(n, seed):
    rng = random.Random(seed)
    words = []
    in_list, lst, cur, kind = False, 0, "none", 0

    def floats(k):
        return [rand_float(rng) for _ in range(k)]

    for _ in range(n):
        r = rng.random()
        if not in_list or r < 0.04:                             # a header
            if not in_list:
                lst = rng.choice([0, 1, 2, 3, 4])
                in_list = True
            low = rng.getrandbits(24) & ~(7 << 24)
            if lst in (1, 3):
                pt = rng.choice([4, 5])
                words += [(pt << 29) | (lst << 24) | low, rng.getrandbits(32)] + [rng.getrandbits(32) for _ in range(6)]
                cur = "mv"
                continue
            pt = 5 if rng.random() < 0.15 else 4
            pcw = (pt << 29) | (lst << 24) | low
            col, vol, ofs = (pcw >> 4) & 3, (pcw >> 6) & 1, (pcw >> 2) & 1
            size = 16 if pt == 4 and col == 2 and (vol or ofs) else 8
            words += [pcw] + [rng.getrandbits(32) for _ in range(3)] + floats(size - 4)
            cur = "spr" if pt == 5 else "poly"
            kind = TA.vertex_kind(pcw)
        elif r < 0.06:                                          # end of list
            words += [rng.getrandbits(29)] + [rng.getrandbits(32) for _ in range(7)]
            in_list, cur = False, "none"
        elif r < 0.07:                                          # skipped: tile clip, object list set, unknown
            words += [(rng.choice([1, 2, 3, 6]) << 29) | rng.getrandbits(29)] + [rng.getrandbits(32) for _ in range(7)]
        else:                                                   # a vertex parameter
            pcw = (7 << 29) | ((rng.random() < 0.25) << 28) | rng.getrandbits(28)
            if cur in ("mv", "spr"):
                words += [pcw] + floats(11) + [rng.getrandbits(32) for _ in range(4)]
            elif cur == "poly":
                size = TA.VERTEX_BYTES[kind] // 4
                body = floats(size - 1)
                if kind in (0, 3, 4, 9, 11, 12):                # packed colours: any word
                    body = [rng.getrandbits(32) if j >= 3 else w for j, w in enumerate(body)]
                words += [pcw] + body
            else:
                words += [pcw] + [rng.getrandbits(32) for _ in range(7)]
    return struct.pack("<%dI" % len(words), *words)


def synthetic_memory(seed):
    """a random register block and texture memory for a synthetic stream: the palette in the seed's format (seeds 1 to 4:
    each of the four), a culling threshold of 0.02 or random, the fog density, table and pointers random"""
    rng = random.Random(seed * 7919)
    regs = bytearray(rng.getrandbits(8) for _ in range(0x2000))
    struct.pack_into("<I", regs, TA.PAL_RAM_CTRL, (seed - 1) & 3)
    struct.pack_into("<I", regs, TA.FPU_CULL_VAL, bits(0.02) if seed <= 2 else rng.getrandbits(32))
    vram = bytes(rng.getrandbits(8) for _ in range(0x800000)) if False else random.Random(seed).randbytes(0x800000)
    return bytes(regs), vram


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "frame":
        import tadump
        r = tadump.load(sys.argv[2])
        n = write(sys.argv[3], r[1], r[2], r[3], r[5])
        print("%s: %d drawn" % (sys.argv[3], write_draw(sys.argv[3], r[1], r[2], r[3], r[5])))
        write_loader(sys.argv[3], r[2], r[3], r[5])
    elif len(sys.argv) == 5 and sys.argv[1] == "random":
        seed = int(sys.argv[3])
        ta = synthetic(int(sys.argv[2]), seed)
        regs, vram = synthetic_memory(seed)
        n = write(sys.argv[4], ta, regs, vram)
        print("%s: %d drawn" % (sys.argv[4], write_draw(sys.argv[4], ta, regs, vram)))
        write_loader(sys.argv[4], regs, vram)
    else:
        print(__doc__)
        sys.exit(2)
    print("%s: %d tokens" % (sys.argv[-1], n))


if __name__ == "__main__":
    main()
