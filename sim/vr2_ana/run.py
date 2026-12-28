#!/usr/bin/env python3
"""Run tb_vr2_ana (the analog path behind rtl/vr2/vr2_scanout.sv) over the modes, some widths and refresh entries,
against the mode's timing as sim/vr2_scanout/run.py's reference has it.

  python3 run.py            all cases
  python3 run.py NAME ...   only these

Checked for each case (doc/FRAMEWORK_INTERFACE.md sections 28 and 30):
  - no underrun;
  - the pins' line sync: every line the scanout's length in video clocks, with the half pixel too;
  - composite sync, interlaced: the leading edges a line apart, but for one pair of distances a frame that adds up
    to a line (the lower lines' field sync begins half a line before a line sync);
  - direct video's data enable: the same lines in every field, and of the picture's pixels none left out at 60 Hz
    and the same number in every field at 50 Hz (the picture's last line: the data enable ends three lines before
    the field sync, where a 50 Hz mode has two blank lines);
  - W18: one number after every field, 16 at 480i and 19 at 576i with the mode's own timing.
"""
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'vr2_scanout'))
import run as sc                                   # noqa: E402  (the scanout bench's reference with the width)
import scan_ref as gl                              # noqa: E402

CASES = {
    'i480':        (dict(m31=0), '480i'),
    'i480_w7':     (dict(m31=0, width=7), '480i'),
    'i480_w10':    (dict(m31=0, width=10), '480i'),
    'i480_w13':    (dict(m31=0, width=13), '480i'),
    'i480_w20':    (dict(m31=0, width=20), '480i'),
    'i480_half':   (dict(m31=0, scan={'480i': (3, 0)}), '480i'),
    'i480_5994':   (dict(m31=0, width=9, scan={'480i': (3, -2)}), '480i'),
    'i576':        (dict(m31=0, pal=1), '576i'),
    'i576_w15':    (dict(m31=0, pal=1, width=15), '576i'),
    'p240':        (dict(m31=0, lines=2), '240p'),
    'p240_w7':     (dict(m31=0, lines=2, width=7), '240p'),
    'p288_w20':    (dict(m31=0, pal=1, lines=2, width=20), '288p'),
    'p480':        (dict(m31=1), '480p'),
    'p480_w13':    (dict(m31=1, width=13), '480p'),
}
W18 = {'480i': 16, '576i': 19}


def run_case(name):
    args, mode = CASES[name]
    plus = [f'+{k}={v}' for k, v in args.items() if k != 'scan']
    plus += [f'+scan{i}={gl.scan_entry(*args["scan"][m]):x}' for i, m in enumerate(gl.ORDER) if m in args.get('scan', {})]
    out = subprocess.run([os.path.join(HERE, 'obj_dir', 'Vtb_vr2_ana')] + plus, check=True, capture_output=True,
                         text=True).stdout
    v, dist = {}, {}
    for line in out.splitlines():
        p = line.split()
        if not p or p[0].startswith('-'):
            continue
        if p[0] == 'csync_dist':
            dist[int(p[1])] = int(p[2])
        elif p[0] == 'timeout':
            v['timeout'] = (1,)
        else:
            v[p[0]] = tuple(int(x) for x in p[1:])
    md = sc.scanned(mode, args)
    lc = sc.line_clocks(md)
    il = md['il']
    bad = []
    if 'timeout' in v:
        bad.append('timeout')
    if v.get('underruns') != (0,):
        bad.append(f'underruns {v.get("underruns")}')
    if v.get('pins_line') != (lc, lc):
        bad.append(f'the pins\' lines {v.get("pins_line")} clocks, the scanout\'s {lc}')
    others = {d: n for d, n in dist.items() if d != lc}
    if il:
        half = 2 * (md['h'][0] >> 1)
        if set(others) - {half, lc - half} or sum(others.values()) != 6 or dist.get(lc, 0) < 1000:
            bad.append(f'composite sync\'s distances {dist} (a line {lc}, the half {half} and {lc - half}, three pairs)')
    if v.get('interlaced') != (1 if il else 0,):
        bad.append(f'the meter\'s interlace bit {v.get("interlaced")}')
    miss, lines = v.get('dv_missing', (None, None)), v.get('dv_lines', (None, None))
    if lines[0] != lines[1]:
        bad.append(f'direct video\'s lines differ between fields: {lines}')
    if miss[0] != miss[1] or (not args.get('pal') and miss != (0, 0)):
        bad.append(f'direct video leaves out {miss} of the picture\'s pixels a field')
    w = v.get('w18', (None, None))
    own = mode in W18 and 'scan' not in args      # (a refresh entry with fewer lines has fewer above the picture)
    if w[0] != w[1] or (own and w[0] != W18[mode]):
        bad.append(f'W18 {w}' + (f', expected {W18[mode]}' if own else ''))
    print(f'{name:12s} {mode}  w {args.get("width", 0):2d}  line {lc:4d}{"+half" if md.get("half") else "     "}  '
          f'W18 {w[0]}  dv lines {lines[0]} missing {miss[0]}  csync {dict(sorted(dist.items()))}  '
          f'{"PASS" if not bad else "FAIL: " + "; ".join(bad)}')
    return not bad


def main():
    names = sys.argv[1:] or list(CASES)
    with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 2)) as ex:
        ok = all(list(ex.map(run_case, names)))
    print('ALL PASS' if ok else 'FAILURES')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
