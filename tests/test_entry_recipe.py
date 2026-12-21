"""tools/decomp/entry_recipe.py: a saved machine state turned into a recipe (copies out of two ROMs, and the words
found in neither) and built again from the ROMs, on made-up bytes."""

import hashlib
import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools", "decomp"))
import entry_recipe as E                                            # noqa: E402


def noise(seed, n):
    """n bytes that depend on nothing but the seed (a hash's output, block after block)"""
    out = bytearray()
    k = 0
    while len(out) < n:
        out += hashlib.sha256(b"%d %d" % (seed, k)).digest()
        k += 1
    return bytes(out[:n])


def state():
    bios, rom = noise(1, 0x4000), noise(2, 0x9000)
    ram = bytearray(0x10000)
    ram[0x2000:0x2000 + 0x3000] = rom[0x100:0x3100]         # the game's image
    ram[0x0400:0x0400 + 0x800] = bios[0x1000:0x1800]        # a block of the BIOS at another place
    struct.pack_into("<4I", ram, 0x0100, 0x0C000100, 0xDEADBEEF, 7, 0x0C00F000)    # what the BIOS computed
    struct.pack_into("<I", ram, 0xF000, 0x12345678)
    aram = bytearray(0x4000)
    aram[0x0000:0x1000] = bios[0x2000:0x3000]               # its sound program
    struct.pack_into("<2I", aram, 0x2000, 1, 2)
    return bios, rom, bytes(ram), bytes(aram)


def test_a_state_comes_back_from_its_recipe_and_the_roms():
    bios, rom, ram, aram = state()
    with tempfile.TemporaryDirectory() as d:
        p = lambda n: os.path.join(d, n)
        for n, data in (("ram", ram), ("aram", aram), ("bios", bios), ("rom", rom)):
            open(p(n), "wb").write(data)
        open(p("regs"), "w").write("pc 0c021000\nr15 0cc00000\n")
        E.make(p("ram"), p("aram"), p("regs"), p("bios"), p("rom"), p("recipe"))
        lines = open(p("recipe")).read().splitlines()
        copies = [l.split() for l in lines if l.startswith("copy ")]
        words = [l.split() for l in lines if l.startswith("words ")]
        # the three blocks are copies, each from its ROM; the seven computed words are in the recipe as they are
        assert sorted((c[1], c[3], int(c[5], 16)) for c in copies) == [("aram", "bios", 0x1000), ("ram", "bios", 0x800),
                                                                       ("ram", "rom", 0x3000)]
        assert sum(len(w) - 3 for w in words) == 7
        assert "reg pc 0c021000" in lines
        os.mkdir(p("out"))
        assert E.apply(p("recipe"), p("bios"), p("rom"), p("out")) == 0
        assert open(os.path.join(p("out"), "entry_ram.bin"), "rb").read() == ram
        assert open(os.path.join(p("out"), "entry_aram.bin"), "rb").read() == aram
        assert open(os.path.join(p("out"), "entry_regs.txt")).read() == "pc 0c021000\nr15 0cc00000\n"


def test_another_revision_of_a_rom_is_told():
    bios, rom, ram, aram = state()
    with tempfile.TemporaryDirectory() as d:
        p = lambda n: os.path.join(d, n)
        for n, data in (("ram", ram), ("aram", aram), ("bios", bios), ("rom", rom)):
            open(p(n), "wb").write(data)
        open(p("regs"), "w").write("pc 0c021000\n")
        E.make(p("ram"), p("aram"), p("regs"), p("bios"), p("rom"), p("recipe"))
        other = bytearray(bios)
        other[0x1004] ^= 1                                   # one bit of the BIOS another
        open(p("bios2"), "wb").write(other)
        os.mkdir(p("out"))
        assert E.apply(p("recipe"), p("bios2"), p("rom"), p("out")) == 1
        assert not os.path.exists(os.path.join(p("out"), "entry_ram.bin"))
