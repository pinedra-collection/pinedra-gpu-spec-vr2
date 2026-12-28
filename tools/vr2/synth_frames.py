#!/usr/bin/env python3
"""Frames made here, not saved from a title: the TA parameters, the register block and the texture memory of synthetic
scenes, in the files tools/vr2/tadump.py reads ("PVRD"). Whatever takes a saved frame takes these: sim/vr2_core (make
run FRAME=syn_tex), tools/core/pack_ring_frame.py and run_ring.py, the self-test's packer (selftest_pack.py). No
title's data is in them, so they can go wherever the repository goes.

    synth_frames.py OUTDIR [NAME ...]     writes OUTDIR/tadump_NAME.bin (every syn_ frame without a NAME)
    synth_frames.py OUTDIR --known        the frames the core does not draw as the model does, each for one reason
    synth_frames.py --list                the frames and what each is for

Between them the frames send every parameter of SPEC_VR2 §3 (the fifteen vertex kinds, sprites, modifier volumes, the
header sizes), every texture layout of §5 (twiddled, in rows with and without the stride, VQ, the palettes in the four
entry formats, YUV422, mip levels) at every filter and wrap, the three lists with every depth test, culling mode and
blend factor, fog, the volumes' shading, clipping at the guard band, and both sizes of texture memory. What §7 leaves
out is not sent as something to draw (no vertex fog, no user tile clip in force), and nothing §3 to §6 do not define.

The core draws every syn_ frame as the model does, pixel for pixel. What it does not draw so is kept out of them and
has frames of its own (known_...): a background plane whose corners differ and three texture cases (doc/VR2_RTL.md
section 17).

The lists come in the order of their numbers, punch-through last, as the titles at hand send them (flat, tex, blend,
vol, clip, load, big: in vol the volumes before the punch-through list too), or with punch-through before
translucent (mip, order, fog): the core draws opaque, punch-through, volumes, translucent either way (SPEC_VR2 §6.1).

A frame is the same bytes on every machine: the numbers come from a generator written out here, the textures from a
hash, and nothing is computed with a library's sine or logarithm. A frame stays within what the core holds: at most
2,000 headers that differ from the one before (its state table has room for 2,048, doc/VR2_RTL.md step 6d).
"""
import hashlib
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "model"))
from pinedra.vr2 import ta as TA                                    # noqa: E402
from pinedra.vr2 import texture as T                                # noqa: E402

M64 = (1 << 64) - 1
STRIDE = 5                      # TEXT_CONTROL: rows of 160 texels for the textures that ask for the stride
TEX_FROM = 0x020000             # the textures' first byte in each 8 MB half; the object area lies below
STATES_MAX = 2000
NAN, INF = 0x7FC00000, 0x7F800000


def fw(x):
    """a number's binary32 word (infinite when too big for one)"""
    try:
        return struct.unpack("<I", struct.pack("<f", x))[0]
    except OverflowError:
        return INF | (0x80000000 if x < 0 else 0)


def uvw(u, v):
    """16-bit texture coordinates: the top halves of the two binary32 words"""
    return (fw(u) & 0xFFFF0000) | (fw(v) >> 16)


class Rng:
    """xorshift64*: the same numbers on every Python"""

    def __init__(self, seed):
        self.s = ((seed + 1) * 0x9E3779B97F4A7C15) & M64

    def u64(self):
        s = self.s
        s ^= s >> 12
        s ^= (s << 25) & M64
        s ^= s >> 27
        self.s = s
        return (s * 0x2545F4914F6CDD1D) & M64

    def u32(self):
        return self.u64() >> 32

    def below(self, n):
        return (self.u64() >> 16) % n

    def unit(self):
        return (self.u64() >> 40) / 16777216.0

    def span(self, a, b):
        return a + (b - a) * self.unit()

    def pick(self, seq):
        return seq[self.below(len(seq))]

    def chance(self, p):
        return self.unit() < p

    def depth(self, lo=-6, hi=1):
        """a 1/w spread evenly over the octaves 2^lo to 2^hi"""
        return (1.0 + self.unit()) * 2.0 ** (lo + self.below(hi - lo))


# --- textures -----------------------------------------------------------------------------------------------------

class Tex:
    def __init__(self, fmt, w, h, kind, sel=0):
        self.fmt, self.w, self.h, self.kind, self.sel = fmt, w, h, kind, sel
        self.vq, self.mip = kind in ("vq", "vqmip"), kind in ("mip", "vqmip")
        self.scan, self.stride = kind in ("rows", "stride"), kind == "stride"
        row = STRIDE * 32 if self.stride else w
        if self.vq:
            n = 2048 + (T.mip_offset(w, fmt, True) if self.mip else 0) + (w // 2) * (h // 2)
        elif fmt == 5:
            n = (T.mip_offset(w, fmt, False) if self.mip else 0) + w * h // 2
        elif fmt == 6:
            n = (T.mip_offset(w, fmt, False) if self.mip else 0) + w * h
        elif self.scan:
            n = 2 * ((h - 1) * row + w)
        else:
            n = (T.mip_offset(w, fmt, False) if self.mip else 0) + 2 * w * h
        self.nbytes = n
        self.base = 0
        self.alpha = fmt in (0, 2, 5, 6)

    def tcw(self, upper=0):
        """the texture control word; upper: the address in a 16 MB memory's upper half (bit 20, which 8 MB ignores)"""
        w = (self.mip << 31) | (self.vq << 30) | (self.fmt << 27) | (self.base >> 3) | (upper << 20)
        if self.fmt == 5:
            return w | (self.sel << 21)
        if self.fmt == 6:
            return w | (self.sel << 25)
        return w | (self.scan << 26) | (self.stride << 25)

    def size_bits(self):
        return ((self.w.bit_length() - 4) << 3) | (self.h.bit_length() - 4)


def texture_set():
    """the textures and where they lie, the same in each 8 MB half"""
    t = []
    for fmt, w, h in ((0, 8, 8), (1, 16, 16), (2, 32, 32), (0, 64, 64), (1, 128, 128), (2, 256, 256), (1, 512, 512),
                      (0, 64, 16), (2, 16, 128), (1, 1024, 8), (0, 8, 512), (3, 64, 64), (3, 16, 64), (4, 32, 32)):
        t.append(Tex(fmt, w, h, "tw"))
    for fmt, w in ((0, 64), (1, 128), (2, 256), (1, 8), (0, 16)):
        t.append(Tex(fmt, w, w, "mip"))
    for fmt, w, h in ((0, 64, 64), (1, 128, 32), (2, 32, 64), (3, 128, 64)):
        t.append(Tex(fmt, w, h, "rows"))
    for fmt, w, h in ((1, 128, 64), (0, 256, 16), (3, 64, 32), (2, 8, 8)):         # a row of 160: wider, and narrower
        t.append(Tex(fmt, w, h, "stride"))
    for w, h, sel in ((16, 16, 0), (64, 64, 5), (128, 32, 63), (8, 256, 17)):
        t.append(Tex(5, w, h, "tw", sel))
    t.append(Tex(5, 64, 64, "mip", 40))
    for w, h, sel in ((32, 32, 0), (256, 256, 1), (8, 64, 3)):
        t.append(Tex(6, w, h, "tw", sel))
    t.append(Tex(6, 128, 128, "mip", 2))
    for fmt, w, h in ((0, 32, 32), (1, 128, 128), (2, 64, 64), (1, 1024, 1024), (0, 128, 64), (2, 8, 8)):
        t.append(Tex(fmt, w, h, "vq"))
    for fmt, w in ((1, 256), (2, 64), (0, 8)):
        t.append(Tex(fmt, w, w, "vqmip"))
    at = TEX_FROM
    for x in t:
        x.base = at
        at = (at + x.nbytes + 63) & ~63
    assert at < 0x7F0000
    last = Tex(1, 16, 16, "tw")                     # one that runs past the memory's end and on at its start
    last.base = 0x7FFF00
    return t + [last]


TEXTURES = texture_set()
_MEMORY = {}


def texture_memory(big):
    """the texture memory without a frame's object area: 8 MB, or 16 MB with other texels in the upper half"""
    if big not in _MEMORY:
        size = 0x1000000 if big else 0x800000
        v = bytearray(size)
        for half in range(2 if big else 1):
            for k, t in enumerate(TEXTURES):
                d = hashlib.shake_256(b"pinedra vr2 synthetic texture %d.%d" % (k, half)).digest(t.nbytes)
                a = (half * 0x800000 + t.base) % size
                n = min(len(d), size - a)
                v[a:a + n] = d[:n]
                v[0:len(d) - n] = d[n:]
        _MEMORY[big] = bytes(v)
    return _MEMORY[big]


# --- a frame ------------------------------------------------------------------------------------------------------

FLOATS = (0.0, 1.0, 0.5, 0.25, 0.999, 1e-3, 2.0, -1.0)


class Scene:
    def __init__(self, seed, big=False):
        self.r = Rng(seed)
        self.seed, self.big = seed, big
        self.w = []
        self.face = self.face_ofs = False
        self.last_key, self.changes = None, 0
        self.reg = dict(cull=0.5, bg_depth=1e-4, bg=0xFF203050, fog_col=0x00808890,
                        density=0x8004, alpha_ref=0x80, presort=0, shad=0, pal=3, param_base=0, tag_offset=0,
                        bg_textured=0, shared=0, fog_table="ramp")
        self.odd = False                    # corners and colours that are not numbers (the frame "odd" alone)

    # --- parameters -----------------------------------------------------------------------------------------------
    def end(self):
        self.w += [0] * 8

    def skipped(self):
        """a user tile clip and an object list set: parameters the variant passes over"""
        r = self.r
        self.w += [1 << 29, 0, 0, 0, r.below(40), r.below(15), r.below(40), r.below(15)]
        self.w += [2 << 29, r.u32() & 0xFFFFFC, 0, 0, r.below(40), r.below(15), r.below(40), r.below(15)]

    def colour(self, alpha):
        """a vertex's colour as its kind writes it: (packed word, four floats, intensity)"""
        r = self.r
        a = alpha()
        packed = (a << 24) | (r.u32() & 0xFFFFFF)
        fl = [a / 255.0 if r.chance(0.7) else r.pick(FLOATS)] + \
             [r.pick(FLOATS) if r.chance(0.3) else r.span(-0.3, 1.3) if r.chance(0.3) else r.unit() for _ in range(3)]
        inten = r.pick(FLOATS) if r.chance(0.2) else r.span(-0.2, 1.4) if r.chance(0.3) else r.unit()
        if self.odd and r.chance(0.05):
            fl[r.below(4)] = r.pick((float("nan"), float("inf"), -float("inf"), 1e-42))
            inten = r.pick((float("nan"), float("inf"), 1e-42, -0.0))
        return packed, [fw(x) for x in fl], fw(inten)

    def tsp(self, lst, tex, o):
        r = self.r
        src, dst = o.get("blend") or (r.below(8), r.below(8))
        if lst == 2 and "blend" not in o and r.chance(0.5):
            src, dst = 4, 5                             # the usual one
        fog = o.get("fog", 2)
        if callable(fog):
            fog = fog()
        w = (src << 29) | (dst << 26) | (fog << 22) | (o.get("use_alpha", r.chance(0.8)) << 20)
        if tex is None:
            return w | (r.below(64) if r.chance(0.2) else 0)        # a size without a texture: not read
        pick = lambda name, n: o[name] if name in o else r.below(n)
        w |= (r.chance(0.2) << 19) | (pick("wrap", 16) << 15) | (pick("filter", 4) << 13) | (r.below(16) << 8) | \
             (pick("shading", 4) << 6)
        return w | tex.size_bits()

    def header(self, lst, pcw_low, tex, o, sprite=False):
        """a polygon's or a sprite's first four words; counts the headers the core's state table will hold"""
        r = self.r
        depth = o.get("depth")
        if depth is None:
            depth = r.pick((6, 6, 6, 6, 6, 4, 4, 7, 3, 1, 5, 2, 0)) if lst == 0 else r.below(8)
        cull = o.get("cull", r.pick((0, 0, 0, 1, 2, 3)))
        pcw = ((5 if sprite else 4) << 29) | (lst << 24) | (r.pick((0, 0x80, 0x84, 0x88, 0x8C)) << 16) | pcw_low
        isp = (depth << 29) | (cull << 27) | ((r.chance(0.15) if lst == 0 else r.below(2)) << 26) | ((pcw & 15) << 22)
        tsp = self.tsp(lst, tex, o)
        tcw = tex.tcw(o.get("upper", 0)) if tex is not None else r.u32() if r.chance(0.2) else 0
        key = (lst, (pcw >> 2) & 63, isp >> 26, tsp, tcw if tex is not None else 0)
        if key != self.last_key:
            self.last_key = key
            self.changes += 1
        return [pcw, isp, tsp, tcw]

    def poly(self, lst, pts, tex=None, **o):
        """a polygon: its header and one strip of the corners pts ((x, y, 1/w, u, v) each)"""
        r = self.r
        vol = o.get("vol", 0)
        col = o.get("col")
        if col is None:
            col = r.pick((0, 0, 1, 2, 2, 3))
        if vol and col == 1:
            col = 0
        uv16 = (o.get("uv16", r.chance(0.4)) if tex is not None else 0) & 1
        offset = (o.get("offset", r.chance(0.4)) if tex is not None else 0) & 1
        if vol and col >= 2:
            offset = 0                                  # (a two-set polygon has no face offset colour of its own)
        if col == 3 and (not self.face or (offset and not self.face_ofs)):
            col = 2
        gouraud = o.get("gouraud", r.chance(0.7)) & 1
        low = (o.get("shadow", 0) << 7) | (vol << 6) | (col << 4) | ((tex is not None) << 3) | (offset << 2) | \
              (gouraud << 1) | uv16
        hdr = self.header(lst, low, tex, o)
        alpha = o.get("alpha") or (lambda: r.pick((255, 255, 255, 128, 64, 0, 1, 254, r.below(256))))
        face = [fw(a) for a in ([r.pick((1.0, 0.5, r.unit()))] + [r.unit() for _ in range(3)])]
        face2 = [fw(r.span(-0.2, 1.2)) for _ in range(4)]
        if col == 2 and (vol or offset):
            hdr += [0, 0, 0, 0] + face + face2
            self.face, self.face_ofs = True, self.face_ofs or not vol
        elif col == 2:
            hdr += face
            self.face = True
        else:
            hdr += [r.u32(), r.u32(), 0, 0] if vol else [0, 0, 0, 0]     # (a second set's TSP and TCW: not drawn)
        self.w += hdr
        kind = TA.vertex_kind(hdr[0])
        for k, (x, y, z, u, v) in enumerate(pts):
            head = (7 << 29) | ((k == len(pts) - 1) << 28)
            xyz = [fw(x), fw(y), fw(z)]
            (bp, bf, bi), (op, of, oi) = self.colour(alpha), self.colour(alpha)
            n = r.u32                                   # words the kind does not read
            uv = [uvw(u, v), n()] if uv16 else [fw(u), fw(v)]
            if kind == 0:
                w = [n(), n(), bp, n()]
            elif kind == 1:
                w = bf
            elif kind == 2:
                w = [n(), n(), bi, n()]
            elif kind in (3, 4):
                w = uv + [bp, op]
            elif kind in (5, 6):
                w = uv + [n(), n()] + bf + of
            elif kind in (7, 8):
                w = uv + [bi, oi]
            elif kind == 9:
                w = [bp, n(), n(), n()]
            elif kind == 10:
                w = [bi, n(), n(), n()]
            elif kind in (11, 12):
                w = uv + [bp, op] + [n() for _ in range(8)]
            else:
                w = uv + [bi, oi] + [n() for _ in range(8)]
            assert 4 * (4 + len(w)) == TA.VERTEX_BYTES[kind], kind
            self.w += [head] + xyz + w
        return kind

    def sprite(self, lst, corners, tex=None, **o):
        """a sprite: corners A, B, C as (x, y, 1/w, u, v), D as (x, y)"""
        r = self.r
        offset = (o.get("offset", r.chance(0.3)) if tex is not None else 0) & 1
        low = (o.get("shadow", 0) << 7) | ((tex is not None) << 3) | (offset << 2) | 1
        alpha = o.get("alpha") or (lambda: r.pick((255, 255, 128, 64, r.below(256))))
        self.w += self.header(lst, low, tex, o, sprite=True) + [(alpha() << 24) | (r.u32() & 0xFFFFFF), r.u32(), 0, 0]
        a, b, c, d = corners
        self.w += [(7 << 29) | (1 << 28)] + [fw(q) for p in (a, b, c) for q in p[:3]] + [fw(d[0]), fw(d[1]), r.u32()]
        self.w += [uvw(p[3], p[4]) for p in (a, b, c)]

    def volume_header(self, lst, instr, last, cull=0):
        self.w += [(4 << 29) | (lst << 24) | (last << 6), (instr << 29) | (cull << 27), 0, 0, 0, 0, 0, 0]

    def volume_tri(self, t):
        self.w += [7 << 29] + [fw(q) for p in t for q in p] + [0] * 6

    # --- shapes ---------------------------------------------------------------------------------------------------
    def snap(self, x):
        """most corners where they fall; some on a sixteenth of a pixel, some on a pixel's corner"""
        k = self.r.below(8)
        return float(int(x)) if k == 0 else int(x * 16) / 16.0 if k == 1 else x

    def uv_of(self, tex, dens=None):
        """texture coordinates as a function of the screen position: about dens texels a pixel"""
        r = self.r
        if tex is None:
            return lambda x, y: (0.0, 0.0)
        if dens is None:
            dens = 2.0 ** (r.below(8 if tex.mip else 5) - 2)
        a, b, c, d = (r.span(-1, 1) * dens / tex.w, r.span(-1, 1) * dens / tex.w,
                      r.span(-1, 1) * dens / tex.h, r.span(-1, 1) * dens / tex.h)
        u0, v0 = r.span(-2, 2), r.span(-2, 2)
        return lambda x, y: (u0 + a * x + b * y, v0 + c * x + d * y)

    def strip(self, n, size, tex=None, z=None, spread=0.2, dens=None):
        """n corners winding along a path of steps about size pixels"""
        r = self.r
        x, y = r.span(-30, 670), r.span(-30, 510)
        dx, dy = r.span(-1, 1), r.span(-1, 1)
        z0 = z if z is not None else r.depth(-20, -12) if r.chance(0.04) else r.depth()   # (a few behind the background)
        uv = self.uv_of(tex, dens)
        pts = []
        for k in range(n):
            dx, dy = dx + r.span(-0.5, 0.5), dy + r.span(-0.5, 0.5)
            dx, dy = max(-1.0, min(1.0, dx)), max(-1.0, min(1.0, dy))
            x, y = x + dx * size * 0.6, y + dy * size * 0.6
            s = (0.5 if k & 1 else -0.5) * size * r.span(0.5, 1.0)
            px, py = self.snap(x - dy * s), self.snap(y + dx * s)
            pts.append((px, py, z0 * (1.0 + spread * r.span(-1, 1))) + uv(px, py))
        return pts

    def rect(self, x0, y0, x1, y1, z, tex=None, dens=None, zs=None):
        """four corners of a strip covering a rectangle (zs: each corner's 1/w)"""
        uv = self.uv_of(tex, dens)
        zs = zs or (z, z, z, z)
        return [(x, y, zc) + uv(x, y) for (x, y), zc in zip(((x0, y0), (x1, y0), (x0, y1), (x1, y1)), zs)]

    # --- groups ---------------------------------------------------------------------------------------------------
    def polys(self, lst, n, textures=None, size=(12, 70), verts=(3, 8), share=1, **o):
        """n polygons in list lst; share: how many in a row have one header's words (the state table's room)"""
        r = self.r
        k = 0
        while k < n:
            tex = r.pick(textures) if textures else None
            o2 = dict(o)
            if tex is not None and "upper" not in o:
                o2["upper"] = r.below(2) if self.big or r.chance(0.3) else 0
            run = r.u64()
            for _ in range(min(share, n - k)):
                pts = self.strip(r.below(verts[1] - verts[0] + 1) + verts[0], r.span(*size), tex)
                if share > 1:                           # the header's choices from the run's own numbers, each time
                    keep, self.r = self.r, Rng(0)
                    self.r.s = run | 1
                    self.poly(lst, pts, tex, **o2)
                    self.r = keep
                else:
                    self.poly(lst, pts, tex, **o2)
                k += 1

    def sprites(self, lst, n, textures=None, size=(10, 80), **o):
        r = self.r
        for _ in range(n):
            tex = r.pick(textures) if textures else None
            x, y, w, h = r.span(-20, 620), r.span(-20, 460), r.span(*size), r.span(*size)
            sx, sy = r.span(-0.4, 0.4) * h, r.span(-0.4, 0.4) * w       # a parallelogram
            z = r.depth()
            uv = self.uv_of(tex)
            p = [(self.snap(x), self.snap(y)), (self.snap(x + w), self.snap(y + sy)),
                 (self.snap(x + w + sx), self.snap(y + sy + h)), (self.snap(x + sx), self.snap(y + h))]
            if r.chance(0.3):
                p = [p[0], p[3], p[2], p[1]]            # the other winding
            c = [q + (z * r.span(0.8, 1.2),) + uv(*q) for q in p[:3]]
            self.sprite(lst, c + [p[3]], tex, **o)

    def volumes(self, n, lst=1, size=(40, 260)):
        """n modifier volumes: prisms from a quad at one depth to a moved copy at another, some left open"""
        r = self.r
        for _ in range(n):
            x, y, w, h = r.span(-40, 600), r.span(-40, 440), r.span(*size), r.span(*size)
            z0 = r.depth(-5, 1)
            z1 = z0 * r.span(0.05, 0.7)
            j = lambda: r.span(-0.15, 0.15)
            f = [(x + w * j(), y + h * j()), (x + w * (1 + j()), y + h * j()),
                 (x + w * (1 + j()), y + h * (1 + j())), (x + w * j(), y + h * (1 + j()))]
            mx, my, s = r.span(-30, 30), r.span(-30, 30), r.span(0.7, 1.3)
            cx, cy = x + w / 2, y + h / 2
            b = [(cx + (px - cx) * s + mx, cy + (py - cy) * s + my) for px, py in f]
            F = [p + (z0,) for p in f]
            B = [p + (z1,) for p in b]
            tris = [(F[0], F[1], F[2]), (F[0], F[2], F[3]), (B[0], B[2], B[1]), (B[0], B[3], B[2])]
            for k in range(4):
                m = (k + 1) & 3
                tris += [(F[k], B[m], F[m]), (F[k], B[k], B[m])]
            kind = r.below(10)
            instr = r.pick((1, 1, 1, 2))
            cull = r.pick((0, 0, 0, 0, 0, 1, 2, 3))
            if kind < 5:                                # the volume's triangles under two headers, the last closing it
                cut = r.below(len(tris) - 1) + 1
                self.volume_header(lst, 0, 0, cull)
                for t in tris[:cut]:
                    self.volume_tri(t)
                self.volume_header(lst, instr, 1, cull)
                for t in tris[cut:]:
                    self.volume_tri(t)
            elif kind < 8:                              # under one header
                self.volume_header(lst, instr, 1, cull)
                for t in tris:
                    self.volume_tri(t)
            elif kind == 8:                             # an instruction on a header that is not the last: open
                self.volume_header(lst, instr, 0, cull)
                for t in tris[:6]:
                    self.volume_tri(t)
                self.volume_header(lst, 1, 1, cull)
                for t in tris[6:]:
                    self.volume_tri(t)
            else:                                       # not closed at all: the front face alone
                self.volume_header(lst, instr, 1, cull)
                for t in tris[:2]:
                    self.volume_tri(t)

    # --- the frame's files ------------------------------------------------------------------------------------------
    def registers(self):
        g = self.reg
        r = Rng(self.seed * 7919 + 13)
        regs = bytearray(struct.pack("<2048I", *[r.u32() for _ in range(2048)]))     # what is not read: anything
        pk = lambda o, v: struct.pack_into("<I", regs, o, v & 0xFFFFFFFF)
        pk(TA.PARAM_BASE, g["param_base"])
        pk(TA.REGION_BASE, 0x000400 | (g["param_base"] & 0x800000))
        pk(TA.FPU_PARAM_CFG, 0x0027DF77)
        skip = (3 if g["bg_textured"] else 1)
        pk(TA.ISP_BACKGND_T, (skip << 24) | ((0x100 >> 2) << 3) | g["tag_offset"])
        pk(TA.ISP_BACKGND_D, fw(g["bg_depth"]))
        pk(TA.FPU_SHAD_SCALE, g["shad"])
        pk(TA.FPU_CULL_VAL, fw(g["cull"]))
        pk(TA.ISP_FEED_CFG, 0x00402000 | g["presort"])
        pk(TA.FOG_COL_RAM, g["fog_col"])
        pk(TA.FOG_DENSITY, g["density"])
        pk(TA.TEXT_CONTROL, STRIDE)
        pk(TA.PAL_RAM_CTRL, g["pal"])
        pk(TA.PT_ALPHA_REF, g["alpha_ref"])
        if g["fog_table"] == "ramp":                    # a table as a title sets it: each entry ends where the next starts
            lv = [min(255, (k * k) // 60 + k // 2) for k in range(129)]
            for k in range(128):
                pk(TA.FOG_TABLE + 4 * k, (lv[k] << 8) | lv[k + 1])
        else:                                           # anything: an entry's start and end, 16 bits
            for k in range(128):
                pk(TA.FOG_TABLE + 4 * k, r.u32() & 0xFFFF)
        return bytes(regs)

    def memory(self):
        """the texture memory with the frame's object area: the background plane's polygon and the region array's
        first tile, written through the 32-bit path"""
        g = self.reg
        v = bytearray(texture_memory(self.big))
        mask = len(v) - 1
        r = Rng(self.seed * 104729 + 7)

        def put(a, words):
            for k, w in enumerate(words):
                struct.pack_into("<I", v, TA.map32((a + 4 * k) & mask, mask), w & 0xFFFFFFFF)

        base = (g["param_base"] & 0xF00000) + 0x100
        words = [(g["bg_textured"] << 25) | (7 << 29), r.u32(), r.u32()]
        for k in range(g["tag_offset"] + 3):
            col = r.u32()
            if k >= g["tag_offset"]:
                col = g["bg"][k - g["tag_offset"]] if isinstance(g["bg"], tuple) else g["bg"]
            words += [fw(r.span(0, 640)), fw(r.span(0, 480)), fw(g["bg_depth"])]
            words += [fw(r.unit()), fw(r.unit()), col] if g["bg_textured"] else [col]
        put(base, words)
        # the region array's first tile: its opaque and translucent volume lists the same pointer, or not (§4)
        put(0x000400 | (g["param_base"] & 0x800000),
            [0x80000000, 0x00100000, 0x00104000, 0x00108000, 0x00104000 if g["shared"] else 0x80000000, 0x0010C000])
        return bytes(v)

    def parts(self):
        """the frame: (the TA's parameters, the register block, the texture memory)"""
        assert len(self.w) % 8 == 0
        assert self.changes <= STATES_MAX, "%d headers that differ from the one before" % self.changes
        return struct.pack("<%dI" % len(self.w), *self.w), self.registers(), self.memory()

    def dump(self, number):
        """the frame as a file of tools/vr2/tadump.py"""
        ta, regs, vram = self.parts()
        return struct.pack("<8I", 0x44525650, 1, number, len(ta), len(regs), len(vram), 0, 0) + ta + regs + vram


# --- the frames ---------------------------------------------------------------------------------------------------

def differs(t):
    """why the core does not draw a texture as the model does (the frames of KNOWN show each), or None"""
    if t.fmt == 3 and not t.scan:
        return "twiddled YUV422: the core pairs a texel with the one below it, not the one beside it"
    if t.stride and t.w > STRIDE * 32:
        return "texels past the stride's row: the core reads others than the next row's"
    if t.base + t.nbytes > 0x800000:
        return "a texture past the memory's end: the core reads on, the model starts again at offset 0"
    return None


def of_kind(*kinds, fmt=None):
    return [t for t in TEXTURES if t.kind in kinds and (fmt is None or t.fmt in fmt) and not differs(t)]


PLAIN = of_kind("tw", "rows", "stride", "vq")
MIPPED = of_kind("mip", "vqmip")
WITH_ALPHA = [t for t in TEXTURES if t.alpha and not differs(t)]


def flat(s):
    """untextured polygons of every colour kind, the opaque list's depth tests, culling, the three lists"""
    s.reg.update(cull=0.75, alpha_ref=0x60, bg=0xFF000040)
    s.skipped()
    s.polys(0, 700)
    s.end()
    s.polys(2, 180, size=(20, 90))
    s.end()
    s.polys(4, 120, size=(20, 90))
    s.end()


def tex(s):
    """textures of every format and layout without mip levels, every filter, wrap and shading mode, in the three
    lists; the palette's entries ARGB8888"""
    s.reg.update(pal=3)
    r = s.r
    s.polys(0, 650, PLAIN, size=(16, 90))
    # the stride as a title uses it, a row shorter than the texture's width: the texels within the row
    wide = [t for t in TEXTURES if t.stride and t.w > STRIDE * 32][0]
    for _ in range(24):
        x, y, w, h, z = r.span(0, 540), r.span(0, 400), r.span(30, 120), r.span(20, 80), r.depth()
        u0, u1 = r.span(1, STRIDE * 32 - 2) / wide.w, r.span(1, STRIDE * 32 - 2) / wide.w
        v0, v1 = r.unit(), r.unit()
        s.poly(0, [(x, y, z, u0, v0), (x + w, y, z, u1, v0), (x, y + h, z, u0, v1), (x + w, y + h, z, u1, v1)], wide,
               uv16=0, upper=0)
    s.end()
    s.polys(2, 250, PLAIN, size=(16, 90))
    s.end()
    s.polys(4, 250, WITH_ALPHA, size=(16, 90))
    s.end()


def mip(s):
    """mip levels: polygons running into the distance, every D adjust, the nearest level and the two mixed; the
    palette's entries RGB565"""
    s.reg.update(pal=1, alpha_ref=0x40)
    r = s.r
    for _ in range(12):                                 # planes into the distance: 1/w from far at the top to near
        t = r.pick(MIPPED)
        x0, x1, y0, y1 = r.span(-50, 300), r.span(340, 690), r.span(-20, 300), r.span(320, 500)
        zf, zn = r.depth(-6, -2), r.depth(-2, 1)
        s.poly(0, s.rect(x0, y0, x1, y1, 0, t, dens=2.0 ** (r.below(4)), zs=(zf, zf, zn, zn)), t, depth=6)
    s.polys(0, 250, MIPPED, size=(20, 110))
    s.end()
    s.polys(4, 100, MIPPED, size=(20, 110))
    s.end()
    s.polys(2, 120, MIPPED, size=(20, 110))
    s.end()


def blend(s):
    """the translucent list with every pair of blend factors, sorted per pixel; sprites; the palette's entries
    ARGB4444"""
    s.reg.update(pal=2, alpha_ref=0)
    r = s.r
    s.polys(0, 60, PLAIN, size=(60, 160), depth=6)
    s.sprites(0, 40, PLAIN)
    s.end()
    for k in range(64):                                 # each pair once on a square of its own, then anywhere
        x, y = 8 + 78 * (k & 7), 4 + 59 * (k >> 3)
        t = r.pick(WITH_ALPHA)
        s.poly(2, s.rect(x, y, x + 70, y + 52, r.depth(), t), t, blend=(k >> 3, k & 7))
    s.polys(2, 600, PLAIN + WITH_ALPHA, size=(16, 80))
    s.sprites(2, 120, WITH_ALPHA)
    s.end()
    s.sprites(4, 40, WITH_ALPHA)
    s.end()


def order(s):
    """the translucent list blended in the order sent (ISP_FEED_CFG bit 0), the punch-through threshold high; the
    palette's entries ARGB1555"""
    s.reg.update(pal=0, alpha_ref=0xC0, presort=1)
    s.polys(0, 150, PLAIN, size=(30, 140))
    s.end()
    s.polys(4, 350, WITH_ALPHA, size=(16, 90))
    s.sprites(4, 40)
    s.end()
    s.polys(2, 700, PLAIN + WITH_ALPHA, size=(16, 80))
    s.sprites(2, 60, WITH_ALPHA)
    s.end()


def fog(s):
    """fog from the table and "table 2" in the three lists, with and without the offset colour"""
    s.reg.update(fog_col=0x00A0B0C8, density=0xC003, pal=3)
    r = s.r
    f = lambda: r.pick((0, 0, 0, 3, 2))
    s.polys(0, 500, PLAIN + MIPPED, size=(20, 110), fog=f)
    s.polys(0, 150, None, size=(20, 110), fog=f)
    s.end()
    s.polys(4, 200, WITH_ALPHA, size=(20, 90), fog=f)
    s.end()
    s.polys(2, 250, PLAIN, size=(20, 90), fog=f)
    s.end()


def fog2(s):
    """a fog table of anything, a small density: the table's far entries"""
    s.reg.update(fog_col=0x00FF4020, density=0xFF08, fog_table="any", pal=2)
    r = s.r
    f = lambda: r.pick((0, 0, 3))
    s.polys(0, 450, PLAIN, size=(20, 110), fog=f)
    s.end()
    s.polys(2, 200, None, size=(20, 90), fog=f)
    s.end()


def vol(s):
    """modifier volumes in intensity mode over polygons with and without the Shadow bit, fogged and not; polygons
    with two parameter sets (the first is drawn); the region array sharing the volumes (not drawn)"""
    s.reg.update(shad=0x100 | 0x60, shared=1, fog_col=0x00406080, density=0x8003, pal=3, alpha_ref=0x50)
    r = s.r
    sh = dict(depth=6, cull=0)
    for k in range(260):
        t = r.pick(PLAIN) if r.chance(0.6) else None
        s.poly(0, s.strip(r.below(5) + 3, r.span(40, 150), t, z=r.depth(-4, 1)), t, shadow=r.below(4) > 0,
               fog=r.pick((2, 2, 0, 0, 3)), **sh)
    for k in range(80):                                 # two parameter sets
        t = r.pick(PLAIN) if r.chance(0.6) else None
        s.poly(0, s.strip(r.below(5) + 3, r.span(30, 90), t), t, vol=1, shadow=r.below(2))
    s.end()
    s.volumes(45)
    s.end()
    s.polys(2, 120, PLAIN, size=(30, 100), shadow=1)
    s.end()
    s.volumes(6, lst=3)                                 # volumes of the translucent list's own: counted, not drawn
    s.end()
    s.polys(4, 120, WITH_ALPHA, size=(30, 100), shadow=1, fog=lambda: r.pick((2, 0)))
    s.end()


def clip(s):
    """corners far outside the screen and the guard band, slivers, polygons smaller than a pixel, a high culling
    threshold; the background plane textured (drawn in its colours) with a tag offset"""
    s.reg.update(cull=2.0, bg_textured=1, tag_offset=2, param_base=0x400000, bg=0xFF3030C0)
    r = s.r

    def far_ones(lst, n):                               # a corner or two up to 30,000 pixels away
        for _ in range(n):
            t = r.pick(PLAIN) if r.chance(0.5) else None
            uv = s.uv_of(t, 1.0)
            z = r.depth(-5, 0)
            far = lambda: r.pick((-1, 1)) * r.pick((700.0, 3000.0, 4096.0, 4097.0, 5000.0, 30000.0))
            pts = [(far(), r.span(-200, 700)), (r.span(0, 640), far()), (r.span(0, 640), r.span(0, 480))]
            if r.chance(0.5):
                pts.append((far(), far()))
            s.poly(lst, [p + (z * r.span(0.7, 1.3),) + uv(*p) for p in pts], t, cull=r.pick((0, 0, 1)),
                   alpha=lambda: r.pick((255, 96, 160)))

    far_ones(0, 14)
    s.polys(0, 250, PLAIN, size=(0.3, 3), verts=(3, 12))        # smaller than a pixel
    for k in range(150):                                # slivers
        x, y = r.span(0, 640), r.span(0, 480)
        dx, dy = r.span(-300, 300), r.span(-300, 300)
        z = r.depth()
        s.poly(0, [(x, y, z, 0.0, 0.0), (x + dx, y + dy, z, 0.0, 0.0),
                   (x + dx + r.span(-1, 1), y + dy + r.span(-1, 1), z, 0.0, 0.0)])
    s.end()
    far_ones(2, 8)
    s.end()
    far_ones(4, 6)
    s.end()


def load(s):
    """a full frame: 16,000 small textured triangles in long strips"""
    s.reg.update(pal=3, alpha_ref=0x70)
    busy = [t for t in PLAIN + MIPPED if t.w * t.h >= 1024]
    s.polys(0, 1200, busy, size=(8, 22), verts=(8, 14), share=4)
    s.end()
    s.polys(2, 400, busy, size=(8, 22), verts=(8, 14), share=4, blend=(4, 5))
    s.end()
    s.polys(4, 250, WITH_ALPHA, size=(8, 22), verts=(8, 14), share=4)
    s.end()


def deep(s):
    """translucent layers one over another, many more than the sort buffer's four, over the whole screen and in a
    pile"""
    s.reg.update(pal=3, alpha_ref=0x20)
    r = s.r
    s.polys(0, 80, PLAIN, size=(60, 200), depth=6)
    s.end()
    a = lambda: r.pick((32, 64, 96, 128, 200))
    for k in range(6):                                  # the whole screen, each layer at a depth of its own
        t = r.pick(PLAIN)
        s.poly(2, s.rect(-8, -8, 648, 488, r.depth(-4, 1), t), t, blend=(4, 5), alpha=a, use_alpha=1)
    for k in range(40):                                 # a pile in the middle
        t = r.pick(PLAIN + WITH_ALPHA) if r.chance(0.7) else None
        x, y = r.span(180, 300), r.span(120, 220)
        s.poly(2, s.rect(x, y, x + r.span(60, 200), y + r.span(60, 160), r.depth(-4, 1), t), t,
               blend=r.pick(((4, 5), (4, 1), (1, 1), (2, 0))), alpha=a, use_alpha=1)
    s.polys(2, 250, PLAIN, size=(20, 90))
    s.end()


def big(s):
    """a NAOMI board's 16 MB of texture memory: textures in both halves, the background plane in the upper one"""
    s.reg.update(pal=3, param_base=0xC00000, bg=0xFF500000)
    s.polys(0, 500, PLAIN + MIPPED, size=(16, 100))
    s.end()
    s.polys(2, 200, PLAIN, size=(16, 90))
    s.end()
    s.polys(4, 150, WITH_ALPHA, size=(16, 90))
    s.end()


def odd(s):
    """what a title should not send and the specification still answers: corners and colours that are not numbers
    or too small to be one (taken as 0), corners 2^64 pixels away and farther (not drawn), 1/w of 0 and below (not
    drawn), triangles without area, strips cut short, a list opened twice, a sprite whose corners lie on a line,
    volumes without intensity mode. An infinite 1/w or texture coordinate is not among them: nothing says what it
    draws"""
    s.reg.update(pal=3, shad=0x60, cull=0.0)
    s.odd = True
    r = s.r
    nan, inf = float("nan"), float("inf")
    bad_xy = (nan, inf, -inf, 2.0 ** 64, -2.0 ** 64, 1.8e19, 1e30, 1e-42)
    bad_w = (nan, 0.0, -0.0, -1.0, -1e-3, 1e-40, -inf)
    bad_uv = (nan, 1e-42, -1e-42, 65536.0, -65536.0)

    def spoil(pts, what, values):
        k = r.below(len(pts))
        p = list(pts[k])
        p[what] = r.pick(values)
        pts[k] = tuple(p)
        return pts

    for k in range(240):
        t = r.pick(PLAIN) if r.chance(0.6) else None
        pts = s.strip(r.below(6) + 3, r.span(20, 90), t)
        what = r.below(8)
        if what < 2:
            pts = spoil(pts, what, bad_xy)
        elif what < 4:
            pts = spoil(pts, 2, bad_w)
        elif what == 4 and t is not None:
            pts = spoil(pts, 3 + r.below(2), bad_uv)
        elif what == 5:
            pts[1] = pts[0]                             # no area
        s.poly(r.pick((0, 0, 0, 2, 4)) if k > 200 else 0, pts, t)
        if k in (200, 215, 230):                        # a list ended and opened again, whatever the next header says
            s.end()
    s.end()
    # strips that end before a triangle, and one cut by the next header: its words go in without an end of strip
    for n in (1, 2):
        s.poly(0, s.strip(n, 40))
    s.poly(0, s.strip(5, 60))
    s.w[-8] &= ~(1 << 28)
    s.poly(0, s.strip(4, 60))
    s.end()
    for k in range(40):                                 # sprites: corners on a line, a corner not a number
        x, y, z = r.span(0, 600), r.span(0, 440), r.depth()
        c = [(x, y, z, 0.0, 0.0), (x + 30, y + 10, z, 1.0, 0.0), (x + 60, y + 20, z, 1.0, 1.0), (x + 5, y + 50)]
        if k & 1:
            c = [(x, y, z, 0.0, 0.0), (x + 40, y, z, 1.0, 0.0), (x + 40, y + 30, z, 1.0, 1.0), (x, y + 30)]
            j = r.below(3)
            p = list(c[j])
            q = r.below(3)
            p[q] = r.pick(bad_w if q == 2 else bad_xy)
            c[j] = tuple(p)
        s.sprite(r.pick((0, 2)) if k < 20 else 0, c, r.pick(PLAIN) if r.chance(0.5) else None)
        if k == 19:
            s.end()
    s.end()
    s.volumes(12)                                       # FPU_SHAD_SCALE without bit 8: nothing is shaded
    s.end()


FRAMES = [("flat", flat, {}), ("tex", tex, {}), ("mip", mip, {}), ("blend", blend, {}), ("order", order, {}),
          ("fog", fog, {}), ("fog2", fog2, {}), ("vol", vol, {}), ("clip", clip, {}), ("load", load, {}),
          ("deep", deep, {}), ("big", big, dict(big=True)), ("odd", odd, {})]


# --- what the core does not draw as the specification has it (doc/VR2_RTL.md section 17) --------------------------
# Frames for the day each is built: the model's picture of them is the specification's, the core's is not.

def known_plane(s):
    """a background plane whose corners differ in colour: the core fills it with the first corner's (SPEC_VR2 §6.2
    has the gradient; doc/VR2_RTL.md R4)"""
    s.reg.update(bg=(0xFF000040, 0xFF400000, 0xFF004000))
    s.polys(0, 200)
    s.end()


def known_textures(s):
    """textures the core reads otherwise than the model: twiddled YUV422, texels past the stride's row, a texture
    past the memory's end"""
    s.reg.update(pal=3)
    s.polys(0, 300, [t for t in TEXTURES if differs(t)], size=(20, 110), depth=6, cull=0)
    s.end()


KNOWN = [("plane", known_plane, {}), ("textures", known_textures, {})]
NAMES = ["syn_" + f[0] for f in FRAMES]


def build(name):
    """the frame's dump (a PVRD file's bytes) and its Scene; name: syn_... or known_..."""
    group = KNOWN if name.startswith("known_") else FRAMES
    k = [f[0] for f in group].index(name.split("_", 1)[1])
    _, fn, kw = group[k]
    s = Scene((2000 if group is KNOWN else 1000) + k, **kw)
    fn(s)
    return s.dump(k), s


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    if sys.argv[1] == "--list":
        for pre, group in (("syn_", FRAMES), ("known_", KNOWN)):
            for name, fn, _ in group:
                print("%-15s %s" % (pre + name, " ".join(fn.__doc__.split())))
        return 0
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    names = sys.argv[2:] or NAMES
    if names == ["--known"]:
        names = ["known_" + f[0] for f in KNOWN]
    for name in names:
        d, s = build(name)
        path = os.path.join(out, "tadump_%s.bin" % name)
        open(path, "wb").write(d)
        print("%s: %d TA bytes, %d headers that differ from the one before" % (path, 4 * len(s.w), s.changes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
