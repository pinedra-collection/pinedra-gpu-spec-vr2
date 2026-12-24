#!/usr/bin/env python3
"""The VR2 core's analog video clock set for the picture's width (doc/VR2_RTL.md R8), measured on the MiSTer.

Run on the MiSTer with the VR2 core loaded:   ssh mister-fpga python3 - < tools/vr2/vclk_check.py [w ...]
(default widths 0 5 10 15 20 0). For each width w (the picture 100 - w percent wide) it writes the control block's
+0x48 (the analog position word: "APOS", the width in [24:20], no move) and reads +0x80, which the core writes after
each idle poll: [19:0] clocks of the core's 100 MHz from one toggle of the video clock's divider to the next (2^16 video
clocks), [24:20] the width the PLL has, [63:32] "VCLK". The video clock is then 2^16 x 100 MHz / [19:0]; it should be
25 MHz x 100 / (100 - w). Exit status 1 when a width is not reached or the clock is off by more than 0.2 %."""
import mmap, os, struct, sys, time

CTRL = 0x31000000
APOS = 0x534F5041
VCLK = 0x4B4C4356

def main():
    widths = [int(a) for a in sys.argv[1:]] or [0, 5, 10, 15, 20, 0]
    fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
    m = mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=CTRL)
    def rd(off):
        return struct.unpack_from("<Q", m, off)[0]
    def wr(off, v):
        struct.pack_into("<I", m, off, v & 0xFFFFFFFF)
        struct.pack_into("<I", m, off + 4, v >> 32)
    old48 = rd(0x48)
    bad = 0
    try:
        for w in widths:
            wr(0x48, (APOS << 32) | (w << 20))
            want = 25.0 * 100 / (100 - w)
            got = None
            for _ in range(40):                       # up to 2 s for the PLL to take it and the measure to follow
                time.sleep(0.05)
                s = rd(0x80)
                if s >> 32 != VCLK:
                    continue
                per, now = s & 0xFFFFF, (s >> 20) & 31
                if now == w and per:
                    time.sleep(0.02)                  # a whole measure at the new clock (2.6 ms at 25 MHz)
                    per = rd(0x80) & 0xFFFFF
                    got = 65536 * 100.0 / per
                    break
            if got is None:
                s = rd(0x80)
                print("width %2d: not reached (+0x80 = %016x)" % (w, s))
                bad = 1
                continue
            err = (got - want) / want * 100
            ok = abs(err) <= 0.2
            bad |= not ok
            print("width %2d (%3d %%): video clock %.4f MHz, asked %.4f MHz, %+.3f %%  %s"
                  % (w, 100 - w, got, want, err, "OK" if ok else "BAD"))
    finally:
        wr(0x48, old48)
    sys.exit(bad)

main()
