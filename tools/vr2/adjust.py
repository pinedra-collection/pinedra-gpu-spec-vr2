#!/usr/bin/env python3
"""The SPEC VR2 core's analog picture width, set by eye on the MiSTer: a test picture with the picture's outermost
pixels marked, drawn by the core with no game, and the width changed while it is shown.

    adjust.py                 left and right change the width, A saves it, B goes back without
    adjust.py --show N        draws the picture for the width N percent and ends (no pad, nothing changed)

The width is the word at 0x48 of the control block, bits 24:20 under the word's tag (doc/CORE.md section 6: the
analog picture 100 - w percent wide, w 0 to 20). The core takes it while it shows a picture; the word's other bits
(the picture's position, the lines' mixing) stay as they are. The value saved is one line of Pinedra Collection's
settings, `vr2_width=N` with N from 80 to 100 in settings/all.cfg, which Collection's daemon writes into the word at
every load of this core. B puts the word back as it was found.

Run by Pinedra Collection's daemon as pinedra/vr2core/adjust.sh, after it loaded the core. By hand: load the core,
then run this file. It ends with 0 after A or B, with 75 when the core was taken away meanwhile (the OSD's "Quit to
Pinedra Collection", another core loaded), with 2 when there is no SPEC VR2 core to draw with.

The picture is made here, as a game's would be: a list of untextured polygons (SPEC_VR2 section 3), the registers the
core reads, the background plane's polygon and the region array's first tile in texture memory, and the four ring
packets of a frame (SET_FB, VR2_TA_FRAME, FRAME_END, FENCE). tests/test_adjust.py draws it with the model.
"""
import mmap
import os
import signal
import struct
import sys
import time

CTRL = 0x31000000
RING = 0x31800000
HEAP, HEAP_SIZE = 0x34000000, 16 << 20
TA_AT, REGS_AT, DESC_AT, VRAM_AT = 0x35000000, 0x35400000, 0x35410000, 0x35800000
FBS = (0x30000000, 0x30800000)          # two, in turn: the one on the screen is not drawn into
FENCE_AT = CTRL + 0x1000
LO, HI = 0x30000000, 0x40000000         # the FPGA's part of the memory
W, H = 640, 480
TAG_PVR2 = 0x32525650
TAG_APOS = 0x534F5041
STEPS = 20                              # the core's widths: 100 down to 80 percent
SETTINGS = os.environ.get("PND_SETTINGS", "/media/fat/pinedra/settings/all.cfg")
KEY = "vr2_width"

BLACK, GREY, DIM, WHITE, YELLOW, PANEL = 0xFF000000, 0xFF303030, 0xFF909090, 0xFFFFFFFF, 0xFFFFD200, 0xFF101820

# --- the picture -------------------------------------------------------------------------------------------------

FONT = {
    "A": ".###.#...##...#######...##...##...#", "B": "####.#...##...#####.#...##...#####.",
    "C": ".###.#...##....#....#....#...#.###.", "D": "####.#...##...##...##...##...#####.",
    "E": "######....#....####.#....#....#####", "F": "######....#....####.#....#....#....",
    "G": ".###.#...##....#.####...##...#.###.", "H": "#...##...##...#######...##...##...#",
    "I": ".###...#....#....#....#....#...###.", "K": "#...##..#.#.#..##...#.#..#..#.#...#",
    "L": "#....#....#....#....#....#....#####", "M": "#...###.###.#.##.#.##...##...##...#",
    "N": "#...###..##.#.##..###...##...##...#", "O": ".###.#...##...##...##...##...#.###.",
    "P": "####.#...##...#####.#....#....#....", "R": "####.#...##...#####.#.#..#..#.#...#",
    "S": ".#####....#.....###.....#....#####.", "T": "#####..#....#....#....#....#....#..",
    "U": "#...##...##...##...##...##...#.###.", "V": "#...##...##...##...##...#.#.#...#..",
    "W": "#...##...##...##.#.##.#.###.###...#", "X": "#...##...#.#.#...#...#.#.#...##...#",
    "Y": "#...##...#.#.#...#....#....#....#..",
    "0": ".###.#...##..###.#.###..##...#.###.", "1": "..#...##....#....#....#....#...###.",
    "2": ".###.#...#....#...#...#...#...#####", "3": ".###.#...#....#..##.....##...#.###.",
    "4": "...#...##..#.#.#..#.#####...#....#.", "5": "######....####.....#....##...#.###.",
    "6": ".###.#....#....####.#...##...#.###.", "7": "#####....#...#...#....#....#....#..",
    "8": ".###.#...##...#.###.#...##...#.###.", "9": ".###.#...##...#.####....#....#.###.",
    "%": "##..###.#....#...#...#....#.###..##", ":": ".......#...................#.......",
    ".": "................................#..", ",": "......................#....#...#...",
    "-": "...............#####...............", " ": "...................................",
}
GLYPH_W, GLYPH_H, ADVANCE = 5, 7, 6


def fw(x):
    """a number's binary32 word"""
    return struct.unpack("<I", struct.pack("<f", x))[0]


def text_width(s, k):
    return (len(s) * ADVANCE - 1) * k


def text(s, x, y, k):
    """the rectangles of a line of text, its top left corner at x, y, a font pixel k pixels wide and high: one for
    each run of lit pixels in a row"""
    out = []
    for i, ch in enumerate(s):
        g = FONT[ch]
        for row in range(GLYPH_H):
            col = 0
            while col < GLYPH_W:
                if g[row * GLYPH_W + col] != "#":
                    col += 1
                    continue
                a = col
                while col < GLYPH_W and g[row * GLYPH_W + col] == "#":
                    col += 1
                x0 = x + (i * ADVANCE + a) * k
                out.append((x0, y + row * k, x0 + (col - a) * k, y + (row + 1) * k))
    return out


def centred(s, y, k):
    return text(s, (W - text_width(s, k)) // 2, y, k)


BAR = (160, 480, 222)                   # the value's bar: from, to, its top


def fixed():
    """what the picture shows at every width: layers of (colour, rectangles), each drawn over the ones before. A
    rectangle is x0, y0, x1, y1 and covers the pixels x0 to x1 - 1 of the rows y0 to y1 - 1."""
    grid = [(x - 1, 0, x + 1, H) for x in range(40, W, 40)] + [(0, y - 1, W, y + 1) for y in range(40, H, 40)]
    # the picture's outermost pixels: two columns left and right, two rows at the top and the bottom
    edge = [(0, 0, 2, H), (W - 2, 0, W, H), (0, 0, W, 2), (0, H - 2, W, H)]
    # what tells how much of the picture a screen cuts: a mark every 8 pixels from each side, longer every 32
    marks = []
    for d in range(8, 97, 8):
        long = 28 if d % 32 == 0 else 14
        for y in (48, H - 48):
            marks += [(d - 1, y - long, d + 1, y + long), (W - d - 1, y - long, W - d + 1, y + long)]
    x0, y0, x1, y1 = 76, 96, 564, 384
    panel = [(x0, y0, x1, y1)]
    frame = [(x0, y0, x1, y0 + 2), (x0, y1 - 2, x1, y1), (x0, y0, x0 + 2, y1), (x1 - 2, y0, x1, y1)]
    white = centred("SPEC VR2 PICTURE WIDTH", 112, 2) + centred("A: SAVE     B: BACK", 344, 2)
    dim = centred("LEFT AND RIGHT CHANGE THE WIDTH.", 252, 2) + centred("THE YELLOW LINES ARE THE EDGES.", 274, 2) + \
        centred("FOR ANALOG VIDEO. HDMI STAYS AS IT IS.", 296, 2)
    return [(GREY, grid), (DIM, marks), (YELLOW, edge), (PANEL, panel), (DIM, frame), (DIM, dim), (WHITE, white)]


def moving(n):
    """what the width 100 - n percent changes: the value and its bar, drawn over the rest"""
    x0, x1, y = BAR
    fill = x0 + (x1 - x0) * (STEPS - n) // STEPS
    return [(DIM, [(fill, y, x1, y + 8)] if fill < x1 else []),
            (WHITE, [(x0, y, fill, y + 8)] + centred("%d %%" % (100 - n), 146, 8))]


def picture(n):
    """the test picture for the width 100 - n percent"""
    return fixed() + moving(n)


def polygons(layers, first):
    """the TA's parameters of layers: untextured polygons with a packed colour, a strip of four corners a
    rectangle, every layer nearer than the one before (depth test: greater or equal); first: the first layer's
    place in the picture"""
    w = []
    for k, (colour, rects) in enumerate(layers):
        if not rects:
            continue
        z = fw(0.1 + 0.03 * (first + k))
        # the header: a polygon of list 0, packed colour, flat; depth test 6, no culling; blend one, zero, no fog
        w += [4 << 29, 6 << 29, (1 << 29) | (2 << 22), 0, 0, 0, 0, 0]
        for x0, y0, x1, y1 in rects:
            a, b, c, d = fw(x0), fw(y0), fw(x1), fw(y1)
            w += [7 << 29, a, b, z, 0, 0, colour, 0, 7 << 29, c, b, z, 0, 0, colour, 0,
                  7 << 29, a, d, z, 0, 0, colour, 0, 15 << 28, c, d, z, 0, 0, colour, 0]
    return struct.pack("<%dI" % len(w), *w)


FIXED = 7                               # the layers of fixed()
_fixed = []


def parameters(n):
    """the TA's parameters of the picture: one opaque list. What every width shows is made once."""
    if not _fixed:
        _fixed.append(polygons(fixed(), 0))
    return _fixed[0] + polygons(moving(n), FIXED) + bytes(32)        # (and the list's end)


REGS = (
    (0x020, 0),                                 # PARAM_BASE
    (0x02C, 0x000400),                          # REGION_BASE
    (0x074, 0),                                 # FPU_SHAD_SCALE
    (0x078, 0x3F800000),                        # FPU_CULL_VAL
    (0x07C, 0x0027DF77),                        # FPU_PARAM_CFG
    (0x088, 0x38D1B717),                        # ISP_BACKGND_D: 0.0001
    (0x08C, (1 << 24) | ((0x100 >> 2) << 3)),   # ISP_BACKGND_T: the plane's polygon at 0x100
    (0x098, 0x00402001),                        # ISP_FEED_CFG
    (0x0B8, 0x0000FF07),                        # FOG_DENSITY
    (0x0E4, 0x00000020),                        # TEXT_CONTROL
    (0x11C, 0x000000FF),                        # PT_ALPHA_REF
)


def registers():
    """the register block (8 KB): what the core reads of it"""
    b = bytearray(0x2000)
    for o, v in REGS:
        struct.pack_into("<I", b, o, v)
    return bytes(b)


def map32(a):
    """where a word of the 32-bit path lies in the 8 MB of texture memory (SPEC_VR2 section 4: the two halves
    interleave every 32 bits)"""
    return (a & 3) | ((a & 0x3FFFFC) << 1) | (4 if a & 0x400000 else 0)


def object_area():
    """what the frame has in texture memory, as (offset, word): the background plane's polygon (black, far away) and
    the region array's first tile, both written through the 32-bit path"""
    bg = [7 << 29, 0, 0]
    for x, y in ((0, 0), (W, 0), (0, H)):
        bg += [fw(x), fw(y), fw(0.0001), BLACK]
    region = [0x80000000, 0x00100000, 0x00104000, 0x00108000, 0x80000000, 0x0010C000]
    return [(map32(0x100 + 4 * i), v) for i, v in enumerate(bg)] + \
           [(map32(0x400 + 4 * i), v) for i, v in enumerate(region)]


def descriptor(ta_bytes):
    """the frame's descriptor (SPEC_VR2 section 2): a whole frame, 8 MB of texture memory"""
    return struct.pack("<8I", TA_AT, ta_bytes, REGS_AT, VRAM_AT, 0, 0, 0, 0)


def ring(fb, fence):
    return [0x07 << 24, fb, W | (H << 16), 4 * W,                   # SET_FB
            0x09 << 24, DESC_AT,                                    # VR2_TA_FRAME
            0x04 << 24,                                             # FRAME_END
            0x05 << 24, FENCE_AT, fence]                            # FENCE


# --- the device --------------------------------------------------------------------------------------------------

class Phys:
    """physical memory through /dev/mem; the control block stays mapped"""

    def __init__(self):
        self.fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
        self.ctrl = mmap.mmap(self.fd, 0x10000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=CTRL)

    def write(self, addr, data):
        if not (LO <= addr and addr + len(data) <= HI):
            raise SystemExit("address outside the FPGA's memory: %x" % addr)
        base = addr & ~(mmap.PAGESIZE - 1)
        span = (addr + len(data) - base + mmap.PAGESIZE - 1) // mmap.PAGESIZE * mmap.PAGESIZE
        m = mmap.mmap(self.fd, span, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=base)
        m[addr - base:addr - base + len(data)] = data
        m.close()

    def r32(self, o):
        return struct.unpack_from("<I", self.ctrl, o)[0]

    def w32(self, o, v):
        struct.pack_into("<I", self.ctrl, o, v & 0xFFFFFFFF)


class Gone(Exception):
    """the core was taken away"""


class Core:
    def __init__(self, p):
        self.p = p
        self.frames = 0
        self.ready = False
        self.shown = (p.r32(0x2008) & 0xFFFF, time.time())

    def alive(self):
        """whether the core still counts its screen's fields (0x2008): another core's load ends that"""
        now, t = self.p.r32(0x2008) & 0xFFFF, time.time()
        if now != self.shown[0]:
            self.shown = (now, t)
        return t - self.shown[1] < 1.5

    def draw(self, n):
        """the picture for the width's step n, into the framebuffer that is not on the screen"""
        p = self.p
        if not self.ready:
            p.write(REGS_AT, registers())
            for o, v in object_area():
                p.write(VRAM_AT + o, struct.pack("<I", v))
            self.ready = True
        ta = parameters(n)
        p.write(TA_AT, ta)
        p.write(DESC_AT, descriptor(len(ta)))
        self.frames += 1
        words = ring(FBS[self.frames & 1], self.frames)
        p.write(RING, struct.pack("<%dI" % len(words), *words))
        size = 16
        while size < len(words) + 1:
            size *= 2
        p.write(CTRL + 0x20, struct.pack("<II", RING, size))
        p.write(CTRL + 0x28, struct.pack("<II", HEAP, HEAP_SIZE))
        p.w32(0x1000, 0)
        epoch = (((p.r32(0x30) >> 20) & 0xFFF) % 0xFFF) + 1
        p.w32(0x30, (epoch << 20) | len(words))                     # one store starts the session
        t0 = time.time()
        while p.r32(0x1000) != self.frames:
            if time.time() - t0 > 5.0:
                raise Gone()
            time.sleep(0.002)


class Width:
    """the analog picture's word (0x48): its width bits, the rest kept"""

    def __init__(self, p):
        self.p = p
        self.found = (p.r32(0x48), p.r32(0x4C))
        self.base = self.found[0] if self.found[1] == TAG_APOS else 0

    def get(self):
        n = (self.base >> 20) & 31
        return n if n <= STEPS else 0

    def put(self, n):
        self.p.w32(0x48, (self.base & ~(31 << 20)) | (n << 20))     # the low word first: the core takes the word
        self.p.w32(0x4C, TAG_APOS)                                  # while its tag is there

    def back(self):
        self.p.w32(0x48, self.found[0])
        self.p.w32(0x4C, self.found[1])


RIGHT, LEFT, A, B = 1, 2, 0x10, 0x20
KEYS = {0x16B: LEFT, 0x174: RIGHT, 0x05A: A, 0x029: A, 0x076: B}   # the arrows, Enter and space, Esc


class Pad:
    """the core's input ring (doc/CORE.md section 6): what went down since the last call, of every pad and the
    keyboard, as the bits RIGHT, LEFT, A, B; a direction held repeats"""

    def __init__(self, p):
        self.p = p
        self.pos = p.r32(0x2000)
        self.state = {}
        self.held = (0, 0.0)

    def poll(self):
        p, out = self.p, 0
        n = p.r32(0x2000)
        if (n - self.pos) & 0xFFFFFFFF > 256:
            self.pos = n
        while self.pos != n:
            o = 0x2800 + 8 * (self.pos % 256)
            payload, hi = p.r32(o), p.r32(o + 4)
            if (hi >> 16) != (self.pos & 0xFFFF):
                break                                               # not in memory yet: next time
            kind = (hi >> 12) & 15
            if kind == 1:
                if payload & 0x200:
                    out |= KEYS.get(payload & 0x1FF, 0)
            elif kind in (3, 5, 7, 9, 11, 13):
                now = payload & (RIGHT | LEFT | A | B)
                out |= now & ~self.state.get(kind, 0)
                self.state[kind] = now
            self.pos = (self.pos + 1) & 0xFFFFFFFF
        t = time.time()
        down = 0
        for s in self.state.values():
            down |= s & (RIGHT | LEFT)
        if down != self.held[0] or not down:
            self.held = (down, t + 0.5)
        elif t >= self.held[1]:
            out |= down
            self.held = (down, t + 0.15)
        return out


def saved():
    """the width's step the settings hold, or None"""
    try:
        with open(SETTINGS) as f:
            for line in f:
                k, _, v = line.strip().partition("=")
                if k == KEY and v.strip().isdigit() and 100 - STEPS <= int(v) <= 100:
                    return 100 - int(v)
    except OSError:
        pass
    return None


def save(n):
    """the settings' line written, the file's other lines as they are"""
    try:
        with open(SETTINGS) as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    line = "%s=%d" % (KEY, 100 - n)
    at = [i for i, s in enumerate(lines) if s.strip().partition("=")[0] == KEY]
    if at:
        lines[at[0]] = line
        for i in reversed(at[1:]):
            del lines[i]
    else:
        lines.append(line)
    os.makedirs(os.path.dirname(SETTINGS) or ".", exist_ok=True)
    tmp = SETTINGS + ".new"
    with open(tmp, "w") as f:
        f.write("\n".join(lines) + "\n")
        f.flush()
        os.fsync(f.fileno())
    # the old file goes first, as Pinedra Collection saves it: on the card's exFAT a rename over a file that is there
    # lost that file's clusters under MiSTer's older kernels
    try:
        os.remove(SETTINGS)
    except OSError:
        pass
    os.rename(tmp, SETTINGS)


def main():
    show = None
    if len(sys.argv) == 3 and sys.argv[1] == "--show" and sys.argv[2].isdigit() and 80 <= int(sys.argv[2]) <= 100:
        show = 100 - int(sys.argv[2])
    elif len(sys.argv) != 1:
        print(__doc__)
        return 2
    p = Phys()
    fields = p.r32(0x2008) & 0xFFFF
    time.sleep(0.3)
    if p.r32(0x10) != TAG_PVR2 or p.r32(0x2008) & 0xFFFF == fields:
        # the tag stays in memory when another core is loaded over this one; a core that runs counts its fields
        print("No SPEC VR2 core is running. Load the core first.")
        return 2
    core = Core(p)

    def leave(*_):
        raise SystemExit(3)
    signal.signal(signal.SIGTERM, leave)
    signal.signal(signal.SIGHUP, leave)
    try:
        if show is not None:
            core.draw(show)
            return 0
        width = Width(p)
        n = saved()
        if n is None:
            n = width.get()
        try:
            if n != width.get() or width.found[1] != TAG_APOS:
                width.put(n)
            core.draw(n)
            pad = Pad(p)
            while True:
                time.sleep(0.01)
                if not core.alive():
                    raise Gone()
                keys = pad.poll()
                if keys & A:
                    save(n)
                    print("Saved: %s=%d" % (KEY, 100 - n))
                    return 0
                if keys & B:
                    width.back()
                    return 0
                m = max(0, min(STEPS, n + (1 if keys & LEFT else 0) - (1 if keys & RIGHT else 0)))
                if m != n:
                    n = m
                    width.put(n)
                    core.draw(n)
        except SystemExit:
            if core.alive():
                width.back()
            raise
    except Gone:
        print("The core was taken away.")
        return 75


if __name__ == "__main__":
    sys.exit(main())
