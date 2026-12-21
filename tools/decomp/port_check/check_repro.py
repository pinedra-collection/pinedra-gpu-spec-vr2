#!/usr/bin/env python3
"""check_repro.py - a call the port's check saved, run again in the decomp's simulator: who is right?

    check_repro.py DECOMP_DIR PREFIX [--steps N] [--shallow]

PREFIX is DIR/<function>.<n> of the files PORT_CHECK_SAVE made (pnd_check.c): .regs, .pre.ram, .orig.ram and .orig.out
(RAM and results after the port's interpreter ran the original's bytes), .c.ram and .c.out (after the port's C).
DECOMP_DIR is the decomp (its tools/sim/sh4sim.py and functions.txt are used).

The check compares the port's C with the port's interpreter, and the interpreter is the younger of the two: a
difference it reports is the C's only when the interpreter is right. The decomp's simulator (tools/sim/sh4sim.py, the
one the C was proven in, with the console's float bits) is the reference: this runs the same call there, from the same
RAM and registers, with the calls it makes run too (--deep; --shallow leaves them out, their results then 0), and
compares all three: the words of RAM each side leaves different from the simulator's (the stack below the entry's
pointer left out, as in the check), the value returned, XMTRX.

A function that calls the runtime's functions (hardware, files) cannot be judged this way: the simulator runs the
original of those, the port its own.
"""
import json
import os
import struct
import subprocess
import sys

RAM_SIZE = 0x1000000
ZONE = 0x80000


def main():
    args = sys.argv[1:]
    steps, deep = 20000000, True
    if "--steps" in args:
        i = args.index("--steps")
        steps = int(args[i + 1])
        del args[i:i + 2]
    if "--shallow" in args:
        args.remove("--shallow")
        deep = False
    if len(args) != 2:
        sys.exit(__doc__)
    decomp, prefix = args
    regs = dict(l.split() for l in open(prefix + ".regs") if l.strip())
    entry = int(regs["entry"], 16)
    size = name = None
    for line in open(os.path.join(decomp, "functions.txt")):
        p = line.split()
        if len(p) >= 4 and p[0] == "F" and int(p[1], 16) == entry:
            size, name = int(p[2]), p[3]
    if size is None:
        sys.exit("no function at %08x in %s/functions.txt" % (entry, decomp))
    case = {"dump": os.path.basename(prefix) + ".pre.ram", "base": "0c000000", "entry": "%08x" % entry,
            "end": "%08x" % (entry + size), "steps": steps,
            "regs": {k: v for k, v in regs.items() if k[0] in "rfx" and k not in ("fpscr", "fpul")}}
    if int(regs.get("gbr", "0"), 16):
        case["gbr"] = regs["gbr"]
    cpath = prefix + ".case.json"
    json.dump(case, open(cpath, "w"), indent=1)
    cmd = [sys.executable, os.path.join(decomp, "tools", "sim", "sh4sim.py"), "run", os.path.abspath(cpath)] + (["--deep"] if deep else [])
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=decomp)
    if not r.stdout.strip():
        sys.exit("the simulator gave nothing:\n" + r.stderr[-1500:])
    res = json.loads(r.stdout)
    pre = open(prefix + ".pre.ram", "rb").read()
    sim = bytearray(pre)
    for a, s, v in res["writes"]:
        o = (int(a, 16) & 0x1FFFFFFF) - 0x0C000000
        if 0 <= o and o + s <= RAM_SIZE:
            sim[o:o + s] = int(v, 16).to_bytes(s, "little")
    sp = int(regs["r15"], 16) & 0x00FFFFFF
    lo = max(0, sp - ZONE)
    sides = {}
    for side in ("orig", "c"):
        ram = open(prefix + "." + side + ".ram", "rb").read()
        out = open(prefix + "." + side + ".out", "rb").read()
        r0, fr0 = struct.unpack_from("<2I", out, 0)
        xf = struct.unpack_from("<16I", out, 8)
        words = [o for o in range(0, RAM_SIZE, 4) if ram[o:o + 4] != sim[o:o + 4] and not lo <= o < sp]
        sides[side] = (ram, r0, fr0, xf, words)
    print("%s at %08x, %d bytes: the simulator ran %d instructions%s, wrote %d words%s" % (
        name, entry, size, res["steps"], " (%s)" % res["error"] if res["error"] else "",
        len({int(a, 16) & ~3 for a, s, v in res["writes"]}), ", %d device accesses" % len(res["devices"]) if res["devices"] else ""))
    sr0, sfr0, sxf = int(res["out"]["r0"], 16), int(res["out"]["fr0"], 16), [int(x, 16) for x in res["xf"]]
    names = {"orig": "the port's interpreter (the original's bytes)", "c": "the port's C"}
    verdict = {}
    for side in ("orig", "c"):
        ram, r0, fr0, xf, words = sides[side]
        print("%s:" % names[side])
        print("  RAM: %d words differ from the simulator's%s" % (len(words), "" if not words else " (%08X to %08X)" % (
            0x0C000000 + words[0], 0x0C000000 + words[-1])))
        for o in words[:6]:
            print("    %08X: %s, the simulator %s" % (0x0C000000 + o, ram[o:o + 4][::-1].hex().upper(), bytes(sim[o:o + 4][::-1]).hex().upper()))
        print("  r0 %08X (the simulator %08X), fr0 %08X (%08X), XMTRX %s" % (
            r0, sr0, fr0, sfr0, "the same" if list(xf) == sxf else "differs in %d of 16" % sum(a != b for a, b in zip(xf, sxf))))
        verdict[side] = not words and list(xf) == sxf
    if verdict["orig"] and verdict["c"]:
        print("both leave the simulator's RAM and XMTRX: what differed was only the value returned")
    elif verdict["orig"]:
        print("VERDICT: the simulator agrees with the port's interpreter: the C differs from the original here")
    elif verdict["c"]:
        print("VERDICT: the simulator agrees with the C: the port's interpreter is wrong here, not the C")
    else:
        print("VERDICT: neither is the simulator's result (a call into the runtime, or both are off)")


if __name__ == "__main__":
    main()
