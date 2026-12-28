"""The host's side of the variant (informative, used by the tests and tools/vr2): a port's frame
(frame.Frame) written into the core's memory as doc/SPEC_VR2.md lays it out, and the packets that draw it."""

import struct

from ..memory import Memory
from ..commands import CommandWriter, header
from . import frame as P
from . import texture as T
from .lists import (OP_VR2_FRAME, HEADER_BYTES, STATE_BYTES, TRIANGLE_BYTES, PRESORT, encode_state)


def align(n, a):
    return (n + a - 1) // a * a


def write_frame(frame, presort=False):
    """Returns (memory, the ring's words, the framebuffer's address, the header's address)."""
    at = 64
    hdr = at
    at += HEADER_BYTES
    pal = at
    at += 4096
    states = at
    at += STATE_BYTES * len(frame.states)
    list_at = []
    for tl in frame.lists:
        list_at.append(at)
        at += TRIANGLE_BYTES * len(tl)
    at = align(at, 64)
    tex_at = []
    for t in frame.textures:
        tex_at.append(at)
        at += T.level_bytes(t.fmt, t.width, t.height)
    fb = align(at, 64)
    at = fb + frame.width * frame.height * 4 + 64
    mem = Memory(at)
    for t, a in zip(frame.textures, tex_at):
        T.upload(mem, a, t)
    struct.pack_into("<1024I", mem.data, pal, *frame.palette)
    for i, st in enumerate(frame.states):
        tex = frame.textures[st.tex] if st.tex >= 0 else None
        struct.pack_into("<4I", mem.data, states + STATE_BYTES * i,
                         *encode_state(st, tex_at[st.tex] if tex is not None else 0, tex))
    for tl, a in zip(frame.lists, list_at):
        for i, (st, verts) in enumerate(tl):
            r = a + TRIANGLE_BYTES * i
            struct.pack_into("<HH", mem.data, r, st, 0)
            for k, v in enumerate(verts):
                struct.pack_into("<5f2I", mem.data, r + 4 + 28 * k, v.x, v.y, v.rhw, v.u, v.v, v.base, v.offset)
    struct.pack_into("<10I", mem.data, hdr, states, list_at[0], len(frame.lists[0]), list_at[1],
                     len(frame.lists[1]), list_at[2], len(frame.lists[2]), pal, PRESORT if presort else 0,
                     frame.fog_color)
    struct.pack_into("<f", mem.data, hdr + 40, frame.fog_density)
    for k, v in enumerate(frame.background):
        struct.pack_into("<5f2I", mem.data, hdr + 44 + 28 * k, v.x, v.y, v.rhw, v.u, v.v, v.base, v.offset)
    mem.data[hdr + 128:hdr + 256] = bytes(min(255, max(0, round(t * 255))) for t in frame.fog_table)
    cw = CommandWriter()
    cw.set_fb(fb, frame.width, frame.height, frame.width * 4)
    cw.words += [header(OP_VR2_FRAME), hdr]
    cw.frame_end()
    return mem, cw.words, fb, hdr


def mirror_object_area(regs, vram64, vram32):
    """For a runtime that keeps the 32-bit view of texture memory apart (SPEC_VR2 §4): the background plane's polygon and
    the region array's first tile copied into the 64-bit view at the 32-bit path's offsets. Returns the 64-bit view."""
    from .ta import map32, vram_mask, REGION_BASE, PARAM_BASE, ISP_BACKGND_T
    out = bytearray(vram64)
    mask = vram_mask(vram64)
    reg = lambda o: struct.unpack_from("<I", regs, o)[0]
    def copy(a, words):
        for k in range(words):
            w = (a + 4 * k) & mask
            out[map32(w, mask):map32(w, mask) + 4] = vram32[w:w + 4]
    tag = reg(ISP_BACKGND_T)
    # three control words, then the tag offset's vertices and the plane's three, 3 + skip words each
    copy(((reg(PARAM_BASE) & 0xF00000) + ((tag >> 3) & 0x1FFFFF) * 4), 3 + ((tag & 7) + 3) * (3 + ((tag >> 24) & 7)))
    copy(reg(REGION_BASE), 6)
    return bytes(out)


def write_ta_frame(ta, regs, vram, width=640, height=480, stream=False, regs_b=None, field=None):
    """A frame as the chip receives it (SPEC_VR2 §2): the TA's parameters, the register block, the texture memory, written
    into the core's memory with a frame descriptor. stream: the parameters' length in a fill word (complete), as a
    runtime that streams them leaves it (PV18); regs_b: a render's register block of its own; field (0, 1): the
    descriptor's field word (§6.13), width and height then the field's framebuffer's. Returns (memory, the ring's words,
    the framebuffer's address). A texture memory of 16 MB sets the field word's bit 3 (PV22)."""
    from .lists import OP_VR2_TA_FRAME
    from .ta import FIELD_VRAM16, vram_mask
    fword = (0 if field is None else 1 | (field << 1)) | (FIELD_VRAM16 if vram_mask(vram) == 0xFFFFFF else 0)
    desc = 64
    fill_at = 96
    regs_at = 128
    regs_b_at = align(regs_at + 0x2000, 64) if regs_b is not None else 0
    ta_at = align((regs_b_at or regs_at) + 0x2000, 64)
    vram_at = align(ta_at + len(ta), 64)
    fb = align(vram_at + len(vram), 64)
    mem = Memory(fb + width * height * 4 + 64)
    mem.data[regs_at:regs_at + 0x2000] = regs[:0x2000]
    if regs_b is not None:
        mem.data[regs_b_at:regs_b_at + 0x2000] = regs_b[:0x2000]
    mem.data[ta_at:ta_at + len(ta)] = ta
    mem.data[vram_at:vram_at + len(vram)] = vram
    struct.pack_into("<8I", mem.data, desc, ta_at, 0 if stream else len(ta), regs_at, vram_at, fill_at if stream else 0,
                     regs_b_at, fword, 0)
    if stream:
        struct.pack_into("<I", mem.data, fill_at, 0x80000000 | len(ta))
    cw = CommandWriter()
    cw.set_fb(fb, width, height, width * 4)
    cw.words += [header(OP_VR2_TA_FRAME), desc]
    cw.frame_end()
    return mem, cw.words, fb
