#!/usr/bin/env python3
"""entry_recipe.py - A recipe for the machine a NAOMI BIOS hands to a game, made from a saved state and the ROMs.

    entry_recipe.py make RAM.bin ARAM.bin REGS.txt BIOS.bin ROM.bin OUT.recipe
    entry_recipe.py apply IN.recipe BIOS.bin ROM.bin OUTDIR        -> entry_ram.bin, entry_aram.bin, entry_regs.txt

A saved state (tools/decomp/flycast_entry.py: system RAM, sound RAM and the registers at the game's entry) is the
BIOS's and the game's bytes, so it cannot be passed on. Nearly all of it is copied from the two ROMs, though: the
game's image, the BIOS's own code and tables in RAM, its sound program. `make` finds for every part of the state that
is not zero where in the BIOS ROM or the game's ROM the same bytes lie, and writes the copies as a recipe: where to,
where from, how long. What is found in neither (what the BIOS computed: its variables, its stack) goes in as the
words themselves. `apply` builds the state again from a player's own ROMs and checks it against the recipe's
checksums, so a ROM of another revision is told and not run.

The recipe's lines: `size ram N`, `size aram N`; `copy ram|aram DST bios|rom SRC LEN` (hex, bytes); `words ram|aram
DST W W ...` (hex, little-endian words); `reg NAME VALUE` (the registers, as saved); `sha256 ram|aram HEX`."""
import hashlib
import struct
import sys

MIN = 16                    # a copy is at least this many bytes: a shorter match says nothing about where it came from
ROM_SPAN = 0x800000         # the part of the game's ROM that is searched: the program ROM and what follows it


def index(data, span):
    """every 8 bytes at a multiple of 4 -> where they lie (the first 16 places)"""
    idx = {}
    for off in range(0, min(len(data), span) - 7, 4):
        k = data[off:off + 8]
        if k == b"\0" * 8 or k == b"\xff" * 8:
            continue
        v = idx.get(k)
        if v is None:
            idx[k] = [off]
        elif len(v) < 16:
            v.append(off)
    return idx


def same(a, ai, b, bi):
    """how many bytes a[ai:] and b[bi:] have in common from their starts"""
    n, top = 0, min(len(a) - ai, len(b) - bi)
    step = 65536
    while n < top:
        m = min(step, top - n)
        if a[ai + n:ai + n + m] == b[bi + n:bi + n + m]:
            n += m
            continue
        if m == 1:
            break
        step = max(1, m // 16)
    return n


def cover(name, target, sources, out):
    """the target's bytes that are not zero as copies and words; -> (bytes copied, words written)"""
    copied = lit = 0
    p, n = 0, len(target)
    pend = []                                   # literal words in a row: (address, words)
    def flush():
        if pend:
            out.append("words %s %x %s" % (name, pend[0][0], " ".join("%x" % w for _, w in pend)))
            del pend[:]
    while p < n:
        if target[p:p + 4] == b"\0\0\0\0":
            # skip zeros quickly
            q = p + 4
            while q < n and target[q:q + 4096] == b"\0" * min(4096, n - q):
                q += 4096
            while q < n and target[q:q + 4] == b"\0\0\0\0":
                q += 4
            p = q
            continue
        best = (0, None, 0)
        key = target[p:p + 8]
        for sname, data, idx in sources:
            for off in idx.get(key, ()):
                m = same(target, p, data, off) & ~3
                if m > best[0]:
                    best = (m, sname, off)
        if best[0] >= MIN:
            flush()
            out.append("copy %s %x %s %x %x" % (name, p, best[1], best[2], best[0]))
            copied += best[0]
            p += best[0]
        else:
            w = struct.unpack_from("<I", target, p)[0]
            if pend and pend[-1][0] + 4 != p:
                flush()
            pend.append((p, w))
            lit += 1
            p += 4
    flush()
    return copied, lit


def make(ram_p, aram_p, regs_p, bios_p, rom_p, out_p):
    ram, aram = open(ram_p, "rb").read(), open(aram_p, "rb").read()
    bios, rom = open(bios_p, "rb").read(), open(rom_p, "rb").read()
    sources = [("bios", bios, index(bios, len(bios))), ("rom", rom, index(rom, ROM_SPAN))]
    out = ["size ram %x" % len(ram), "size aram %x" % len(aram)]
    for name, target in (("ram", ram), ("aram", aram)):
        c, l = cover(name, target, sources, out)
        print("%s: %d bytes copied in %d copies, %d words written as they are" % (name, c, sum(1 for o in out if o.startswith("copy " + name + " ")), l))
    for line in open(regs_p):
        if line.strip():
            out.append("reg " + " ".join(line.split()))
    out.append("sha256 ram " + hashlib.sha256(ram).hexdigest())
    out.append("sha256 aram " + hashlib.sha256(aram).hexdigest())
    out.append("sha256 bios " + hashlib.sha256(bios).hexdigest())
    open(out_p, "w").write("\n".join(out) + "\n")
    print("%s: %d lines, %d bytes" % (out_p, len(out), sum(len(o) + 1 for o in out)))


def apply(recipe_p, bios_p, rom_p, outdir):
    import os
    src = {"bios": open(bios_p, "rb").read(), "rom": open(rom_p, "rb").read()}
    buf, regs, sums = {}, [], {}
    for line in open(recipe_p):
        v = line.split()
        if not v or v[0].startswith("#"):
            continue
        if v[0] == "size":
            buf[v[1]] = bytearray(int(v[2], 16))
        elif v[0] == "copy":
            dst, s, n = int(v[2], 16), int(v[4], 16), int(v[5], 16)
            buf[v[1]][dst:dst + n] = src[v[3]][s:s + n]
        elif v[0] == "words":
            dst = int(v[2], 16)
            struct.pack_into("<%dI" % (len(v) - 3), buf[v[1]], dst, *(int(w, 16) for w in v[3:]))
        elif v[0] == "reg":
            regs.append(" ".join(v[1:]))
        elif v[0] == "sha256":
            sums[v[1]] = v[2]
    bad = [k for k in ("ram", "aram") if hashlib.sha256(bytes(buf[k])).hexdigest() != sums.get(k)]
    if bad:
        print("the state built from these ROMs is not the recipe's (%s): another revision of the BIOS or the game?" % ", ".join(bad))
        return 1
    open(os.path.join(outdir, "entry_ram.bin"), "wb").write(buf["ram"])
    open(os.path.join(outdir, "entry_aram.bin"), "wb").write(buf["aram"])
    open(os.path.join(outdir, "entry_regs.txt"), "w").write("\n".join(regs) + "\n")
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 7 and a[0] == "make":
        make(*a[1:])
    elif len(a) == 5 and a[0] == "apply":
        sys.exit(apply(*a[1:]))
    else:
        print(__doc__)
        sys.exit(2)
