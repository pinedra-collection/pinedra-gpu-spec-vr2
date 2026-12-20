#!/usr/bin/env python3
"""A sibling decomp's names for another program's functions and variables (doc/DECOMP.md, section 7).

    carry_names.py SIBLING_DIR SIBLING.tsv MAP.tsv TARGET_REPO OUTDIR [--skip REGEX]

SIBLING.tsv and MAP.tsv are sibling_match.py's two files; SIBLING_DIR the finished decomp (functions.txt, globals.txt,
symbols.txt); TARGET_REPO the other program's decomp tree as dc-decomp-kickoff lays it out (its functions.txt is
read, nothing is written there). Written to OUTDIR:

    names.map        "<address>\\t<name>" for the target's functions: the kickoff's tools/common/rename.py takes it
    candidates.txt   "<address> <name>" where the named place is no entry of the target's functions.txt yet (a function
                     the analysis did not find): tools/common/boundaries.py takes it, checks each and adds it
    globals.txt      "<address> <name>" for the sibling's named variables placed in the target
    carried.tsv      every function name carried, whether the target has it already or not: the target's address,
                     the sibling's, the name, the evidence
    report.txt       what was left out and why

A name is carried when the evidence is one of these, and nothing contradicts it:

    found whole   the function's masked code is at one place in the target (same or masked in SIBLING.tsv), and it
                  is 32 bytes or more (a smaller one looks like too many others: the masked code of two setters of
                  two different variables is the same)
    called        code found whole loads its address where the sibling's loads the sibling's (MAP.tsv), every vote
                  for one place: this carries small functions and changed ones

Left out, each with its reason in report.txt:

    - a place two differently named sibling functions both claim (the sibling has the same code twice, in two
      libraries or under two names: which one the target has is for a reader to say);
    - a function the two kinds of evidence put at different places;
    - a name the sibling never gave (FUN_..., g_<address> and the like), and one with an address of the sibling in it;
    - a name out of order. Two builds of one source tree link their files in much the same order, so the names
      carried stand in the target in the sibling's order; one whose neighbours in the target (two on each side)
      all come from more than 16 KB away in the sibling is the same code from somewhere else (a twin in another
      library, a small function that looks like it);
    - a name --skip matches: the names of libraries the target cannot have (a NAOMI board has no disc, memory card or
      controller: --skip '^(ADX|adx|gd|bu[A-Z]|pd[A-Z])'). The sibling's copy of a routine in such a library can be
      the only one that still has the target's code (Crazy Taxi: the arcade's cache set-up is found as the ADX
      library's copy, the system library's own having grown since).
"""
import os
import re
import sys

PLACEHOLDER = re.compile(r"^(FUN|DAT|LAB|PTR|SUB|data|g|d|s|j|lbl|loc|off|unk)_?[0-9a-fA-F]{6,8}(_.*)?$")
ADDRESS = re.compile(r"(?<![0-9a-fA-F])[08aA][cCdD][0-9a-fA-F]{6}(?![0-9a-fA-F])")
ORDER = 0x4000


def main():
    args = sys.argv[1:]
    skip = None
    if "--skip" in args:
        i = args.index("--skip")
        skip = re.compile(args[i + 1])
        del args[i:i + 2]
    if len(args) != 5:
        sys.exit(__doc__)
    sdir, stsv, mtsv, trepo, out = args
    sfn = {}
    for line in open(os.path.join(sdir, "functions.txt")):
        p = line.split()
        if len(p) >= 4 and p[0] == "F":
            sfn[int(p[1], 16)] = (int(p[2]), p[3])
    tfn = {}
    for line in open(os.path.join(trepo, "functions.txt")):
        p = line.split()
        if len(p) >= 4 and p[0] == "F":
            tfn[int(p[1], 16)] = (int(p[2]), p[3])

    claims = {}                                   # target address -> {(sibling address, name, how)}
    where = {}                                    # sibling address -> {how: target address}
    report = []
    for line in open(stsv):
        a, size, name, group, verdict, place = line.rstrip("\n").split("\t")
        a, size = int(a, 16), int(size)
        if verdict in ("same", "masked") and " x " not in place and size >= 32:
            where.setdefault(a, {})["found whole"] = int(place, 16)
    variables = []
    for line in open(mtsv):
        a, b, n_for, n_against, name = line.rstrip("\n").split("\t")
        a, b = int(a, 16), int(b, 16)
        if int(n_against):
            report.append("%08x %s: the callers disagree (%s for %08x, %s against)" % (a, name, n_for, b, n_against))
            continue
        if a in sfn:
            where.setdefault(a, {})["called"] = b
        elif name and not PLACEHOLDER.match(name) and not ADDRESS.search(name):
            variables.append((b, name))
    for a, hows in sorted(where.items()):
        name = sfn[a][1]
        places = set(hows.values())
        if len(places) > 1:
            report.append("%08x %s: found whole at %08x but called at %08x" % (a, name, hows["found whole"],
                                                                              hows["called"]))
            continue
        if PLACEHOLDER.match(name):
            continue
        if ADDRESS.search(name):
            report.append("%08x %s: the name has an address of the sibling in it" % (a, name))
            continue
        if skip and skip.search(name):
            report.append("%08x %s: skipped (--skip), would be at %08x" % (a, name, places.pop()))
            continue
        claims.setdefault(places.pop(), set()).add((a, name, "+".join(sorted(hows))))

    carried, used = [], {}
    for b, cl in sorted(claims.items()):
        if len({n for _, n, _ in cl}) > 1:
            report.append("%08x: claimed by %s" % (b, ", ".join("%s (%08x, %s)" % (n, a, how)
                                                                 for a, n, how in sorted(cl))))
            continue
        a, name, how = sorted(cl)[0]
        if name in used:
            report.append("%08x: %s is already given to %08x" % (b, name, used[name]))
            continue
        used[name] = b
        carried.append((b, a, name))
    names, cands, kept = [], [], []
    for i, (b, a, name) in enumerate(carried):                       # in the target's order
        near = [carried[j][1] for j in (i - 2, i - 1, i + 1, i + 2) if 0 <= j < len(carried)]
        if near and min(abs(a - x) for x in near) > ORDER:
            report.append("%08x %s: out of order at %08x (its neighbours there come from elsewhere in the sibling)"
                          % (a, name, b))
            continue
        kept.append("%08x\t%08x\t%s\t%s" % (b, a, name, "+".join(sorted(where[a]))))
        if b in tfn:
            if tfn[b][1] != name:
                names.append("%08x\t%s" % (b, name))
        else:
            cands.append("%08x %s" % (b, name))
    seen, glob = {}, []
    for b, name in sorted(variables):
        if name in seen and seen[name] != b:
            report.append("variable %s: at %08x and at %08x" % (name, seen[name], b))
            continue
        if name not in seen:
            seen[name] = b
            glob.append("%08x %s" % (b, name))
    os.makedirs(out, exist_ok=True)
    for fn, rows in (("names.map", names), ("candidates.txt", cands), ("globals.txt", glob), ("report.txt", report),
                     ("carried.tsv", kept)):
        open(os.path.join(out, fn), "w").write("\n".join(rows) + ("\n" if rows else ""))
    print("%d function names carried: %d new for functions the target lists, %d for places it does not list yet; "
          "%d variables; %d left out" % (len(kept), len(names), len(cands), len(glob), len(report)))


if __name__ == "__main__":
    main()
