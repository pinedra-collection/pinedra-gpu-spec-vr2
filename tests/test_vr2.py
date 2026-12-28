"""Pinedra GPU SPEC VR2 (doc/SPEC_VR2.md) and its model (model/pinedra/vr2): the records in memory, palettes,
the list order, the translucent list sorted per pixel, punch-through, guard-band clipping, fog at the vertices."""

from pinedra import Memory
from pinedra.vr2 import frame as P
from pinedra.vr2 import texture as T
from pinedra.vr2.lists import read_frame, decode_state, encode_state
from pinedra.vr2.host import write_frame
from pinedra.vr2.render import Options, draw_frame, fog_amount, fog_value_exact

W = H = 64
FAR = 1e-7


def state(**kw):
    s = dict(depth=P.GEQUAL, zwrite=1, src=P.ONE, dst=P.ZERO, shading=P.MODULATE, use_alpha=1, tex_alpha=1,
             bilinear=0, offset=0, flat=0, fog=P.FOG_NONE, uv_mode=0, mip_d=0, cull=0, tex=-1, palette=0)
    s.update(kw)
    return P.State(**s)


def quad(x0, y0, x1, y1, rhw, argb, u=(0.0, 1.0), v=(0.0, 1.0)):
    a = P.Vertex(x0, y0, rhw, u[0], v[0], argb, 0)
    b = P.Vertex(x1, y0, rhw, u[1], v[0], argb, 0)
    c = P.Vertex(x0, y1, rhw, u[0], v[1], argb, 0)
    d = P.Vertex(x1, y1, rhw, u[1], v[1], argb, 0)
    return [(a, b, c), (b, d, c)]


def frame(lists, states, textures=(), palette=None, fog_table=None, fog_color=0, fog_density=0.0):
    bg = P.Vertex(0, 0, FAR, 0, 0, 0xFF000000, 0)
    return P.Frame(lists=lists, states=list(states), textures=list(textures), background=(bg, bg, bg),
                   fog_table=fog_table or (0.0,) * 128, fog_color=fog_color, fog_density=fog_density,
                   palette=tuple(palette or [0] * 1024), width=W, height=H)


def pixel(rows, x, y):
    p = rows[y][x]
    return ((p >> 16) & 255, (p >> 8) & 255, p & 255)


def test_records_round_trip():
    st = state(depth=P.LESS, src=P.SRC_ALPHA, dst=P.INV_SRC_ALPHA, shading=P.DECAL_ALPHA, bilinear=1, offset=1,
               flat=1, fog=P.FOG_TABLE2, uv_mode=P.CLAMP_U | P.FLIP_V, cull=3, tex=0, palette=1000)
    tex = P.Texture(64, 16, P.PAL8, [bytes(64 * 16)])
    f = frame([[(0, quad(1.5, 2.25, 30, 40, 0.75, 0x80112233)[0])], [], []], [st], [tex])
    mem, words, fb, hdr = write_frame(f)
    hw = read_frame(mem, hdr)
    s = hw.states[0]
    assert (s.depth, s.zwrite, s.src, s.dst, s.shading, s.bilinear, s.offset, s.flat, s.fog, s.uv_mode, s.cull) == \
        (P.LESS, 1, P.SRC_ALPHA, P.INV_SRC_ALPHA, P.DECAL_ALPHA, 1, 1, 1, P.FOG_TABLE2, P.CLAMP_U | P.FLIP_V, 3)
    assert (s.textured, s.log2w, s.log2h, s.fmt, s.palette, s.levels) == (1, 6, 4, P.PAL8, 1000, 1)
    assert s.tex_base % 64 == 0
    assert hw.lists[0][0] == (0, f.lists[0][0][1]) and not hw.presort


def test_pal4_layout_and_palette():
    tex = P.Texture(32, 8, P.PAL4, [bytes((u + v) & 15 for v in range(8) for u in range(32))])
    mem = Memory(4096)
    used = T.upload(mem, 64, tex)
    assert used == 2 * 64                       # two blocks of 16 x 8 texels
    pal = [0] * 1024
    for i in range(16):
        pal[100 + i] = 0xFF000000 | (i << 16) | (2 * i << 8) | 3 * i
    d = T.make_desc(decode_state(*encode_state(state(tex=0, palette=100), 64, tex)[:3]))
    for u, v in ((0, 0), (3, 2), (17, 5), (31, 7)):
        i = (u + v) & 15
        assert T.fetch(mem, d, pal, u, v) == (i, 2 * i, 3 * i, 255)


def two_translucent():
    alpha = state(src=P.SRC_ALPHA, dst=P.INV_SRC_ALPHA, zwrite=0)
    tris = [(0, t) for t in quad(8, 8, 24, 24, 1.0, 0x80FF0000)] + \
           [(0, t) for t in quad(8, 8, 24, 24, 0.5, 0x8000FF00)]       # sent near first, far second
    return frame([[], [], tris], [alpha])


def test_translucent_sorted_per_pixel():
    f = two_translucent()
    # sorted: the far green first, then the red: green (0, 128, 0), red over it (128, 64, 0)
    assert pixel(draw_frame(f)[0], 12, 12) == (128, 64, 0)                         # the spec: a buffer of four
    assert pixel(draw_frame(f, Options(sort="pixel"))[0], 12, 12) == (128, 64, 0)
    # in the order sent (Options, or the header's PRESORT): red first, green over it
    assert pixel(draw_frame(f, Options(sort="order"))[0], 12, 12) == (64, 128, 0)
    assert pixel(draw_frame(f, presort=True)[0], 12, 12) == (64, 128, 0)


def test_translucent_behind_opaque_is_hidden():
    opaque = state()
    trans = state(src=P.SRC_ALPHA, dst=P.INV_SRC_ALPHA, zwrite=0)
    f = frame([[(0, t) for t in quad(0, 0, 32, 32, 1.0, 0xFF0000FF)], [],
               [(1, t) for t in quad(0, 0, 64, 64, 0.5, 0x80FF0000)]], [opaque, trans])
    rows = draw_frame(f)[0]
    assert pixel(rows, 10, 10) == (0, 0, 255)               # the translucent one is farther: depth GEQUAL fails
    assert pixel(rows, 40, 40) == (128, 0, 0)               # over the black background


def test_punch_through_cut_at_128():
    pt = state(src=P.ONE, dst=P.ZERO)
    tris = [(0, t) for t in quad(0, 0, 16, 16, 1.0, 0x7FFFFFFF)] + [(0, t) for t in quad(16, 0, 32, 16, 1.0, 0x80FFFFFF)]
    rows = draw_frame(frame([[], tris, []], [pt]))[0]
    assert pixel(rows, 8, 8) == (0, 0, 0)
    assert pixel(rows, 24, 8) == (255, 255, 255)


def test_guard_band_clipping_keeps_the_plane():
    # a triangle cut at a game's near plane: one corner 100 million pixels away
    st = state(shading=P.DECAL)
    far_tri = (P.Vertex(-1e8, -10, 1.0, 0, 0, 0xFF00FF00, 0), P.Vertex(200, -10, 1.0, 0, 0, 0xFF00FF00, 0),
               P.Vertex(200, 1e8, 1.0, 0, 0, 0xFF00FF00, 0))
    rows, r = draw_frame(frame([[(0, far_tri)], [], []], [st]))
    assert r.stats["clipped"] == 1
    assert pixel(rows, 10, 10) == (0, 255, 0) and pixel(rows, 63, 63) == (0, 255, 0)


def test_fragment_buffer_overflow_blends_the_farthest_early():
    alpha = state(src=P.SRC_ALPHA, dst=P.INV_SRC_ALPHA, zwrite=0)
    # sent near red, middle green, far blue: exact order far to near is blue, green, red
    tris = [(0, t) for rhw, col in ((1.0, 0x80FF0000), (0.5, 0x8000FF00), (0.25, 0x800000FF))
            for t in quad(8, 8, 24, 24, rhw, col)]
    f = frame([[], [], tris], [alpha])
    exact = pixel(draw_frame(f, Options(sort="pixel"))[0], 12, 12)
    assert pixel(draw_frame(f, Options(sort="buffer", layers=2))[0], 12, 12) == exact
    rows, one = draw_frame(f, Options(sort="buffer", layers=1))
    # one layer: green is blended when blue arrives, blue (farther) after it
    assert pixel(rows, 12, 12) != exact and one.stats["overflow"] == 2 * 16 * 16


def test_fog_amount_follows_the_table():
    table = tuple(i * 2 for i in range(128))                # 0, 2, ... 254
    for rhw in (0.001, 0.37, 1.0, 3.3, 77.0, 200.0, 1e6):
        exact = fog_value_exact(table, 1.0, rhw) * 255
        assert abs(fog_amount(table, 1.0, rhw) - exact) <= 0.5 + 1e-9
    assert fog_amount(table, 1.0, 0.5) == 0 and fog_amount(table, 1.0, 1000.0) == 254


def test_fog_at_the_vertices():
    st = state(fog=P.FOG_TABLE)
    tris = [(0, t) for t in quad(0, 0, 64, 64, 1.0, 0xFF000000)]
    f = frame([tris, [], []], [st], fog_table=(1.0,) * 128, fog_color=0xFFFF8000, fog_density=1.0)
    assert pixel(draw_frame(f)[0], 30, 30) == (255, 128, 0)


def test_walker_count_of_a_square():
    st = state()
    rows, r = draw_frame(frame([[(0, t) for t in quad(0, 0, 32, 32, 1.0, 0xFFFFFFFF)], [], []], [st]),
                         Options(clocks=True))
    t = r.walk[(0, 0)]
    assert t["or"] == 2 and t["op"] == 32 * 32 and t["oq"] >= 256


# --- the command-word front end (model/pinedra/vr2/ta.py) and the PowerVR2's texture memory -------------------------

import struct as _struct
from pinedra.vr2 import ta as TA
from pinedra.vr2.render import Renderer


def _fw(x):
    return _struct.unpack("<I", _struct.pack("<f", x))[0]


def _regs(bg_rgb=0x000000, depth=1e-6, shad_scale=0):
    """a register block with the background plane at tag address 0x100 of the 32-bit view (returned with it)"""
    regs = bytearray(0x2000)
    vram32 = bytearray(0x800000)
    _struct.pack_into("<I", regs, TA.ISP_BACKGND_T, (1 << 24) | ((0x100 // 4) << 3))    # skip 1: x, y, z, colour
    _struct.pack_into("<f", regs, TA.ISP_BACKGND_D, depth)
    _struct.pack_into("<I", regs, TA.FOG_DENSITY, 0x807F)
    _struct.pack_into("<I", regs, TA.FPU_SHAD_SCALE, shad_scale)
    _struct.pack_into("<3I", vram32, 0x100, 0, 0, 0)
    for k in range(3):
        _struct.pack_into("<3fI", vram32, 0x10C + 16 * k, 0.0, 0.0, depth, 0xFF000000 | bg_rgb)
    return bytes(regs), bytes(vram32)


def test_twiddled_order_and_vq():
    from pinedra.vr2.texture import twiddled, native_desc, fetch_native
    assert [[twiddled(x, y, 4, 4) for x in range(4)] for y in range(4)] == \
        [[0, 2, 8, 10], [1, 3, 9, 11], [4, 6, 12, 14], [5, 7, 13, 15]]
    assert twiddled(9, 3, 16, 8) == 64 + twiddled(1, 3, 8, 8)            # squares of the shorter side, one after another
    # an 8 x 8 VQ RGB565 texture: codebook entry 5 is four colours, every index 5
    vram = bytearray(0x800000)
    book = [0xF800, 0x07E0, 0x001F, 0xFFFF]                             # texels (0,0) (0,1) (1,0) (1,1)
    _struct.pack_into("<4H", vram, 0x1000 + 5 * 8, *book)
    for i in range(16):
        vram[0x1000 + 2048 + i] = 5
    st = TA.TaState.of(1 << 3, 0, (0 << 3) | 0, (1 << 30) | (1 << 27) | (0x1000 >> 3))
    d = native_desc(st, 0)
    v16 = memoryview(vram).cast("H")
    assert fetch_native(v16, vram, d, None, 0, 0) == (255, 0, 0, 255)
    assert fetch_native(v16, vram, d, None, 0, 1) == (0, 255, 0, 255)
    assert fetch_native(v16, vram, d, None, 1, 0) == (0, 0, 255, 255)
    assert fetch_native(v16, vram, d, None, 7, 7) == (255, 255, 255, 255)


def test_ta_strip_and_sprite():
    regs, vram32 = _regs(bg_rgb=0x0000FF)
    words = []
    # an opaque, untextured, packed-colour polygon (PCW: polygon, list 0, gouraud), ISP: depth always, cull none
    pcw = (4 << 29) | (0 << 24) | (1 << 1)
    words += [pcw, 7 << 29, (1 << 29) | (0 << 26) | (1 << 20), 0, 0, 0, 0, 0]
    # a strip of four vertices (kind 0): a 32 x 32 square at the top left, red
    for k, (x, y) in enumerate(((0, 0), (32, 0), (0, 32), (32, 32))):
        end = 1 << 28 if k == 3 else 0
        words += [(7 << 29) | end, _fw(x), _fw(y), _fw(1.0), 0, 0, 0xFFFF0000, 0]
    words += [0] * 8                                                    # end of list
    # a translucent sprite, green at half alpha, 16 x 16 at (40, 40)
    words += [(5 << 29) | (2 << 24), 7 << 29, (4 << 29) | (5 << 26) | (1 << 20), 0, 0x8000FF00, 0, 0, 0]
    x0, y0, x1, y1 = 40.0, 40.0, 56.0, 56.0
    words += [7 << 29 | 1 << 28, _fw(x0), _fw(y0), _fw(1.0), _fw(x1), _fw(y0), _fw(1.0), _fw(x1), _fw(y1), _fw(1.0),
              _fw(x0), _fw(y1), 0, 0, 0, 0]
    words += [0] * 8
    ta = _struct.pack("<%dI" % len(words), *words)
    f = TA.parse(ta, regs, bytes(0x800000), vram32)
    assert [len(l) for l in f.lists] == [2, 0, 2] and f.stats["strips"] == 1
    mem = Memory(0x800000)
    rows = Renderer(mem, None, 64, 64, Options(), frame=f).render()
    assert pixel(rows, 10, 10) == (255, 0, 0) and pixel(rows, 60, 10) == (0, 0, 255)       # the strip, the background
    # the sprite over blue: green at alpha 128 with 1 - alpha of the blue
    assert pixel(rows, 48, 48) == (0, 128, 127)


def test_modifier_volume_shadows_the_surface_inside():
    regs, vram32 = _regs(shad_scale=0x100 | 128)                        # intensity mode, half
    words = []
    # an opaque white 32 x 32 square at 1/w 0.5, Shadow bit (7) set; and one beside it without
    for x0, shadow in ((0, 1 << 7), (32, 0)):
        words += [(4 << 29) | (1 << 1) | shadow, 7 << 29, (1 << 29) | (1 << 20), 0, 0, 0, 0, 0]
        for k, (x, y) in enumerate(((x0, 0), (x0 + 32, 0), (x0, 32), (x0 + 32, 32))):
            words += [(7 << 29) | (1 << 28 if k == 3 else 0), _fw(x), _fw(y), _fw(0.5), 0, 0, 0xFFFFFFFF, 0]
    words += [0] * 8
    # an opaque modifier volume over x 8..56, y 8..24: its front face at 1/w 1.0 (in front of the squares), its back
    # face at 0.25 (behind): every covered pixel sees one face in front, odd, inside
    def face(z):
        a, b, c, d = (8, 8), (56, 8), (8, 24), (56, 24)
        return [(a, b, c), (b, d, c)]
    def tri_words(t, z):
        return [7 << 29] + [_fw(v) for p in t for v in (p[0], p[1], z)] + [0] * 6
    words += [(4 << 29) | (1 << 24), 0, 0, 0, 0, 0, 0, 0]               # header: instruction 0
    for t in face(1.0):
        words += tri_words(t, 1.0)
    words += [(4 << 29) | (1 << 24) | (1 << 6), 1 << 29, 0, 0, 0, 0, 0, 0]  # the last polygon: inside
    for t in face(0.25):
        words += tri_words(t, 0.25)
    words += [0] * 8
    f = TA.parse(_struct.pack("<%dI" % len(words), *words), regs, bytes(0x800000), vram32)
    assert len(f.modvols[0]) == 2 and f.stats["modvol_triangles"][0] == 4
    rows = Renderer(Memory(0x800000), None, 64, 64, Options(), frame=f).render()
    assert pixel(rows, 16, 16) == (128, 128, 128)                       # inside, Shadow bit: halved
    assert pixel(rows, 16, 28) == (255, 255, 255)                       # below the volume
    assert pixel(rows, 40, 16) == (255, 255, 255)                       # inside, no Shadow bit


def test_modifier_volume_leaves_the_fog_its_share():
    # §6.11 (PV20): a fogged pixel in a volume: what the fog put in stays, the rest is scaled
    regs, vram32 = _regs(shad_scale=0x100 | 128)                        # intensity mode, half
    regs = bytearray(regs)
    _struct.pack_into("<I", regs, TA.FOG_COL_RAM, 0x0000FF00)           # green fog
    _struct.pack_into("<128I", regs, TA.FOG_TABLE, *([0x8080] * 128))   # the amount 128 at every depth
    words = []
    # three opaque white squares with the Shadow bit: table fog, "table 2" (the fog colour alone), no fog
    for x0, fog in ((0, 0), (32, 3), (64, 2)):
        words += [(4 << 29) | (1 << 1) | (1 << 7), 7 << 29, (1 << 29) | (1 << 20) | (fog << 22), 0, 0, 0, 0, 0]
        for k, (x, y) in enumerate(((x0, 0), (x0 + 32, 0), (x0, 32), (x0 + 32, 32))):
            words += [(7 << 29) | (1 << 28 if k == 3 else 0), _fw(x), _fw(y), _fw(0.5), 0, 0, 0xFFFFFFFF, 0]
    words += [0] * 8
    def tri_words(t, z):
        return [7 << 29] + [_fw(v) for q in t for v in (q[0], q[1], z)] + [0] * 6
    a, b, c, d = (8, 8), (88, 8), (8, 24), (88, 24)                     # a volume over all three, y 8..24
    words += [(4 << 29) | (1 << 24), 0, 0, 0, 0, 0, 0, 0]
    for t in ((a, b, c), (b, d, c)):
        words += tri_words(t, 1.0)
    words += [(4 << 29) | (1 << 24) | (1 << 6), 1 << 29, 0, 0, 0, 0, 0, 0]
    for t in ((a, b, c), (b, d, c)):
        words += tri_words(t, 0.25)
    words += [0] * 8
    f = TA.parse(_struct.pack("<%dI" % len(words), *words), bytes(regs), bytes(0x800000), vram32)
    rows = Renderer(Memory(0x800000), None, 96, 64, Options(), frame=f).render()
    assert pixel(rows, 16, 28) == (127, 255, 127)                       # fogged, below the volume: half white, half green
    # inside: the white half is halved, the fog's half stays (the share 64 of 127, the constant (0, 128, 0)):
    # (127 x 128 + 0 x 129 + 128) >> 8 and (255 x 128 + 128 x 129 + 128) >> 8
    assert pixel(rows, 16, 16) == (64, 192, 64)
    assert pixel(rows, 48, 16) == (0, 255, 0) == pixel(rows, 48, 28)    # table 2: the fog colour, not shaded
    assert pixel(rows, 80, 16) == (128, 128, 128) and pixel(rows, 80, 28) == (255, 255, 255)   # no fog: as before


def test_mip_levels_by_level_of_detail():
    from pinedra.vr2.texture import native_desc, sample_native, twiddled
    vram = bytearray(0x800000)
    colours = [0xF800, 0x07E0, 0x001F, 0xFFFF]                         # level 0 red, 1 green, 2 blue, 3 white
    tcw = (1 << 31) | (1 << 27) | (0x2000 >> 3)                        # mipmapped, RGB565, twiddled
    st = TA.TaState.of(1 << 3, 0, 4 << 8, tcw)                         # 8 x 8, point sampled, D adjust 4
    d = native_desc(st, 0)
    assert len(d.tops) == 4 and d.lod_bias == 0
    for k, top in enumerate(d.tops):
        n = 8 >> k
        for j in range(n):
            for i in range(n):
                _struct.pack_into("<H", vram, top + 2 * twiddled(i, j, n, n), colours[k])
    v16 = memoryview(vram).cast("H")
    s = t = 1 << 15                                                     # the middle of the texture
    got = [sample_native(v16, vram, d, None, s, t, lam) for lam in (-256, 0, 256, 512, 768, 1024)]
    assert got == [(255, 0, 0, 255), (255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (255, 255, 255, 255),
                   (255, 255, 255, 255)]


def test_texture_memory_of_16_mb():
    """SPEC_VR2 §2, PV22: a NAOMI board's texture memory: offsets modulo 16 MB, the 32-bit path's interleave kept in each
    8 MB half, the frame descriptor's field word saying which (bit 3)"""
    from pinedra.vr2.render import draw_ta_frame
    from pinedra.vr2.texture import native_desc, fetch_native
    assert TA.map32(0x400104) == TA.map32(0x400104, 0xFFFFFF) == (0x104 << 1) | 4
    assert TA.map32(0xC00104, 0xFFFFFF) == 0x800000 | (0x104 << 1) | 4       # the upper half: bit 23 stays
    # a texture at 0xC00000: in 8 MB the address is 0x400000
    for size, want in ((0x800000, (0, 0, 255, 255)), (0x1000000, (255, 0, 0, 255))):
        vram = bytearray(size)
        _struct.pack_into("<H", vram, 0x400000, 0x001F)
        if size > 0x800000:
            _struct.pack_into("<H", vram, 0xC00000, 0xF800)
        d = native_desc(TA.TaState.of(1 << 3, 0, 0, (1 << 27) | (0xC00000 >> 3)), 0, size - 1)
        assert fetch_native(memoryview(vram).cast("H"), vram, d, None, 0, 0) == want
    # a frame through the ring: the background plane in the upper half's second bank (PARAM_BASE 0xC00000), read through
    # the 32-bit path; the same registers with 8 MB find the plane at 0x400100
    regs = bytearray(_regs()[0])
    _struct.pack_into("<I", regs, TA.PARAM_BASE, 0xC00000)
    ta = _struct.pack("<8I", *([0] * 8))
    for size, want in ((0x800000, (0, 0, 255)), (0x1000000, (255, 0, 0))):
        vram32 = bytearray(size)
        for at, rgb in ((0x400100, 0x0000FF), (0xC00100, 0xFF0000)):
            if at < size:
                for k in range(3):
                    _struct.pack_into("<3fI", vram32, at + 12 + 16 * k, 0.0, 0.0, 1e-6, 0xFF000000 | rgb)
        rows, r = draw_ta_frame(ta, bytes(regs), bytes(size), bytes(vram32), width=64, height=64)
        assert pixel(rows, 20, 20) == want, (size, pixel(rows, 20, 20))


def test_ta_frame_through_the_ring():
    """SPEC_VR2 §2: VR2_TA_FRAME with a frame descriptor; a runtime's separate 32-bit view mirrored (§4)"""
    from pinedra.vr2.render import draw_ta_frame
    regs, vram32 = _regs(bg_rgb=0x00FF00)
    words = [(4 << 29) | (1 << 1), 7 << 29, (1 << 29) | (1 << 20), 0, 0, 0, 0, 0]
    for k, (x, y) in enumerate(((0, 0), (16, 0), (0, 16), (16, 16))):
        words += [(7 << 29) | (1 << 28 if k == 3 else 0), _fw(x), _fw(y), _fw(1.0), 0, 0, 0xFFFF0000, 0]
    words += [0] * 8
    rows, r = draw_ta_frame(_struct.pack("<%dI" % len(words), *words), regs, bytes(0x800000), vram32, width=64, height=64)
    assert pixel(rows, 4, 4) == (255, 0, 0) and pixel(rows, 40, 40) == (0, 255, 0)


def test_depth_codes_r5():
    from pinedra.vr2.render import r5
    import math
    import struct
    assert r5(1.0) == 1.0
    assert r5(1.0 + 2.0 ** -17) == 1.0                      # rounded down to 16 fraction bits
    assert r5(1.0 + 2.0 ** -16) == 1.0 + 2.0 ** -16
    assert r5(0.0) == 0.0 and r5(-1.0) == 0.0
    assert r5(2.0 ** -127) == 0.0 and r5(2.0 ** -126) == 2.0 ** -126
    assert r5(2.0 ** 130) == math.ldexp(0x1FFFF, 111)
    for v in (0.1, 3.7, 1e-20, 12345.678):                  # binary32's bits 30-7, its value
        b = struct.unpack("<I", struct.pack("<f", r5(v)))[0]
        assert b & 0x7F == 0 and r5(v) <= v < r5(v) + math.ldexp(1.0, math.frexp(v)[1] - 17)


def test_ta_frame_streamed_and_two_register_blocks():
    """SPEC_VR2 §2 (PV18): a streamed frame (its length in a fill word) draws as the whole one; the render's register
    block gives the background, the block at 8 the front end's fog"""
    from pinedra.vr2.render import draw_ta_frame
    regs, vram32 = _regs(bg_rgb=0x00FF00)
    words = [(4 << 29) | (1 << 1), 7 << 29, (1 << 29) | (1 << 20), 0, 0, 0, 0, 0]
    for k, (x, y) in enumerate(((0, 0), (16, 0), (0, 16), (16, 16))):
        words += [(7 << 29) | (1 << 28 if k == 3 else 0), _fw(x), _fw(y), _fw(1.0), 0, 0, 0xFFFF0000, 0]
    words += [0] * 8
    ta = _struct.pack("<%dI" % len(words), *words)
    whole, _ = draw_ta_frame(ta, regs, bytes(0x800000), vram32, width=64, height=64)
    streamed, _ = draw_ta_frame(ta, regs, bytes(0x800000), vram32, width=64, height=64, stream=True)
    assert streamed == whole
    regs_b, vram32_b = _regs(bg_rgb=0x0000FF)
    regs_b = bytearray(regs_b)
    _struct.pack_into("<I", regs_b, TA.FOG_DENSITY, 0x8001)
    rows, r = draw_ta_frame(ta, regs, bytes(0x800000), vram32_b, width=64, height=64, stream=True, regs_b=bytes(regs_b))
    assert pixel(rows, 4, 4) == (255, 0, 0) and pixel(rows, 40, 40) == (0, 0, 255)
    assert r.f.fog_density == 2.0 ** 127                 # the front end's block's 0x807F, not the render's 0x8001



def test_ta_frame_as_fields():
    """SPEC_VR2 §6.13 (PV19): a frame drawn as a field has the frame's even (odd) lines: each corner's y halved and
    moved a quarter of a line, so the field's line n is sampled where the frame's line 2n (2n + 1) is"""
    from pinedra.vr2.render import draw_ta_frame
    regs, vram32 = _regs(bg_rgb=0x00FF00)

    def strip(corners, argb):
        w = [(4 << 29) | (1 << 1), 7 << 29, (1 << 29) | (1 << 20), 0, 0, 0, 0, 0]
        for k, (x, y) in enumerate(corners):
            w += [(7 << 29) | (1 << 28 if k == len(corners) - 1 else 0), _fw(x), _fw(y), _fw(1.0), 0, 0, argb, 0]
        return w

    def draw(words, **kw):
        words = words + [0] * 8                                         # end of list
        ta = _struct.pack("<%dI" % len(words), *words)
        return draw_ta_frame(ta, regs, bytes(0x800000), vram32, width=64, height=64, **kw)[0]

    # corners on whole lines: the fields are the frame's lines exactly; a strip one line high (the frame's line 7) is
    # in the odd field alone, on its line 3
    words = strip(((4, 4), (40, 4), (4, 20), (40, 20)), 0xFFFF0000) + strip(((44, 7), (60, 7), (44, 8), (60, 8)), 0xFF0000FF)
    whole = draw(words)
    fields = [draw(words, field=p) for p in (0, 1)]
    for p in (0, 1):
        assert len(fields[p]) == 32
        assert fields[p] == whole[p::2]
    assert pixel(fields[1], 50, 3) == (0, 0, 255) and all(pixel(fields[0], 50, n) == (0, 255, 0) for n in range(32))
    # corners anywhere: the same but for pixels on an edge (a corner's y is halved after its rounding to 1/256)
    words = strip(((5.3, 3.7), (58.1, 10.2), (20.6, 55.9)), 0xFFFF0000)
    whole = draw(words)
    for p in (0, 1):
        f = draw(words, field=p)
        off = sum(a != b for ra, rb in zip(f, whole[p::2]) for a, b in zip(ra, rb))
        inside = sum(px != 0xFF00FF00 for row in f for px in row)
        assert inside > 400 and off <= 4, (p, inside, off)
