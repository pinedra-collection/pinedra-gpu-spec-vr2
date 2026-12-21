#!/usr/bin/env python3
"""Streams for tb_vr2_sort_buf and what the sort buffer must give out, by the model's rule (model/pinedra/vr2/render.py:
bisect.insort on (1/w, order sent), the farthest of five blended at once, the held ones far first at the tile's end; a
fragment with alpha 0 under SRC_ALPHA with ONE_MINUS_SRC_ALPHA or ONE not held).

gen.py SEED TILES PREFIX [rate]: PREFIX.in (F buf pix z col f / T buf, hex), PREFIX.exp (buf pix col f a job, in each pixel's
order)."""
import bisect
import random
import sys

PIX = 512


def clear0(f, col):
    return (f & 15) == 6 and (f >> 4) in (7, 1) and (col >> 24) == 0


def main():
    seed, tiles, prefix = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    rate = len(sys.argv) > 4 and sys.argv[4] == "rate"    # every tile N fragments over the whole buffer
    rnd = random.Random(seed)
    jobs = {}
    held = 0
    with open(prefix + ".in", "w") as fin:
        for t in range(tiles):
            b = t & 1
            kind = rnd.randrange(4)
            n = 2048 if rate else rnd.choice((0, 3, 50, 600, 2500, 6000))
            if rate:
                kind = 0
            zr = (1 << 24) if kind == 0 else rnd.choice((2, 8, 64))
            hot = [rnd.randrange(PIX) for _ in range(rnd.choice((1, 4, 16)))]
            frags = {}
            for order in range(n):
                pix = rnd.choice(hot) if not rate and rnd.random() < (0.6 if kind == 1 else 0.15) else rnd.randrange(PIX)
                z = rnd.randrange(zr) if zr < (1 << 24) else rnd.randrange(1 << 24)
                if kind == 3 and rnd.random() < 0.3:
                    z = (1 << 24) - 1 - rnd.randrange(4)
                col = rnd.getrandbits(32)
                if rnd.random() < 0.15:
                    col &= 0x00FFFFFF
                f = rnd.choice((0x76, 0x16, 0x10, 0x01, 0x71, 0x07)) if rnd.random() < 0.6 else rnd.getrandbits(8)
                fin.write("F %x %x %x %x %x\n" % (b, pix, z, col, f))
                if clear0(f, col):
                    continue
                fl = frags.setdefault(pix, [])
                bisect.insort(fl, (z, order, col, f), key=lambda x: (x[0], x[1]))
                if len(fl) > 4:
                    _, _, c0, f0 = fl.pop(0)
                    jobs.setdefault((b, pix), []).append((c0, f0))
            fin.write("T %x\n" % b)
            for pix in sorted(frags):
                for _, _, c0, f0 in frags[pix]:
                    jobs.setdefault((b, pix), []).append((c0, f0))
                    held += 1
    n = 0
    with open(prefix + ".exp", "w") as f:
        for (b, pix), l in sorted(jobs.items()):
            for c0, f0 in l:
                f.write("%x %x %x %x\n" % (b, pix, c0, f0))
                n += 1
    print("%s: %d tiles, %d jobs (%d held at the tiles' ends)" % (prefix, tiles, n, held))


if __name__ == "__main__":
    main()
