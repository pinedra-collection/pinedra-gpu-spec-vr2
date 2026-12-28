#!/usr/bin/env python3
"""Which functions of a finished decomp are also in another program (doc/DECOMP.md: a sibling's C carried over).

    sibling_match.py SIBLING_DIR SIBLING_BIN TARGET_BIN TARGET_BASE [OUT.tsv [MAP.tsv]]

SIBLING_DIR is a decomp made with dc-decomp-kickoff (its functions.txt, BASE and sdk.txt are read), SIBLING_BIN its
executable (1ST_READ.BIN), TARGET_BIN the other program as it lies in RAM from TARGET_BASE (hex): another release of
the game, its arcade original (tools/decomp/naomi_rom.py's game.bin), a game of the same team. The target needs no
analysis yet: no function list, only its bytes. This is the survey before a decomp of the target is set up; with
both set up, the kickoff's own tools/4-boosts/port_equiv.py carries the C and its test cases over.

A function is looked for by its code with the fields that depend on where it sits masked, by the kickoff's rules
(tools/1-2-baseline/sdk_masked.py): the displacement of a load from the literal pool (mov.l, mov.w @(disp,PC)), of
mova and of every branch (bra, bsr, bt, bf, bt/s, bf/s), and the pool's words themselves. What is left is which
instructions the function is made of, with their registers and constants: the same source through the same compiler
gives the same masked code wherever the linker puts it and whatever its neighbours are.

Each sibling function of 16 bytes or more gets one line: its address, size and name, "game" or "sdk" (sdk.txt's
ranges), then

    same        found, every byte the same
    masked      found, the masked code the same (the usual case: another link)
    near R      the best place agrees in R of its masked code words, 0.90 or more (a changed constant or call,
                another schedule of the compiler: likely the same function, to be read)
    part R      the best place agrees in less (0.50 to 0.90: a relative, or chance)
    -           nothing like it

and the target's address, with "x N" when the masked code is at N places (copies, or small look-alikes). The
summary counts functions and bytes, the SDK's ranges apart from the game's own code.

MAP.tsv is what the found functions say about everything else. A function found whole (same or masked, at one
place, 32 bytes or more: a smaller one's masked code is too often another function's too, and a wrong pair votes
wrongly) loads the same things in both programs, load for load: where the sibling's code loads the address of a
function or a variable, the target's loads its own address of it. Each such pair is a vote "the sibling's X is the
target's Y"; the file has one line per sibling address: the target's address with the most votes, the votes for it
and against it, and the sibling's name for it (functions.txt, globals.txt, symbols.txt). That places functions the
match itself did not find (changed ones: their callers still call them) and the game's variables. A pair of
different values that are not both addresses of RAM is a changed constant: the function is then "near", not found
whole (its C needs that constant looked at).
"""
import os
import struct
import sys


VOTER = 32          # a function found whole votes in the map from this size on (bytes)


def load_functions(d):
    fns = []
    for line in open(os.path.join(d, "functions.txt")):
        p = line.split()
        if len(p) >= 4 and p[0] == "F" and int(p[2]) > 0:
            fns.append((int(p[1], 16), int(p[2]), p[3]))
    return fns


def sdk_ranges(d):
    out = []
    path = os.path.join(d, "sdk.txt")
    if os.path.exists(path):
        for line in open(path):
            p = line.split()
            if len(p) >= 3 and p[0] == "range":
                out.append((int(p[1], 16), int(p[2], 16)))
            elif len(p) >= 2 and p[0] == "func":
                out.append((int(p[1], 16), int(p[1], 16) + 1))
    return out


def mask_word(w):
    hi = w >> 12
    if hi in (0xD, 0x9):                                     # mov.l, mov.w @(disp,PC),Rn
        return w & 0xFF00
    if w >> 8 == 0xC7:                                       # mova @(disp,PC),R0
        return 0xC700
    if hi in (0xA, 0xB):                                     # bra, bsr
        return hi << 12
    if w >> 8 in (0x89, 0x8B, 0x8D, 0x8F):                   # bt, bf, bt/s, bf/s
        return w & 0xFF00
    return w


def masked(buf):
    """every 16-bit word of a program masked by itself (the pool's words are not known here)"""
    n = len(buf) // 2
    ws = struct.unpack_from("<%dH" % n, buf)
    return struct.pack("<%dH" % n, *[mask_word(w) for w in ws])


def pool_of(code, addr):
    """the word indices of a function's bytes that are literal-pool entries its own loads reach"""
    n = len(code) // 2
    pool = set()
    for i in range(n):
        if i in pool:
            continue
        w = code[2 * i] | (code[2 * i + 1] << 8)
        pc = addr + 2 * i
        if w >> 12 == 0xD:
            t = (((pc & ~3) + 4 + (w & 0xFF) * 4) - addr) // 2
            pool.update((t, t + 1))
        elif w >> 12 == 0x9:
            pool.add(((pc + 4 + (w & 0xFF) * 2) - addr) // 2)
    return {p for p in pool if 0 <= p < n}


def loads(buf, off, n, addr):
    """the pool values a function's long loads fetch: {word index of the mov.l: value}; buf holds the whole program,
    off the function's place in it, addr its address (the pool can lie past the function's end)"""
    out = {}
    for i in range(n):
        o = off + 2 * i
        w = buf[o] | (buf[o + 1] << 8)
        if w >> 12 == 0xD:
            t = off + ((((addr + 2 * i) & ~3) + 4 + (w & 0xFF) * 4) - addr)
            if 0 <= t and t + 4 <= len(buf):
                out[i] = struct.unpack_from("<I", buf, t)[0]
    return out


def is_ram(v):
    """an address in system RAM (the program, its variables, its heap) through any of its mirrors"""
    return (v >> 24) in (0x0C, 0x0D, 0x8C, 0x8D, 0xAC, 0xAD)


def names_of(d):
    out = {}
    for fn in ("symbols.txt", "globals.txt"):
        path = os.path.join(d, fn)
        if os.path.exists(path):
            for line in open(path):
                p = line.split()
                if len(p) >= 2 and not line.startswith("#"):
                    try:
                        out[int(p[0], 16) & 0x1FFFFFFF] = p[1]
                    except ValueError:
                        pass
    for a, _, name in load_functions(d):
        out[a & 0x1FFFFFFF] = name
    return out


def main():
    if len(sys.argv) < 5:
        sys.exit(__doc__)
    sdir, sbin, tbin, tbase = sys.argv[1:5]
    out = sys.argv[5] if len(sys.argv) > 5 else None
    mapout = sys.argv[6] if len(sys.argv) > 6 else None
    votes = {}
    sib = open(sbin, "rb").read()
    tgt = open(tbin, "rb").read()
    sbase = int(open(os.path.join(sdir, "BASE")).read().strip(), 16)
    tbase = int(tbase, 16)
    tm = masked(tgt)
    sdk = sdk_ranges(sdir)
    is_sdk = lambda a: any(lo <= a < hi for lo, hi in sdk)
    rows, tally = [], {}
    for addr, size, name in load_functions(sdir):
        if size < 16:
            continue
        code = sib[addr - sbase:addr - sbase + (size & ~1)]
        if len(code) < (size & ~1):
            continue
        n = len(code) // 2
        pool = pool_of(code, addr)
        cm = masked(code)
        idx = [i for i in range(n) if i not in pool]                  # the code words
        # runs of code words without a pool entry between them: the places to look from
        runs, start = [], None
        for i in range(n + 1):
            if i < n and i not in pool:
                start = i if start is None else start
            elif start is not None:
                runs.append((start, i))
                start = None
        # where to compare: a whole run places an unchanged function at once; windows of six code words all over
        # the function place one with changes in it (a function of one changed word in every six is not found)
        seeds = [(a, min(b, a + 24)) for a, b in sorted(runs, key=lambda r: r[0] - r[1])[:2] if b - a >= 4]
        for a, b in runs:
            seeds += [(i, i + 6) for i in range(a, b - 5, 6)]
        cands = {}
        for a, b in seeds[:40]:
            if any(r == 1.0 for r in cands.values()):
                break
            piece = cm[2 * a:2 * b]
            at = tm.find(piece)
            tries = 0
            while at >= 0 and tries < 60:
                tries += 1
                if at % 2 == 0:
                    s0 = at - 2 * a
                    if s0 >= 0 and s0 + 2 * n <= len(tm) and s0 not in cands:
                        agree = sum(1 for i in idx if tm[s0 + 2 * i:s0 + 2 * i + 2] == cm[2 * i:2 * i + 2])
                        cands[s0] = agree / len(idx)
                at = tm.find(piece, at + 2)
        if not cands:
            verdict, where = "-", ""
        else:
            best = max(cands.values())
            places = sorted(s for s, r in cands.items() if r == best)
            s0 = places[0]
            if best == 1.0:
                verdict = "same" if tgt[s0:s0 + 2 * n] == code else "masked"
                # load for load: the same value, or an address in each program; anything else is a changed constant
                la, lb = loads(sib, addr - sbase, n, addr), loads(tgt, s0, n, tbase + s0)
                pairs = [(la[i], lb[i]) for i in la if i in lb and i not in pool]
                if any(a != b and not (is_ram(a) and is_ram(b)) for a, b in pairs):
                    verdict = "near const"
                elif len(places) == 1 and size >= VOTER:
                    for a, b in pairs:
                        if is_ram(a) and is_ram(b):
                            v = votes.setdefault(a & 0x1FFFFFFF, {})
                            v[b & 0x1FFFFFFF] = v.get(b & 0x1FFFFFFF, 0) + 1
            elif best >= 0.9:
                verdict = "near %.2f" % best
            elif best >= 0.5:
                verdict = "part %.2f" % best
            else:
                verdict = "-"
            where = "" if verdict == "-" else "%08x%s" % (tbase + s0, " x %d" % len(places) if len(places) > 1 else "")
        group = "sdk" if is_sdk(addr) else "game"
        key = verdict.split()[0]
        t = tally.setdefault((group, key), [0, 0])
        t[0] += 1
        t[1] += size
        rows.append("%08x\t%d\t%s\t%s\t%s\t%s" % (addr, size, name, group, verdict, where))
    if out:
        open(out, "w").write("\n".join(rows) + "\n")
    if mapout:
        names = names_of(sdir)
        lines, clear, split = [], 0, 0
        for a in sorted(votes):
            ranked = sorted(votes[a].items(), key=lambda kv: -kv[1])
            b, n_for = ranked[0]
            n_against = sum(n for _, n in ranked[1:])
            clear += n_against == 0
            split += n_against != 0
            lines.append("%08x\t%08x\t%d\t%d\t%s" % (a, b, n_for, n_against, names.get(a, "")))
        open(mapout, "w").write("\n".join(lines) + "\n")
        print("map: %d of the sibling's addresses placed in the target (%d with every vote for one place, %d disputed)"
              % (len(lines), clear, split))
    for group in ("game", "sdk"):
        nf = sum(v[0] for (g, _), v in tally.items() if g == group)
        nb = sum(v[1] for (g, _), v in tally.items() if g == group)
        print("%s: %d functions of 16 bytes or more, %d bytes" % ("the game's own code" if group == "game"
                                                                 else "the SDK's ranges", nf, nb))
        for verdict in ("same", "masked", "near", "part", "-"):
            f, b = tally.get((group, verdict), (0, 0))
            print("  %-6s %5d functions (%5.1f %%)  %8d bytes (%5.1f %%)" % (verdict, f, 100.0 * f / max(nf, 1), b,
                                                                           100.0 * b / max(nb, 1)))


if __name__ == "__main__":
    main()
