#!/usr/bin/env python3
"""kit_diff.py PORT_ROOT: which of a port's files differ from the port kit's (tools/vr2/port_kit/README.md).

Compares every file under the kit's port/ with the file of the same path under PORT_ROOT, and the device layer
(driver/src/dev.c, dev.h of this repository) with the port's port/runtime/pnd_dev.c and dev.h. Prints a line a file:
same, differs (with the count of differing lines) or missing. Exit status 1 when anything differs or is missing.
A file that only a title on a disc needs (port/mister/gdrom.py) may be absent."""
import difflib, os, sys

DISC = ('port/mister/gdrom.py',)                # a title on a cartridge has no use for these


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = sys.argv[1]
    kit = os.path.dirname(os.path.abspath(__file__))
    repo = os.path.normpath(os.path.join(kit, '..', '..', '..'))
    pairs = []
    for d, dirs, files in os.walk(os.path.join(kit, 'port')):
        dirs[:] = [x for x in dirs if x != '__pycache__']     # (a test imports the kit's Python file)
        for f in sorted(files):
            p = os.path.join(d, f)
            pairs.append((p, os.path.relpath(p, kit)))
    pairs.append((os.path.join(repo, 'driver/src/dev.c'), 'port/runtime/pnd_dev.c'))
    pairs.append((os.path.join(repo, 'driver/src/dev.h'), 'port/runtime/dev.h'))
    bad = 0
    for ours, rel in sorted(pairs, key=lambda x: x[1]):
        theirs = os.path.join(root, rel)
        if not os.path.exists(theirs):
            if rel in DISC:
                print(f'absent   {rel}  (the reader of a disc: not needed without one)')
                continue
            print(f'missing  {rel}')
            bad = 1
            continue
        a = open(ours, errors='replace').read().splitlines()
        b = open(theirs, errors='replace').read().splitlines()
        if a == b:
            print(f'same     {rel}')
            continue
        n = sum(1 for l in difflib.unified_diff(a, b, lineterm='', n=0) if l[:1] in '+-' and l[:3] not in ('+++', '---'))
        print(f'differs  {rel}  ({n} lines)')
        bad = 1
    sys.exit(bad)


if __name__ == '__main__':
    main()
