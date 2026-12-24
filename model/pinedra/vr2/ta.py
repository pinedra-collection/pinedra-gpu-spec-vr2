"""The variant's command-word front end: a frame's tile accelerator (TA) parameters, as a port's Kamui writes them for
the PowerVR2, with the chip's registers and texture memory, turned into the lists the renderer draws (render.py).

The TA takes 32- and 64-byte parameters: control parameters (end of list, user tile clip, object list set), global
parameters (a polygon's or sprite's control words: PCW, ISP/TSP instruction word, TSP word, texture control word TCW,
and for intensity colours a face colour), and vertex parameters of 15 kinds (packed, float or intensity colours, 32- or
16-bit texture coordinates, one or two parameter sets), sprites' four corners, modifier volumes' triangles. A list is
opened by the first global parameter after an end of list (its type in the PCW) and closed by the next end of list.

Modifier volumes are kept as the TA gives them: each header (its PCW, whose Volume bit marks a volume's last polygon,
and its ISP word: the volume instruction in bits 31-29, 0 none, 1 inside, 2 outside, the culling in 28-27) with its
triangles; render.py applies the opaque ones. Not drawn yet: translucent modifier volumes (kept, counted), the second
parameter set of two-volume polygons (the first is used), a textured background plane (its colours), vertex fog."""

import struct
from dataclasses import dataclass, field

from .. import f32 as F
from . import frame as P

# registers (offsets in the 0x5F8000 block)
PARAM_BASE, REGION_BASE, FPU_SHAD_SCALE, FPU_CULL_VAL, FPU_PARAM_CFG = 0x020, 0x02C, 0x074, 0x078, 0x07C
ISP_BACKGND_D, ISP_BACKGND_T, ISP_FEED_CFG = 0x088, 0x08C, 0x098
FOG_COL_RAM, FOG_COL_VERT, FOG_DENSITY = 0x0B0, 0x0B4, 0x0B8
TEXT_CONTROL, PAL_RAM_CTRL, PT_ALPHA_REF = 0x0E4, 0x108, 0x11C
FOG_TABLE, PALETTE_RAM = 0x200, 0x1000
VRAM_MASK = 0x7FFFFF                    # a Dreamcast's 8 MB; a NAOMI board's 16 MB: 0xFFFFFF (vram_mask, PV22)
FIELD_VRAM16 = 8                        # the descriptor's field word, bit 3: the texture memory is 16 MB


def vram_mask(vram):
    """the mask of offsets into a texture memory of 8 or 16 MB (SPEC_VR2 §2, PV22)"""
    assert len(vram) in (0x800000, 0x1000000), len(vram)
    return len(vram) - 1


def f32(word):
    return struct.unpack("<f", struct.pack("<I", word & 0xFFFFFFFF))[0]


def map32(a, mask=VRAM_MASK):
    """the 64-bit view's offset of a 32-bit path offset: the two banks of 4 MB interleave every 32 bits (bit 22 of the
    offset chooses the bank); in 16 MB each half is interleaved by itself, the offset's bit 23 stays (PV22)"""
    return (a & 3) | (a & mask & 0x800000) | ((a & 0x3FFFFC) << 1) | (4 if a & 0x400000 else 0)


def read32p(vram, a):
    """a word read through the 32-bit path (where the CPU writes the object area) from the 64-bit view (a real chip's
    memory, Flycast's; a port that keeps the 32-bit view apart passes it to parse())"""
    mask = vram_mask(vram)
    return struct.unpack_from("<I", vram, map32(a & mask, mask))[0]


def c8(v):
    """a colour channel's value as 0 to 255: 0 unless greater than 0, 255 from 1 on, else trunc(v x 255 + 0.5) computed
    exactly (SPEC_VR2 §3, PV14). v is a binary32 value or an intensity's product of two, which a binary64 holds exactly"""
    if not v > 0:
        return 0
    if v >= 1:
        return 255
    p, q = v.as_integer_ratio()
    return (510 * p + q) // (2 * q)


def fcolour(a, r, g, b):
    return (c8(a) << 24) | (c8(r) << 16) | (c8(g) << 8) | c8(b)


def intensity(face, i):
    return fcolour(face[0], face[1] * i, face[2] * i, face[3] * i)


def uv16(word):
    return f32(word & 0xFFFF0000), f32((word << 16) & 0xFFFFFFFF)


def vertex_kind(pcw):
    col, tex, vol, u16 = (pcw >> 4) & 3, (pcw >> 3) & 1, (pcw >> 6) & 1, pcw & 1
    if not vol:
        if not tex:
            return 0 if col == 0 else 1 if col == 1 else 2
        return (4 if u16 else 3) if col == 0 else (6 if u16 else 5) if col == 1 else (8 if u16 else 7)
    if not tex:
        return 9 if col == 0 else 10
    return (12 if u16 else 11) if col == 0 else (14 if u16 else 13)


VERTEX_BYTES = {k: 64 if k in (5, 6, 11, 12, 13, 14) else 32 for k in range(15)}


@dataclass(frozen=True)
class TaState:
    """A polygon's render state from its control words, with the fields render.py reads."""
    pcw: int
    isp: int
    tsp: int
    tcw: int
    depth: int = 0
    zwrite: int = 0
    src: int = 1
    dst: int = 0
    shading: int = 0
    use_alpha: int = 0
    tex_alpha: int = 1
    bilinear: int = 0
    offset: int = 0
    flat: int = 0
    fog: int = 2
    uv_mode: int = 0
    mip_d: int = 0
    cull: int = 0
    textured: int = 0

    @staticmethod
    def of(pcw, isp, tsp, tcw):
        return TaState(pcw=pcw, isp=isp, tsp=tsp, tcw=tcw, depth=(isp >> 29) & 7, zwrite=0 if (isp >> 26) & 1 else 1,
                       src=(tsp >> 29) & 7, dst=(tsp >> 26) & 7, shading=(tsp >> 6) & 3, use_alpha=(tsp >> 20) & 1,
                       tex_alpha=0 if (tsp >> 19) & 1 else 1, bilinear=1 if (tsp >> 13) & 3 else 0,
                       offset=(pcw >> 2) & 1, flat=0 if (pcw >> 1) & 1 else 1, fog=(tsp >> 22) & 3,
                       uv_mode=(((tsp >> 15) & 1) * P.CLAMP_V) | (((tsp >> 16) & 1) * P.CLAMP_U) |
                               (((tsp >> 17) & 1) * P.FLIP_V) | (((tsp >> 18) & 1) * P.FLIP_U),
                       mip_d=(tsp >> 8) & 15, cull=(isp >> 27) & 3, textured=(pcw >> 3) & 1)


@dataclass
class TaFrame:
    lists: list             # [opaque, punch-through, translucent]: (state index, (Vertex, Vertex, Vertex))
    states: list            # TaState
    background: tuple       # three Vertex
    fog_table: tuple        # 128 words: bits 15-8 the entry's start, 7-0 its end
    fog_color: int          # FOG_COL_RAM
    fog_color_vert: int     # FOG_COL_VERT
    fog_density: float
    palette: tuple          # 1024 ARGB words (from the palette RAM in its format)
    presort: bool
    alpha_ref: int          # PT_ALPHA_REF
    cull_val: float         # FPU_CULL_VAL
    text_control: int
    regs: bytes
    stats: dict = field(default_factory=dict)
    fog_kind: str = "pairs"
    modvols: list = field(default_factory=list)       # [opaque, translucent]: (pcw, isp, [((x, y, rhw) x 3)])
    shad_scale: int = 0                                 # FPU_SHAD_SCALE
    volumes_shared: bool = False                        # the translucent polygons take the opaque modifier volumes


def palette_words(regs):
    fmt = struct.unpack_from("<I", regs, PAL_RAM_CTRL)[0] & 3
    out = []
    for i in range(1024):
        e = struct.unpack_from("<I", regs, PALETTE_RAM + 4 * i)[0]
        if fmt == 3:
            out.append(e)
            continue
        p = e & 0xFFFF
        if fmt == 0:
            a, r, g, b = (255 if p & 0x8000 else 0), (p >> 10) & 31, (p >> 5) & 31, p & 31
            r, g, b = (r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2)
        elif fmt == 1:
            a, r, g, b = 255, p >> 11, (p >> 5) & 63, p & 31
            r, g, b = (r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)
        else:
            a, r, g, b = (p >> 12) * 17, ((p >> 8) & 15) * 17, ((p >> 4) & 15) * 17, (p & 15) * 17
        out.append((a << 24) | (r << 16) | (g << 8) | b)
    return tuple(out)


def background(regs, vram, vram32=None):
    """the background plane: ISP_BACKGND_T names a polygon in the object area (32-bit path, PARAM_BASE & 0xF00000 plus the
    tag address times 4): three control words, then vertices of 3 + skip words; its depth is ISP_BACKGND_D. Untextured, it
    covers the screen with its three corners' colours at (-256, 0), (896, 0), (-256, 480)"""
    reg = lambda o: struct.unpack_from("<I", regs, o)[0]
    tag = reg(ISP_BACKGND_T)
    mask = vram_mask(vram)
    base = ((reg(PARAM_BASE) & 0xF00000) + ((tag >> 3) & 0x1FFFFF) * 4) & mask
    skip = (tag >> 24) & 7
    rd = (lambda a: struct.unpack_from("<I", vram32, a & mask)[0]) if vram32 is not None else \
        (lambda a: read32p(vram, a))
    isp = rd(base)
    stride = (3 + skip) * 4
    at = base + 12 + (tag & 7) * stride
    depth = f32(reg(ISP_BACKGND_D))
    textured, uvwords = (isp >> 25) & 1, 1 if (isp >> 22) & 1 else 2
    corners = ((-256.0, 0.0), (896.0, 0.0), (-256.0, 480.0))
    out = []
    for k in range(3):
        col = rd(at + 12 + (4 * uvwords if textured else 0))
        out.append(P.Vertex(corners[k][0], corners[k][1], depth, 0.0, 0.0, col, 0))
        at += stride
    return tuple(out)


def with_render_registers(frame, regs, vram, vram32=None):
    """SPEC_VR2 §2 (PV18): the registers the drawing reads, from the render's register block: the background plane, the
    palette, ISP_FEED_CFG's presort, FPU_SHAD_SCALE, the region array's shared volumes. The front end's (fog, culling,
    TEXT_CONTROL, PT_ALPHA_REF) stay the frame's. Returns the frame."""
    reg = lambda o: struct.unpack_from("<I", regs, o)[0]
    frame.background = background(regs, vram, vram32)
    frame.palette = palette_words(regs)
    frame.presort = bool(reg(ISP_FEED_CFG) & 1)
    frame.shad_scale = reg(FPU_SHAD_SCALE)
    frame.volumes_shared = volumes_shared(regs, vram, vram32)
    return frame


def volumes_shared(regs, vram, vram32=None):
    """Whether the region array's first tile points its translucent modifier volume list at its opaque one (the chip then
    applies the opaque volumes to translucent polygons; Flycast reads it the same way): REGION_BASE names the array,
    entries of 5 words (FPU_PARAM_CFG bit 21 clear) or 6, word 2 the opaque volume list, word 4 the translucent one"""
    reg = lambda o: struct.unpack_from("<I", regs, o)[0]
    mask = vram_mask(vram)
    rd = (lambda a: struct.unpack_from("<I", vram32, a & mask)[0]) if vram32 is not None else \
        (lambda a: read32p(vram, a))
    at = reg(REGION_BASE) & mask
    return rd(at + 8) == rd(at + 16)


def parse(ta, regs, vram, vram32=None, trace=None):
    """a frame's TA bytes, registers and texture memory as a TaFrame (and its statistics). trace(tag, words), when
    given, receives the decoder's tokens in order (doc/VR2_RTL.md §6 step 1, the RTL's bench): "EOL" (), "HDR" (list,
    PCW, ISP/TSP, TSP, TCW), "MVH" (list, PCW, ISP), "TRI" (list, then per corner x, y, 1/w, u, v, base, offset as raw
    words), "MVT" (list, the nine corner words), "SPR" (list, words 1-11, the three uv words or 0, base, offset)"""
    tr = trace or (lambda tag, words: None)
    reg = lambda o: struct.unpack_from("<I", regs, o)[0]
    words = struct.unpack("<%dI" % (len(ta) // 4), ta[:len(ta) // 4 * 4])
    lists = [[], [], [], [], []]
    modvols = [[], []]
    states, state_at = [], {}
    st = {"params": 0, "polygons": [0] * 5, "sprites": [0] * 5, "modvol_triangles": [0, 0], "vertex_kinds": {},
          "end_of_lists": 0, "strips": 0, "unknown": 0}
    lst = -1
    cur = None          # (state index, vertex kind, sprite, face, face offset, sprite colours)
    strip = []
    k = 0
    i = 0
    n = len(words)
    face, face_ofs = [0.0] * 4, [0.0] * 4
    sprite_base = sprite_ofs = 0

    def add(a, b, c, raws=None):
        lists[lst].append((cur[0], (a, b, c)))
        if raws is not None:
            tr("TRI", (lst,) + raws[0] + raws[1] + raws[2])

    while i + 8 <= n:
        pcw = words[i]
        ptype = pcw >> 29
        st["params"] += 1
        if ptype == 0:                                  # end of list
            lst = -1
            cur = None
            strip = []
            st["end_of_lists"] += 1
            tr("EOL", ())
            i += 8
            continue
        if ptype in (1, 2):                             # user tile clip, object list set
            i += 8
            continue
        if ptype in (4, 5):                             # a polygon or modifier volume, a sprite
            if lst < 0:
                lst = (pcw >> 24) & 7
            strip = []
            if lst in (1, 3):                           # a modifier volume's header
                modvols[0 if lst == 1 else 1].append((pcw, words[i + 1], []))
                tr("MVH", (lst, pcw, words[i + 1]))
                cur = ("mv",)
                i += 8
                continue
            col, vol, ofs = (pcw >> 4) & 3, (pcw >> 6) & 1, (pcw >> 2) & 1
            size = 16 if ptype == 4 and ((not vol and col == 2 and ofs) or (vol and col == 2)) else 8
            w = words[i:i + size]
            tr("HDR", (lst, pcw, w[1], w[2], w[3]))
            key = (pcw & 0xFF0000FF, w[1], w[2], w[3])
            if key not in state_at:
                state_at[key] = len(states)
                states.append(TaState.of(pcw, w[1], w[2], w[3]))
            if ptype == 5:
                sprite_base, sprite_ofs = w[4], w[5]
                st["sprites"][lst] += 1
                cur = (state_at[key], None, True)
            else:
                if not vol and col == 2 and not ofs:
                    face = [f32(w[4 + j]) for j in range(4)]
                elif not vol and col == 2:
                    face = [f32(w[8 + j]) for j in range(4)]
                    face_ofs = [f32(w[12 + j]) for j in range(4)]
                elif vol and col == 2:
                    face = [f32(w[8 + j]) for j in range(4)]
                kind = vertex_kind(pcw)
                st["vertex_kinds"][kind] = st["vertex_kinds"].get(kind, 0) + 1
                st["polygons"][lst] += 1
                cur = (state_at[key], kind, False)
            i += size
            continue
        if ptype != 7:
            st["unknown"] += 1
            i += 8
            continue
        # a vertex parameter
        if cur is None:
            i += 8
            continue
        if cur[0] == "mv":                              # a modifier volume's triangle (64 bytes)
            st["modvol_triangles"][0 if lst == 1 else 1] += 1
            w = words[i:i + 16]
            tr("MVT", (lst,) + tuple(w[1:10]))
            v = [f32(w[j]) for j in range(1, 10)]
            modvols[0 if lst == 1 else 1][-1][2].append(((v[0], v[1], v[2]), (v[3], v[4], v[5]), (v[6], v[7], v[8])))
            i += 16
            continue
        if cur[2]:                                      # a sprite's corners (64 bytes)
            w = words[i:i + 16]
            i += 16
            # the corners as binary32 by Pinedra's rules (SPEC §2: subnormals and NaN as +0, PV15)
            ax, ay, az, bx, by, bz, cx, cy, cz, dx, dy = (F.f32(f32(w[j])) for j in range(1, 12))
            uv = [(0.0, 0.0)] * 4
            if states[cur[0]].textured:
                uv = [tuple(F.f32(t) for t in uv16(w[k])) for k in (13, 14, 15)] + [(0.0, 0.0)]
            tr("SPR", (lst,) + tuple(w[1:12]) + (tuple(w[13:16]) if states[cur[0]].textured else (0, 0, 0)) +
               (sprite_base, sprite_ofs if states[cur[0]].offset else 0))
            # D's 1/w and texture coordinates from the plane through A, B, C (binary32, one rounding an operation)
            S, M, D = F.sub, F.mul, F.div
            det = S(M(S(bx, ax), S(cy, ay)), M(S(cx, ax), S(by, ay)))
            dz, du, dv = cz, uv[2][0], uv[2][1]
            if det != 0:
                k1 = D(S(M(S(dx, ax), S(cy, ay)), M(S(cx, ax), S(dy, ay))), det)
                k2 = D(S(M(S(bx, ax), S(dy, ay)), M(S(dx, ax), S(by, ay))), det)
                plane = lambda a, b, c: F.add(F.add(a, M(k1, S(b, a))), M(k2, S(c, a)))
                dz = plane(az, bz, cz)
                du = plane(uv[0][0], uv[1][0], uv[2][0])
                dv = plane(uv[0][1], uv[1][1], uv[2][1])
            uv[3] = (du, dv)
            offs = sprite_ofs if states[cur[0]].offset else 0
            q = [P.Vertex(x, y, z, uv[j][0], uv[j][1], sprite_base, offs)
                 for j, (x, y, z) in enumerate(((ax, ay, az), (bx, by, bz), (cx, cy, cz), (dx, dy, dz)))]
            add(q[0], q[1], q[2])
            add(q[0], q[2], q[3])
            continue
        kind = cur[1]
        size = VERTEX_BYTES[kind] // 4
        w = words[i:i + size]
        i += size
        x, y, z = f32(w[1]), f32(w[2]), f32(w[3])
        u = v = 0.0
        base = offs = 0
        if kind == 0:
            base = w[6]
        elif kind == 1:
            base = fcolour(f32(w[4]), f32(w[5]), f32(w[6]), f32(w[7]))
        elif kind == 2:
            base = intensity(face, f32(w[6]))
        elif kind in (3, 11):
            u, v, base, offs = f32(w[4]), f32(w[5]), w[6], w[7]
        elif kind in (4, 12):
            (u, v), base, offs = uv16(w[4]), w[6], w[7]
        elif kind in (5, 6):
            u, v = (f32(w[4]), f32(w[5])) if kind == 5 else uv16(w[4])
            base = fcolour(f32(w[8]), f32(w[9]), f32(w[10]), f32(w[11]))
            offs = fcolour(f32(w[12]), f32(w[13]), f32(w[14]), f32(w[15]))
        elif kind in (7, 13):
            u, v = f32(w[4]), f32(w[5])
            base, offs = intensity(face, f32(w[6])), intensity(face_ofs, f32(w[7]))
        elif kind in (8, 14):
            u, v = uv16(w[4])
            base, offs = intensity(face, f32(w[6])), intensity(face_ofs, f32(w[7]))
        elif kind == 9:
            base = w[4]
        elif kind == 10:
            base = intensity(face, f32(w[4]))
        offs = offs if states[cur[0]].offset else 0
        vert = P.Vertex(x, y, z, u, v, base, offs)
        if kind in (3, 5, 7, 11, 13):                   # the raw words of u and v, for the trace
            ub, vb = w[4], w[5]
        elif kind in (4, 6, 8, 12, 14):
            ub, vb = w[4] & 0xFFFF0000, (w[4] << 16) & 0xFFFFFFFF
        else:
            ub = vb = 0
        raw = (w[1], w[2], w[3], ub, vb, base, offs)
        if len(strip) < 2:
            if not strip:
                k = 0
            strip.append((vert, raw))
        else:
            if k & 1:
                add(strip[1][0], strip[0][0], vert, (strip[1][1], strip[0][1], raw))
            else:
                add(strip[0][0], strip[1][0], vert, (strip[0][1], strip[1][1], raw))
            k += 1
            strip = [strip[1], (vert, raw)]
        if w[0] & 0x10000000:                           # end of strip
            strip = []
            st["strips"] += 1
    st["triangles"] = [len(l) for l in lists]
    return TaFrame(lists=[lists[0], lists[4], lists[2]], states=states, background=background(regs, vram, vram32),
                   fog_table=struct.unpack_from("<128I", regs, FOG_TABLE), fog_color=reg(FOG_COL_RAM),
                   fog_color_vert=reg(FOG_COL_VERT),
                   fog_density=(reg(FOG_DENSITY) >> 8 & 255) / 128.0 * 2.0 ** struct.unpack("<b", bytes([reg(FOG_DENSITY) & 255]))[0],
                   palette=palette_words(regs), presort=bool(reg(ISP_FEED_CFG) & 1), alpha_ref=reg(PT_ALPHA_REF) & 255,
                   cull_val=f32(reg(FPU_CULL_VAL)), text_control=reg(TEXT_CONTROL), regs=regs, stats=st,
                   modvols=modvols, shad_scale=reg(FPU_SHAD_SCALE),
                   volumes_shared=volumes_shared(regs, vram, vram32))
