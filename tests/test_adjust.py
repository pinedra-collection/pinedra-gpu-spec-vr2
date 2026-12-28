"""tools/vr2/adjust.py, the tool that sets the core's analog picture width on the MiSTer: its test picture drawn by
the model, the width's word, the pad's events and the settings' line, each without a device."""

import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools", "vr2"))
sys.path.insert(0, os.path.join(HERE, "..", "sim", "vr2_core"))
import adjust as A                                                  # noqa: E402
import gen                                                          # noqa: E402
from pinedra.vr2 import ta as TA                                    # noqa: E402


def frame(n):
    """the picture for the step n as the model draws it, and the ring the bench makes for the same frame"""
    vram = bytearray(0x800000)
    for o, v in A.object_area():
        struct.pack_into("<I", vram, o, v)
    _, ring, rows, at = gen.build(A.parameters(n), A.registers(), bytes(vram), None, dev=True, field=None, weave=0,
                                  stream=False, regsb=False)
    return rows, ring, at


def test_the_outermost_pixels_are_marked():
    rows, _, _ = frame(0)
    assert len(rows) == A.H and all(len(r) == A.W for r in rows)
    for y in range(A.H):
        assert rows[y][0] == rows[y][1] == rows[y][A.W - 2] == rows[y][A.W - 1] == A.YELLOW, y
    for x in range(A.W):
        assert rows[0][x] == rows[1][x] == rows[A.H - 2][x] == rows[A.H - 1][x] == A.YELLOW, x
    # and nothing else is: the lines are the picture's edges, two pixels each
    assert sum(r.count(A.YELLOW) for r in rows) == 2 * 2 * A.W + 2 * 2 * (A.H - 4)
    assert rows[2][2] == A.BLACK                                    # the background plane, where nothing is drawn


def test_every_width_has_its_picture():
    seen = set()
    for n in (0, 1, 7, A.STEPS):
        rows, _, _ = frame(n)
        seen.add(tuple(tuple(r) for r in rows))
        white = sum(r.count(A.WHITE) for r in rows)
        assert white > 3000, (n, white)                             # the value and the texts are there
    assert len(seen) == 4


def test_the_frame_is_one_the_core_takes():
    ta = A.parameters(3)
    assert len(ta) % 32 == 0
    trace = []
    TA.parse(ta, A.registers(), bytes(0x800000), trace=lambda tag, w: trace.append(tag))
    assert trace.count("EOL") == 1 and trace[-1] == "EOL"
    assert A.FIXED == len(A.fixed()) and trace.count("HDR") == len(A.picture(3)) < 2000           # (the core's state table: doc/VR2_RTL.md 6d)
    _, ring, at = frame(3)
    # the bench's ring and layout for the device are the tool's
    assert ring[:9] == A.ring(A.FBS[0], 0)[:9]
    assert (at["ta_at"], at["regs_at"], at["desc_at"], at["vram_at"], at["fb"]) == \
        (A.TA_AT, A.REGS_AT, A.DESC_AT, A.VRAM_AT, A.FBS[0])
    assert A.descriptor(len(ta))[:28] == struct.pack("<7I", A.TA_AT, len(ta), A.REGS_AT, A.VRAM_AT, 0, 0, 0)
    assert all(A.map32(a) == TA.map32(a, 0x7FFFFF) for a in (0, 0x100, 0x104, 0x400, 0x3FFFFC, 0x400000, 0x7FFFFC))
    assert all(len(g) == A.GLYPH_W * A.GLYPH_H and not set(g) - set("#.") for g in A.FONT.values())


class Block:
    """a control block in memory, as the tool's Phys reads and writes it"""

    def __init__(self):
        self.m = bytearray(0x10000)
        self.writes = []

    def r32(self, o):
        return struct.unpack_from("<I", self.m, o)[0]

    def w32(self, o, v):
        self.writes.append(o)
        struct.pack_into("<I", self.m, o, v & 0xFFFFFFFF)


def test_the_width_keeps_the_words_other_bits():
    p = Block()
    p.w32(0x48, (2 << 16) | (0x1D << 8) | 3 | (5 << 20))            # a position, the lines' mixing, the width 95
    p.w32(0x4C, A.TAG_APOS)
    w = A.Width(p)
    assert w.get() == 5
    p.writes = []
    w.put(12)
    assert p.writes == [0x48, 0x4C]                                 # the low word first
    assert p.r32(0x48) == (2 << 16) | (0x1D << 8) | 3 | (12 << 20) and p.r32(0x4C) == A.TAG_APOS
    w.back()
    assert p.r32(0x48) == (2 << 16) | (0x1D << 8) | 3 | (5 << 20) and p.r32(0x4C) == A.TAG_APOS
    # a word without the tag is nobody's: its bits are not taken, and it is put back as it was
    q = Block()
    q.w32(0x48, 0xDEADBEEF)
    w = A.Width(q)
    assert w.get() == 0
    w.put(20)
    assert q.r32(0x48) == 20 << 20 and q.r32(0x4C) == A.TAG_APOS
    w.back()
    assert q.r32(0x48) == 0xDEADBEEF and q.r32(0x4C) == 0
    # more than the core's 20 steps is none, as the core takes it
    r = Block()
    r.w32(0x48, 25 << 20)
    r.w32(0x4C, A.TAG_APOS)
    assert A.Width(r).get() == 0


def event(p, kind, payload):
    n = p.r32(0x2000)
    struct.pack_into("<II", p.m, 0x2800 + 8 * (n % 256), payload, ((n & 0xFFFF) << 16) | (kind << 12))
    struct.pack_into("<I", p.m, 0x2000, (n + 1) & 0xFFFFFFFF)


def test_the_pad_and_the_keyboard():
    p = Block()
    struct.pack_into("<I", p.m, 0x2000, 250)                        # (the ring wraps within the test)
    event(p, 3, A.A)                                                # before the tool started: not its event
    pad = A.Pad(p)
    assert pad.poll() == 0
    event(p, 3, A.LEFT)
    assert pad.poll() == A.LEFT
    assert pad.poll() == 0                                          # held: nothing new at once
    event(p, 3, A.LEFT | 0x800)                                     # another button with it: not left again
    assert pad.poll() == 0
    event(p, 3, 0)
    event(p, 5, A.RIGHT)                                            # the second pad
    event(p, 4, 0x7F7F7F7F)                                         # a stick: not read
    assert pad.poll() == A.RIGHT
    event(p, 5, 0)
    for code, key in ((0x16B, A.LEFT), (0x174, A.RIGHT), (0x05A, A.A), (0x076, A.B)):
        event(p, 1, 0x200 | code)
        assert pad.poll() == key, hex(code)
        event(p, 1, code)                                           # the key's release
        assert pad.poll() == 0
    event(p, 3, A.A)
    event(p, 3, 0)
    event(p, 3, A.B)
    assert pad.poll() == A.A | A.B                                  # both went down since the last call
    for _ in range(300):                                            # more events than the ring holds: lost, no fault
        event(p, 3, 0)
    assert pad.poll() == 0


def test_the_settings_line():
    old = A.SETTINGS
    with tempfile.TemporaryDirectory() as d:
        A.SETTINGS = os.path.join(d, "settings", "all.cfg")
        try:
            assert A.saved() is None                                # no file: the full width
            A.save(6)
            assert open(A.SETTINGS).read() == "vr2_width=94\n" and A.saved() == 6
            with open(A.SETTINGS, "w") as f:
                f.write("cpu_mhz=1000\nvr2_width=94\nscan=1\nvr2_width=90\n")
            A.save(0)
            assert open(A.SETTINGS).read() == "cpu_mhz=1000\nvr2_width=100\nscan=1\n" and A.saved() == 0
            with open(A.SETTINGS, "w") as f:
                f.write("cpu_mhz=1000\n")
            assert A.saved() is None
            A.save(A.STEPS)
            assert open(A.SETTINGS).read() == "cpu_mhz=1000\nvr2_width=80\n" and A.saved() == A.STEPS
            for bad in ("79", "101", "wide", ""):
                with open(A.SETTINGS, "w") as f:
                    f.write("vr2_width=%s\n" % bad)
                assert A.saved() is None, bad
            assert not os.path.exists(A.SETTINGS + ".new")
        finally:
            A.SETTINGS = old
