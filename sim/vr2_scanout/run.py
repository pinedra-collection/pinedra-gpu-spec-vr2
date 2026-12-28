#!/usr/bin/env python3
"""Run tb_vr2_scanout (rtl/vr2/vr2_scanout.sv) over scan_ref.py's cases, all at the full width, and over more
with the picture narrower (width=w: 100 - w percent, the video clock 25 MHz x 100 / (100 - w)), against that file's
reference with the width's timing (rtl/vr2/vr2_scanout.sv's head): the line in video clock periods (a pixel's at
31 kHz, half of one at 15 kHz) times S = round(2^16 x 100 / (100 - w)) / 2^16, rounded; a line sync's begin and end,
x pixels, round((x S - 320 (S - 2^16)) / 2^16). Lines and fields are measured in video clocks.

  python3 run.py            all cases
  python3 run.py NAME ...   only these
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan_ref as gl                              # noqa: E402

_scanned = gl.scanned


def sfac(w):
    return (6553600 + (100 - w) // 2) // (100 - w)


def scanned(mode, args):
    md = _scanned(mode, args)
    w = args.get('width', 0)
    m31 = md['clk'] == 25e6
    htot, hsb, hse, hhalf = md['h']
    s = sfac(w)
    c = 320 * (s - 65536)
    per = htot if m31 else 2 * htot + (1 if md.get('half') else 0)
    per = (per * s + 32768) >> 16
    htot = per if m31 else per >> 1
    md['half'] = (not m31) and bool(per & 1)
    hsb = (hsb * s - c + 32768) >> 16
    hse = (hse * s - c + 32768) >> 16
    md['h'] = (htot, hsb, hse, hhalf if m31 else htot >> 1)
    md['vclk'] = 25e6 * 100 / (100 - w)
    return md


def line_clocks(md):
    """A line in video clocks: a pixel each at 31 kHz, two at 15 kHz, and the half pixel."""
    k = 1 if md['clk'] == 25e6 else 2
    return md['h'][0] * k + (1 if md.get('half') else 0)


def timing_key(m31, pal, lines, h, scan, width=0):
    if m31:
        mode = '480p'
    else:
        vact = 288 if pal else 240
        il = lines == 1 or (lines != 2 and h > vact)
        mode = ('576i' if il else '288p') if pal else ('480i' if il else '240p')
    md = scanned(mode, {'scan': scan, 'width': width})
    return (md['h'][0], md['v'][1], bool(md.get('half')), bool(m31), md['il'])


def expected_retimes(args):
    scan, pal, lines, h = args.get('scan', {}), args.get('pal', 0), args.get('lines', 0), args.get('h', 480)
    m31, w = args.get('m31', 1), args.get('width', 0)
    keys = [gl.RESET_KEY]
    if args.get('pre'):
        keys.append(timing_key(1 - m31, pal, lines, h, scan, w))
    keys.append(timing_key(m31, pal, lines, h, scan, w))
    return sum(1 for a, b in zip(keys, keys[1:]) if a != b)


gl.scanned = scanned
gl.line_clocks = line_clocks
gl.expected_retimes = expected_retimes

# the GL cases at the full width, and the width in every mode, with the position, the refresh table and the mixing
CASES = dict(gl.CASES)
CASES.update({
    'w_p480_5':        (dict(m31=1, width=5), '480p'),
    'w_p480_20':       (dict(m31=1, width=20), '480p'),
    'w_p480_13_odd':   (dict(m31=1, width=13, w=333, h=197, stride=1344, base=0x30123440), '480p'),
    'w_i480_10':       (dict(m31=0, width=10), '480i'),
    'w_i480_20_mix':   (dict(m31=0, width=20, blend=2), '480i'),
    'w_i480_1':        (dict(m31=0, width=1), '480i'),
    'w_p240_7':        (dict(m31=0, lines=2, width=7), '240p'),
    'w_i576_15':       (dict(m31=0, pal=1, width=15), '576i'),
    'w_p288_20':       (dict(m31=0, pal=1, w=256, h=192, stride=1024, width=20), '288p'),
    'w_p480_pos':      (dict(m31=1, width=10, hpos=15, vpos=-16), '480p'),
    'w_i480_pos':      (dict(m31=0, width=20, hpos=-16, vpos=15), '480i'),
    'w_scan_i480':     (dict(m31=0, width=9, scan={'480i': (3, -2), '480p': (8, 8)}), '480i'),
    'w_scan_p480':     (dict(m31=1, width=17, scan={'480p': (5, -3)}), '480p'),
    'w_scan_p240_neg': (dict(m31=0, lines=2, width=11, scan={'240p': (-41, -5)}), '240p'),
    'w_switch_480i':   (dict(m31=0, pre=1, width=12), '480i'),
    'w_i480_busy':     (dict(m31=0, width=20, w=1920, h=1080, stride=7680, lat=30, busy=40), '480i'),
})
gl.CASES = CASES


def run_case(name, fields=3):
    args, mode = CASES[name]
    out = f'dump_{name}.txt'
    plus = [f'+{k}={v:x}' if k == 'base' else f'+{k}={v}' for k, v in args.items() if k != 'scan']
    plus += [f'+scan{i}={gl.scan_entry(*args["scan"][m]):x}' for i, m in enumerate(gl.ORDER) if m in args.get('scan', {})]
    subprocess.run(['obj_dir/Vtb_vr2_scanout', f'+out={out}', f'+fields={fields}'] + plus,
                   check=True, stdout=subprocess.DEVNULL)
    got, first, under, hper, vper, retimes, fper, oper = [], None, None, None, None, None, None, None
    for line in open(out):
        p = line.split()
        if p[0] == 'first_field':
            first = int(p[1])
        elif p[0] == 'underruns':
            under = int(p[1])
        elif p[0] == 'hper':
            hper = (int(p[1]), int(p[2]))
        elif p[0] == 'fper':
            fper = (int(p[1]), int(p[2]))
        elif p[0] == 'oper':
            oper = (int(p[1]), int(p[2]))
        elif p[0] == 'vper':
            vper = (int(p[1]), int(p[2]))
        elif p[0] == 'retimed':
            retimes = int(p[1])
        else:
            got.append([int(p[0]), int(p[1], 16)])
    exp = gl.reference(mode, args, fields, first)
    ok = got == exp
    msg = ''
    if not ok:
        for i, (g, e) in enumerate(zip(got, exp)):
            if g != e:
                msg = f'first difference at run {i}: got {g[0]} x {g[1]:07x}, expected {e[0]} x {e[1]:07x}'
                break
        else:
            msg = f'{len(got)} runs, expected {len(exp)}'
    if under:
        ok = False
        msg += f' {under} underruns'
    md = scanned(mode, args)
    lc = line_clocks(md)
    frame = (2 * md['v'][1] - 1 if md['il'] else md['v'][1]) * lc
    t_ok = hper == (lc, lc) and (vper[0] + vper[1] == frame if md['il'] else vper == (frame, frame))
    if md['il']:
        t_ok = t_ok and vper[1] - vper[0] <= 4 + (1 if md.get('half') else 0)
    if not t_ok:
        ok = False
        msg += f' timing: lines {hper} clocks (expected {lc}), fields {vper} (frame {frame})'
    # the framework's view: every line as long as the scanout made it where it takes the pixels by vid_pe, and
    # (to show the bench sees the difference) a clock off in turn by the divider it had before, for a line with
    # the half pixel
    if fper != (lc, lc):
        ok = False
        msg += f' the framework by vid_pe: lines {fper} clocks (expected {lc})'
    if oper != ((lc - 1, lc + 1) if md.get('half') else (lc, lc)):
        ok = False
        msg += f' the old divider: lines {oper} clocks (line {lc}, half {bool(md.get("half"))})'
    if retimes != expected_retimes(args):
        ok = False
        msg += f' retimed {retimes} times, expected {expected_retimes(args)}'
    hz = md['vclk'] / (frame / (2 if md['il'] else 1))
    print(f'{name:16s} {mode}  w {args.get("width", 0):2d}  first field {first}  {len(got):7d} runs  {hz:8.4f} Hz  '
          f'{"PASS" if ok else "FAIL " + msg}')
    os.remove(out) if ok else None
    return ok


def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    names = sys.argv[1:] or list(CASES)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 2)) as ex:
        ok = all(list(ex.map(run_case, names)))
    print('ALL PASS' if ok else 'FAILURES')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
