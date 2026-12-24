"""A frame drawn by Pinedra GPU SPEC VR2 (doc/SPEC_VR2.md, doc/VR2_VARIANT.md).

The variant's front end is this file: the command processor's packets (§2), the lists in their order with the
background plane (§7.1), culling (§7.2), clipping to the guard band (§7.3), the triangles handed to Pinedra's
setup (§7.4), fog at the vertices (§7.5), depth as 1/w (§7.6), the shading modes as combiner settings (§7.7),
the lists' depth tests, punch-through and blending (§7.8), and the translucent list sorted per pixel in a buffer
of four fragments (§7.9). From Pinedra unchanged: setup, coverage, interpolation and perspective division, the
combiner, lerp8, blending.

Options select the spec's behaviour (the default) or the PowerVR2's own rules as the ports' software renderer
follows them (EXACT: colours perspective-correct, the fog table at every pixel, translucency sorted without a
bound) and other ways, for the comparisons in tools/vr2/. They also count the walker's work per tile and
estimate the sorting designs' clocks (clock_estimates)."""

import bisect
import math
import struct
from dataclasses import dataclass

from .. import f32 as F
from ..fixed import quantize
from ..memory import Memory
from ..setup import setup_triangle, plane_f32, make_plane, Plane, FRAC_T, FRAC_A, A_SLOPE_BITS
from ..interp import eval_w, eval_t, reciprocal, perspective_divide, perspective_divide_c, color_a
from ..texture import lod_lambda
from ..texenv import texenv_combine, lerp8, compare
from ..tilebuf import blend as pinedra_blend
from ..state import RESET_VALUES, NUM_REGS, StateSnapshot, FramebufferConfig, BLEND
from ..commands import OP_NOP, OP_FRAME_END, OP_FENCE, OP_SET_FB, PACKET_WORDS
from . import frame as P
from . import texture as T
from .lists import read_frame, OP_VR2_FRAME, OP_VR2_TA_FRAME

GUARD = F.f32(4096.0)
FAR = 2.0 ** 64                 # a corner this far or farther: the triangle is not drawn (SPEC_VR2 PV16)
TINY = F.f32(0.02)


@dataclass
class Options:
    persp_color: bool = False   # spec (PV3, 2026-12-02): screen-linear (Pinedra's D28); True: colours
                                # perspective-correct, the PowerVR2's (built and measured: it does not fit the chip)
    offset: bool = True         # False: the offset colour dropped
    fog: str = "vertex"         # spec: the table at the vertices (§7.5); "pixel": at every pixel (the PowerVR2's); "off"
    sort: str = "buffer"        # spec: per pixel in a buffer of `layers` (§7.9); "pixel": per pixel without a bound;
                                # "triangle": by one key a triangle (the sum of its corners' 1/w); "order": as sent
    layers: int = 4
    clocks: bool = False        # count the walker's work per tile (statistics, clock_estimates())
    smooth: bool = False        # measurements only: the Gouraud bit ignored, every polygon smooth (as Crazy Taxi's port)
    volumes: bool = True        # False: the modifier volumes not drawn (the RTL's bring-up, doc/VR2_RTL.md step 7)
    shared_volumes: bool = False    # spec (PV11): the opaque volumes do not shade the translucent list; True: they do
                                    # where the region array shares them, each fragment at its own depth (the chip's)


EXACT = dict(persp_color=True, fog="pixel", sort="pixel")


# --- the combiner registers for the shading modes (SPEC §9.9.2's encoding; SPEC_VR2 §7.7) -------------------
# sources: 0 texel, 1 constant, 2 primary (the vertex colour), 3 previous; operands: 0 colour, 2 alpha

def _comb(func, s0=0, s1=0, s2=0, o0=0, o1=0, o2=0):
    return func | (s0 << 8) | (s1 << 10) | (s2 << 12) | (o0 << 16) | (o1 << 18) | (o2 << 20)


REPLACE, MOD, ADD, INTERP = 0, 1, 2, 4
SHADING = {     # (rgb, alpha)
    P.DECAL: (_comb(REPLACE, 0), _comb(REPLACE, 0)),
    P.MODULATE: (_comb(MOD, 0, 2), _comb(REPLACE, 0)),
    P.DECAL_ALPHA: (_comb(INTERP, 0, 2, 0, 0, 0, 2), _comb(REPLACE, 2)),
    P.MODULATE_ALPHA: (_comb(MOD, 0, 2), _comb(MOD, 0, 2)),
}
OFFSET_STAGE = (_comb(ADD, 3, 0), _comb(REPLACE, 3))     # previous + the offset colour (in the texel's place)

# the PowerVR2's blend factors as Pinedra's (SPEC §9.10.5; SPEC_VR2 §7.8)
SRC_FACTOR = {P.ZERO: 0, P.ONE: 1, P.OTHER: 4, P.INV_OTHER: 5, P.SRC_ALPHA: 6, P.INV_SRC_ALPHA: 7,
              P.DST_ALPHA: 8, P.INV_DST_ALPHA: 9}
DST_FACTOR = {P.ZERO: 0, P.ONE: 1, P.OTHER: 2, P.INV_OTHER: 3, P.SRC_ALPHA: 6, P.INV_SRC_ALPHA: 7,
              P.DST_ALPHA: 8, P.INV_DST_ALPHA: 9}


def blend_state(st):
    regs = [RESET_VALUES.get(i, 0) for i in range(NUM_REGS)]
    regs[BLEND] = 1 | (SRC_FACTOR[st.src] << 1) | (DST_FACTOR[st.dst] << 5)
    return StateSnapshot(regs, (None, None), None)


def r5(z):
    """SPEC_VR2 §6.7 (R5): a positive depth as the tile buffer holds it, binary32's 8 exponent and the first 16
    fraction bits of the exact value, rounded down; 0 below 2^-126, the largest code (254, 0xFFFF) from 2^128 on"""
    if not z > 0:
        return 0.0
    m, e = math.frexp(z)                                # z = m 2^e, 1/2 <= m < 1; binary32's exponent e + 126
    if e + 126 <= 0:
        return 0.0
    if e + 126 >= 255:
        return math.ldexp(0x1FFFF, 111)
    return math.ldexp(math.floor(m * 131072.0), e - 17)


def _chan(x):
    """a clipped corner's colour channel: rounded to the nearest integer (ties to even) and clamped to 0-255; infinities
    saturate, NaN counts as below 0 (the front end's conversion, tools/vr2/fe_ucode.py cvt and CLAMP)"""
    return 0 if not x > 0 else 255 if x >= 255 else round(x)


def argb(word):
    return ((word >> 16) & 255, (word >> 8) & 255, word & 255, word >> 24)


def shadow_scaled(c, k, fogc, share):
    """SPEC_VR2 §6.11: a pixel's colour c (r, g, b, a) in a modifier volume, with the fog's share of it (0 to 127): what
    the fog put in stays, the rest is scaled by k / 256."""
    b = (share << 1) | (share >> 6)
    return tuple((c[i] * k + ((fogc[i] * (256 - k) + 128) >> 8) * b + 128) >> 8 for i in range(3)) + (c[3],)


def fog_amount(table, density, rhw):
    """SPEC_VR2 §7.5: the fog table at 1/w, 0 to 255, in integers from q's binary32 encoding."""
    q = F.mul(F.f32(density), F.f32(rhw))
    if not q >= 1.0:
        q = 1.0
    if q >= 256.0:
        return table[127]
    bits = struct.unpack("<I", struct.pack("<f", q))[0]
    e = (bits >> 23) - 127
    i = 16 * e + ((bits >> 19) & 15)
    if i >= 127:
        return table[127]
    r = bits & 0x7FFFF
    return (table[i] * (1 << 19) + (table[i + 1] - table[i]) * r + (1 << 18)) >> 19


def fog_amount_pairs(table, density, rhw):
    """The PowerVR2's fog table (FOG_TABLE: 128 words, bits 15-8 an entry's start, 7-0 its end) at 1/w, 0 to 255: the
    entry from q = density x 1/w's exponent and top four mantissa bits, its start and end mixed by the 19 bits below"""
    q = F.mul(F.f32(density), F.f32(rhw))
    if not q >= 1.0:
        q = 1.0
    if q >= 256.0:
        q = 255.99998474121094
    bits = struct.unpack("<I", struct.pack("<f", q))[0]
    i = 16 * ((bits >> 23) - 127) + ((bits >> 19) & 15)
    r = bits & 0x7FFFF
    hi, lo = (table[i] >> 8) & 255, table[i] & 255
    return (hi * ((1 << 19) - r) + lo * r + (1 << 18)) >> 19


def fog_value_exact(table, density, z):
    """The PowerVR2's table at a pixel's 1/w as the ports' software renderer computes it, 0 to 1 (Options.fog
    "pixel")."""
    q = density * z
    q = 1.0 if not q >= 1.0 else min(q, 255.9999)
    m, e = math.frexp(q)
    pos = (m * 2.0 - 1.0) * 16.0 + (e - 1) * 16
    i = int(pos)
    if i >= 127:
        return table[127] / 255.0
    return (table[i] + (table[i + 1] - table[i]) * (pos - i)) / 255.0


# --- culling and clipping in binary32 (§7.2, §7.3) ------------------------------------------------------------

TA_LIST = {P.OPAQUE: 0, P.PUNCH: 4, P.TRANS: 2}


def _bits(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def area2(a, b, c):
    return F.sub(F.mul(F.sub(b.x, a.x), F.sub(c.y, a.y)), F.mul(F.sub(b.y, a.y), F.sub(c.x, a.x)))


def clip_polygon(pts, n_lin):
    """pts: lists whose first n_lin entries (x, y, then attributes linear on the screen) are interpolated; the
    rest of a new corner is None. Clipped to +-GUARD on x, then y."""
    for axis, lim, below in ((0, -GUARD, False), (0, GUARD, True), (1, -GUARD, False), (1, GUARD, True)):
        out = []
        n = len(pts)
        for i in range(n):
            a, b = pts[i - 1], pts[i]
            ina = a[axis] <= lim if below else a[axis] >= lim
            inb = b[axis] <= lim if below else b[axis] >= lim
            if ina != inb:
                t = F.div(F.sub(lim, a[axis]), F.sub(b[axis], a[axis]))
                new = [F.add(av, F.mul(t, F.sub(bv, av))) for av, bv in zip(a[:n_lin], b[:n_lin])]
                out.append(new + [None] * (len(a) - n_lin))
            if inb:
                out.append(b)
        pts = out
        if len(pts) < 3:
            return []
    return pts


class Renderer:
    """A frame from the core's memory: Renderer(mem, header address, width, height).render() gives its rows of
    0xAARRGGBB words."""

    def __init__(self, mem, hdr, width, height, opts=None, frame=None, field=None):
        self.mem = mem
        self.field = field                                  # None: the whole frame; 0, 1: its even or odd lines (§6.13)
        self.f = frame if frame is not None else read_frame(mem, hdr)
        self.native = hasattr(self.f, "text_control")      # a frame from the command words: textures as the chip's
        self.vram16 = memoryview(mem.data).cast("H") if self.native else None
        self.pairs = getattr(self.f, "fog_kind", "") == "pairs"
        self.alpha_ref = getattr(self.f, "alpha_ref", 128)
        self.tiny = F.f32(getattr(self.f, "cull_val", 0.02))
        self.o = opts or Options()
        self.W, self.H = width, height
        self.snap = StateSnapshot([RESET_VALUES.get(i, 0) for i in range(NUM_REGS)], (None, None),
                                  FramebufferConfig(0, width, height, width * 4))
        self.fog_on = any(self.f.fog_table)
        self.stats = {"triangles": 0, "culled": 0, "clipped": 0, "pixels": 0, "fragments": 0, "max_layers": 0,
                      "overflow": 0, "volume_triangles": 0, "volume_pixels": 0, "shadowed": 0}
        self.walk = {} if self.o.clocks else None
        # the front end's output, for the RTL's bench (doc/VR2_RTL.md §6 step 1): fe_trace("DRAW", (TA list, PCW, ISP,
        # TSP, TCW, then per corner x and y in S14.8, 1/w, u, v as binary32 words, base and offset ARGB, fog))
        self.fe_trace = None

    # --- the frame (§7.1) -----------------------------------------------------------------------------------
    def render(self):
        f, W, H = self.f, self.W, self.H
        self.color, self.depth = self.background()
        sort = "order" if f.presort else self.o.sort
        self.frags = {} if sort in ("pixel", "buffer") else None
        self.limit = self.o.layers if sort == "buffer" else None
        # the polygons whose pixels a modifier volume can change (the PCW's Shadow bit, bit 7): per pixel, of the opaque
        # and punch-through surface on top
        self.shadowable = bytearray(W * H) if self.native else None
        self.fogshare = bytearray(W * H) if self.native else None       # §6.11: the fog's share of the pixel, 7 bits
        self.volumes = None
        for lst in (P.OPAQUE, P.PUNCH, P.TRANS):
            if lst == P.TRANS and self.native and f.modvols[0] and self.o.volumes:
                self.modifier_volumes(f.modvols[0])
            tris = list(enumerate(f.lists[lst]))
            if lst == P.TRANS and sort == "triangle":
                tris.sort(key=lambda it: sum(v.rhw for v in it[1][1]))      # far (small 1/w) first, stable
            for order, (st_index, verts) in tris:
                self.triangle(lst, order, f.states[st_index], verts)
        if self.frags is not None:
            for at, fl in self.frags.items():
                c = self.color[at]
                for _, _, col, bstate in fl:
                    c = pinedra_blend(bstate, col, c)
                self.color[at] = c
                self.stats["max_layers"] = max(self.stats["max_layers"], len(fl))
        return [[(a << 24) | (r << 16) | (g << 8) | b for r, g, b, a in self.color[y * W:(y + 1) * W]]
                for y in range(H)]

    def field_y(self, y):
        """a corner's y in S14.8 as the frame's, for a field (§6.13): half of it, rounded down, and a quarter of a
        line up or down, so that the field's line n is sampled where the frame's line 2n (2n + 1) is"""
        return y if self.field is None else (y >> 1) + (64 if self.field == 0 else -64)

    def background(self):
        a, b, c = self.f.background
        W, H = self.W, self.H
        if a.base == b.base == c.base and a.rhw == b.rhw == c.rhw:
            return [argb(a.base)] * (W * H), [r5(a.rhw)] * (W * H)
        ar = (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)
        ca, cb, cc = argb(a.base), argb(b.base), argb(c.base)
        color, depth = [], []
        for y in range(H):
            for x in range(W):
                px, py = x + 0.5, y + 0.5
                if self.field is not None:
                    py = 2 * y + self.field + 0.5           # the frame's line the field's line is
                if ar != 0:
                    w0 = ((c.x - b.x) * (py - b.y) - (c.y - b.y) * (px - b.x)) / ar
                    w1 = ((a.x - c.x) * (py - c.y) - (a.y - c.y) * (px - c.x)) / ar
                else:
                    w0, w1 = 1.0, 0.0
                w2 = 1 - w0 - w1
                color.append(tuple(min(255, max(0, int(w0 * ca[k] + w1 * cb[k] + w2 * cc[k] + 0.5))) for k in range(4)))
                depth.append(r5(w0 * a.rhw + w1 * b.rhw + w2 * c.rhw))
        return color, depth

    # --- one triangle as sent: culling, clipping, the fan (§7.2, §7.3) ------------------------------------
    def triangle(self, lst, order, st, verts):
        self.stats["triangles"] += 1
        # the corners' values as binary32 by Pinedra's rules (SPEC §2): subnormals and NaN as +0 (SPEC_VR2 PV15)
        verts = tuple(P.Vertex(F.f32(v.x), F.f32(v.y), F.f32(v.rhw), F.f32(v.u), F.f32(v.v), v.base, v.offset)
                      for v in verts)
        ar = area2(*verts)
        if ar == 0 or ar != ar or (st.cull and abs(ar) < self.tiny) or (st.cull == 2 and ar < 0) or \
                (st.cull == 3 and ar > 0) or any(abs(v.x) >= FAR or abs(v.y) >= FAR for v in verts):   # PV16
            self.stats["culled"] += 1
            return
        flat = (st.flat and not self.o.smooth) or (verts[0].base == verts[1].base == verts[2].base and
                           verts[0].offset == verts[1].offset == verts[2].offset)
        persp = self.o.persp_color
        # a corner: x, y and what is linear on the screen (1/w, u/w, v/w, the 8 colour channels, times 1/w when
        # perspective-correct), then the corner's own u, v and colours (None for a corner the clipping makes)
        def corner(v):
            ch = argb(v.base) + argb(v.offset)
            lin = [(F.mul(F.f32(float(c)), v.rhw) if persp else float(c)) for c in ch]
            return [v.x, v.y, v.rhw, F.mul(v.u, v.rhw), F.mul(v.v, v.rhw)] + lin + [v.u, v.v, ch]
        pts = [corner(v) for v in verts]
        if any(not (-GUARD <= p[0] <= GUARD and -GUARD <= p[1] <= GUARD) for p in pts):
            self.stats["clipped"] += 1
            pts = clip_polygon(pts, 13)
        flat_ch = argb(verts[2].base) + argb(verts[2].offset) if flat else None
        for i in range(1, len(pts) - 1):
            self.draw(lst, order, st, (pts[0], pts[i], pts[i + 1]), flat_ch)

    # --- to Pinedra's triangle and its setup (§7.4, §7.5) -------------------------------------------------
    def draw(self, lst, order, st, pts, flat_ch):
        persp = self.o.persp_color
        f = self.f
        mv = []
        for p in pts:
            rhw = p[2]
            if not rhw > 0:
                return
            if p[13] is not None:                       # a corner as sent
                u, v, ch = p[13], p[14], p[15]
            else:                                       # a corner the clipping made
                u, v = F.div(p[3], rhw), F.div(p[4], rhw)
                ch = tuple(_chan(F.div(c, rhw) if persp else c) for c in p[5:13])
            if flat_ch is not None:
                ch = flat_ch
            fog = 0
            if self.o.fog == "vertex" and st.fog in (P.FOG_TABLE, P.FOG_TABLE2):
                fog = (fog_amount_pairs if self.pairs else fog_amount)(f.fog_table, f.fog_density, rhw)
            mv.append({"x": round(p[0] * 256), "y": round(p[1] * 256), "z": 0, "rhw": F.f32(rhw),
                       "fog": 255 - fog, "r": ch[0], "g": ch[1], "b": ch[2], "a": ch[3],
                       "s": (F.f32(u), 0.0), "t": (F.f32(v), 0.0), "ch": ch})
        if self.fe_trace is not None:
            words = []
            for m in mv:
                ch = m["ch"]
                words += [m["x"] & 0xFFFFFFFF, m["y"] & 0xFFFFFFFF, _bits(m["rhw"]), _bits(m["s"][0]), _bits(m["t"][0]),
                          (ch[3] << 24) | (ch[0] << 16) | (ch[1] << 8) | ch[2],
                          (ch[7] << 24) | (ch[4] << 16) | (ch[5] << 8) | ch[6], m["fog"]]
            self.fe_trace("DRAW", (TA_LIST[lst], st.pcw, st.isp, st.tsp, st.tcw) + tuple(words))
        if self.field is not None:                      # (after the trace: the arithmetic engine's corners are the frame's)
            for m in mv:
                m["y"] = self.field_y(m["y"])
        rec = setup_triangle(mv, self.snap, self.W, self.H, 0, (bool(st.textured), False))
        if rec is None:
            return
        offs_planes = base_planes = None
        want_offs = st.offset and self.o.offset
        pc = persp and flat_ch is None              # perspective-correct planes (a flat triangle's are constants)
        if pc or want_offs:
            # the same corners, order and area as setup's, for the planes Pinedra's setup does not make
            x = [v["x"] for v in mv]
            y = [v["y"] for v in mv]
            a2 = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0])
            if a2 < 0:
                mv = [mv[0], mv[2], mv[1]]
            pp = [F.f32((v["x"] - rec.rx) / 16.0) for v in mv]
            qq = [F.f32((v["y"] - rec.ry) / 16.0) for v in mv]
            inv_area = F.div(1.0, F.scale2(F.f32(float(abs(a2))), -8))

            def c_plane(values):        # perspective-correct (class C)
                cw = [F.mul(F.f32(float(val)), v["rhw"]) for val, v in zip(values, mv)]
                mag = max(abs(a) for a in cw)
                ec = F.exponent(mag) if mag > 0.0 else 0
                return (make_plane([F.scale2(a, -ec) for a in cw], pp, qq, inv_area, FRAC_T), ec)

            def a_plane(values):        # screen-linear (class A, D28)
                c0, c1, c2 = plane_f32([F.f32(float(val)) for val in values], pp, qq, inv_area)
                return (Plane(quantize(c0, FRAC_A), quantize(c1, FRAC_A, A_SLOPE_BITS),
                              quantize(c2, FRAC_A, A_SLOPE_BITS)), 0)

            mk = c_plane if pc else a_plane
            if pc:
                base_planes = [mk([v["ch"][k] for v in mv]) for k in range(4)]
            if want_offs:
                offs_planes = [mk([v["ch"][4 + k] for v in mv]) for k in range(3)]
        if not st.textured:
            desc = None
        elif self.native:
            desc = T.native_desc(st, self.f.text_control, len(self.mem.data) - 1)
        else:
            desc = T.make_desc(st)
        self.raster(lst, order, st, rec, desc, base_planes, offs_planes, pc)

    # --- the pixels (§7.6 to §7.9) ----------------------------------------------------------------------------
    def raster(self, lst, order, st, rec, desc, base_planes, offs_planes, pc):
        W = self.W
        f, o = self.f, self.o
        color, depth = self.color, self.depth
        if lst == P.OPAQUE:
            dfunc, zwrite = st.depth, st.zwrite
        else:
            dfunc, zwrite = P.GEQUAL, lst == P.PUNCH
        bstate = blend_state(st)
        clear0 = lst == P.TRANS and st.src == P.SRC_ALPHA and st.dst in (P.INV_SRC_ALPHA, P.ONE)
        fogged = st.fog == P.FOG_TABLE2 or (st.fog == P.FOG_TABLE and (o.fog == "vertex" or self.fog_on))
        fogged = fogged and o.fog != "off"
        fogc = argb(f.fog_color)
        shading = SHADING[st.shading]
        palette = f.palette
        ew = rec.ew
        bx0, by0, bx1, by1 = rec.bbox
        spans = spans_of(rec)
        shadow_bit = (getattr(st, "pcw", 0) >> 7) & 1
        # §6.11: a polygon whose pixels are the fog colour alone ("table 2") is not shaded
        shadow_px = shadow_bit and not (fogged and st.fog == P.FOG_TABLE2)
        lod = desc is not None and self.native and len(desc.tops) > 1
        quad_lam = {}
        if self.walk is not None:
            self.count_walk(lst, order, rec.bbox, spans)
        for py, lo, hi in spans:
            dy = ((py << 8) + 128 - rec.ry) >> 4
            for px in range(lo, hi + 1):
                at = py * W + px
                dx = ((px << 8) + 128 - rec.rx) >> 4
                wm = eval_w(rec, dx, dy)
                zx = math.ldexp(wm, ew - 26)
                if not zx > 0:
                    continue
                z = r5(zx)                                  # the depth as the tile buffer holds it (R5)
                if not compare(dfunc, z, depth[at]):
                    continue
                kr = reciprocal(wm)
                if pc:
                    base = tuple(perspective_divide_c(eval_t(pl, dx, dy), kr, ec, ew) for pl, ec in base_planes)
                else:
                    base = tuple(color_a(pl, dx, dy) for pl, _ in rec.color)
                if not st.use_alpha:
                    base = (base[0], base[1], base[2], 255)
                if desc is not None:
                    ps, pt, es, et = rec.tex[0]
                    s = perspective_divide(eval_t(ps, dx, dy), kr, es, ew)
                    tt = perspective_divide(eval_t(pt, dx, dy), kr, et, ew)
                    if self.native:
                        lam = None
                        if lod:                             # the quad's level of detail (SPEC §9.8.1)
                            key = (px & ~1, py & ~1)
                            lam = quad_lam.get(key)
                            if lam is None:
                                uv = []
                                for qx, qy in ((key[0], key[1]), (key[0] + 1, key[1]), (key[0], key[1] + 1),
                                               (key[0] + 1, key[1] + 1)):
                                    qdx, qdy = ((qx << 8) + 128 - rec.rx) >> 4, ((qy << 8) + 128 - rec.ry) >> 4
                                    qkr = reciprocal(eval_w(rec, qdx, qdy))
                                    uv.append(T.texel_coords(desc, perspective_divide(eval_t(ps, qdx, qdy), qkr, es, ew),
                                                             perspective_divide(eval_t(pt, qdx, qdy), qkr, et, ew)))
                                lam = quad_lam[key] = lod_lambda(desc, uv)
                        tx = T.sample_native(self.vram16, self.mem.data, desc, palette, s, tt, lam)
                    else:
                        tx = T.sample(self.mem, desc, palette, s, tt)
                    if not st.tex_alpha:
                        tx = (tx[0], tx[1], tx[2], 255)
                    c = texenv_combine(shading[0], shading[1], tx, (0, 0, 0, 0), base, base)
                else:
                    c = base
                if offs_planes is not None:
                    if pc:
                        offs = tuple(perspective_divide_c(eval_t(pl, dx, dy), kr, ec, ew) for pl, ec in offs_planes)
                    else:
                        offs = tuple(color_a(pl, dx, dy) for pl, _ in offs_planes)
                    c = texenv_combine(OFFSET_STAGE[0], OFFSET_STAGE[1], offs + (0,), (0, 0, 0, 0), base, c)
                share = 0                                    # the fog's share of the colour (§6.11), 0 to 127
                if fogged:
                    if o.fog == "vertex":
                        fv = perspective_divide_c(eval_t(rec.fog[0], dx, dy), kr, rec.fog[1], ew)
                        if st.fog == P.FOG_TABLE2:
                            c = (fogc[0], fogc[1], fogc[2], 255 - fv)
                        else:
                            c = (lerp8(fogc[0], c[0], fv), lerp8(fogc[1], c[1], fv), lerp8(fogc[2], c[2], fv), c[3])
                            share = (255 - fv) >> 1
                    else:
                        if self.pairs:
                            q = f.fog_density * zx
                            q = 1.0 if not q >= 1.0 else min(q, 255.9999)
                            m, e = math.frexp(q)
                            pos = (m * 2.0 - 1.0) * 16.0 + (e - 1) * 16
                            i = min(int(pos), 127)
                            fr = pos - i
                            amount = round(((f.fog_table[i] >> 8) & 255) * (1 - fr) + (f.fog_table[i] & 255) * fr)
                        else:
                            amount = round(fog_value_exact(f.fog_table, f.fog_density, zx) * 255)
                        if st.fog == P.FOG_TABLE2:
                            c = (fogc[0], fogc[1], fogc[2], amount)
                        elif amount:
                            c = (lerp8(c[0], fogc[0], amount), lerp8(c[1], fogc[1], amount),
                                 lerp8(c[2], fogc[2], amount), c[3])
                            share = amount >> 1
                self.stats["pixels"] += 1
                if self.walk is not None:
                    self.walk[(px >> 5, py >> 5)]["tp" if lst == P.TRANS else "op"] += 1
                if lst == P.OPAQUE:
                    color[at] = c
                    if self.shadowable is not None:
                        self.shadowable[at] = shadow_px
                        self.fogshare[at] = share
                elif lst == P.PUNCH:
                    if c[3] < self.alpha_ref:                # PT_ALPHA_REF; blended with its factors (as Flycast and
                        continue                             # gibletto's renderer; Crazy Taxi's port writes it)
                    color[at] = pinedra_blend(bstate, c, color[at])
                    if self.shadowable is not None:
                        self.shadowable[at] = shadow_px
                        self.fogshare[at] = share
                else:
                    if clear0 and c[3] == 0:
                        continue
                    if (shadow_bit and self.volumes and self.o.shared_volumes and self.f.volumes_shared and
                            _in_volumes(self.volumes, at, z)):
                        if shadow_px:                       # the opaque volumes, shared with the translucent list
                            c = shadow_scaled(c, self.f.shad_scale & 0xFF, fogc, share)
                        self.stats["shadowed_fragments"] = self.stats.get("shadowed_fragments", 0) + 1
                    if self.frags is not None:
                        fl = self.frags.setdefault(at, [])
                        bisect.insort(fl, (z, order, c, bstate), key=lambda fr: (fr[0], fr[1]))
                        self.stats["fragments"] += 1
                        if self.limit is not None and len(fl) > self.limit:
                            _, _, c0, b0 = fl.pop(0)        # the farthest: blended now, under whatever comes later
                            color[at] = pinedra_blend(b0, c0, color[at])
                            self.stats["overflow"] += 1
                    else:
                        color[at] = pinedra_blend(bstate, c, color[at])
                if zwrite:
                    depth[at] = z

    def modifier_volumes(self, params):
        _modifier_volumes(self, params)

    # --- statistics: the walker's work and the clocks of the sorting designs (doc/VR2_VARIANT.md) ------------
    def count_walk(self, lst, order, bbox, spans):
        """A record's quads in each tile its box touches, as the walker goes: each quad row
        walked one quad a clock from the box's (or tile's) left edge to its last covered quad, one quad for a row
        with nothing covered."""
        bx0, by0, bx1, by1 = bbox
        span = {py: (lo, hi) for py, lo, hi in spans if lo <= hi}
        for ty in range(by0 // 32, (by1 - 1) // 32 + 1):
            for tx in range(bx0 // 32, (bx1 - 1) // 32 + 1):
                x0, x1 = max(bx0, tx * 32), min(bx1, tx * 32 + 32) - 1
                qx0 = x0 & ~1
                q = 0
                for qy in range(max(by0, ty * 32) & ~1, min(by1, ty * 32 + 32), 2):
                    last = None
                    for py in (qy, qy + 1):
                        sp = span.get(py)
                        if sp is not None and max(sp[0], x0) <= min(sp[1], x1):
                            last = min(sp[1], x1) if last is None else max(last, min(sp[1], x1))
                    q += 1 if last is None else ((last & ~1) - qx0) // 2 + 1
                t = self.walk.setdefault((tx, ty), {"oq": 0, "or": 0, "op": 0, "tq": 0, "tr": 0, "tp": 0,
                                                    "torder": {}})
                if lst == P.TRANS:
                    t["tq"] += q
                    t["tr"] += 1
                    t["torder"][order] = t["torder"].get(order, 0) + q
                else:
                    t["oq"] += q
                    t["or"] += 1

    def clock_estimates(self, record_clocks=20):
        """Renderer clocks of the frame by Pinedra's rates (doc/BUDGET.md): the walker one quad a clock, the two lanes
        two pixels a clock, a record fetched in about 20 (14 to 27 measured); a tile costs the larger of its quads
        and half its pixels, and its records. Needs Options(clocks=True, sort="pixel").
            unsorted: the translucent records walked once, blended as they come (Pinedra today, wrong order)
            buffer:   the same, and at the tile's end every stored fragment blended, two a clock
            buffer2:  the same with two buffers, a tile's blending beside the next tile's walk (the larger of the two)
            passes:   the PowerVR2's way: as many passes as the tile's deepest pixel has layers, each a depth-only
                      walk of all the tile's translucent records, then the walk of the records that won a pixel,
                      shading their won pixels; passes4 with a depth-only walk of four quads a clock"""
        W = self.W
        won = {}
        for at, fl in self.frags.items():
            pl = won.setdefault((at % W // 32, at // W // 32), [])
            for k, fr in enumerate(fl):
                if k == len(pl):
                    pl.append([set(), 0])
                pl[k][0].add(fr[1])
                pl[k][1] += 1
        tot = {"unsorted": 0.0, "buffer": 0.0, "buffer2": 0.0, "passes": 0.0, "passes4": 0.0, "deepest_tile_passes": 0}
        for tile, t in self.walk.items():
            op = max(t["oq"], t["op"] / 2) + record_clocks * t["or"]
            one = max(t["tq"], t["tp"] / 2) + record_clocks * t["tr"]
            pl = won.get(tile, [])
            stored = sum(n for _, n in pl)
            tot["unsorted"] += op + one
            tot["buffer"] += op + one + stored / 2
            tot["buffer2"] += max(op + one, stored / 2)
            for qd, key in ((1, "passes"), (4, "passes4")):
                c = op
                for orders, n in pl:
                    c += t["tq"] / qd + record_clocks * t["tr"]
                    c += max(sum(t["torder"][o] for o in orders), n / 2) + record_clocks * len(orders)
                tot[key] += c
            tot["deepest_tile_passes"] = max(tot["deepest_tile_passes"], len(pl))
        return tot


def spans_of(rec):
    """the covered pixels of each row of a setup record: (py, first, last), Pinedra's edges and top-left rule"""
    bx0, by0, bx1, by1 = rec.bbox
    er, dedx, dedy, tl = rec.er, rec.dedx, rec.dedy, rec.top_left
    spans = []
    for py in range(by0, by1):
        ys = (py << 8) + 128 - rec.ry
        lo, hi = bx0, bx1 - 1
        for e in range(3):
            a = er[e] + dedx[e] * (128 - rec.rx) + dedy[e] * ys
            b = dedx[e] * 256
            t = 0 if tl[e] else 1
            if b > 0:
                lo = max(lo, -((a - t) // b))
            elif b < 0:
                hi = min(hi, (a - t) // (-b))
            elif a < t:
                hi = lo - 1
        spans.append((py, lo, hi))
    return spans


class _Corner:
    __slots__ = ("x", "y", "rhw")

    def __init__(self, x, y, rhw):
        self.x, self.y, self.rhw = x, y, rhw


def _volume_pixels(r, tri, cull):
    """a modifier volume's triangle: (pixel, its 1/w) for each pixel it covers, culled by the header's mode, clipped to
    the guard band, covered by Pinedra's edges"""
    corners = [_Corner(F.f32(x), F.f32(y), F.f32(z)) for x, y, z in tri]
    ar = area2(*corners)
    if ar == 0 or ar != ar or (cull and abs(ar) < r.tiny) or (cull == 2 and ar < 0) or (cull == 3 and ar > 0) or \
            any(abs(c.x) >= FAR or abs(c.y) >= FAR for c in corners):                                      # PV16
        return
    pts = [[c.x, c.y, c.rhw] for c in corners]
    if any(not (-GUARD <= p[0] <= GUARD and -GUARD <= p[1] <= GUARD) for p in pts):
        pts = clip_polygon(pts, 3)
    for i in range(1, len(pts) - 1):
        mv = []
        for p in (pts[0], pts[i], pts[i + 1]):
            if not p[2] > 0:
                break
            mv.append({"x": round(p[0] * 256), "y": round(p[1] * 256), "z": 0, "rhw": F.f32(p[2]), "fog": 0,
                       "r": 0, "g": 0, "b": 0, "a": 0, "s": (0.0, 0.0), "t": (0.0, 0.0)})
        if len(mv) < 3:
            continue
        if r.fe_trace is not None:
            r.fe_trace("VDRAW", tuple(w for m in mv for w in (m["x"] & 0xFFFFFFFF, m["y"] & 0xFFFFFFFF, _bits(m["rhw"]))))
        if r.field is not None:
            for m in mv:
                m["y"] = r.field_y(m["y"])
        rec = setup_triangle(mv, r.snap, r.W, r.H, 0, (False, False))
        if rec is None:
            continue
        for py, lo, hi in spans_of(rec):
            dy = ((py << 8) + 128 - rec.ry) >> 4
            for px in range(lo, hi + 1):
                dx = ((px << 8) + 128 - rec.rx) >> 4
                yield py * r.W + px, math.ldexp(eval_w(rec, dx, dy), rec.ew - 26)


def _modifier_volumes(r, params):
    """The opaque modifier volumes (the chip's, as Flycast draws them): a volume is the triangles from one header to the
    next with an instruction (1 inside, 2 outside: its last polygon). For a depth z at a pixel, each of a volume's
    triangles covering the pixel with its 1/w greater than z flips the parity (sets it, for a header with an
    instruction that is not its volume's last: an open volume); the volume then counts for the pixels its triangles
    cover: inside, the parity or'ed into the pixel's "in a volume" bit; outside, the bit kept only where the parity is
    clear. Applied to the opaque and punch-through surface here (z its depth), and to each translucent fragment at its
    own depth when the region array shares the opaque volumes with the translucent list (shade_fragment). With
    FPU_SHAD_SCALE's intensity mode (bit 8) a pixel or fragment in a volume whose polygon has the Shadow bit (PCW bit 7)
    has its colour scaled by bits 7-0 / 256. (Two-volume mode, the second parameter set inside, is not drawn: counted.)"""
    W, H = r.W, r.H
    depth, color = r.depth, r.color
    volumes = []                                        # (instruction, {pixel: [(1/w, open)]})
    cur = {}
    for idx, (pcw, isp, tris) in enumerate(params):
        mode, last, cull = isp >> 29, (pcw >> 6) & 1, (isp >> 27) & 3
        open_volume = not last and mode > 0
        for tri in tris:
            r.stats["volume_triangles"] += 1
            for at, z in _volume_pixels(r, tri, cull):
                r.stats["volume_pixels"] += 2           # the parity pass and the covering pass
                cur.setdefault(at, []).append((z, open_volume))
        if mode in (1, 2):
            volumes.append((mode, cur))
            cur = {}
    r.volumes = volumes
    inside = bytearray(W * H)
    for mode, faces in volumes:
        for at, fl in faces.items():
            p = _parity(fl, depth[at])
            inside[at] = (inside[at] | p) if mode == 1 else (inside[at] & (p ^ 1))
    scale = r.f.shad_scale
    if not scale & 0x100:
        r.stats["two_volume_mode"] = 1
        r.volumes = None
        return
    k = scale & 0xFF
    fogc = argb(r.f.fog_color)
    for at in range(W * H):
        if inside[at] and r.shadowable[at]:
            color[at] = shadow_scaled(color[at], k, fogc, r.fogshare[at])
            r.stats["shadowed"] += 1
            r.stats["shadowed_fogged"] = r.stats.get("shadowed_fogged", 0) + (r.fogshare[at] != 0)


def _parity(faces, z):
    p = 0
    for fz, open_volume in faces:
        if fz > z:
            p = 1 if open_volume else p ^ 1
    return p


def _in_volumes(volumes, at, z):
    inside = 0
    for mode, faces in volumes:
        fl = faces.get(at)
        if fl is not None:
            p = _parity(fl, z)
            inside = (inside | p) if mode == 1 else (inside & (p ^ 1))
    return inside


# --- the command processor (§2) --------------------------------------------------------------------------------

def execute(mem, words, opts=None):
    """Runs a ring's packets: SET_FB, VR2_FRAME (a list frame), VR2_TA_FRAME (a frame as the chip receives it),
    FRAME_END (the frame drawn into the framebuffer), FENCE, NOP. Returns the last frame's Renderer (its statistics)."""
    fb = None
    hdr = None
    ta_desc = None
    last = None
    sizes = dict(PACKET_WORDS)
    sizes[OP_VR2_FRAME] = 2
    sizes[OP_VR2_TA_FRAME] = 2
    i = 0
    while i < len(words):
        op = words[i] >> 24
        n = sizes[op]
        if op == OP_SET_FB:
            fb = (words[i + 1], words[i + 2] & 0xFFFF, words[i + 2] >> 16, words[i + 3])
        elif op == OP_VR2_FRAME:
            hdr, ta_desc = words[i + 1], None
        elif op == OP_VR2_TA_FRAME:
            ta_desc, hdr = words[i + 1], None
        elif op == OP_FRAME_END:
            base, w, h, stride = fb
            if ta_desc is not None:
                from . import ta as TA
                ta_at, ta_len, regs_at, vram_at, fill_at, regs_b_at, fword = (mem.read32(ta_desc + 4 * k) for k in range(7))
                if fill_at:                     # streamed (PV18): the fill word's length, complete by FRAME_END
                    fill = mem.read32(fill_at)
                    assert fill >> 31, "a streamed frame drawn before its parameters are complete"
                    ta_len = fill & 0x7FFFFFFF
                vram = mem.read(vram_at, 0x1000000 if fword & TA.FIELD_VRAM16 else 0x800000)
                frame = TA.parse(mem.read(ta_at, ta_len), mem.read(regs_at, 0x2000), vram)
                if regs_b_at and regs_b_at != regs_at:
                    TA.with_render_registers(frame, mem.read(regs_b_at, 0x2000), vram)
                vmem = Memory(len(vram))
                vmem.data[:] = vram
                last = Renderer(vmem, None, w, h, opts, frame=frame, field=(fword >> 1) & 1 if fword & 1 else None)
            else:
                last = Renderer(mem, hdr, w, h, opts)
            for y, row in enumerate(last.render()):
                for x, p in enumerate(row):
                    mem.write32(base + y * stride + 4 * x, p)
            hdr = ta_desc = None
        elif op == OP_FENCE:
            mem.write32(words[i + 1], words[i + 2])
        else:
            assert op == OP_NOP, "packet %d is not the variant's" % op
        i += n
    return last


def draw_frame(frame, opts=None, presort=False):
    """A port's frame (frame.Frame) written as the spec lays it out (host.py), drawn, and read back: (rows of
    0xAARRGGBB words, the Renderer)."""
    from .host import write_frame
    mem, words, fb, _ = write_frame(frame, presort)
    r = execute(mem, words, opts)
    W, H = frame.width, frame.height
    rows = [[mem.read32(fb + 4 * (y * W + x)) for x in range(W)] for y in range(H)]
    return rows, r


def draw_ta_frame(ta, regs, vram, vram32=None, opts=None, width=640, height=480, stream=False, regs_b=None, field=None):
    """A captured frame (the TA's parameters, registers, texture memory, and a runtime's separate 32-bit view) written as
    the spec lays it out (host.py), drawn through the ring's packets, and read back: (rows, the Renderer). stream and
    regs_b as host.write_ta_frame's. field (0, 1): one field of the frame (§6.13), its even or odd lines, half the
    height's rows."""
    from .host import write_ta_frame, mirror_object_area
    if vram32 is not None:
        vram = mirror_object_area(regs_b if regs_b is not None else regs, vram, vram32)
    if field is not None:
        height //= 2
    mem, words, fb = write_ta_frame(ta, regs, vram, width, height, stream, regs_b, field)
    r = execute(mem, words, opts)
    rows = [[mem.read32(fb + 4 * (y * width + x)) for x in range(width)] for y in range(height)]
    return rows, r
