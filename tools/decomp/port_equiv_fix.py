#!/usr/bin/env python3
"""port_equiv_fix.py - the pipeline's carrier of proven C between sibling decomps (tools/4-boosts/port_equiv.py), repaired
and made to give more. Run in the root of the decomp that receives the C; it patches that tree's copies of
tools/1-2-baseline/sdk_masked.py and tools/4-boosts/port_equiv.py (doc/DECOMP.md section 7.9 has what each did for the
arcade Crazy Taxi).

1. Where a pc-relative load reads. `mov.l @(disp,PC),Rn` reads at ((the instruction's address + 4) & ~3) + 4 disp. The
   pipeline's mask() and pool_longs() take the function's start for an address that is a multiple of 4. The SDK's
   compiler aligns sections, not functions: in the Dreamcast Crazy Taxi 1,025 of 3,416 functions start at 2 mod 4, and
   for those the tools read every pool word two bytes off (5,696 of 23,486 loads): half of the word and half of its
   neighbour. Such a function seldom matched its sibling's copy (half of each address stayed in the comparison), and
   when it did, its pool gave no addresses or wrong ones. mask() now takes the start's parity (the default is the old
   behaviour: its other callers compare two copies masked alike), pool_longs() takes it from the offset.

2. The address map by votes. Every source address two matched functions placed differently was thrown away, and with
   it every function that loads it: one wrong pair took a whole family along (262 functions here). Now each function
   that matched exactly votes with its pool; an address goes where more than half of its votes say; only the functions
   that voted against the map are dropped.

   Functions that matched closely (the carrier takes a copy that is 0.9 alike: "another compiler schedule") are not
   carried any more: the two programs here come from one compiler, so code that differs is source that differs, and
   the source's C passing the source's cases on it says little (more than 50 such functions "passed" here; one was
   48 bytes against 40). PORT_EQUIV_CLOSE=1 carries them as before, their loads paired by the
   instructions the two copies have in common; they must agree with the map and place only what no exact match does.

3. Look-alikes placed by their callers. A function whose masked code is at several places in the destination (about
   300 here: getters, setters, stubs), or a small game function (the pipeline does not trust identical code under 32 bytes),
   is taken when the map names the place: some function that matched loads the source's address where its copy loads
   that candidate's. Repeated until nothing more is placed.

4. Constants. Two copies whose masked code is the same can load other constants from their pools (a tuning value
   changed between the builds; the mask hides the pool). A pair whose pool differs in a word that is not an address
   (nor the distance to a callee, loaded for bsrf or braf) is not carried: its C says the source's number.

5. A compile error costs one function, not the file. The carried file was dropped whole when the compiler stopped in
   it; now the definition the error's line lies in is left out and the rest tried again. What still fails is kept in
   state/port-failed/ (the C and the checker's output) to be read, and the checker's last output for every file in
   state/port-log/.

6. Cases on a RAM dump stay behind. A test case can start from a dump of the running game's RAM (the source program's:
   build/ram/live.bin); the destination has no such file, the checker fell over at the first such case and every
   function of the file after it came back with "no result" (84 here). Those cases are not carried (a function with no
   other case is not carried), and when the checker does fall over, each function of the file is checked on its own.

7. The audit before the proof. carry_audit.py (beside this file; its header has the three things it looks for) is run
   with --fix on each carried file before the checker sees it: the addresses the code makes relative to itself or adds
   up are written as the destination's in the C and in the cases, so the proof runs on the right addresses. A function
   with an address the audit cannot place is not carried.

8. A second run leaves the first one's functions alone. When a file already held carried functions, the carrier wrote
   them again from the source's C with the address map of the run at hand, and that map is made only of the functions
   the run still has to carry: addresses the first run had translated went back to the source's, in functions already
   counted as proven (after a first run that left none, a second brought four back). Now what an earlier run put into
   a file is kept as it stands there.

9. Preprocessor lines of what is left out. The carrier takes a definition's text from the end of the one before it, so
   a #define that stands before a function belongs to that function, and went with it when it did not pass: the file
   then no longer compiled although its other functions had passed in it. Such lines are kept.
"""
import pathlib
import sys

MARK = "Pinedra (local, port_equiv_fix.py)"
AUDIT = str(pathlib.Path(__file__).resolve().parent / "carry_audit.py")


def patch(path, pairs):
    p = pathlib.Path(path)
    s = p.read_text()
    if MARK in s:
        sys.exit("port_equiv_fix.py: %s has it already" % path)
    for old, new in pairs:
        if s.count(old) != 1:
            sys.exit("port_equiv_fix.py: %s: not found once:\n%s" % (path, old))
        s = s.replace(old, new)
    p.write_text(s)


patch("tools/1-2-baseline/sdk_masked.py", [
    ("def mask(ws):\n",
     "def mask(ws, odd=0):          # " + MARK + ": odd = the start's address & 2\n"),
    ("            t = ((2 * i + 4) & ~3) // 2 + 2 * (w & 0xFF)\n",
     "            t = (((2 * i + 4 + odd) & ~3) - odd) // 2 + 2 * (w & 0xFF)\n"),
    ("            t = ((2 * i + 4) & ~3) + 4 * (w & 0xFF)\n",
     "            t = (((off + 2 * i + 4) & ~3) - off) + 4 * (w & 0xFF)\n"),
])

HELPERS = '''
# --- ''' + MARK + ''' ---
PND_AUDIT = ''' + repr(AUDIT) + '''


def pnd_pool(r, a, sz):
    """{instruction index: (value, is a long)} of what a function's pc-relative loads read"""
    out = {}
    off = a - r['base']
    for i, w in enumerate(M.words(r['exe'], off, sz // 2)):
        if w >> 12 == 0xD:
            t = (((off + 2 * i + 4) & ~3)) + 4 * (w & 0xFF)
            if t + 4 <= len(r['exe']):
                out[i] = (struct.unpack_from('<I', r['exe'], t)[0], True)
        elif w >> 12 == 0x9:
            t = off + 2 * i + 4 + 2 * (w & 0xFF)
            if t + 2 <= len(r['exe']):
                out[i] = (struct.unpack_from('<H', r['exe'], t)[0], False)
    return out


def pnd_is_addr(r, v):
    return 0x0C000000 <= v < 0x0D000000 or 0x8C000000 <= v < 0x8D000000 or r['base'] <= v < r['base'] + len(r['exe'])


def pnd_constants(src, dst, a, sa, b, sb):
    """the first pool word that is a constant and differs between the two copies, or None"""
    pa, pb = pnd_pool(src, a, sa), pnd_pool(dst, b, sb)
    ws = M.words(src['exe'], a - src['base'], sa // 2)
    for i, (sv, long_) in sorted(pa.items()):
        if i not in pb:
            continue
        reg = (ws[i] >> 8) & 0xF          # the distance to a callee (bsrf Rn, braf Rn follow) is the layout's, no constant
        use = next((w for w in ws[i + 1:i + 9] if w in (0x0003 | reg << 8, 0x0023 | reg << 8)
                    or w >> 12 in (0xD, 0x9, 0xE) and (w >> 8) & 0xF == reg), None)
        if use is not None and use & 0xF0DF == 0x0003:
            continue
        dv = pb[i][0]
        if sv != dv and not (long_ and pnd_is_addr(src, sv) and pnd_is_addr(dst, dv)):
            return 'the pool\\'s constants differ (instruction %d: %X here, %X in the source): the C needs this program\\'s' % (i, dv, sv)
    return None


def pnd_pool_pairs(src, dst, n, a, b, how):
    """the (source address, destination address) pairs the pools of a matched pair give: load for load when the code matched
    exactly, by the instructions the two copies have in common when it matched closely"""
    sa, sb = src['funcs'][n][1], dst['byaddr'][b][0]
    pa = M.pool_longs(src['exe'], a - src['base'], sa)
    pb = M.pool_longs(dst['exe'], b - dst['base'], sb)
    if how == 'exact':
        idx = [(i, i) for i in pa]
    else:
        ma, mb = M.mask(code(src, a, sa), a & 2), M.mask(code(dst, b, sb), b & 2)
        idx = [(i + k, j + k) for i, j, size in SequenceMatcher(None, ma, mb, autojunk=False).get_matching_blocks() for k in range(size)]
    for i, j in idx:
        if i in pa and j in pb and pnd_is_addr(src, pa[i]):
            yield pa[i], pb[j]


def pnd_votes(src, dst, pairs, exact):
    """source address -> {destination address: the functions that say so}, from the pools of the pairs that matched exactly
    (or of the others)"""
    votes = {}
    for n, (a, b, how) in pairs.items():
        if (how == 'exact') == exact:
            for sv, dv in pnd_pool_pairs(src, dst, n, a, b, how):
                votes.setdefault(sv, {}).setdefault(dv, set()).add(n)
    return votes


def pnd_map(votes):
    amap, conflict = {}, set()
    for sv, ds in votes.items():
        best = max(ds, key=lambda d: len(ds[d]))
        if 2 * len(ds[best]) > sum(len(v) for v in ds.values()):
            amap[sv] = best
        else:
            conflict.add(sv)
    return amap, conflict


def pnd_directives(defs, used):
    """the preprocessor lines that stand before the definitions that are left out: a #define a carried function needs can
    stand before one that is not carried, and the carrier keeps a definition's text from the end of the one before it"""
    out = []
    for n, t in defs:
        if n in used or t.lstrip().startswith('static'):
            continue
        lines = strip_comments(t[:t.index('{')] if '{' in t else t).split('\\n')
        k = 0
        while k < len(lines):
            if lines[k].lstrip().startswith('#'):
                out.append(lines[k])
                while lines[k].rstrip().endswith('\\\\') and k + 1 < len(lines):
                    k += 1
                    out.append(lines[k])
            k += 1
    return '\\n'.join(out) + '\\n' if out else ''


def pnd_culprit(path, line, cands):
    """the definition (of cands: [(name, text as written)]) that line of the file lies in, or None"""
    text = open(path, errors='replace').read()
    pos = sum(len(l) + 1 for l in text.split('\\n')[:line - 1])
    for n, t in cands:
        k = text.find(t)
        if 0 <= k <= pos < k + len(t):
            return n
    return None
# --- end ---

'''

patch("tools/4-boosts/port_equiv.py", [
    ("def strip_comments(t):\n", HELPERS.lstrip("\n") + "\ndef strip_comments(t):\n"),
    ("            didx.setdefault(M.mask(code(dst, a, sz)), []).append(a)\n",
     "            didx.setdefault(M.mask(code(dst, a, sz), a & 2), []).append(a)\n"),
    ("    pairs, report = {}, []          # source function name -> (src addr, dst addr, how)\n",
     "    pairs, report = {}, []          # source function name -> (src addr, dst addr, how)\n"
     "    pnd_amb, pnd_small = {}, {}     # " + MARK + ": look-alikes and small functions, for their callers to place\n"),
    ("            m = M.mask(code(src, a, sz))\n",
     "            m = M.mask(code(src, a, sz), a & 2)\n"),
    ("                    dm = M.mask(code(dst, da, dsz))\n",
     "                    dm = M.mask(code(dst, da, dsz), da & 2)\n"),
    ("            elif len(cands) > 1:\n"
     "                report.append((n, 'ambiguous: %d identical candidates' % len(cands)))\n"
     "            elif not (src_lib(a) and dst_lib(cands[0]) or sz >= 32):\n"
     "                report.append((n, 'a small game function: identical code is not a claim they are the same'))\n",
     "            elif len(cands) > 1:\n"
     "                pnd_amb[n] = (a, list(cands))\n"
     "            elif not (src_lib(a) and dst_lib(cands[0]) or sz >= 32):\n"
     "                pnd_small[n] = (a, cands[0])\n"),
    # the map: by votes, the look-alikes placed by it, the constants compared
    ("    amap, conflict = {}, set()\n"
     "    for n, (a, b, how) in pairs.items():\n"
     "        sa, sb = src['funcs'][n][1], dst['byaddr'][b][0]\n"
     "        pa = M.pool_longs(src['exe'], a - src['base'], sa)\n"
     "        pb = M.pool_longs(dst['exe'], b - dst['base'], sb)\n"
     "        for i, sv in pa.items():\n"
     "            dv = pb.get(i)\n"
     "            if dv is None:\n"
     "                continue\n"
     "            ram = 0x0C000000 <= sv < 0x0D000000 or 0x8C000000 <= sv < 0x8D000000\n"
     "            code_ = src['base'] <= sv < src['base'] + len(src['exe'])\n"
     "            if not (ram or code_):\n"
     "                continue\n"
     "            if amap.setdefault(sv, dv) != dv:\n"
     "                conflict.add(sv)\n"
     "    for sv in conflict:\n"
     "        amap.pop(sv, None)\n"
     "    drop = {n for n, (a, b, how) in pairs.items()\n"
     "            if any(sv in conflict for sv in M.pool_longs(src['exe'], a - src['base'], src['funcs'][n][1]).values())}\n"
     "    for n in drop:\n"
     "        pairs.pop(n)\n"
     "        report.append((n, 'pool words map two ways'))\n",
     "    # " + MARK + ": constants, votes, look-alikes by their callers (the header of port_equiv_fix.py)\n"
     "    if not os.environ.get('PORT_EQUIV_CLOSE'):\n"
     "        for n, (a, b, how) in list(pairs.items()):\n"
     "            if how != 'exact':\n"
     "                pairs.pop(n)\n"
     "                report.append((n, '%s at %08x: not the same code, so not the same source: a draft, not carried (PORT_EQUIV_CLOSE=1 carries it)' % (how, b)))\n"
     "    for n, (a, b, how) in list(pairs.items()):\n"
     "        why = pnd_constants(src, dst, a, src['funcs'][n][1], b, dst['byaddr'][b][0]) if how == 'exact' else None\n"
     "        if why:\n"
     "            pairs.pop(n)\n"
     "            report.append((n, why))\n"
     "    taken = {b for a, b, how in pairs.values()}\n"
     "    while True:\n"
     "        amap, conflict = pnd_map(pnd_votes(src, dst, pairs, True))\n"
     "        more = 0\n"
     "        for pend in (pnd_amb, pnd_small):\n"
     "            for n, (a, cands) in list(pend.items()):\n"
     "                cands = cands if isinstance(cands, list) else [cands]\n"
     "                b = amap.get(a)\n"
     "                if b in cands and b not in taken:\n"
     "                    pend.pop(n)\n"
     "                    why = pnd_constants(src, dst, a, src['funcs'][n][1], b, dst['byaddr'][b][0])\n"
     "                    if why:\n"
     "                        report.append((n, why))\n"
     "                        continue\n"
     "                    pairs[n] = (a, b, 'exact')\n"
     "                    taken.add(b)\n"
     "                    more += 1\n"
     "        if not more:\n"
     "            break\n"
     "    for n, (a, cands) in pnd_amb.items():\n"
     "        report.append((n, 'ambiguous: %d identical candidates, and no caller that matched names one' % len(cands)))\n"
     "    for n in pnd_small:\n"
     "        report.append((n, 'a small game function: identical code is not a claim they are the same (no caller that matched names it)'))\n"
     "    amap2, conflict2 = pnd_map({sv: ds for sv, ds in pnd_votes(src, dst, pairs, False).items() if sv not in amap and sv not in conflict})\n"
     "    for n, (a, b, how) in list(pairs.items()):\n"
     "        why = None\n"
     "        for sv, dv in pnd_pool_pairs(src, dst, n, a, b, how):\n"
     "            if sv in conflict or sv in conflict2:\n"
     "                why = 'pool words map two ways (%08X)' % sv\n"
     "            elif amap.get(sv, amap2.get(sv, dv)) != dv:\n"
     "                why = 'its pool is against the map (%08X: %08X here, %08X by the votes)' % (sv, dv, amap.get(sv, amap2.get(sv)))\n"
     "            if why:\n"
     "                break\n"
     "        if why:\n"
     "            pairs.pop(n)\n"
     "            report.append((n, why))\n"
     "    amap.update(amap2)\n"),
    ("            out = r.stdout + r.stderr\n",
     "            out = r.stdout + r.stderr\n"
     "            os.makedirs(os.path.join(dst['path'], 'state', 'port-log'), exist_ok=True)     # " + MARK + ": what the checker said, kept\n"
     "            open(os.path.join(dst['path'], 'state', 'port-log', stem + '.log'), 'w').write(out)\n"
     "            if 'Traceback (most recent call last)' in out and '[ERROR]' not in out:      # the checker fell over in one function:\n"
     "                out = ''                                                              # each on its own\n"
     "                for n in mine:\n"
     "                    r1 = subprocess.run([sys.executable, 'tools/sim/equiv.py', 'src/%s.c' % stem, n], cwd=dst['path'], capture_output=True, text=True)\n"
     "                    o1 = r1.stdout + r1.stderr\n"
     "                    out += ''.join(l + '\\n' for l in o1.splitlines() if l.startswith(n + ' ')) or '%-28s the checker stopped: %s\\n' % (n, o1.strip().splitlines()[-1][:90] if o1.strip() else '')\n"),
    ("        mine = [n for n in names if n in pairs]\n"
     "        if not mine:\n"
     "            continue\n",
     "        mine = [n for n in names if n in pairs]\n"
     "        for n in list(mine):          # " + MARK + ": a case on the source's RAM dump is the source program's memory\n"
     "            import json\n"
     "            sets = json.load(open(os.path.join(src['path'], 'tests', f[:-2], n + '.json')))\n"
     "            sets = sets if isinstance(sets, dict) else {'dev': sets}\n"
     "            if not any(isinstance(c, dict) and not c.get('dump') for v in sets.values() if isinstance(v, list) for c in v):\n"
     "                mine.remove(n)\n"
     "                results[n] = 'every case of it loads the source\\'s RAM dump: none to carry'\n"
     "        if not mine:\n"
     "            continue\n"),
    ("                sets = sets if isinstance(sets, dict) else {'dev': sets}\n"
     "\n",
     "                sets = sets if isinstance(sets, dict) else {'dev': sets}\n"
     "                sets = {k: [c for c in v if not (isinstance(c, dict) and c.get('dump'))] if isinstance(v, list) else v for k, v in sets.items()}\n"
     "\n"),
    ("        for attempt in range(6):\n", "        for attempt in range(80):\n"),
    # what an earlier run put into the file stays as it is there (not written again from the source with this run's map)
    ("        keep = []                      # what an earlier port already put in this file stays in it\n"
     "        if os.path.exists(out_c):\n"
     "            _, old = split_c(open(out_c, errors='replace').read())\n",
     "        keep = []                      # what an earlier port already put in this file stays in it\n"
     "        pnd_old = {}                   # " + MARK + ": as it is there\n"
     "        if os.path.exists(out_c):\n"
     "            _, old = split_c(open(out_c, errors='replace').read())\n"
     "            pnd_old = dict(old)\n"),
    ("            body = translate_c(''.join(pre) + '\\n'.join(t for n, t in defs if n in mine or n in keep or t.lstrip().startswith('static')) + '\\n', amap)\n",
     "            body = translate_c(''.join(pre) + pnd_directives(defs, set(mine) | set(keep)) + '\\n'.join(t for n, t in defs if n in mine or t.lstrip().startswith('static')) + '\\n', amap) + ''.join(pnd_old[n].lstrip('\\n') + '\\n' for n in keep)\n"),
    ("            body = translate_c(''.join(pre) + '\\n'.join(t for n, t in defs if n in passed or n in keep or t.lstrip().startswith('static')) + '\\n', amap)\n",
     "            body = translate_c(''.join(pre) + pnd_directives(defs, set(passed) | set(keep)) + '\\n'.join(t for n, t in defs if n in passed or t.lstrip().startswith('static')) + '\\n', amap) + ''.join(pnd_old[n].lstrip('\\n') + '\\n' for n in keep)\n"),
    ("            r = subprocess.run([sys.executable, 'tools/sim/equiv.py', 'src/%s.c' % stem] + mine,\n",
     "            if os.path.exists(PND_AUDIT):          # " + MARK + ": the addresses the pools do not give, before the proof\n"
     "                au = subprocess.run([sys.executable, PND_AUDIT, src['path'], dst['path'], '--fix', out_c], capture_output=True, text=True)\n"
     "                bad = {m.group(1) for m in re.finditer(r'^[^\\n:]+: (\\w+): address 0x[0-9A-Fa-f]+ is as [^\\n]*NOT PLACED', au.stdout, re.M)} & set(mine)\n"
     "                if bad:                            # its C would name the source's address: not carried\n"
     "                    for n in bad:\n"
     "                        mine.remove(n)\n"
     "                        results[n] = 'its C names an address of the source that the audit cannot place here'\n"
     "                    if mine:\n"
     "                        continue\n"
     "                    break\n"
     "            r = subprocess.run([sys.executable, 'tools/sim/equiv.py', 'src/%s.c' % stem] + mine,\n"),
    ("                '/* Library code: C that behaves like this game\\'s own bytes. */\\n' + body)\n"
     "    for n, why in report:\n",
     "                '/* Library code: C that behaves like this game\\'s own bytes. */\\n' + body)\n"
     "            if os.path.exists(PND_AUDIT):\n"
     "                subprocess.run([sys.executable, PND_AUDIT, src['path'], dst['path'], '--fix', out_c], capture_output=True, text=True)\n"
     "    for n, why in report:\n"),
    ("            if '[ERROR]' in out:\n"
     "                results.update({n: out.strip().splitlines()[-1][:110] for n in mine})\n"
     "                break\n",
     "            if '[ERROR]' in out:\n"
     "                # " + MARK + ": a compile error costs the definition its line lies in; what still fails is kept\n"
     "                bad = set()\n"
     "                for em in re.finditer(r'%s\\.c\\((\\d+)\\)' % re.escape(stem), out):\n"
     "                    c = pnd_culprit(out_c, int(em.group(1)), [(n, translate_c(t, amap)) for n, t in defs if n in mine])\n"
     "                    if c:\n"
     "                        bad.add(c)\n"
     "                if bad:\n"
     "                    msg = next((l.strip() for l in out.splitlines() if '%s.c(' % stem in l), '')[-90:]\n"
     "                    for n in bad:\n"
     "                        mine.remove(n)\n"
     "                        results[n] = 'does not compile here: ' + msg\n"
     "                    if mine:\n"
     "                        continue\n"
     "                    break\n"
     "                fdir = os.path.join(dst['path'], 'state', 'port-failed')\n"
     "                os.makedirs(fdir, exist_ok=True)\n"
     "                open(os.path.join(fdir, stem + '.c'), 'w').write(open(out_c, errors='replace').read())\n"
     "                open(os.path.join(fdir, stem + '.log'), 'w').write(out)\n"
     "                results.update({n: out.strip().splitlines()[-1][:110] for n in mine})\n"
     "                break\n"),
])
print("port_equiv_fix.py: tools/1-2-baseline/sdk_masked.py and tools/4-boosts/port_equiv.py patched")
