#!/usr/bin/env python3
"""Frames of gibletto's NAOMI/Dreamcast ports as their renderer receives them (2026-12-01, for a PowerVR2
variant of Pinedra, doc/VR2_VARIANT.md).

    rdframe.py FILE [FILE ...]        a summary of each frame

The ports save a frame with MVC2_RDSAVE / CVS2_RDSAVE (with MVC2_SHOT / CVS2_SHOT on the MiSTer, whose frames
of a shot also go through the port's software renderer). The file, as the 32-bit ARM writes it:
"RDF1", the three lists' triangle counts (opaque, punch-through, translucent), the number of states, the
triangles (88 bytes: state index u16, two bytes of hints, three vertices of x, y, 1/w, u, v as floats and a
base and an offset colour as ARGB words), the background's three vertices, the fog (128-entry table, colour,
density), the palette (1024 ARGB words), each state (24 bytes, then the index of its texture or -1), the
number of textures and each texture (width, height, format, levels, then its texels and mip levels:
untwiddled, a byte a texel for the palette formats, two bytes for the others)."""
import struct, sys
from collections import Counter

LISTS = ("opaque", "punch-through", "translucent")
FORMATS = {0: "ARGB1555", 1: "RGB565", 2: "ARGB4444", 5: "PAL4", 6: "PAL8"}
SHADING = ("decal", "modulate", "decal alpha", "modulate alpha")
DEPTH = ("never", "less", "equal", "lequal", "greater", "notequal", "gequal", "always")
BLEND = ("0", "1", "other", "1-other", "sa", "1-sa", "da", "1-da")
STATE_FIELDS = ("list", "depth", "zwrite", "src", "dst", "shading", "use_alpha", "tex_alpha", "bilinear", "offset",
                "flat", "fog", "uv_mode", "mip_d", "cull", "origin")

class Frame:
    pass

def load(name):
    b = open(name, "rb").read()
    if b[:4] != b"RDF1":
        raise ValueError("%s: not a saved frame" % name)
    f = Frame()
    f.ntris = struct.unpack_from("<3i", b, 4)
    f.nstates, = struct.unpack_from("<i", b, 16)
    o = 20
    f.tris = []
    for lst in range(3):
        tl = []
        for _ in range(f.ntris[lst]):
            st, share, stays = struct.unpack_from("<HBB", b, o)
            vs = [struct.unpack_from("<5f2I", b, o + 4 + 28 * k) for k in range(3)]
            tl.append((st, vs))
            o += 88
        f.tris.append(tl)
    f.background = [struct.unpack_from("<5f2I", b, o + 28 * k) for k in range(3)]
    o += 84
    f.fog_table = struct.unpack_from("<128f", b, o)
    f.fog_color, f.fog_density = struct.unpack_from("<If", b, o + 512)
    o += 520
    f.palette = struct.unpack_from("<1024I", b, o)
    o += 4096
    f.states = []
    for _ in range(f.nstates):
        v = struct.unpack_from("<16B", b, o)
        s = dict(zip(STATE_FIELDS, v))
        s["palette"], = struct.unpack_from("<H", b, o + 20)
        s["tex"], = struct.unpack_from("<i", b, o + 24)
        f.states.append(s)
        o += 28
    ntex, = struct.unpack_from("<i", b, o)
    o += 4
    f.textures = []
    for _ in range(ntex):
        w, h, fmt, levels = struct.unpack_from("<4i", b, o)
        o += 16
        bpt = 1 if fmt in (5, 6) else 2
        mips = []
        for k in range(levels + 1):
            n = max(w >> k, 1) * max(h >> k, 1) * bpt
            mips.append(b[o:o + n])
            o += n
        f.textures.append((w, h, fmt, mips))
    if o != len(b):
        raise ValueError("%s: %d bytes read of %d" % (name, o, len(b)))
    return f

def area(vs, w=640, h=480):
    """the triangle's area on the screen, in pixels (clipped to it)"""
    poly = [(v[0], v[1]) for v in vs]
    for axis, lim, keep_below in ((0, 0, False), (0, w, True), (1, 0, False), (1, h, True)):
        out = []
        for i in range(len(poly)):
            a, b = poly[i - 1], poly[i]
            ina = a[axis] <= lim if keep_below else a[axis] >= lim
            inb = b[axis] <= lim if keep_below else b[axis] >= lim
            if ina != inb:
                t = (lim - a[axis]) / (b[axis] - a[axis])
                out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
            if inb:
                out.append(b)
        poly = out
        if not poly:
            return 0.0
    return abs(sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(len(poly)))) / 2

def summary(name):
    f = load(name)
    tot = sum(f.ntris)
    print("%s: %d triangles (%s), %d states, %d textures" % (
        name, tot, ", ".join("%s %d" % (LISTS[i], f.ntris[i]) for i in range(3)), f.nstates, len(f.textures)))
    print("  as handed over: %.0f KB of triangles (88 bytes each), %d KB of texels" % (
        tot * 88 / 1024, sum(len(m) for t in f.textures for m in t[3]) // 1024))
    for i in range(3):
        if not f.tris[i]:
            continue
        a = sum(area(vs) for _, vs in f.tris[i])
        flat_z = sum(1 for _, vs in f.tris[i] if vs[0][2] == vs[1][2] == vs[2][2])
        print("  %-13s pixels %.2f screens (640x480), one depth per triangle %.0f %%" % (
            LISTS[i], a / (640 * 480), 100.0 * flat_z / len(f.tris[i])))
    used = Counter(st for tl in f.tris for st, _ in tl)
    c = {k: Counter() for k in ("shading", "blend", "depth", "fmt", "misc")}
    for st, n in used.items():
        s = f.states[st]
        tex = f.textures[s["tex"]] if s["tex"] >= 0 else None
        c["shading"][SHADING[s["shading"]] if tex else "no texture"] += n
        c["blend"]["%s,%s" % (BLEND[s["src"]], BLEND[s["dst"]])] += n
        c["depth"][DEPTH[s["depth"]] + ("" if s["zwrite"] else " (no write)")] += n
        c["fmt"][FORMATS.get(tex[2], str(tex[2])) if tex else "-"] += n
        for k in ("offset", "fog", "flat", "bilinear"):
            if k == "fog" and s[k] != 2 or k != "fog" and s[k]:
                c["misc"][k if k != "fog" else "fog " + ("table", "vertex", "", "table 2")[s[k]]] += n
        if s["uv_mode"]:
            c["misc"]["clamp/flip"] += n
    for k, title in (("shading", "shading"), ("blend", "blend (src,dst)"), ("depth", "depth"), ("fmt", "texture"),
                     ("misc", "also")):
        print("  %-15s %s" % (title, ", ".join("%s %.0f %%" % (n, 100.0 * v / tot) for n, v in c[k].most_common(6))))

if __name__ == "__main__":
    for n in sys.argv[1:] or sys.exit(__doc__):
        summary(n)


def to_frame(f):
    """A saved frame as the input of the variant's model (model/pinedra/vr2/frame.py)."""
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "model"))
    from pinedra.vr2 import frame as P

    def vert(v):
        x, y, z, u, vv, base, offs = v
        return P.Vertex(x, y, z, u, vv, base, offs)

    states = [P.State(depth=s["depth"], zwrite=s["zwrite"], src=s["src"], dst=s["dst"], shading=s["shading"],
                      use_alpha=s["use_alpha"], tex_alpha=s["tex_alpha"], bilinear=s["bilinear"], offset=s["offset"],
                      flat=s["flat"], fog=s["fog"], uv_mode=s["uv_mode"], mip_d=s["mip_d"], cull=s["cull"],
                      tex=s["tex"], palette=s["palette"]) for s in f.states]
    lists = [[(st, tuple(vert(v) for v in vs)) for st, vs in tl] for tl in f.tris]
    textures = [P.Texture(w, h, fmt, list(m)) for w, h, fmt, m in f.textures]
    return P.Frame(lists=lists, states=states, textures=textures, background=tuple(vert(v) for v in f.background),
                   fog_table=f.fog_table, fog_color=f.fog_color, fog_density=f.fog_density, palette=f.palette)
