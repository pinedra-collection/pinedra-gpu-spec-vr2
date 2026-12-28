#!/usr/bin/env python3
"""A NAOMI cartridge's program out of its ROM set (doc/DECOMP.md, step 1 for an arcade title).

    naomi_rom.py SET.zip OUTDIR [--layout FILE]

A NAOMI game is a ROM board: one program ROM (EPR, "ic22") and mask ROMs (MPR), each at its place in the board's
address space. The board's first 0x500 bytes are a header the BIOS reads (doc/DECOMP.md has the fields): the game's
names, and a list of regions it copies from the ROM into system RAM (offset in the ROM, address in RAM, length) before
it jumps to the entry point.
Those regions are the game's executable, the counterpart of a Dreamcast disc's 1ST_READ.BIN; everything else on the
board is data the game reads through the board's registers while it runs.

The layout (which file lies where) is the ROM set's, as MAME's and Flycast's tables give it. Known sets are below;
--layout names a text file of "FILE OFFSET" lines (hex) for another. Written to OUTDIR:

    rom.bin          the board's address space as far as the set fills it (0xFF where no ROM is)
    header.txt       the header's fields
    game.bin, BASE   the game's load regions as they lie in RAM from the lowest address, and that address (hex)
    test.bin, TEST_BASE   the same for the test mode's program, when it has regions of its own
    regions.txt      every region: which program, ROM offset, RAM address, length

Nothing of this is game data in the repository: it is written where you say, from your own ROM set.
"""
import struct
import sys
import zipfile

LAYOUTS = {
    "crzytaxi": [("epr-21684.ic22", 0x0000000), ("mpr-21671.ic1", 0x0800000), ("mpr-21672.ic2", 0x1000000),
                 ("mpr-21673.ic3", 0x1800000), ("mpr-21674.ic4", 0x2000000), ("mpr-21675.ic5", 0x2800000),
                 ("mpr-21676.ic6", 0x3000000), ("mpr-21677.ic7", 0x3800000), ("mpr-21678.ic10", 0x5000000),
                 ("mpr-21679.ic11", 0x5800000), ("mpr-21680.ic12s", 0x6000000), ("mpr-21681.ic13s", 0x6800000),
                 ("mpr-21682.ic14s", 0x7000000), ("mpr-21683.ic15s", 0x7800000)],
}


def text(b):
    return b.split(b"\0")[0].decode("ascii", "replace").rstrip()


def regions(rom, at):
    out = []
    for k in range(8):
        off, ram, n = struct.unpack_from("<3I", rom, at + 12 * k)
        if off == 0xFFFFFFFF:
            break
        if n:
            out.append((off, ram, n))
    return out


def image(rom, regs):
    """the regions as they lie in RAM, from the lowest address (gaps 0)"""
    if not regs:
        return None, b""
    base = min(r[1] for r in regs) & 0x1FFFFFFF
    end = max((r[1] & 0x1FFFFFFF) + r[2] for r in regs)
    img = bytearray(end - base)
    for off, ram, n in regs:
        a = (ram & 0x1FFFFFFF) - base
        img[a:a + n] = rom[off:off + n]
    return base, bytes(img)


def main():
    args = sys.argv[1:]
    layout_file = None
    if "--layout" in args:
        i = args.index("--layout")
        layout_file = args[i + 1]
        del args[i:i + 2]
    if len(args) != 2:
        sys.exit(__doc__)
    zpath, out = args
    z = zipfile.ZipFile(zpath)
    name = zpath.replace("\\", "/").split("/")[-1].rsplit(".", 1)[0]
    if layout_file:
        layout = [(l.split()[0], int(l.split()[1], 16)) for l in open(layout_file) if l.strip() and l[0] != "#"]
    elif name in LAYOUTS:
        layout = LAYOUTS[name]
    else:
        sys.exit("no layout known for the set %r: give --layout FILE (FILE OFFSET lines)" % name)
    size = max(off + z.getinfo(f).file_size for f, off in layout)
    rom = bytearray(b"\xFF" * size)
    for f, off in layout:
        d = z.read(f)
        rom[off:off + len(d)] = d
    rom = bytes(rom)
    open(out + "/rom.bin", "wb").write(rom)

    h = []
    h.append("hardware        %s" % text(rom[0:16]))
    h.append("maker           %s" % text(rom[0x10:0x30]))
    for k, region in enumerate(("Japan", "USA", "Export", "Korea", "Australia", "6", "7", "8")):
        t = text(rom[0x30 + 32 * k:0x50 + 32 * k])
        if t:
            h.append("name (%s)%s %s" % (region, " " * max(0, 8 - len(region)), t))
    year, month, day = struct.unpack_from("<HBB", rom, 0x130)
    h.append("date            %04d-%02d-%02d" % (year, month, day))
    h.append("game id         %s" % text(rom[0x134:0x138]))
    mode, wait = struct.unpack_from("<2H", rom, 0x138)
    h.append("rom mode        %d%s" % (mode, " (offsets | 0x20000000)" if mode else ""))
    h.append("rom wait flag   %d%s" % (wait, " (the G1 bus timings from the header)" if wait else ""))
    country, cabinet, res, vert, serial, service = struct.unpack_from("<6B", rom, 0x428)
    h.append("regions         %s" % " ".join(n for k, n in enumerate(("Japan", "USA", "Export", "Korea", "Australia"))
                                             if country >> k & 1) or "none named")
    h.append("players         %s" % (" ".join(str(k + 1) for k in range(4) if cabinet >> k & 1) or "not said"))
    h.append("monitor         %s, %s" % ({0: "31 kHz", 1: "15 kHz"}.get(res, "either rate"),
                                         {1: "horizontal", 2: "vertical"}.get(vert, "either way")))
    game, test = regions(rom, 0x360), regions(rom, 0x3C0)
    gpc, tpc = struct.unpack_from("<2I", rom, 0x420)
    h.append("game entry      %08X" % gpc)
    h.append("test entry      %08X" % tpc)
    h.append("header plain    %s" % ("yes" if rom[0x4FF] == 0xFF else "no (encrypted from 0x010)"))
    with open(out + "/regions.txt", "w") as f:
        for what, regs in (("game", game), ("test", test)):
            for off, ram, n in regs:
                f.write("%s rom %08X ram %08X length %08X\n" % (what, off, ram, n))
                h.append("%s region     ROM %08X -> RAM %08X, %d bytes" % (what, off, ram, n))
    base, img = image(rom, game)
    if img:
        open(out + "/game.bin", "wb").write(img)
        open(out + "/BASE", "w").write("%08X\n" % base)
        h.append("game.bin        %d bytes at %08X" % (len(img), base))
    tbase, timg = image(rom, [r for r in test if r not in game])
    if timg:
        open(out + "/test.bin", "wb").write(timg)
        open(out + "/TEST_BASE", "w").write("%08X\n" % tbase)
        h.append("test.bin        %d bytes at %08X" % (len(timg), tbase))
    open(out + "/header.txt", "w").write("\n".join(h) + "\n")
    print("\n".join(h))


if __name__ == "__main__":
    main()
