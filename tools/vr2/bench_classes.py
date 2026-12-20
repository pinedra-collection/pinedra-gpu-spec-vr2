#!/usr/bin/env python3
"""bench_classes.py RUNDIR ...: sim/vr2_core's clock profile of a frame (the bench run with +prof, its output as RUNDIR/out.log), front half and drawing, by class."""
import sys, re
for d in sys.argv[1:]:
    t = open(d + "/out.log").read()
    p = {m.group(1): m.group(2).split() for m in re.finditer(r"^PROF (\w+) (.*)$", t, re.M)}
    g = lambda k: int(p[k][0])
    tot = g("total")
    fr = [("setup's floating-point programs", g("front_fp")), ("setup's integer part", g("front_int")), ("binner", g("front_bin")), ("slots", g("front_slots")),
          ("setup idle (waiting for the TA front end's triangles)", g("front_other"))]
    front = sum(v for _, v in fr)
    dr = [("pixel rows, two pixels a clock", g("row2")), ("pixel rows, one pixel", g("row1")), ("quad rows without a pixel (for the texture's LOD)", g("row0")),
          ("the walker over quads with nothing out", g("walk")), ("stalled: the lanes' credit", g("stall_cred_lane")), ("stalled: the texture unit's credit", g("stall_cred_tex")),
          ("stalled: the texture queue full", g("stall_tex")), ("waiting for record words", g("idle_fetch")), ("waiting for a record's prep (volumes: their load)", g("idle_prep")),
          ("waiting for a state slot", g("idle_slot")), ("state snapshots", g("idle_snap")), ("waiting for a tile buffer", g("idle_buf")),
          ("other idle", g("idle_other") + g("idle_load") + g("idle_clear") + g("idle_tend") + g("idle_start") + g("idle_end") + g("tail") + g("em2"))]
    draw = tot - front
    print("== %s: %d clocks (%.1f ms at 133 MHz): the front half %d (%.1f ms), the drawing %d (%.1f ms)" % (d.split("/")[-1], tot, tot / 133333.0, front, front / 133333.0, draw, draw / 133333.0))
    print("   drawing, sum of classes %d:" % sum(v for _, v in dr))
    for n, v in sorted(dr, key=lambda x: -x[1]):
        if v * 200 >= draw: print("     %5.1f %%  %8d  %s" % (100.0 * v / draw, v, n))
    print("   front half:")
    for n, v in sorted(fr, key=lambda x: -x[1]): print("     %5.1f %%  %8d  %s" % (100.0 * v / front, v, n))
    for k in ("rec_load_waits", "vol_load_waits", "idle_fetch_by", "rec_stream", "lane_waits", "lane_ops", "vr2_sort_jobs", "vr2_flush_clocks", "quads_covered", "quads_empty", "quads_rejected", "ez_pixels", "ddr_read_beats", "ddr_write_beats", "cache_waits_by", "snapshots"):
        if k in p: print("   %s: %s" % (k, " ".join(p[k])))
