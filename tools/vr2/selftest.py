#!/usr/bin/env python3
"""The Pinedra GPU SPEC VR2 core's self-test. Runs on the MiSTer, as root, with the core loaded and no program using
it: draws the frames of a packed file (tools/vr2/selftest_pack.py: synthetic frames, no title's data) and compares
every pixel with the specification's picture.

    python3 selftest.py [FRAMES.bin] [--loops N] [--core CORE.rbf [--cfg FILE]] [--list]

Without --core the frames are drawn at the clock the core runs on, the OSD's "GPU clock": choose another there and
run the test again. The core is timed for 100 MHz; whether a board holds a faster setting is found by this test.

--core CORE.rbf tries all four settings in one go: for each, the setting is written into the core's saved options
(--cfg, by default "/media/fat/config/Pinedra SPEC VR2.CFG", named after the core: the file's byte 8, where a core
of level 1 reads the options' bits 65:64, the list from 100 MHz up, and a core of level 2 on bits 67:66, the list from
133 MHz down; both are written) and the core loaded again through MiSTer's command file. The saved setting is put back at the end, with one more load.

--loops N draws every frame N times (default 3): a fault that comes and goes shows as a frame right once and wrong
once. The result is 0 when every frame was right every time, 1 when not, 2 when nothing was drawn (no such core, a
program using it, no frames file). A picture is compared as one CRC-32 a tile of 32 x 32 pixels; a frame that differs
is reported with its tiles.

Python 3 with its standard library alone (MiSTer's Linux has it). Nothing is left in memory that a program started
afterwards would trip over: such a program starts a session of its own.
"""
import json
import mmap
import os
import signal
import struct
import sys
import time
import zlib

LO, HI = 0x20000000, 0x40000000         # the FPGA's half of the memory
TAG = 0x32525650                        # "PVR2" at the control block's 0x10 (SPEC_VR2 section 2)
CLOCKS = ("100", "109.1", "120", "133.3")
CMD = "/dev/MiSTer_cmd"


class Phys:
    """physical memory through /dev/mem"""

    def __init__(self):
        self.fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
        self.page = mmap.PAGESIZE

    def _map(self, addr, n):
        if not (LO <= addr and addr + n <= HI):
            raise SystemExit("address outside the FPGA's memory: %x" % addr)
        base = addr & ~(self.page - 1)
        span = ((addr + n - base + self.page - 1) // self.page) * self.page
        return mmap.mmap(self.fd, span, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=base), addr - base

    def write(self, addr, data):
        for o in range(0, len(data), 1 << 20):
            chunk = data[o:o + (1 << 20)]
            m, off = self._map(addr + o, len(chunk))
            m[off:off + len(chunk)] = chunk
            m.close()

    def read(self, addr, n):
        out = []
        for o in range(0, n, 1 << 20):
            k = min(1 << 20, n - o)
            m, off = self._map(addr + o, k)
            out.append(m[off:off + k])
            m.close()
        return b"".join(out)

    def r32(self, addr):
        return struct.unpack("<I", self.read(addr, 4))[0]

    def w32(self, addr, v):
        self.write(addr, struct.pack("<I", v & 0xFFFFFFFF))


class Bundle:
    def __init__(self, path):
        self.f = open(path, "rb")
        magic, ver, n = struct.unpack("<4sII", self.f.read(12))
        if magic != b"PVST" or ver != 1:
            raise SystemExit("%s is not a self-test file of this version" % path)
        self.h = json.loads(self.f.read(n).decode())
        self.base = 12 + n

    def part(self, e):
        addr, off, n, size = e
        self.f.seek(self.base + off)
        d = zlib.decompress(self.f.read(n))
        assert len(d) == size
        return addr, d


def clock_of(p, ctrl):
    """the core's clock as the core measures it (doc/CORE.md section 6, 0x88), in MHz, or None"""
    lo, hi = struct.unpack("<II", p.read(ctrl + 0x88, 8))
    return (lo & 0xFFFFF) * 50.0 / 65536 if hi == 0x4B4C4343 else None


def identity(p, ctrl):
    tag, level = struct.unpack("<II", p.read(ctrl + 0x10, 8))
    return tag, level


def draw(p, b, f, written):
    """one frame through the ring; returns (the tiles that differ, the renderer's clocks, a note or None)"""
    h = b.h
    ctrl = h["ctrl"]
    for e in f["writes"]:
        if written.get(e[0]) != e[1]:       # (a frame drawn again: its parts are still there)
            addr, d = b.part(e)
            p.write(addr, d)
            written[addr] = e[1]
    fb, w, hh, stride = f["fb"]
    p.write(fb, b"\xEF\xBE\xAD\xDE" * (stride // 4 * hh))            # no picture of an earlier frame to be found
    ring = f["ring"]
    words = ring + [0] * (len(ring) & 1)
    p.write(h["ring_at"], struct.pack("<%dI" % len(words), *words))
    size = 16
    while size < len(ring) + 1:
        size *= 2
    p.write(ctrl + 0x20, struct.pack("<II", h["ring_at"], size))
    p.write(ctrl + 0x28, struct.pack("<II", h["heap"][0], h["heap"][1]))
    fa, fv = f["fence"]
    p.w32(fa, 0)
    epoch = (((p.r32(ctrl + 0x30) >> 20) & 0xFFF) % 0xFFF) + 1
    p.w32(ctrl + 0x30, (epoch << 20) | len(ring))                    # one store starts the session
    t0 = time.time()
    while p.r32(fa) != fv:
        if time.time() - t0 > 5.0:
            return None, 0, "the frame did not end in 5 s"
        time.sleep(0.002)
    frames, cycles = struct.unpack("<II", p.read(ctrl + 0x08, 8))
    st18 = struct.unpack("<Q", p.read(ctrl + 0x18, 8))[0]
    note = "the bin heap overflowed" if (st18 >> 32) & 1 else "an unknown opcode" if (st18 >> 33) & 1 else None
    raw = p.read(fb, stride * hh)
    tile = h["tile"]
    bad = []
    k = 0
    for ty in range(0, hh, tile):
        for tx in range(0, w, tile):
            c = 0
            for y in range(ty, min(ty + tile, hh)):
                o = y * stride + 4 * tx
                c = zlib.crc32(raw[o:o + 4 * (min(tx + tile, w) - tx)], c)
            if c != f["tiles"][k]:
                bad.append((tx // tile, ty // tile))
            k += 1
    return bad, cycles, note


def run(p, b, loops):
    """every frame loops times at the clock the core has; returns (frames right every time, frames, the clock), or
    None when nothing could be drawn (said why)"""
    ctrl = b.h["ctrl"]
    tag, level = identity(p, ctrl)
    if tag != TAG:
        print("No SPEC VR2 core is loaded (the control block's tag is %08x, not \"PVR2\")." % tag)
        return None
    head0 = p.read(ctrl + 0x38, 8)
    shown0 = p.r32(ctrl + 0x2008)
    time.sleep(0.3)
    if p.r32(ctrl + 0x2008) == shown0:
        # the tag stays in memory when another core is loaded over this one; a core that runs counts its screen's
        # fields in the display word (doc/CORE.md section 6, 0x2008)
        print("No SPEC VR2 core is running: its tag is in memory, but its display word stands still (another core "
              "was loaded since).")
        return None
    if p.read(ctrl + 0x38, 8) != head0:
        print("A program is using the core (its ring is moving): end it first.")
        return None
    mhz = clock_of(p, ctrl)
    ver = struct.unpack("<HHH", p.read(ctrl + 0x58, 6))
    # 0x58 is the core's own version from level 2 on; a core of level 1 has the GL core's there, whose base it shares
    print("SPEC VR2 core%s, level %d%s, GPU clock %s"
          % (" %d.%d.%d" % (ver[2], ver[1], ver[0]) if level >= 2 else "", level,
             " (shared parts of core %d.%d.%d)" % (ver[2], ver[1], ver[0]) if level < 2 else "",
             "%.1f MHz" % mhz if mhz else "not measured"))
    for e in b.h["common"]:
        addr, d = b.part(e)
        p.write(addr, d)
    written = {}
    good = 0
    for f in b.h["frames"]:
        faults, cyc, notes = 0, [], []
        tiles = set()
        for _ in range(loops):
            bad, cycles, note = draw(p, b, f, written)
            if bad is None:                 # the core does not answer: the frames after it would only wait as long
                print("  HANGS   %-22s %s; the frames after it are not drawn" % (f["name"], note))
                return good, len(b.h["frames"]), mhz
            if note:
                notes.append(note)
            cyc.append(cycles)
            if bad:
                faults += 1
                tiles.update(bad)
        ms = (" %5.1f ms" % (max(cyc) / (mhz * 1000.0))) if cyc and mhz else ""
        if not faults and not notes:
            good += 1
            print("  ok      %-22s %8d clocks%s" % (f["name"], max(cyc), ms))
        else:
            faults = faults or loops
            where = ""
            if tiles:
                t = sorted(tiles, key=lambda q: (q[1], q[0]))
                where = ": %d of %d tiles, (column, row) %s%s" % (len(t), len(f["tiles"]),
                        " ".join("(%d,%d)" % q for q in t[:8]), " ..." if len(t) > 8 else "")
            print("  WRONG   %-22s %d of %d times%s%s" % (f["name"], faults, loops, where,
                  "; " + ", ".join(sorted(set(notes))) if notes else ""))
    return good, len(b.h["frames"]), mhz


def command(text):
    """a line into MiSTer's command file; False when MiSTer did not listen within ten seconds. It makes the file anew
    each time it starts, which it does behind every core's load: an open that waits could wait on the old one for good."""
    t0 = time.time()
    while time.time() - t0 < 10:
        try:
            fd = os.open(CMD, os.O_WRONLY | os.O_NONBLOCK)
        except OSError:                     # nobody listening yet, or the file not made yet
            time.sleep(0.2)
            continue
        try:
            os.write(fd, text.encode())
        finally:
            os.close(fd)
        return True
    return False


def load_core(p, ctrl, core):
    """the core loaded again through MiSTer's command file; True when it reports itself"""
    for _ in range(3):
        p.write(ctrl + 0x10, bytes(8))
        if not command("load_core %s\n" % core):
            continue
        t0 = time.time()
        while time.time() - t0 < 15:
            time.sleep(0.5)
            if identity(p, ctrl)[0] == TAG:
                time.sleep(3.0)             # the clock's word comes with the core's first idle polls
                return True
    return False


def main():
    args = sys.argv[1:]

    def opt(name, default=None):
        if name in args:
            i = args.index(name)
            v = args[i + 1]
            del args[i:i + 2]
            return v
        return default

    loops = int(opt("--loops", "3"))
    core = opt("--core")
    cfg = opt("--cfg", "/media/fat/config/Pinedra SPEC VR2.CFG")
    listing = "--list" in args
    if listing:
        args.remove("--list")
    path = args[0] if args else os.path.join(os.path.dirname(os.path.abspath(__file__)), "vr2_selftest.bin")
    if not os.path.exists(path):
        print(__doc__)
        print("No frames file at %s." % path)
        return 2
    b = Bundle(path)
    if listing:
        for f in b.h["frames"]:
            print("%-22s %s" % (f["name"], f["what"]))
        return 0
    p = Phys()
    if core is None:
        r = run(p, b, loops)
        if r is None:
            return 2
        good, n, mhz = r
        print("%d of %d frames right%s." % (good, n, " at %.1f MHz" % mhz if mhz else ""))
        return 0 if good == n else 1
    core = os.path.abspath(core)
    saved = open(cfg, "rb").read() if os.path.exists(cfg) else b""
    result = []

    def ended(*_):                          # a closed session or a kill: the saved setting is still put back
        raise SystemExit(3)
    signal.signal(signal.SIGTERM, ended)
    signal.signal(signal.SIGHUP, ended)
    try:
        for code in range(4):
            d = bytearray(saved.ljust(16, b"\0"))
            d[8] = (d[8] & ~15) | code | ((3 - code) << 2)
            open(cfg, "wb").write(bytes(d))
            print("GPU clock %s MHz:" % CLOCKS[code])
            if not load_core(p, b.h["ctrl"], core):
                print("  the core did not come up")
                result.append((code, 0, len(b.h["frames"])))
                continue
            r = run(p, b, loops)
            if r and r[2] and abs(r[2] - float(CLOCKS[code])) > 1.0:
                print("  the core runs at %.1f MHz, not at the %s MHz asked: the frames below do not count for it"
                      % (r[2], CLOCKS[code]))
                r = (0,) + tuple(r[1:])
            result.append((code, r[0] if r else 0, len(b.h["frames"])))
    finally:
        if saved:
            open(cfg, "wb").write(saved)
        elif os.path.exists(cfg):
            os.remove(cfg)
        load_core(p, b.h["ctrl"], core)
    print("")
    for code, good, n in result:
        print("%5s MHz: %d of %d frames right" % (CLOCKS[code], good, n))
    return 0 if all(good == n for _, good, n in result) else 1


if __name__ == "__main__":
    sys.exit(main())
