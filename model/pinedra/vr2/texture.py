"""The variant's texture unit (doc/SPEC_VR2.md §6): Pinedra's (SPEC §8.2, §9.8) with the PowerVR2's texel formats.

Textures lie in 64-byte blocks as Pinedra's do: 8 x 4 texels of 16 bits, 8 x 8 of 8 bits, and, new, 16 x 8
of 4 bits (PAL4). New formats: ARGB1555 and ARGB4444 in the PowerVR2's bit order (alpha on top), and the
palette formats PAL4 and PAL8, whose texels index a palette memory of 1,024 ARGB words on the chip at the
state's palette entry. RGB565 is Pinedra's. Wrap: clamp before flip, as the PowerVR2's TSP; flip is
Pinedra's mirror. Filtering: Pinedra's point sampling and bilinear (SPEC §9.8.2, 8-bit weights)."""

import math
from dataclasses import dataclass

from ..texture import wrap, lerp8_bin, expand5, expand6, texel_coords
from ..state import WRAP_REPEAT, WRAP_CLAMP, WRAP_MIRROR
from . import frame as P

BLOCK_BYTES = 64
BPP = {P.ARGB1555: 16, P.RGB565: 16, P.ARGB4444: 16, P.PAL4: 4, P.PAL8: 8}
BLOCK_DIMS = {16: (8, 4), 8: (8, 8), 4: (16, 8)}


@dataclass(frozen=True)
class Desc:
    base: int
    log2w: int
    log2h: int
    fmt: int
    wrap_s: int
    wrap_t: int
    linear: bool
    palette: int        # the palette entry index 0 reads

    @property
    def width(self):
        return 1 << self.log2w

    @property
    def height(self):
        return 1 << self.log2h


def level_bytes(fmt, w, h):
    bw, bh = BLOCK_DIMS[BPP[fmt]]
    return (max(w, bw) // bw) * (max(h, bh) // bh) * BLOCK_BYTES


def texel_address(fmt, w, base, u, v):
    """(byte address, bit offset) of texel (u, v) of a level w texels wide."""
    bpp = BPP[fmt]
    bw, bh = BLOCK_DIMS[bpp]
    block = (v // bh) * (max(w, bw) // bw) + u // bw
    bit = ((v % bh) * bw + u % bw) * bpp
    return base + block * BLOCK_BYTES + bit // 8, bit % 8


def upload(mem, base, tex):
    """Level 0 of a frame's texture into the block layout at base; returns the bytes used.
    (The ports' textures carry no mip levels in the frames looked at; only level 0 is drawn.)"""
    w, h, fmt = tex.width, tex.height, tex.fmt
    src = tex.levels[0]
    for v in range(h):
        for u in range(w):
            addr, bit = texel_address(fmt, w, base, u, v)
            if fmt in (P.PAL4, P.PAL8):
                idx = src[v * w + u]
                if fmt == P.PAL4:
                    mem.data[addr] = (mem.data[addr] & ~(15 << bit)) | ((idx & 15) << bit)
                else:
                    mem.data[addr] = idx
            else:
                mem.data[addr] = src[2 * (v * w + u)]
                mem.data[addr + 1] = src[2 * (v * w + u) + 1]
    return level_bytes(fmt, w, h)


def make_desc(st):
    """The texture of a decoded state record (lists.HwState, SPEC_VR2 §5, §6.4)."""
    wraps = []
    for clamp, flip in ((P.CLAMP_U, P.FLIP_U), (P.CLAMP_V, P.FLIP_V)):
        wraps.append(WRAP_CLAMP if st.uv_mode & clamp else WRAP_MIRROR if st.uv_mode & flip else WRAP_REPEAT)
    return Desc(base=st.tex_base, log2w=st.log2w, log2h=st.log2h, fmt=st.fmt, wrap_s=wraps[0], wrap_t=wraps[1],
                linear=bool(st.bilinear), palette=st.palette)


def argb(word):
    return ((word >> 16) & 255, (word >> 8) & 255, word & 255, word >> 24)


def decode(mem, desc, palette, addr, bit):
    fmt = desc.fmt
    if fmt == P.PAL4:
        return argb(palette[(desc.palette + ((mem.data[addr] >> bit) & 15)) & 1023])
    if fmt == P.PAL8:
        return argb(palette[(desc.palette + mem.data[addr]) & 1023])
    t = mem.data[addr] | (mem.data[addr + 1] << 8)
    if fmt == P.ARGB1555:
        return (expand5((t >> 10) & 31), expand5((t >> 5) & 31), expand5(t & 31), 255 if t & 0x8000 else 0)
    if fmt == P.RGB565:
        return (expand5(t >> 11), expand6((t >> 5) & 63), expand5(t & 31), 255)
    return (((t >> 8) & 15) * 17, ((t >> 4) & 15) * 17, (t & 15) * 17, (t >> 12) * 17)


def fetch(mem, desc, palette, i, j):
    w, h = desc.width, desc.height
    addr, bit = texel_address(desc.fmt, w, desc.base, wrap(i, w, desc.wrap_s), wrap(j, h, desc.wrap_t))
    return decode(mem, desc, palette, addr, bit)


def sample(mem, desc, palette, s16, t16):
    """The texel for S16.16 texture coordinates (1.0 = the texture's width), as Pinedra's sample_level."""
    u, v = texel_coords(desc, s16, t16)
    if not desc.linear:
        return fetch(mem, desc, palette, u >> 16, v >> 16)
    ub, vb = u - (1 << 15), v - (1 << 15)
    i0, j0 = ub >> 16, vb >> 16
    fu, fv = (ub >> 8) & 0xFF, (vb >> 8) & 0xFF
    t00 = fetch(mem, desc, palette, i0, j0)
    t10 = fetch(mem, desc, palette, i0 + 1, j0)
    t01 = fetch(mem, desc, palette, i0, j0 + 1)
    t11 = fetch(mem, desc, palette, i0 + 1, j0 + 1)
    return tuple(lerp8_bin(lerp8_bin(t00[c], t10[c], fu), lerp8_bin(t01[c], t11[c], fu), fv) for c in range(4))


# --- the PowerVR2's own texture memory (the command-word front end, model/pinedra/vr2/ta.py) ---------------------------
# Textures as the game uploaded them into the console's 8 MB (its 64-bit view): twiddled (Morton order: bit b of v at bit
# 2b, of u at 2b + 1, in squares of the shorter side one after another) or in rows (with TEXT_CONTROL's stride), VQ (a
# 2 KB codebook of 256 2 x 2 texel blocks, then one index a block, twiddled), 4- and 8-bit palettes, YUV422, mipmaps with
# the smaller levels first (square textures only; VQ: one codebook, the levels' indices). The level by Pinedra's level of
# detail per 2 x 2 quad (SPEC §9.8.1) with the TSP's D adjust as a bias of log2(D / 4) (the D adjust scales the level's
# distance by D / 4; D = 4 is none): point sampling and bilinear take the nearest level, trilinear (filter modes 2 and 3,
# the chip's two passes A and B) mixes the two either side.

VRAM_MASK = 0x7FFFFF
_SPREAD = [sum(((x >> b) & 1) << (2 * b) for b in range(10)) for x in range(1024)]


def twiddled(x, y, w, h):
    m = w if w < h else h
    block = y // m if w < h else x // m
    return block * m * m + (_SPREAD[y % m] | (_SPREAD[x % m] << 1))


def mip_offset(w, fmt, vq):
    """the byte offset of the top level in a mipmapped texture of side w (the smaller levels first; 16 bits: the 1 x 1
    level at texel 3)"""
    if vq:
        off, s = 1, 2
        while s < w:
            off += (s // 2) * (s // 2)
            s *= 2
        return off
    texels, s = 3, 1
    while s < w:
        texels += s * s
        s *= 2
    return texels // 2 if fmt == 5 else texels if fmt == 6 else texels * 2


@dataclass(frozen=True)
class NativeDesc:
    base: int           # the texture's start in texture memory
    top: int            # level 0's data (after the codebook and the smaller levels)
    log2w: int
    log2h: int
    fmt: int            # 0 ARGB1555, 1 RGB565, 2 ARGB4444, 3 YUV422, 4 bump map, 5 PAL4, 6 PAL8
    vq: bool
    scan: bool          # in rows
    row: int            # texels a row (the stride, or the width)
    palbase: int
    wrap_s: int
    wrap_t: int
    linear: bool
    tops: tuple = ()     # each mip level's data, level 0 first
    lod_bias: int = 0    # S8.8 (the D adjust)
    trilinear: bool = False
    mask: int = VRAM_MASK    # the texture memory's offsets' mask (8 MB; 16 MB: 0xFFFFFF)

    @property
    def width(self):
        return 1 << self.log2w

    @property
    def height(self):
        return 1 << self.log2h


def native_desc(st, text_control, mask=VRAM_MASK):
    """the texture of a polygon's TSP and TCW words; mask: the texture memory's (8 MB, or 16 MB: 0xFFFFFF)"""
    tsp, tcw = st.tsp, st.tcw
    log2w, log2h = 3 + ((tsp >> 3) & 7), 3 + (tsp & 7)
    w = 1 << log2w
    fmt, vq, mip = (tcw >> 27) & 7, bool((tcw >> 30) & 1), bool(tcw >> 31)
    scan = fmt < 5 and not vq and bool((tcw >> 26) & 1)
    row = (text_control & 31) * 32 if scan and (tcw >> 25) & 1 else w
    base = ((tcw & 0x1FFFFF) << 3) & mask
    top = base + (2048 + (mip_offset(w, fmt, True) if mip else 0) if vq else
                  (mip_offset(w, fmt, False) if mip and not scan else 0))
    palbase = ((tcw >> 21) & 63) * 16 if fmt == 5 else ((tcw >> 25) & 3) * 256 if fmt == 6 else 0
    wraps = []
    for clamp, flip in ((P.CLAMP_U, P.FLIP_U), (P.CLAMP_V, P.FLIP_V)):
        wraps.append(WRAP_CLAMP if st.uv_mode & clamp else WRAP_MIRROR if st.uv_mode & flip else WRAP_REPEAT)
    tops = (top,)
    if mip and not scan and log2w == log2h:
        tops = tuple(base + (2048 + (mip_offset(w >> k, fmt, True) if w >> k > 1 else 0) if vq else
                             mip_offset(w >> k, fmt, False)) for k in range(log2w + 1))
    d_adj = st.mip_d
    bias = round(math.log2(d_adj / 4.0) * 256) if d_adj else 0
    return NativeDesc(base=base, top=top, log2w=log2w, log2h=log2h, fmt=fmt, vq=vq, scan=scan, row=row,
                      palbase=palbase, wrap_s=wraps[0], wrap_t=wraps[1], linear=bool(st.bilinear), tops=tops,
                      lod_bias=bias, trilinear=((st.tsp >> 13) & 3) >= 2, mask=mask)


def px16(t, fmt):
    if fmt == 0:
        return (expand5((t >> 10) & 31), expand5((t >> 5) & 31), expand5(t & 31), 255 if t & 0x8000 else 0)
    if fmt == 1:
        return (expand5(t >> 11), expand6((t >> 5) & 63), expand5(t & 31), 255)
    if fmt == 2:
        return (((t >> 8) & 15) * 17, ((t >> 4) & 15) * 17, (t & 15) * 17, (t >> 12) * 17)
    return (128, 128, 128, 255)                         # bump maps


def yuv(y, u, v):
    fy, fu, fv = float(y), float(u - 128), float(v - 128)
    c = lambda x: 0 if x < 0 else 255 if x > 255 else x
    return (c(int(fy + 1.375 * fv)), c(int(fy - 0.34375 * fu - 0.6875 * fv)), c(int(fy + 1.71875 * fu)), 255)


def fetch_native(vram16, vram, d, palette, i, j, k=0):
    w, h = max(d.width >> k, 1), max(d.height >> k, 1)
    top = d.tops[k] if k else d.top
    m = d.mask
    i, j = wrap(i, w, d.wrap_s), wrap(j, h, d.wrap_t)
    if d.vq:
        if w == 1:                                      # the 1 x 1 level: its own index, the block's first texel
            return px16(vram16[((d.base + 2 * (vram[top & m] * 4)) & m) >> 1], d.fmt)
        idx = vram[(top + twiddled(i >> 1, j >> 1, w >> 1, h >> 1)) & m]
        return px16(vram16[((d.base + 2 * (idx * 4 + (i & 1) * 2 + (j & 1))) & m) >> 1], d.fmt)
    if d.fmt == 5:
        t = twiddled(i, j, w, h)
        v = (vram[(top + (t >> 1)) & m] >> ((t & 1) * 4)) & 15
        return argb(palette[(d.palbase + v) & 1023])
    if d.fmt == 6:
        return argb(palette[(d.palbase + vram[(top + twiddled(i, j, w, h)) & m]) & 1023])
    if d.fmt == 3:
        i0 = i & ~1
        at = (lambda x: top + 2 * (j * d.row + x)) if d.scan else (lambda x: top + 2 * twiddled(x, j, w, h))
        p0, p1 = vram16[(at(i0) & m) >> 1], vram16[(at(i0 + 1) & m) >> 1]
        return yuv(p1 >> 8 if i & 1 else p0 >> 8, p0 & 255, p1 & 255)
    t = j * d.row + i if d.scan else twiddled(i, j, w, h)
    return px16(vram16[((top + 2 * t) & m) >> 1], d.fmt)


def _sample_level(vram16, vram, d, palette, u, v, k):
    u, v = u >> k, v >> k
    if not d.linear:
        return fetch_native(vram16, vram, d, palette, u >> 16, v >> 16, k)
    ub, vb = u - (1 << 15), v - (1 << 15)
    i0, j0 = ub >> 16, vb >> 16
    fu, fv = (ub >> 8) & 0xFF, (vb >> 8) & 0xFF
    t00 = fetch_native(vram16, vram, d, palette, i0, j0, k)
    t10 = fetch_native(vram16, vram, d, palette, i0 + 1, j0, k)
    t01 = fetch_native(vram16, vram, d, palette, i0, j0 + 1, k)
    t11 = fetch_native(vram16, vram, d, palette, i0 + 1, j0 + 1, k)
    return tuple(lerp8_bin(lerp8_bin(t00[c], t10[c], fu), lerp8_bin(t01[c], t11[c], fu), fv) for c in range(4))


def native_levels(d, lam):
    """(level, next level, U0.8 mix) for an S8.8 level of detail: level 0 when magnified or without mip levels"""
    last = len(d.tops) - 1
    if lam is None or last == 0 or lam <= 0:
        return 0, 0, 0
    if d.trilinear:
        l0 = min(lam >> 8, last)
        return l0, min(l0 + 1, last), 0 if l0 == last else lam & 0xFF
    l = min((lam + 128) >> 8, last)
    return l, l, 0


def sample_native(vram16, vram, d, palette, s16, t16, lam=None):
    """the texel for S16.16 texture coordinates and the quad's S8.8 level of detail (None: level 0)"""
    u, v = texel_coords(d, s16, t16)
    l0, l1, f = native_levels(d, lam)
    r0 = _sample_level(vram16, vram, d, palette, u, v, l0)
    if f == 0:
        return r0
    r1 = _sample_level(vram16, vram, d, palette, u, v, l1)
    return tuple(lerp8_bin(r0[c], r1[c], f) for c in range(4))
