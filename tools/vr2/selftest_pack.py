#!/usr/bin/env python3
"""The self-test's frames packed for the MiSTer: the synthetic frames of tools/vr2/synth_frames.py in the device's
layout (sim/vr2_core/gen.py build(), as tools/core/run_ring.py loads a frame), each with the checksums of the model's
picture, in one file that tools/vr2/selftest.py reads on the device. No title's data is in it.

    selftest_pack.py OUT.bin [--jobs N]

Whole frames of every syn_ frame, four of them again as a field (SPEC_VR2 §6.13, the even or the odd lines), one with
its parameters streamed (§2: a fill word, complete from the start). A picture is kept as one CRC-32 a tile of 32 x 32
pixels (the core's tiles) over the framebuffer's bytes, so the test says where a picture differs, not only that.

The file: "PVST", a version, the length of a JSON header, the header, then the parts the header names by offset and
length, each compressed with zlib:

    common   [address, offset, length, bytes]            written once: the two texture memories (8 MB, 16 MB)
    frames   name, what, field
             writes [address, offset, length, bytes]     the parameters, the register block, the descriptor, the
                                                         texture memory's 4 KB blocks that are the frame's own (its
                                                         object area)
             ring                                         the ring's words
             fence [address, value], fb [address, width, height, bytes a row]
             tiles                                        the CRC-32 of each tile, row after row
    ctrl, ring_at, heap [address, bytes]                 the control block, the ring's and the bin heap's place
"""
import argparse
import json
import multiprocessing
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "sim", "vr2_core"))
import synth_frames as S                                            # noqa: E402
import gen                                                          # noqa: E402 (its own path to the model)
import ring_layout as R                                             # noqa: E402

VERSION = 1
TILE = 32
BLOCK = 4096
# (frame, field, streamed)
RUNS = [(n, None, False) for n in S.NAMES] + \
       [("syn_tex", 0, False), ("syn_mip", 1, False), ("syn_vol", 0, False), ("syn_load", 1, False),
        ("syn_blend", None, True)]


def tile_crcs(rows, w, h):
    """the CRC-32 of each 32 x 32 tile's bytes in the framebuffer (a field's last row of tiles has 16 lines)"""
    raw = [struct.pack("<%dI" % w, *row) for row in rows]
    out = []
    for ty in range(0, h, TILE):
        for tx in range(0, w, TILE):
            c = 0
            for y in range(ty, min(ty + TILE, h)):
                c = zlib.crc32(raw[y][4 * tx:4 * min(tx + TILE, w)], c)
            out.append(c)
    return out


def one(run):
    name, field, stream = run
    ta, regs, vram = S.build(name)[1].parts()
    words, ring, rows, at = gen.build(ta, regs, vram, None, dev=True, field=field, weave=0, stream=stream, regsb=False)
    desc = b"".join(struct.pack("<Q", words.get(at["desc_at"] // 8 + k, 0)) for k in range(8))
    writes = [(at["ta_at"], ta), (at["regs_at"], regs), (at["desc_at"], desc)]
    if stream:                                          # the fill word: every byte written, complete
        writes.append((at["fill_at"], struct.pack("<II", 0x80000000 | len(ta), 0)))
    common = S.texture_memory(len(vram) > 0x800000)
    own = dict((o, vram[o:o + BLOCK]) for o in range(0, len(vram), BLOCK) if vram[o:o + BLOCK] != common[o:o + BLOCK])
    tag = name + ("" if field is None else " field %d" % field) + (" streamed" if stream else "")
    doc = " ".join(dict((("syn_" + f[0]), f[1].__doc__) for f in S.FRAMES)[name].split())
    return dict(name=tag, what=doc, field=field, ring=ring, fence=[gen.FENCE_AT, gen.FENCE_V],
                fb=[at["fb"], at["w"], at["h"], at["stride"]], tiles=tile_crcs(rows, at["w"], at["h"]),
                vram=[at["vram_at"], len(vram)]), writes, own


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    with multiprocessing.Pool(a.jobs) as pool:
        done = pool.map(one, RUNS, 1)
    blobs, offset = [], 0

    def part(addr, data):
        nonlocal offset
        z = zlib.compress(bytes(data), 9)
        blobs.append(z)
        e = [addr, offset, len(z), len(data)]
        offset += len(z)
        return e

    places = sorted(set(tuple(f["vram"]) for f, _, _ in done))
    common = [part(addr, S.texture_memory(size > 0x800000)) for addr, size in places]
    # a texture memory's blocks that are some frame's own are written for every frame of that memory: a frame finds
    # nothing of the one before
    blocks = dict((pl, sorted(set(o for f, _, own in done if tuple(f["vram"]) == pl for o in own))) for pl in places)
    frames = []
    for f, writes, own in done:
        f = dict(f)
        addr, size = f.pop("vram")
        mem = S.texture_memory(size > 0x800000)
        f["writes"] = [part(a_, d) for a_, d in writes] + \
                      [part(addr + o, own.get(o, mem[o:o + BLOCK])) for o in blocks[(addr, size)]]
        frames.append(f)
    head = json.dumps(dict(common=common, frames=frames, ctrl=R.CTRL, ring_at=R.RING, heap=[R.HEAP, R.HEAP_SIZE],
                           tile=TILE), separators=(",", ":")).encode()
    with open(a.out, "wb") as f:
        f.write(b"PVST" + struct.pack("<II", VERSION, len(head)) + head)
        for z in blobs:
            f.write(z)
    print("%s: %d frames, %.1f MB (the texture memories %.1f MB)"
          % (a.out, len(frames), (12 + len(head) + offset) / 1e6, sum(c[2] for c in common) / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main())
