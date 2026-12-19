#!/usr/bin/env python3
"""The VR2 front end's arithmetic engine (doc/VR2_RTL.md §1 step 6, decision R3): its instructions, the programs, and
a reference executor that runs them on the decoder's tokens. The programs are checked here against the model's
front-end output (render.py's fe_trace, tools/vr2/fe_trace.py) before the RTL runs the same microcode, as setup's
programs are (tools/setup_ucode.py).

The engine: a register file of 512 binary32 or integer words, binary32 add, multiply and divide by Pinedra's rules
(SPEC §2: model/pinedra/f32.py), conversions, the fog table, compares into flags, branches, calls, and index registers
over two buffers of clipped vertices. A token's words are loaded into r0 (its list) and r1 up, the floats among them
read by Pinedra's rules (SPEC_VR2 PV15); headers set the state the programs branch on (the culling mode, flat shading,
table fog) and pass on.

  fe_ucode.py check PREFIX...     run the programs on PREFIX.tokens with PREFIX.frame, compare with PREFIX.draw
  fe_ucode.py rom OUT.hex         the microcode for the RTL (and vr2_fe_ops.svh beside it)
  fe_ucode.py stream PREFIX...    PREFIX.out: the engine's output in its order, for the RTL's bench"""

import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "model"))

from pinedra import f32 as F  # noqa: E402

# ---------------------------------------------------------------- registers
TOK = 0                         # r0 the token's list, r1 up its words
C_TINY, C_DENS, C_G, C_NG, C_ZERO, C_ONE_I = 32, 33, 34, 35, 36, 37
QR = 63                         # the divider's result: FDIV writes it (not the register file), r63 reads it
T = 64                          # scratch r64 up
BUF = (128, 256)                # the clip buffers: 8 vertices of 16 words each
# a buffered vertex: 0 x, 1 y, 2 1/w, 3 u/w... (u x 1/w), 4 v x 1/w, 5-12 the colours r g b a and the offset's r g b a
# as binary32, 13 u, 14 v, 15 1 for a corner as sent (its u and v kept), 0 for one the clipping made
VX, VY, VW, VUW, VVW, VCOL, VU, VV, VSENT = 0, 1, 2, 3, 4, 5, 13, 14, 15
GUARD = 0x45800000              # 4096.0

# operand modes
D, SI, SJ, DK = 0, 1, 2, 3      # direct; the source buffer's vertex I or J; the destination buffer's vertex K
OB, OBO = 4, 5                  # destinations only: the output buffer's slot d, or d + 8 x O
# A write to r0-r21 also writes the output buffer (r0 to slot 0, r[1 + 7k + f] to slot 1 + 8k + f, f < 7): a TRI token's
# words, loaded into r0-r21, stand in a DRAW token's places, so a triangle's program writes only what changes.

# opcodes
OPS = ["NOP", "FADD", "FSUB", "FMUL", "FDIV", "CVT", "FOG", "BYTEF", "CLAMP", "SHLOR", "MOV", "MOVI", "FCMP", "FCMPA",
       "ICMP", "EMIT", "BR", "CALL", "RET", "END", "SETX", "INCX", "CPYJI", "NFROMK", "JFROMN", "ICMPN", "SWAP",
       "CULL", "GCHK", "PCHK", "CLRS"]
# CULL a: EQ when the doubled area a culls the triangle (§6.3, by the state's mode and the threshold r32);
# GCHK a, b: the sticky bit S set when |a| or |b| is beyond the guard band (r34), U when either is 2^64 or more (PV16);
# PCHK a: the sticky bit P set when a is not above 0; CLRS: all three cleared
OP = {n: i for i, n in enumerate(OPS)}
CONDS = ["AL", "EQ", "NE", "LT", "LE", "GT", "GE", "CULL0", "CULL2", "CULL3", "FLAT", "NFLAT", "FOG", "NFOG", "S", "P", "U"]
CC = {n: i for i, n in enumerate(CONDS)}
XREGS = {"I": 0, "J": 1, "K": 2, "O": 3, "N": 4}


class Ins:
    __slots__ = ("op", "d", "a", "b", "md", "ma", "mb", "imm", "cond", "target")

    def __init__(self, op, d=0, a=0, b=0, md=D, ma=D, mb=D, imm=0, cond="AL", target=None):
        self.op, self.d, self.a, self.b = op, d, a, b
        self.md, self.ma, self.mb = md, ma, mb
        self.imm, self.cond, self.target = imm, cond, target


class Asm:
    def __init__(self):
        self.code, self.labels = [], {}

    def label(self, name):
        assert name not in self.labels, name
        self.labels[name] = len(self.code)

    def __call__(self, *args, **kw):
        self.code.append(Ins(*args, **kw))

    def link(self):
        for ins in self.code:
            if ins.target is not None and not isinstance(ins.target, int):
                ins.target = self.labels[ins.target]
        return self.code


# ---------------------------------------------------------------- programs
def programs():
    A = Asm()
    t = [T + k for k in range(64)]
    corner = lambda k, f: 1 + 7 * k + f        # a TRI token's corner k: 0 x, 1 y, 2 1/w, 3 u, 4 v, 5 base, 6 offset

    # --- a triangle token: CALL tri, END
    A.label("tri_token")
    A("CALL", target="tri")
    A("END")

    # --- the triangle in r1-r21 (from a TRI token or a sprite): culling (§6.3), the guard band (§6.4), the corners
    A.label("tri")
    A("CLRS")
    A("FSUB", t[0], corner(1, 0), corner(0, 0))           # bx - ax
    A("FSUB", t[1], corner(2, 1), corner(0, 1))           # cy - ay
    A("FSUB", t[2], corner(1, 1), corner(0, 1))           # by - ay
    A("FSUB", t[3], corner(2, 0), corner(0, 0))           # cx - ax
    for k in range(3):                                    # x, y in S14.8 straight into the output, while they wait
        A("CVT", 1 + 8 * k, corner(k, 0), md=OB, imm=8)
        A("CVT", 2 + 8 * k, corner(k, 1), md=OB, imm=8)
    for k in range(3):
        A("GCHK", a=corner(k, 0), b=corner(k, 1))         # beyond the guard band: S
    for k in range(3):
        A("PCHK", a=corner(k, 2))                         # 1/w not above 0: P
    A("FMUL", t[4], t[0], t[1])
    A("FMUL", t[5], t[2], t[3])
    for k in range(3):
        A("FMUL", t[12 + k], C_DENS, corner(k, 2))
    A("FSUB", t[6], t[4], t[5])                           # the doubled area
    A("BR", cond="NFOG", target="tri_nofog")
    for k in range(3):
        A("FOG", 8 + 8 * k, t[12 + k], md=OB)             # 255 - the fog amount
    A("BR", target="tri_cull")
    A.label("tri_nofog")
    for k in range(3):
        A("MOVI", 8 + 8 * k, md=OB, imm=255)
    A.label("tri_cull")
    A("CULL", a=t[6])
    A("BR", cond="EQ", target="tri_done")
    A("BR", cond="U", target="tri_done")
    A("BR", cond="S", target="tri_clip")
    A("BR", cond="P", target="tri_done")
    A("BR", cond="NFLAT", target="tri_out")
    for k in range(2):                                    # flat: every corner takes the third's colours
        A("MOV", corner(k, 5), corner(2, 5))
        A("MOV", corner(k, 6), corner(2, 6))
    A.label("tri_out")
    A("EMIT", imm=1)                                      # DRAW
    A.label("tri_done")
    A("RET")

    # --- clipping a triangle: the corners into buffer 0, the four planes, the fan
    A.label("tri_clip")
    A("SETX", d=XREGS["K"], imm=0)
    for k in range(3):
        A("MOV", VX, corner(k, 0), md=DK)
        A("MOV", VY, corner(k, 1), md=DK)
        A("MOV", VW, corner(k, 2), md=DK)
        A("FMUL", VUW, corner(k, 3), corner(k, 2), md=DK)
        A("FMUL", VVW, corner(k, 4), corner(k, 2), md=DK)
        for c, (w, byte) in enumerate(((5, 2), (5, 1), (5, 0), (5, 3), (6, 2), (6, 1), (6, 0), (6, 3))):
            A("BYTEF", VCOL + c, corner(k, w), md=DK, imm=byte)    # r g b a of the base, then of the offset
        A("MOV", VU, corner(k, 3), md=DK)
        A("MOV", VV, corner(k, 4), md=DK)
        A("MOVI", VSENT, md=DK, imm=1)
        A("INCX", d=XREGS["K"])
    A("SWAP")                                             # buffer 0 is the source
    A("NFROMK")
    clip_planes(A, 13, "tc")
    # the fan: (0, i, i + 1)
    A("SETX", d=XREGS["I"], imm=1)
    A.label("tc_fan")
    A("SETX", d=XREGS["O"], imm=0)
    A("SETX", d=XREGS["J"], imm=0)
    A("CALL", target="tc_corner")
    A("BR", cond="EQ", target="tc_next")                  # 1/w not above 0: this triangle of the fan not drawn
    A("CPYJI")
    A("CALL", target="tc_corner")
    A("BR", cond="EQ", target="tc_next")
    A("INCX", d=XREGS["J"])
    A("CALL", target="tc_corner")
    A("BR", cond="EQ", target="tc_next")
    A("EMIT", imm=1)
    A.label("tc_next")
    A("INCX", d=XREGS["I"])
    A("JFROMN")                                           # J = N - 1
    A("ICMPN", a=XREGS["I"], b=XREGS["J"])                # I < N - 1: more
    A("BR", cond="LT", target="tc_fan")
    A("RET")
    # a fan corner, buffer vertex J, into the output's corner O; returns with EQ when its 1/w is not above 0
    A.label("tc_corner")
    A("FCMP", a=VW, b=C_ZERO, ma=SJ)
    A("CVT", 1, VX, md=OBO, ma=SJ, imm=8)
    A("CVT", 2, VY, md=OBO, ma=SJ, imm=8)
    A("MOV", 3, VW, md=OBO, ma=SJ)
    A("FMUL", t[30], C_DENS, VW, mb=SJ)
    A("BR", cond="LE", target="tcc_bad")
    A("ICMP", a=VSENT, b=C_ZERO, ma=SJ)
    A("BR", cond="EQ", target="tcc_div")
    A("MOV", 4, VU, md=OBO, ma=SJ)
    A("MOV", 5, VV, md=OBO, ma=SJ)
    A("BR", target="tcc_col")
    A.label("tcc_div")
    A("FDIV", QR, VUW, VW, ma=SJ, mb=SJ)
    A("MOV", 4, QR, md=OBO)
    A("FDIV", QR, VVW, VW, ma=SJ, mb=SJ)
    A("MOV", 5, QR, md=OBO)
    A.label("tcc_col")
    A("BR", cond="FLAT", target="tcc_flat")
    for half, (o, chans) in enumerate(((6, (3, 0, 1, 2)), (7, (7, 4, 5, 6)))):  # a r g b, of the base and the offset
        for n, c in enumerate(chans):
            A("CVT", t[24 + n], VCOL + c, ma=SJ, imm=0)
        for n in range(4):
            A("CLAMP", t[24 + n], t[24 + n])
        A("SHLOR", t[28], t[24], t[25])
        A("SHLOR", t[28], t[28], t[26])
        A("SHLOR", o, t[28], t[27], md=OBO)
    A("BR", target="tcc_fog")
    A.label("tcc_flat")
    A("MOV", 6, corner(2, 5), md=OBO)
    A("MOV", 7, corner(2, 6), md=OBO)
    A.label("tcc_fog")
    A("BR", cond="NFOG", target="tcc_nofog")
    A("FOG", 8, t[30], md=OBO)
    A("BR", target="tcc_fogged")
    A.label("tcc_nofog")
    A("MOVI", 8, md=OBO, imm=255)
    A.label("tcc_fogged")
    A("INCX", d=XREGS["O"])
    A("ICMP", a=C_ONE_I, b=C_ZERO)                        # NE: drawn
    A("RET")
    A.label("tcc_bad")
    A("ICMP", a=C_ZERO, b=C_ZERO)                         # EQ
    A("RET")

    # --- a sprite token: the fourth corner from the plane through A, B, C (§3), the triangles A B C and A C D
    s = {n: 1 + k for k, n in enumerate("ax ay az bx by bz cx cy cz dx dy".split())}
    A.label("spr_token")
    uv = {}
    for k, w in enumerate((12, 13, 14)):                  # the uv words: u the top half, v the bottom
        uv["u%d" % k], uv["v%d" % k] = t[32 + 2 * k], t[33 + 2 * k]
        A("MOV", uv["u%d" % k], w, imm=1)                 # MOV with imm 1: the top half as binary32 (by PV15)
        A("MOV", uv["v%d" % k], w, imm=2)                 # imm 2: the bottom half
    S = lambda d, a, b: A("FSUB", d, a, b)
    M = lambda d, a, b: A("FMUL", d, a, b)
    S(t[0], s["bx"], s["ax"]); S(t[1], s["cy"], s["ay"]); M(t[2], t[0], t[1])
    S(t[3], s["cx"], s["ax"]); S(t[4], s["by"], s["ay"]); M(t[5], t[3], t[4])
    S(t[6], t[2], t[5])                                   # det
    A("MOV", t[40], s["cz"]); A("MOV", t[41], uv["u2"]); A("MOV", t[42], uv["v2"])   # D's values when det is 0
    A("FCMP", a=t[6], b=C_ZERO)
    A("BR", cond="EQ", target="spr_tris")
    S(t[7], s["dx"], s["ax"]); M(t[8], t[7], t[1]); S(t[9], s["dy"], s["ay"]); M(t[10], t[3], t[9])
    S(t[11], t[8], t[10]); A("FDIV", QR, t[11], t[6]); A("MOV", t[12], QR)                  # k1
    M(t[13], t[0], t[9]); M(t[14], t[7], t[4]); S(t[15], t[13], t[14]); A("FDIV", QR, t[15], t[6]); A("MOV", t[16], QR)  # k2
    for out, (a, b, c) in zip((40, 41, 42), ((s["az"], s["bz"], s["cz"]), (uv["u0"], uv["u1"], uv["u2"]),
                                             (uv["v0"], uv["v1"], uv["v2"]))):
        S(t[17], b, a); M(t[18], t[12], t[17]); A("FADD", t[19], a, t[18])
        S(t[20], c, a); M(t[21], t[16], t[20]); A("FADD", t[out], t[19], t[21])
    A.label("spr_tris")
    # keep A, B, C, D; then write A B C into r1-r21 and call tri, then A C D
    keep = {}
    for n in ("ax", "ay", "az", "bx", "by", "bz", "cx", "cy", "cz", "dx", "dy"):
        keep[n] = t[44 + len(keep)]
        A("MOV", keep[n], s[n])
    keep["base"], keep["offs"] = t[55], t[56]
    A("MOV", t[55], 15)
    A("MOV", t[56], 16)
    D_ = ("dx", "dy", t[40], t[41], t[42])
    corners = {"A": (keep["ax"], keep["ay"], keep["az"], uv["u0"], uv["v0"]),
               "B": (keep["bx"], keep["by"], keep["bz"], uv["u1"], uv["v1"]),
               "C": (keep["cx"], keep["cy"], keep["cz"], uv["u2"], uv["v2"]),
               "D": (keep["dx"], keep["dy"], t[40], t[41], t[42])}
    for tri in (("A", "B", "C"), ("A", "C", "D")):
        for k, name in enumerate(tri):
            for f, src in enumerate(corners[name]):
                A("MOV", corner(k, f), src)
            A("MOV", corner(k, 5), keep["base"])
            A("MOV", corner(k, 6), keep["offs"])
        A("CALL", target="tri")
    A("END")

    # --- a modifier volume's triangle (list 1 only; list 3's are not drawn, SPEC_VR2 §7)
    A.label("mvt_token")
    A("ICMP", a=TOK, b=C_ONE_I)
    A("BR", cond="NE", target="mvt_done")
    v = lambda k, f: 1 + 3 * k + f
    A("FSUB", t[0], v(1, 0), v(0, 0))
    A("FSUB", t[1], v(2, 1), v(0, 1))
    A("FSUB", t[2], v(1, 1), v(0, 1))
    A("FSUB", t[3], v(2, 0), v(0, 0))
    A("FMUL", t[4], t[0], t[1])
    A("FMUL", t[5], t[2], t[3])
    A("FSUB", t[6], t[4], t[5])
    A("CULL", a=t[6])
    A("BR", cond="EQ", target="mvt_done")
    A("SETX", d=XREGS["K"], imm=0)
    for k in range(3):
        for f in range(3):
            A("MOV", f, v(k, f), md=DK)
        A("INCX", d=XREGS["K"])
    A("SWAP")
    A("NFROMK")
    A("CLRS")
    for k in range(3):                                    # outside the guard band: clip (x, y, 1/w)
        A("GCHK", a=v(k, 0), b=v(k, 1))
    A("BR", cond="U", target="mvt_done")
    A("BR", cond="S", target="mvt_clip")
    A("BR", target="mvt_fan")
    A.label("mvt_clip")
    clip_planes(A, 3, "mc", done="mvt_done")
    A.label("mvt_fan")
    A("SETX", d=XREGS["I"], imm=1)
    A.label("mc_fan")
    A("SETX", d=XREGS["O"], imm=0)
    A("SETX", d=XREGS["J"], imm=0)
    A("CLRS")
    for k in range(3):
        if k == 1:
            A("CPYJI")
        if k == 2:
            A("INCX", d=XREGS["J"])
        A("PCHK", a=VW, ma=SJ)
        A("CVT", 1 + 3 * k, VX, md=OB, ma=SJ, imm=8)
        A("CVT", 2 + 3 * k, VY, md=OB, ma=SJ, imm=8)
        A("MOV", 3 + 3 * k, VW, md=OB, ma=SJ)
    A("BR", cond="P", target="mc_next")
    A("EMIT", imm=2)                                      # VDRAW
    A.label("mc_next")
    A("INCX", d=XREGS["I"])
    A("JFROMN")
    A("ICMPN", a=XREGS["I"], b=XREGS["J"])
    A("BR", cond="LT", target="mc_fan")
    A.label("mvt_done")
    A("END")
    return A.link(), A.labels


def clip_planes(A, n_lin, p, done="tri_done"):
    """Sutherland-Hodgman against the four guard lines (render.py clip_polygon): the source buffer's N vertices into
    the destination buffer, then the buffers swap; fewer than 3 left: nothing drawn"""
    t = [T + k for k in range(64)]
    for q, (axis, lim, below) in enumerate(((0, C_NG, False), (0, C_G, True), (1, C_NG, False), (1, C_G, True))):
        inside = "LE" if below else "GE"
        outside = "GT" if below else "LT"
        L = lambda n: "%s%d_%s" % (p, q, n)
        A("SETX", d=XREGS["K"], imm=0)
        A("SETX", d=XREGS["I"], imm=0)
        A("JFROMN")
        A.label(L("loop"))
        A("FCMP", a=axis, b=lim, ma=SJ)
        A("BR", cond=inside, target=L("a_in"))
        A("FCMP", a=axis, b=lim, ma=SI)                   # a outside
        A("BR", cond=outside, target=L("next"))
        isect(A, axis, lim, n_lin)                        # a outside, b inside: the crossing, then b
        A("BR", target=L("copy"))
        A.label(L("a_in"))
        A("FCMP", a=axis, b=lim, ma=SI)
        A("BR", cond=inside, target=L("copy"))
        isect(A, axis, lim, n_lin)                        # a inside, b outside: the crossing only
        A("BR", target=L("next"))
        A.label(L("copy"))
        for f in range(16 if n_lin == 13 else n_lin):
            A("MOV", f, f, md=DK, ma=SI)
        A("INCX", d=XREGS["K"])
        A.label(L("next"))
        A("CPYJI")                                        # J = I, I + 1
        A("INCX", d=XREGS["I"])
        A("ICMPN", a=XREGS["I"], b=XREGS["N"])
        A("BR", cond="LT", target=L("loop"))
        A("SWAP")
        A("NFROMK")
        A("ICMPN", a=XREGS["N"], mb=1, imm=3)             # mb=1: against the constant imm
        A("BR", cond="LT", target=done)


def isect(A, axis, lim, n_lin):
    """the crossing of the edge from source vertex J (a) to I (b) with the line: t = (lim - a) / (b - a), every linear
    value a + t (b - a), into the destination's vertex K (not as sent)"""
    t = [T + k for k in range(64)]
    A("FSUB", t[0], lim, axis, mb=SJ)
    A("FSUB", t[1], axis, axis, ma=SI, mb=SJ)
    A("FDIV", QR, t[0], t[1])
    for f in range(n_lin):
        A("FSUB", t[3], f, f, ma=SI, mb=SJ)
        A("FMUL", t[4], QR, t[3])
        A("FADD", f, f, t[4], md=DK, ma=SJ)
    if n_lin == 13:
        A("MOVI", VSENT, md=DK, imm=0)
    A("INCX", d=XREGS["K"])


# ---------------------------------------------------------------- the executor
def bits(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def flt(w):
    return struct.unpack("<f", struct.pack("<I", w & 0xFFFFFFFF))[0]


def flush(w):
    """a binary32 word by Pinedra's rules: subnormals, NaN and -0 as +0"""
    e, m = (w >> 23) & 255, w & 0x7FFFFF
    if e == 0 or (e == 255 and m):
        return 0
    return w


TRACE = os.environ.get("FE_TRACE") == "1"
FLOAT_WORDS = {3: [1 + 7 * k + f for k in range(3) for f in range(5)], 4: list(range(1, 10)), 5: list(range(1, 12))}


def mirror(a):
    """the output slot a write to r0-r21 also lands in (None above)"""
    if a == 0:
        return 0
    if 1 <= a <= 21:
        return 1 + 8 * ((a - 1) // 7) + (a - 1) % 7
    return None


class Engine:
    LAT, DIV_LAT = 8, 30            # timing estimate: a result's latency; a division's
    FLAG_CONDS = ("EQ", "NE", "LT", "LE", "GT", "GE")
    NO_RESULT = ("EMIT", "BR", "CALL", "RET", "END", "SETX", "INCX", "CPYJI", "NFROMK", "JFROMN", "SWAP", "NOP", "FCMP",
                 "FCMPA", "ICMP", "ICMPN", "CULL", "GCHK", "PCHK", "CLRS")

    def __init__(self, code, labels, tiny, dens, table):
        self.code, self.labels = code, labels
        self.r = [0] * 512
        self.r[C_TINY], self.r[C_DENS], self.r[C_G], self.r[C_NG] = tiny, dens, GUARD, GUARD | 0x80000000
        self.r[C_ZERO], self.r[C_ONE_I] = 0, 1
        self.obuf = [0] * 32
        self.table = table
        self.cull, self.flat, self.fog = 0, 0, 0
        self.out = []
        self.steps = 0
        # timing estimate (doc/VR2_RTL.md): one instruction a clock in order; a result is ready LAT clocks after its
        # issue (a division DIV_LAT), an instruction waits for its operands, a branch for the flags it tests, EMIT for
        # every write into the output buffer; a taken branch, a call or a return costs 3 clocks
        self.clock = 0
        self.ready = [0] * 512
        self.hclock = 0                                   # the hardware's clock, with the schedule's waits
        self.hready = [0] * 512
        self.waits = schedule(code, [labels[e] for e in ("tri_token", "spr_token", "mvt_token")])
        self.flags_ready = self.sticky_ready = self.ob_ready = 0

    def addr(self, a, mode, src=True):
        if mode == D:
            return a
        if mode == SI:
            return BUF[self.s] + 16 * self.x[0] + a
        if mode == SJ:
            return BUF[self.s] + 16 * self.x[1] + a
        assert mode == DK
        return BUF[self.s ^ 1] + 16 * self.x[2] + a

    def rd(self, a, mode):
        return self.r[self.addr(a, mode)]

    def wr(self, d, mode, v):
        v &= 0xFFFFFFFF
        if mode in (OB, OBO):
            self.obuf[d + (8 * self.x[3] if mode == OBO else 0)] = v
            return
        a = self.addr(d, mode)
        self.r[a] = v
        m = mirror(a)
        if m is not None:
            self.obuf[m] = v

    def token(self, tag, words):
        if tag == 1:                                      # HDR: list, PCW, ISP, TSP, TCW
            pcw, isp, tsp = words[1], words[2], words[3]
            self.cull = (isp >> 27) & 3
            self.flat = 0 if (pcw >> 1) & 1 else 1
            self.fog = 1 if ((tsp >> 22) & 3) in (0, 3) else 0
            self.out.append(("HDR", tuple(words)))
            return
        if tag == 2:                                      # MVH: list, PCW, ISP (passed on: the volumes' numbers)
            self.cull = (words[2] >> 27) & 3
            self.out.append(("MVH", tuple(words)))
            return
        entry = {3: "tri_token", 4: "mvt_token", 5: "spr_token"}.get(tag)
        if entry is None:
            return
        if TRACE:
            print("T start pc %d tag %d" % (self.labels[entry], tag))
        for k, w in enumerate(words):                     # the loader (its own write port, beside the program)
            self.wr(k, D, flush(w) if k in FLOAT_WORDS[tag] else w)
        self.run(self.labels[entry])

    def run(self, pc):
        self.x = [0, 0, 0, 0, 0]
        self.s = 0
        self.flags = (False, False, False)                # lt, eq, gt
        self.sticky = [0, 0, 0]                           # S, P, U
        stack = []
        while True:
            self.steps += 1
            ins = self.code[pc]
            if TRACE:
                print("T issue %d" % pc)
            t = self.htime(ins, pc)
            pc += 1
            op = ins.op
            self.time(ins)
            if op in ("FADD", "FSUB", "FMUL", "FDIV"):
                a, b = flt(self.rd(ins.a, ins.ma)), flt(self.rd(ins.b, ins.mb))
                v = bits({"FADD": F.add, "FSUB": F.sub, "FMUL": F.mul, "FDIV": F.div}[op](a, b))
                if op == "FDIV":
                    assert ins.d == QR and ins.md == D
                    self.r[QR] = v
                else:
                    self.wr(ins.d, ins.md, v)
            elif op == "CVT":
                self.wr(ins.d, ins.md, cvt(self.rd(ins.a, ins.ma), ins.imm))
            elif op == "FOG":
                self.wr(ins.d, ins.md, 255 - fog_pairs(self.table, self.rd(ins.a, ins.ma)))
            elif op == "BYTEF":
                self.wr(ins.d, ins.md, bits(float((self.rd(ins.a, ins.ma) >> (8 * ins.imm)) & 255)))
            elif op == "CLAMP":
                v = self.rd(ins.a, ins.ma)
                self.wr(ins.d, ins.md, max(0, min(255, v - (1 << 32) if v >> 31 else v)))
            elif op == "SHLOR":
                self.wr(ins.d, ins.md, (self.rd(ins.a, ins.ma) << 8) | (self.rd(ins.b, ins.mb) & 255))
            elif op == "MOV":
                v = self.rd(ins.a, ins.ma)
                if ins.imm == 1:
                    v = flush(v & 0xFFFF0000)
                elif ins.imm == 2:
                    v = flush((v << 16) & 0xFFFFFFFF)
                self.wr(ins.d, ins.md, v)
            elif op == "MOVI":
                self.wr(ins.d, ins.md, ins.imm)
            elif op in ("FCMP", "FCMPA"):
                a, b = flt(self.rd(ins.a, ins.ma)), flt(self.rd(ins.b, ins.mb))
                if op == "FCMPA":
                    a, b = abs(a), abs(b)
                self.flags = (a < b, a == b, a > b)
            elif op == "ICMP":
                a, b = self.rd(ins.a, ins.ma), self.rd(ins.b, ins.mb)
                self.flags = (a < b, a == b, a > b)
            elif op == "ICMPN":
                a = self.x[ins.a]
                b = ins.imm if ins.mb == 1 else self.x[ins.b]
                self.flags = (a < b, a == b, a > b)
            elif op == "CULL":
                ar, tiny = flt(self.rd(ins.a, ins.ma)), flt(self.r[C_TINY])
                c = self.cull
                culled = ar == 0 or (c and abs(ar) < tiny) or (c == 2 and ar < 0) or (c == 3 and ar > 0)
                self.flags = (False, bool(culled), False)
            elif op == "GCHK":
                a, b = flt(self.rd(ins.a, ins.ma)), flt(self.rd(ins.b, ins.mb))
                g = flt(GUARD)
                self.sticky[0] |= abs(a) > g or abs(b) > g
                self.sticky[2] |= abs(a) >= 2.0 ** 64 or abs(b) >= 2.0 ** 64
            elif op == "PCHK":
                self.sticky[1] |= not flt(self.rd(ins.a, ins.ma)) > 0
            elif op == "CLRS":
                self.sticky = [0, 0, 0]
            elif op == "EMIT":
                n = 25 if ins.imm == 1 else 10
                self.out.append(("DRAW" if ins.imm == 1 else "VDRAW", tuple(self.obuf[:n])))
            elif op == "BR":
                if self.cond(ins.cond):
                    pc = ins.target
                    t += BRP - 1
            elif op == "CALL":
                stack.append(pc)
                pc = ins.target
                t += BRP - 1
            elif op == "RET":
                pc = stack.pop()
                t += BRP - 1
            elif op == "END":
                self.hclock = t + 1
                return
            elif op == "SETX":
                self.x[ins.d] = ins.imm
            elif op == "INCX":
                self.x[ins.d] += 1
            elif op == "CPYJI":
                self.x[1] = self.x[0]
            elif op == "NFROMK":
                self.x[4] = self.x[2]
            elif op == "JFROMN":
                self.x[1] = self.x[4] - 1
            elif op == "SWAP":
                self.s ^= 1
            else:
                assert op == "NOP", op
            self.hclock = t + 1

    def htime(self, ins, pc):
        """the hardware's clock (the schedule's waits) and a check that every value is there when it is read"""
        t = self.hclock + self.waits[pc]
        for a in sources(ins):
            assert self.hready[a] <= t, "r%d read at %d, lands at %d (instruction %d %s)" % (a, t, self.hready[a], pc, ins.op)
        if writes_reg(ins) and ins.md == D:
            self.hready[ins.d] = t + LW
        if ins.op == "FDIV":
            self.hready[QR] = t + DIVL
        return t

    def time(self, ins):
        op = ins.op
        srcs = []
        if op in ("FADD", "FSUB", "FMUL", "FDIV", "SHLOR", "FCMP", "FCMPA", "ICMP", "GCHK"):
            srcs = [self.addr(ins.a, ins.ma), self.addr(ins.b, ins.mb)]
        elif op in ("CVT", "FOG", "BYTEF", "CLAMP", "MOV", "CULL", "PCHK"):
            srcs = [self.addr(ins.a, ins.ma)]
        t = max([self.clock] + [self.ready[a] for a in srcs])
        if op == "BR" and ins.cond in self.FLAG_CONDS:
            t = max(t, self.flags_ready)
        if op == "BR" and ins.cond in ("S", "P", "U"):
            t = max(t, self.sticky_ready)
        if op == "EMIT":
            t = max(t, self.ob_ready)
        lat = self.DIV_LAT if op == "FDIV" else self.LAT
        if op in ("FCMP", "FCMPA", "ICMP", "ICMPN", "CULL"):
            self.flags_ready = t + lat
        elif op in ("GCHK", "PCHK"):
            self.sticky_ready = t + lat
        elif op not in self.NO_RESULT:
            if ins.md in (OB, OBO):
                self.ob_ready = max(self.ob_ready, t + lat)
            else:
                a = self.addr(ins.d, ins.md)
                self.ready[a] = t + lat
                if mirror(a) is not None:
                    self.ob_ready = max(self.ob_ready, t + lat)
        taken = op in ("CALL", "RET") or (op == "BR" and self.cond(ins.cond))
        self.clock = t + (3 if taken else 1)

    def cond(self, c):
        lt, eq, gt = self.flags
        return {"AL": True, "EQ": eq, "NE": not eq, "LT": lt, "LE": lt or eq, "GT": gt, "GE": gt or eq,
                "CULL0": self.cull == 0, "CULL2": self.cull == 2, "CULL3": self.cull == 3, "FLAT": self.flat == 1,
                "NFLAT": self.flat == 0, "FOG": self.fog == 1, "NFOG": self.fog == 0, "S": bool(self.sticky[0]),
                "P": bool(self.sticky[1]), "U": bool(self.sticky[2])}[c]


def cvt(w, k):
    """a binary32 word times 2^k rounded to an integer, ties to even, saturated to 32 bits (only a triangle the program
    then drops reaches the saturation: positions beyond the guard band are clipped first)"""
    v = flt(w) * 2.0 ** k
    if not -2.0 ** 31 <= v < 2.0 ** 31:
        return 0x7FFFFFFF if v > 0 else 0x80000000
    return round(v)


def fog_pairs(table, qb):
    """render.py fog_amount_pairs on q's binary32 word"""
    if qb >> 31 or qb < 0x3F800000:
        qb = 0x3F800000
    if qb >= 0x43800000:
        qb = 0x437FFFFF
    i = 16 * ((qb >> 23) - 127) + ((qb >> 19) & 15)
    r = qb & 0x7FFFF
    hi, lo = (table[i] >> 8) & 255, table[i] & 255
    return (hi * ((1 << 19) - r) + lo * r + (1 << 18)) >> 19


# ---------------------------------------------------------------- the hardware's timing and the static schedule
# Every result is written a fixed number of clocks after its instruction issues, so the waits are decided here, in the
# microcode, and the RTL keeps no scoreboard: an instruction's wait field holds it that many clocks before it issues.
# The RTL (rtl/vr2/vr2_fe_engine.sv): issue at T, register read T+1, operand registers T+2, units from T+3, writeback at
# the end of T+10; compares into the flags at the end of T+3; the divider from T+3, its result QR held from T+31. The
# schedule must never count more time than the hardware takes, so these are the hardware's exact figures (or less).
LW = 11          # a result written to the registers or the output buffer: usable by an instruction issued 11 clocks on
LF = 4           # flags and the sticky bits: tested by a branch issued 4 clocks on
BRP = 2          # a taken branch, a call or a return: the next instruction issues 2 clocks on (the ROM's read)
DIVL, DIVB = 29, 28   # the divider: QR usable by an instruction issued 29 clocks on, the next division 28 clocks on
EMIT_SLOT = -7   # the output copier reads slot k k + 1 clocks after EMIT: a write landing there may issue k - 7 on
                 # (k - 8 exactly; one clock of margin beside the buffer's read-during-write)
COPY = 26        # the copier is busy 26 clocks
OB_SLOTS = 25

FLAG_OPS = ("FCMP", "FCMPA", "ICMP", "ICMPN", "CULL")
STICKY_OPS = ("GCHK", "PCHK")
SEQ_OPS = ("SETX", "INCX", "CPYJI", "NFROMK", "JFROMN", "NOP", "CLRS")


def sources(ins):
    """the register addresses an instruction reads (direct ones; a buffer's vertex reads are complete by SWAP)"""
    op = ins.op
    two = ("FADD", "FSUB", "FMUL", "FDIV", "SHLOR", "FCMP", "FCMPA", "ICMP", "GCHK")
    one = ("CVT", "FOG", "BYTEF", "CLAMP", "MOV", "CULL", "PCHK")
    srcs = []
    if op in two:
        srcs = [(ins.a, ins.ma), (ins.b, ins.mb)]
    elif op in one:
        srcs = [(ins.a, ins.ma)]
    if op == "CULL":
        srcs.append((C_TINY, D))
    return [a for a, m in srcs if m == D]


def ob_slots(ins):
    """the output slots an instruction's result may land in"""
    if ins.md == OB:
        return [ins.d]
    if ins.md == OBO:
        return [ins.d + 8 * o for o in range(3)]
    if ins.md == D and mirror(ins.d) is not None:
        return [mirror(ins.d)]
    return []


def writes_reg(ins):
    return ins.op not in Engine.NO_RESULT and ins.op != "FDIV"


def need(ins, st):
    """the clocks an instruction waits in state st (resource -> clocks until usable)"""
    g = lambda k: st.get(k, -999)
    w = [0] + [g(("r", a)) for a in sources(ins)]
    op = ins.op
    if op == "BR" and ins.cond in Engine.FLAG_CONDS:
        w.append(g("flags"))
    if op == "BR" and ins.cond in ("S", "P", "U"):
        w.append(g("sticky"))
    if op == "FDIV":
        w.append(g("divbusy"))
    if op == "EMIT":
        w += [g("ob"), g("copier")]
    if op == "SWAP":
        w.append(g("dk"))
    if op == "END":
        w += [v for k, v in st.items() if k[0] in ("r",) or k in ("dk", "ob", "qrw")]
    if writes_reg(ins):
        w += [g(("slot", k)) for k in ob_slots(ins)]
        if ins.md == D:
            w.append(g(("r", ins.d)) - LW + 1)            # in order: never land before an earlier write to it
    return max(w)


def after(ins, st, w, elapsed):
    """the state at the next instruction: issued after w clocks, the next one `elapsed` clocks after that"""
    n = {k: v - w - elapsed for k, v in st.items() if v - w - elapsed > -60}
    op = ins.op
    if writes_reg(ins):
        lat = LW - elapsed
        if ins.md == D:
            n[("r", ins.d)] = lat
        if ins.md == DK:
            n["dk"] = lat
        if ob_slots(ins):
            n["ob"] = max(n.get("ob", -999), lat)
    if op == "FDIV":
        n[("r", QR)] = DIVL - elapsed
        n["divbusy"] = DIVB - elapsed
        n["qrw"] = DIVL - elapsed
    if op in FLAG_OPS:
        n["flags"] = LF - elapsed
    if op in STICKY_OPS:
        n["sticky"] = LF - elapsed
    if op == "EMIT":
        n["copier"] = COPY - elapsed
        for k in range(OB_SLOTS):
            n[("slot", k)] = max(n.get(("slot", k), -999), k + EMIT_SLOT - elapsed)
    return n


def successors(code, i, calls):
    ins = code[i]
    op = ins.op
    if op == "END":
        return []
    if op == "RET":
        return [(c + 1, BRP) for c in calls]
    if op == "CALL":
        return [(ins.target, BRP)]
    if op == "BR":
        if ins.cond == "AL":
            return [(ins.target, BRP)]
        return [(ins.target, BRP), (i + 1, 1)]
    return [(i + 1, 1)]


def schedule(code, entries):
    """each instruction's wait: the most any path into it needs (a fixed point over branches, calls and loops)"""
    calls = [i for i, ins in enumerate(code) if ins.op == "CALL"]
    state = {e: {"copier": COPY} for e in entries}         # the token before may have just emitted
    work = list(entries)
    while work:
        i = work.pop()
        st = state[i]
        w = need(code[i], st)
        for j, el in successors(code, i, calls):
            n = after(code[i], st, w, el)
            old = state.get(j)
            if old is None:
                state[j] = n
                work.append(j)
                continue
            merged = dict(old)
            changed = False
            for k, v in n.items():
                if v > merged.get(k, -999):
                    merged[k] = v
                    changed = True
            if changed:
                state[j] = merged
                work.append(j)
    waits = [need(code[i], state[i]) if i in state else 0 for i in range(len(code))]
    return waits


# ---------------------------------------------------------------- checking against the model
def read_tokens(path):
    out = []
    for line in open(path):
        w = [int(x, 16) for x in line.split()]
        out.append((w[0], w[2:2 + w[1]]))
    return out


def check(prefix, code, labels):
    tiny, dens = (int(x, 16) for x in open(prefix + ".frame").readline().split())
    table = [int(x, 16) for x in open(prefix + ".frame").readlines()[1].split()]
    e = Engine(code, labels, tiny, dens, table)
    for tag, words in read_tokens(prefix + ".tokens"):
        e.token(tag, words)
    # the engine's draws with the state of the header before each, by list, against the model's
    got = {}
    state = None
    for tag, w in e.out:
        if tag == "HDR":
            state = w[1:5]
        elif tag == "DRAW":
            got.setdefault(w[0], []).append(("DRAW",) + tuple(state) + tuple(w[1:]))
        elif tag == "VDRAW":
            got.setdefault("V", []).append(("VDRAW",) + tuple(w[1:]))
    want = {}
    for line in open(prefix + ".draw"):
        p = line.split()
        w = tuple(int(x, 16) for x in p[1:])
        if p[0] == "DRAW":
            want.setdefault(w[0], []).append(("DRAW",) + w[1:])
        else:
            want.setdefault("V", []).append(("VDRAW",) + w)
    errs = 0
    for k in sorted(set(got) | set(want), key=str):
        g, wl = got.get(k, []), want.get(k, [])
        if len(g) != len(wl):
            errs += 1
            print("  list %s: %d drawn, the model %d" % (k, len(g), len(wl)))
        for n, (a, b) in enumerate(zip(g, wl)):
            if a != b:
                errs += 1
                if errs <= 5:
                    print("  list %s draw %d:\n    engine %s\n    model  %s" % (k, n, " ".join("%x" % x for x in a[1:]),
                                                                           " ".join("%x" % x for x in b[1:])))
    n = sum(len(v) for v in want.values())
    print("%s: %d draws, %d instructions run, %.2f million clocks scheduled (%.1f ms at 100 MHz), %d errors: %s" % (
        prefix, n, e.steps, e.hclock / 1e6, e.hclock / 1e5, errs, "PASS" if errs == 0 else "FAIL"))
    return errs


ENTRIES = ("tri_token", "spr_token", "mvt_token")


def encode(ins, wait):
    """a 72-bit instruction word: op 4-0, d 13-5, a 22-14, b 31-23, md 34-32, ma 36-35, mb 38-37, imm 48-39, cond 53-49,
    target 64-54, wait 71-65"""
    assert 0 <= wait < 128 and 0 <= ins.imm < 1024 and max(ins.d, ins.a, ins.b) < 512
    tgt = ins.target if isinstance(ins.target, int) else 0
    w = OP[ins.op] | (ins.d << 5) | (ins.a << 14) | (ins.b << 23) | (ins.md << 32) | (ins.ma << 35) | (ins.mb << 37)
    w |= (ins.imm << 39) | (CC[ins.cond] << 49) | (tgt << 54) | (wait << 65)
    return w


def write_rom(path):
    code, labels = programs()
    waits = schedule(code, [labels[e] for e in ENTRIES])
    with open(path, "w") as f:
        for ins, w in zip(code, waits):
            f.write("%018x\n" % encode(ins, w))
    svh = os.path.join(os.path.dirname(path), "vr2_fe_ops.svh")
    with open(svh, "w") as f:
        f.write("// vr2_fe_ops.svh - generated by tools/vr2/fe_ucode.py rom: the engine's opcodes, conditions, entries\n")
        for n, i in OP.items():
            f.write("localparam logic [4:0] OP_%s = 5'd%d;\n" % (n, i))
        for n, i in CC.items():
            f.write("localparam logic [4:0] CC_%s = 5'd%d;\n" % (n, i))
        for e in ENTRIES:
            f.write("localparam logic [10:0] PC_%s = 11'd%d;\n" % (e.upper(), labels[e]))
        f.write("localparam int ROM_WORDS = %d;\n" % len(code))
    print("%s: %d instructions, waits up to %d; %s" % (path, len(code), max(waits), svh))


def write_stream(prefix, code, labels):
    """PREFIX.out: the engine's output in its own order, for the RTL's bench: a token a line in hex (tag 1 HDR, 2 MVH,
    6 DRAW, 7 VDRAW; the number of words; the words)"""
    tiny, dens = (int(x, 16) for x in open(prefix + ".frame").readline().split())
    table = [int(x, 16) for x in open(prefix + ".frame").readlines()[1].split()]
    e = Engine(code, labels, tiny, dens, table)
    for tag, words in read_tokens(prefix + ".tokens"):
        e.token(tag, words)
    with open(prefix + ".out", "w") as f:
        for tag, w in e.out:
            t = {"HDR": 1, "MVH": 2, "DRAW": 6, "VDRAW": 7}[tag]
            f.write(" ".join("%x" % x for x in (t, len(w)) + tuple(w)) + "\n")
    print("%s.out: %d tokens, %.2f million clocks scheduled" % (prefix, len(e.out), e.hclock / 1e6))


def main():
    code, labels = programs()
    if len(sys.argv) == 3 and sys.argv[1] == "rom":
        write_rom(sys.argv[2])
        return
    if len(sys.argv) >= 3 and sys.argv[1] == "stream":
        for p in sys.argv[2:]:
            write_stream(p, code, labels)
        return
    if len(sys.argv) >= 3 and sys.argv[1] == "check":
        bad = sum(check(p, code, labels) != 0 for p in sys.argv[2:])
        print("%d instructions in the programs; %d of %d failed" % (len(code), bad, len(sys.argv) - 2))
        sys.exit(1 if bad else 0)
    print(__doc__)


if __name__ == "__main__":
    main()
