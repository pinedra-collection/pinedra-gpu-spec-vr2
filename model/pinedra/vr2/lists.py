"""The variant's list reader: a frame's header, state table and triangle lists decoded from the core's memory
as doc/SPEC_VR2.md §3 to §5 lay them out."""

import struct
from dataclasses import dataclass

from . import frame as P

OP_VR2_FRAME = 0x08            # SPEC_VR2 §2: word 1 = a list frame's header (appendix A)
OP_VR2_TA_FRAME = 0x09         # SPEC_VR2 §2: word 1 = a frame descriptor (the TA's parameters, registers, texture memory)
HEADER_BYTES = 256
STATE_BYTES = 16
TRIANGLE_BYTES = 88
VERTEX_BYTES = 28
PRESORT = 1                     # header flags


@dataclass(frozen=True)
class HwState:
    """A state record (SPEC_VR2 §5), decoded."""
    depth: int
    zwrite: int
    src: int
    dst: int
    shading: int
    use_alpha: int
    tex_alpha: int
    bilinear: int
    offset: int
    flat: int
    fog: int
    uv_mode: int
    mip_d: int
    cull: int
    textured: int
    tex_base: int
    log2w: int
    log2h: int
    fmt: int
    palette: int
    levels: int


@dataclass
class HwFrame:
    lists: list             # [opaque, punch-through, translucent]: (state index, (Vertex, Vertex, Vertex))
    states: list            # HwState
    background: tuple       # three Vertex
    fog_table: bytes        # 128 entries, 0 to 255
    fog_color: int          # ARGB
    fog_density: float      # binary32
    palette: tuple          # 1024 ARGB words, as loaded at the frame's start
    presort: bool


def decode_state(w0, w1, w2):
    return HwState(depth=w0 & 7, zwrite=(w0 >> 3) & 1, src=(w0 >> 4) & 7, dst=(w0 >> 7) & 7,
                   shading=(w0 >> 10) & 3, use_alpha=(w0 >> 12) & 1, tex_alpha=(w0 >> 13) & 1,
                   bilinear=(w0 >> 14) & 1, offset=(w0 >> 15) & 1, flat=(w0 >> 16) & 1, fog=(w0 >> 17) & 3,
                   uv_mode=(w0 >> 19) & 15, mip_d=(w0 >> 23) & 15, cull=(w0 >> 27) & 3, textured=(w0 >> 29) & 1,
                   tex_base=w1, log2w=w2 & 15, log2h=(w2 >> 4) & 15, fmt=(w2 >> 8) & 7, palette=(w2 >> 12) & 1023,
                   levels=((w2 >> 22) & 15) + 1)


def encode_state(st, tex_base, tex):
    """A port's state (frame.State) and its texture's place as the record's four words (host side)."""
    w0 = (st.depth & 7) | ((st.zwrite & 1) << 3) | ((st.src & 7) << 4) | ((st.dst & 7) << 7) | \
         ((st.shading & 3) << 10) | ((st.use_alpha & 1) << 12) | ((st.tex_alpha & 1) << 13) | \
         ((st.bilinear & 1) << 14) | ((st.offset & 1) << 15) | ((st.flat & 1) << 16) | ((st.fog & 3) << 17) | \
         ((st.uv_mode & 15) << 19) | ((st.mip_d & 15) << 23) | ((st.cull & 3) << 27)
    w1 = w2 = 0
    if tex is not None:
        w0 |= 1 << 29
        w1 = tex_base
        w2 = (tex.width.bit_length() - 1) | ((tex.height.bit_length() - 1) << 4) | (tex.fmt << 8) | \
             ((st.palette & 1023) << 12) | (((len(tex.levels) - 1) & 15) << 22)
    return (w0, w1, w2, 0)


def read_vertex(mem, addr):
    x, y, rhw, u, v, base, offs = struct.unpack_from("<5f2I", mem.data, addr)
    return P.Vertex(x, y, rhw, u, v, base, offs)


def read_frame(mem, addr):
    d = mem.data
    states_at, o_at, o_n, p_at, p_n, t_at, t_n, pal_at, flags, fog_color = struct.unpack_from("<10I", d, addr)
    density, = struct.unpack_from("<f", d, addr + 40)
    background = tuple(read_vertex(mem, addr + 44 + VERTEX_BYTES * k) for k in range(3))
    fog_table = bytes(d[addr + 128:addr + 256])
    palette = struct.unpack_from("<1024I", d, pal_at)
    lists = []
    used = set()
    for at, n in ((o_at, o_n), (p_at, p_n), (t_at, t_n)):
        tl = []
        for i in range(n):
            r = at + TRIANGLE_BYTES * i
            st, = struct.unpack_from("<H", d, r)
            used.add(st)
            tl.append((st, tuple(read_vertex(mem, r + 4 + VERTEX_BYTES * k) for k in range(3))))
        lists.append(tl)
    n_states = max(used) + 1 if used else 0
    states = [decode_state(*struct.unpack_from("<3I", d, states_at + STATE_BYTES * i)) for i in range(n_states)]
    return HwFrame(lists=lists, states=states, background=background, fog_table=fog_table, fog_color=fog_color,
                   fog_density=density, palette=palette, presort=bool(flags & PRESORT))
