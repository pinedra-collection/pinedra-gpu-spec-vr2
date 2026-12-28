#!/usr/bin/env python3
"""carry_audit.py - carried C looked at for what the pipeline's proof does not see (doc/DECOMP.md sections 5.7, 5.10).

    carry_audit.py SOURCE_REPO DEST_REPO [--fix] [FILE.c ...]

The pipeline's port_equiv.py carries proven C from one decomp (SOURCE) into another that shares code with it (DEST),
writes the addresses a function loads from its literal pool as DEST's, and keeps what its proof passes. The proof runs
the function's test cases, and those came along from SOURCE: what they never reach is not proven. Two things can then
be wrong in C that is "Equivalent", and this looks for both in every function of DEST's C that SOURCE has under the
same name:

1. An address that stayed SOURCE's. An address the code makes relative to itself (mova: a table or constants behind
   the function's own code) is in no pool, so the C keeps the number it has in SOURCE. Reported: every number in the C
   that is an address inside SOURCE's copy of the function (from its entry to the next function's entry), in any of the
   mirrors (0x0C, 0x8C, 0xAC). The place in DEST's copy: the mova that makes the nearest address below it in SOURCE's
   code has its twin at the same count in DEST's code, and the place is as far behind that twin's address (the
   distance from the entry will not do: what lies between can differ in length); where the code has no mova, as
   far from the entry. The word at the two places is compared, and --fix writes DEST's address where it is the same.

2. An address the code adds up. Generated C writes "pool word + distance" as one number (a table's base and a field's
   offset). The carrier translates pool words only, so the sum stays SOURCE's. Reported: every address-like number the C
   has exactly as SOURCE's C of the function has it (and that is not the same place in both programs by the pools). The
   place in DEST: the pool word below it that DEST's copy loads at the same instruction, plus the distance; where the
   distance is itself a constant the code loads (mov.w) and DEST's copy loads another, DEST's. --fix writes it when one
   reading is left (the number is a pool word itself, the distance is a loaded constant, or it is under 0x80: what a
   displacement or an add of an immediate reaches), and
   the same address where the function's test cases name it (tests/<file>/<function>.json).

3. A constant that is SOURCE's. Two copies whose code is the same with the pool left out can load other constants from
   it (a tuning value changed between the builds). Reported: every pc-relative load whose value is no address and
   differs between the two copies (the distance to a callee, loaded for bsrf or braf, is left out: it is the layout's).
   The C says SOURCE's number; that it passed means no case tells the two apart. --fix
   writes DEST's where the function's C has SOURCE's number as a hex literal exactly once; a case that tells them apart
   is still to be added by hand.

A function's numbers are its own and those of the file's #define lines it names. Where the two copies are not the same
code (the carrier also takes a copy that is 0.9 alike), loads are paired by the instructions the copies have in common,
and the summary lists those functions: with one compiler behind both programs, code that differs is source that
differs, and the cases that passed were written for the other version.

Files: the ones named, or every .c under DEST's src/ and sdk/. Both repos are decomps laid out by the pipeline (BASE,
1ST_READ.BIN, functions.txt). Exits 1 when something is left to look at.
"""
import os
import re
import struct
import sys
from difflib import SequenceMatcher

LIT = re.compile(r"\b0[xX]([0-9A-Fa-f]{7,8})\b")
DEFINE = re.compile(r"^[ \t]*#[ \t]*define[ \t]+(\w+)[^\n]*$", re.M)


def repo(path):
    base = int(open(os.path.join(path, "BASE")).read().strip(), 16)
    exe = open(os.path.join(path, "1ST_READ.BIN"), "rb").read()
    funcs = []
    for line in open(os.path.join(path, "functions.txt")):
        p = line.split()
        if len(p) >= 4 and p[0] == "F":
            funcs.append((int(p[1], 16), int(p[2]), p[3]))
    funcs.sort()
    span = {}
    for i, (a, sz, n) in enumerate(funcs):
        end = funcs[i + 1][0] if i + 1 < len(funcs) else base + len(exe)
        span.setdefault(n, (a, sz, end))
    return {"base": base, "exe": exe, "span": span, "name": os.path.basename(os.path.abspath(path))}


def words(r, a, sz):
    off = a - r["base"]
    return struct.unpack_from("<%dH" % (sz // 2), r["exe"], off)


def movas(r, a, sz):
    """the addresses a function's mova instructions make, in the order of the code"""
    return [((a + 2 * i + 4) & ~3) + 4 * (w & 0xFF) for i, w in enumerate(words(r, a, sz)) if w >> 8 == 0xC7]


def loads(r, a, sz):
    """{instruction index: (value, bytes)} of a function's pc-relative loads"""
    out = {}
    for i, w in enumerate(words(r, a, sz)):
        if w >> 12 == 0xD:
            t = ((a + 2 * i + 4) & ~3) + 4 * (w & 0xFF) - r["base"]
            if t + 4 <= len(r["exe"]):
                out[i] = (struct.unpack_from("<I", r["exe"], t)[0], 4)
        elif w >> 12 == 0x9:
            t = a + 2 * i + 4 + 2 * (w & 0xFF) - r["base"]
            if t + 2 <= len(r["exe"]):
                out[i] = (struct.unpack_from("<H", r["exe"], t)[0], 2)
    return out


def masked(ws, a=0):
    """a function's words with what depends on where it sits left out: the displacements of loads, mova and branches, and
    the pool words its loads read (a: the function's address, for where a long load reads)"""
    out, pool = [], set()
    for i, w in enumerate(ws):
        hi = w >> 12
        if hi == 0xD:
            t = (((a + 2 * i + 4) & ~3) - a) // 2 + 2 * (w & 0xFF)
            pool.update((t, t + 1))
            w &= 0xFF00
        elif hi == 0x9:
            pool.add(i + 2 + (w & 0xFF))
            w &= 0xFF00
        elif w >> 8 in (0x89, 0x8B, 0x8D, 0x8F):
            w &= 0xFF00
        elif w >> 8 == 0xC7:
            w = 0xC700
        elif hi in (0xA, 0xB):
            w = hi << 12
        out.append(w)
    for t in pool:
        if t < len(out):
            out[t] = None
    return out


def twins(S, D, sa, ssz, da, dsz):
    """{instruction index in SOURCE's copy: index in DEST's}: one to one when the two are the same code, else the
    instructions the two have in common"""
    ms, md = masked(words(S, sa, ssz), sa), masked(words(D, da, dsz), da)
    if ms == md:
        return {i: i for i in range(len(ms))}
    out = {}
    for i, j, size in SequenceMatcher(None, ms, md, autojunk=False).get_matching_blocks():
        for k in range(size):
            out[i + k] = j + k
    return out


def relative(ws, i):
    """is what the load at instruction i reads the distance to a callee (bsrf Rn, braf Rn follow)? The layout's, no constant."""
    n = (ws[i] >> 8) & 0xF
    for w in ws[i + 1:i + 33]:
        if w in (0x0003 | n << 8, 0x0023 | n << 8):
            return True
        if (w >> 12 in (0xD, 0x9, 0xE) or w & 0xF00F == 0x6003) and (w >> 8) & 0xF == n:      # loaded again, or mov Rm,Rn
            return False
    return False


def is_addr(r, v):
    return (v >> 24) in (0x0C, 0x8C, 0xAC) or r["base"] <= v < r["base"] + len(r["exe"])


def strip_comments(t):
    return re.sub(r"/\*.*?\*/", lambda m: " " * len(m.group(0)), t, flags=re.S)


def definitions(text):
    """[(name, start, end)] of the top-level function definitions of a C file, by brace depth, comments left out."""
    t = strip_comments(text)
    out, depth, seg, head = [], 0, 0, ""
    for i, c in enumerate(t):
        if c == "{":
            if depth == 0:
                head = t[seg:i]
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                m = re.search(r"(\w+)\s*\([^;{]*\)\s*$", head)
                if m and not re.match(r"\s*(typedef|struct|union|enum)\b", head):
                    out.append((m.group(1), seg, i + 1))
                seg = i + 1
        elif c == ";" and depth == 0:
            seg = i + 1
    return out


def c_files(root):
    out = []
    for top in ("src", "sdk"):
        for d, _, names in os.walk(os.path.join(root, top)):
            out += [os.path.join(d, n) for n in sorted(names) if n.endswith(".c")]
    return out


def literals(bare, start, end):
    """the numbers of a definition: its own, and those of the file's macros it names (a table's address is often a #define)"""
    out = list(LIT.finditer(bare, start, end))
    body = bare[start:end]
    for d in DEFINE.finditer(bare):
        if re.search(r"\b%s\b" % re.escape(d.group(1)), body):
            out += list(LIT.finditer(bare, d.start(), d.end()))
    return out


def source_literals(sdir):
    """{function: the address-like numbers its C in SOURCE has}"""
    out = {}
    for path in c_files(sdir):
        bare = strip_comments(open(path, errors="replace").read())
        for name, start, end in definitions(bare):
            out.setdefault(name, {int(m.group(1), 16) for m in literals(bare, start, end)})
    return out


def norm(v):
    return (v & 0x00FFFFFF) | 0x0C000000


def summed(S, D, sa, ssz, da, dsz, a):
    """where SOURCE's address a (0x0C form), made of a pool word and a distance, is in DEST: [(rank, address, how)], best first"""
    tw = twins(S, D, sa, ssz, da, dsz)
    sl, dl_ = loads(S, sa, ssz), loads(D, da, dsz)
    dl = {i: dl_[tw[i]] for i in sl if i in tw and tw[i] in dl_ and dl_[tw[i]][1] == sl[i][1]}       # by SOURCE's index
    out = {}
    sw, dw = words(S, sa, ssz), words(D, da, dsz)
    for i, w in enumerate(sw):                    # a mova's own address, wherever it lies
        if w >> 8 == 0xC7 and ((sa + 2 * i + 4) & ~3) + 4 * (w & 0xFF) == a and i in tw and dw[tw[i]] >> 8 == 0xC7:
            j = tw[i]
            out.setdefault(((da + 2 * j + 4) & ~3) + 4 * (dw[j] & 0xFF), (0, "what the mova at instruction %d makes here" % j))
    for j, (sv, n) in sorted(sl.items()):
        if n != 4 or j not in dl or (sv >> 24) not in (0x0C, 0x8C, 0xAC) or (dl[j][0] >> 24) not in (0x0C, 0x8C, 0xAC):
            continue
        dist, dv = a - norm(sv), norm(dl[j][0])
        if not 0 <= dist < 0x8000:
            continue
        if dist == 0:
            out.setdefault(dv, (0, "what load %d reads here" % tw[j]))
            continue
        consts = [i for i, (c, m) in sl.items() if c == dist and i in dl and not (m == 4 and (c >> 24) in (0x0C, 0x8C, 0xAC))]
        if consts:
            for i in consts:
                out.setdefault(dv + dl[i][0], (1, "what load %d reads here (%08X) and the constant of load %d (0x%X here, 0x%X in the source)" % (
                    tw[j], dv, tw[i], dl[i][0], dist)))
        else:
            # a distance the code can add without loading it: a displacement (up to 60) or add #imm (up to 127)
            out.setdefault(dv + dist, (2 if dist < 0x80 else 3, "0x%X behind what load %d reads here (%08X)" % (dist, tw[j], dv)))
    best = sorted((rank, addr, how) for addr, (rank, how) in out.items())
    return [b for b in best if b[0] == best[0][0]] if best else []


def word_at(r, a):
    o = a - r["base"]
    return r["exe"][o:o + 4] if 0 <= o and o + 4 <= len(r["exe"]) else b""


def main():
    args = sys.argv[1:]
    fix = "--fix" in args
    args = [a for a in args if a != "--fix"]
    if len(args) < 2:
        sys.exit(__doc__)
    S, D = repo(args[0]), repo(args[1])
    ddir = args[1]
    files = args[2:] or c_files(ddir)
    slits = source_literals(args[0])
    nfun = nstray = nfixed = nconst = nsum = nsumfixed = nconstfixed = 0
    other = []
    for path in sorted(files):
        text = open(path, errors="replace").read()
        bare = strip_comments(text)                       # the same length: a comment may quote an address
        rel = os.path.relpath(path, ddir)
        edits, moved = [], {}
        for name, start, end in definitions(text):
            if name not in S["span"] or name not in D["span"]:
                continue
            nfun += 1
            sa, ssz, se = S["span"][name]
            da, dsz, de = D["span"][name]
            if masked(words(S, sa, ssz), sa) != masked(words(D, da, dsz), da):
                other.append(name)
            # 1. addresses inside the source's copy
            sm, dm = movas(S, sa, ssz), movas(D, da, dsz)
            for m in literals(bare, start, end):
                v = int(m.group(1), 16)
                if (v >> 24) not in (0x0C, 0x8C, 0xAC):
                    continue
                a = (v & 0x00FFFFFF) | 0x0C000000
                if not sa <= a < se or da <= a < de:        # not in the source's copy, or in this program's own already
                    continue
                d, how = da + (a - sa), "as far from the entry"
                if len(sm) == len(dm):
                    below = [k for k, t in enumerate(sm) if t <= a]
                    if below:
                        k = max(below, key=lambda k: sm[k])
                        d, how = dm[k] + (a - sm[k]), "%d bytes behind what mova %d of %d makes" % (a - sm[k], k + 1, len(sm))
                sw, dw = word_at(S, a), word_at(D, d)
                same = bool(sw) and sw == dw
                new = (v & 0xFF000000) | (d & 0x00FFFFFF)
                nstray += 1
                print("%s: %s: address 0x%08X is in %s's copy (%08X, %d bytes in); in %s's copy (%08X) the place is 0x%08X (%s): "
                      "the word there %s, in the source %s%s" % (
                          rel, name, v, S["name"], sa, a - sa, D["name"], da, new, how, dw[::-1].hex().upper() or "?",
                          sw[::-1].hex().upper() or "?", "" if same else ": NOT THE SAME"))
                if fix and same:
                    edits.append((m.start(), m.end(), "0x%08X" % new))
                    moved.setdefault(name, {})[a] = norm(new)
                    nfixed += 1
            # 2. addresses the C has as the source's C has them: pool word + distance
            same_place = set()
            if ssz == dsz:
                sl, dl = loads(S, sa, ssz), loads(D, da, dsz)
                same_place = {norm(sv) for j, (sv, n) in sl.items() if n == 4 and j in dl and norm(dl[j][0]) == norm(sv)}
            for m in literals(bare, start, end):
                v = int(m.group(1), 16)
                if (v >> 24) not in (0x0C, 0x8C, 0xAC) or v not in slits.get(name, ()):
                    continue
                a = norm(v)
                if sa <= a < se or a in same_place:
                    continue
                nsum += 1
                got = summed(S, D, sa, ssz, da, dsz, a)
                if len(got) == 1 and got[0][0] <= 2:
                    new = (v & 0xFF000000) | (got[0][1] & 0x00FFFFFF)
                    print("%s: %s: address 0x%08X is as %s's C has it; here 0x%08X: %s" % (rel, name, v, S["name"], new, got[0][2]))
                    if fix:
                        edits.append((m.start(), m.end(), "0x%08X" % new))
                        moved.setdefault(name, {})[a] = norm(new)
                        nsumfixed += 1
                else:
                    print("%s: %s: address 0x%08X is as %s's C has it; %s" % (rel, name, v, S["name"], "NOT PLACED: " + (
                        "; or ".join("0x%08X, %s" % (g[1], g[2]) for g in got[:3]) if got else "no pool word of the function is below it")))
            # 3. constants the two copies load
            sw_, dw_ = words(S, sa, ssz), words(D, da, dsz)
            if ssz == dsz:
                for i in sorted(sl):
                    if i not in dl or sw_[i] >> 8 != dw_[i] >> 8 or relative(sw_, i):
                        continue
                    (sv, n), (dv, _) = sl[i], dl[i]
                    if sv != dv and not (n == 4 and is_addr(S, sv) and is_addr(D, dv)):
                        hits = [h for h in re.finditer(r"\b0[xX]0*%X\b" % sv, bare[start:end], flags=re.I)]
                        here = re.search(r"\b0[xX]0*%X\b" % dv, bare[start:end], flags=re.I)
                        summed_ = any((a_ - sv) in {norm(x[0]) for x in sl.values() if x[1] == 4} for a_ in [norm(l) for l in slits.get(name, ())])
                        if not hits and (here or summed_):          # the C has this program's number, or the sum (class 2)
                            continue
                        nconst += 1
                        print("%s: %s: constant: the load at instruction %d reads %0*X here and %0*X in %s: the C %s" % (
                            rel, name, i, 2 * n, dv, 2 * n, sv, S["name"],
                            "has the source's once" if len(hits) == 1 else "has the source's %d times: by hand" % len(hits) if hits
                            else "has neither as a hex number: to be looked at"))
                        if fix and len(hits) == 1:
                            h = hits[0]
                            edits.append((start + h.start(), start + h.end(), "0x%X" % dv))
                            nconstfixed += 1
        if edits:
            place = {}
            for s, e, new in edits:
                place.setdefault((s, e), set()).add(new)
            for (s, e), news in sorted(place.items()):
                if len(news) > 1:
                    print("%s: a macro's number is placed two ways by the functions that use it (%s): left alone" % (rel, ", ".join(sorted(news))))
            for (s, e), news in sorted(place.items(), reverse=True):
                if len(news) == 1:
                    text = text[:s] + next(iter(news)) + text[e:]
            open(path, "w").write(text)
            for name, pairs in moved.items():             # the function's cases: the same addresses, as whole strings
                case = os.path.join(ddir, "tests", os.path.basename(path)[:-2], name + ".json")
                if os.path.exists(case):
                    t = open(case).read()
                    for old_, new_ in pairs.items():
                        for hi in (0x0C, 0x8C, 0xAC):
                            o, n_ = "%02X%06X" % (hi, old_ & 0xFFFFFF), "%02X%06X" % (hi, new_ & 0xFFFFFF)
                            t = re.sub(r'"%s"' % o, '"%s"' % n_, t, flags=re.I)
                    open(case, "w").write(t)
    print("%d functions both programs name, in %d files: %d addresses inside the other program's copy%s; %d addresses as the "
          "source's C has them%s; %d constants that differ%s" % (
              nfun, len(files), nstray, " (%d rewritten)" % nfixed if fix else "", nsum, " (%d rewritten)" % nsumfixed if fix else "",
              nconst, " (%d rewritten)" % nconstfixed if fix else ""))
    if other:
        print("%d of them are not the same code in the two programs (pool and displacements left out): their C is the source's "
              "version of a function that changed, proven only as far as its cases go:\n  %s" % (len(other), " ".join(sorted(other))))
    sys.exit(1 if nstray > nfixed or nsum > nsumfixed or nconst > nconstfixed else 0)


if __name__ == "__main__":
    main()
