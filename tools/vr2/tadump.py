#!/usr/bin/env python3
"""Frames saved at the PowerVR2's render start (2026-12-01, for Pinedra GPU SPEC VR2, doc/VR2_VARIANT.md section 11):
by the local PND_TADUMP patch of a Dreamcast decomp's native port (its port/runtime/pvr.c) or of Flycast
(core/hw/pvr/Renderer_if.cpp). A file "PVRD": version, render number, TA bytes, register bytes, texture memory bytes, the
buffer's key or context address, a flag; then the raw TA parameters the render reads, the registers from 0x5F8000 (the
fog table at 0x200, the palette at 0x1000) and the texture memory (its 64-bit view); version 2 (the port's, by frame
number) the 32-bit view after it, which the port keeps apart (the CPU's stores, such as the background plane, reach
only that one).

    tadump.py FILE [FILE ...]        what each frame uses"""
import os, struct, sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "model"))

LISTS = ("opaque", "opaque modifier", "translucent", "translucent modifier", "punch-through")
FORMATS = ("ARGB1555", "RGB565", "ARGB4444", "YUV422", "bump", "PAL4", "PAL8", "?")


def load(name):
    b = open(name, "rb").read()
    magic, ver, render, nta, nregs, nvram, key, flag = struct.unpack_from("<8I", b)
    assert magic == 0x44525650, name
    o = 32
    ta = b[o:o + nta]
    regs = b[o + nta:o + nta + nregs]
    vram = b[o + nta + nregs:o + nta + nregs + nvram]
    vram32 = b[o + nta + nregs + nvram:o + nta + nregs + 2 * nvram] if ver >= 2 else None
    return render, ta, regs, vram, flag, vram32


def census(name):
    from pinedra.vr2 import ta as TA
    render, ta, regs, vram, flag, vram32 = load(name)
    f = TA.parse(ta, regs, vram, vram32)
    s = f.stats
    used = Counter(si for l in f.lists for si, _ in l)
    tex, fog, blend, shade = Counter(), Counter(), Counter(), Counter()
    for si, n in used.items():
        st = f.states[si]
        if st.textured:
            tcw = st.tcw
            kind = FORMATS[(tcw >> 27) & 7] + (" VQ" if (tcw >> 30) & 1 else "") + (" mip" if tcw >> 31 else "")
            kind += " rows" if ((tcw >> 27) & 7) < 5 and (tcw >> 26) & 1 else ""
            tex[kind] += n
        fog[("table", "vertex", "none", "table 2")[st.fog]] += n
        blend["%d,%d" % (st.src, st.dst)] += n
        shade[("decal", "modulate", "decal alpha", "modulate alpha")[st.shading] if st.textured else "-"] += n
    tot = sum(used.values()) or 1
    pct = lambda c: ", ".join("%s %.0f%%" % (k, 100.0 * v / tot) for k, v in c.most_common(6))
    print("%s (render %d%s): %d TA bytes, triangles opaque %d, punch-through %d, translucent %d; polygons %s, sprites %s; "
          "modifier volume triangles %s; %d states" % (os.path.basename(name), render, ", to a texture" if flag else "", len(ta),
          len(f.lists[0]), len(f.lists[1]), len(f.lists[2]), s["polygons"], s["sprites"], s["modvol_triangles"],
          len(f.states)))
    print("  vertex kinds %s; presort %d, alpha ref %d, fog density %.3g, cull value %.3g" % (
        dict(sorted(s["vertex_kinds"].items())), f.presort, f.alpha_ref, f.fog_density, f.cull_val))
    print("  textures: %s" % pct(tex))
    print("  fog: %s; blend: %s; shading: %s" % (pct(fog), pct(blend), pct(shade)))


if __name__ == "__main__":
    for n in sys.argv[1:] or sys.exit(__doc__):
        census(n)
