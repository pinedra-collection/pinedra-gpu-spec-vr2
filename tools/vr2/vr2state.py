#!/usr/bin/env python3
"""vr2state.py [SECONDS]: what a Pinedra SPEC VR2 test build says about its start.

A test build is the core compiled with the macro PND_DBG_START (fpga/own/pinedra_top.sv has the wires' pages,
doc/VR2_RTL.md section 26 what they were made for). It puts 48 of its wires where the MiSTer's ARM can read them
with the core dead: who has the block that
programs the PLLs, which PLLs are locked, what holds the core, which clocks run, whether the core reached memory.
This script reads them for SECONDS (3 unless given) and prints each with every value it saw. It reads only: nothing
is written, to the core or to the card. Run it over SSH with the test build loaded:

    python3 vr2state.py

and send us everything it prints."""
import mmap, os, struct, sys, time

PAGES = [
    ("the PLL block's wait", "the block is the core clock's", "the block is the video clock's"),
    ("the core asked a write (stays)", "the PLL block's reset", "the HDMI mode being written"),
    ("the core clock asks for the block", "the video clock asks for the block", "the HDMI block's reset"),
    ("the core's PLL locked", "the HDMI PLL locked", "the video PLL locked"),
    ("HDMI running", "the core held for a clock change", "the core's clock let through"),
    None,                                                # 5: gpu_clk's state
    ("the first 20 ms", "the HPS holds its reset", "main asks a reset"),
    ("the reset button", "the stop at the core's guard", "the guard's reset of the core"),
    ("the core's reset", "the core PLL's reset stage", "the core's port at rest"),
    ("an HDMI mode asked", "the 50 MHz clock alive", "the idle block's watchdog reset the video PLL (stays)"),
    ("the core's clock alive", "the video clock alive", "the audio PLL locked"),
    ("the port busy", "a write reached the port (stays)", "a write taken by the port (stays)"),
    ("the lock the PLL block sees", "its phase_done", "its start-up (mdio_dis)"),
    None,                                                # 13: the clock code the PLL has
    None,                                                # 14: the clock code asked for
    ("the core's PLL reset for want of lock (stays)", "the video PLL the same (stays)", "the video clock's sequence busy"),
]
NUMBERS = {5: ("the core clock's sequence", ["idle", "waiting for the core to rest", "stopping the clock",
                                             "asking for the block", "writing", "between writes",
                                             "waiting for the lock", "starting the clock"]),
           13: ("the clock code the PLL has", ["100 MHz", "109 MHz", "120 MHz", "133 MHz", "4", "5", "6", "7"]),
           14: ("the clock code asked for", ["100 MHz", "109 MHz", "120 MHz", "133 MHz", "4", "5", "6", "7"])}
ALIVE = {(9, 1), (10, 2), (10, 1)}                       # wires that change while their clock runs (page, bit)


def main():
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 3.0
    fd = os.open("/dev/mem", os.O_RDONLY | os.O_SYNC)
    mgr = mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ, offset=0xFF706000)
    ram = mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ, offset=0x31000000)
    u32 = struct.Struct("<I")
    seen = [dict() for _ in range(16)]
    reads = 0
    t0 = time.time()
    while time.time() - t0 < secs:
        a = u32.unpack_from(mgr, 0x10)[0]
        v = u32.unpack_from(mgr, 0x14)[0]
        b = u32.unpack_from(mgr, 0x10)[0]
        if not (a & b & 0x80000000) or (v & 0x800C0000) != 0x00040000:
            continue                                     # main is talking to the core: not the status word
        d = (v >> 20) & 0xFF
        seen[d >> 4][(d >> 1) & 7] = seen[d >> 4].get((d >> 1) & 7, 0) + 1
        reads += 1
    try:
        name = open("/tmp/CORENAME").read().strip()
    except OSError:
        name = "?"
    tag, level, ver = (u32.unpack_from(ram, o)[0] for o in (0x10, 0x14, 0x58))
    print("core name %s, tag %08x (%s), level %d, version word %08x, %d reads in %.1f s" %
          (name, tag, "PVR2: the core came up" if tag == 0x32525650 else "no tag: the core did not come up",
           level, ver, reads, secs))
    pages = sum(1 for s in seen if s)
    if pages < 16:
        print("only %d of 16 pages seen: %s" % (pages, "this is not the test build, or no core is loaded"
                                                if pages <= 1 else "read for longer (python3 vr2state.py 10)"))
    for p in range(16):
        vals = sorted(seen[p].items(), key=lambda x: -x[1])
        if not vals:
            print("page %2d  not seen" % p)
            continue
        if PAGES[p] is None:
            what, names = NUMBERS[p]
            print("page %2d  %-46s %s" % (p, what, ", ".join("%d %s (%d)" % (k, names[k], n) for k, n in vals)))
            continue
        for bit in (2, 1, 0):
            got = sorted({(k >> bit) & 1 for k, _ in vals})
            text = str(got[0]) if len(got) == 1 else "0 and 1"
            if (p, bit) in ALIVE:
                text += "  (alive)" if len(got) == 2 else "  (NOT changing)"
            print("page %2d  %-46s %s" % (p, PAGES[p][2 - bit], text))


main()
