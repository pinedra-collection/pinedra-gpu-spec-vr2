#!/usr/bin/env python3
"""The start animation's shapes, from the artwork to the runtime's table.

    art.py [LOGO.svg] > ../port_kit/port/runtime/pnd_splash_art.h

Reads spec_vr2_logo.svg beside this file (or LOGO.svg): the plate's size, the mark's pen strokes (the paths of the
group "mark", in the order drawn, with the group's translate and scale and its stroke width) and the four filled
groups "wordmark", "spec", "vr" and "two" (closed outlines of straight lines, a hole after its letter). Each letter is
cut into triangles on its own corners (ears, a hole joined to its outline by a bridge), because the runtime moves
every corner half a pixel in and half a pixel out for the soft edge and needs the corners, not new points
(pnd_splash.c); the cutting is done on the corners as moved in, where the triangles are drawn: three corners nearly
in a line gave a thin triangle that lay the other way round once they were moved, over its neighbour. Outlines are written with the letter on the right of the way round, holes included, so the soft
edge's direction is one rule.

The artwork's letters were traced from the animation's master picture (2026-12-19); the P is Pinedra's mark."""
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GROUPS = ("wordmark", "spec", "vr", "two")


def numbers(s):
    return [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", s)]


def subpaths(d):
    """the closed or open subpaths of a path of M and L commands"""
    out = []
    for part in re.findall(r"M[^M]*", d):
        v = numbers(part)
        assert len(v) % 2 == 0 and not re.search(r"[HVCSQTAhvcsqtalm]", part), part
        out.append([(v[i], v[i + 1]) for i in range(0, len(v), 2)])
    return out


def area(p):
    return 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1]))


def inside(pt, poly):
    x, y = pt
    c = False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            c = not c
    return c


def cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def crosses(a, b, c, d):
    """whether the open segments ab and cd cross (sharing an end does not count)"""
    if a in (c, d) or b in (c, d):
        return False
    d1, d2, d3, d4 = cross(c, d, a), cross(c, d, b), cross(a, b, c), cross(a, b, d)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and 0 not in (d1, d2, d3, d4)


def triangles(pts, rings):
    """rings: lists of indices into pts, the outline first (letter on the right: positive area with y down), then its
    holes. Triangles as index triples."""
    edges = [(pts[r[i]], pts[r[(i + 1) % len(r)]]) for r in rings for i in range(len(r))]
    loop = list(rings[0])
    for hole in sorted(rings[1:], key=lambda r: -max(pts[i][0] for i in r)):
        best = None
        for hi, h in enumerate(hole):
            for li, l in enumerate(loop):
                a, b = pts[h], pts[l]
                if any(crosses(a, b, c, d) for c, d in edges):
                    continue
                # the bridge must leave the outline's corner into the letter
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                if not inside(mid, [pts[i] for i in rings[0]]) or any(inside(mid, [pts[i] for i in r]) for r in rings[1:]):
                    continue
                dist = math.hypot(a[0] - b[0], a[1] - b[1])
                if best is None or dist < best[0]:
                    best = (dist, hi, li)
        assert best, "no bridge to a hole"
        _, hi, li = best
        loop = loop[:li + 1] + hole[hi:] + hole[:hi + 1] + loop[li:]
        edges.append((pts[hole[hi]], pts[loop[li]]))
    def least_angle(pa, pb, pc):
        worst = 4.0
        for o, a, b in ((pa, pb, pc), (pb, pc, pa), (pc, pa, pb)):
            ux, uy, vx, vy = a[0] - o[0], a[1] - o[1], b[0] - o[0], b[1] - o[1]
            worst = min(worst, math.atan2(abs(ux * vy - uy * vx), ux * vx + uy * vy))
        return worst

    out = []
    loop = list(loop)
    while len(loop) > 3:
        n = len(loop)
        best = None
        for i in range(n):
            a, b, c = loop[i - 1], loop[i], loop[(i + 1) % n]
            pa, pb, pc = pts[a], pts[b], pts[c]
            if cross(pa, pb, pc) <= 1e-9:               # (y down: a turn to the right is the letter's corner)
                continue
            ear = True
            for k in loop:
                p = pts[k]
                if p in (pa, pb, pc):
                    continue
                if cross(pa, pb, p) >= -1e-9 and cross(pb, pc, p) >= -1e-9 and cross(pc, pa, p) >= -1e-9:
                    ear = False
                    break
            if ear:                                     # the ear with the widest narrowest angle: no slivers
                q = least_angle(pa, pb, pc)
                if best is None or q > best[0]:
                    best = (q, i, (a, b, c))
        assert best, "no ear"
        out.append(best[2])
        del loop[best[1]]
    out.append(tuple(loop))
    return out


INSET = 0.75                                            # half a pixel in the plate's units, at 400 pixels a plate


def inset(ring):
    """a ring's corners moved INSET into the letter, as pnd_splash.c's letters() moves them (the same mitre): the
    triangles are cut on these, so that they are right where they are drawn"""
    out = []
    n = len(ring)
    for i in range(n):
        p0, p1, p2 = ring[i - 1], ring[i], ring[(i + 1) % n]
        ax, ay, bx, by = p1[0] - p0[0], p1[1] - p0[1], p2[0] - p1[0], p2[1] - p1[1]
        la, lb = math.hypot(ax, ay), math.hypot(bx, by)
        ax, ay, bx, by = ax / la, ay / la, bx / lb, by / lb
        k = max(0.3, 1.0 + ax * bx + ay * by)
        out.append((p1[0] - (ay + by) / k * INSET, p1[1] - (-ax - bx) / k * INSET))
    return out


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "spec_vr2_logo.svg")
    svg = open(name).read()
    plate = re.search(r'<rect id="plate" width="([\d.]+)" height="([\d.]+)" fill="#([0-9A-Fa-f]{6})"', svg)
    size = float(plate.group(1))
    assert size == float(plate.group(2))
    g = re.search(r'<g id="mark"([^>]*)>(.*?)</g>', svg, re.S)
    tx, ty = numbers(re.search(r"translate\(([^)]*)\)", g.group(1)).group(1))
    k = numbers(re.search(r"scale\(([^)]*)\)", g.group(1)).group(1))[0]
    width = float(re.search(r'stroke-width="([\d.]+)"', g.group(1)).group(1)) * k
    yellow = re.search(r'stroke="#([0-9A-Fa-f]{6})"', g.group(1)).group(1)
    pens = [[(x * k + tx, y * k + ty) for x, y in subpaths(d)[0]] for d in re.findall(r'<path d="([^"]*)"', g.group(2))]

    pts, moved, contours, tris, shapes, groups = [], [], [], [], [], []
    for gname in GROUPS:
        m = re.search(r'<path id="%s" fill="#([0-9A-Fa-f]{6})"[^>]*?\sd="([^"]*)"' % gname, svg, re.S)
        subs = subpaths(m.group(2))
        outer = [s for s in subs if True]
        # outlines are the subpaths no other subpath holds; holes belong to the outline that holds them
        tops = [s for s in subs if not any(o is not s and inside(s[0], o) for o in subs)]
        tops.sort(key=lambda s: min(x for x, y in s))
        s0 = len(shapes)
        for o in tops:
            holes = [s for s in subs if s is not o and inside(s[0], o)]
            if area(o) < 0:
                o = o[::-1]
            holes = [h if area(h) < 0 else h[::-1] for h in holes]
            c0, t0 = len(contours), len(tris)
            rings = []
            for ring in [o] + holes:
                contours.append((len(pts), len(ring)))
                rings.append(list(range(len(pts), len(pts) + len(ring))))
                pts += ring
                moved += inset(ring)
            t = triangles(moved, rings)
            a_t = sum(0.5 * cross(moved[a], moved[b], moved[c]) for a, b, c in t)
            a_p = sum(area([moved[i] for i in r]) for r in rings)
            assert abs(a_t - a_p) < 1e-6 * max(1, a_p) and all(cross(moved[a], moved[b], moved[c]) > 0 for a, b, c in t), gname
            tris += t
            shapes.append((c0, len(contours) - c0, t0, len(tris) - t0))
        xs = [x for s in tops for x, y in s]
        groups.append((gname, m.group(1), s0, len(shapes) - s0, min(xs), max(xs)))

    w = sys.stdout.write
    w("/* pnd_splash_art.h - the start animation's shapes (pnd_splash.c). Made by tools/vr2/splash/art.py of the Pinedra GPU\n"
      "   SPEC VR2 repository from spec_vr2_logo.svg: change the artwork and make it again, not this file.\n"
      "   Units: the plate's, %g across, x right and y down. */\n" % size)
    w("#define ART_SIZE %.1ff\n#define ART_NAVY 0x%sU\n#define ART_YELLOW 0x%sU\n#define ART_STROKE %.3ff\n"
      % (size, plate.group(3).upper(), yellow.upper(), width))
    w("/* the mark's four pens, each a line through its corners in the order drawn */\n")
    w("static const float art_pen_pt[][2] = {\n")
    for p in pens:
        w("    " + " ".join("{%.2ff, %.2ff}," % q for q in p) + "\n")
    w("};\nstatic const unsigned char art_pen_n[%d] = { %s };\n" % (len(pens), ", ".join(str(len(p)) for p in pens)))
    w("/* the letters: corners; outlines as (first corner, corners), the letter on the right of the way round, a letter's\n"
      "   own outline before its holes; triangles on the corners; letters as (first outline, outlines, first triangle,\n"
      "   triangles); the four groups as (first letter, letters, colour, left and right end) */\n")
    w("static const float art_pt[%d][2] = {\n" % len(pts))
    for i in range(0, len(pts), 6):
        w("    " + " ".join("{%.1ff, %.1ff}," % q for q in pts[i:i + 6]) + "\n")
    w("};\nstatic const unsigned short art_outline[%d][2] = {\n" % len(contours))
    for i in range(0, len(contours), 10):
        w("    " + " ".join("{%d, %d}," % q for q in contours[i:i + 10]) + "\n")
    w("};\nstatic const unsigned short art_tri[%d][3] = {\n" % len(tris))
    for i in range(0, len(tris), 8):
        w("    " + " ".join("{%d, %d, %d}," % q for q in tris[i:i + 8]) + "\n")
    w("};\nstatic const unsigned short art_letter[%d][4] = {\n" % len(shapes))
    for i in range(0, len(shapes), 5):
        w("    " + " ".join("{%d, %d, %d, %d}," % q for q in shapes[i:i + 5]) + "\n")
    w("};\nenum { ART_WORDMARK, ART_SPEC, ART_VR, ART_TWO, ART_GROUPS };\n")
    w("static const struct { unsigned short first, n; unsigned rgb; float x0, x1; } art_group[ART_GROUPS] = {\n")
    for gname, rgb, s0, n, x0, x1 in groups:
        w("    { %d, %d, 0x%sU, %.1ff, %.1ff },     /* %s */\n" % (s0, n, rgb.upper(), x0, x1, gname))
    w("};\n")
    sys.stderr.write("%d pens, %d letters, %d outlines, %d corners, %d triangles\n"
                     % (len(pens), len(shapes), len(contours), len(pts), len(tris)))


if __name__ == "__main__":
    main()
