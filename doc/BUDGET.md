# Clock budget of a game frame

> **In this repository:** measurements of Pinedra GPU's GL core on its own titles (Quake II, Descent), kept because
> the shared units' sources and `doc/VR2_RTL.md` cite them for why those units are built as they are. The benches
> and tools it names (`sim/core_ring`, `tools/core/walk_model.py` and others) are the GL repository's. Where a
> SPEC VR2 frame's clocks go is in `doc/VR2_RTL.md` (sections 8 and 12). The build hosts are called A, B and C here,
> and `$PND_WORK` is the folder of work files outside the repository.

Where every clock of a Quake II or Descent frame goes, measured on the
whole core, against the goal of 1024 × 768 at 60 Hz: **1.67 M clocks per
frame** at the 100 MHz design clock. Measured 2026-10-27 at db24b1c; the
texture cache's floor corrected the same day (it counted only the cache's
passes, not the clocks it refuses pairs while it handles misses; see "The
texture cache").

## Method

`sim/core_ring/tb_core_ring.sv +prof` runs a game frame through the whole
core (command ring, vertex fetch, setup, binner, tile renderer) and puts
every clock from the epoch to the fence in exactly one class; the classes
sum to the total. The 19 frames are the rings of `gen_trace_ring.py`
(10 Quake II frames at 1024 × 768 from the 640 × 480 trace, 9 Descent
frames). `sim/core_ring/budget.py` makes the tables.

- **Front half:** from the epoch to the renderer's start. Binning runs
  before the renderer, not beside it. Split by what the setup unit's
  binary32 program unit does: running, blocked by full record slots
  (binner behind), or idle while the integer part waits for vertex words
  or culls.
- **Renderer:** split at the stepper, where pixels are issued. Each clock
  the stepper either issues a quad row (two pixels, one, or none: the
  empty half of a quad, which the texture LOD still needs), issues the
  second emission of a two-stage textured row, steps an empty quad or
  starts a record, is stalled from behind (lane credits or a full
  texture queue), or has nothing to do, split by the sequencer's state.
- **Floors:** the clocks each unit's work for the frame takes at its peak
  rate. No change elsewhere can make the frame shorter than its largest
  floor. The texture cache's floor is its passes plus the clocks it
  refuses a pair while it handles misses: the misses are the frame's own,
  and the cache takes nothing new meanwhile.
- **Texture cache:** every clock again, by whether the cache has a pair to
  take and, if not, by what the renderer does meanwhile.

**The memory model.** The testbench's DDR answers reads after 14 clocks
and refuses a command or write beat on a random 25 % of clocks; probe 1
measured 13 to 14 clocks and about 98 % acceptance on the device. Checked
two ways:

- The renderer's clocks for the seven golden scenes on the device (seed 3,
  `out/device/20261027-111741`) against the testbench: within −3.7 to
  +6.0 % per scene, 503,137 against 503,060 summed (−0.02 %). With 2 %
  waitrequest the testbench is 0 to 7 % faster than the device.
- All 19 frames again with 2 % waitrequest: the heavy frames change by at
  most 0.6 %; only the two light Quake II frames, which wait on the tile
  write-out, gain 9 to 12 %.

The scenes are small and put little load on the port. The game frames
themselves on the device (2026-10-29, F at seed 4,
`out/device/20261029-080732`): `tools/core/pack_ring_frame.py` puts a
frame's ring three times into one session, as `+frames=3` does, and
`tools/core/run_ring.py` times the fences from the MiSTer's CPU, which
watches the fence word from the store that starts the session.

- All 19 frames bit-exact, all three times.
- The period between the last two fences is within −0.8 to +0.2 % of the
  testbench's (`+frames=3`) for the 17 heavy frames, the device faster on
  15 of them; Quake II 620: 2,941,150 clocks against 2,957,780.
- The two light Quake II frames, which wait on the tile write-out, are 11
  and 15 % shorter on the device (as with 2 % waitrequest above): the
  testbench's 25 % refusals cost writes more than the port does.
- The first fence comes −2.1 to +1.8 % from the testbench's for the heavy
  frames (the device's start includes up to 4,096 clocks until the
  command processor polls the tail).

So the testbench's memory model holds under game traffic, slightly on the
slow side. The steady state is not the `+frames=2` period, though: the
third frame's period is 0.2 to 1.8 % longer than the second's in the
testbench, and the device agrees with the third (Descent 7000: 1,656,840
clocks, 60.4 fps, where `+frames=2` gave 1,639,925).

## Every frame

Clocks in millions. "Rows" are quad rows issued, "second stage" the
second emission of two-stage rows (Quake II's lightmaps). The floors are
the stepper's rows without empty quads, the texture cache's passes and
the clocks it refuses pairs after misses, the
busier lane's pixels plus the resolve's reads, and the DDR port: the
frame's own traffic at probe 1's rates, after the analog scanout's fixed
share.

| Frame | Total | fps | Front half | Rows | Second stage | Empty quads | Stalls | Record fetch | State changes | Clears | Other | Floor rows | Floor texture | Floor lanes | Floor DDR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Q2 100 | 3.45 | 29.0 | 0.47 | 0.72 | 0.63 | 0.61 | 0.23 | 0.28 | 0.51 | — | — | 1.34 | 2.28 | 1.06 | 1.16 |
| Q2 150 | 3.97 | 25.2 | 0.67 | 0.79 | 0.68 | 0.65 | 0.26 | 0.37 | 0.55 | — | — | 1.47 | 2.49 | 1.13 | 1.31 |
| Q2 250 | 3.76 | 26.6 | 0.51 | 0.79 | 0.65 | 0.71 | 0.29 | 0.30 | 0.51 | — | — | 1.44 | 2.48 | 1.13 | 1.24 |
| Q2 400 | 3.25 | 30.7 | 0.37 | 0.75 | 0.73 | 0.50 | 0.21 | 0.20 | 0.49 | — | — | 1.48 | 2.31 | 1.11 | 1.04 |
| Q2 500 | 4.44 | 22.5 | 0.80 | 1.10 | 0.62 | 0.67 | 0.40 | 0.33 | 0.50 | — | — | 1.73 | 2.77 | 1.43 | 1.41 |
| Q2 620 | 4.84 | 20.7 | 0.90 | 1.14 | 0.61 | 0.86 | 0.37 | 0.48 | 0.47 | — | — | 1.75 | 2.83 | 1.46 | 1.55 |
| Q2 664 | 4.29 | 23.3 | 0.80 | 0.84 | 0.71 | 0.58 | 0.38 | 0.41 | 0.57 | — | — | 1.55 | 2.81 | 1.16 | 1.43 |
| Q2 750 | 3.87 | 25.9 | 0.45 | 1.22 | 0.66 | 0.67 | 0.28 | 0.23 | 0.36 | — | — | 1.88 | 2.66 | 1.56 | 1.12 |
| Q2 1500 | 1.01 | 98.5 | 0.20 | 0.09 | — | 0.10 | 0.02 | 0.19 | 0.05 | — | 0.37 | 0.09 | 0.22 | 0.47 | 0.50 |
| Q2 2500 | 0.93 | 107.9 | 0.25 | 0.02 | — | 0.03 | 0.01 | 0.17 | 0.02 | — | 0.43 | 0.02 | 0.06 | 0.41 | 0.45 |
| D1 2500 | 4.06 | 24.6 | 0.12 | 1.55 | — | 0.51 | 0.46 | 0.15 | 0.53 | 0.74 | — | 1.55 | 2.49 | 1.28 | 0.96 |
| D1 3500 | 3.05 | 32.8 | 0.08 | 1.01 | — | 0.34 | 0.25 | 0.13 | 0.51 | 0.74 | — | 1.01 | 1.63 | 1.11 | 0.76 |
| D1 4705 | 3.85 | 26.0 | 0.11 | 1.15 | — | 0.77 | 0.23 | 0.18 | 0.66 | 0.74 | — | 1.15 | 1.90 | 1.24 | 0.96 |
| D1 6000 | 3.06 | 32.7 | 0.08 | 1.30 | — | 0.45 | 0.06 | 0.08 | 0.35 | 0.74 | — | 1.30 | 1.58 | 1.43 | 0.67 |
| D1 7000 | 2.90 | 34.5 | 0.07 | 1.04 | — | 0.38 | 0.08 | 0.14 | 0.45 | 0.74 | — | 1.04 | 1.40 | 1.13 | 0.71 |
| D1 8000 | 3.37 | 29.7 | 0.09 | 1.25 | — | 0.74 | 0.04 | 0.14 | 0.36 | 0.74 | — | 1.25 | 1.52 | 1.28 | 0.74 |
| D1 9000 | 3.87 | 25.8 | 0.10 | 1.14 | — | 0.78 | 0.25 | 0.18 | 0.67 | 0.74 | — | 1.14 | 1.95 | 1.21 | 0.97 |
| D1 9500 | 4.15 | 24.1 | 0.13 | 1.02 | — | 0.81 | 0.21 | 0.51 | 0.72 | 0.74 | — | 1.02 | 1.69 | 1.09 | 1.12 |
| d1_8000 | 3.55 | 28.2 | 0.11 | 1.16 | — | 0.40 | 0.47 | 0.15 | 0.51 | 0.74 | — | 1.16 | 2.07 | 1.24 | 0.89 |

The light Quake II frames (1500, 2500) already run at about 100 fps; their
"other" is the tile write-out (393,216 beats per frame, the last one alone
at the frame's end) and the testbench's pessimistic write acceptance.
(Correction, 2026-10-29: these two frames were light because the driver
model's texture heap had run out and none of their world was drawn; see
"Q2 1500 and 2500 corrected" below. The rows above are of those frames.)

## Two frames in detail

| Class | Quake II 620 | Descent 2500 |
|---|---:|---:|
| **Front half (before the renderer)** | **0.90** | **0.12** |
|   setup program unit running | 0.71 | 0.07 |
|   setup integer part (vertex words, culling) | 0.15 | 0.00 |
|   setup blocked: binner behind | 0.03 | 0.04 |
|   binner draining, tile table | 0.01 | 0.01 |
| **Renderer: a quad row issued** | **1.75** | **1.55** |
|   row with two pixels | 1.04 | 1.50 |
|   row with one pixel | 0.07 | 0.03 |
|   row with none (texture LOD) | 0.04 | 0.02 |
|   second stage of a two-stage row | 0.61 | — |
| **Renderer: nothing issued, walker or stepper busy** | **0.86** | **0.51** |
|   empty quads (732 k and 464 k), record starts | 0.86 | 0.51 |
| **Renderer: stalled from behind** | **0.37** | **0.46** |
|   lane credits (the texture queue never filled) | 0.37 | 0.46 |
| **Renderer: walker and stepper idle** | **0.94** | **1.42** |
|   record fetch | 0.47 | 0.15 |
|   state change: waiting for the other slot to empty | 0.32 | 0.35 |
|   state change: snapshot and level bases | 0.15 | 0.18 |
|   clears (one sweep per tile) | — | 0.74 |
| **Total** | **4.84 (20.7 fps)** | **4.06 (24.6 fps)** |

| Floor | Quake II 620 | Descent 2500 |
|---|---:|---:|
| front half: setup program unit (about 150 clocks per triangle) | 0.71 | 0.07 |
| stepper: rows and empty quads | 2.48 | 2.01 |
| stepper: rows only | 1.75 | 1.55 |
| texture cache: passes | 1.68 | 1.53 |
| texture cache: passes and the clocks it refuses a pair (misses) | 2.83 | 2.49 |
| lanes: the busier lane's pixels and 393 k resolve reads | 1.46 | 1.28 |
| DDR port: 1.32 M beats read, 0.60 M written; 0.96 M and 0.43 M | 1.55 | 0.96 |
| write-out | 0.39 | 0.39 |

Quake II 620: 7,305 triangles (2,542 culled), 17,189 tile references,
3,965 state snapshots, 2.14 M pixels. Descent 2500: 477 triangles,
10,435 tile references, 5,418 snapshots, 1.77 M pixels.

## What it says

1. **Most of a heavy frame issues no pixels.** Rows (both stages) are 25
   to 49 % of a heavy frame; 51 to 75 % is the front half, empty quads,
   stalls, record fetch, state changes and clears. Averages over the heavy
   frames:

   | | Quake II (8 frames, 3.98 M) | Descent (9 frames, 3.54 M) |
   |---|---:|---:|
   | front half | 0.62 (16 %) | 0.10 (3 %) |
   | rows | 0.92 (23 %) | 1.18 (33 %) |
   | second stage | 0.66 (17 %) | — |
   | empty quads, record starts | 0.66 (16 %) | 0.57 (16 %) |
   | stalls | 0.30 (8 %) | 0.23 (6 %) |
   | record fetch | 0.33 (8 %) | 0.19 (5 %) |
   | state changes | 0.49 (12 %) | 0.53 (15 %) |
   | clears | — | 0.74 (21 %) |

2. **With all of that hidden, the floors decide, and the largest is the
   texture cache.** It refuses pairs while it handles its misses, 0.82 to
   1.33 M clocks in a heavy Quake II frame and 0.28 to 0.96 M in Descent
   (22 to 41 clocks per miss). That puts its floor at 2.28 to 2.83 M in
   every heavy Quake II frame (35 to 44 fps) and above 1.67 M in five of
   the nine Descent frames (40 to 59 fps); Descent 3500, 6000, 7000 and
   8000 would run at 61 to 71 fps. The first version of this page counted
   only the cache's passes and concluded that A to F bring every Descent
   frame and most Quake II frames under 1.67 M; they do not, as long as the
   cache refuses that many pairs.
3. **Without the refused clocks, the next floors are close together.** The
   stepper's rows are the largest in every Quake II frame, the lanes in
   most Descent frames: all nine Descent frames would run at 65 to 90 fps,
   five of the eight heavy Quake II frames at 65 to 75 fps, and Quake II
   500, 620 and 750 at 58, 57 and 53 fps. Those three need more than one
   row per clock: their second stage alone is 0.61 to 0.66 M clocks. The
   texture cache's passes are one per row, within 4 % of the rows; the
   lanes lose 0.39 M clocks a
   frame to the resolve's reads; the DDR port needs up to 1.55 M clocks
   (Quake II 620: 0.81 M beats of records and snapshots, 0.42 M of
   texture fills, 0.39 M of write-out, 0.21 M of binning, 0.09 M of
   vertices). With both stages in one clock, Quake II 620 would meet the
   lanes at 1.46 M and the DDR port at 1.55 M.
4. **Descent's clears cost 0.74 M on every frame.** Descent clears color,
   then depth, before drawing. The first whole-tile clear folds into the
   tile's start value; the second runs a read-modify-write sweep of every
   tile (about 960 clocks each). Quake II clears only depth, once, and
   pays nothing.
5. **The front half is the setup program unit.** Its binary32 program
   takes about 150 clocks per surviving triangle (about 190 for the whole
   front half per surviving triangle in Quake II, with the integer part
   and the culled triangles); vertex fetch and the binner never hold it
   up. In Quake II it is 0.37 to 0.90 M a frame, serial before the
   renderer.

## The texture cache

Measured 2026-10-27 at c1c0b02 (after A and B), every clock once: either
the cache has a pair of pixels to take (a pass, or a pair it refuses
while it handles misses) or it has none, and then what the renderer does
meanwhile. Millions of clocks:

| | Quake II (8 heavy frames) | Descent (9 frames) |
|---|---:|---:|
| **busy** | **2.29 to 2.85** | **1.42 to 2.52** |
|   passes | 1.29 to 1.84 | 0.99 to 1.53 |
|   pair refused: miss steps running | 0.29 to 0.49 | 0.09 to 0.32 |
|   pair refused: every miss entry taken | 0.20 to 0.31 | 0.08 to 0.27 |
|   pair refused: other (lookups issued again, miss entry reads) | 0.34 to 0.53 | 0.12 to 0.40 |
| **no pair to take** | **0.82 to 1.73** | **0.48 to 1.52** |
|   front half | 0.37 to 0.90 | 0.07 to 0.13 |
|   record fetch, record setup | 0.18 to 0.39 | 0.14 to 0.64 |
|   state change: waiting for a slot | 0.05 to 0.11 | 0.05 to 0.10 |
|   state change: snapshot, level bases | 0.10 to 0.12 | 0.14 to 0.41 |
|   rows issued (the pipeline filling), empty quads | 0.11 to 0.21 | 0.09 to 0.25 |

(`tex_cache.sv` is non-blocking: four miss entries, eight lines in the
fill table, four reads out. A miss stops the lookups while the miss steps
give its lines their ways, one line at a time, and drops the lookups
behind it, which are issued again.)

What it means for the changes below:

- **The cache's refused pairs are the largest single item** after A and
  B, and they cap the frame however well the rest is fed (change H).
- **State changes (C) are mostly not lost.** While the sequencer waits for
  a slot, the old slot's pixels sit in the texture unit's queue, not in
  the lanes; the cache and the lanes work through them, and the cache is
  without a pair for only 0.05 to 0.11 M of those clocks. More slots would
  turn the wait into credit stalls. What is lost is the snapshot read and
  the level bases after the wait (0.10 to 0.41 M), so C becomes the
  snapshot read during the wait and fewer level-base clocks; four slots
  are not worth their area. (Corrected 2026-11-03, K below: once records
  and snapshots reached the sequencer faster, four slots took 4.5 to 10 %
  off the frames, for about 100 ALMs.)
- **The front half (D) and record fetch (E)** leave the cache without a
  pair for about the clocks their classes hold.

## The changes, by what they buy

Upper bounds per heavy frame, in millions of clocks: each class is the
clocks it holds now; removing it can shift some of them to another class
(a denser issue stream stalls more on the lanes). Measure after each.

| Change | Quake II | Descent | Cost |
|---|---:|---:|---|
| A. A second clear before the tile's first pixel folds into the start value too | 0 | 0.74 | small: the sequencer |
| B. Rows start at the triangle's left edge (empty quads skipped, as the right end already is) | 0.50 to 0.86 | 0.34 to 0.81 | moderate: the walker |
| C. State changes: more state slots, or the snapshot read ahead of its slot (corrected: the cache is without a pair for only part of them) | 0.15 to 0.23 | 0.19 to 0.49 | read-ahead small. Done: four slots, about 100 ALMs, once records came faster (K below) |
| D. The front half beside the renderer (bin frame N+1 while frame N renders: two bin heaps) | 0.37 to 0.90 | 0.07 to 0.13 | SPEC change (fences, texture copy-on-write); or a second program unit. Done: the command processor, two heap halves (see below) |
| E. Records read ahead of the walker | 0.20 to 0.48 | 0.08 to 0.51 | small to moderate. Done: a record reader, snapshots read at the header (see below) |
| F. Fewer lane stalls (the resolve's reads, more credits) | 0.21 to 0.40 | 0.04 to 0.47 | depends on the cause. Done: most were the texture path's; the resolve's part removed (see below) |
| G. Both texture stages in one clock (two rows' worth of dividers and cache passes) | 0.61 to 0.73 | 0 | large: the texture path twice |
| H. The texture cache refuses fewer pairs after misses (lookups beside the miss steps, more miss entries, or the tags looked up before the queue so fills start early) | 0.82 to 1.33 | 0.28 to 0.96 | moderate to large: the cache |
| I. The texture cache in order: the tags looked up before a queue, fills started at once, texels read at the queue's head (H's third way; measured after F) | 0.20 to 0.33 | 0.08 to 0.26 | done: the chip 1,388 ALMs smaller (87 %) |
| J. Early depth rejection (SPEC P4, §9.10.8): quads whose pixels all fail the depth test as it stands leave before the stepper emits them (measured after I) | 0.13 to 0.60 | 0 | done: a depth copy beside the lanes (8 M10K), the chip 313 ALMs larger (88 %) |

A to F are overhead; together they are 51 to 75 % of each heavy frame.
With them gone the texture cache's refused pairs still keep every heavy
Quake II frame and five Descent frames above 1.67 M; H brings its floor
back to its passes, and then A to F bring every Descent frame and most
Quake II frames under 1.67 M. G is needed only for the heaviest Quake II
frames, and then the lanes and the DDR port are the next limits. The chip is at 89 % of its ALMs after H,
so D with a second program unit and G compete for the little space left.

## Changes made

**A (2026-10-27): a clear of the whole tile merges into the start value
while the tile holds nothing else.** The renderer keeps a flag per tile:
set when the tile starts from its start value (no framebuffer load), cleared
by its first triangle and by any sweep. A clear that covers the tile while
the flag is set merges into the buffer's start value in two clocks. All 768
of each Descent frame's depth clears merge, none sweeps; the Quake II
frames are unchanged to the clock. The golden scene `clear_sequence`
covers merges and the clears that must still sweep (in part, or after
triangles).

| Frame | Before | After | |
|---|---:|---:|---:|
| D1 2500 | 4.06 M (24.6 fps) | 3.38 M (29.6 fps) | −16.7 % |
| D1 3500 | 3.05 M (32.8 fps) | 2.36 M (42.4 fps) | −22.5 % |
| D1 4705 | 3.85 M (26.0 fps) | 3.17 M (31.6 fps) | −17.7 % |
| D1 6000 | 3.06 M (32.7 fps) | 2.35 M (42.6 fps) | −23.3 % |
| D1 7000 | 2.90 M (34.5 fps) | 2.21 M (45.2 fps) | −23.7 % |
| D1 8000 | 3.37 M (29.7 fps) | 2.67 M (37.5 fps) | −20.9 % |
| D1 9000 | 3.87 M (25.8 fps) | 3.19 M (31.4 fps) | −17.6 % |
| D1 9500 | 4.15 M (24.1 fps) | 3.46 M (28.9 fps) | −16.6 % |
| d1_8000 | 3.55 M (28.2 fps) | 2.87 M (34.8 fps) | −19.2 % |

**B (2026-10-27): rows outside the triangle end with their first quad.**
The rejected quads left of the triangle turned out to lie mostly on rows
the triangle misses altogether: a large triangle's bounding box covers
whole tiles of which it touches a corner (binning is by bounding box,
§9.4). The walker steps, per edge, the edge's largest value over the row
and ends a row with its first quad when the row lies outside one edge,
the whole record when that edge does not rise downwards (`TIMING.md`
§3.4). Empty quads per heavy frame: 0.31 to 0.74 M -> 0.05 to 0.21 M; the
walker/stepper class "empty quads, record starts" fell by 0.24 to 0.62 M.
About half of that reappears elsewhere: the walker now finishes records
faster than the sequencer fetches the next one (record fetch +0.05 to
+0.18 M), and state changes and lane credits stall more (C, E and F were
hidden behind the empty quads).

The change as first planned, rows that begin below the start of the row
above, was built as well: 0.3 to 1.3 % alone, 0.1 to 0.5 % on top of
this one, so it was dropped (`TIMING.md` §3.4).

| Frame | Before (after A) | After | |
|---|---:|---:|---:|
| D1 2500 | 3.38 M (29.6 fps) | 3.17 M (31.6 fps) | −6.4 % |
| D1 3500 | 2.36 M (42.4 fps) | 2.23 M (44.9 fps) | −5.6 % |
| D1 4705 | 3.17 M (31.6 fps) | 2.90 M (34.5 fps) | −8.5 % |
| D1 6000 | 2.35 M (42.6 fps) | 2.07 M (48.3 fps) | −11.7 % |
| D1 7000 | 2.21 M (45.2 fps) | 2.08 M (48.0 fps) | −6.0 % |
| D1 8000 | 2.67 M (37.5 fps) | 2.27 M (44.0 fps) | −14.9 % |
| D1 9000 | 3.19 M (31.4 fps) | 2.92 M (34.3 fps) | −8.4 % |
| D1 9500 | 3.46 M (28.9 fps) | 3.24 M (30.9 fps) | −6.4 % |
| d1_8000 | 2.87 M (34.8 fps) | 2.74 M (36.5 fps) | −4.5 % |
| Q2 100 | 3.45 M (29.0 fps) | 3.29 M (30.4 fps) | −4.5 % |
| Q2 150 | 3.97 M (25.2 fps) | 3.80 M (26.3 fps) | −4.1 % |
| Q2 250 | 3.76 M (26.6 fps) | 3.56 M (28.1 fps) | −5.2 % |
| Q2 400 | 3.25 M (30.7 fps) | 3.15 M (31.8 fps) | −3.3 % |
| Q2 500 | 4.44 M (22.5 fps) | 4.27 M (23.4 fps) | −3.8 % |
| Q2 620 | 4.84 M (20.7 fps) | 4.59 M (21.8 fps) | −5.1 % |
| Q2 664 | 4.29 M (23.3 fps) | 4.21 M (23.8 fps) | −1.9 % |
| Q2 750 | 3.87 M (25.9 fps) | 3.71 M (27.0 fps) | −4.2 % |

The light frames Q2 1500 and 2500 move by −2.1 % and 0.

**C (2026-10-28): the snapshot read before the slot wait, fewer
level-base clocks.** A record with a new state reads its snapshot at once
into the sequencer's copy and only then waits for the other slot; once
the slot is free, the level bases take one clock per level up to the last
level either stage uses (before: two clocks for each of 12 levels). The
cache is without a pair during snapshots for 0.03 to 0.23 M instead of
0.10 to 0.41 M per heavy frame; the slot waits are unchanged (more slots
were not built, see "The texture cache").

| Frame | Before (after B) | After | |
|---|---:|---:|---:|
| D1 2500 | 3.17 M (31.6 fps) | 3.09 M (32.4 fps) | −2.5 % |
| D1 3500 | 2.23 M (44.9 fps) | 2.15 M (46.5 fps) | −3.6 % |
| D1 4705 | 2.90 M (34.5 fps) | 2.77 M (36.2 fps) | −4.7 % |
| D1 6000 | 2.07 M (48.3 fps) | 2.01 M (49.7 fps) | −2.8 % |
| D1 7000 | 2.08 M (48.0 fps) | 1.99 M (50.2 fps) | −4.4 % |
| D1 8000 | 2.27 M (44.0 fps) | 2.20 M (45.6 fps) | −3.3 % |
| D1 9000 | 2.92 M (34.3 fps) | 2.78 M (35.9 fps) | −4.6 % |
| D1 9500 | 3.24 M (30.9 fps) | 3.08 M (32.5 fps) | −5.0 % |
| d1_8000 | 2.74 M (36.5 fps) | 2.66 M (37.5 fps) | −2.8 % |
| Q2 100 | 3.29 M (30.4 fps) | 3.24 M (30.8 fps) | −1.5 % |
| Q2 150 | 3.80 M (26.3 fps) | 3.74 M (26.7 fps) | −1.6 % |
| Q2 250 | 3.56 M (28.1 fps) | 3.50 M (28.5 fps) | −1.6 % |
| Q2 400 | 3.15 M (31.8 fps) | 3.09 M (32.4 fps) | −1.9 % |
| Q2 500 | 4.27 M (23.4 fps) | 4.20 M (23.8 fps) | −1.6 % |
| Q2 620 | 4.59 M (21.8 fps) | 4.52 M (22.1 fps) | −1.5 % |
| Q2 664 | 4.21 M (23.8 fps) | 4.14 M (24.1 fps) | −1.6 % |
| Q2 750 | 3.71 M (27.0 fps) | 3.64 M (27.5 fps) | −1.9 % |

The light frames Q2 1500 and 2500 move by −0.4 % and −0.1 %.

**H (2026-10-28): lines being filled are in the tags, sixteen miss
entries.** Most of the pairs the cache refused came from pairs that
missed on a line already being filled (Quake II 620: 107,000 miss
decisions, 52,000 lines allocated); each still took the miss steps and
dropped the lookups behind it. An allocation now writes the line into
the tags marked pending with its fill slot; a pair whose taps all hit,
some on pending lines, takes a miss entry at once and the lookups behind
it go on. That alone gave −0.8 to −4.7 % and made the four miss entries
the limit; an entry now waits for a mask of fill slots and keeps its read
addresses in a small RAM, so sixteen cost 1,074 ALMs more than the four
did before in the block's probe (`TIMING.md` §3.6); the whole core needs
1,536 more on average (37,601, 90 %), 1,335 after the closure that
followed (37,400, 89 %; `TIMING_LOG.md`). Refused pairs per heavy frame: 0.29
to 1.33 M -> 0.13 to 0.62 M.

| Frame | Before (after C) | After | |
|---|---:|---:|---:|
| D1 2500 | 3.09 M (32.4 fps) | 2.66 M (37.5 fps) | −13.7 % |
| D1 3500 | 2.15 M (46.5 fps) | 1.88 M (53.2 fps) | −12.6 % |
| D1 4705 | 2.77 M (36.2 fps) | 2.46 M (40.7 fps) | −11.0 % |
| D1 6000 | 2.01 M (49.7 fps) | 1.93 M (51.9 fps) | −4.3 % |
| D1 7000 | 1.99 M (50.2 fps) | 1.87 M (53.5 fps) | −6.1 % |
| D1 8000 | 2.20 M (45.6 fps) | 2.11 M (47.4 fps) | −3.8 % |
| D1 9000 | 2.78 M (35.9 fps) | 2.45 M (40.8 fps) | −12.0 % |
| D1 9500 | 3.08 M (32.5 fps) | 2.81 M (35.6 fps) | −8.7 % |
| d1_8000 | 2.66 M (37.5 fps) | 2.24 M (44.6 fps) | −16.0 % |
| Q2 100 | 3.24 M (30.8 fps) | 2.83 M (35.3 fps) | −12.8 % |
| Q2 150 | 3.74 M (26.7 fps) | 3.31 M (30.2 fps) | −11.6 % |
| Q2 250 | 3.50 M (28.5 fps) | 3.05 M (32.8 fps) | −12.9 % |
| Q2 400 | 3.09 M (32.4 fps) | 2.71 M (36.9 fps) | −12.3 % |
| Q2 500 | 4.20 M (23.8 fps) | 3.74 M (26.8 fps) | −11.1 % |
| Q2 620 | 4.52 M (22.1 fps) | 4.09 M (24.5 fps) | −9.5 % |
| Q2 664 | 4.14 M (24.1 fps) | 3.58 M (27.9 fps) | −13.5 % |
| Q2 750 | 3.64 M (27.5 fps) | 3.30 M (30.3 fps) | −9.2 % |

The light frames Q2 1500 and 2500 move by −3.0 % and −0.8 %.

**D (2026-10-28): the next frame is binned while one renders (SPEC §4.3,
D19).** `FRAME_END` no longer waits for its frame: the command processor
starts the renderer and goes on with the next frame's packets, into the
other half of the bin heap; the next `FRAME_END` waits for the frame
before. A fence behind a rendering frame waits in a queue of four and is
written when the frame is done. The host side needed nothing new: §4.4
already keeps a frame's data until its fence, and the copy-on-write rule
now names the frame before the current one. No second program unit: the
front half is hidden whole, not halved. Measured with each frame twice in
one session (`+frames=2`): the clocks between the two fences, against the
frame alone from the epoch to its fence. The front half overlaps the
render completely: the period is the render alone plus 0.7 to 1.8 %, the
DDR port the two share. Overlapping them also overran the DDR arbiter's
16 read tags (the vertex fetch keeps up to 14 reads out): beats went to
the wrong master and the frame hung. The arbiter now holds 32 tags and
makes the masters wait at 30.

| Frame | Alone (after H) | Frames in flight | |
|---|---:|---:|---:|
| D1 2500 | 2.66 M (37.5 fps) | 2.57 M (38.9 fps) | −3.5 % |
| D1 3500 | 1.88 M (53.2 fps) | 1.80 M (55.5 fps) | −4.0 % |
| D1 4705 | 2.46 M (40.6 fps) | 2.38 M (42.0 fps) | −3.3 % |
| D1 6000 | 1.93 M (51.9 fps) | 1.85 M (53.9 fps) | −3.7 % |
| D1 7000 | 1.87 M (53.5 fps) | 1.80 M (55.5 fps) | −3.6 % |
| D1 8000 | 2.11 M (47.4 fps) | 2.03 M (49.2 fps) | −3.7 % |
| D1 9000 | 2.45 M (40.8 fps) | 2.37 M (42.2 fps) | −3.3 % |
| D1 9500 | 2.81 M (35.6 fps) | 2.74 M (36.5 fps) | −2.5 % |
| d1_8000 | 2.24 M (44.6 fps) | 2.14 M (46.7 fps) | −4.5 % |
| Q2 100 | 2.83 M (35.3 fps) | 2.40 M (41.6 fps) | −15.0 % |
| Q2 150 | 3.31 M (30.2 fps) | 2.65 M (37.7 fps) | −19.9 % |
| Q2 250 | 3.05 M (32.8 fps) | 2.59 M (38.6 fps) | −15.0 % |
| Q2 400 | 2.71 M (36.9 fps) | 2.36 M (42.3 fps) | −12.7 % |
| Q2 500 | 3.74 M (26.8 fps) | 2.98 M (33.5 fps) | −20.2 % |
| Q2 620 | 4.09 M (24.5 fps) | 3.24 M (30.9 fps) | −20.7 % |
| Q2 664 | 3.58 M (27.9 fps) | 2.82 M (35.4 fps) | −21.2 % |
| Q2 750 | 3.30 M (30.3 fps) | 2.91 M (34.4 fps) | −11.9 % |

The light frames Q2 1500 and 2500 go from 0.96 and 0.92 M to 0.76 and
0.67 M (132 and 150 fps). A frame alone takes the same clocks as before to
within 0.2 % (the command processor now polls the control block while the
frame renders). From here on the budget's frame is the period with frames
in flight: the classes of `+prof` still describe a frame alone, whose front
half is now hidden.

**E (2026-10-28): records read ahead.** A record cost the sequencer two
memory latencies and its words, with the walker often idle: the first line,
then the rest once the header gave the length (Quake II 620: 0.64 M clocks,
37 per tile reference). A record reader of its own (`rec_fetch.sv`, a DDR
master) now walks the tile table and the lists and reads each record in one
burst into a 256-word FIFO; the list entry carries the record's length
(`CORE.md` §2). Record fetch fell to 0.24 to 0.27 M in the two frames
measured first, but the reader's reads, queued ahead at the port, made the
state snapshot reads that followed wait longer (Descent 9500: 0.27 -> 0.42
M). So a record with a new state now reads its snapshot as soon as its
header is in, behind its other words: 0.13 M. Two reads out keep the reader
ahead; eight only lengthened that queue. Part of what the sequencer saves
shows up as lane credit stalls and as waits for a free state slot: the
pipeline is busier. 849 ALMs alone, 150.6 MHz. Frame period with frames in
flight:

| Frame | After D | After E | |
|---|---:|---:|---:|
| D1 2500 | 2.57 M (38.9 fps) | 2.48 M (40.2 fps) | −3.3 % |
| D1 3500 | 1.80 M (55.5 fps) | 1.74 M (57.3 fps) | −3.2 % |
| D1 4705 | 2.38 M (42.0 fps) | 2.19 M (45.6 fps) | −7.9 % |
| D1 6000 | 1.85 M (53.9 fps) | 1.81 M (55.1 fps) | −2.2 % |
| D1 7000 | 1.80 M (55.5 fps) | 1.71 M (58.4 fps) | −5.1 % |
| D1 8000 | 2.03 M (49.2 fps) | 1.89 M (52.8 fps) | −6.8 % |
| D1 9000 | 2.37 M (42.2 fps) | 2.20 M (45.4 fps) | −7.2 % |
| D1 9500 | 2.74 M (36.5 fps) | 2.29 M (43.6 fps) | −16.3 % |
| d1_8000 | 2.14 M (46.7 fps) | 2.06 M (48.6 fps) | −3.8 % |
| Q2 100 | 2.40 M (41.6 fps) | 2.23 M (44.8 fps) | −7.1 % |
| Q2 150 | 2.65 M (37.7 fps) | 2.48 M (40.4 fps) | −6.6 % |
| Q2 250 | 2.59 M (38.6 fps) | 2.39 M (41.8 fps) | −7.7 % |
| Q2 400 | 2.36 M (42.3 fps) | 2.24 M (44.6 fps) | −5.1 % |
| Q2 500 | 2.98 M (33.5 fps) | 2.77 M (36.1 fps) | −7.2 % |
| Q2 620 | 3.24 M (30.9 fps) | 2.93 M (34.1 fps) | −9.6 % |
| Q2 664 | 2.82 M (35.4 fps) | 2.61 M (38.3 fps) | −7.6 % |
| Q2 750 | 2.91 M (34.4 fps) | 2.72 M (36.8 fps) | −6.5 % |

The light frames Q2 1500 and 2500 go to 0.71 and 0.62 M (141 and 160 fps).
A frame alone is 2.0 to 14.5 % shorter.

**F (2026-10-28): the resolve yields the lanes to pixels where it costs.**
The stalls on lane credits were thought to be the lanes'. Split by where the
240 credits are when the stepper stalls, they are mostly not: Quake II 620
175 k of 178 k clocks, Descent 2500 285 k of 337 k, with the lane FIFOs
short and the credits held in the texture path, behind the texture cache.
The lanes' own part (Descent: 53 to 56 k clocks) came from the resolve,
which read a finished tile's 512 entries in one run while neither lane took
a pixel. It now takes the lanes' read port when neither lane has a pixel,
and otherwise unless the lanes are behind (32 pixels in a lane FIFO) or the
sequencer waits for the last pixels of a state slot; when something waits
for it, always (`TIMING.md` §3.8). Yielding to every pixel instead helped
Descent as much but cost Quake II up to 0.8 %. In Descent the state-slot
waits shrink too (the lanes retire a slot's last pixels sooner). Frame
period with frames in flight:

| Frame | After E | After F | |
|---|---:|---:|---:|
| D1 2500 | 2.48 M (40.2 fps) | 2.41 M (41.5 fps) | −3.0 % |
| D1 3500 | 1.74 M (57.3 fps) | 1.68 M (59.6 fps) | −3.8 % |
| D1 4705 | 2.19 M (45.6 fps) | 2.15 M (46.5 fps) | −1.8 % |
| D1 6000 | 1.81 M (55.1 fps) | 1.74 M (57.6 fps) | −4.3 % |
| D1 7000 | 1.71 M (58.4 fps) | 1.64 M (61.0 fps) | −4.2 % |
| D1 8000 | 1.89 M (52.8 fps) | 1.79 M (55.9 fps) | −5.5 % |
| D1 9000 | 2.20 M (45.4 fps) | 2.17 M (46.2 fps) | −1.6 % |
| D1 9500 | 2.29 M (43.6 fps) | 2.27 M (44.1 fps) | −1.2 % |
| d1_8000 | 2.06 M (48.6 fps) | 1.99 M (50.2 fps) | −3.3 % |

The Quake II frames move by +0.0 to −0.3 %. Descent 7000 is the first
frame above 60 fps. What remains of the stalls belongs to the texture cache
(the "texture" floor, change H's ground), not to the lanes.

**I (2026-10-29): the texture cache looks up in order and never stops.**
After H the cache still refused pairs 0.47 to 0.74 M clocks a heavy frame:
every missing pair stopped the lookups for the miss steps (four clocks for
one line), dropped the lookups in flight and issued them again (four more),
and its miss entry took a lookup clock to read; when all sixteen entries
waited for fills, pairs were looked up again and again. A fill takes 64
clocks on average from allocation to completion on the shared port, 10 %
over 128 (allowing eight reads out instead of four changed nothing), so
pairs behind a miss had little chance to be served from the lines in.

The cache is now the in-order design of Igehy, Eldridge and Proudfoot
("Prefetching in a Texture Cache Architecture", 1998), without their
reference counts (`TIMING.md` §3.6): the tags are looked up in order, a
missing line takes a way at once and its fill goes out, and the pair goes
into a queue of 256 pairs like a hit; the pair at the queue's head reads
its texels once its lines are in. A way has two slots in the banks, so a
new line never overwrites the old one that pairs ahead of it in the queue
still read; the way is not taken again until its allocating pair has
reached the head. Lookups in flight compare their taps with each
allocation. Nothing stops for a miss but the pair itself, two to three
clocks per missing line.

Quake II 620, one frame, millions of clocks: refused pairs 0.68 → 0.08
(miss steps 0.19 → pairs taking lines 0.08; full miss entries 0.16 and
lookups issued again 0.33 → 0). The cache is busy 1.77 M of the frame, less
than the stepper's floor of 1.96 M (rows, second emissions, empty quads),
so part of what it saved reappears as clocks without a pair to take:
rows issued 0.11 → 0.30, empty quads 0.10 → 0.17, record fetch 0.17 →
0.22; state-slot waits shrink (0.31 → 0.20). Frame period with frames in
flight, here between the second and third fence of `+frames=3`, which is
0.2 to 1.8 % longer than the `+frames=2` period of the tables above (the
device agrees with the third frame, see Method):

| Frame | After F | After I | |
|---|---:|---:|---:|
| Q2 100 | 2.25 M (44.5 fps) | 2.00 M (49.9 fps) | −10.8 % |
| Q2 150 | 2.49 M (40.2 fps) | 2.22 M (45.0 fps) | −10.7 % |
| Q2 250 | 2.41 M (41.5 fps) | 2.15 M (46.4 fps) | −10.6 % |
| Q2 400 | 2.25 M (44.4 fps) | 2.03 M (49.2 fps) | −9.7 % |
| Q2 500 | 2.79 M (35.8 fps) | 2.53 M (39.6 fps) | −9.5 % |
| Q2 620 | 2.96 M (33.8 fps) | 2.70 M (37.0 fps) | −8.6 % |
| Q2 664 | 2.66 M (37.7 fps) | 2.32 M (43.1 fps) | −12.6 % |
| Q2 750 | 2.72 M (36.7 fps) | 2.52 M (39.7 fps) | −7.5 % |
| D1 2500 | 2.43 M (41.1 fps) | 2.17 M (46.1 fps) | −10.8 % |
| D1 3500 | 1.70 M (58.7 fps) | 1.54 M (65.0 fps) | −9.7 % |
| D1 4705 | 2.18 M (45.9 fps) | 1.98 M (50.6 fps) | −9.3 % |
| D1 6000 | 1.75 M (57.2 fps) | 1.66 M (60.1 fps) | −4.9 % |
| D1 7000 | 1.66 M (60.3 fps) | 1.53 M (65.3 fps) | −7.7 % |
| D1 8000 | 1.80 M (55.4 fps) | 1.70 M (58.7 fps) | −5.5 % |
| D1 9000 | 2.19 M (45.6 fps) | 1.97 M (50.8 fps) | −10.2 % |
| D1 9500 | 2.29 M (43.7 fps) | 2.09 M (47.9 fps) | −8.9 % |
| d1_8000 | 2.02 M (49.6 fps) | 1.79 M (56.0 fps) | −11.5 % |

The two light Quake II frames move by −0.5 and −2.3 %. On the device
(seed 3, `TIMING_LOG.md`) the heavy frames' periods are within −1.1 to
+0.3 % of these, and the chip needs 1,388 ALMs fewer (87 %). The cache is no
longer the limit: in Quake II the stepper is (the second texture stage's
emissions alone are 0.61 to 0.71 M, change G), then the state-slot waits
and the record fetch; in Descent the stepper's rows and the slot waits.

**J (2026-10-29): early depth rejection.** SPEC
P4 and §9.10.8 allow the depth test ahead of texturing, and §10 counts
on it for Quake II at 1024 × 768; the RTL never had it. `tb_core_ring
+prof` now tests every pixel of every quad row the stepper emits, in the
states where the depth test decides alone (test on, stencil off or its
dpfail KEEP), twice: against the lanes' depth as it stands (the pixels
in flight not written yet: what a test ahead of the texture unit reads)
and against the depth in order (every pixel emitted before written, the
alpha test and stencil aside). A quad none of whose pixels passes could
leave with all its emissions:

| Frame | Quads rejected | Emissions saved | Period after I | Rejects free | A clock each |
|---|---:|---:|---:|---:|---:|
| Q2 100 | 25.1 % | 331 k (24.7 %) | 2.00 M (49.9 fps) | 1.67 M (59.8 fps) | 1.76 M (56.8 fps) |
| Q2 150 | 29.4 % | 435 k (29.7 %) | 2.22 M (45.0 fps) | 1.79 M (55.9 fps) | 1.90 M (52.5 fps) |
| Q2 250 | 21.9 % | 320 k (22.3 %) | 2.15 M (46.4 fps) | 1.83 M (54.6 fps) | 1.92 M (52.1 fps) |
| Q2 400 | 41.1 % | 600 k (40.6 %) | 2.03 M (49.2 fps) | 1.43 M (69.9 fps) | 1.59 M (63.0 fps) |
| Q2 500 | 13.8 % | 291 k (16.9 %) | 2.53 M (39.6 fps) | 2.24 M (44.7 fps) | 2.31 M (43.2 fps) |
| Q2 620 | 12.8 % | 261 k (14.9 %) | 2.70 M (37.0 fps) | 2.44 M (40.9 fps) | 2.52 M (39.8 fps) |
| Q2 664 | 30.3 % | 471 k (30.5 %) | 2.32 M (43.1 fps) | 1.85 M (54.0 fps) | 1.98 M (50.6 fps) |
| Q2 750 | 7.9 % | 174 k (9.3 %) | 2.52 M (39.7 fps) | 2.35 M (42.6 fps) | 2.39 M (41.8 fps) |
| Q2 1500 | 15.4 % | 14 k (15.4 %) | 0.70 M | 0.69 M | 0.69 M |
| Q2 2500 | 4.5 % | 0.9 k (4.5 %) | 0.62 M | 0.62 M | 0.62 M |

"Rejects free": the period less the emissions saved; "a clock each": a
rejected quad still costs the stepper a clock, as an empty quad does.
The depth as it stands rejects 97.7 to 99.6 % of what the depth in order
does on the heavy frames (87 % on Q2 2500's few), so the test needs no
depth written ahead of the lanes. The rates
agree with the model's (WORKLOADS.md, 640 × 480: frame 620 14.2 %, 400
42.3 % of the quads). Descent rejects nothing (it draws back to front,
up to 102 quads a frame). Q2 500, 620 and 750 draw about 200 k quads,
one screen's worth, with the depth test off (Quake II's full-screen color
blend, by the count) and have the least hidden overdraw, so they stay
near 40 to 45 fps; for them G and the remaining overhead are what is
left.

The walker now does it (`TIMING.md` §3.4, `CORE.md`). A copy of the
tile buffers' depth sits beside the lanes (`depth_copy`, 8 M10K): per
pixel the deepest of its samples and the tile's generation, written three
clocks after each write of a lane's banks. Each record carries one depth
bound, the plane's least depth over the record's box in the tile,
computed from the plane words while the record loads. While the walker
holds a quad it reads the copy for the next quad of the row, and that
quad leaves in one clock without pixels if all four fail against the
bound; a row's or a record's first quad is never rejected. The test runs
for LESS and LEQUAL with the stencil test off or its `sfail` and `dpfail`
both KEEP (SPEC D20: a sample that fails the depth test may have failed
the stencil test first), and stays off for the rest of a tile once a
record that can raise the depth has loaded. The walker rejects 93 to
96 % of the quads the per-record bound rejects in the measurement, 90 to
95 % of what the exact per-sample test does; it misses the row and
record starts.

Quake II 620, one frame, millions of clocks: rows issued 1.75 → 1.52, of
them the second stage 0.61 → 0.50; empty quads and record starts 0.34 →
0.40, since a rejected quad still takes its clock; the stepper's floor
1.96 → 1.79, the texture cache's passes 1.68 → 1.47. Frame period,
`+frames=3`:

| Frame | After I | After J | |
|---|---:|---:|---:|
| Q2 100 | 2.00 M (49.9 fps) | 1.75 M (57.1 fps) | −12.5 % |
| Q2 150 | 2.22 M (45.0 fps) | 1.88 M (53.1 fps) | −15.4 % |
| Q2 250 | 2.15 M (46.4 fps) | 1.90 M (52.5 fps) | −11.6 % |
| Q2 400 | 2.03 M (49.2 fps) | 1.57 M (63.6 fps) | −22.6 % |
| Q2 500 | 2.53 M (39.6 fps) | 2.32 M (43.1 fps) | −8.2 % |
| Q2 620 | 2.70 M (37.0 fps) | 2.51 M (39.8 fps) | −7.0 % |
| Q2 664 | 2.32 M (43.1 fps) | 1.96 M (51.1 fps) | −15.7 % |
| Q2 750 | 2.52 M (39.7 fps) | 2.39 M (41.8 fps) | −4.9 % |
| Q2 1500 | 0.70 M | 0.69 M | −1.4 % |
| Q2 2500 | 0.62 M | 0.62 M | 0.0 % |

The periods are within 0.02 M of the "a clock each" estimate above.
Descent moves by 0 to −0.3 %. On the device (seed 1, `TIMING_LOG.md`)
the heavy frames' periods are within −1.2 to +0.6 % of these: Quake II
400 at 64.1 fps is the first heavy Quake II frame over 60 fps, Quake II
620 at 40.0 fps. What is left in the heavy Quake II frames: the second
texture stage's emissions (0.46 to 0.50 M in 400 and 620, change G), the
empty quads (the rejected ones among them: rejecting a run of quads in
one clock would save up to 0.15 M in 400 and 0.07 M in 620), the record
fetch and the state-slot waits.

**Q2 1500 and 2500 corrected (2026-10-29).** The ARM driver (`driver/`)
rendered these two frames with the world, the driver model without: its
bump-allocated texture heap (96 MB) had run out before frame 1500, so
every upload after that failed and with it every world draw; the frames
held the models, particles and HUD only, which is why they ran at 140 to
190 fps. The model now allocates first fit and frees what a frame gave up
once it has run (the demo needs 14.8 MB at frame 2500), and both frames are
regenerated. All of the light-frame numbers in the tables and sections
above are of the broken frames. The real ones, after J, `+frames=3`:

| Frame | Simulation | Device (seed 1) | |
|---|---:|---:|---:|
| Q2 1500 | 2.011 M (49.7 fps) | 2.005 M (49.9 fps) | −0.3 % |
| Q2 2500 | 1.590 M (62.9 fps) | 1.582 M (63.2 fps) | −0.5 % |

Both are bit-exact in the simulation and on the device. They belong with
the heavy frames: Q2 1500 sits between Q2 250 and 664.

**K (2026-11-03): the sequencer keeps up: records three words a clock,
snapshots read ahead, four state slots.** The walk's empty quads looked
like the next lever (a walker that tests four quads a clock: 3 to 5 % of
the period by the counters `empty_by_place` and `edge_runs_saved`), but
the first step towards it, the stepper taking an empty quad while it still
emits the covered one before (its planes in a second copy, `eorg`), saved
only 0.3 to 2.1 %: in Quake III the walk shrank by 97 k clocks and the
period by 13 k, the rest reappearing as waits for the sequencer. Counted
by cause (`tb_core_ring` PROF `idle_fetch_by`, `rec_stream`), the stepper
waited on the sequencer for 21 to 26 % of every frame, and hardly ever on
the memory (a read latency of 1 clock instead of 14: −1 to −3 %;
no waitrequest: −0.4 to −1.8 %). Quake III frame 945, of 3.39 M clocks:
the record's words in the FIFO and taken one a clock 233 k, the line
padding 52 k, the memory 18 k, a free state slot 342 k, the snapshot read
and the level bases 175 k. The stepper and the texture unit work at the
same rate, one pass a clock, so the texture queue does not bridge the
stepper's gaps.

The changes (`TIMING.md` §3.4, `CORE.md` §3, §4), in order, each period
with three frames in flight against the period before it (the first is
measured but not built, see below):

| | Quake II (10 frames) | Descent (9) | Quake III 945 | Half-Life 700 | Serious Sam 3720 | Warzone 1899 |
|---|---:|---:|---:|---:|---:|---:|
| the stepper takes empty quads during emissions | −1.0 to −2.1 % | −0.3 to +0.1 % | −0.4 % | −0.5 % | −0.4 % | −0.3 % |
| records: padding dropped, three words a clock | −1.2 to −3.3 % | −1.5 to +1.2 % | −2.0 % | −1.9 % | −3.2 % | −4.4 % |
| snapshots read ahead by the record reader | −0.8 to −3.7 % | −2.1 to −10.5 % | −1.3 % | −2.3 % | −2.1 % | −0.2 % |
| four state slots | −6.7 to −9.9 % | −7.7 to +3.7 % | −4.6 % | −4.5 % | −6.1 % | −2.0 % |
| all four against the core before | −12.5 to −16.4 % | −18.6 to +2.1 % | −8.0 % | −8.9 % | −11.4 % | −6.8 % |
| **the last three (built) against the core before** | **−11.3 to −13.8 %** | **−18.5 to +2.2 %** | **−7.5 %** | **−8.5 %** | **−11.2 %** | **−6.2 %** |

The records alone made Descent slower: they reached the state change
before the snapshot read issued at their header was in, which the
read-ahead then removed. Without the first change the four together give
1.1 to 3.0 points less in Quake II and 0.1 to 0.6 elsewhere (the frames of
Half-Life, Serious Sam and Warzone come from a census without
multitexturing, so they understate what it does for them). It is not
built: its second copy of the planes cost 267 ALMs, and with the chip at
90 % three of the four new paths that failed in a sweep of 15 seeds were
its own (the copy into stage A, the walker's row into it, the emission
state into the accumulators); one seed of the 15 met every clock. The
walker's flag for a row's first quad, which replaced the stepper's column
compare there, stays, one copy per plane. Of the paths the four slots made longer, the texture
unit's pass issue read the slot's size and format through a mux of eight;
a quad now carries them through the row FIFO (22 bits, no more M10K).

Descent is now bound by the lanes: with the slot waits gone, the lane
waits rose by 100 to 200 k clocks in every frame, and flight 6000 is 2.1 %
slower than before (lane credit stalls 26 k → 229 k). A lane spends about
1.0 M clocks of such a frame on pixels and 0.39 M on the resolve's reads,
which share its read port. On the device (seed 6 of the fourth sweep; the
11 golden scenes and the 19 game frames bit-exact, HDMI OK) the periods
are within −1.3 to +0.3 % of the simulation's; against the core before
(its simulated periods, which its device runs matched within about 1 %):
Quake II 620 39.8 → 46.1 fps, 400 63.5 → 73.1, 750 41.7 → 47.3, Descent
flight 9500 48.0 → 59.4, 7000 65.3 → 70.3, 6000 60.1 → 59.0.

Area: 37,725 ALMs (the sweep's seeds 37,725 to 38,017, 90 to 91 %; the
core before 37,348 to 37,533): about 400 more, for the record reader, the
sequencer's tables and the texture unit's four slots. The fitter places 40,537 of the chip's
41,910 ALMs (97 %), and the paths that fail are spread over the whole core:
one seed of 18 met every clock (`TIMING_LOG.md` 2026-11-03). The next
change to the core has to bring the area down first. Done 2026-11-04
(`TIMING.md` §3.4): the walker and the stepper trimmed, the same clocks to
the cycle, 36,939 to 37,164 ALMs, 8 seeds of 10 met every clock.

## Quake III's heavy frames at 640 × 480 (2026-11-05)

The device's frame log (`BENCHMARKS.md` 2026-11-05) puts Quake III's census demo at a median of
14.5 ms of the core a frame, with stretches of 19 to 24 ms. Which frames of `q3.trace` they are:
the core's time a frame on the device against the trace's triangles a frame correlates best at an
offset of 32 (0.70; 0.19 without the offset): the trace holds 32 frames before the demo's first.
With it, the simulated renderer (`+frames=3`, the core of 3857ec9, 640 × 480 from the 1024 × 768
trace) matches the device within about 2 % (trace 538 to 541: 11.04, 10.16, 8.81, 7.54 ms against
11.21, 10.33, 9.00, 7.62): the memory the ARM shares costs the core little even in a live game. All
frames bit-exact. Raw: `$PND_WORK/bench/20261105-q3-framelog/sim`.

Single frames (`+prof`), clocks in millions; the renderer's part is what the device's frame
counter holds (the front half overlaps the frame before):

| | 300 (typical) | 90 | 572 | 724 | 680 |
|---|---:|---:|---:|---:|---:|
| the renderer's frame | 1.13 | 2.35 | 2.25 | 2.10 | 1.96 |
| rows: two pixels, one, none | 0.42 | 1.02 | 0.98 | 0.90 | 0.84 |
| the second texture stage | 0.16 | 0.22 | 0.27 | 0.28 | 0.24 |
| empty quads, record starts | 0.19 | 0.48 | 0.41 | 0.45 | 0.40 |
| stalled from behind (texture path credits) | 0.19 | 0.30 | 0.13 | 0.19 | 0.31 |
| idle: record fetch, state changes | 0.16 | 0.33 | 0.12 | 0.26 | 0.18 |
| idle: clears | 0.01 | 0.01 | 0.33 | 0.01 | 0.00 |
| pixels (lane operations) | 0.74 | 1.88 | 1.84 | 1.69 | 1.53 |
| floor: the stepper (rows and empty quads) | 0.71 | 1.58 | 1.57 | 1.52 | 1.38 |

- **The heavy frames are more pixels, not other work:** 2.1 to 2.5 times the typical frame's,
  about six a screen pixel. Every class grows with them; the stepper's floor (1.4 to 1.6 M) is the
  limit, the texture cache's passes (1.2 to 1.4 M) close behind.
- **Where the pixels come from,** by the game's settings on the device: without the dynamic lights
  (`r_dynamiclight 0`, an extra blended pass over every surface a rocket, plasma or explosion
  lights) the census runs at 72.1 fps instead of 69.3, its frames over 16.7 ms 28.1 → 20.5 %, the
  stretch at device frames 644 to 650 19.2 → 15.1 ms. The heaviest stretch (device 529 to 542,
  trace 561 to 574, 21.8 ms) does not change: its frames have a fifth clear and draw the scene
  twice, the second view of the portal the census already showed (`glClipPlane`, `WORKLOADS.md`),
  which Quake III renders over the whole screen before the main view covers it.
- **Change G** (both texture stages in one clock) would save its 0.22 to 0.28 M here, 10 to 12 % of a
  heavy frame; 60 Hz in them needs about −26 %: G and fewer empty quads together, both short of
  area today.
- **Done: the portal view only where its surface is** (`ports/quake3/r_portal_scissor.patch`,
  id's own "OPTIMIZE: restrict the viewport on the mirrored view"): the remote view's scissor is
  the portal surface's window bounds, the projection unchanged. The binner bins nothing outside the
  scissor (SPEC §9.4), and the main view's depth clear then merges in every tile the portal view
  left empty (change A), so the fifth clear's 0.33 M goes too. On the device the stretch at census
  frames 529 to 542 takes the core 15.1 ms instead of 21.8 (two runs each, `$PND_WORK/bench/
  20261105-q3-framelog/perf/fl_pportal*.csv`); in frame 568 the portal's scissor is 201 × 242 of
  640 × 480. The pictures do not change: both builds' census on a PC's GPU (apitrace, EGL
  offscreen), the 14 frames with a portal and six others, every pixel the same.

## Change G's area (2026-11-08)

What both texture stages in one clock would cost, from the fit of core 0.9.0 (`pinedra-sweep/seed13`
on build host A, the released source: 37,270 of 41,910 ALMs, 89 %; 486 of 553 M10K; 88 of 112 DSP blocks).
The stepper already evaluates s0, t0, s1 and t1 at every pixel and emits a two-stage row twice,
once per stage (`quad_planes.sv`), so the stepper's part is small; what doubles is everything after
it. The texture cache reads two pixels' four bilinear texels a clock: eight tag lookups (32 M10K)
and two copies of the data in four banks (56 M10K), one copy per lane. A second pass in the same
clock needs all of that again:

| Part | Today | G adds (estimate) |
|---|---|---|
| perspective dividers: stage 1's s, t (the reciprocal is the pixel's, shared) | 2 × 1,037 ALMs, 11 DSP | ~300 ALMs, 4 DSP |
| stepper: two more output slots | 3,625 ALMs | ~100 ALMs |
| texel addresses (`tex_tap`) | 2 × 566 ALMs | 1,132 ALMs, 4 M10K |
| cache tags, eight more lookups a clock | 32 M10K | 32 M10K |
| cache data, two more copies | 56 M10K | 56 M10K |
| cache control (hits, misses of sixteen taps a clock) | 2,295 ALMs | ~1,100 ALMs (rough) |
| texel decoding | 8 × 62 ALMs | 496 ALMs |
| bilinear filters | 2 × 294 ALMs, 6 DSP each | 588 ALMs, 12 DSP |
| trilinear lerps | 4 × 54 ALMs, 1 DSP each | 216 ALMs, 4 DSP |
| queues and control in `tex_unit` | 1,897 ALMs | ~400 ALMs, ~10 M10K |
| **total** | | **~4,300 to 4,900 ALMs, ~100 M10K, 20 DSP** |

The chip has 4,640 ALMs, 67 M10K and 24 DSP blocks left. **G does not fit**: the memory blocks are
short by about a third, and the ALMs would fill the chip (change K at 90 to 91 % already closed
timing in only one seed of eighteen). Level of detail is not in the table: one `tex_lod` takes a
quad a clock, and a two-stage quad would take two clocks instead of four, so a register stage that
holds stage 1's three pixels suffices.

**A narrower G:** stage 1 with one level only. In the games, a two-stage row's second stage is the
lightmap: Quake III's renderer moves the lightmap into bundle 1 when it collapses a shader's stages
(`CollapseMultitexture`), Quake II's and Half-Life's renderers bind it to the second unit, and
lightmaps have no mipmaps (`GL_LINEAR`). A second texture path for single-level stages only (texel
addresses without the level shift, decoding, bilinear filters, its own small cache, which magnified
lightmaps would hit nearly always) would take stage 1's passes off the main cache; rows whose stage 1
has mipmaps keep today's two passes, and the pixels stay bit-exact either way. Its own cache needs a
miss path into the DDR arbiter, and the texture path is not stallable today (the renderer's credits
bound what is in flight), so a miss there needs either the credits to cover it or a stall that
reaches back to the stepper. Estimate: ~2,500 to 3,000 ALMs, ~15 M10K, 16 DSP. The memory blocks
and DSPs fit; the ALMs would put the chip at 95 to 96 %, so this too needs about 2,000 ALMs found
elsewhere first. The saving is G's: 0.22 to 0.28 M clocks of a heavy Quake III frame, 10 to 12 %,
less if the texture path then holds the stepper up. 60 Hz in those frames needs about −26 %.

## Quake III's heavy frames on core 0.9.0, and deeper buffers (2026-11-08)

The census frames again through the whole core (59075d4, `+prof +frames=1`, 640 × 480 from the
1024 × 768 trace), eighteen this time: the six of 2026-11-05 and twelve the device's frame log
marks as its slowest (device frame + 32). The renderer has not changed since 3857ec9; the counts
differ from 2026-11-05's by under 0.1 %. Every frame bit-exact. Raw:
`$PND_WORK/bench/20261108-q3-prof`. The device's slowest frames do not map one to one: the
offset of 32 holds for stretches, not frames (trace 249 and 609 are under 1 M clocks). The heavy
ones in the trace are 90, 680, 724, 817 and 825 (572 is the portal view the device no longer
draws whole). Their average, millions of clocks: the renderer's frame 2.01; rows 0.80, the second
stage's emissions 0.26, empty quads 0.28, record starts 0.11, stalled on the texture path's credits
0.31, idle on record fetch and state 0.24. The stepper's floor (rows, second stage, empty quads)
is 1.34, the texture cache's passes and the clocks it refuses pairs 1.38.

Both floors are two thirds of the frame; the rest is the two sides waiting for each other: the
stepper stalls while the texture path holds its credits, and the texture path idles while the
stepper walks empty quads or waits for records. **Deeper buffers between them**, in simulation
(no area limits; all eighteen frames bit-exact in every variant):

| Variant | Heavy frames | All eighteen | Memory blocks |
|---|---:|---:|---:|
| v1: credits 496 a lane, lane FIFOs 512 | −0.9 % | −0.6 % | +8 |
| v2: v1, the quad FIFO 512, the cache's row side FIFO 256 and pair queue 512 | −4.1 % | −3.8 % | ~+50 |
| v3: v2 without the quad FIFO | −4.0 % | −3.8 % | +13 (fit, below) |
| v4: only the side FIFO and the pair queue | −2.5 % | −2.6 % | +5 |

The stalls halve (0.31 → 0.15 in the heavy frames), but most of the time reappears in two places:

- **The cache's miss steps.** A pair with a missing line stays at L4 two clocks per line, and the
  lookups behind it wait (`tex_cache.sv`). With the pipeline mostly empty those clocks were hidden;
  with pairs always waiting they show: frame 90's refused clocks 0.16 → 0.27 M (about four per
  miss), 825's 0.24 → 0.43. The texture path's real floor is its passes plus all of them, 1.34 to
  1.68 M in the heavy frames, 1.53 on average: frame 90 sits on the 60 Hz line (1.67) by itself.
- **The state slots.** More pixels in flight keep a slot busy longer: waits for a slot +0.06 M.

With v3 the heavy frames' stepper does 1.78 M of its own work on average (frame minus its stalls)
against the texture path's 1.53. 60 Hz in them needs both sides lower: the stepper's (the second
stage's emissions 0.27, which "half G" would remove: both stages' coordinates in one emission, the
texture unit keeping its two passes; empty quads 0.28; record starts 0.11; record fetch and slot
waits 0.29) and the cache's miss steps (H's "lookups beside the miss steps").

## Half G (2026-11-09)

Both stages' coordinates in one emission: the stepper emits every row once with all ten planes
(`quad_planes` without its two-emission mode), each lane's divider carries four texture coordinates
(`persp_divide` NT 4: two more products on the pixel's reciprocal), and the texture unit takes s0, t0,
s1, t1 per row. Its level of detail stays one `tex_lod`: stage 0's (or a lone stage's) at row 1,
stage 1's of a two-stage quad the clock after, from the held row 0 and row 1's pixel 2 kept in a
register (the clock after a row 1 never brings another row 1). The texture unit still makes two
passes for a two-stage row; what goes is the stepper's second emission. Bit-exact on the golden
scenes and the eighteen census frames, with and without v3. Not in the repository: the change is
`$PND_WORK/bench/20261108-q3-prof/halfg.patch` (against 9a60415).

| | Heavy frames | All eighteen |
|---|---:|---:|
| v3 (deeper buffers) | −4.0 % | −3.8 % |
| half G | −0.7 % | −1.0 % |
| half G and v3 | −5.6 % | −5.7 % |

Alone, half G buys almost nothing: the second emissions (0.26 M in the heavy frames) go, and the
stepper stalls on the texture path's credits instead (0.31 → 0.53 M). With v3's buffers, the heavy
frames average 1.89 M clocks (2.01 on 0.9.0; 60 Hz is 1.67): stalls 0.28, state slot waits 0.15,
record fetch 0.14. The texture path is now the limit: its passes 1.24 M and the clocks the cache
refuses pairs 0.32 M, 1.55 M together (frame 90: 1.71, over the 60 Hz line by itself).

The refused clocks, split by what L4 is doing (heavy frames, M clocks): finding the missing line
0.01, picking a way 0.10 (one clock a line, and waits for a way still busy), allocating it 0.06,
**waiting for a fill slot 0.14**. The last is the DDR: 32 lines between allocation and completion
and 8 reads out, the model's memory giving 14 clocks of latency and refusing a quarter of the clocks,
so in a burst of misses a line takes about eleven clocks of bus. A faster miss sequence (one line a
clock) would save at most the picks and allocations, ~0.1 M; the fill waits need fewer misses (a
larger cache: the data banks are 56 M10K) or fewer bytes a miss.

**Area and timing** (half G and v3, four seeds on build host A, `pinedra-hg-sweep`; against 0.9.0's seed 13):
37,741 to 37,882 ALMs (90 %, +628), 505 M10K (+19), 92 DSP blocks (+4). By block: the two dividers
+598 ALMs, +6 M10K (their attribute delay grows by 72 bits), +4 DSP (twice the estimate above); the
texture unit +235 ALMs (stage 1's LOD registers, the wider input); the stepper +13 (two more slots,
one stage mux fewer); the lane FIFOs +8 M10K and the cache's pair queue +5 (v3; its row side FIFO
deepens within the same blocks). Seed 13 meets every clock, seed 3 misses the HDMI clock by 0.061 ns,
seed 7 the core clock by 0.588 ns (the lanes' depth path first, a new divider shift second, the rest
spread over the core: congestion), and seed 6 does not fit. One of four.

v3 alone is the cheap part: −4.0 % for 13 M10K and a few ALMs (the counters' widths). Half G adds
−1.6 % for 600 ALMs and the closure margin, which at 90 % is gone; it would need room found first,
like the narrow G. The heavy frames' remaining distance to 60 Hz is mostly the texture path's, and
there the fills in miss bursts are the largest part.

## Quake III with 16-bit textures (2026-11-09)

Quake III stores its textures as 32 bits a texel on Pinedra: at `r_texturebits 0`, the default,
ioquake3's GL1 renderer asks for `GL_RGB` and `GL_RGBA` (`tr_image.c`, `Upload32`), which the
driver keeps as RGBA8888. With `r_texturebits 16` it asks for `GL_RGB5` (every alpha 255) and
`GL_RGBA4` (any other), which the driver stores as RGB565 and RGBA4444 (`gl_tex.c`,
`storage_format`, by truncation); lightmaps stay `GL_RGB` either way. A 64-byte line then holds
8 × 4 texels instead of 4 × 4. What-if in simulation: the census trace was captured at the default,
so the driver model stored the textures as the game would ask at 16 (a scratch patch of `_upload`:
an RGBA texture as RGBA4444, an RGB one with mipmaps as RGB565; an RGB one without, the lightmaps
and a few 2D images, as before), the eighteen frames generated again, every run bit-exact against
the model.

| | Heavy frames | All eighteen | Frames over 60 Hz |
|---|---:|---:|---:|
| 0.9.0 | | | 6 |
| 16-bit textures | −11.5 % | −10.3 % | 4 |
| 16-bit, v3 | −14.7 % | −13.0 % | 4 |
| 16-bit, half G | −12.8 % | −12.1 % | 4 |
| 16-bit, half G and v3 | −17.2 % | −16.1 % | 3 |

The cache's misses and fill beats halve (heavy frames: 63,700 → 32,800 lines), its refused
clocks drop from 0.17 to 0.06 M, and the stepper stalls less (0.31 → 0.13). The texture path is
now its passes (1.21 M, two for a two-stage row) and little else; v3 and half G each buy a little
more, half G still not enough for its 600 ALMs. The picture (the model's frames, 32 against 16 bits):
PSNR 35.5 to 44.2 dB in five frames, at most 0.35 % of the pixels more than 16 levels apart (frame
90's explosion: the alpha textures in RGBA4444); side by side, at 3× zoom, hard to tell apart. The
images are in `$PND_WORK/bench/20261108-q3-prof/tex16/`.

**On the device** (`BENCHMARKS.md`, 2026-11-09, the game with `+set r_texturebits 16`): the census
timedemo +10.7 % at 640 × 480 (the core's time a frame −12 %, as the simulation's −10.3 %), +8.8 %
at 1024 × 768, +4.9 % at 1920 × 1080; at 640 × 480 the frames over 16.7 ms 29 → 15 %, the ones the
core holds up 190 → 56 a run.

## The DDR3 the ARM and the core share (2026-11-06)

The core reaches the DE10-Nano's DDR3 through one 64-bit port at 100 MHz; the ARM, Linux and
MiSTer's scaler use the same DDR3 (1 GB, 32 bits at 400 MHz, 3.2 GB/s on paper). What the core's
traffic is, and what each side costs the other. Core 017b5fa, all 19 frames bit-exact again; raw:
`$PND_WORK/bench/20261106-ddr-share`.

**The core's traffic** (`+prof`, the port's beats by master, the analog scanout left out: it reads
74 MB/s at 640 × 480, 31 kHz; fps and MB/s at the `+frames=3` period, about 4 % above a game's
rate, see below):

| Frame | fps | MB read | MB written | MB/s | read data path busy |
|---|---:|---:|---:|---:|---:|
| Q2 620 | 45.9 | 9.72 | 4.84 | 668 | 56 % |
| Q2 664 | 57.6 | 8.09 | 4.60 | 731 | 58 % |
| Q2 500 | 49.2 | 8.67 | 4.60 | 652 | 53 % |
| D1 9500 | 58.8 | 7.61 | 3.47 | 651 | 56 % |
| D1 6000 | 58.8 | 3.34 | 3.33 | 393 | 25 % |
| Q2 620 at 1920 × 1080 | 19.6 | 18.19 | 10.25 | 556 | 44 % |

Over the 19 frames 6.7 to 14.6 MB a frame, 393 to 731 MB/s. At 1920 × 1080 (the same frame,
generated with `--width 1920 --height 1080` from the 640 × 480 trace, so stretched) the records
and snapshots are 1.70 M beats, three quarters of the reads: 2,040 tiles reference the triangles
more often than 768 do. Quake II 620 reads 0.81 M beats of
records and snapshots (two thirds of its reads), 0.31 M of texture fills and 0.09 M of vertices,
and writes 0.39 M of framebuffer and 0.21 M of bins. Depth, stencil and the samples never leave
the chip (D8). On the device the scaler adds its reads for HDMI (1024 × 768 × 4 B at 60 Hz:
189 MB/s).

**Both sides on the device.** `tools/core/pack_ring_frame.py --frames 40` packs a frame forty
times into a session, `tools/core/gpu_loop.py` starts session after session for a given time and
polls the fence from CPU 1 every millisecond, `driver/tools/rambw.c` measures the ARM's own memory
from CPU 0 (64 MB, NEON loads, memset, memcpy, a random chase). The control for rambw is the poller
alone, the GPU idle (the poller costs rambw 3 to 13 % by itself):

| rambw on CPU 0 | GPU idle (poller) | GPU looping Q2 620 | GPU looping Q2 664 |
|---|---:|---:|---:|
| loads | 593 to 600 MB/s | 370 to 377 (−38 %) | 364 (−39 %) |
| stores (memset) | 841 to 847 MB/s | 585 to 595 (−30 %) | 575 to 580 (−32 %) |
| memcpy | 354 to 367 MB/s | 191 to 197 (−47 %) | 193 to 195 (−45 %) |
| a random load in 64 MB | 302 to 305 ns | 478 to 489 (+59 %) | 482 to 491 (+61 %) |

| GPU, frame period within the sessions | Q2 620 | Q2 664 |
|---|---:|---:|
| alone | 44.4 fps | 55.1 fps |
| rambw on CPU 0 (three runs each, within 0.1 %) | 42.5 (−4.3 %) | 52.5 (−4.7 %) |
| memcpy without pause on CPU 0 | 41.8 (−5.9 %) | 51.5 (−6.5 %) |
| memcpy without pause on both CPUs | 41.4 (−6.8 %) | 50.9 (−7.6 %) |

At 1920 × 1080 the GPU alone runs at 19.2 fps (the simulation's `+frames=8` steady state 5.17 M
clocks, 19.3 fps); beside rambw 18.4 (−4.2 %), memcpy on CPU 0 18.2 (−5.4 %), on both CPUs 18.0
(−6.3 %). rambw beside it: loads 342 to 357 MB/s, stores 522 to 569, memcpy 183, a random load 512
to 527 ns, against the same control as above (−40 %, −36 %, −49 %, +72 %); part of that is the
video outputs reading the larger framebuffer, which costs the idle ARM 4 to 17 % by itself (rambw
idle before the frame and after it).

- **The core hardly notices the ARM.** Its reads wait longer, which the texture cache's miss
  entries and the record reader's read-ahead hide; the most the ARM can do costs it 7 to 8 %.
- **The ARM pays for the core's traffic:** a third to a half of its bandwidth and 60 % on every
  load that misses the caches, while the core renders. In a game the core renders only part of
  each frame, but CPU-bound games run their game code beside it (Jedi Academy, Elite Force, Quake III's
  slow frames), so the core's traffic is also a CPU cost, and the records and snapshots are most of
  it.
- **The SDRAM board would not help** (asked 2026-11-06): its 16 bits move a quarter of what the
  64-bit port moves at the same clock, and no large part of the traffic fits it: Quake II 620's
  texture fills alone would keep 16 bits at 100 MHz busy for 1.25 M clocks, three quarters of a
  60 Hz frame, at a rate scattered line fills do not reach. The core is not bound by memory.
- **The `+frames=3` period flatters by about 4 %.** The period between the last two fences is the
  last frame's, which renders with no next frame binned beside it. With `+frames=8` the frames
  before the last take 2.258 to 2.263 M clocks in Quake II 620 (44.2 fps; the last 2.180 M) and
  1.816 to 1.823 M in 664 (54.9 fps; the last 1.743 M), and the device in sessions of forty frames
  agrees with those within 0.3 % (44.4 and 55.1 fps). `run_ring.py` on the device, the frame three
  times, shows the same: 2.249 M, then 2.161 M for the last (46.3 fps, as at change K). A game
  that keeps the core busy runs at the first rate; the `+frames=3` periods in this page are
  comparable with each other, not with a game's frame rate.

**The analog scanout underruns at 1920 × 1080 when the ARM streams memory.** Counted by the core
(`CTRL + 0x40`, `doc/CORE.md` §6), the core loaded again before each size, 31 kHz
(`forced_scandoubler=1`):

| 10 s each | 1024 × 768 | 1920 × 1080 |
|---|---:|---:|
| the GPU alone | 0 | 1 |
| the GPU and rambw (loads, memset, memcpy at full speed) | 0 | 12,433 |
| the GPU and memcpy on both CPUs | 0 | 168 |
| the core's DDR requests waiting (`[31:0]`), alone to with memcpy | 13 to 20 % | 14.5 to 23 % |

The scanout reads the whole source line for each output line, one burst of 64 words in flight: 960
words a line at 1920 wide, 15 bursts in 31.8 µs, so a burst may take 2.1 µs. With the DDR3 that
busy, about a tenth of the lines during rambw's seconds came too late and showed stale contents.
HDMI is not affected (the framework's scaler reads on its own), nor any analog picture at 1024 wide
or less here; a CRT player renders at the analog mode's size (640 wide, a third of these words).
If it matters: more bursts in flight for the scanout, or its reads ahead of the others at the
core's arbiter.

**One pass hung, not explained yet** (the first, Quake II 664 beside rambw on CPU 0, about 6 s in).
The core had taken the session's whole ring (head = tail, epoch 196) and stopped after nine of
its frames; it took no session after that. The fence page held 0x001ebfb9 (2,015,161), a value of
Quake II's fence series after about ten hours: Quake II, started by `tools/record_start.sh` for a
recording, had run on the core until the test loaded it again. It was not alive during the test:
it left 3 s after that load (`record_start.sh`'s wrapper restarted the daemon at 17:32:38, after
the game), 40 s before the first session. So the value came from memory it left behind (its ring
beyond the test's 55,720 words, its bin heap), read by the core where the test's own word should
have been. On a clean core, 6,400 frames beside the ARM's loads ran without a hang, the last
framebuffers bit-exact; but those frames repeat one frame, so a word read before its write landed
would hold the same value from the copy before and go unseen. To look at: the same test on memory
filled with other values first (the ring past the tail, both halves of the bin heap).

## Descent 3's steam (2026-11-12)

One frame of Descent 3 at 640 × 480, captured on the device where it was found slow (steam from a leaking pipe; `$PND_WORK/frames/d3/steam`,
the driver's `PND_CAPTURE` below) and run on build host A (`ddr_share`'s build,
`+frames=3`): a period of 2.09 M clocks, 20.9 ms, as the device has it
(21.5 ms). 108 draws, 98 texture binds, 138 register packets, four clears.

| Class | M clocks |
|---|---:|
| front half (setup, binning) | 0.26 |
| quad rows issued | 1.01 |
|   of them the second stage of two-stage rows | 0.23 |
| empty quads, record starts | 0.33 |
| stalled from behind (texture path credits) | 0.11 |
| clears | 0.59 |

- **The clears were the find.** The engine clears the depth four times a
  frame: before anything (folds into the start value, change A), after 67
  of the 108 draws (the cockpit over the world: a sweep of every tile), and
  twice after the last draw, where nothing can show it. The driver now
  holds a clear of depth and stencil alone until the next packet and drops
  it when the swap comes first (0.5.8): on the device the core's frame
  there went from 21.45 to 19.97 ms (46.5 to 50.0 frames a second), in the
  first room from 14.5 to 13.0 ms (one of the two only, and the sweep in
  the middle is the driver's to avoid after all: "The boxes, and the clears
  again" below).
- The steam itself is pixels: 1.5 M of them issued, five a screen pixel,
  with a third as many clocks again for the empty quads of the boxes the
  triangles are walked in.

`PND_CAPTURE=DIR` (driver 0.5.8) writes one frame of a running game on the
device as `gen_trace_ring.py` does (`ring.txt`, `info.txt`, `mem.txt`): the
frame after a file `DIR.go` appears, kept whole until its end instead of
handed to the core in parts. `$PND_WORK/tmp/d3capture.sh` did it for a
saved game of Descent 3.

### The boxes, and the clears again (the same evening)

**Splitting triangles in the driver does not pay.** The question was whether the steam's large sprites, cut into pieces with tighter boxes,
would spare the core the empty quads. `tools/core/walk_model.py` walks a
captured frame as the walker does (records by bounding box and tile, a row
from the box's or the tile's left to the triangle's right end, a row
outside the triangle ended by its first quad: change B) and gives the
simulation's counts: 10,896 records to the record (9,696 of triangles and
the four clears' 1,200), and of the simulation's 263 k empty quads the 83 k
the walker rejects by depth aside, 174 k against its 180 k:

| Empty quads of the steam frame | k |
|---|---:|
| left of the triangle, in rows it covers (the tile the left edge crosses) | 120 |
| rows of the box the triangle misses, one quad each | 53 |
| rejected by depth (covered, behind what is there) | 83 |

The steam's sprites (38 pairs of triangles, 142 k covered quads) have 28 k
of them, the fog the engine draws over a room's faces (one draw of 363
triangles without a texture, every one visible) 58 k. A cut cannot take
the first row of the table away: a row still starts at the tile's edge,
and every new inner edge that is not level gives the piece on its right
the same walk through the tile the edge crosses. `tools/core/walk_split.py`
tried the cuts on the frame:

| Triangles with a box above 4,096 px cut | triangles | records | empty quads (k) |
|---|---:|---:|---:|
| as captured | 1,465 | 9,696 | 174 |
| level, through the middle vertex (no inner edge that slants) | 1,781 | 10,157 | 166 |
| upright, through the middle vertex | 1,769 | 10,068 | 170 |
| the better of the two | 1,706 | 9,802 | 167 |
| four of half the size | 2,563 | 12,261 | 226 |
| the sprites alone, the better cut | 1,482 | 9,719 | 173 |

The best saves 7 k clocks of a frame of 2 M (0.4 %) for 316 triangles and
461 records more, the others cost; and a cut edge is a T-junction against
the neighbour that is not cut there. Not built. What the table's first row
holds, 6 % of this frame, is the core's: a row that starts at the
triangle's edge (the first plan of change B, which gave 0.1 to 0.5 % on
top of B in Quake II and Descent, where triangles are smaller against a
tile).

**One of the two last clears had stayed.** The frame's three variants in
the simulation (the core as on the device, 0.10.0):

| | period (M clocks) | clears (M) |
|---|---:|---:|
| as captured (four clears) | 2.093 | 0.586 |
| without the two after the last draw | 1.746 | 0.222 |
| without the one in the middle either | 1.550 | 0 |

A pass over every tile is 0.18 to 0.22 M clocks at 640 × 480 (610 to 740 a
tile), 1.7 to 2.2 ms. The device had gone from 21.45 to 19.97 ms with
0.5.8, half of what the simulation gives for the two: a frame captured
with 0.5.8 still had one of them. The engine switches the depth test off
and on between its two clears, and that register packet sent the first on
its way (0.5.8 held a clear until the next packet of any kind). 0.5.9
holds it until the next draw, clear or end of a frame, with the registers
it goes by, and makes the clear in the middle a step to the next **depth
layer** instead of a pass (`driver/README.md`, 0.5.9: what is drawn after
it gets a range of depth below all that was drawn before). The same saved
game on the device, the core's time a frame:

| Driver | steam | first room | first room at 1024 × 768 |
|---|---:|---:|---:|
| 0.5.7 (every clear) | 21.46 ms | 14.52 ms | 30.31 ms |
| 0.5.8 | 19.97 ms | 13.0 ms | |
| 0.5.9, held clears alone (`PND_ZLAYERS=0`) | 18.08 ms | | |
| 0.5.9 | 16.10 ms | 9.04 ms | 16.76 ms |

The steam: 46.4 → 61.8 frames a second; the first room 68.5 → 100.3 (the
game's thread the limit now, the core waiting) and at 1024 × 768 33.0 →
58.8. The passes grow with the tiles (768 at 1024 × 768), the rest of a
frame of this game much less.

## Deeper buffers, built: core 0.10.1 (2026-11-13)

The question was what would make busy scenes faster. The cheapest answer was on this
page already: variant v3 of "Quake III's heavy frames on core 0.9.0, and deeper buffers", measured
on 2026-11-08 and never built. It is in the RTL now: 496 credits a lane instead of 240 and lane
FIFOs of 512 pixels (`tile_renderer.sv`), the texture unit's row side FIFO 256 rows instead of 64
and the cache's pair queue 512 pairs instead of 256 (`tex_unit.sv`, `tex_cache`'s `FD`). Nothing
else changes; every picture is the model's. In simulation (the whole core, `+prof +frames=3`,
HEAD against the change, `$PND_WORK/tmp/bufrun.sh` on build host A): the eleven golden scenes pass, and
42 game frames are bit-exact in both, their period shorter in every one:

| Frames | Period, M clocks | With the deeper buffers |
|---|---:|---:|
| Quake II, ten (1024 × 768) | 1.37 to 2.18 | −1.7 to −2.9 % |
| Descent, nine (1024 × 768) | 1.42 to 2.02 | −0.8 to −9.1 % |
| Quake III, the eighteen census frames (640 × 480) | 0.93 to 2.35 | −2.3 to −5.1 % |
| Quake III 945, Half-Life 700, Serious Sam 3720, Warzone 1899 (1024 × 768) | 2.39 to 6.87 | −4.8, −6.4, −4.7, −2.5 % |
| Descent 3's steam (640 × 480) | 2.09 | −1.8 % |
| all 42 | | −3.5 % (the 23 over 1.67 M: −3.7 %) |

Quake II 620 goes from 45.9 to 47.1 frames a second, Descent flight 9500 from 58.8 to 64.7,
Half-Life 700 from 32.5 to 34.7. The fit: 499 memory blocks of 553 (+13, as estimated), 37,414 to
37,515 ALMs (89 to 90 %, as 0.10.0); the sweep and the device are in `TIMING_LOG.md`.

## 16-bit textures as the driver's switch (2026-11-13)

"Quake III with 16-bit textures" above was the game's own setting. Driver 0.5.11 has it for
every game as `PND_TEX16` (`driver/README.md`, off by default): a mipmapped texture the game left
at 32 bits is stored as RGB565 without an alpha, as RGBA5551 with an alpha of 0 or 255, and with
any other alpha as it is (`1`) or as RGBA4444 (`2`); textures without mipmaps stay. The frames
generated by the model's driver with the same choice (`gen_trace_ring.py --tex16`) and run through
the core with the deeper buffers (`$PND_WORK/tmp/t16sim.sh` on build host A; every run bit-exact
against the model), heavy frames, M clocks:

| Frame | 32 bits | `1` | `2` | one byte (below) |
|---|---:|---:|---:|---:|
| Quake II 250 | 1.641 | −2.8 % | −3.2 % | −3.1 % |
| Quake II 500 | 1.976 | −2.6 % | −2.9 % | −2.9 % |
| Quake II 620 | 2.122 | −1.8 % | −2.5 % | −2.1 % |
| Quake II 664 | 1.686 | −2.6 % | −3.0 % | −2.8 % |
| Quake II 750 | 2.077 | −0.5 % | −0.8 % | −0.5 % |
| Quake III 90 | 2.280 | −9.1 % | −9.5 % | −12.3 % |
| Quake III 680 | 1.861 | −7.9 % | −9.2 % | −10.1 % |
| Quake III 724 | 2.051 | −6.4 % | −6.9 % | −8.4 % |
| Quake III 817 | 1.639 | −10.7 % | −11.5 % | −14.2 % |
| Quake III 825 | 1.807 | −15.1 % | −15.6 % | −19.9 % |
| the five of Quake II (1024 × 768) | | −2.0 % | −2.4 % | −2.2 % |
| the five of Quake III (640 × 480) | | −9.7 % | −10.4 % | −12.8 % |

`1` has most of it: the textures with a ramp of alpha are few. Quake III's misses halve (frame
90: 68,600 → 36,400 lines a frame, the clocks waiting for a fill slot 59,100 → 7,800); Quake II at
1024 × 768 magnifies most of its textures, misses less to begin with and is the stepper's frame.
Descent's three frames do not change by a clock: the game has no mipmaps (nor have Duke Nukem 3D
and OpenLara as they come; Descent 3 has some on the device, `BENCHMARKS.md`), so every texture
stays as it is; its minified textures are where its misses come from, and mipmaps would be the
game's setting. On the device, the games'
benchmarks (`BENCHMARKS.md`, 2026-11-13): the core's time a frame −4 to −9 % with `1` in Quake,
Quake II, Half-Life, Serious Sam and Doom, their frame rates +2.5 to +6 % at 640 × 480.

## One byte a texel: a what-if for palettes (2026-11-13)

Quake, Quake II, Doom, Duke Nukem 3D and Descent draw 8-bit art, and SPEC F7 has a palette format
(P8, one byte a texel). What would a quarter of the bytes buy? A what-if only
(`$PND_WORK/tmp/tex8_patch.py`, the table's last column): the model's driver stored the
textures the switch would take as L8 where they have no alpha and as A8 where the alpha is 0 or
255 (the alpha test and the blend see the game's alpha, so the lanes' work is the real frame's;
the colors are wrong, and the model and the RTL agree on them). Quake II, the game with the 8-bit
art: nothing over 16 bits (−2.2 against −2.4 %: its frames are not the cache's). Quake III, whose
art is not 8-bit and would have to be reduced to a palette: 2.4 points more than `2`.

Not worth building, and it would have to be built: **the core does not load palettes.**
`tex_decode.sv` has the palette memory, and `tex_unit.sv` ties its write port off (`pal_we(1'b0)`;
`TIMING.md` §3 says "P8 palettes not loaded yet"). A P8 texture on the device decodes through an
empty palette. No game has one: the driver makes P8 only from `glCompressedTexImage2D`'s OES
palette formats, which none of the ports calls. Until the core loads palettes (a read of 256
words at a bind and a rule for the state slots still in flight), the driver should store such a
texture expanded; done in driver 0.5.28 for every paletted texture (SPEC D35).

## Tomb Raider's cave (2026-11-16)

A spot saved in the first level, the cave with the rope bridges, at 960 x 540 with 4x
multisampling: 20.9 ms a frame on the device, the core's time, whatever the vertical sync does
(18.5 ms without multisampling, 16.1 ms at 640 x 480). One frame of it captured on the device
(`PND_CAPTURE`; `$PND_WORK/frames/tr/bridges`: 4,720 triangles in 234 draws, 152 state
snapshots) and run on build host A (the build of 2026-11-14, whose RTL is core 0.12.0's, `+frames=3`): a
period of 2.11 M clocks, 21.1 ms, as the device has it.

| Class | M clocks |
|---|---:|
| front half (setup, binning; beside the renderer, not in the period) | 0.44 |
| quad rows issued | 0.43 |
| empty quads, record starts | 0.19 |
| stalled from behind: the texture queue full (cache misses) | 0.57 |
| stalled from behind: credits in the texture path | 0.30 |
| state change: waiting for a slot | 0.47 |
| other idle (record fetch, resolve, snapshots) | 0.13 |

**The texture cache is the frame.** 761,724 pixels in 216,812 covered quads, and 431,669
cache misses: more than one for every two pixels. The cache's floor (its passes and the clocks
it refuses a pair while one takes its lines) is 1.97 M clocks of the 2.11 M; the stepper's is
0.57 M, the lanes' 0.64 M, the write-out's 0.78 M. The waits at state changes are behind it
too: a slot is free when its last pixels have left the texture path.

The cause is in the program, not in the core: the port draws from the game's 256 x 256 texture
pages with `GL_LINEAR` and no mipmaps (`ports/openlara`: the pages are made without the engine's
mipmap option), so a far wall, a floor at a flat angle or a bridge across the cave is sampled
from the full-size page and neighbouring pixels take texels far apart, each pair another line
of the cache. With levels to sample from (the driver's `PND_MIPMAPS`, `driver/README.md`
0.5.20), on the device at the same spot:

| | the core's frame | frames a second |
|---|---:|---:|
| as the port draws | 20.9 ms | 48 |
| the nearest level (`PND_MIPMAPS=1`) | 9.95 to 10.35 ms | 93 |
| between two levels (`PND_MIPMAPS=2`) | 12.65 ms | 78 |

Not simulated: the frame with mipmaps (the figures are the device's). Worth remembering for
other ports: a program without mipmaps is not a little slower in wide scenes but twice as slow,
and the sign of it is a frame time that hardly follows the resolution (here 16.1 ms at
640 x 480 against 20.9 at 960 x 540, 0.31 and 0.52 M pixels of screen).

## 800 x 600: Descent 3's steam and fire, Elite Force's "extreme" (2026-11-16)

Some games, Descent 3 and Holomatch among them, run well only up to 640 x 480; the question was whether 800 x 600 is feasible, well meaning slightly above 60 frames a second. On the dev card (the own framework's plain core, 0.12.0; driver 0.5.20; the board at
1000 MHz; no vertical sync):

| | 640 x 480 | 800 x 600 | the limit |
|---|---:|---:|---|
| Descent 3, the steam (saved game 1) | 14.0 ms (71.2 fps) | 20.4 ms (49.0 fps) | the core |
| Descent 3, the fire (saved game 3) | 17.9 ms (55.7 fps) | 26.1 ms (38.3 fps) | the core |
| Descent 3, the terrain (saved game 2, "30fps") | 22.7 ms (44.1 fps) | 23.7 ms (42.2 fps) | the game's thread; the core 11.0 and 15.9 ms |
| Elite Force, the demo "extreme" (2,268 frames) | 39.9 fps, median 23.8 ms | 37.7 fps, median 25.2 ms | the game's thread; the core's median 12.8 and 18.3 ms |
| Elite Force, the benchmark's demo0000 | 63.3 fps | 53.9 fps, 18.5 ms (the core 17.3) | at 800 x 600 the core |

Descent 3 with `PND_TEX16=1`, as it is played. Elite Force's frames over 16.7 ms
(`PND_FRAMELOG`, `tools/bench/framelog.py`): 88 % at 640 x 480, every one held up by the CPU;
92 % at 800 x 600, 229 of 2,095 by the core; the core over 16.0 ms in 11 % and 71 % of the
frames. `doc/PROFILE.md` has that demo's CPU profile.

One frame of each at 800 x 600, captured on the device (`$PND_WORK/frames/d3/steam800`,
`fire800`, `frames/ef/extreme800`) and run on build host A (`+frames=3`): periods of 2.00, 2.60 and
1.75 M clocks, as the device has them (20.4, 26.1, about 17.4 ms).

| Class, M clocks | steam | fire | extreme |
|---|---:|---:|---:|
| front half (beside the renderer, not in the period) | 0.22 | 0.33 | 0.72 |
| quad rows issued | 1.45 | 2.02 | 1.18 |
|   of them the second stage of two-stage rows | 0.34 | 0.34 | 0.33 |
| empty quads, record starts | 0.43 | 0.42 | 0.36 |
| stalled from behind | 0.04 | 0.04 | 0.03 |
| idle (record fetch, state changes, resolve) | 0.08 | 0.12 | 0.22 |

**These frames are pixels at the pipeline's own rate**, two a clock: 555 k, 840 k and 425 k
covered quads, 4.4, 6.7 and 3.3 screens of pixels (the stepper's floor 1.80, 2.34 and 1.43 M
of the periods; the texture cache's, one pass a clock, 1.51, 2.09 and 1.29 M). Nothing waits:
no cache misses to speak of (the engines' textures have their mipmaps), no state slots. What
the counters offer inside the core is small: a walker that tests four or eight quads a clock
(`edge_runs_saved`) 106 to 122 k clocks of the steam (5 to 6 %), 116 to 134 k of the fire (4 to
5 %), 71 to 80 k of the extreme frame (4 to 5 %); every empty quad gone, which no walker
reaches, 16 to 21 %. More pixels a clock is a third lane, and that does not fit: a lane is
its divider, its pixel lane, its fog stage, two texture environments and a texture tap, about
5,000 ALMs and some 25 DSP blocks, against 5,403 ALMs and 21 DSP blocks free.

So for 60 frames a second at 800 x 600: the steam needs 22 % off the core's frame and the
fire 39 %, and the core alone does not have that. Outside the core: the fire's room is drawn
with the engine's fog as a second pass over its faces (1.9 of 7.9 screens at 640 x 480,
`doc/PROFILE.md`), which the fog coordinate of driver 0.5.18 could fold into the first pass
(an engine change, not tried); the terrain and Elite Force's demo are the games' own threads,
where the size hardly matters (42 against 44, 37.7 against 39.9 frames a second).

## Busy scenes without a third lane: two texture stages a clock, a faster walker (2026-11-17)

After the third lane was found not to fit, the alternatives for busy scenes were named and two of them measured (1: a pixel's two texture stages in one clock; 2: a
walker that loses fewer clocks on quads with nothing to draw). From the three frames above, run
on 2026-11-16 (the counters were already in their profiles), and the fitter's table of what
each unit takes (the own framework's build of 2026-11-15, seed 4: 36,507 of 41,910 ALMs, 485 of
553 RAM blocks, 91 of 112 DSP blocks).

**1, both stages in one clock, does not fit.** The second stage's 0.33 to 0.34 M clocks are not
the stepper's to save alone: the texture cache makes one pass for every row issued, the second
stage's rows included (1.41 M passes against 1.45 M rows in the steam), and is busy 1.51, 2.09
and 1.29 M clocks of the periods of 2.00, 2.60 and 1.75 M. Both stages in a clock need a
second texture path in each lane and twice the cache's passes. A lane's texture path today:
its tap 557 ALMs and 2 RAM blocks, its bilinear filter 282 ALMs and 6 DSP blocks, its four
texel decoders about 280 ALMs, the trilinear blend 106 ALMs and 2 DSP blocks; for both lanes
about 2,440 ALMs, 16 DSP blocks and 4 RAM blocks. The cache is 2,530 ALMs and 124 RAM blocks,
and a second one does not fit beside the 68 left; with a smaller one for the second stage, a
second LOD unit (602 ALMs today) and the wiring, about 5,000 to 6,000 ALMs: the third lane's
size, against 5,403 ALMs free.

**2, the walker.** Its clocks with nothing issued, by what they are:

| M clocks (share of the period) | steam | fire | extreme |
|---|---:|---:|---:|
| empty quads outside the triangle | 0.212 (10.6 %) | 0.240 (9.2 %) | 0.177 (10.1 %) |
|   before a row's first covered quad | 0.114 | 0.142 | 0.077 |
|   rows the triangle misses (near its corners) | 0.071 | 0.065 | 0.073 |
|   after a row's last covered quad | 0.027 | 0.033 | 0.026 |
| quads hidden by the depth test (one clock each) | 0.130 (6.5 %) | 0.078 (3.0 %) | 0.070 (4.0 %) |
| record starts (walk less the empty quads) | 0.079 (3.9 %) | 0.096 (3.7 %) | 0.105 (6.0 %) |
| a walker testing 8 quads a clock saves | 0.122 (6.1 %) | 0.134 (5.1 %) | 0.080 (4.6 %) |

Every row of a record is walked from its box's first column one quad a clock, and the stepper
takes every quad the walker sends (`rtl/raster/quad_planes.sv` steps its planes by one quad
for each, an empty one too), so a quad outside the triangle costs a clock in both. The
walker's rows, counted in the simulation (`tb_core_ring.sv`, the `wh_*` lines, 2026-11-17):

- **Before a row's first quad inside**, lengths spread evenly from 1 to 15 quads (the steam:
  47,481 rows without such a run, 23,816 with one, 142 k quads in them; the fire 154 k, the
  extreme frame 95 k). Jumps of 1, 2, 4 or 8 quads a clock take as many clocks as the length
  has ones in binary (43 k, 48 k and 35 k): what a cheap walker saves is about two thirds.
- **After a row's last quad inside**: never more than one quad (23 k rows; the walker already
  ends a row at the first quad outside an edge that falls to the right).
- **Rows with nothing inside**: always one quad each (39 to 48 k rows; it is outside one edge),
  in runs of up to 16 rows; 1,107 to 1,785 runs of 16, records whose box meets the tile while
  the triangle does not.
- **Between two quads inside**: none (a triangle's quads inside its edges are one run per row).
- The row's first quad inside moves by at most one column from one row to the next in 92 % of
  the rows.

**Measured, the most a walker can give** (2026-11-17): a simulation-only change in which the
walker goes from a quad straight to the next quad of the record that is not outside an edge,
found by a search over the box, and the stepper sets its planes for that quad from the record's
start values by multiplication (no clock for either; not a design, the upper bound of one).
The three frames' framebuffers came out identical to the unchanged core's (only the core's
counters of clocks differ); the frames' periods:

| | steam | fire | extreme (the core alone) |
|---|---:|---:|---:|
| now | 2.001 M clocks, 50.0 fps | 2.604 M, 38.4 fps | 1.754 M, 57.0 fps |
| no clock for a quad outside an edge | 1.836 M, 54.5 fps (-8.3 %) | 2.427 M, 41.2 fps (-6.8 %) | 1.686 M, 59.3 fps (-3.9 %) |

Less than the counters promised (10.6, 9.2 and 10.1 % of the periods are such quads): with
those clocks gone the renderer waits more for other things, the state slots, the record
fetch, the walker's own start of each record (40 to 50 k clocks it walks with nothing for the
stepper, 16 to 27 k it sets a record up), the credits of the texture path. A real walker gets
less than this: the ideal costs, by my estimate, 2,500 to 3,000 ALMs (a row's 16 quads tested
against the three edges in a clock; in the stepper, a jump of any number of quads in a clock
for each of its eleven planes, 65 bits each, beside the step it has), half of what is free;
one that jumps by powers of two, about two thirds of the clocks. The quads hidden by the
depth test (the steam's 118 k clocks of empty quads left in the ideal run are mostly those)
would take a depth test of several quads a clock, not estimated. Not built, no area probe:
the bound settles it. The simulation-only change is kept outside the tree
(`$PND_WORK/tmp/walk_oracle.patch`, `PND_WALK_ORACLE`).

So neither 1 nor 2 brings the steam or the fire to 60 frames a second at 800 x 600. What is
left for them outside the core: the fire's fog pass (above).

## Hidden pixels: what a depth pass per tile would save (2026-11-17)

After the walker, the question was whether room for a third pixel lane could be made elsewhere on the FPGA. Trimming does not make room for a lane: a lane is about 5,000 ALMs, 33 DSP blocks and 60 RAM
blocks, and three of them need half again the texture cache's passes and a stepper that issues
three pixels a clock (the quads are two by two); everything that could go (one texture
environment a lane for both stages, multisampling, colours without perspective correction,
narrower planes, the framework's PLL table) is some 5,000 to 6,000 ALMs with multisampling
gone, and the chip would be about 95 % full. The other way round: shade fewer pixels. The core
draws a tile's records in order, and its early depth test rejects a quad behind what is already
in the tile, not one that something drawn later will cover. A depth pass would draw the tile's
depth first (the records that can be drawn ahead: depth test LESS or LEQUAL with depth writes, no
stencil, no alpha test, no blending but ONE/ZERO, no logic op, every channel written) and let
the walker reject every quad behind that final depth.

Measured: the testbench writes one frame's shaded quad rows, the lanes' depth writes, the state
slots and the tile starts (`+fragdump=FILE`), and `tools/core/hidden_pixels.py` takes each tile's
final depth and counts the shaded quads every pixel of which lies behind it (by its record's own
depth test). The framebuffers as before (the frames with a model image compared, 0 words
differ). In clocks: the quads' rows less one clock each for the walker's rejection, against the
renderer's time, the depth pass itself counted as free (it would have to run beside the
previous tile's shading, with a walker of its own):

| Frame | renderer, M clocks | hidden quads (behind the occluders) | rows saved, net | share of the renderer | with the true final depth |
|---|---:|---:|---:|---:|---:|
| Descent 3, steam, 800 x 600 | 2.00 | 0 | 0 | 0 % | 6 % |
| Descent 3, fire, 800 x 600 | 2.60 | 0 | 0 | 0 % | 5 % |
| Elite Force, "extreme", 800 x 600 | 1.75 | 113,798 (27 %) | 0.23 M | 13 % | 13 % |
| Quake III, 1024 x 768 (q3_945) | 2.93 | 306,436 (53 %) | 0.55 M | 19 % | 19 % |
| Half-Life (hl_700) | 2.80 | 334,851 (44 %) | 0.33 M | 12 % | 12 % |
| Serious Sam (ss_3720) | 2.25 | 169,042 (22 %) | 0.17 M | 8 % | 8 % |
| Warzone 2100 (wz_1899) | 6.43 | 0 | 0 | 0 % | 2 % |
| Quake II (q2_620) | 2.10 | 79,979 (16 %) | 0.21 M | 10 % | 10 % |
| Quake II (q2_1500) | 1.72 | 151,415 (42 %) | 0.43 M | 25 % | 25 % |
| Descent (d1flight_6000, d1_8000) | 1.68, 1.62 | 0 | 0 | 0 % | 0 %, 2 % |
| Tomb Raider, the cave, no mipmaps | 2.03 | 52,195 (24 %) | 0.05 M | 3 % | 3 % |

- **The Descent engines draw every record with the alpha test on**, so no record is one a
  depth pass may draw ahead; and with the true final depth (an upper bound no pass reaches)
  only 5 to 6 % of Descent 3's busy frames: their overdraw is translucent, steam and fire and
  the fog pass over visible walls.
- **Warzone** draws its world with blending (SRC_ALPHA, ONE_MINUS_SRC_ALPHA) and depth writes;
  its frame is the walker's (2.74 of 6.43 M clocks): the shadow volumes, 74,318 records without
  depth writes whose boxes are 1.69 M quads outside the triangles.
- **The Quake engines and Half-Life gain**: their opaque world in the order of their materials,
  multiplied lightmap passes (Half-Life's ZERO/SRC_COLOR) over it.

What such a pass would take, an estimate: a second walker without the sample tests (a quad
counts for the depth pass when it lies wholly inside the three edges; its depth bound from the
plane at its corners), a second record fetch and set-up for the next tile, a write path into the
depth copy (`rtl/tile/depth_copy.sv`) of the other buffer: 3,000 to 4,000 ALMs. Not built.

## Sprite trimming, and two textures a clock by double pumping (2026-11-17)

Of the tricks of the late 1990s and early 2000s, these two were to be checked: what share of the pixels the alpha test throws away comes from sprites a driver could trim, and whether the texture cache's RAM blocks can be read twice a core clock.

**Sprite trimming.** In Descent 3's busy frames the alpha test throws away 20 % (the steam) and
31 % (the fire) of the shaded pixels after the core has issued, textured and fogged them (the
lanes' `kills`, above). `tools/core/sprite_trim.py` draws a captured frame with the model (the
records with the alpha test on; coverage, attributes, sampling, texture environments, fog and
the alpha test as SPEC §9 has them) and asks of every pixel the test kills whether it lies
outside the part of its texture the test can let through: the rectangle around those texels,
or a grid of 8 x 8 or 16 x 16 cells of the texture, each widened by one texel of every level
the sample reads. Such pixels a driver could cut away before the core sees them: it uploads
every texture, can keep that rectangle or grid per texture, and can clip each triangle by the
planes of texture space (texture coordinates are linear on a triangle in clip space). The
model's kills match the lanes' (17.3 and 30.8 % of the alpha-tested records' pixels against 20
and 31 %). Rows are those of the quads every covered pixel of which can go:

| Frame | killed pixels | outside the rectangle | 8 x 8 cells | 16 x 16 cells | rows of the 16 x 16 case |
|---|---:|---:|---:|---:|---:|
| Descent 3, fire, 800 x 600 | 1,080,316 | 57 % (rows 314 k, 12 % of 2.60 M) | 62 % (rows 338 k) | 80 % | 437 k, 17 % |
| Descent 3, steam, 800 x 600 | 449,784 | 28 % (rows 64 k, 3 %) | 50 % (rows 115 k) | 72 % | 163 k, 8 % |
| Descent (d1_8000) | 558,063 | 2 % | 38 % (rows 107 k) | 63 % | 177 k, 11 % |
| Descent (d1flight_6000) | 520,624 | 2 % | 41 % (rows 107 k) | 69 % | 179 k, 11 % |

- Descent 3's fire is its flames: each a draw of two triangles with a 64 x 64 texture of one-bit
  alpha (RGBA5551), the alpha test GREATER 0 and additive blending (SRC_ALPHA, ONE), up to
  59,000 pixels each at 800 x 600; the rectangle alone takes away more than half of what the
  alpha test kills. The steam's sprites have their holes inside, where only cells help.
- Descent's kills are its cockpit: one 512 x 256 texture over the whole screen, half of it
  the window (403,373 pixels killed of 787,456): no rectangle, but the cells around the window.
- Estimates from rows, not simulated frames (the walker's ideal case gave about half of its
  counters' promise: other waits come forward); the clipped geometry costs triangles (the
  rectangle none: a quad stays a quad; cells up to two triangles each, so a driver would cut
  only large sprites), and the driver's time per sprite, small beside its pixels.

**Two textures a clock by double pumping.** The texture cache needs twice its passes for a
pixel's two stages in one clock, and a second copy does not fit (124 RAM blocks, 68 free). A
probe (`rtl/probe/dp_cache_probe.sv`, built alone by `fpga/probe/dp_cache/run.sh` on build host A) has the
cache's RAMs (eight data RAMs 2048 x 32, 32 tag RAMs 64 x 26, all M10K, 88 blocks) read at
200 MHz from 100 MHz logic, an A and a B address each core clock, the tag compares of both
passes behind them at 100 MHz; 1,531 to 1,647 ALMs. Three builds, seed 1, slow corner:

| Build | inside the 200 MHz half | slack at 200 MHz | worst paths |
|---|---:|---:|---|
| addresses from 100 MHz registers through the A/B switch into the RAM | 214.5 MHz | +0.28 ns | the 100 MHz registers into the RAMs' address registers: 3.7 ns of routing and 0.9 ns of clock skew in half a core clock |
| addresses taken into 200 MHz registers first | 216.0 MHz | +0.37 ns | the one phase flip-flop that steers forty switches (synthesis merged the copies) |
| and a phase flip-flop per RAM, kept apart | 214.1 MHz | +0.33 ns | a staged address into the eight M10K blocks of one data RAM |

| each data RAM cut into eight 2048 x 4 RAMs, one M10K each, every one with its own staged address registers and phase flip-flop (2,432 ALMs, 96 RAM blocks) | **258.1 MHz** | +0.35 ns | the 100 MHz address registers into the eight slices' 200 MHz registers (3.7 ns of routing, 0.8 ns of skew) |

The first three close alone with 7 % to spare; the limit was one address register driving the
eight M10K blocks of a 2048 x 32 RAM. Cut into slices of one block, each with its own registers,
the 200 MHz half runs at 258 MHz alone, 29 % above 200. What is left tight is the hand-over
from 100 to 200 MHz; taken in the second 200 MHz clock after the core's edge (a clock enable
and a multicycle exception of two), it gets the core's whole 10 ns instead of 5; the way back
likewise. The 20 % rule gives way where it is worth it: what counts is a core as fast as possible, whole nights of seeds included (TIMING.md §5 now says so). Open: whether it closes in the core (87 %
full, its RAMs spread; a 200 MHz clock from the framework's PLL), and room for the second
texture path (about 2,400 ALMs and 16 DSP blocks in the two lanes, a second LOD unit, the second
pass's tag compares, the stepper and dividers giving both stages' coordinates at once: 5,000 to
5,500 ALMs and about 20 DSP blocks all told, an estimate, against 5,403 and 21 free).

## Sprite trimming measured again, on the fighters (2026-11-26)

After CvS2's attract mode fell to about 40 frames a second in one scene, with the GPU as the limit, the trim was named as a driver-side help and measured first. Frames captured on the dev card (driver 0.5.59,
`PND_CAPTURE`, 640 x 480): gibletto's MvC2 in a fight (the scripted run, frame 2460), his CvS2's
arcade attract mode in a fight (frame 7500), its golden glow (frame ~4560, the 40 fps scene: the
core 18 ms a frame) and the white flash after it (frame ~4740, 22 ms), Quake III's census
timedemo (frame 600, rockets and plasma) and Half-Life's (the tram ride, frame 600).
`tools/core/sprite_trim.py --blend` (alpha-tested records and those blended SRC_ALPHA,
ONE_MINUS_SRC_ALPHA; the glow frame without `--blend`) and `tools/core/walk_model.py`; the
blocks are 2 x 2 quads, covered and empty as the walker steps through them:

| Frame | quads walked | trimmable, rectangle | 16 x 16 cells | empty quads walked |
|---|---:|---:|---:|---:|
| MvC2, fight | 340,600 | 599 (0.2 %) | 1,891 (0.6 %) | 82,933 (24 %) |
| CvS2, fight | 360,800 | 1,301 (0.4 %) | 6,667 (1.8 %) | 88,142 (24 %) |
| CvS2, glow (alpha-tested only) | 899,646 | 13,121 (1.5 %) | 36,182 (4.0 %) | 113,341 (13 %) |
| CvS2, flash | 836,577 | 64,223 (7.7 %) | 53,057 (6.3 %) | 279,420 (33 %) |
| Quake III, census 600 | 706,344 | 4,936 (0.7 %) | 7,612 (1.1 %) | 200,102 (28 %) |
| Half-Life, census 600 | 425,709 | 0 | 1 | 143,434 (34 %) |

- **Not built.** The fighters draw their characters as small tiles that follow the figure (the
  NAOMI's way; gibletto's renderer keeps 32 x 32 tiles), so there is hardly a transparent margin to
  cut; Quake III's effects are small or blended ONE, ONE (no alpha). Only the flash would gain a
  few per cent. The `--blend` counts are an upper bound: the tool does not yet ask whether a
  blended draw writes depth, where a trim would change the depth buffer.
- **The glow** is two see-through layers of 20 and 22 triangles that cover the screen about four
  times each (1.2 M pixels apiece, about ten screens with the rest): genuinely filled, half of it
  thrown away by the alpha test after the core has textured it. **The flash** is about 2,500 thin
  triangles, a third of its walk empty quads beside them.
- The empty quads are a quarter to a third of every frame's walk, more than in the frames of
  2026-11-17 (above: 9 to 10 % of the period); the ideal walker's bound was measured again on
  these frames (below).

**The walker, measured again.** The simulation-only walker of
2026-11-17 (a quad outside an edge costs no clock; `PND_WALK_ORACLE`, merged onto core 1.4.0's
RTL: `$PND_WORK/tmp/walk_oracle_20261126.patch`) against today's core, the six frames above in
`tb_core_ring +prof +frames=3` on build host A (`~/pinedra-walk`). The framebuffers came out identical (only
the control block's counters differ); the periods:

| Frame | today | no clock for an empty quad | |
|---|---:|---:|---:|
| MvC2, fight | 0.999 M clocks | 1.005 M | +0.5 % |
| CvS2, fight | 1.305 M | 1.318 M | +1.0 % |
| CvS2, glow | 1.901 M | 1.854 M | -2.5 % |
| CvS2, flash | 1.812 M | 1.690 M | -6.8 % |
| Quake III, census 600 | 1.506 M | 1.425 M | -5.4 % |
| Half-Life, census 600 | 1.155 M | 1.126 M | -2.6 % |

The fighters lose nothing to empty quads that the core does not wait out elsewhere (they come out a
little slower: the renderer waits on its other inputs instead). A cheap walker was counted too
(`walk_model.py` with a row started K quads left of the row before's first covered quad, back to
the box's edge when that quad is covered or the triangle lies left of it: one more stored row
origin per plane of the stepper instead of a jump): K = 2 is best and takes 30 to 42 % of the
empty quads before a row's first (MvC2 57 k to 40 k, CvS2's flash 216 k to 125 k, Quake III 123 k
to 83 k, Half-Life 93 k to 60 k), every record's first row and the steep edges still walking from
the box's edge: a fraction of the ideal's few per cent. Not built: neither the trim nor a walker
moves these frames by much; CvS2's glow is fill (ten screens of textured, blended, alpha-tested
pixels), which only more pixels a clock would shorten.

## The texture cache: an ideal one, and core 1.4.1 (2026-11-27)

After the walker had come out small, the ceiling of a cache and a walker together was measured, to be built if worth it. The six frames above in
`tb_core_ring +prof +frames=3` on build host A (`~/pinedra-walk`), every variant's framebuffer identical to
today's core's (only the control block's counters differ).

**The ceilings.** `PND_CACHE_ORACLE` (simulation only, `$PND_WORK/tmp/oracle-wt`): every lookup
hits, its texel read from the testbench's memory at the cache's output (no allocation, no fill, no
texture traffic on the port); with the walker of 2026-11-17 (`PND_WALK_ORACLE`) too:

| Frame | today (clocks) | ideal walker | ideal cache | both |
|---|---:|---:|---:|---:|
| MvC2, fight | 999,132 | +0.5 % | -36.0 % | -41.4 % |
| CvS2, fight | 1,305,328 | +1.0 % | -43.3 % | -47.8 % |
| CvS2, glow | 1,901,366 | -2.5 % | -22.8 % | -26.2 % |
| CvS2, flash | 1,812,129 | -6.8 % | -9.6 % | -26.3 % |
| Quake III, census 600 | 1,505,628 | -5.4 % | -7.6 % | -16.4 % |
| Half-Life, census 600 | 1,155,450 | -2.6 % | -22.0 % | -28.5 % |

The memory's latency is not it (`+lat=1`: -0.2 to -0.5 %). The cache's own counters
(`cache_waits_by`, three frames of MvC2): 7,819 clocks finding a missing line, **336,887 picking a
way**, 47,031 allocating, 120,839 without a free fill slot, for 153,447 misses: a pair waited 6.4
clocks a miss for a way of its set, the four taken by lines whose pairs were still in the queue.
The set was the line's address bits 11:6: every texture aligned to 4 KB put its corresponding
lines into the same sets, and the fighters draw many small textures (sprite tiles) together.

**What was tried, in the same runs** (a change of the core each, framebuffers identical):

| Frame | first missing line at L3 | sets by a hash | and NF 64 | and NF 64, NO 16 | queue 128 | queue 64 |
|---|---:|---:|---:|---:|---:|---:|
| MvC2, fight | +0.3 % | -6.2 % | -6.2 % | **-8.2 %** | -8.1 % | -6.2 % |
| CvS2, fight | 0 | -10.9 % | -10.9 % | **-13.4 %** | -12.8 % | -9.7 % |
| CvS2, glow | 0 | -0.7 % | -0.7 % | **-1.0 %** | -1.0 % | -0.9 % |
| CvS2, flash | -0.1 % | -1.3 % | -1.3 % | **-3.1 %** | -2.2 % | +0.7 % |
| Quake III | 0 | -0.1 % | -0.1 % | **-0.6 %** | +0.2 % | +3.6 % |
| Half-Life | 0 | -0.2 % | -0.2 % | **-1.6 %** | 0 | +3.4 % |

- The first missing line taken as the pair comes from L3 (a clock of S_LOOK less): nothing, the
  pair waited for a way, not for its line's choice. Not kept.
- **The set by a hash** (that night's form; the built one below), `hs(line) = line[5:0] ^ line[11:6]`, everywhere a set is formed (the tag
  RAMs' addresses, the snoop's set compares, busy, the slots, the round-robin pointers, the fill
  table, the queue's data addresses; the tag keeps bits 25:6, so (set, tag) is still the line): the
  way waits fell to a quarter (MvC2 336,887 to 87,592), the misses by 12 to 17 % (fewer conflicts);
  the fill slots became the limit (120,839 to 222,003).
- A fill table of 64 lines (NF) alone: nothing; with 16 reads out at a time (NO, 8 before) the
  texture path gets more of the shared port: -2 % more. The arbiter's 32 tags and its busy before
  they run out bound every master, so 16 cannot overrun it (`ddr_arb.sv`).
- A shorter queue (FD 128 or 64 instead of 256 and 512) frees ways sooner but hides less: worse.

**Built that night** (fb69d53): the hash, NF 64, NO 16. `sim/tex_cache` `make check N=4000`: the
eight cases with 0 errors. It did not build: of 25 seeds on build host A, build host C and build host B none met
timing (the best -0.224 ns), 12 did not route at all (the router's congestion), one stayed 6.5
hours in the router. The chip was at 41,389 to 41,495 ALMs of 41,910 (core 1.4.0's that met timing:
40,974 to 40,982, about one seed in four), each cache 2,850 ALMs instead of 2,630, its worst paths
spread over the chip (the cache, the pixel lanes, the depth planes). And the hash broke a promise
the cache is built on: a pair never needs more than four lines of one set, else no way is free
for its fifth and it waits for ever (`tex_cache.sv`'s header). With sets by address a pixel's two
lines of a block row are neighbours (or a row's last and first block), and neighbours never share
a set; with `line[5:0] ^ line[11:6]` the lines 0x7FF and 0x800 do (set 32). A brute-force search
(every power-of-two size, bases on every line, pairs at every distance in a 4,096-line window;
3 million random pairs and footprints of every format) found no pair with more than four, but
nothing ruled one out.

**The cache alone** (probe `dut_tex_cache`, 7 ns constraint, build host B on 2026-11-27, build host A and
build host C taken): what each part cost:

| Cache | ALMs | Fmax |
|---|---:|---:|
| core 1.4.0 | 3,078 | 141.7 MHz |
| the night's 1.4.1 (hash, NF 64, NO 16) | 3,326 | 136.2 MHz |
| the hash alone | 3,246 | 140.4 MHz |
| NF 64 and NO 16 alone | 3,140 | 143.7 MHz |
| the hash's sets carried in registers, NF 64, NO 16 | 3,236 | 144.5 MHz |
| **core 1.4.1 (below)** | **3,095** | **141.0 MHz** |

The hash cost most: its XOR in front of every set compare, snoop and decoder (32 of them).

**Built as core 1.4.1** (identity level 18 kept: nothing new for a driver). The lines are kept
hashed inside the cache: `hl(line) = {line[25:6], line[5:1] ^ line[10:6], line[0]}`, taken where a
tap's line comes in (the pair buffer's sets and lines) and undone where a fill's read goes out
(`m_addr`); it is its own inverse, since bits 25:6 stay. Everything between is core 1.4.0's: the
set is the line's bits 5:0, with no XOR in front of anything. Bit 0 is kept so that the promise
holds again: a block row's two lines of a footprint are neighbours, or the last and the first block
of a row a power of two wide (SPEC F6), an odd number of lines apart, so they differ in bit 0 and
in their sets; a pixel has at most two lines of a set, a pair four. A fill table of 32 lines as
before (64 gave nothing beside 16 reads: the same clocks to the hundred), 16 reads out at a time.
Simulated (the workstation's Verilator, the six frames captured again from the device's runs:
`$PND_WORK/tmp/trimcap`, `cvs2cap`), framebuffers identical to core 1.4.0's (the control
block's counters and the version word differ):

| Frame | core 1.4.0 (clocks) | the night's 1.4.1 | core 1.4.1 |
|---|---:|---:|---:|
| MvC2, fight | 999,132 | -8.2 % | **-9.3 %** |
| CvS2, fight | 1,305,328 | -13.4 % | **-15.6 %** |
| CvS2, glow | 1,901,366 | -1.0 % | **-1.3 %** |
| CvS2, flash | 1,812,129 | -3.1 % | **-4.0 %** |
| Quake III | 1,505,628 | -0.6 % | **-0.7 %** |
| Half-Life | 1,155,450 | -1.6 % | **-1.6 %** |

Keeping bit 0 is faster as well: a footprint's neighbouring lines never compete for a set. Folding
bits 15:11 in too changed nothing (within 0.2 %). `sim/tex_cache`: the stress textures 128 KB
apart (4 KB put them into one set's group only by address), and two cases built with
`TC_PLAIN_SETS` (sets by address, the test bench only), since with the hash no texture puts four
of a pair's lines into one set by design: `make check N=4000` ten cases, 0 errors. What is left to
the ideal cache is the misses themselves: fewer bytes a texel (a palette in the core: the NAOMI's
textures are 4 and 8 bits a texel, the driver stores them in 32) or a larger cache, and both want
RAM blocks the chip does not have (553 of 553).

**On the device** (the same day). Seeds 1 to 12 on build host B (`pinedra-fw-c141b`), one met timing:
seed 11, the core's clock 0.000 ns, HDMI +0.224, hold +0.029, 41,279 ALMs (98 %), 553 of 553 RAM
blocks; Pinedra Collection's core md5 623b9173a48ccfa2fe41297eb349018c. The transmitter's check:
the PLL locked, 60.13 Hz. On the dev card, with the ARM at 1000 MHz, core 1.4.0 and core 1.4.1 in
turn (`$PND_WORK/tmp/ab141.sh` and `ab141c.sh`, the driver's frame logs in
`$PND_WORK/tmp/ab141`): CvS2's arcade attract mode for 100 s, five times each, and MvC2's
Dreamcast version with mvc2ab.sh's presses (3600 frames), twice each. The core's ms a frame:

| Window | core 1.4.0 | core 1.4.1 | Change |
|---|---:|---:|---:|
| CvS2, the whole attract run | 7.73 | 7.13 | -7.8 % |
| CvS2, the glow (frames 4500-4619) | 18.50 | 18.25 | -1.4 % |
| CvS2, the flash (frames 4680-4799) | 22.16 | 21.06 | -5.0 % |
| MvC2, select (frames 840-1680) | 14.88 | 11.61 | -21.9 % |
| MvC2, fight (frames 2160-2880) | 10.15 | 9.18 | -9.6 % |

The runs of a core agree to 0.2 ms, the flash's under core 1.4.0 to 0.6. The driver counts a
frame's core time only when the core finished exactly one frame between two swaps: the glow and the
flash have 113 to 117 of their 120 frames counted under both cores, MvC2's select 454 to 491 of 841
under core 1.4.0 and 833 to 839 under 1.4.1 (a frame falls out when the core's end of it lands past
a swap: under 1.4.0 probably the slower ones, so the select's gain is if anything larger). Frames
over 16.7 ms of the core's time: CvS2 273 to 278 a run under core 1.4.0, 224 to 228 under 1.4.1;
MvC2 16 to 17, 4 to 5. Frames shown late (more than 20 ms after the one before, past frame 300):
MvC2 26 to 32, 11 to 13; CvS2 106 to 112, 89 to 102, of them the glow's and the flash's (which
still take more than a frame) 105 to 110 and 87 to 93. The others: one or two near frame 4851 in
every run of core 1.4.0, and in two of core 1.4.1's five runs one stretch of six and one of nine
(frames 5547-5555, 5402-5412), where the game's processor takes about a frame and the driver did
not wait for the core; the other three runs had none. One of the four MvC2 runs (core 1.4.0's
first) ended in a fault of the game's program after its last frame, the driver already closed.
Quake II's timedemo at 640 x 480 (`tools/bench/mister_bench.sh q2`, `$PND_WORK/tmp/ab141q.sh`),
twice each: 114.2 and 114.5 fps under core 1.4.0, 115.3 and 115.3 under 1.4.1 (+0.8 %).

## Double pumping in the whole chip: round 1 (2026-11-17)

The trial: the texture cache's RAMs double pumped inside the whole core, with no change to what the
core does, built with the own framework, which has the 200 MHz now (a third output of the
core's PLL, rising edge on rising edge with the 100 MHz: written by a fresh agent from
FRAMEWORK_INTERFACE.md §22; the PLL's VCO at 800 MHz). The define `PND_TEX_DP` switches it on
(off by default); `rtl/texture/tex_cache.sv` has it as `tex_ram_dp`: every data RAM cut into
eight 2048 x 4 slices and every tag RAM (64 x 22) read twice a core clock, pass A the cache's
own read, pass B for the trial what the neighbouring copy reads, kept by `noprune`. In the
simulation the core is the same: the dumps of Quake II's frame q2_620, Quake III's q3_945 and
Descent 3's steam at 800 x 600 are identical byte for byte (pictures and clock counts), and
the cache's own test bench gives the same counts. Two experiments, whole compiles
(`build.sh asm`), on build host A and build host B:

- **e2**, the cache and a dummy second texture path (the second stage's LOD unit, four tap
  units, eight decoders, the bilinear and the trilinear blends, kept by `noprune`): does not
  fit. 42,475 ALMs needed of 41,910, 4,284 LABs of 4,191, 107 DSP blocks of 112; all eight
  seeds stop in the fitter.
- **e1**, the cache alone: 37,600 to 37,720 ALMs (90 %; today's core 36,507), 67,153 registers
  (+4,800), 493 RAM blocks (+8), 4,183 to 4,190 of the 4,191 LABs touched. The cache needs
  3,684 ALMs instead of 2,630 and keeps 9,003 registers instead of 4,070. Worst slack over the
  four corners (today's core: +0.294 ns at 100 MHz):

| Seed | 100 MHz | 200 MHz | hold | HDMI |
|---|---:|---:|---:|---:|
| 2 | -0.302 | +0.005 | -0.391 | +0.298 |
| 3 | +0.155 | +0.074 | -0.353 | +0.098 |
| 4 | -0.583 | -0.761 | -0.456 | +0.293 |
| 5 | -0.403 | +0.106 | +0.016 | -0.153 |
| 6 | -0.077 | +0.026 | +0.004 | +0.182 |
| 7 | -1.096 | -0.324 | +0.019 | -0.548 |
| 8 | +0.412 | +0.016 | -0.009 | -0.679 |

(Seed 1 was still routing after two hours and fifty minutes and was stopped.) No seed passes
everything; seed 3 meets every setup and fails hold. What fails (path reports of seeds 2 to 8,
`quartus_sta` with a script of our own on the finished compiles):

- **The crossings between the two clocks** pay 0.8 to 0.9 ns of clock skew in the slow corners
  (0.4 ns in the fast ones): the PLL's two outputs share no clock path after the VCO, so the
  analysis takes the full spread of both networks; against setup in one direction of a
  transfer and against hold in the other. In half a core clock that leaves about 4 ns, and the
  crossings had 3.7 to 4.8 ns of routing: the address registers at 100 MHz sit near the logic
  that feeds them, the 200 MHz ones next to the RAM blocks, the area around the blocks full.
- **Holds the fitter left**: the tag RAMs' outputs into the core's registers (200 to 100 MHz),
  down to -0.46 ns: the same skew, the other way round.
- **Inside the 200 MHz half**: a RAM block's output register to the register that takes A's
  word, up to 5.0 ns of routing (seed 4); the phase register into the enables of its slice
  (seed 7).
- **Two of my own making**, as I read it then: every slice took the core's phase toggle at
  both edges of the 2x clock, one of them the core's own edge; and B's address register took
  the core's register at both edges. (Not so, as round 2 showed: the analysis checks a hold of
  such a path at the core's edge with an enable or without, and the fitter met the phase's
  with delay, keeping +0.29 to +0.50 ns of setup. I had called it a race the analysis cannot
  clear; it is a hold like any other.)
- **The rest of the core** loses 0.3 to 0.6 ns in the fuller chip: the command processor's clear
  rectangle into `msaa` and `st`, the cache's lookup (`ln3` to `ln4`, `ln4` to `a_line`), the
  output queue's RAM into the decoders (seed 7, -1.10 ns).

**Round 2**, built from that: the tags back to their plain RAMs read once a clock (the chip has
the blocks for a second set of them, which pass B now reads, not for a second set of the data
banks), so only the eight data RAMs are double pumped; one phase detector for the cache, the
core's toggle taken at the 2x clock's falling edge (2.5 ns from either clock's rising edges),
then handed on through a register per RAM and one per slice; and everything that crosses
crosses at the middle edges: the core's address registers are taken only there, the registers
the core takes (A's word, and B's through one more register) change only there. The three
frames and the cache's test bench are again identical to the plain core. Eighteen seeds,
sixteen on build host A and two on build host B.

**Round 2's result**: no seed passes everything, but one misses by a single path. Four seeds
stop in the fitter (1, 6, 15, 18: routing congestion; the router has to add about 4,000 ns of
delay for holds and gives up, "Can't fit design in device" at 89 % of the ALMs); seed 11 was
still routing after two hours and was stopped. 37,182 to 37,416 ALMs, 525 of the 553 RAM
blocks (95 %: the second set of tags is 32 of them), 91 DSP blocks.

| Seed | 100 MHz | 200 MHz | hold | HDMI |
|---|---:|---:|---:|---:|
| 2 | -0.348 | -0.121 | +0.079 | +0.216 |
| 3 | -0.089 | -0.142 | -0.380 | +0.190 |
| 4 | +0.087 | -0.072 | +0.079 | +0.306 |
| 5 | +0.049 | +0.126 | +0.063 | -0.494 |
| 7 | -0.155 | -0.517 | +0.076 | +0.407 |
| 8 | -0.350 | +0.036 | -0.059 | +0.161 |
| 9 | +0.035 | -0.802 | -0.307 | +0.141 |
| 10 | -0.764 | -0.725 | -0.130 | +0.167 |
| 12 | -0.153 | -0.216 | +0.004 | +0.229 |
| 13 | -0.070 | -0.437 | +0.046 | +0.025 |
| 14 | -0.087 | -0.205 | +0.073 | +0.203 |
| 16 | -0.145 | -1.431 | -0.044 | -0.048 |
| 17 | -0.128 | +0.005 | +0.060 | +0.337 |

What fails (path reports of seeds 4, 7, 9, 16, 17):

- **The phase detector**: seed 4's only failing path, -0.072 ns (slow corner, 100 °C; -0.002 at
  -40 °C). The falling edge leaves 2.5 ns, and the skew between the PLL's outputs takes 1.2 of
  them. Seed 7 -0.182 ns, seed 16 +0.035.
- **A slice's phase register into its 34 loads** (the enables of b_s, qa_s, qh and qb_s, and the
  address's choice): seed 7, -0.517.
- **The address's choice into a RAM block**, inside the 200 MHz half: seed 9 -0.802, seed 16
  -1.431 (one path each).
- **B's address from the core** (b_c to b_s): seed 9, setup -0.635 and hold -0.307 on one slice.
- **The rest of the core**, -0.08 to -0.35 ns in several seeds (the record fetch's queue count
  into `res`, the scanout's `vx` into `syb`, `rg_p2` into `r_pc2`, the texture environment), and
  the HDMI clock in seed 5, -0.494 (the framework's part of the chip, pushed aside).

Seed 5 meets both of the core's clocks (+0.049 and +0.126) and loses the HDMI's; seed 17 misses
by 0.128 ns at 100 MHz.

**Round 3**, built from that: the phase taken at the 2x clock's rising edge (5 ns, and a hold
at the core's edge that the fitter meets with delay), once for the cache; a slice's phase
register in two (11 loads for the address, 8 for the words' enables); b_s and qh take what they
are given at every edge (what they take at the other edge is never used). The three frames
and the cache's test bench are identical to the plain core again. 34 seeds: 24 on build host A, two on
build host B and, from 17:00, eight on build host C.

**Round 3's result**: five seeds pass everything, every setup and every hold in the four
corners (3, 5, 17, 22 and 28; `build.sh` exit 0), of the 28 that finished. Three stop in the
fitter as in round 2 (6, 7 and 32, "Can't fit design in device"); three were still routing after
one and a half to two hours and were stopped (13, 20 and 34). 37,154 to 37,325 ALMs (89 %), 525
of the 553 RAM blocks, 91 DSP blocks. The failing seeds were not looked at path by path.

| Seed | 100 MHz | 200 MHz | hold | HDMI |
|---|---:|---:|---:|---:|
| 1 | +0.019 | -0.050 | +0.064 | +0.227 |
| 2 | +0.372 | -0.247 | +0.064 | +0.251 |
| **3** | +0.002 | +0.116 | +0.000 | +0.254 |
| 4 | +0.079 | -0.068 | -0.399 | +0.122 |
| **5** | +0.337 | +0.088 | +0.024 | +0.276 |
| 8 | -0.059 | +0.018 | +0.008 | -0.038 |
| 9 | -0.004 | +0.275 | -0.652 | +0.152 |
| 10 | -0.061 | -0.458 | +0.074 | +0.233 |
| 11 | -0.703 | +0.191 | -0.162 | +0.163 |
| 12 | -0.098 | +0.180 | +0.063 | +0.183 |
| 14 | -0.209 | -0.755 | +0.068 | +0.359 |
| 15 | -1.393 | -0.435 | -0.725 | -0.365 |
| 16 | +0.318 | -0.640 | +0.026 | -0.515 |
| **17** | +0.219 | +0.072 | +0.070 | +0.151 |
| 18 | -0.015 | +0.091 | -0.227 | +0.258 |
| 19 | -0.234 | +0.044 | +0.056 | +0.195 |
| 21 | -0.148 | -0.600 | +0.062 | +0.151 |
| **22** | +0.062 | +0.047 | +0.003 | +0.136 |
| 23 | +0.183 | -0.138 | +0.058 | +0.380 |
| 24 | +0.139 | +0.033 | -0.374 | +0.134 |
| 25 | -0.464 | -0.066 | -0.051 | -0.053 |
| 26 | -0.068 | -0.280 | +0.060 | +0.281 |
| 27 | +0.220 | -0.116 | +0.041 | +0.171 |
| **28** | +0.152 | +0.083 | +0.009 | +0.300 |
| 29 | -1.593 | +0.097 | -0.199 | +0.296 |
| 30 | -0.201 | -0.535 | +0.055 | +0.215 |
| 31 | +0.227 | -0.030 | -0.005 | +0.297 |
| 33 | -0.268 | +0.007 | +0.083 | +0.375 |

(The hold column is the worst hold of any clock.) Seed 17 has the most room everywhere: no
slack under +0.070 ns (the 200 MHz half's setup +0.072 in the slow corner at 100 °C, the core's
hold +0.070 in the fast corner at -40 °C; the core's setup +0.219, the HDMI's +0.151). Seed 5
has more setup (+0.088 at 200 MHz, +0.337 at 100 MHz) and less hold (+0.024, one of the
framework's clocks).

**On the device**, round 2's seed 4 (its one failing path 0.072 ns short in the slow corner at
100 °C; `ALLOW_TIMING_FAIL=1` for its cores, a trial on the dev card, never a release): the
acceptance session (`tools/core/device_session.sh`, MODE=ring, the core as
`/media/fat/_Other/PinedraDP.rbf`) passes all 32 checks. The 13 scenes and their bins, ten frames of
Quake II and nine of Descent, every framebuffer word as the model's. The frames' periods are
those of the plain core's last acceptance run (0.10.1, 2026-11-13) within -0.55 to +0.52 %
(mean -0.08 %): the same core, as the simulation says. HDMI as the transmitter sends it:
59.96 Hz, TMDS PLL locked; the frames looked good on the TV. A Quake II
core from that compile is on the dev card as the menu's "Quake II DP"
(`pinedra/q2dp/Quake II.rbf`); Quake II on it at 100 Hz (`hz=100`, the screen measured at
100.17 Hz; 640 x 480, 4x multisampling, the vertical sync on) runs perfectly.

**On the device, round 3's seed 17** (timing met, no override): the same session passes all 32
checks, every framebuffer word as the model's. The frames' periods are the plain core's within
-0.34 to +1.74 % (mean +0.16 %) and round 2's seed 4's within -0.38 to +1.69 %. HDMI 59.96 Hz,
TMDS PLL locked. Its Quake II core (`build.sh cores` without `ALLOW_TIMING_FAIL`) took round 2's
place as the dev card's "Quake II DP"; Quake II on it at 100 Hz, the transmitter at 100.01 Hz.
So the double-pumped cache closes in the whole chip by the release rule, five seeds in 28. What
it is for, the second texture stage's read in the same clock, still needs room: e2 above did not
fit.

## What each area saver frees (2026-11-17)

To make room for the second texture path, what each saver frees was measured. Each saver is a switch in the core's sources (off by default). With the switches in
and none set, the three frames' dumps are the plain core's, byte for byte. Whole compiles on
round 3's core (`PND_TEX_DP`), seeds 1 and 2 each, against round 3's seeds 1 and 2 (37,302 and
37,243 ALMs). The switches are measurements, not designs:

- `PND_SAVE_NOMS`, no multisampling: the mode bit held at 0 and the lanes' banks one sample a
  pixel. The sample logic of the walker, the stepper and the depth copy goes by itself.
  Quake II's q2_620 (captured with 4x) comes out with 23,446 pixels different, its edges.
- `PND_SAVE_AFFINE`, colours and fog without perspective correction: the dividers keep only the
  texture coordinates (no colour products), and the stepper's colour planes keep 25 bits of
  value (UNORM8 with 13 fraction bits) and 24 of slope instead of 65 and 48. For the area only:
  the setup still makes today's planes, so the pictures have wrong colours.
- `PND_SAVE_NARROW`, colours still divided, with 18-bit mantissas and 18 x 18 products; the
  colour planes 32 bits of value and 36 of slope. q2_620: 247 pixels different.

| Saver | ALMs, seeds 1 and 2 | freed | RAM blocks | DSP blocks | timing |
|---|---:|---:|---:|---:|---|
| none (round 3) | 37,302, 37,243 | | 525 | 91 | |
| no multisampling | 32,710, 32,701 | 4,567 | 442 | 91 | both clean |
| affine colours | 35,317, 35,118 | 2,055 | 518 | 81 | both clean |
| narrower colours | 36,236, 36,372 | 968 | 523 | 91 | seed 2 clean |
| no multisampling, affine colours | 30,522, 30,467 | 6,778 | 435 | 81 | both clean |
| no multisampling, narrower colours | 31,564, 31,538 | 5,721 | 440 | 91 | both clean |

Where it comes from (seed 1 against round 3's seed 1, the fitter's table by entity):

- **No multisampling.** The walker -1,103 ALMs (24 sample tests a clock become 6). Each lane
  -1,134 and -1,157 (one sample's tests instead of four, the expander never splits a pixel;
  26 RAM blocks each). The stepper -573 (the sample depths), the depth copy -142, the texture
  unit's queues 19 RAM blocks (the samples' depths travel through them).
- **Affine colours.** Each divider -478 (five products and their shifts), the stepper -936,
  the record preparation -86.
- **Narrower colours.** The dividers -119 and -110 (Quartus kept a DSP block for each 18 x 18
  product), the stepper -742.

The framework's "PLL table" is not a table: it is Intel's PLL Reconfig block, through which
main sets the HDMI pixel clock for every mode. In seed 17 it is 1,032.5 ALMs and 680
registers. A fresh agent (clean room) measured trimmed uses in copies of seed 17's compile, by
the block's own figure (the chip's total moves by up to 280 ALMs between compiles of the same
core):

- **51 ALMs freed (timing clean):** the block is passed only the addresses that main's writes
  need, so the rest become unreachable. That removes the phase-shift unit, the manual,
  MIF and VCO paths, and the mode register.
- **59 ALMs freed:** the same, and main's writes of N, bandwidth and charge pump are dropped,
  since they only repeat the PLL's own settings. This relies on main always sending the same
  values.
- **Nothing freed:** forcing the C counter's select to counter 0.

The bulk is the block's 18 counter slots, which Intel's block keeps by design: registers and
lookup cells marked to be kept, which the fitter fills with the physical counter of the
output. They are about 840 ALMs. A copy of Intel's core cut down to one slot came to 191 ALMs;
that is not a usable design (Intel's code changed, and it depends on which counter the fitter
gives the output).

**Dual texturing**, the dummy second texture path of e2 (`PND_TEX_DP2`) on round 3's cache:

| With | ALMs | full | timing |
|---|---:|---:|---|
| no saver | 42,076 needed (4,248 of 4,191 LABs) | 100 % | does not fit |
| affine colours | 40,723 | 97 % | -0.754 ns (seed 2; Quartus crashed on seed 1) |
| no multisampling | 35,960, 35,838 | 86 % | seed 2 clean, seed 1 -0.008 |
| no multisampling, narrower colours | 35,052 | 84 % | seed 1 clean (Quartus crashed on seed 2) |
| no multisampling, affine colours | 33,902, 33,819 | 81 % | seed 1 clean, seed 2 -0.144 |

DSP blocks 107 of 112 with today's colours, 97 with affine ones; RAM blocks 442 to 449 without
multisampling. The dummy path lacks what the dividers and the stepper need to hand on both
stages' coordinates at once (two more products a divider, two more of the stepper's slots):
by estimate some 700 ALMs and 4 DSP blocks more (111 of 112 with today's colours). So dual
texturing fits only without multisampling, and then with today's colours at about the
fullness of today's core. Not measured: two samples a pixel instead of four.

**Two samples a pixel.** Wanted: the variant with 3dfx-style colours, but with 2x multisampling, together with whatever can be optimised in the existing code. `PND_SAVE_MS2`: multisampling with two samples at (-4, -4) and (4, 4) in 1/16 px from
the center. It changes the walker's sample offsets, the stepper's sample depths (d1 = -d0), the
lanes' banks (two samples, 64 bits), the coverage masks (alpha to coverage: none below 96, one
below 224, both above) and the resolve (the mean of two). In the simulation q2_620 (captured with
4x) comes out with 17,098 pixels different, its edges (23,446 without multisampling). Same
compiles:

| | ALMs | freed / full | timing |
|---|---:|---:|---|
| two samples | 34,533, 34,627 | 2,692 freed | neither seed clean (-0.044, -0.160) |
| two samples, affine colours | 32,356, 32,182 | 5,003 freed | seed 1 clean, seed 2 hold -0.039 |
| dual texturing, two samples | 37,536 | 90 % | -1.105 ns (seed 1) |
| **dual texturing, two samples, affine colours** | 35,521 to 35,683 | **85 %** | **6 of 14 seeds clean** |

The last is the combination chosen: 16 seeds (eight on build host A, eight on build host C), Quartus
crashed on two of them (seeds 13 and 14, "Segment Violation", as on two of the earlier dual
texturing compiles). Clean: seeds 5, 8, 9, 10, 11 and 16 (worst +0.020 to +0.286 ns), against
5 of 28 for today's core at 89 %. DSP blocks 97, RAM blocks 442 to 449.

The real design against the dummy path. The dividers and the stepper hand on both stages'
coordinates at once, two more products a divider and two more of the stepper's slots: some 800
ALMs and 4 DSP blocks. One level-of-detail unit is enough for both stages, since a quad's level
of detail is taken at its row 1 and the unit is free at row 0. The dummy has two, so the real
design is some 615 ALMs smaller there (tex_lod: 615 ALMs in seed 1 of the affine compile). Net
about +200: 86 % full.

**The choice (2026-11-17, evening), after comparison pictures from the model** (Duke Nukem
3D's first street captured on the device, Descent's Alpha room, a lit test room; today's colours
against screen-linear ones, with and without fog): fog stays perspective-correct; screen-linear colours are not as nice as those before, a trade accepted for the speed. So: dual texturing, two samples a pixel, and r, g, b, a screen-linear
with fog as today (`PND_SAVE_AFFC`). What the pictures showed:

- **Duke Nukem 3D** draws every wall and floor as one polygon, with white vertex colours and its
  shading by distance as fog: screen-linear colours change nothing (0 pixels), screen-linear fog
  bends the street's shading into a dark wedge along the polygon's diagonal (66.7 % of pixels,
  up to 57 of 255 levels).
- **Descent** (vertex-lit walls): 26 to 37 % of the pixels differ, by up to 26 to 34 levels, on
  walls that run past at a steep angle.
- **A lit room** (two triangles a surface, one light): 52.9 %, up to 107 levels.

Colours alone free 1,727 ALMs and 8 DSP blocks (seeds 1 and 2: 35,465 and 35,625), fog's share of
the 2,055 is about 330 ALMs and 2 DSP blocks. Dual texturing, two samples, colours alone: 35,762 to
35,932 ALMs (85.5 %), 99 DSP blocks; seed 4 of four clean (seed 2 hold -0.347, seeds 1 and 3
setup -0.334 and -0.157).

**Three optimisations found in the existing code**, each first as a switch, simulated on ten ring frames (seven of
Quake II, three of Descent) and compiled:

- **The stepper's first pixel.** Its eight attribute values were registered at 65 bits for a
  clock before the saturation to 28 bits (pixel 1 needs its add there); now the 28-bit mantissas
  are taken a stage early.
- **The walker's depth bound.** The walker added z_p0 and z_kbox (65 bits each) and saturated;
  now the renderer hands it the 24-bit result.
- **The next record's planes, held once.** The renderer keeps them in its record registers and
  record_prep's results, and the stepper copied them into a pending context. With the stepper
  taking them at its switch straight from the renderer, the renderer may start the next record's
  groups only after the switch.

The first two are the core bit for bit: the ten frames' dumps identical, clock counts included.
Together they saved 287 ALMs in dual texturing with two samples and affine colours (seeds 1 and 2:
35,422 and 35,309 against 35,675 and 35,631), and both seeds passed timing where the same seeds
without them had not. With the colours alone affine (the fog divided) the same two seeds came out
128 ALMs fuller (35,935 and 36,026 against 35,871 and 35,827; seed 2 clean, seed 1 -0.496 ns):
what the pair saves lies within the spread between compiles (some 150 ALMs either way); what is
certain is the registers they remove, about 470. The third draws the same pictures, but Quake II's frames take 3.0 to
3.9 % more clocks (Descent's -0.8 to +0.6 %): small records follow each other faster than a
record's groups stream in once the stream must wait for the switch. It saves about 450 ALMs
(seed 2 of today's core: 36,721 against 37,169 with the first two). (A first timing run had let
the stream start in the clock before the stepper registered its pending record, and gave 0.3 to
0.9 %; the real build then drew wrong pictures, which showed the gap.) Taken: the first two, not the third. The first two are now the core's code, the
default build checked again bit for bit on thirteen frames; the third is gone from the sources.

**Step 1 done (the same evening): the specification and the model.** `doc/SPEC.md` D28 (colors
screen-linear, class A at 17 fraction bits, slopes SAT_26; fog stays class C) and D29 (two samples,
`(-4,-4), (4,4)`, alpha to coverage over 0 to 2 samples, the resolve the rounded mean), with
§9.3.5, §9.3.7, §9.3.8, §9.5.1, §9.6, §9.7, §9.10, §9.12 and appendix D. The model
(`model/pinedra`: setup, interp, raster, tilebuf, gpu) follows; ten of the thirteen golden scenes
re-recorded (every multisampled or vertex-colored one). The test suite: 74 pass; the two that run
the setup unit's microcode against the model fail until step 2 changes the microcode
(`rtl/setup/setup_ucode.py`: class A colors without the products by `rhw`, 17 fraction bits,
SAT_26 slopes).

**Step 2, the core (the same night).**

- **Setup.** `rtl/setup/setup_ucode.py` gives the colors class A: their planes from the vertex
  values themselves, with no product by `rhw` and no group exponent. The quantizer has two more
  classes (17 fraction bits; for the slopes saturation at 26 bits instead of 48), so its class
  field is 2 bits (92-bit instructions). Header word 1 carries 0 in the colors' E fields.
- **Stepper** (`quad_planes.sv`). The colors' planes keep 30 bits of value and 26 of slope, and
  the slot leaves as the color itself. Two samples: d0 = -4 C1 - 4 C2, sample 1 at -d0 (the d1
  pipeline is gone).
- **Divider.** It is the unchanged generic `persp_divide`, now with one C plane (the fog); the
  colors wait beside it in the metadata's delay RAM.
- **Two samples.** The walker has two sample offsets, (2,2) and (6,6) in 1/8 px, and one
  multiple of the slopes (3x) instead of three. The lanes' banks are two samples wide; alpha to
  coverage and sample coverage use `(v + 64) >> 7` and the masks 00, 01, 11; the resolve is
  `(s0 + s1 + 1) >> 1`. The formats keep room for four samples, and samples 2 and 3 are 0.
- **The measurement switches are gone.** `PND_SAVE_*` described the alternatives; their figures
  are above.

Checked against the model of D28 and D29:

- the Python suite (76 of 76, the microcode against the model included);
- the benches of the setup unit and its binary32 part, the stepper, the walker, the pixel lane
  and the divider;
- `tb_tile_renderer` and `tb_core_top` (two scenes each);
- `tb_core_ring`: all 13 golden scenes, and twelve game frames, each drawn again by the model from
  its ring and memory (`$PND_WORK/tmp/step2/newexpect.py`): seven of Quake II, three of
  Descent, Quake III's q3_945, Descent 3's steam.

Every framebuffer word and every bin is as the model's. The frames take 0.5 to 1.2 % fewer clocks
than with four samples (q2_620 2,074,756 against 2,096,085; q3_945 2,895,411 against 2.93 M;
steam 1,984,671 against 2.00 M). The double-pumped cache's build gives the same dumps (q2_620,
q3_945, steam).

**Step 2's compiles** (the own framework, `$PND_WORK/tmp/dpx/dpx_sweep.sh`, four seeds each):
the plain core 31,442 to 31,548 ALMs (75 %), 83 DSP blocks, 431 RAM blocks, three seeds of four
clean (seed 3 misses a hold by 18 ps); with the double-pumped cache of the trial 32,173 to 32,350
ALMs, 471 RAM blocks, all four clean; with the trial's dummy second texel path besides 35,526 to
35,665 ALMs (85 %), 99 DSP blocks, 478 RAM blocks, one seed of four clean.

## Two textures a clock: two caches, or one cache read twice a clock (2026-11-17)

Step 3 of the plan, without a trial of step 2 on the device first, and in both versions: two caches, and one cache read at 200 MHz. Both are in the sources; the define `PND_TEX_DP` builds the second.

- **3a, a row's two stages at once.** The stepper (`quad_planes.sv`) sends a row once, with both
  stages' coordinates (ten slots; the stage field and the second emission are gone), the divider
  carries W, both stages' s, t and the fog, and `tex_lod` gives stage 1's level a clock after
  stage 0's. The texture unit's pass generator issues a row's passes on two paths: path 0 stage
  0's (an empty pass for a row without stage 0, so every row goes through it in order), path 1
  stage 1's, one a clock on each (a trilinear stage takes two). In 3a the passes behind the
  generator still went through the one cache one a clock.
- **Two caches** (the default build, the design I proposed). Each path has its own tap units,
  skid, cache, decoders and filters: path 0's cache (`tex_cache`, 512 pairs in its queue) holds
  stage 0's texels, path 1's (256) stage 1's, both at the core's clock. Their fills share the
  unit's one memory port: when both ask, the reads are taken in turn, and a FIFO of one-bit names
  sends each read's eight beats to the cache that asked (the core's arbiter takes a read's address
  in the clock it accepts it, `ddr_arb.sv`, so the read shown may change while the port is busy).
  A row's two results meet in a FIFO per path (64 rows) in front of the texture environments; a
  cache waits while its path's FIFO could not take what is on its way.
- **One cache read twice a clock** (`PND_TEX_DP`: `tex_cache_dp`, in `rtl/texture/tex_cache.sv`
  because the own framework's file list names the files). A group is what both paths issued in
  one clock: half A (stage 0's pass) and half B (stage 1's), sixteen taps. One directory with
  sixteen copies of the tags (every tap its own, as before), one set of data banks that
  `tex_ram_dp` reads twice in each core clock at clk_2x (200 MHz: A in the first half of the
  clock, B in the second; B's words come a clock after A's, and A's wait for them): the 16 KB of
  lines serve both stages. A 4-way set holds at most four lines of a pair, as before, but a group
  could need eight; so a group whose halves read a common set goes in as two groups, its A half,
  then its B half, and the argument for a free way holds. That overlap is found before the
  group's skid (64 comparisons of 6-bit set numbers). The trial's code in `tex_cache` is gone.

Checked against the model, both builds: all 13 golden scenes, the twelve game frames of step 2,
and three more drawn again by the model from their captures (Descent 3's fire and Elite Force's
"extreme" at 800 x 600, Tomb Raider's cave at 960 x 540 with multisampling, now two samples):
every framebuffer word and every bin as the model's, none of the unit's and the cache's
simulation checks firing. Clocks a frame (the Quake II and Quake III frames at 1024 x 768):

| Frame | Step 2 | 3a | Two caches | One cache, 200 MHz |
|---|---:|---:|---:|---:|
| Quake II 100 | 1,461,953 | 1,356,722 (-7.2 %) | 1,209,916 (-17.2 %) | 1,223,860 (-16.3 %) |
| Quake II 250 | 1,603,972 | 1,497,699 (-6.6 %) | 1,344,236 (-16.2 %) | 1,369,372 (-14.6 %) |
| Quake II 500 | 1,925,151 | 1,812,779 (-5.8 %) | 1,652,736 (-14.2 %) | 1,672,357 (-13.1 %) |
| Quake II 620 | 2,074,756 | 1,887,315 (-9.0 %) | 1,750,732 (-15.6 %) | 1,773,482 (-14.5 %) |
| Quake II 750 | 2,054,372 | 1,929,597 (-6.1 %) | 1,634,835 (-20.4 %) | 1,647,916 (-19.8 %) |
| Quake II 1500 | 1,703,510 | 1,556,792 (-8.6 %) | 1,245,938 (-26.9 %) | 1,258,835 (-26.1 %) |
| Quake II 2500 | 1,328,481 | 1,220,586 (-8.1 %) | 1,069,315 (-19.5 %) | 1,075,205 (-19.1 %) |
| Quake III 945 | 2,895,411 | 2,854,663 (-1.4 %) | 2,526,177 (-12.8 %) | 2,588,449 (-10.6 %) |
| Descent 3 steam, 800 x 600 | 1,984,671 | 1,792,623 (-9.7 %) | 1,678,966 (-15.4 %) | 1,682,373 (-15.2 %) |
| Descent 3 fire, 800 x 600 | 2,577,428 | 2,396,496 (-7.0 %) | 2,285,546 (-11.3 %) | 2,292,973 (-11.0 %) |
| Elite Force extreme, 800 x 600 | 1,731,544 | 1,639,514 (-5.3 %) | 1,435,519 (-17.1 %) | 1,442,696 (-16.7 %) |
| Tomb Raider's cave, 960 x 540 | 1,952,768 | 1,952,768 (0.0 %) | 1,954,671 (+0.1 %) | 1,952,957 (0.0 %) |
| Descent 8000 | 1,609,494 | 1,609,494 (0.0 %) | 1,609,916 (0.0 %) | 1,609,816 (0.0 %) |
| Descent flight 4705 | 1,655,695 | 1,655,695 (0.0 %) | 1,655,821 (0.0 %) | 1,655,734 (0.0 %) |
| Descent flight 9000 | 1,644,793 | 1,644,793 (0.0 %) | 1,644,812 (0.0 %) | 1,645,012 (0.0 %) |

What two stages a clock buy is in the frames whose walls carry two textures (Quake II's and
Quake III's lightmaps, Descent 3's and Elite Force's); a frame of single textures (Descent,
Tomb Raider) takes as long as before. The one cache takes 0.2 to 2.5 % more clocks than the two:
the 16 KB of lines serve both stages, a group waits at L4 while any of its sixteen taps misses
(one allocator for both stages' lines), and of the groups with both stages 2.5 to 4.8 % go in
as two (counted in six frames: Quake II 620 20,008 of 487,585, Quake III 945 29,023 of 618,665,
Descent 3's steam 8,249 of 331,287, its fire 15,564 of 324,468). Quake III, whose frame misses the
most, shows it most. At 100 MHz Descent 3's steam is 16.8 ms a frame at
800 x 600 (59.6 a second; it was 20.4 ms on the device), its fire 22.9 ms (43.7), Elite Force's
extreme 14.4 ms (there the game's own thread, busy for the whole frame at 37.7 frames a second, is
what limits it).

The compiles (the own framework; two caches on build host A, twelve seeds; the one cache on build host C,
eight seeds):

| Build | ALMs | RAM blocks | DSP blocks | Seeds clean |
|---|---:|---:|---:|---|
| Step 2 | 31,442 to 31,548 (75 %) | 431 | 83 | 3 of 4 |
| Two caches | 38,221 to 38,297 (91 %) | 553 of 553 | 103 | 3 of 12: seeds 1 (+0.007 ns), 8 (+0.151), 11 (+0.285; holds +0.059) |
| One cache, 200 MHz | 37,466 to 37,964 (90 to 91 %) | 524 | 103 | 0 of 8 |

The two caches take every RAM block of the chip (each `tex_cache` about 120: 32 tag RAMs, 56 of
data, 7 for its lookup buffer, 5 to 10 for its queue, 8 for its output FIFO) and two seeds of
twelve do not route; of the other ten, three meet every clock, the rest miss by 0.13 to 9 ns or a
hold by up to 0.5 ns. The one cache needs 29 RAM blocks and 300 to 800 ALMs less, and meets no
clock on any seed: one does not route, and on the other seven the core's clock misses by 0.31 to
9.1 ns, the 200 MHz one by 0.06 to 4.8 ns on six of them. Seed 2's worst paths are the congestion's, not the double pumping's alone:
the renderer's record logic (`rg` to `r_bx0`, -0.756 ns), the cache's tag compare into L4 (-0.38),
the head's addresses into the RAMs' slices (-0.31), a bilinear filter's product (-0.25). So the
two caches are the faster design, the one that closes and the one without a second clock; what
they cost is the last RAM blocks.

**On the device (2026-11-18).** Seed 11 of the two caches (`_Other/PinedraDT.rbf`, `fdb527c9…`) against the core
the benchmarks have used since 2026-11-15 (the own framework's plain core 0.12.0,
`_Other/Pinedra.rbf`, `73efb485…`), both with driver 0.5.22 (`022c27e8…`), the board at 1000 MHz,
one run a cell (`tools/bench/bench.py`, `$PND_WORK/bench/20261118-0105` and `-0108`). Quake
II's timedemo:

| Size | 0.12.0 | Two caches | |
|---|---:|---:|---|
| 640 x 480 | 110.8 fps (core 8.52 ms) | 119.9 fps (7.47) | +8 % (the CPU's 13 ms over two cores limits it) |
| 800 x 600 | 81.1 (12.00) | 93.8 (10.35) | +16 % |
| 1024 x 768 | 54.6 (18.15) | 64.5 (15.19) | +18 % |
| 1280 x 720 | 46.8 (21.16) | 55.0 (17.86) | +18 % |
| 1920 x 1080 | 22.8 (43.76) | 27.0 (36.98) | +18 % |

Descent 3 at 800 x 600 (`PND_TEX16=1`, the saved games as on 2026-11-16, `$PND_WORK/tmp/d3load.sh`):
the steam 20.40 ms a frame (49.0 a second; 2026-11-16: 20.4) against 17.27 ms (57.9), the fire
26.14 ms (38.3; 26.1) against 23.24 ms (43.0), both the core's time. Six captured frames run on
the device with the new core (`tools/core/run_ring.py`) are the model's word for word: Descent 3's
fire 2.278 M clocks a frame, its steam 1.674 M, Elite Force's extreme 1.442 M, Tomb Raider's cave
(two samples) 1.894 M, Quake II 620 1.778 M, Quake III 945 2.562 M, within 3 % of the simulation.
The bench's check of MiSTer's own scaler (`SCALER STOPPED`) fires with both cores: the own
framework keeps no such buffer, so the check does not apply to it; the HDMI transmitter's was OK
in every run.

**Core 1.0.0 compiled (2026-11-18).** The committed sources (af039fa: the two caches, identity
level 13, `v1.0.0`) in twenty seeds (`REMOTE_DIR=pinedra-fw-v1 tools/probe/own_sweep.sh`, build host A 1 to
12, build host C 13 to 20): 37,909 to 38,003 ALMs (the trial compile of seed 11 still had the
trial's ports in the texture unit and the cache: about 300 more). Two seeds meet every clock: 19
(the core's clock +0.122 ns, HDMI +0.291, holds +0.083; `741ca7c9…`) and 20 (+0.013, holds
+0.030); seeds 12 and 13 do not route (the fitter's last attempt fails), the others miss by 0.01
to 6.4 ns or a hold by up to 0.6 ns. Seed 19's cores are on the dev card in place of the trial's
(`_Other/PinedraDT.rbf`; the menu's "Quake II DT" and "Descent 3 DT", taken out again the same
day), the device reading identity level 13, and since the same day every game's (the 27 of `fpga/confstr/cores.txt`; the 0.12.0 files they
replaced in `$PND_WORK/mister-sd-backup/cores-0.12.0-20261118`, the compile in
`$PND_WORK/rbf/own_100_seed19`). The same morning the dev card froze (ping answered, nothing else; it was switched off and on) after Descent 3 had run six and a half hours on seed 19's
core with the ARM at 1000 MHz; what froze it is not known, nothing of it survives the restart.

## Reproducing

```
sim/core_ring: make OBJ=obj_1t obj_1t/Vtb_core_ring
per frame dir (gen_trace_ring.py output): Vtb_core_ring +prof [+busy=N] [+lat=N] [+frames=3] > prof.txt
python3 budget.py NAME=prof.txt ...              detail, floors, work
python3 budget.py --summary NAME=prof.txt ...    one row per frame
```

On build host A: `~/pinedra-frames/run_ring_prof.sh ring/*` (`ARGS=+busy=2 TAG=_b2`
for the second memory model, `ARGS=+frames=2` for the period with frames in
flight: "frame period" in the output; `+frames=3` is the one that matches
the device). `+lat=N` sets the memory's read latency (14).

On the device: `tools/core/pack_ring_frame.py DIR OUTDIR` per frame (on build host A,
where the frame dirs are), the packed dirs into
`$PND_WORK/frames/`, then `tools/core/device_session.sh
$PND_WORK/frames/*` (directories run as game frames:
fence times, period, framebuffer against the model).

The shared DDR3 (no game may run): `pack_ring_frame.py DIR OUTDIR --frames 40`,
`mister_mem.py load` its `device.blob.gz`, then `gpu_loop.py RING_WORDS FENCE_ADDR LAST_FENCE
SECONDS` beside `rambw 2 0` or `rambw hog SECONDS CPU` (`make arm` in `driver/`);
`$PND_WORK/bench/20261106-ddr-share/ddr_share2.sh` is the whole sequence.

## A rectangle primitive (2026-12-01): measured, not worth building

An Atomiswave core for the MiSTer (GPL 3; read for its ideas only) draws a screen-aligned
sprite as one rectangle instead of two triangles, so each pixel is walked once. Here a sprite is two
triangles, and each walks the sprite's box: the second triangle's left half is empty quads, and the
quads along the diagonal are shaded twice. `tools/core/rect_model.py` finds the pairs in a captured
frame (two neighbouring triangles sharing two corners whose four corners lie on two x and two y
values) and counts their walker work against one rectangle each (`ANY=1`: pairs anywhere in a draw,
the same result here):

| Frame | Triangles in level rectangles | Their share of the area | Quads walked saved | Tile records saved |
|---|---|---|---|---|
| MvC2, fight | 16 % | 3 % | 5.3 % | 9.9 % |
| CvS2, fight | 11 % | 72 % | 7.6 % | 18.3 % |
| CvS2, glow | 0 | 0 | 0 | 0 |
| CvS2, flash | 0 | 0 | 0 | 0 |

MvC2's fight is 93 % rotated or perspective quads (its stages are 3D), and CvS2's two slow scenes are
made of rotated quads and triangles only. The quads saved are mostly empty ones, which the oracle walker
of 2026-11-26 showed to be cheap (removing every empty quad gained 0.5 to 2.5 % of the core's time in
these frames): a rectangle would save perhaps 2 to 3 % in the fights and nothing where the games drop
under 60 frames a second, for an addition to a chip at 98.5 % of its logic. Not built.
