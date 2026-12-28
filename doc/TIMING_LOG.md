# Timing and probe log

> **In this repository:** the log up to the split from Pinedra GPU's repository (2026-12-15): the GL core's
> entries, and the SPEC VR2 core's while it was a branch there. Later entries are in `doc/VR2_RTL.md`. Files it
> names that are not here are the GL repository's. The build hosts are called A, B and C here, and `$PND_WORK` is
> the folder of work files outside the repository.

Measured results of the probe campaign of `doc/TIMING.md` §5, newest first.
Every entry names the commit, the build and the device so it can be
reproduced. Build server: build host A (Quartus 17.0 Lite in docker), device:
DE10-Nano / MiSTer, Cyclone V 5CSEBA6U23I7.

## 2026-12-04 — Core 1.6.0: MiSTer's pads 1 to 5 as events, after the pixel lane's fence and the HDMI stages (PASSED, seed 402 of build host B; for release)

Three sweeps of the GL core (no macros), own framework:

- **The second pad as levels** (f656e80, REMOTE_DIR pinedra-c160, seeds 1-85 on build host A, build host B and build host C): none
  met timing; the closest 18 (-0.012), 47 (-0.053), 19 (-0.059); about one in five did not fit. Path reports
  (`quartus_sta -t` with report_timing in a seed's folder) of eight seeds: the core clock's failures somewhere else each
  time (command processor, texture cache, record fetch, renderer), the HDMI clock's again and again in three places
  (vid_scale ws1 to wv up to -1.0 ns, vid_mask's next counter values to the cell's address -0.27, osd_layer's bit to the
  HDMI lanes -0.77). Against 1.5.0's compile (build host A pinedra-fw s8) the GL build had about 100 registers a pixel lane more:
  VR2's blend jobs outside their fence kept Quartus from taking st2a as the slot memory's output register.
- **The pixel lane fenced (5962076) and a stage more on the HDMI paths (8ad0057)** (pinedra-c160b, 48 seeds): 11 did not
  fit, the core clock met in 3 of 37 (0 of 37 before), HDMI in 12 of 37; seed 150 (build host C) clean: core +0.228, HDMI
  +0.231, hold +0.039, 41,360 ALMs, rbf md5 109b183dc427a644c0c8b183e14d6705. Not released: the second pad's ring
  format, replaced the same night.
- **Pads 1 to 5 as events** (426a02a, 0e30c76; pinedra-c160c, 25 seeds: build host C 200-215, build host A 300-305, build host B
  400-402): 6 did not fit; seed 402 (build host B) clean: core +0.154, HDMI +0.105, worst +0.105, hold +0.051, 41,290 ALMs,
  rbf md5 2fab195beddb25592ef958e8905b79ec; the next best 202 (core +0.127, HDMI +0.041, hold -0.031), 300 (-0.048).

On the dev card with seed 402 (`_Other/PinedraTest160c.rbf`) and the runtime of 1485ba5: six uinput pads
(`ports/tools/pads.py 6`) numbered by their use, SDL's devices 0 to 5 added in order at their first presses, each pad's
own button and both sticks on its own controller only; OpenLara with Turbochop's PR 6 and driver 0.5.70: the second
pad's Start adds the second Lara (split-screen). Seed 300 (-0.048) had shown the same before as a function test.

## 2026-12-03 — Pinedra GPU SPEC VR2: streaming and the drop fix without the tile test, 12 seeds (PASSED, 1 of 12; NOT a released core)

f03e66d with `MACROS="VR2 VR2_NO_TILETEST"` on build host C (pinedra-vr2n), seeds 101-112: seed 101 core +0.127, HDMI
+0.279, hold +0.074, 41,308 ALMs (rbf md5 a4729c54740f2c8f978bab91826a6737); the next best -0.069 (108, hold -0.037),
-0.077 (111), 103 core +0.030 but HDMI -0.458. On the dev card: the 35 saved frames through the ring bit-exact, 45
sessions without a hang, Crazy Taxi streamed with frames 1500, 2100, 2700 against the model (0 of 307,200 pixels differ);
the game killed in the middle of a streamed frame and started again without reloading the core: the session taken,
5,706 frames drawn (the drop fix); the drive at about 48 fps (45 to 54 a window) with the port's thread placement and
NEON FTRV.

## 2026-12-03 — Pinedra GPU SPEC VR2: the triangle-tile test and the drop fix, 42 seeds (FAILED so far: 0 met timing; NOT a released core)

The binner's triangle-tile test (5d650ed, 52 bits with row registers) did not fit: the fitter needed 4,227 LABs of
4,191 in all 12 seeds. Narrowed (65a357b: units of 8192, 41 bits, serpentine walk, one adder an edge) it fits at about
41,350 to 41,460 ALMs of 41,910 (the binner 541 to 894 ALMs), with the session drop fix in the same build. Seeds 1-6 and
8-10 (build host C), 13-15, 17, 18 (build host A): best core -0.386 (seed 1, the tile test's adder: `by0`/`tx` through the operand
mux into `et`). c446d07 put the adder's controls in registers; seeds 21-32 (build host C), 33-38 (build host A): best -0.107
(seed 21, hold -0.019), then -0.350 (37); seeds 23 and 42 did not fit. The failing paths are spread over the design
(command processor, volume walk, sort buffers' RAM outputs, texture combiner, the binner's FIFO pointer, the framework's
control link): congestion at 98.8 %, not one path. f03e66d puts the test behind `VR2_NO_TILETEST` (its seed 101 met
timing, above). Seeds 39-68 (build host A) and 201-224 (build host C) of the test: none met timing (best -0.239, seed 41, hold
+0.028; then -0.278, seed 53, hold -0.044); about 88 seeds of the tile test in all, none clean. Seed 41 on the dev card as a measurement only: the 35 saved frames bit-exact; Crazy Taxi's drive frames that
lose a V-blank waiting for the core's render about 155 against 280 without the test (frames 1500-3600), the core's end
10.3 to 13.7 ms after STARTRENDER (11.8 to 15.4), the drive about 50 fps against 48. The dev card has seed 101 again.

## 2026-12-03 — Pinedra GPU SPEC VR2: the parameters streamed (R9), six seeds (FAILED, 0 of 6; device-tested, NOT a released core)

2966998 on build host C, seeds 1-6: best core -0.040 (seed 6, HDMI -0.140, hold +0.037), then -0.061 (seed 2, hold -0.121);
41,162 to 41,434 ALMs. Seed 6's worst paths: the HDMI scaler (`vid_scale` window to `hB`, -0.140) and the core clock's
spread. Seed 6 went to the dev card for a functional test only, not as a timing-clean core: the 35 saved frames through
the ring bit-exact, 45 sessions without a hang, Crazy Taxi streamed (frames 1500, 2100, 2700 against the model: 0 of
307,200 pixels differ), the drive 27 to 37 fps with the core's end 11 to 19 ms after STARTRENDER. (The sweep's table
also listed a seed 9 at +0.156: a report left in the folder by the 2026-12-02 sweep, not this build.)

## 2026-12-02 — Pinedra GPU SPEC VR2: the trimmed skeleton, two seeds (PASSED, 2 of 2; NOT a released core)

The skeleton core (`MACROS=VR2`) with the decoder's word-serial tokens and the dividers taking stage 0's coordinates
only. Seed 1: core +0.344, HDMI +0.306, hold +0.078, 31,980 ALMs; seed 2: core +0.640, HDMI +0.260, hold +0.025, 31,987
ALMs. 416 RAM blocks, 87 DSP blocks. Against the first skeleton (34,240 to 34,469): the dividers 643 and 624 ALMs (1,002),
the stepper 1,757 (2,426: stage 1's planes gone with their divider inputs), the texture unit 8,037 (8,552), the decoder
1,748 in place (1,877; its output skid 39 instead of 516, the word pick now inside it), the engine 1,494 (1,677).

## 2026-12-02 — Pinedra GPU SPEC VR2: the decoder's tokens a word a clock, probes 30 and 31 again (PASSED alone)

**What.** The decoder handed the engine whole tokens of 704 bits through a two-entry skid (1,414 registers), and the
engine read them a word a clock anyway. Now the decoder sends a token a word a clock ({tag, word index, word}), picked
from the registers that hold the token (the strip's vertices, the parameter's words) until its last word is taken,
through a 40-bit two-entry skid; the engine takes a program's token from word 0 once a bank is free and a header's
fields from its words 1-3 as they come.

**Bit-exact** as before: `sim/vr2_fe` `make random`, `make frames` (the decoder alone, every word the model's),
`make engine` and `make fe` (all 32 streams). Frame 2700 through the whole front end: 925,979 clocks (913,341 before:
the decoder no longer runs two tokens ahead).

**Probes.** Decoder: 111.76 MHz without the output skid (the 22-to-1 word pick into the output), **126.25 MHz, 1,981
ALMs** with it (2,974 before). Engine: **114.36 MHz, 1,571 ALMs** (1,876 before; its worst path now the divider's start,
the operands' mantissa compare into the remainder, which the change did not touch: the placement moved). Together
1,298 ALMs fewer.

## 2026-12-02 — Pinedra GPU SPEC VR2: the lean volume walk, probe 36 (PASSED alone, 115.74 MHz; bit-exact)

**What.** `rtl/vr2/vr2_vol_walk.sv` rewritten for two quads a clock (the lean walker, chosen 2026-12-01). The record comes referred to the tile's first column (record_prep's multipliers do the column offset), so
every offset in the walk is a fixed multiple; edges clamped to 41 bits; one record's constants at a time (the next
record's prep, one edge a clock from the held load, starts when the issue is done with the one before; the pixel stages
read the constants as they are); one running value per edge, the row and column tests three-input sums against
per-record offsets, conservative on values without their low 14 bits (+2 for what the rounding loses). The row stage
keeps each edge's test of rows r and r + 4 registered and only chooses among sums made beforehand (rows r + 1, r + 5,
r + 8): a failing edge that cannot rise further down ends the record, one that still fails four rows on skips four
(each edge's test is monotone in the row). The issue's row end from registered counts; the pixels' W summed in X; the
RAM's output registered (Z1, Z2), so a word's read-modify-write needs no forwarding.

**Against the model** (`sim/vr2_vol`): the random tiles (now also a record whose last row spans the tile followed by a
tiny triangle in that row's last block) and Crazy Taxi's frame 4500 (300 tiles, 12,831 records), every pixel the
model's rule; eight planted faults of ten caught (the other two cost clocks, not pixels: a flat edge ends its record
a few rows later, a row's end is seen a clock later).

**Probe 36** in steps: 77.72 MHz, 3,975 ALMs with two banks of constants (every reader a 2:1 mux); 79.45, 3,092 with one
set; 91.73 and 100.93 with the steps summed beforehand and the slack folded; 106.36 with the row tests out of the loop;
103.85 with W summed in X (the worst path then the RAM's output into its own write port); **115.74 MHz, 3,032 ALMs
(the walker; 3,181 with the probe's registers), 3,174 registers, 5 RAM blocks, no DSP** with the RAM's output
registered. Worst path: Y's 27-bit compare. Frame 4500: 330,475 clocks (the prep is not overlapped with the walk: about
5 of the 26 clocks a record).

## 2026-12-01 — Pinedra GPU SPEC VR2: the volume walk, probes 35 and 36 (FAILED: too large, 52 and 57 MHz; bit-exact)

**What.** `rtl/vr2/vr2_vol_walk.sv`, the opaque modifier volumes' depth-only walk (doc/VR2_RTL.md step 4): blocks of
2 NQ x 2 pixels a clock; a row stage skipping up to four empty block rows a clock, a column stage marking a row's
candidate blocks; per pixel the edges (top-left rule folded into the start value) and the record's 1/w against the
stored R5 code (the code's mantissa shifted into the record's frame: exact); each pixel's {in, parity, tag} kept lazily
(a volume's end costs no clock: a pixel is resolved when another volume hits it or when it is read; a ninth volume in a
tile sweeps the buffer first); the frame's volumes' modes in a table, mode 0 (a volume no header closed) doing nothing.

**Against the model** (`sim/vr2_vol`): random tiles (`make run`, `make run NQ=2`: up to 12 volumes a tile, open volumes,
slivers, axis-aligned edges, pixel-center ties, clusters of tiny triangles in one block, stored depths at the triangles'
own 1/w), every pixel's in-volume bit the model's rule; five planted faults caught (top-left rule, forwarding, > as >=,
no sweep, a tag's mode written early). **Crazy Taxi's frame 4500** (`gen_frame.py`: the model's own volume records and
depth buffer, 300 tiles, 12,831 records): every pixel of every tile the model's; 152,359 clocks with 4 quads, 254,424
with 2 (records as fast as the walk takes them, their memory reads not counted).

**Probes** (build host A, alone): 4 quads **52.24 MHz, 5,680 ALMs, 74 DSP blocks**, 7 RAM blocks; 2 quads **57.03 MHz, 4,573
ALMs, 91 DSP blocks**. The products by a block's column and row offsets (variables) became DSP multipliers on long
paths, and every stage copies the whole record. A lean version (the record referred to the tile's first column so that
those offsets are constant multiples; edges clamped to 42 bits; no products) is estimated at about 3,500 ALMs with 4
quads and 2,600 with 2, against the plan's 1,000 to 1,500 (doc/VR2_RTL.md §5).

## 2026-12-02 — Pinedra GPU SPEC VR2: the slots' accounting at +0x2030, build host C (PASSED, 1 of 12; NOT a released core)

**What:** the renderer's state slots and tile buffers (the stepper's slots held, the slots free, which pixel counts
are not zero, the next slot's two counts) written at +0x2030 with +0x2020 and +0x2028, for a renderer found once on
the device waiting in S_SNAP_SLOT with nothing in flight (one hang in about 75,000 live frames of Crazy Taxi). The bench
checks at every frame's end that no count is left (`sim/core_ring/tb_core_ring.sv`, VR2). Sweep on build host C
(`MACROS=VR2`, six at a time): seed 9 core +0.156, HDMI +0.060, hold +0.047, 41,145 ALMs; seeds 4 (-0.115) and 8
(-0.226) near; seeds 7, 11 and 12 ended without reports; the others -0.56 to -0.93 ns. Seed 9 on the dev card with
Crazy Taxi's port (doc/VR2_RTL.md step 8).

## 2026-12-02 — Pinedra GPU SPEC VR2: the frame loader's done at the frame's start, device diagnostics (PASSED, 2 of 16; NOT a released core)

**What** (7ef02b4): the device hang of a session's later frames fixed (the frame loader's done falls at VR2_TA_FRAME;
doc/VR2_RTL.md step 7), the command processor's, renderer's and front end's states written at +0x2020 and +0x2028 at
every refresh (the input bridge), VR2_TA_FRAME no longer a bad opcode. Two sweeps (build host A, `MACROS=VR2`):

| seed | core | HDMI | worst | hold | ALMs |
|---|---:|---:|---:|---:|---:|
| 2 | -0.208 | +0.240 | -0.208 | +0.097 | 41,387 |
| 6 | +0.207 | +0.012 | +0.012 | +0.074 | 41,377 |
| 13 | +0.057 | +0.009 | +0.009 | +0.068 | 41,443 |

(the other thirteen between -0.23 and -1.63 ns; seed 5's compile ended without reports). On the device: seed 2, the
45-session stress (three frames a session, nine frames in turn) and all 35 saved frames bit-exact, Crazy Taxi's port
drawing through it (doc/VR2_RTL.md step 8); seed 6, the 45 sessions bit-exact.

## 2026-12-02 — Pinedra GPU SPEC VR2: R8 closed, the walk's thresholds in DSP blocks (PASSED, 2 of 16; NOT a released core)

**What.** The order for room: small trims that cost no clock first, then seeds. The volume walk's eight depth
thresholds as DSP products (a shift by u is the code's mantissa times 2^(26 - u), bits 42 to 16; the same as the
shifter for all 1,572,864 exponent, record-exponent and mantissa cases tried): 8 DSP blocks (92 -> 100 of 112),
about -100 to -250 ALMs. A first sweep of 16 seeds closed none (best -0.156 ns: the HDMI scaler and mask, the walk's
new product-and-compare in one clock, the mode table's write from the front end across the chip). The product then
registered in the DSP blocks with the compare a stage later, and the mode table's write registered once more:

| seed | core | HDMI | worst | hold | ALMs |
|---|---:|---:|---:|---:|---:|
| 10 | -0.264 | +0.046 | -0.264 | +0.038 | 41,327 |
| 11 | -0.158 | -0.022 | -0.158 | +0.038 | 41,303 |
| 14 | +0.236 | +0.212 | +0.212 | +0.069 | 41,384 |
| 15 | +0.225 | +0.464 | +0.225 | +0.076 | 41,370 |
| 16 | -0.078 | +0.234 | -0.078 | +0.049 | 41,286 |

(the other eleven between -0.49 and -1.66 ns). Seed 15 on the device: the video clock within 0.001 % of each width,
HDMI locked, and HDMI under `vsync_adjust` following each width's refresh (59.9728, 59.9865, 59.9444, 59.9581 Hz at
widths 0, 10, 20 and 5). All 35 saved frames bit-exact on the tree.

## 2026-12-02 — Pinedra GPU SPEC VR2: the scanout in the analog video clock (FAILED, 0 of 2; a device test build, NOT a released core)

**What.** `rtl/vr2/vr2_scanout.sv` (the timing and pixels in the video clock, the width's scaling in four registered
steps, the fetch in the core clock, a dual-clock line buffer), `vid_vmeter.sv`, `vid_meter.sv`'s synchronised inputs.

| seed | core | HDMI | worst | hold | ALMs |
|---|---:|---:|---:|---:|---:|
| 1 | -1.274 | -0.229 | -1.274 | +0.044 | 41,429 |
| 2 | -1.169 | -0.296 | -1.169 | +0.066 | 41,474 |

The video clock met timing at 31.25 MHz; the failing paths are spread over the renderer (`rg_p1` to `r_pc1`, the
stepper's `r_pc1`/`r_pc2`, the lanes' `dst2b`, the volume walk), the OSD's `main_link` words and the sort buffer's
insert: nothing of the scanout's, the chip at 99 %. Seed 1 on the device: the video clock within 0.001 % of each width,
HDMI following each width's refresh. Room is the next question (the decoder narrowing, about 330 ALMs and the fitter's
packing with it).

## 2026-12-02 — Pinedra GPU SPEC VR2: the analog video clock's PLL, sharing the HDMI PLL's Reconfig block (FAILED, 0 of 2; a device test build, NOT a released core)

**What.** R8 option C (doc/FRAMEWORK_INTERFACE.md section 8.1): `vid_pll_u` (fractional, reconfigurable) for the
analog video clock, `vid_width.sv`, the shared block's arbiter and strobes, the clock measured for the status word
+0x80; the scanout still on the core clock (a device test of the PLL only). First fed from `FPGA_CLK1_50`: the fitter
could not place `u_hsel` (direct video's clock multiplexer: its two PLL clocks reached different clock control blocks,
G0-G3 and G4-G7). From `FPGA_CLK2_50` it fits (the video PLL at `FRACTIONALPLL_X89_Y1_N0`, the HDMI PLL at
`X0_Y1_N0`, the core PLL moved to `X0_Y15_N0`):

| seed | core | HDMI | worst | hold | ALMs |
|---|---:|---:|---:|---:|---:|
| 1 | -0.705 | +0.136 | -0.705 | +0.037 | 41,310 |
| 2 | -0.861 | -0.683 | -0.861 | +0.084 | 41,291 |

The failing paths are none of the new logic: the texture tap's `mh3` to `jw4` (seed 1), the stepper's `r_pc1` to
`c1` and the HDMI scaler's `va` to `win` (seed 2). The video clock, asked for at 31.25 MHz, met timing. Seed 1 on the
device: the clock measured within 0.001 % of each width asked (25.0001 to 31.2502 MHz), HDMI locked before and after,
main's reprogramming for `vsync_adjust` (58.85 Hz and back) between widths.

## 2026-12-02 — Pinedra GPU SPEC VR2: the layered flush, three paths registered (PASSED, 2 of 6; NOT a released core)

**What.** 6c57c0f (the sort buffers' flush a walk per layer) compiled first: 40,950 and 40,868 ALMs, -0.382 ns (seed
1: the port's data register to the TA reader's beat FIFO, and `cmd_proc`'s framebuffer width to setup) and -0.282 ns
(seed 2: the frame loader's fog density conversion). Registered since: the TA reader's beats once more before its FIFO
(in flight until written), the density converted a clock before it is taken, setup's context from `cmd_proc` under VR2
(set long before a frame's first triangle). All 35 saved frames bit-exact; the clocks within 0.13 %.

| seed | core | HDMI | worst | hold | ALMs |
|---|---:|---:|---:|---:|---:|
| 1 | -0.843 | +0.354 | -0.843 | +0.039 | 40,992 |
| 2 | +0.066 | +0.228 | +0.066 | +0.071 | 40,950 |
| 3 | +0.098 | +0.109 | +0.098 | +0.097 | 41,012 |
| 4 | -0.115 | +0.057 | -0.115 | +0.081 | 41,107 |
| 5 | -0.030 | +0.096 | -0.030 | +0.079 | 41,005 |
| 6 | -0.168 | +0.187 | -0.168 | +0.036 | 41,037 |

**Tried and not kept: the decoder narrowed** (one colour lane for the base and offset colours in turn, no second copy of
the parameter's words): 38,406 and 38,347 ALMs (92 %), seed 1 met timing (+0.191), seed 2 -0.415 (`cmd_proc`'s clear
rectangle, the HDMI scaler, the sort buffer's insert). The decoder itself only -325; the rest was the fitter's packing
at 98 % gone (against 7eb1992's fit: the stepper 2,511 -> 1,948 ALMs, the renderer's own logic 2,579 -> 1,934, with
nothing changed in them). But the front end took 2.5 % more clocks over the 35 frames (one lane alone 1.2 %), in a frame
behind a render only where the front is the longer (7200 today, about 10 ms): not kept, speed first. The room for the
CRT width's PLL (R8, about 1,000) is a decision still to make.

## 2026-12-02 — Pinedra GPU SPEC VR2: the opaque volumes fitted, the combiner narrowed (PASSED, 2 of 2; NOT a released core)

**What.** On 7eb1992 (the opaque modifier volumes, which did not fit: 42,216 and 42,225 of 41,910 ALMs, 101 %), under
VR2: combiner stage 1 an adder (the previous colour plus the offset colour, saturated, alpha kept) in place of two GL
`texenv` units; stage 0 a `texenv` with VR2's settings only (parameter VR2: no inverted operand, no ADD, SUBTRACT or
DOT3, no scale, the constant 0xFF000000); the volume walk's depth thresholds a stage later (the depth copy's codes
registered in X, the thresholds in Y, the compare in Z). All 35 saved frames bit-exact against the model, each at
7eb1992's clocks. Own framework, `REMOTE_DIR=pinedra-vr2 MACROS=VR2 tools/probe/own_sweep.sh HOST 1 2`.

| seed | core | HDMI | worst | hold | ALMs |
|---|---:|---:|---:|---:|---:|
| 1 | +0.311 | +0.306 | +0.306 | +0.057 | 40,973 |
| 2 | +0.095 | +0.018 | +0.018 | +0.073 | 40,985 |

**Where the volumes went** (7eb1992's synthesis against fa82cd1's): the walk 5,197 LUTs and 2,093 registers (2,821 ALMs
fitted), the renderer's own logic +426 LUTs; the stepper +675 LUTs and each sort buffer +146 with nothing changed in
them (Quartus's choices).

**The steps** (seed 1 each, worst core slack): the stage-1 adder alone 41,221 ALMs (-995), -2.607 ns; with the walk at
half rate as well (a block's two rows on two clocks) 41,133 and 41,117 ALMs, only 88 fewer, for 1.25 % more clocks over
the 35 frames (frame 7800 +4.8 %), -3.355 and -3.225 ns: dropped; the stage-0 narrowing 40,780 (-441), -2.633 ns. Every
failing path ran from the depth copy's block read (the RAM's output through the banks' select) into the walk's
thresholds (a subtract, a compare and a 27-bit shift in the same clock); the next ones, about -1.3 ns, were GL logic
placed worse (the binner's `fe_n` to `fe_burst`, `cmd_proc`'s `r_smax` to `st`, the sort buffer's `fl_w` to `fl_a`).
With the thresholds split both seeds met timing, seed 2 by 0.018 ns on the HDMI clock. Still to come: the CRT width's
PLL (R8, about 1,000 ALMs).

## 2026-12-02 — Pinedra GPU SPEC VR2: screen-linear colours with the offset colour (PASSED, 2 of 2; NOT a released core)

**What.** Commit fa82cd1 (PV3 revised to screen-linear, the offset colour's planes class A), before the volume walk.

| seed | core | HDMI | worst | hold | ALMs |
|---|---:|---:|---:|---:|---:|
| 1 | +0.425 | +0.355 | +0.355 | +0.075 | 37,319 |
| 2 | +0.560 | +0.030 | +0.030 | +0.039 | 37,294 |

Against 46c5783 (35,987): +1,330 for the offset colour (three class A planes, the longer records, the combiner's stage
1 input) and setup's VR2 program set.

## 2026-12-02 — Pinedra GPU SPEC VR2: perspective-correct colours and the offset colour (FAILED: does not fit, 101 %; NOT a released core)

**What.** Commit 1974a33 (PV3 decided for perspective-correct colours; step 6f): the colours and the offset colour as
class C planes through the dividers (eight channels), setup's VR2 program set, the flat triangles' bytes from the
mantissas. All 35 saved frames bit-exact in `sim/vr2_core` (the volumes left out on both sides).

| seed | fit | ALMs needed |
|---|---|---:|
| 1 | does not fit | 42,205 / 41,910 (101 %) |
| 2 | does not fit | 42,166 / 41,910 (101 %) |

**Where** (seed 1, against the build of 46c5783 at 35,987 and the trimmed skeleton's per-block figures): the two
dividers 2,665 ALMs (about 1,270 with the fog alone: +1,400 for seven more channels), the stepper 4,036 (1,757: +2,280,
seven more 65-bit class C planes in place of four 30-bit class A ones), setup 2,335, the renderer's own logic 2,518 (the
wider metadata and record tag), together about +6,200. Per perspective-correct channel about 200 ALMs in the
dividers and 325 in the stepper. With the volume walk (about 3,000) and the CRT width's PLL (about 1,000) still to come,
the plan stands at about 46,400 ALMs (111 %).

## 2026-12-02 — Pinedra GPU SPEC VR2: the whole core with the sort buffers, its timing fixed (PASSED, 2 of 2; NOT a released core)

**What.** Commit 46c5783: the build below with a register between the texture cache and its VR2 back path, the record
reader's room test registered, the volume records through setup and the binner (prepared, skipped), the depth copy's
block read. Own framework, `REMOTE_DIR=pinedra-vr2 MACROS=VR2 tools/probe/own_sweep.sh HOST 1 2`.

| seed | core | HDMI | worst | hold | ALMs |
|---|---:|---:|---:|---:|---:|
| 1 | +0.534 | +0.344 | +0.344 | +0.066 | 35,987 |
| 2 | +0.450 | +0.369 | +0.369 | +0.083 | 35,983 |

## 2026-12-02 — Pinedra GPU SPEC VR2: the sort buffers, depth codes, background and fog in the core (FAILED, 0 of 2; NOT a released core)

**What.** Commit 3416552 (doc/VR2_RTL.md step 7): the sort buffers in both lanes, R5's depth codes, the background
start, table fog; the level base in two steps and the tap's OR (the fixes of the run below).

| seed | core | HDMI | worst | hold | ALMs |
|---|---:|---:|---:|---:|---:|
| 1 | -0.207 | +0.155 | -0.207 | +0.089 | 36,494 |
| 2 | -0.278 | +0.402 | -0.278 | +0.035 | 36,508 |

**Paths** (seed 1, slow -40C): the texture cache's output RAM into the VR2 decoders' first stage (the palette's
address, -0.21); the record reader's room test (`res` and the record's length, -0.19, GL logic placed worse); the
command processor (-0.09); the sort buffer's insert (-0.06). The level base and the tap no longer fail. Fixed next:
under VR2 a register between the cache and its back path (the in-flight count unchanged), the record reader's room
test registered (an entry waits a clock).

## 2026-12-02 — Pinedra GPU SPEC VR2: the texture formats and the state translation in the core (FAILED, 0 of 2; NOT a released core)

**What.** Commit dc64bf0 (doc/VR2_RTL.md step 6d): `vr2_tex_tap`, the VR2 decoders and palette, the VQ fill in the
texture unit; the state translator writing snapshots on the loader's port; the renderer's VR2 level bases. Own
framework, `REMOTE_DIR=pinedra-vr2 MACROS=VR2 tools/probe/own_sweep.sh HOST 1 2`.

| seed | core | HDMI | worst | hold | ALMs |
|---|---:|---:|---:|---:|---:|
| 1 | -0.659 | +0.420 | -0.659 | +0.084 | 34,491 |
| 2 | -1.327 | +0.445 | -1.327 | +0.066 | 34,562 |

**Paths** (seed 1, slow -40C, `quartus_sta` report_timing): the renderer's level base, `tdesc[0][1]` into `lb_data[0]`
(the level's offset from the descriptor and two additions in one clock, -0.66), then `vr2_tex_tap`'s stage 5 (the
shorter side's log, a shift by it and the sum with the interleave, -0.56). Fixed in the next build: the level base in
two registered steps (`vr2_level_a`, `vr2_level_b`), the tap's shorter side, mask and orientation registered at stage
2 and the twiddle's sum an OR (the block part has nothing below bit 2 lm).

## 2026-12-01 — Pinedra GPU SPEC VR2: the skeleton core, four seeds (PASSED, 4 of 4; NOT a released core)

**What.** Pinedra's sources with the macro `VR2` (doc/VR2_RTL.md step 2, commit 0bbdab1), own framework:
`REMOTE_DIR=pinedra-vr2 MACROS=VR2 tools/probe/own_sweep.sh HOST 1 2 3 4`. The texture unit with one path, one sample a
pixel, no vertex fetch; the front end (reader, frame loader as DDR master 8, decoder, engine, `vr2_to_setup`) feeding
setup. Not yet: sort buffers, volumes, VR2 texture formats, the state translation.

| seed | core | HDMI | worst | hold | ALMs |
|---|---:|---:|---:|---:|---:|
| 1 | +0.547 | +0.167 | +0.167 | +0.083 | 34,483 |
| 2 | +0.228 | +0.136 | +0.136 | +0.031 | 34,389 |
| 3 | +0.116 | +0.222 | +0.116 | +0.063 | 34,469 |
| 4 | +0.292 | +0.321 | +0.292 | +0.090 | 34,240 |

422 RAM blocks, 91 DSP blocks. By entity (seed 4) in doc/VR2_RTL.md §5: texture unit 8,552 ALMs (the GL core's 15,741),
the front end 3,994.

## 2026-12-01 — Pinedra GPU SPEC VR2: the sort buffer, probe 34 (PASSED alone, against the model's rule; NOT in a core)

**What.** `rtl/vr2/vr2_sort_buf.sv`, one pixel lane's sort buffer for the translucent list (doc/VR2_RTL.md step 3,
SPEC_VR2 §6.12, §A.7): per pixel four fragments {1/w 24 bits (R5), colour, blend factors} in order of (1/w, order
sent), a fifth inserted and the farthest of the five sent at once as a blend job; two tile buffers, a RAM each (512
pixels x 260 bits, 13 M10K), one taking a tile's inserts while the other is flushed (each pixel's held fragments far
first, the pixel left empty). Inserts one a clock in four stages (read, data register, insertion, write), a fragment for
a pixel in flight waits; the flush reads a pixel when its last stage will take the word, and reads it again in the rare
clock the inserts' job takes the FIFO's port.

**Against the model's rule** (`sim/vr2_sort`, `make run`; gen.py does what render.py does: bisect.insort on (1/w,
order), the pop beyond four, the alpha-0 rule, the tiles' ends): six random streams of 40 tiles (39,000 to 97,000
fragments: hot pixels, many equal depths, the farthest depths, the alpha-0 factors), gaps at the input and the output's
ready at random, every pixel's jobs in order. Three planted faults caught (ties the wrong way round, a stage left out of
the hazard check, the flush's re-read removed). Rate with no gaps and the output always ready, four fragments a pixel in
every tile (2,048 a lane): 40,960 fragments in 43,584 clocks, the flush beside the next tile's inserts.

**Probe 34** (build host A, alone): 132.24 MHz first; with the flush's look-ahead read **122.82 MHz, 1,104 ALMs, 1,234
registers, 28 RAM blocks** (26 the two buffers, 2 the job FIFO), no DSP. Worst path the inserts' depth compares into
the new word (6 levels).

## 2026-12-01 — Pinedra GPU SPEC VR2: the front end from memory, probes 32 and 33 (PASSED alone, bit-exact; NOT in a core)

**What.** `rtl/vr2/vr2_ta_reader.sv` (the VR2_TA_FRAME descriptor, then the parameters in bursts of up to 32 beats,
after the frame loader) and `rtl/vr2/vr2_frame_loader.sv` (the register block's registers, the fog table into the
engine, the palette as ARGB8888, the background polygon's colours and the region array's sharing through the 32-bit
path), both DDR masters through Pinedra's `ddr_arb`.

**Bit-exact** (`sim/vr2_fe`, `make fe`: a DDR model with random busy, waits and gaps; reader, loader, decoder, engine):
Crazy Taxi's 28 frames and four synthetic streams, now with random register blocks (the four palette formats, random fog
densities and culling thresholds, random pointers) and random texture memory: every output word the model's, and the
loader's 1,100 words (threshold, density, fog table, palette, background, registers, sharing) the model's. The random
blocks found an error the frames could not: the engine's fog took a table entry with the fraction of the q before it
(Crazy Taxi's density puts every q at the table's end, the same fraction each time).

**Probes** (build host A, alone): reader 200.44 MHz, 139 ALMs, 2 M10K; frame loader first 106.39 MHz (the background corner's
address: the tag offset times the vertex size and three adds in one clock), with those computed into registers while the
fog table comes 134.55 MHz, 530 ALMs, 1 DSP block; the engine after the fog fix 129.82 MHz, 1,844 ALMs, 2 DSP, 18 M10K.

## 2026-12-01 — Pinedra GPU SPEC VR2: the front end's arithmetic engine, probe 31 (PASSED alone, bit-exact; NOT in a core)

**What.** `rtl/vr2/vr2_fe_engine.sv` with `f32_div.sv`: the microcoded engine of doc/VR2_RTL.md §6 step 1 (culling,
guard band, 1/w, fog at the vertices, S14.8, clipping, sprites, modifier volume triangles), its 1,022 instructions and
their waits from `tools/vr2/fe_ucode.py` (a static schedule: no scoreboard), commit after 5e2320d.

**Bit-exact** (`sim/vr2_fe`, `make engine`): every output word the executor's, which equals the model's output at
setup's input, on Crazy Taxi's 28 frames and four synthetic streams that clip nearly every triangle; random gaps at the
input and stalls at the output. Frame 2700: 0.87 million clocks without stalls (8.7 ms at 100 MHz).

**Probe 31** (build host A, alone): first build 60.5 MHz: the output slot of a register (a division by 7 in `mirror()`, now a
table) and the microcode ROM built in logic (its read inside the fetch's if-chain; alone in its block it is an M10K);
then 115.6 MHz with the loader's word select in front of the bank's write; split in two registered steps: **133.23 MHz,
1,876 ALMs, 2,642 registers, 2 DSP blocks, 17 M10K, 8,192 MLAB bits.** Worst path from the ROM's output into the issue
stage's wait counter (5 levels).

## 2026-12-01 — Pinedra GPU SPEC VR2: the parameter decoder, probe 30 (PASSED alone, bit-exact; NOT in a core)

**What.** `rtl/vr2/vr2_ta_decode.sv` with `vr2_c8.sv` (a colour channel to 0-255, exactly, SPEC_VR2 PV14) and
`vr2_skid.sv`: the tile accelerator's parameters in 64-bit beats to tokens (headers, strip triangles, modifier volume
triangles, sprites, ends of list), doc/VR2_RTL.md §6 step 1, commit 9b47b50.

**Bit-exact** (`sim/vr2_fe`, Verilator 5.032): against the model's tokens (`ta.parse(trace=...)`,
`tools/vr2/fe_trace.py`) in four synthetic streams of 20,000 parameters (every vertex kind, both header sizes,
sprites, volumes, skipped parameters, colours at NaN, infinities, denormals and next to the rounding's steps) and in
Crazy Taxi's 28 frames of the original game, with the input's valid and the output's ready switched at random. Two
planted bugs (the strip's swap, an intensity's alpha) fail.

**Probe 30** (build host A, alone, slow 100 °C corner): 152.32 MHz, 2,974 ALMs, 4,782 registers, 2 DSP blocks, 1,662 RAM bits.
Worst path from the decoder's vertex kind into the meta FIFO's RAM (2 levels, mostly routing). Most of the ALMs are the
wide token path (a 707-bit output and its spare, the parameter's 512 bits twice, the strip's two corners): to trim
when the next stage's interface is fixed.

## 2026-11-15 — Own framework: a framebuffer of half the lines (probes PASSED; simulation and probes only: NO full compile, NOT on the device)

**What.** `doc/FRAMEWORK_INTERFACE.md` section 20: a framebuffer more than twice as wide as tall
has the picture's ratio of its width to twice its height, in the fit of the HDMI picture
(`vid_geom.sv`, the rule in its `vid_ratio`) and in what main is told of the picture
(`pinedra_top.sv`: five registers of 12 bits in front of `ctl_system.sv`). `fpga/own/README.md`,
"A framebuffer of half the lines", has the design, the benches and the faults. All of it is on
the 100 MHz clock. The tree is the working tree of that day, on top of the colour encoder's round
below (no commit yet).

**Probes** (build host A, 7 ns constraint, each block alone, seeds 1, 2 and 3 of the tree before the
change and of the tree with it; built in `~/pinedra-fw/ar-probe`):

| DUT | Tree | Fmax, seeds 1, 2, 3 | ALMs | Registers (synthesis) |
|---|---|---|---|---|
| `dut_own_geom` | before | 156.5, 152.2, 154.4 MHz | 340, 340, 344 | 580 |
| | with the rule | 159.6, 156.5, 154.1 MHz | 378, 376, 377 | 592 |
| `dut_own_ctl` | before | 177.8, 185.6, 179.6 MHz | 702, 704, 707 | 1,523 |
| | with the top level's five registers | 198.3, 178.9, 176.3 MHz | 730, 737, 740 | 1,583 |

`dut_own_ctl` has, since this round, the registers the top level puts in front of
`ctl_system.sv` (`probe_own.sv`: the framebuffer's size copied, then the size and the ratio's
height taken together); its 24 input bits for the ratio are no longer used. The Fmax figures
move by more from seed to seed than from before to after.

**The new registers' own paths**, read from the builds with the rule (`quartus_sta`, the longest
to and from each):

| Path | Seeds 1, 2, 3 | Levels |
|---|---|---|
| the frame's taken width and height to `ry` (the comparison and the choice) | 4.93, 4.84, 4.52 ns | 3 |
| `ry` to the divider's divisor (where the taken height was) | 3.27, 3.00, 3.22 ns | 2 |
| the core's size to its copies `q_w`, `q_h` (here from the probe's input registers) | 2.21, 1.55, 1.75 ns | 0 |
| the copies to `i_ay` (the comparison and the choice) | 4.27, 4.35, 4.37 ns | 3 |
| `i_w`, `i_h`, `i_ay` to main's answer | 3.39, 3.81, 3.43 ns | 2 to 3 |

The three longest paths of each of the six builds are the blocks' old ones: in `dut_own_geom` the
taken width and the picture's width and height to the dividend of the steps' divisions; in
`dut_own_ctl` main's command and the word's number to the option word, to the measurements'
answer and to the system part's answer. None begins or ends at a new register.

A first go had the comparison straight behind the core's registers, one stage of registers
(`dut_own_ctl`: 185.5, 189.4, 173.1 MHz, 720 to 726 ALMs; 4.2 to 4.8 ns from the probe's input
registers to `i_ay`). The copies were put in front of it so that no path with logic begins at a
register of the core's: in the full design those registers lie where the core's own users of
them want them. `vid_meter.sv` keeps the same two values a clock behind the core for its "new
mode" toggle; whether Quartus makes one of the two pairs was not looked at.

**Not measured.** The full compile: 72 registers and two comparisons of 13 bits more in a fit
that meets the core's clock by tenths of a nanosecond (by 0.059 ns with seed 5 in the last compile
`fpga/own/README.md` has, 2026-11-14). The paths above are short where the blocks stand alone; what
they are across the chip, and what the fit does to the rest for them, only a compile shows.

## 2026-11-15 — Own framework: colour for composite and S-Video screens (probes PASSED; simulation and probes only: NO full compile, NOT on the device)

**What.** `doc/FRAMEWORK_INTERFACE.md` section 19: main's command 0x41 (`ctl_system.sv`) and a
colour encoder between the analog overlay and the path's two outputs (`yc_enc.sv`; `dv_out.sv`,
`pinedra_top.sv`). `fpga/own/README.md`, "Colour for composite and S-Video screens", has the
design, the benches and the faults. The encoder is on the PLL's 25 MHz clock, where the analog
path is: a step of it has 40 ns. The tree is the working tree of that day (no commit yet).

**Probes** (build host A, seed 1, 7 ns constraint, each block alone; built in `~/pinedra-fw/yc-probe`):

| DUT | Fmax | ALMs | Registers | M10K | DSP | Before |
|---|---|---|---|---|---|---|
| `dut_own_yc` (new: the encoder) | 183.6 MHz | 136 | 356 | 2 | 4 | |
| `dut_own_ctl` (0x41's 60 registers) | 177.8 MHz | 702 | 1,642 | 1 | 0 | 194.6 MHz, 714 ALMs, 1,581 registers |
| `dut_own_misc` (direct video with the encoder's way through) | 214.9 MHz | 457 | 1,071 | 0 | 0 | 208.6 MHz, 447 ALMs, 1,054 registers |

The encoder's four DSP blocks are each a sum of two 18 x 18 products, as written (Y - G, k U and
k V from R - G and B - G; k U sin + k V cos); its two memory blocks are the sine's quarter wave,
read once for the sine and once for the cosine, and the report shows `yc_sin.mif` found and read
(`build.sh` makes it and fails a compile that does not show it). Its longest step is 4.9 ns (the
colour signal's rounding and limits). The command parts' three longest paths are the ones they
were (the word's number to the measurements' answer and to main's framebuffer values); none is
0x41's.

**Analysis and synthesis of the whole project** (`./build.sh syn` in `~/pinedra-fw/yc-probe`, the
core as it stands in this folder's working tree): successful; 91 DSP blocks (87 before, and the
encoder's 4), 66,076 registers, the encoder in it 225 combinational cells, 337 registers and 20,480
memory bits; `yc_sin.mif` is found beside `cfgstr.mif`, and `build.sh`'s two checks pass. No fit,
no timing.

**Not measured.** The full compile: the encoder's settings are 60 new paths from registers of the
100 MHz clock to registers of the 25 MHz clock (its switch, two of P0's bits, the increment's 40
and the burst's 17), each from register to register with nothing between, as the configuration
word's bits cross already; what they cost across the chip only a compile shows. With the encoder off the analog path has one choice between two values more in
front of its first registers, in paths of the 25 MHz clock.

## 2026-11-13 — Own framework with core 0.10.1: eight seeds of eight, and its first run on the device (PASSED as far as it can be read from the HPS; the picture not yet looked at)

Written by the session of the other folder, which ran the builds and the device; no file under
`fpga/own` but the project's seed line and the README's status was changed for it.

**The merge.** `main` (core 0.10.1, the entry below; driver 0.5.11, Config 0.7.4) merged into this
branch; the core's ports are 0.10.0's, so nothing under `fpga/own` needed a change.
`make -C sim/own_top lint` (the top level read with the real core): no error;
`make -C sim/own_top`: PASS (50 frames, 44,792 reads of the framebuffer, 0 errors).

**Sweep** (`tools/probe/own_sweep.sh HOST 1 2 3 4 5 6 7 8`; worst slack in ns over the four corners;
every report and core file of this run, 20:43 to 20:48):

| Seed | Core's clock | HDMI pixel clock | Worst hold | ALMs |
|---|---|---|---|---|
| 1 | +0.270 | +0.316 | +0.077 | 36,142 |
| 2 | +0.360 | +0.547 | +0.027 | 35,920 |
| 3 | +0.442 | +0.287 | +0.061 | 36,070 |
| 4 | +0.263 | +0.342 | +0.014 | 36,146 |
| 5 | **+0.496** | **+0.342** | **+0.087** | 35,931 |
| 6 | +0.113 | +0.508 | +0.070 | 36,115 |
| 7 | +0.315 | +0.459 | +0.041 | 36,056 |
| 8 | +0.338 | +0.336 | +0.008 | 36,070 |

All eight meet every clock, setup and hold: 86 % of the ALMs, 480 memory blocks, 87 DSP blocks.
The same core in the old framework the same day: 37,414 to 37,551 ALMs (89 to 90 %), 499 memory
blocks, three seeds of nine. Seed 5 has the largest worst setup slack and the largest hold slack
and is the project's now (`Pinedra.qsf`); its core file `ec068451…`, kept in
`$PND_WORK/rbf/own_0101_seed5/`.

**The device** (the dev card, seed 5 as `/media/fat/PinedraOwn.rbf`, loaded through
main's command pipe). In the README's order, what could be read
from the HPS:

- **The core loads and main finds it:** the core's name ("Pinedra") arrives through the word bus;
  Linux stays up (no reset of the HPS at the load or after), main keeps running, also when it is
  started anew with this core as its argument.
- **HDMI:** the transmitter reports a locked signal at the mode main set (1920 x 1080; its
  detected mode number 16, as with the old framework's core loaded a minute later) and
  59.97 to 60.06 Hz in six readings (`tools/core/hdmi_check.py`: OK), also during games at
  640 x 480, 1024 x 768, 1280 x 720 and 1920 x 1080.
- **The core's memory port and control block:** the acceptance run of the entry below
  (`tools/core/device_session.sh` with `RBF=` and `DST=`): thirteen scenes, framebuffer and
  bins against the model, and the nineteen game frames of Quake II and Descent: 0 words differ;
  the frames' periods within -0.4 to +0.4 % of the same core in the old framework (mean -0.02 %).
  The log: `$PND_WORK/out/device/accept-own-0101-seed5.log`.
- **Games:** the benchmarks of nine games at 640 x 480 and 1024 x 768 and of Quake II and
  Quake III at 1280 x 720 and 1920 x 1080 (`$PND_WORK/bench/20261113-2106`, `-2118`; the old
  framework's `-1726`, `-2121`), frames a second, old framework and this one:

  | Game | 640 x 480 | 1024 x 768 |
  |---|---|---|
  | Quake II | 108.0, 109.8 | 54.2, 54.2 |
  | Quake | 94.5, 95.3 | 52.9, 53.1 |
  | Quake III | 78.0, 79.8 | 39.2, 39.3 |
  | Half-Life (its frames' time, ms) | 11.74, 11.62 | 20.00, 20.13 |
  | Descent 2 | 162.9, 166.4 | 92.9, 93.1 |
  | Serious Sam TFE | 36.5, 38.0 | 28.5, 28.5 |
  | Warzone 2100 | 15.5, 15.9 | 15.7, 15.8 |
  | Doom | 172.4, 173.9 | 92.3, 92.3 |
  | Duke Nukem 3D | 174.8, 177.6 | 109.6, 109.5 |

  Quake II 46.1, 46.4 at 1280 x 720 and 22.8, 22.8 at 1920 x 1080; Quake III 35.3, 35.5 and
  17.4, 17.4. The core's time a frame is the same within 1.5 % in every cell. (The benchmark's
  warning "the HDMI scaler stopped storing frames" comes with every run here: its check reads
  the old scaler's buffer in memory, which this framework has not.)
- **Sound:** while Quake II and Descent 3 play, the read position the FPGA answers over SPI
  follows the driver's write position 6.5 to 7.7 KB behind it (`/dev/MrAudio`), as with the old
  framework: the ring is read and the answer is right. Not heard by anybody yet.
- **Keyboard:** keys put in through main (a uinput keyboard) open Descent 3's menus and load two
  saved games; the benchmarks' games take theirs. Print Screen and Pause not tried.
- **The vertical sync's count and the display word:** the games run with the frame rates above
  and their frames held as before (the benchmark's "held" column).

**Not looked at, because it needs eyes or hands at the device:** the picture itself on HDMI (the
scaler's output) and on the analog pins at 15 and 31 kHz, the overlay (main's menu) on both,
composite sync, YPbPr, `vga_scaler=1`, direct video, the I/O board's buttons and LEDs, sync on
green, the reset button with the core drawing, a mode change's six writes to the PLL one by one.
A look at the picture is next; the game cores for it are built from this compile with the
configuration string swapped (`$PND_WORK/tmp/owncores.sh`, what `fpga/build.sh cores` does for
the old framework: the step this folder's `build.sh` still lacks).

## 2026-11-13 — Core 0.10.1: deeper buffers between the stepper and the texture path (PASSED on the device, seed 2; 3 seeds of 9)

**Why.** The question was what would make busy scenes faster. `BUDGET.md` had measured the answer
that costs no logic on 2026-11-08 and left it unbuilt: in a heavy frame the stepper and the
texture path each have about two thirds of the clocks to do, and the rest is the two waiting for
each other through buffers that are short for it.

**The change** (no interface, no picture: version 0.10.1, identity 10 as before). `tile_renderer.sv`:
496 credits a lane (240), the lanes' FIFOs 512 pixels (256), the counters two bits wider.
`tex_unit.sv`: the row side FIFO 256 rows (64), `tex_cache`'s pair queue 512 pairs (`FD`, 256).
Simulations on build host A (`$PND_WORK/tmp/bufrun.sh`): the eleven golden scenes through the whole
core pass; 42 game frames (`+prof +frames=3`) are bit-exact before and after and 0.8 to 9.1 %
shorter, 3.5 % together (`BUDGET.md`, "Deeper buffers, built"); the unit benches of the renderer,
the core's top, the cache, the lanes, the walker, the stepper and the setup pass.

**Sweep** (build host A seeds 1 to 8, build host B seed 9): 37,414 to 37,551 ALMs (89 to 90 %, as 0.10.0's
37,341 to 37,547), 499 memory blocks of 553 (486: the thirteen the estimate gave), 88 DSP blocks.
Seeds 2, 7 and 8 meet every clock; 4, the seed of 0.10.0, does not fit; 1 and 9 miss the HDMI
clock (-0.422, -0.024 ns), 3, 5 and 6 both (the core's by -0.082, -0.435 and -1.979). Three of
nine against four of sixteen. Seed 2: 37,472 ALMs, core +0.203 ns (hold +0.145), HDMI +0.366 (hold
+0.219), the largest HDMI margin of the three; now the project's (`Pinedra.qsf`). Its 24 cores
(`build.sh cores`) and the compile: `$PND_WORK/rbf/cores_seed2_v0101/` (the plain core
`19fb08db…`); `release/cores.md5` still names 0.10.0's, the released ones.

A trap on the way: a seed's directory keeps the reports of the sweep before, and a build that
stops in the fitter leaves them there. Seed 4 read as clean with 0.10.0's slacks to the picosecond
until its log's last line was looked at ("Can't fit design in device", exit 3).
`tools/probe/seed_sweep.sh` goes by the exit code and said so; the helper on build host A that reads the
reports alone (`~/pinedra-sweep/collect.sh`) does not.

**Device** (the dev card, `tools/core/device_session.sh`, the log in
`$PND_WORK/out/device/accept-0101-seed2.log`; HDMI by the transmitter: 59.99 Hz, OK). Through
the command ring, framebuffer and bins against the model: thirteen scenes (`gradients`,
`mesh_seams`, `textured_cube`, `blend_alpha_multitex`, `frame_sequence`, `rows_cube`,
`render_target`, `floor_fog`, `partial_clears`, `discard_depth_clear`, `clear_sequence`,
`large_texture`, `many_states`), 0 words differ, bins pass. The nineteen game frames of Quake II
and Descent: 0 words differ, their periods within -1.2 to +0.7 % of the simulation's (Quake II 620
2.097 M clocks, 47.7 frames a second; 2.179 M simulated on 0.10.0). The games on it, driver 0.5.11,
against 0.10.0 the same afternoon (`BENCHMARKS.md`): the core's time a frame -1.4 to -5.1 %
in every game at 640 x 480 and 1024 x 768, the frame rates of the games the core bounds +1 to
+4 %.
## 2026-11-12 — Own framework: the description's answers taken in; a seed sweep (timing clean on 6 of 8 seeds, seed 7 in the project; simulation and Quartus only, NOT on the device yet)

**What.** `doc/FRAMEWORK_INTERFACE.md` section 15 answers the seventeen questions of
`fpga/own/README.md`. Where the code had chosen otherwise it now follows the answers: main's reset
request stands from the load, and again after a reset of the HPS, until main has shown code 0 and
then 2 (`main_link.sv`; a code 2 left on OUT does not count); Print Screen's release and Pause as
the programs on the ARM get them today (`ctl_core.sv`); 0x39 and 0x3E answered 0; with pixel
repetition the timing is main's as it is, and only the fit of the picture counts the screen twice
as wide (`vid_mode.sv`, `vid_geom.sv`); the PLL Reconfig block's mode register written before
main's writes of a mode; the user LED's pin an LED without an expander and the pixel clock with
one, sync on green's levels on both generations of boards (`pinedra_top.sv`); the measurements'
W18 counted from the vertical sync's end (`vid_meter.sv`); the UART's receive line idle. The sound
driver's numbers count with a message's 96th bit (the driver writes twelve bytes in a message of
their own; `snd_ring.sv`). Five points the answers leave open are in the README. The tree is the
commit that adds this entry.

**Simulation.** All nine benches pass; those of the changed blocks: `own_ctl` 12 seeds (18,000
checks each), `own_mode` 8, `own_snd` 4 (12,900 messages each, in the shapes the driver may send:
sixteen bytes, twelve and four, four and twelve, longer), `own_vid` 3 (154 frames, 7.35 M pixels
each), `own_ana` 2, `own_top` (the core waits for main's start; what the framework answers for
itself; the block's first write; the LED and sync-on-green pins without and with an expander).
25 faults put into the changed code by hand: all caught, three of them only after the benches had
been extended (a pin released where an LED is to light reads as lit in Verilator unless asked
for; a message longer than sixteen bytes; a read position that moves on twice within a message's
first bits was a false alarm of the bench's).

**Probes** of the changed blocks (build host A, seed 1, 7 ns constraint):

| DUT | Fmax | ALMs | Before |
|---|---|---|---|
| `dut_own_ctl` | 194.6 MHz | 714 | 184.0 |
| `dut_own_snd` | 152.8 MHz | 536 | 147.7 |
| `dut_own_geom` | 155.6 MHz | 338 | 146.1 |
| `dut_own_mode` | 212.7 MHz | 236 | 230.1 |
| `dut_own_misc` | 208.6 MHz | 447 | 219.2 |

**The full compile.** With the answers taken in, seed 1 missed the core's clock by 0.358 ns
(36,124 ALMs): from the option word's flip-flop (`ctl_core.sv`, `opt[4]`) through the scanout's
choice of a mode, two of its sums and a comparison to `p_vgt`, 7 levels and 10.16 ns of which
most is logic (the cells lie side by side). That path is the core's, and it begins at whichever
flip-flop holds the option word; in the first compile of all the same sums, then from the
configuration word, were the worst path too, with 0.845 ns to spare.
What the top level could take out of it is out: the scanout's four settings (scan rate, 50 Hz,
lines, the vertical sync's kind) now pass through flip-flops of their own at the core's edge, so
the gate that makes "Auto" from MiSTer.ini's scan doubler is no longer in that clock. The settings
change with a menu choice; a clock later does not matter.

Then eight seeds (`tools/probe/own_sweep.sh HOST 1 2 3 4 5 6 7 8`; worst slack in ns over the four
corners):

| Seed | Core's clock | HDMI pixel clock | Worst hold | ALMs | |
|---|---|---|---|---|---|
| 1 | +0.359 | +0.506 | +0.078 | 35,969 | clean |
| 2 | +0.550 | +0.185 | +0.030 | 36,068 | clean |
| 3 | +0.437 | +0.289 | +0.080 | 35,954 | clean |
| 4 | +0.218 | +0.434 | +0.097 | 36,062 | clean |
| 5 | +0.339 | +0.194 | -0.093 | 36,004 | hold |
| 6 | +0.194 | +0.635 | -0.013 | 36,073 | hold |
| 7 | **+0.535** | **+0.401** | +0.073 | 35,873 | clean, in the project file |
| 8 | +0.054 | +0.609 | +0.061 | 35,919 | clean |

The two hold misses are inside the core's renderer, flip-flop to flip-flop on the core's clock
(`tile_pixel_lane` `jx.src` to `j3.src`, `item_c1` to `record_prep`), at -40 °C: the fitter did
not get its delay in there at 86 % of the chip. Seed 7: the HPS's clock +1.364 ns, the core's
video clock +2.871, the audio SPI +4.440, CLK1 +5.371; 467 M10K, 87 DSP; main's word reaches its
first flip-flops in 2.17 ns at most (4 allowed).

**Core file.** `$PND_WORK/rbf/Pinedra_own_<this commit>_seed7_e390936c.rbf`
(4,381,052 bytes, md5 `e390936c…`; build host A `~/pinedra-fw/seeds/s7`). Not loaded onto a MiSTer: the
first device session is yet to come (`fpga/own/README.md`).

## 2026-11-12 — Own framework: every block, the top level, the first full compile (timing clean on seed 1; simulation and Quartus only, NOT on the device yet)

**What.** All of `fpga/own/` (`fpga/own/README.md` has the files): after the word bus and the
command parts (the entry below) the OSD overlay, the stage that ends a memory port's bursts at a
reset, Linux's sound, the HDMI mode change with Intel's PLL Reconfig block, the framebuffer's reader
and the scaler, the video measurements, the analog output, direct video, the board's buttons, I/O
expander and reset button, and the top level with a Quartus project of its own
(`fpga/own/Pinedra.qsf`, `files.qip`, `Pinedra.sdc`, `build.sh`). Intel's blocks (the HPS's
interfaces, the two PLLs, the reconfiguration block, a clock multiplexer) are made by Intel's
generator from our settings (`fpga/own/ip/`). The old framework is not in this compile at all.
The tree is the commit that adds this entry.

**Simulation** (Verilator 5.032; every bench also run against faults put in by hand):

| Bench | What is checked | Result |
|---|---|---|
| `sim/own_ctl` | the word bus and both command parts, main played with any timing | 12 seeds, 17,500 checks each |
| `sim/own_osd` | every pixel behind the overlay against a reference, 200 x 100 to 1920 x 1080 | 4 seeds, 46.7 M pixels each |
| `sim/own_guard` | a reset wish at every point of a write burst and of a read, a strict Avalon port | 8 seeds, 6,800 resets each |
| `sim/own_snd` | the ring's entries, every output sample, the hurry code, every SPI answer; I2S and S/PDIF decoded | 6 seeds, 205,000 samples each |
| `sim/own_mode` | the mode change against a model of Intel's block | 16 seeds |
| `sim/own_vid` | the picture's place, the reader and the scaler: every pixel against a reference; the mode's timing | 3 seeds, 136 frames, 7.3 M pixels each |
| `sim/own_ana` | the measurements' eighteen words, composite sync, direct video, the analog pins, YPbPr | 2 seeds, 2.2 M pixels |
| `sim/own_board` | buttons, an I2C expander that comes and goes, the reset button's order | 2 seeds |
| `sim/own_top` | the whole framework with stand-ins for Intel's blocks and the core | main sets a mode, 21 frames |

What the benches found in the design: a reset wish shorter than the core's reset pipeline would
have opened the memory port before the core's own reset had arrived, so that the core, not yet
reset, began a burst that its reset then broke off (`mem_guard.sv` now holds the port 16 clocks
longer than the wish); the scaler's first pixel of a picture's first line used the line before's
flag; the vertical sync began a line late; two of the measurements were a clock and a line short.

**Probes** (build host A, seed 1, 7 ns constraint; ALMs with the harness):

| DUT | Fmax | ALMs | DSP | M10K | Note |
|---|---|---|---|---|---|
| `dut_own_ctl` | 184.0 MHz | 699 | 0 | 1 | |
| `dut_own_osd` | 214.6 MHz | 228 | 0 | 4 | on the pixel clock in the HDMI path |
| `dut_own_guard` | 237.2 MHz | 106 | 0 | 0 | |
| `dut_own_snd` | 147.7 MHz | 538 | 2 | 0 | its clock is 24.576 MHz |
| `dut_own_mode` | 230.1 MHz | 249 | 0 | 0 | |
| `dut_own_geom` | 146.1 MHz | 336 | 1 | 0 | |
| `dut_own_fetch` | 135.8 MHz | 365 | 0 | 0 | |
| `dut_own_scale` | 210.9 MHz | 1,080 | 9 | 24 | on the pixel clock: 148.5 MHz at 1920 x 1080 |
| `dut_own_ana` | 261.1 MHz | 229 | 0 | 0 | on the pixel clock when the analog pins show the HDMI path's picture |
| `dut_own_misc` | 219.2 MHz | 446 | 0 | 0 | measurements, direct video, the board |

The scaler's first probe gave 159 MHz: its line memories, inferred from arrays, kept their output
registers outside the memory blocks. They are Intel's `altsyncram` now, set so that both registers
are the block's own (`dc_ram.sv`). The analog stage's YPbPr sums went from one stage to three
(170 to 261 MHz).

**Full compile** (`build host A:~/pinedra-fw/fpga/own`, `./build.sh asm`, seed 1, the settings of
`doc/FRAMEWORK_INTERFACE.md` section 13.6): **36,004 ALMs (86 %), 467 M10K, 87 DSP blocks; no
negative slack in any corner.** Worst setup slacks (slow, 100 C): the core's 100 MHz clock
+0.225 ns, the HDMI pixel clock +0.290 ns, the HPS's 100 MHz clock +1.943 ns, the video clock
+2.712 ns; worst hold +0.246 ns. `Pinedra.rbf`: 4,359,448 bytes. The core takes 31,500 of the
ALMs; the framework about 4,500 (the old one: 7,006 in the probe-1 build).

Two compiles before it, same seed: the first failed only on the pixel clock, by 1.47 ns from the
overlay's output to the HDMI pins' registers (the picture was made at the chip's top, the pins are
at its bottom: there are two registers on the way now) and by 0.45 ns in the scaler where the two
pixels are picked from a line memory's word (two stages now); the core's clock passed with
+0.845 ns. The second, with the analog stage's change only, had the core's clock at +0.024 ns.
So this top level passes on seed 1 three times out of three for the core's clock; a seed sweep
has not been run.

**The constraints** (`fpga/own/Pinedra.sdc`, `fpga/own/ip/intel.sdc`): the three 50 MHz inputs,
the PLLs' clocks as Quartus derives them, the HPS's user clock and SPI clock as Intel's generator
gives them. Cut, as groups that are asynchronous to each other: the core's two clocks; the HDMI
pixel clock; the audio clock; each 50 MHz input; the HPS's user clock; the SPI clock. Everything
that crosses between them goes through flip-flops in a row or is a value that stands still while
it is taken (each block's head says which). Asked for more than the clock says: the pixel clock,
0.65 ns of extra setup uncertainty (the PLL starts at 148.5 MHz, main may set up to 165 MHz).
Bounded: the way of main's word from the HPS to its first flip-flops, 4 ns at most (measured
1.37 to 2.54 ns: the bits arrive within 1.2 ns of each other, and the link allows a clock).
Intel's own false paths at the memory ports are taken as generated. Nothing else is relaxed; the
video measurements, quasi-static in the old framework, are in the core's clock here and timed.

Learned about the chip: a PLL's clock enters a clock multiplexer only at its inputs 2 and 3, and
only one of the chip's clock multiplexers is reached by both the core's PLL and the HDMI PLL. It
is used for the HDMI pins' clock (direct video); the analog pins have a stage for each picture on
its own clock and no registers of their own.

**Not done.** Nothing has run on a MiSTer (`fpga/own/README.md` lists what
a first session has to show, the PLL's registers and the transmitter among them). No seed sweep.
The per-game cores (`build.sh cores`) still come from the old project.

## 2026-11-11 — Own framework, first block: the word bus and both command parts (probe PASSED; simulation only, no device yet)

**What.** The first block of `fpga/own/`, the framework of our own that replaces `fpga/sys/`
(`fpga/own/README.md`, written from `doc/FRAMEWORK_INTERFACE.md`): `main_link.sv` (the word bus
between MiSTer's main program and the FPGA), `ctl_system.sv` and `ctl_core.sv` (the control
commands of the description's sections 2 and 3) and `conf_rom.sv` (the configuration string). The
tree is the commit that adds this entry.

**Simulation** (`sim/own_ctl`, Verilator 5.032): the bench plays main at times unrelated to the
clock, every bit of both words over a wire of its own length (0 to 3 ns), registers the design does
not reset starting with anything; 12 seeds, about 3,600 words and 17,500 checks each, 0 errors.
Six faults put in by hand were each found (the acknowledge before the answer, the reset code from
single samples, answers to other targets' words, the clock bit not behind the data, a term missing
in the framebuffer checksum, the string's ROM a clock late).

**Probe** (`dut_own_ctl`, the three modules connected as the top level will connect them, build host A,
seed 1, 7 ns constraint): **184.03 MHz**, worst path 4 levels, 5.123 ns (cell 1.775 + route 3.348),
from the control transaction's word count to the core part's answer register. 481 ALMs without the
harness (the link 49, the system part 187, the core part 244), 1 M10K: the string's ROM, with
`cfgstr.mif` as its content file (`build.sh cores` swaps the string in a finished compile, so it
has to stay one block with that file). Nothing cut, no constraint beyond the clock.

## 2026-11-11 — Core 0.10.0: render targets (a texture format in rows, frames not shown) (PASSED on the device, seed 4; 4 seeds of 16)

**Why.** SDL2's 2D renderer, and any program that draws into a texture, needs render targets
(`driver/README.md`, "Render targets"). The GPU renders into any surface (`SET_FB`); what it lacked
was reading such a surface as a texture without a copy through the ARM, and ending a frame that is
not for the screen.

**The change** (SPEC §8.2 format 8, §4.3 `OFFSCREEN`, D25; `doc/CORE.md` descriptor word 2 bit 34,
identity 10). Texture format 8, "ARGB8888 in rows": blocks of 16 x 1 texels, a framebuffer's own
memory layout, one level. `tex_tap.sv` (texel size class 3, the row's parity in the offset's bit 0),
`tex_cache.sv` (a line of such a texture is 16 texels of one row, so its texels go into the four
banks by (i + 2 jp) mod 4 instead of the texel's parities: a bilinear footprint still reads four
different banks), `tex_decode.sv` and `tex_unit.sv` (the format four bits wide), `tile_renderer.sv`
and `cmd_proc.sv` (`FRAME_END` A bit 1: the frame is rendered and counted, the display word is
left alone), `core_top.sv`. Probes at 100 MHz before integration: the address stage 146.8 -> 151.9
MHz, 2,114 -> 2,100 ALMs; the cache 140.75 -> 141.68 MHz, 2,930 -> 3,078 ALMs. Simulations: the unit
benches of the address stage, the cache and the decoder with the new format among the old ones; the
whole core (`sim/core_ring`) with the new scenes `rows_cube` and `render_target` (two frames: one
into a surface, not shown, the next samples it) bit-exact against the model, the older scenes as
before.

**Sweep** (build host A, seeds 1 to 16): 37,341 to 37,547 ALMs (89 to 90 %, about 150 more than 0.9.0); 2, 4,
8 and 16 meet every clock; 5 does not fit; 1, 6, 7, 9, 10, 11, 13, 14 and 15 miss the HDMI clock
(-0.087 to -0.634 ns), 12 the core's (-0.068), 3 both (-0.261, -1.225). Four clean seeds against
six of 0.9.0: the area's price. Seed 4: 37,458 ALMs, core +0.284 ns (hold +0.186), HDMI +0.219 (hold
+0.237), worst other +0.256, the largest worst slack of the four; now the project's
(`Pinedra.qsf`). Its 18 cores (`build.sh cores`): `release/cores.md5`, kept with the compile in
`$PND_WORK/rbf/cores_seed4_v0100/`.

**Device** (the dev card, the core loaded from `/tmp`; HDMI by the transmitter: 59.99 Hz, OK).
Through the command ring, framebuffer and bins against the model: `gradients`, `mesh_seams`,
`textured_cube`, `blend_alpha_multitex`, `frame_sequence`, `rows_cube` and `render_target`, 0 words
differ, bins pass (`tools/core/run_ring.py` now reads the bins where the last frame's descriptor has
them: a scene of several frames leaves them in another part of the heap). The driver 0.5.0 on it:
`sdl_2d_bench`'s `target` test drawn by the GPU, the picture the software renderer's (0.0 %
differ), 22.0 -> 10.4 ms a frame; a 256 x 256 target read over the whole screen costs what a texture
of that size costs (5.49 against 5.47 ms a frame). The games with the released driver 0.4.0, the
whole benchmark (`doc/BENCHMARKS.md`, 2026-11-11): every cell within 2 % of core 0.9.0's.

## 2026-11-10 — Core 0.9.0 compiled again for an 18th core ("Tomb Raider"); the compile is kept from now on

**Why.** A core for another name is the finished compile with its string ROM replaced
(`build.sh confstr`, `cores`): it needs the compile's database. 0.9.0's was gone: the cores were
kept (`$PND_WORK/rbf/cores_seed7_v090/`, build host A's `pinedra-release/`), the build directory was
not, a seed sweep's (`pinedra-sweep/seed7`), which the next sweep's `seed.sh` cleans and builds
over.

**What was done.** The same source (`fpga/`, `rtl/` unchanged since `e4aa075`) and seed 7 on build host A
again (`~/pinedra-tr`, 10 minutes): timing clean with the same slacks (worst +0.241 ns), and the
17 cores of `build.sh cores` have the checksums of `release/cores.md5`, byte for byte: the same
placement. "Tomb Raider" is the 18th of this compile (`fpga/confstr/cores.txt`), its checksum
added to `release/cores.md5`.

**So that it does not happen again.** `build.sh cores` now ends by writing the compile beside the
cores, `output_files/cores/compile-db.tgz` (`db/`, `incremental_db/`, `output_files/`, the
project file; `build.sh keep` alone for a compile already made): it travels with the cores
wherever they are kept, and `release/pack.sh` refuses cores without it.

## 2026-11-08 — Core 0.9.0: the analog picture's position from Pinedra Config instead of the OSD (PASSED on the device, seed 7; 6 seeds of 16)

**Why.** MiSTer keeps a core's OSD options per core, and Pinedra has 17: 0.8.0's position (two
OSD lines) would have had to be set in every game's core on its own, and again for every new one.
A TV's position error does not depend on the game. One setting in Pinedra Config for every game was chosen; 0.8.0 stayed a test build.

**The change** (`76ff03a`; `rtl/core/cmd_proc.sv`, `doc/CORE.md` §6 and §7 "Position"): the
poll reads the control block from 0x00 to 0x48 (10 words, 7 before); 0x48 holds the position, H in
[4:0] and V in [12:8] as 0.8.0's OSD bits had them, taken at every poll (the first after reset
too) while [63:32] is the tag "APOS", else none. The scanout is 0.8.0's. The OSD lines are gone, a
game's own lines start at `O[7]` again; identity 9. The daemon writes the word at every load of one
of Pinedra's cores from `settings/all.cfg` (`crt_hpos`, `crt_vpos`), Config while the setting
changes (the driver's `pnd_gl_position`). `tb_core_top` checks the tag (taken with it, none
without) and the way to the scanout; it and the 11 ring scenes pass.

**Sweep** (build host C 1 to 8, build host A 9 to 16): 37,081 to 37,335 ALMs (88 to 89 %); 2, 4, 5, 7, 9 and
13 meet every clock; 3 does not fit; 1, 6, 8, 10, 12 and 15 miss the HDMI clock (−0.007 to
−0.486 ns), 14 and 16 the core's (−0.365, −1.190), 11 another (−0.097). Seed 7: 37,267 ALMs, core
+0.427 ns (hold +0.249), HDMI +0.295 (hold +0.241), worst other +0.241, the largest worst slack of
the six; now the project's (`Pinedra.qsf`). Its 17 cores (`build.sh cores`): `release/cores.md5`,
kept in `$PND_WORK/rbf/cores_seed7_v090/`.

**Device** (the clean test card; seed 7, RBF `c47e5464…`): the 10 host-binned scenes,
`frame_sequence` and the 19 game frames bit-exact, identity version 9, HDMI OK; Quake II 620
47.3 fps, Descent flight 7000 70.7. Config's demo on the device moved the picture 6 pixels right
and 2 lines up: the word read back `0x534F5041 00001E03`. The daemon, with `crt_hpos=10` and
`crt_vpos=-3` in `settings/all.cfg` and the word's tag cleared before, wrote `0x534F5041 00001D05` at
the load of Pinedra Config's core. With the vertical sync following the
analog video (a temporary `Pinedra.CFG`, removed after) and the word written through `/dev/mem`,
`tools/core/refresh.py` counted 59.9738 Hz in 480i (10 pixels right, 3 lines up), 59.9729 in 480p
(24 left, 3 down) and 50.0177 in 288p (30 right, 16 up): 0.8.0's rates (a pixel more a line would
be 1,260 ppm).

## 2026-11-08 — Core 0.8.0: the analog picture's position in the OSD (PASSED on the device, seed 4; 6 seeds of 16)

**Why.** A CRT's overscan hides the edges of the analog picture, and not every TV can move it.
Pinedra Config's CRT visible area (driver 0.2.0) sets the size; the position belongs to the core,
under the picture's other analog options, so every program sees it alike and HDMI stays as it is.

**The change** (`e718b3c`; `rtl/core/scanout.sv`, `doc/CORE.md` §7 "Position"): Analog H position
(`O[11:7]`) and Analog V position (`O[16:12]`), two's complement, move the syncs against the
picture, 2 pixels and 1 line a step, from 32 pixels left to 30 right and 16 lines up to 15 down;
the line and field lengths stay, so the refresh does too, and an interlaced field's half line stays
put. Pixels and lines that would come too near a moved sync blank (data enable low there too).
Identity version 8; a game's own OSD lines from `O[17]`. `sim/scanout`: 9 new cases with the
picture moved in every mode, ALL PASS; `tb_core_top` and the 11 ring scenes pass (their identity
check now waits for version 8).

**Sweep** (build host C 1 to 8, build host A 9 to 16): 37,157 to 37,327 ALMs (89 %); 2, 4, 6, 7, 8 and 12
meet every clock; 1 and 14 do not fit; 5, 9, 10, 13, 15 and 16 miss the HDMI clock (−0.142 to
−1.224 ns), 11 the core's (−0.406), 3 another (−0.881). Seed 4: 37,160 ALMs (0.7.3's seed 16:
37,049), core +0.699 ns (hold +0.245), HDMI +0.284 (hold +0.259), worst other +0.245, the largest
worst slack of the six; now the project's (`Pinedra.qsf`). Its 17 cores (`build.sh cores`):
`release/cores.md5`, kept in `$PND_WORK/rbf/cores_seed4_v080/`.

**Device** (the clean test card, no `MiSTer.ini`; seed 4, RBF `5d2b1053…`): the 10 host-binned
scenes, `frame_sequence` and the 19 game frames bit-exact, identity version 8, HDMI OK; Quake II
620 47.2 fps, Descent flight 7000 70.9 (0.7.3's seed 16: 47.1 and 70.8). With the vertical sync
following the analog video and the picture moved (a temporary `Pinedra.CFG`, removed after),
`tools/core/refresh.py` counted 59.9738 Hz in 480i (10 pixels right, 3 lines up), 59.9738 Hz in
480p (24 left, 3 down) and 50.0176 Hz in 288p (30 right, 16 up) against the HPS's crystal: the
rates of 0.7.3.

## 2026-11-07 — Core 0.7.3: every line of a mode the same length (PASSED on the device, seed 16; 7 seeds of 14)

**Why.** A tester's Sony TV at 15 kHz showed every vertical edge jagged, MiSTer's OSD's too. Since
2026-11-06 the scanout refreshed at 60.000 Hz within 2 ppm: a fixed number of lines per field one
pixel longer, spread evenly. A CRT's line sync follows each line, so the lines after a long one
were shifted by up to a pixel. Nothing on the TV needs 60.000 Hz (dropped for good, also as an option).

**The change** (`rtl/core/scanout.sv`, `doc/CORE.md` "Refresh"): the long lines and their
accumulator removed; lines of 794 pixels at 31 kHz and in 480i, 796 in 240p, 800 in 576i and 801
in 288p: 59.974, 59.974, 59.937, 50.000 and 50.018 Hz. `sim/scanout` (`make run`): every mode's
lines, syncs and refresh as expected, ALL PASS. The core's info request is gone with it
(`Pinedra_MiSTer.sv`: `info_req` 0, nothing asks for MiSTer's info box since 0.7.2's text).

**Sweep** (build host A 1 to 3, 5 to 7, 10, 11; build host C 12 to 17): 37,028 to 37,236 ALMs (88 to 89 %);
2, 5, 6, 10, 13, 16 and 17 meet every clock; 1, 11, 12, 14, 15 miss the HDMI clock (−0.027 to
−0.695 ns), 7 the core's (−0.314), 3 another (−0.920). Seed 16: 37,049 ALMs, core +0.683 ns (hold
+0.214), HDMI +0.338 (hold +0.245), worst other +0.214, the largest worst slack of the seven; now
the project's (`Pinedra.qsf`). Its 17 cores (`build.sh cores`): `release/cores.md5`, kept in
`$PND_WORK/rbf/cores_seed16_v073/`.

**Device** (the clean test card, no `MiSTer.ini`; seed 16, RBF `66453bdf…`): the 10 host-binned
scenes, `frame_sequence` and the 19 game frames bit-exact, identity version 7, HDMI OK; Quake II
620 47.1 fps, Descent flight 7000 70.8 (0.7.0's seed 5: 47.3 and 70.7). With the vertical sync
following the analog video (OSD bit 6, set for the test through a `Pinedra.CFG`, removed after)
`tools/core/refresh.py` counted 59.9732 Hz over 300 scanout fields against the HPS's crystal
(59.974 against the FPGA's; the two crystals differ by about 13 ppm), 60.000 before. Whether the
tester's TV shows straight edges is the tester's to see.

## 2026-11-07 — Core 0.7.0: an info box when no program runs, the reset button's order, black until the first frame (PASSED on the device, seed 5; 5 seeds of 13)

**Why.** On a clean MiSTer (Mr. Fusion, update_all, Pinedra through its database) a Pinedra core
started before the one-time `pinedra_setup` stayed black: no daemon, no program, no word why. The
same card, restarted with the I/O board's reset button while Quake II drew, then gave every core's
write another write's data (the identity word at 0x10 a display word, the epoch never acknowledged)
on every load until the power was cut: the button goes straight to the HPS's cold reset, cutting a
write burst of the core's in the f2sdram port, which only a core reset lets
`f2sdram_safe_terminator.sv` finish. After the power cut the screen was white until the first
frame: framebuffer 0 holds what the memory held.

**The changes.**
- The daemon's hello (`CORE.md` §6, 0x30 [63:33]): `cmd_proc`'s `alive` on a change of those bits
  since its first poll, a ring session or a host-binned frame; without it 5 s after reset
  `Pinedra_MiSTer.sv` pulses `hps_io`'s `info_req` (info 1), every 5 s, and main shows the OSD text's
  `I` line ("Pinedra: nothing started. Run pinedra_setup from the Scripts menu once.";
  `mkconfstr.py` turns `\n` into line breaks). Identity version 7.
- `sys_top.v` (marked "(Pinedra)", `TIMING.md`'s list of local framework changes): the reset button,
  down 10 µs, sets `reset_req` (the core and the scaler stop, the terminator finishes the burst);
  the HPS's cold reset request follows 1 ms later, held while the button is down and at least
  100 ms.
- `core_top`'s `shown` (a frame finished since reset): the scanout's colours black before it,
  HDMI black by `FB_FORCE_BLANK` (applied before main's OSD, which stays visible).

**Simulation.** `tb_core_top` PASS with three new checks (no program seen before any, the hello
seen, not shown before the first frame and shown after it); `tb_core_ring` the 11 golden scenes
bit-exact with BINS PASS and `+input`, `+restart`, `+abandon`, `+wrap=64`, each with the new check
that a session counts as a program.

**Sweep** (build host A 2 to 8, build host B 9 and 10, build host C 11 to 14; seed 1 left unfinished): 37,106 to
37,304 ALMs (89 %); 8 does not fit; 2, 4, 5, 7 and 10 meet every clock; 3, 6, 9, 11 to 14 miss
(the HDMI clock −0.140 to −2.271 ns, 9, 12, 13 the core's). Seed 5: 37,225 ALMs, core +0.673 ns
(hold +0.247), HDMI +0.414 (hold +0.252), worst other +0.266; now the project's (`Pinedra.qsf`).
The info box was first seen on the device with seed 2 of the build before (the hello and the box
alone): with no daemon greeting the core it came after 5 s, every 5 s; with the daemon greeting it
(the test core in a copy of the table) Config started and no box came.

**Device** (the clean test card in the MiSTer, no `MiSTer.ini`; seed 5, RBF `90467776…`):
the 10 host-binned scenes, `frame_sequence` and the 19 game frames bit-exact, identity version 7,
HDMI OK; the frame periods 1 to 2 % shorter than seed 7's on the other card (Quake II 620 47.3
fps, Descent flight 7000 70.7). Quake II's timedemo (`20261107-1355`, libGL `049712a9…`) 79.9 fps at
640 × 480 and 49.5 at 1024 × 768, the core's time a frame 8.45 and 18.31 ms against 8.72 and 18.81
with seed 7 on the other card: the core no slower; at 640 × 480 the CPU bounds the frame, and
that card's ARM side is not the other's.

On the test card, Quake II drawing, the reset button was pressed: after the restart Pinedra
Config started without a power cut (the reset order holds). Its info box came up first: right
after a boot the daemon starts last (`user-startup.sh`), so a core loaded quickly hears no hello
for 5 s. Core 0.7.1 is 0.7.0's compile with the box's text for that case too ("Pinedra: no
program yet. If nothing starts: run pinedra_setup from the Scripts menu once."): the 17 cores'
OSD text swapped again (`build.sh cores`), the logic and timing seed 5's.

## 2026-11-07 — Frames shown in order with the vertical sync; the framebuffer shown in the display word (PASSED on the device, seed 7; 6 seeds of 14)

**Why.** Quake II with the driver's vertical sync counted 60 fps and stuttered standing still: its
frames ended about one refresh after their start, now just before a refresh, now just after, and
a screen shows the last frame finished when it takes a base. `driver/tools/framepace.c` (new)
watched it from the side: 1199 frames in 20 s, yet 312 refreshes without a new frame and 312 with
two, one of them never shown. Nothing the ARM could read said which framebuffer a refresh took.

**The change** (`CORE.md` §5 "In order", §6, identity version 6). `cmd_proc` latches `0x30` [32]
at every poll (`in_order`); in `core_top` a finished frame waits in `d_pend` until the screen the
vertical sync follows has taken the one before (`fb_seen`, set at that screen's take: HDMI's blank,
or the scanout's field end), a newer one taking its place; without the flag as before. The display
word (`0x2008`) carries the base that screen took in [63:32]. The driver sets the flag while its
swap interval is on (`dev_in_order`, from version 6 only).

**Simulation** (`tb_core_ring`, `tb_core_top`). The 11 golden scenes bit-exact with BINS PASS;
`+input`, `+restart`, `+abandon`, `+wrap=64`; `frame_sequence` with `+vbl` 50k to 400k, with and
without `+inorder`, and `+vsync_analog +inorder`; `gradients` and `many_states` with `+frames=4`,
`+rotate` (3, and 4 with `+inorder`) at the same blanks: no tile written into a framebuffer on
screen. New `+pace`: the tail moves one frame per refresh the display word counts, as the
driver's vertical sync, `+pace_at` clocks after it plus up to `+pace` more, so that frames end
near the next refresh, as Quake II's did; at 60 Hz
(`+vbl=1666667 +pace_at=1600000 +pace=40000`, 30 frames) the old logic showed 24 new, 8 again,
skipped 6, in order 30, 2 and 0; the display word's framebuffer right 32 of 32 times.
`tb_core_top` PASS.

**Sweep** (build host A seeds 1 to 8, build host B 9 and 10, build host C 11 to 14): 36,995 to 37,149 ALMs
(88 to 89 %); 5 and 6 do not fit (Error 11802); 3, 4, 7, 9, 10 and 14 meet every clock; 1, 2, 8,
12 and 13 miss the HDMI clock (−0.059 to −0.343 ns), 1 the core's too (−0.055), 11 misses setup
on the core (−1.769) and the HPS clocks. Seed 7: 37,086 ALMs, core +0.488 ns (hold +0.233), HDMI
+0.459 (hold +0.234), worst other +0.252; it is now the project's (`Pinedra.qsf`).

**Device** (seed 7, RBF `915cacc8…`): the 10 host-binned scenes, `frame_sequence` through the ring
and the 19 game frames bit-exact, HDMI OK; the periods those of seed 10 within 0.4 % (Quake II 620
46.3 fps, 400 73.2, Descent flight 9500 59.3, 7000 70.2). Quake II's timedemo 81.8 fps at 640 ×
480 and 48.6 at 1024 × 768, as before; its demo with the vertical sync 5 frames never shown in
30 s at 640 × 480 against 98 with the flag cleared (`BENCHMARKS.md`, 2026-11-07). The 17 cores of
`build.sh cores` from this compile are in `_Pinedra GPU` (`release/cores.md5`); Pinedra Config
starts from its core (identity version 6).

## 2026-11-06 — The scanout at 60.000 Hz, HDMI following it (PASSED on the device, seed 10; 6 seeds of 10)

**Why.** HDMI ran at main's CVT rate for each framebuffer size, which rounds its pixel clock down to
0.25 MHz: measured 59.952 Hz (640 × 480 as 1280 × 960), 59.862 (800 × 600), 59.796 (1024 × 768),
59.855 (1280 × 720), 59.876 (1920 × 1080). A recording or a video at 60 fps repeats a frame every
5 to 21 s. `vsync_adjust=1` or `2` makes main set the HDMI pixel clock so that its frame lasts as
long as the core's analog field (hps_io's `video_calc` counts it at 100 MHz), keeping
`vscale_mode=4`'s whole multiples: on the device both gave 59.524 Hz at every size, the 480p
scanout's 25 MHz / (800 × 525).

**The change** (`CORE.md` §7). Every scanout mode at 60 or 50 Hz within 2 ppm: lines of 793 pixels
(480p, 480i), 795 (240p), 801 (288p), 576i's 800 as it was, and k of every m lines from a field's
last active line on one pixel longer (the first front-porch pixel sent twice, so the time from a
horizontal sync to the next line's pixels stays the same), spread by an accumulator: 342 in 525,
171 in 262, 43 in 262, 88 in 312. 480p's sync moves 3 pixels earlier (653 to 749). `tb_scanout`'s
reference follows; the 15 cases pass and it checks each mode's rate (480p and 480i 59.99995 Hz,
240p 60.0001, 576i and 288p 50.0000). `tb_core_ring` gradients with `+vsync_analog` passes.

**Sweep** (build host A seeds 1 to 8, build host B 9 and 10): 36,910 to 37,184 ALMs (88 to 89 %); 3, 4, 5, 7,
8 and 10 meet every clock, 1, 2, 6 and 9 miss the HDMI clock (−0.007 to −0.777 ns). Seed 10:
36,910 ALMs, core +0.839 ns, HDMI +0.199, worst other +0.237.

Device (seed 10, RBF `9a292dd4…`, and the 17 cores of `build.sh cores` from it in `_Pinedra GPU`,
`release/cores.md5`): the 10 host-binned scenes, `frame_sequence` through the ring and the 19 game
frames bit-exact, HDMI OK; the periods those of seed 3 within 0.4 % (Quake II 620 46.3 fps, 400
73.4, Descent flight 9500 59.1, 7000 70.2). With `vsync_adjust=1` in `[Pinedra GPU]` the display
word counts 60.0000 Hz at 640 × 480, 800 × 600, 1024 × 768, 1280 × 720 and 1280 × 1024 and 60.0003
at 1920 × 1080 against the HPS crystal (`CLOCK_MONOTONIC_RAW`, 600 blanks), 59.9986 against NTP's
clock: the two boards' crystals, a frame every 12 minutes against an exact 60 fps.

The same evening the 17 cores again from this compile (build host B, `build.sh cores`: the string
ROM only, placement and timing unchanged, `Pinedra.rbf` still `9a292dd4…`), with ZL and ZR in
the pad's buttons (`confstr/pinedra.txt`; the input bridge passed all 32 bits already); the new
`release/cores.md5`. On the device Pinedra Config and Quake II start from them, and the triggers
arrive in SDL as the game controller's (events written into the input ring by hand).

## 2026-11-04 — The walker and the stepper trimmed (PASSED on the device, seed 3; 8 seeds of 10)

**The change** (`TIMING.md` §3.4, area). After change K one seed of 18 met every clock at 90 to 91 %
of the ALMs. Four steps in `rtl/raster/`, each bit-exact against the model (`tb_quad_planes` 137,108
pixels, `tb_quad_coverage` 21,050 quads with and without the depth test, 51 records of 300 with an
edge value beyond 2^38), and the whole core the same to the clock: the 11 golden scenes pass and the
23 game frames of `tb_core_ring +frames=3` have the same periods and every `PROF` counter the same as
before.
1. The stepper's accumulators hold each quad's first pixel center: `record_prep` evaluates the planes
   at (dxq + 8, dyq + 8), z + 128 (added at its input, so the constant's delay stays a shift register
   in M10K), and the stepper's two derived constants per plane go (1,188 registers and their adders).
   The renderer's depth bound for the walker subtracts 8 (C1 + C2); `tb_core_ring`'s two models of
   it follow.
2. The walker's pixel offsets from the walking record's slopes instead of a copy in each bank; of the
   slopes' multiples ×3, ×5 and ×7 registered.
3. The walker's 24 sample adds 30 bits instead of 43 (sign and zero from the low part and the high
   part's compares with -1, 0 and 1).
4. The walk 40 bits instead of 48, the origin values clamped into [-2^38, 2^38) (every value of the
   walk lies within 2^37 of them).

**Three sweeps**, build host A seeds 1 to 8 and build host B 9 and 10:

| | ALMs | seeds that met every clock |
|---|---|---|
| before (2026-11-03, seeds of four sweeps) | 37,725 to 38,017 (90 to 91 %) | 1 of 18 |
| A: steps 1 and 2 | 37,144 to 37,327 (89 %) | 6 of 10 |
| B: steps 1 to 4 | 36,931 to 37,174 (88 to 89 %) | 7 of 10 |
| C: B with the 128 at `record_prep`'s input | 36,939 to 37,164 (88 to 89 %) | 8 of 10 |

Seed 3 of C: 37,131 ALMs, core +0.455 ns, HDMI +0.314, worst other +0.249. By entity against seed 6
of 2026-11-03: the stepper 4,409 → 3,499 ALMs (6,741 → 4,946 ALUTs, 9,737 → 8,730 registers), the
walker 3,255 → 2,772 (5,088 → 4,136, 4,240 → 3,552), `record_prep` 192 → 301; the core's ALUTs
48,976 → 46,401 and registers 53,957 → 52,810. The chip's ALMs fell by less than the entities'
sum: with room the fitter packs less densely.

Device (seed 3, RBF `4db0928c…`, `_Other/Pinedra.rbf`): the 10 host-binned scenes, `frame_sequence`
through the ring (48 tiles, 78 record references) and the 19 game frames bit-exact, HDMI OK (59.93
and 59.95 Hz); the frame periods as with change K's core within ±0.4 %: Quake II 620 46.3 fps (46.1),
400 73.1 (73.1), Descent flight 9500 59.3 (59.4), 7000 70.4 (70.3), 6000 58.9 (59.0).

## 2026-11-03 — Records three words a clock, snapshots read ahead, four state slots (PASSED on the device, seed 6; one seed of 18)

**The change** (BUDGET.md K, CORE.md §3.2, §4, TIMING.md §3.4). The record reader drops a record's
line padding as its words arrive and hands the sequencer groups of three words, one a clock. It
reads the state snapshots ahead itself, at the header of every record whose state index differs
from the one before it, into a FIFO of four snapshots, and the sequencer takes their groups beside
the record's. Four state slots instead of two, taken in turn; the pixels carry {buffer, slot}. The
texture unit's pass issue takes a pass's texture size and format from its quad (22 bits through the
row FIFO) instead of through the slots' configuration mux of eight. The walker tells the stepper a
row's first quad with a register of its own, one `dont_merge` copy per plane, instead of the
stepper's 12-bit column compare. `tb_core_ring +frames=3`: the 23 game frames bit-exact, Quake II
11.3 to 13.8 % shorter periods, Descent −18.5 to +2.2 %, Quake III 7.5 %, Half-Life 8.5 %, Serious
Sam 11.2 %, Warzone 6.2 %; a new check compares every snapshot read ahead with the one the
sequencer wants. The 11 golden scenes and the walker, stepper and tile renderer benches pass.

**Five sweeps**, all at 90 to 91 % of the ALMs (the core before: 5 seeds of 14 at 89 to 90 %):

1. The first tree, with the stepper taking empty quads during its emissions (a second copy of its
   planes): 1 seed of 7 met every clock (seed 4, +0.055 ns; seed 3 still routing after four
   hours). Bit-exact on the device, Quake II 620 47.1 fps.
2. Plus three copies of the plane slopes and the walker's row flag: 1 of 13 (seed 7, +0.001 ns;
   two did not fit). Three of the four new failing paths were the empty-quad change's: dropped
   (267 ALMs; it saved 1 to 3 % of Quake II's period).
3. Without it, and the texture unit's size and format through the row FIFO: 2 of 15 (seeds 8 and
   16, +0.071 and +0.247 ns); seed 16 bit-exact on the device. The row flag, one register steering
   the 1,430 accumulator bits of the stepper's 11 planes, failed by 2.1 and 1.1 ns in two seeds.
4. The row flag copied per plane: 1 of 18 (seed 6, +0.061 ns). The flag no longer fails; the
   failing paths are spread over the whole core (lanes, texture unit, perspective division, the
   OSD, the arbiter, the sequencer's plane slopes), and the fitter places 40,537 of the 41,910
   ALMs (97 %).
5. One adder per plane in the stepper instead of two, for area: about 250 ALMs more (38,100 to
   38,265 in most seeds; the choice in front of the carry chain does not fit into the adder's
   ALMs), 2 of 15: reverted.

Seed 6 of sweep 4: 37,725 ALMs, core +0.061 ns, HDMI +0.159, worst other +0.179 (hold). By
TIMING.md's rule this is not closure: one seed of 18 met every clock, and the next change to the
core has to bring the area down first.

Device (seed 6, `_Other/Pinedra.rbf`): the 10 host-binned scenes, `frame_sequence` through the ring
and the 19 game frames bit-exact, HDMI OK (59.94 to 59.98 Hz); the periods within −1.3 to +0.3 % of
the simulation's: Quake II 620 46.1 fps (before 39.8), 400 73.1 (63.5), Descent flight 9500 59.4
(48.0), 7000 70.3 (65.3), 6000 59.0 (60.1).

## 2026-11-02 — The OSD's status for the ARM; the core's name from a MIF (PASSED on the device, seed 4)

**The change.** The input bridge writes `hps_io`'s `status[63:0]` to control block 0x2010 after
reset and at every change (CORE.md §6, identity version 5), and `hps_io`'s `CONF_STR` ROM is an
`altsyncram` read from `cfgstr.mif` (a local addition to the framework, TIMING.md §1), so that one
compile gives a core per game by `quartus_cdb --update_mif` (DISTRIBUTION.md). `tb_core_ring
+input` (gradients, 355 events, 40 status changes) and `tb_core_top` pass.

Sweep of 14 seeds (build host A 12, build host B 2; seed 9 stopped after three hours of routing): 37,348 to
37,533 ALMs (89 to 90 %); seeds 2, 4, 7, 8 and 10 pass every clock. Seed 4: core +0.536 ns, HDMI
+0.355, worst other +0.244.

Device: the 11 golden scenes (`frame_sequence` through the ring, `run_frame.py`'s runner predates
its fences) and the 19 game frames bit-exact, the periods those of seed 10 (Quake II 620 40.0 fps,
Descent flight 7000 65.2 fps), HDMI OK, installed as `_Other/Pinedra.rbf`. From the finished
compile `build.sh cores` made the 16 game cores of `fpga/confstr/cores.txt` (19 minutes); the
Quake II core's "FPS counter" read back at 0x2010, the Quake core started by `pinedrad.sh`.

## 2026-11-01 — A bin heap overflow released its record twice (PASSED on the device, seed 10)

**The hang.** Jedi Academy's single player hung the whole core at the cut from the opening crawl to
the first 3D frame, the same frame every time (about frame 8,780 of `+map yavin1`): the command
processor stopped with some 6,900 ring words to go, the overflow flag of `CTRL + 0x18` went from 0
to 1 at that moment, and a new session was refused ("the core did not take epoch") until the core
was reloaded. The frame overflows its 8 MB half of the bin heap, which the bring-up core meets by
dropping what does not fit (SPEC §9.4's spill is not implemented). In `binner` the dropped record's
path set `rec_release` and went to `B_IDLE` in the same clock; `setup_unit` moves its release count
`p_rel` the clock after, so `B_IDLE` saw the dropped record still valid, took it again and released
it twice. `p_rel` then stood ahead of `p_done`, `rec_valid` (`p_done != p_rel`) stayed high, and
the binner looped over empty record slots and never took the frame end the command processor waited
for in `S_FE_TABLE`. With other records waiting, the extra take did not hang but read the next
record's first header word from the dropped slot. Now the dropped record passes `B_DROP`, one clock,
before `B_IDLE`.

Found in simulation: the PC capture of the cut (`pndreplay --emulate --capture`, frame 10157 of
the census trace, 12,747 triangles) runs through with the full heap (10.97 M clocks); with the heap
cut to 6 MB it overflows, and three copies in one session (`+frames=3`) hung with the committed RTL
(`cmd_proc` in `S_FE_TABLE`, the binner in `B_HDR0`; `tb_core_ring +timeout=NS` now prints where
the units stand) and run through with the fix. Without an overflow the clocks are those of before
(35,709,581 to the third fence of the full heap); the 11 golden scenes pass bit-exact, bins too.

Sweep of 10 seeds (build host A 5, build host C 4, build host B 1): 37,320 to 37,543 ALMs (89 to 90 %); only seed
10 passes every clock; the HDMI clock failed on 7 seeds (−0.045 to −1.028 ns), the core clock on 5.
Seed 10: core +0.351 ns, HDMI +0.204, worst other +0.227.

Device: the 11 golden scenes (through the ring, bins too) and the 19 game frames bit-exact, the
periods those of seed 2 (Quake II 620 40.0 fps, Descent flight 7000 65.3 fps), HDMI OK. Jedi
Academy's single player goes on past the cut with the overflow flag set; afterwards it ran out of
the ARM's memory (the system froze before the out-of-memory killer acted), a separate matter.

## 2026-10-31 — A new session while frames render; the vertical sync (PASSED on the device, seed 2)

**The session race.** Quake III's `vid_restart` closes the driver and opens it again within
milliseconds. The new session's store sets the epoch and a tail of 0 in one word while the old
session's frames still render; the command processor rightly waits with the epoch until no frame
renders, but its next branch took the new tail as the old session's and ran the old ring from
`CMD_HEAD` round to 0, rendering stale frames one after another (40 M clocks each), so the driver's
second of waiting for the acknowledgement ran out ("the core did not take epoch"). Now
`cmd_proc` takes a tail only for the epoch of the session it runs, and `pnd_gl_close` returns once
the core has finished the last frame. `tb_core_ring +restart` starts a new session as the scene's
frame starts rendering: with the committed RTL the old ring ran past its tail in every scene, with
the fix all 11 scenes pass (bit-exact, bins against the model). Verilator 5.032 aborted with an
internal fault on `{20'd0, pw[6][31:20]} == last_epoch`; `pw[6][31:20] == last_epoch[11:0]` is the
same and builds.

**The vertical sync.** At every HDMI blank, or every scanout field when the OSD's new "VSync
follows" says Analog video (or HDMI has no blanks), the input bridge writes the screen's refresh
count to `CTRL + 0x2008`; core version 4. The driver's swap interval waits for those refreshes.
`tb_core_ring` checks the word with `+vbl` (HDMI) and `+vsync_analog` (fields). A first build also
carried the number of the frame on screen along the display path (some 200 ALMs more): of 10 seeds
none passed, every HDMI clock failing inside `ascal` (`o_hacc` to `o_div`/`o_dir`) at 90 % of the
ALMs. Without the frame numbers: 37,293 to 37,468 ALMs (89 %); seeds 1, 2, 7, 8 and 10 pass every
clock, 4, 5, 6 and 9 fail, Quartus stopped on 3. Seed 2: core +0.224 ns, HDMI +0.370, worst other
+0.178.

Device: the 11 golden scenes and the 19 game frames bit-exact, the periods within 0.5 % of seed 7
(Descent flight 3500 once 8 % slower, twice as before in a rerun), HDMI OK. The display word counts
60 refreshes a second from HDMI. Descent 2's demo at 640 x 480: 8.4 to 8.6 ms a frame without the
vertical sync, 16.69 ms (59.92 fps, the HDMI mode's refresh) with it, set by `PND_VSYNC=1` or by the
game's own VSync option through SDL.

## 2026-10-31 — Main picks the HDMI mode for every framebuffer size again (PASSED on the device, seed 7)

Since the aspect change below, main never switched the HDMI mode when a game changed its size:
1280 × 720 went out in the 1920 × 1080 mode, and after the TV woke from standby it showed the left
part of a 1920 × 1080 picture stretched over the screen (most likely HDMI still in the mode of the
640 × 480 framebuffer the core starts with, which the scaler cannot shrink a 1920-pixel line
into). Main
learns of a new framebuffer from a checksum `sys_top.v` makes of its parameters (`fb_crc`), which
XORs the width and height with `VIDEO_ARX`/`ARY`: as those are now the framebuffer's width and
height, they cancel, and the checksum never changes. Main otherwise re-reads the video only for
a new analog mode (the OSD's analog video option did it by hand). Now `Pinedra_MiSTer.sv` toggles
hps_io's `new_vmode` at every new framebuffer size, which main sees as a new video mode.

Sweep of 10 seeds (build host A 5, build host C 4, build host B 1): 37,147 to 37,402 ALMs (89 %); 1, 2, 5, 6, 7
and 10 pass every clock, 3, 4, 8 and 9 fail. Seed 7: core +0.414 ns, HDMI +0.487, worst other
+0.221. Device: the 11 golden scenes and the 19 game frames bit-exact, the periods those of seed 8
(within 0.4 %), HDMI OK. Descent 2's demo at each size, the HDMI refresh against main's
reduced-blanking mode for it: 640 × 480 59.922 Hz (1280 × 960, 59.920), 800 × 600 59.834 (59.837),
1024 × 768 59.873 (59.870), 1280 × 720 59.977 (59.979), 1920 × 1080 59.932 (59.934).

## 2026-10-31 — HDMI at 16:9: the aspect, the scaler's bursts, frames drawn into a framebuffer on screen (PASSED on the device, seed 8)

At 1280 × 720 and 1920 × 1080 the TV showed 4:3 and the picture tore, flickered and showed noise,
although every frame the core wrote was bit-exact (`doc/BENCHMARKS.md`, baseline). Three changes,
one build each:

1. **Aspect.** The core reported a fixed 4:3 (`VIDEO_ARX/ARY`), so main made the HDMI mode narrower
   than a 16:9 framebuffer and the scaler shrank each line. Now the framebuffer's own width and
   height (square pixels). With the aspect two counters went into the control block (+0x40,
   `doc/CORE.md` §6): the clocks the DDR port made a request wait and the scanout's underruns.
   Sweep of 10 seeds: only seed 3 passed every clock.
2. **The scaler's bursts.** `ascal` reads the framebuffer in bursts of `N_BURST` bytes, 256 by
   default, one at a time: 30 of them per 1920-pixel line, 0.46 µs each at 1080p60, and the core's
   own bursts in between. `sys_top.v` (the `MISTER_SMALL_SCALER` block) now sets 2048, as the menu
   core has it: 8 times the time per burst for 4 more M10K. Sweep of 10 seeds (build host A 5, build host C
   4, build host B 1): 2, 4, 7, 9 and 10 pass, 3, 5 and 8 fail, 1 and 6 did not fit. Seed 2: 11 golden
   scenes and 19 game frames bit-exact.
3. **Frames drawn into a framebuffer on screen.** The scaler takes `FB_BASE` at its vertical sync
   and the scanout at the end of a field; the core started the next frame at once, into the
   framebuffer they were still reading. Whenever the core had the next frame queued (always when
   GPU-bound: every game at 1280 × 720 and above), tiles of frame n + 2 appeared over frame n for up
   to one refresh: horizontal tears, the picture jumping back and forth in time. Now `cmd_proc`
   starts a frame's tile rendering only once its framebuffer has left both screens (`S_FE_HOLD`,
   `fb_hold` from `core_top.sv`), a new base waits while the scaler's blank (`FB_VBL`) lasts (so the
   scaler never samples a 32-bit base in the middle of a change, and the core knows the one it
   took), and a watchdog of 84 ms without a blank ends the waiting for HDMI. The driver takes three
   framebuffers in turn (the third at 0x3380_0000), so a frame draws into the one of three frames
   before, which has left both screens unless the frame before took less than one refresh;
   `+0x40` [63:48] counts the frames that waited. `tb_core_ring` got
   an HDMI scaler (`+vbl=N`: blank, vertical sync, the framebuffer it reads as `ascal.vhd` does)
   and three framebuffers in turn (`+rotate`): gradients, frame_sequence and many_states at four
   scaler periods bit-exact, frames waiting where they must, no tile write into a framebuffer on
   screen.

Sweep of 10 seeds (build host A 5, build host C 4, build host B 1): 37,233 to 37,460 ALMs (89 %); 3, 7, 8, 9
and 10 pass every clock, 1, 2, 4 and 6 fail, Quartus aborted on 5. Seed 8: core +0.313 ns, HDMI
+0.483, worst other +0.249. Device: the 11 golden scenes and the 19 game frames bit-exact at the
periods of before (Q2 620 40.0 fps, D1 7000 65.2 fps), HDMI OK; Descent 2's demo at 1920 × 1080
(core-bound, 43 to 54 ms a frame) ran without a frame waiting. Benchmark (`BENCHMARKS.md`,
2026-10-31): frames from 1024 × 768 up at most 2.7 % slower, but fast frames wait (Descent 2 at
640 × 480 19 % slower, 800 × 600 10 %), as two screens hold framebuffers at phases of their own.
The driver now takes four framebuffers (the fourth at 0x3F80_0000, the texture heap 8 MB smaller):
Descent 2 at 800 × 600 86.9 fps again, at 640 × 480 118.2 (a frame waits only when the two before
finished within one refresh). On the TV (LG C1) the 1920 × 1080 picture of Descent 2's demo is
clean: no bands, flicker or noise.

## 2026-10-30 — Bin heap layout: the tile table no longer covers state snapshot 256 (PASSED on the device, seed 8)

Serious Sam's intro lost objects and shading from frame to frame (the statue, blob shadows,
the darkening passes). The binner's offsets were sixteen times too small (`binner.sv`:
`TABLE_LINE = 19'h0400`, `REC_START = 19'h1040`, where `doc/CORE.md` §4 puts the tile table at
0x100000 and the records at 0x104000, 64-byte lines 0x4000 and 0x4100): the tile table, written
at `FRAME_END`, landed on state snapshots 256 to 267 (3 KB at 1024 × 768), and records from
0x41000 would have met snapshots from 1,040 on. Quake II, Quake III, Descent, Half-Life and
Warzone stay below 256 snapshots a frame; Serious Sam takes 380 to 480, and the draws of those
twelve snapshots rendered with tile-table pointers as their state. Found from the intro traced
on Mesa and replayed on the device (`pndreplay --dump`): the model matched Mesa, the core did
not; a bisection of frame 3720's ring by draws on the device gave draw 255, the first with
snapshot 256, and `tb_core_ring` showed the snapshot's memory full of pointers. Fix: the
offsets of the document. New golden scene `many_states` (320 quads, one state each, blended
with the constant colour of its own snapshot): 45 words wrong with the old offsets in
`tb_core_ring`, none after.

Sweep of 8 seeds (build host A): 37,020 to 37,086 ALMs (88 %); 2, 4, 7 and 8 pass every clock, 3, 5 and
6 fail, 1 still routing when the sweep was read. Seed 8: core +0.499 ns, HDMI +0.447, worst
other +0.231. Device: the 11 golden scenes bit-exact through the ring (bins too), the 19 game
frames bit-exact at the periods of before (Q2 620 40.0 fps, D1 7000 65.2 fps), Warzone 1899
bit-exact (7.11 M clocks), Serious Sam frame 3720 bit-exact (2.68 M clocks, 37.3 fps), HDMI
OK.

## 2026-10-30 — Mip level bases of large textures (PASSED on the device, seed 4)

Warzone 2100's terrain is one 2048 × 2048 RGBA8888 page with mipmaps, and on the device its
smaller levels showed stripes. The level bases (`tile_renderer.sv`, `lvl_size`, summed in
`S_LVL`) came from `26'd1 << (ew + eh)` with 4-bit `ew`, `eh`: a shift amount is sized by itself,
so the sum wrapped at 16, the size of a level of 2^16 blocks (1024 × 1024 RGBA8888, 2048 × 2048
with 8-bit texels), and every later level started inside level 0. No earlier test texture was
that large: Quake II, Quake III and Descent stay below 1024 × 1024, the `texaddr` unit test
takes its bases from the model, and the golden scenes live in 4 MB. Fix: a 5-bit sum. New
golden scene `large_texture` (1024 × 1024 RGBA8888, 11 levels, each in its own colours, quads
at lambda 0 to 11, the texture at 16 MB): `tb_core_ring` showed 22,528 of 24,576 words wrong
before the fix, as the device did, and none after; 2048 × 2048 with three min filters likewise.

Sweep of 8 seeds (build host A): 36,923 to 37,095 ALMs (88-89 %); 4 of 8 pass every clock (4, 6, 7, 8),
seed 2 did not fit (routing), 1, 3 and 5 fail HDMI or the core clock (seed 3 by 8.2 ns). Seed 4: core +0.168 ns, HDMI
+0.438, worst other +0.141. Device: the 10 golden scenes bit-exact through the ring (bins
too), the 19 game frames bit-exact at the periods of before (Q2 620 40.0 fps, D1 7000 65.3
fps), HDMI OK. Warzone frame 1899 (`pndreplay --capture`, packed with
`tools/core/pack_ring_frame.py`): bit-exact, 7.11 M clocks (14.1 fps). Its simulation profile
(`+prof`, three frames): about 6.2 M of 7.3 M clocks carry a memory beat, 44 % of them the
renderer reading triangle records (83,000 tile references a frame, 28 tiles per triangle: large
triangles, the stencil shadow volumes among them), 25 % the texture cache, 16 % the scanout.

## 2026-10-29 — Input through the core; a killed program's frame is dropped (PASSED on the device, seed 2)

MiSTer's main program grabs every keyboard, mouse and gamepad and passes them only to the core
(`hps_io`), so a program on the ARM got no input. `rtl/core/input_bridge.sv` writes each `hps_io`
event (key, mouse packet, joystick 0 buttons, sticks) into a ring in the control block
(`doc/CORE.md` §6, identity version 3); it shares the scanout's arbiter port (the scanout only
reads, the bridge writes while the scanout has no read waiting). The command processor now drops
a frame the last session left half binned before it starts a new one (a game killed mid-frame
left the binner's tile lists filled, and the next program's first frame hung the core): the
binner's frame end clears them. `tb_core_ring +input` (random events while a scene renders) and
`+abandon` (a session stopped before `FRAME_END`, then the scene; the bins check had shown every
tile's records doubled) pass on all scenes.

Sweep of 16 seeds (build host A 1-8, build host C 9-16): 37,005 to 37,124 ALMs (88-89 %, the bridge is
lost in the seed noise), 8 of 15 pass every clock (2, 4, 7, 8, 13, 14, 15, 16; seed 6 crashed in
the fitter). Seed 2: core +0.280 ns, HDMI +0.774, worst other +0.237. Device: the 9 golden
scenes bit-exact through the ring (bins too), the 19 game frames bit-exact at the same periods
as before (Q2 620 40.0 fps, D1 7000 65.3 fps), HDMI OK. Input: keys, mouse and a gamepad made
with uinput reach the ring through main, SDL (the ports' "pinedra" driver) and the games (Quake
II menus, walking, mouse look; Descent II menus and flight). After `kill -9` of Descent II in
flight, Quake II's timedemo ran at once (42.9 fps).

## 2026-10-29 — The driver's fast path: GPU-bound on Quake II (PASSED on the device, J build seed 1)

`driver/src/gl_fast.c`: binary32, each vertex of a draw transformed and packed once, triangles
as 16-bit indices (`DRAW` with an index base), flat shading by the `DRAW` flag. Its packets are
checked by rendering them through the model (`pndreplay --capture`, `driver/tools/render_capture.py`):
all 19 game frames, replayed live from frame 0 with the copy thread, are bit-exact with the
model's render of the fast path's own packets, which also puts the indexed vertex fetch and the
flat-shading path of setup through the game frames on the device. The ARM and the PC build
produce the same packets. Against the exact path's images Descent differs in at most 25 pixels
a frame and Quake II in 0.5 to 3.8 % of its pixels, almost all by one step (frame 620: 10 %, by
one to three steps on a floor polygon clipped at the near plane).

Quake II frames 100 to 299 on the A9: 16.2 ms of CPU a frame on core 0 (30.1 ms on the exact
path) and 3.9 ms on core 1 for the stores; the replay waits 4 to 5 ms a frame for the core and
runs at 48 fps, the core's pace for those frames. 3.3 ms of the 16.2 is the replayer's decoding.
NEON (the transform; attributes read straight into the vertex) took the emulated time from 13.7
to 12.7 ms; packing in NEON registers was slower and was dropped. Whole traces, streamed: Quake
II 14.4 ms a frame (15.2 before NEON), Descent 7.0 and 8.7 ms (`driver/README.md`). The final
build again renders all 19 game frames bit-exact with the model's render of its packets.

## 2026-10-29 — The ARM driver drives the core live; two test frames corrected (PASSED on the device, J build seed 1)

`driver/` is the host side of SPEC §4.1 in C: a port of the driver model
`model/pinedra/gl/driver.py` (binary64, `-ffp-contract=off`) with the core's ring session,
fences, a texture heap with fence-deferred frees and three vertex buffers (`driver/README.md`,
`doc/CORE.md` §5). Traces become call streams (`driver/tools/trace_to_calls.py`); `pndreplay`
replays them emulated or on the core. The packets, with every address replaced by the CRC-32
of what it points to, are identical to the model's over the whole Descent traces (9,501 and
8,001 frames) and Quake II.

On the MiSTer the call streams are streamed over ssh and replayed live from frame 0, and the
framebuffer of each game frame is read back after its fence: all 19 game frames are bit-exact
with the model's images. Two of them only after a fix of the model: its bump-allocated texture
heap (96 MB) had run out before Quake II frame 1500, every world draw after that failed, and
q2_1500 and q2_2500 had held models and HUD only (the light 0.6 M clock frames). The model now
allocates first fit with blocks freed after their frame (14.8 MB at frame 2500); the two frames
are regenerated and bit-exact in the simulation and on the device:

| Frame | Simulation `+frames=3` | Device | |
|---|---:|---:|---:|
| Q2 1500 | 2.011 M (49.7 fps) | 2.005 M (49.9 fps) | −0.3 % |
| Q2 2500 | 1.590 M (62.9 fps) | 1.582 M (63.2 fps) | −0.5 % |

The ARM's stores into the FPGA's memory are the slow part of the host side: /dev/mem maps
it strongly ordered (it is not Linux RAM, `mem=511M`), and `driver/tools/membw.c` measures
92 to 95 MB/s for 64-bit stores, memcpy and NEON stores, 48 MB/s for 32-bit stores, 400 MB/s
for NEON loads. Quake II writes up to 711 kB of vertex data per frame. The driver's CPU time on
Quake II frames 100 to 299 is 32 ms per frame (3.6 ms of it decoding the call stream, about
5 ms the uncached copies), against the core's 40 to 62 fps: the CPU is the limit. Core 1, which
MiSTer's main process keeps at 100 % with its polling loop, can take the stores: a copy thread
there at nice −20 (`pndreplay --copy-thread`) stores 83 MB/s, main keeps 82 % of the core, the
frames stay bit-exact, and core 0 drops from 32.0 to 30.1 ms per frame (`driver/README.md`).

Log of the two frames: `$PND_WORK/out/device/20261029-143113/`. The
replaced frames are kept as `q2_1500_broken` and `q2_2500_broken` (`$PND_WORK/frames`, and
`~/pinedra-frames/ring` on build host A).

## 2026-10-29 — Early depth rejection in the walker (PASSED on the device with seed 1)

Change J of `doc/BUDGET.md` (`TIMING.md` §3.4). `depth_copy` keeps the tile buffers' depth
beside the lanes: the deepest sample of each pixel and its tile generation, four banks of
512 × 34 bits (8 M10K), written three clocks after each write of a lane's banks. The renderer
computes a depth bound per record from the plane words. While the walker holds a quad it reads
the copy for the next quad of the row, and if every pixel of that quad fails against the bound,
the quad takes one clock and leaves without pixels. SPEC D20 corrects the condition: the
stencil test must keep the sample on both `sfail` and `dpfail` (the model follows; 64 tests and
the golden scenes pass). Probes: `dut_quad_coverage` 122.3 MHz (worst path: the copy's read
data into `zr`), `dut_tile_renderer` 116.2 MHz. The walker testbench adds a `+ez` run: a random
copy, a random test per record, and the expected rejection of every quad checked. It passes on
six seeds. All unit testbenches and `frame_sequence` pass. The 19 game frames are bit-exact
with `+frames=1` and `+frames=3`, and no `TEXCACHE` check fires.

Sweep: 16 seeds on build host A, 57 minutes.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| **1** | **36,961 (88 %)** | **+0.599** | **+0.402** | **+0.211** |
| 2 | 36,868 | +0.046 | +0.300 | +0.046 |
| 3 | 36,732 | −0.638 | −0.404 | −0.638 |
| 4 | 36,850 | +0.424 | −0.014 | −0.014 |
| 5 | 36,959 | +0.585 | −0.283 | −0.283 |
| 6 | 36,795 | −0.423 | −0.115 | −0.423 |
| 7 | 36,757 | +0.762 | +0.385 | +0.219 |
| 8 | 36,833 | −0.073 | +0.302 | −0.073 |
| 9 | 36,861 | +0.556 | −0.805 | −0.805 |
| 10 | 36,837 | +0.229 | +0.386 | +0.195 |
| 11 | 36,820 | −0.405 | −0.152 | −0.405 |
| 12 | 36,839 | +0.539 | +0.073 | +0.073 |
| 13 | 36,802 | +0.474 | −0.179 | −0.179 |
| 14 | 36,796 | +0.488 | −0.320 | −0.320 |
| 15 | 36,864 | +0.300 | −0.383 | −0.383 |
| 16 | 36,841 | +0.674 | +0.257 | +0.216 |

The chip needs 36,838 ALMs on average, 313 more than after I (88 %). Six seeds pass every
clock (I: thirteen). None of the failures is in the walker or the copy:
- HDMI clock only (seeds 4, 5, 9, 13, 14, 15): the framework's scaler (ascal: `o_vdivr` ->
  `o_vfrac`, `o_div` -> `o_hfrac`, `o_hcpt`/`o_vcpt` -> `o_vcpt_pre3`/`o_pev`, polyphase taps).
- Seed 3, core clock: `dq_rsn` -> the renderer's `regs` (−0.638; seen before at seed 3 of the
  closure pass), and ascal (−0.404).
- Seeds 6 and 8, core clock: a lane's `rd_buf` -> the blender inputs `cdf2a`/`csf2a`/`cdp2a`
  (−0.423, −0.073); seed 6 also ascal (−0.115).
- Seed 11, core clock: the renderer's `dir_color` -> a lane's `wr_color` (−0.405), and ascal.

Seed 1 is the build: the largest HDMI margin of the clean seeds (+0.402 ns), core +0.599 ns,
worst +0.211 ns.
HDMI check: TMDS PLL locked, 59.50 Hz (the TV in standby). On the device all eight golden
scenes, `frame_sequence` and the 19 game frames are bit-exact. The heavy frames' periods are
within −1.2 to +0.6 % of the simulation's `+frames=3`, and the light Quake II frames are 10.8
and 13.7 % shorter, as before. Against I (seed 3) on the device:

| Frame | I | J | | fps |
|---|---:|---:|---:|---:|
| Q2 100 | 1.988 M | 1.739 M | −12.5 % | 50.3 → 57.5 |
| Q2 150 | 2.201 M | 1.866 M | −15.2 % | 45.4 → 53.6 |
| Q2 250 | 2.135 M | 1.901 M | −10.9 % | 46.8 → 52.6 |
| Q2 400 | 2.019 M | 1.560 M | −22.7 % | 49.5 → 64.1 |
| Q2 500 | 2.510 M | 2.335 M | −7.0 % | 39.8 → 42.8 |
| Q2 620 | 2.684 M | 2.499 M | −6.9 % | 37.3 → 40.0 |
| Q2 664 | 2.308 M | 1.952 M | −15.4 % | 43.3 → 51.2 |
| Q2 750 | 2.512 M | 2.390 M | −4.9 % | 39.8 → 41.8 |
| Q2 1500 | 0.614 M | 0.618 M | +0.7 % | 163.0 → 161.9 |
| Q2 2500 | 0.539 M | 0.537 M | −0.4 % | 185.6 → 186.2 |
| D1 2500 | 2.158 M | 2.151 M | −0.3 % | 46.3 → 46.5 |
| D1 3500 | 1.530 M | 1.534 M | +0.2 % | 65.3 → 65.2 |
| D1 4705 | 1.966 M | 1.964 M | −0.1 % | 50.9 → 50.9 |
| D1 6000 | 1.659 M | 1.661 M | +0.2 % | 60.3 → 60.2 |
| D1 7000 | 1.531 M | 1.531 M | 0.0 % | 65.3 → 65.3 |
| D1 8000 | 1.709 M | 1.706 M | −0.2 % | 58.5 → 58.6 |
| D1 9000 | 1.962 M | 1.955 M | −0.3 % | 51.0 → 51.1 |
| D1 9500 | 2.078 M | 2.077 M | 0.0 % | 48.1 → 48.1 |
| d1_8000 | 1.766 M | 1.764 M | −0.1 % | 56.6 → 56.7 |

Quake II 400 is the first heavy Quake II frame over 60 fps on the device. Descent is unchanged:
it draws back to front.

Log: `$PND_WORK/out/device/20261029-124631/`.

## 2026-10-29 — The texture cache looks up in order (PASSED on the device with seed 3)

Change I of `doc/BUDGET.md` (`TIMING.md` §3.6, "In order"). `tex_cache` is rebuilt with the
same interface: lookups in order with nothing dropped or issued again, a way taken at once for
a missing line, two slots per way in the banks, and a queue of 256 pairs whose head reads once
its lines are in. Probe `dut_tex_cache`: 140.8 MHz, 2,930 ALMs, 117 M10K (before: 121.2 MHz,
4,152 ALMs, 105 M10K). The cache testbench adds two runs: four lines of one set per pair, and a
random fill latency with output stalls. All six pass, and so do 70 random runs. All unit
testbenches pass, and the golden scenes and `frame_sequence` are bit-exact in the renderer,
doorbell and ring testbenches. The 19 game frames are bit-exact with `+frames=3`, and no
`TEXCACHE` check fires.

Sweep: 16 seeds on build host A, 67 minutes.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 36,599 (87 %) | −0.030 | +0.044 | −1.102 |
| 2 | 36,530 | +0.423 | +0.054 | +0.054 |
| **3** | **36,527 (87 %)** | **+0.665** | **+0.573** | **+0.209** |
| 4 | 36,388 | +0.286 | +0.100 | +0.100 |
| 5 | 36,516 | +0.377 | +0.425 | +0.200 |
| 6 | 36,487 | +0.757 | −0.548 | −0.548 |
| 7 | 36,551 | +0.579 | +0.255 | +0.232 |
| 8 | 36,462 | +0.064 | +0.127 | +0.064 |
| 9 | 36,490 | +0.154 | +0.429 | +0.017 |
| 10 | 36,476 | +0.364 | +0.292 | +0.248 |
| 11 | 36,509 | −0.171 | −0.346 | −0.346 |
| 12 | 36,557 | +0.776 | +0.096 | +0.096 |
| 13 | 36,566 | +0.121 | +0.084 | +0.084 |
| 14 | 36,588 | +0.491 | +0.108 | +0.108 |
| 15 | 36,585 | +0.457 | +0.077 | +0.077 |
| 16 | 36,570 | +0.083 | +0.134 | +0.083 |

On average 36,525 ALMs, 1,388 fewer than after F (87 % of the chip). Thirteen seeds pass every clock. None of
the three failures is in the cache:
- Seed 1, core clock: the scanout's `fs.F_DIV` -> `hx` (−0.030). Hold: the framework's video
  output (OSD -> `hdmi_dv_data`, `dv_vs`, −1.102 on the second emu clock) and f2sdram ->
  `dq_data` (−0.415).
- Seed 6, HDMI clock: ascal (`o_vacpt` -> `o_adrs_pre`).
- Seed 11: the renderer's `inv_run` into a lane's `wr_zs` (−0.171), and ascal (−0.346).

Seed 3 is the build: core +0.665 ns, HDMI +0.573 ns, worst +0.209 ns (a hold on the core
clock). HDMI check: TMDS PLL locked, 59.49 Hz (the TV in standby). On the device all eight
golden scenes, `frame_sequence` and the 19 game frames are bit-exact. Periods of the heavy
frames are within −1.1 to +0.3 % of the simulation's `+frames=3`. The light Quake II frames
are 12.6 and 13.4 % shorter on the device, as with F. Against F (seed 4) on the device:

| Frame | F | I | | fps |
|---|---:|---:|---:|---:|
| Q2 100 | 2.241 M | 1.988 M | −11.3 % | 44.6 → 50.3 |
| Q2 150 | 2.471 M | 2.201 M | −10.9 % | 40.5 → 45.4 |
| Q2 250 | 2.391 M | 2.135 M | −10.7 % | 41.8 → 46.8 |
| Q2 400 | 2.250 M | 2.019 M | −10.3 % | 44.4 → 49.5 |
| Q2 500 | 2.775 M | 2.510 M | −9.6 % | 36.0 → 39.8 |
| Q2 620 | 2.941 M | 2.684 M | −8.7 % | 34.0 → 37.3 |
| Q2 664 | 2.636 M | 2.308 M | −12.5 % | 37.9 → 43.3 |
| Q2 750 | 2.719 M | 2.512 M | −7.6 % | 36.8 → 39.8 |
| Q2 1500 | 0.642 M | 0.614 M | −4.4 % | 155.9 → 163.0 |
| Q2 2500 | 0.530 M | 0.539 M | +1.7 % | 188.6 → 185.6 |
| D1 2500 | 2.425 M | 2.158 M | −11.0 % | 41.2 → 46.3 |
| D1 3500 | 1.698 M | 1.530 M | −9.9 % | 58.9 → 65.3 |
| D1 4705 | 2.173 M | 1.966 M | −9.6 % | 46.0 → 50.9 |
| D1 6000 | 1.750 M | 1.659 M | −5.2 % | 57.1 → 60.3 |
| D1 7000 | 1.657 M | 1.531 M | −7.6 % | 60.4 → 65.3 |
| D1 8000 | 1.804 M | 1.709 M | −5.2 % | 55.4 → 58.5 |
| D1 9000 | 2.192 M | 1.962 M | −10.5 % | 45.6 → 51.0 |
| D1 9500 | 2.277 M | 2.078 M | −8.8 % | 43.9 → 48.1 |
| d1_8000 | 2.008 M | 1.766 M | −12.1 % | 49.8 → 56.6 |

Log: `$PND_WORK/out/device/20261029-103753/`.

## 2026-10-28 — The resolve yields the lanes to pixels where it costs (PASSED on the device with seed 4)

Change F of `doc/BUDGET.md` (`TIMING.md` §3.8). The resolve's read is now a registered
decision (`rs_take`). It reads when neither lane has a pixel, and otherwise unless a lane
FIFO holds 32 pixels or the sequencer waits for a state slot's last pixels. It always reads
when something waits for it. Lanes export their registered head flag (`front_v`). Probes:
`tile_pixel_lane` 143.3 MHz, `tile_renderer` 115.1 MHz. All unit testbenches pass, the lane's
after `front_v` was added to its `.*` connection. The golden scenes and `frame_sequence` are
bit-exact in the renderer, doorbell and ring testbenches. The 19 game frames are bit-exact,
alone and twice in one session. Frame period: Descent −1.2 to −5.5 %, Quake II 0.0 to
−0.3 %.

Sweep split 10 seeds on build host A, 6 on build host C: 42 minutes.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 37,843 (90 %) | +0.456 | +0.365 | +0.173 |
| 2 | 37,851 | +0.331 | +0.114 | +0.114 |
| 3 | 37,985 | +0.401 | −0.111 | −0.111 |
| **4** | **37,897 (90 %)** | **+0.566** | **+0.675** | **+0.202** |
| 5 | 37,873 | +0.290 | +0.148 | +0.148 |
| 6 | 37,922 | −0.153 | −0.011 | −0.153 |
| 7 | 37,934 | +0.371 | +0.319 | +0.221 |
| 8 | 37,864 | −0.057 | +0.225 | −0.057 |
| 9 | 37,929 | +0.080 | −0.396 | −0.396 |
| 10 | 37,884 | −0.277 | +0.094 | −0.277 |
| 11 | 37,989 | −0.114 | −0.042 | −0.114 |
| 12 | 37,906 | +0.287 | +0.335 | +0.233 |
| 13 | 37,939 | +0.264 | +0.473 | +0.113 |
| 14 | 37,943 | −0.199 | +0.094 | −0.199 |
| 15 | 37,996 (91 %) | −0.425 | −0.241 | −0.717 |
| 16 | 37,846 | +0.197 | +0.231 | +0.197 |

On average 37,913 ALMs (+48). Every seed fits. Eight seeds pass every clock. The core clock
fails in six seeds, none of them in the resolve's decision:
- a lane's depth compare (seed 6);
- the plane registers (`r_c1` -> `r_pc1`, seeds 8 and 10);
- `record_prep` into the stepper (seed 10, −0.277);
- the read-data copies `dq_data` -> `dq_cp`/`dq_rld` (seed 11);
- the start value `g_zs` into a lane (seed 14);
- the clear's `r_cmask` into the load row counter (seed 15, −0.425).

Seed 4 is the build: core +0.566 ns, HDMI +0.675 ns, worst +0.202 ns. HDMI check: TMDS PLL
locked, 59.50 Hz (the TV in standby). On the device all eight golden scenes and
`frame_sequence` are bit-exact. Clocks per scene are within −1.1 to +0.7 % of seed 9 (E): the
small scenes rarely put the lanes behind. Log:
`$PND_WORK/out/device/20261028-224311/`.

## 2026-10-28 — Records read ahead, snapshots read at the header (PASSED on the device with seed 9)

Change E of `doc/BUDGET.md`. A record reader (`rtl/core/rec_fetch.sv`, arbiter master 7)
walks the tile table and lists and reads each record in one burst into a 256-word FIFO.
The list entry now carries the record's length (`CORE.md` §2: binner, `hwimage.py`). A
record with a new state reads its snapshot as soon as its header is in. Probes: `rec_fetch`
849 ALMs, 2 M10K, 150.6 MHz (108.9 before the chunk entry was registered ahead of the room
check); `tile_renderer` 111.3 MHz. All unit testbenches pass. The golden scenes and
`frame_sequence` are bit-exact in the renderer, doorbell and ring testbenches, and the 19
game frames are bit-exact, alone and twice in one session. Frame period: Quake II −5.1 to
−9.6 %, Descent −2.2 to −16.3 % (BUDGET.md, E).

First sweep split over two servers: seeds 1 to 8 on build host A and 9 to 16 on build host C, 47
minutes in all (16 at once on build host A: about an hour; a fit costs 2 to 2.5 CPU-hours whatever
the concurrency).

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 37,851 (90 %) | +0.054 | +0.268 | +0.054 |
| 2 | 37,813 | +0.455 | +0.384 | +0.144 |
| 3 | 37,840 | +0.056 | −0.094 | −0.907 |
| 4 | 37,803 | −0.089 | +0.515 | −0.089 |
| 5 | 37,912 | −0.570 | −0.260 | −0.570 |
| 6 | 37,827 | −0.422 | +0.261 | −0.422 |
| 7 | 37,840 | +0.281 | +0.320 | +0.232 |
| 8 | 37,887 | −0.267 | +0.502 | −0.267 |
| **9** | **37,907 (90 %)** | **+0.619** | **+0.488** | **+0.089** |
| 10 | 37,876 | +0.295 | −0.001 | −0.001 |
| 11 | does not fit | | | |
| 12 | 37,882 | +0.292 | +0.339 | +0.232 |
| 13 | 37,894 | −0.113 | +0.257 | −0.157 |
| 14 | 37,919 | +0.033 | +0.127 | +0.033 |
| 15 | 37,871 | +0.427 | +0.096 | +0.096 |
| 16 | 37,845 | +0.016 | +0.368 | +0.016 |

On average 37,864 ALMs (37,559 before, +305). Eight of the 15 seeds that fit pass every
clock (seven after D). Seed 11 does not fit (`Can't fit design in device`), the first fit
failure at 90 % of the ALMs. The core clock fails in five seeds, none of them in the record
reader:
- the record words' plane registers (`r_c1` -> `r_pc1`, `rw_p` -> `r_c0`/`r_pc2`; seeds 4
  and 5, −0.089 and −0.570), a fan-out that has failed before and whose words now come
  from the reader's FIFO;
- `regs` into a lane's slot RAM (seed 5);
- the write-out address (seed 6, −0.422);
- the stepper into a divider's delay RAM (seed 8, −0.267);
- reset into the binner (seed 13, −0.113).

Seed 9 is the build: core +0.619 ns, HDMI +0.488 ns, worst +0.089 ns (hold, core clock).
HDMI check: TMDS PLL locked, 59.51 Hz (the TV in standby). On the device all eight golden
scenes and `frame_sequence` are bit-exact. Clocks per scene against seed 10 (D):
`mesh_seams` −31.7 %, `floor_fog` −19.3 %, `clear_sequence` −6.1 %, the others −1.8 to
+0.8 %. Log: `$PND_WORK/out/device/20261028-211618/`.

## 2026-10-28 — Frames in flight, 32 read tags in the arbiter (PASSED on the device with seed 10)

Change D of `doc/BUDGET.md` (SPEC §4.3, D19). The command processor starts a
frame's renderer and goes on with the next frame's packets, binning them into the
other half of the heap. The next `FRAME_END` waits for the frame before it.
Fences behind a rendering frame wait in a queue of four. Binning beside the
renderer overran the DDR arbiter's 16 read tags: the vertex fetch keeps up to 14
reads out, and beats went to the wrong master (doubled Quake II frames hung). The
arbiter now holds 32 tags, and every master waits while 30 are taken.

Probes: `cmd_proc` 1,310 ALMs at 124.4 MHz, worst path the clear rectangle's
clamp (`r_smax` -> `clr_x1`); `ddr_arb` 308 ALMs at 164.6 MHz (167.6 before).
All unit testbenches pass. The eight golden scenes are bit-exact in the
renderer, doorbell and ring testbenches. The new scene `frame_sequence` (three
frames in one session, two framebuffers, the third frame loading the first
one's picture, a fence check) is bit-exact in the ring testbench and on the
device. The 19 game frames are bit-exact alone and twice in one session. The
period with frames in flight is 11.9 to 21.2 % shorter for heavy Quake II
frames and 2.5 to 4.5 % for Descent (BUDGET.md, D).

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 37,547 (90 %) | +0.177 | −0.118 | −0.118 |
| 2 | 37,490 | +0.436 | +0.293 | +0.161 |
| 3 | 37,529 | +0.084 | +0.075 | +0.075 |
| 4 | 37,651 | +0.731 | +0.268 | +0.200 |
| 5 | 37,536 | +0.242 | −0.279 | −0.279 |
| 6 | 37,524 | +0.069 | −0.133 | −0.133 |
| 7 | 37,568 | +0.562 | −0.470 | −0.470 |
| 8 | 37,500 | +0.529 | +0.250 | +0.243 |
| 9 | 37,531 | +0.121 | −0.114 | −0.114 |
| **10** | **37,485 (89 %)** | **+0.444** | **+0.348** | **+0.246** |
| 11 | 37,543 | +0.376 | +0.302 | +0.161 |
| 12 | 37,580 | +0.379 | −0.364 | −0.651 |
| 13 | 37,728 | −0.191 | +0.121 | −0.191 |
| 14 | 37,589 | +0.013 | −0.463 | −0.463 |
| 15 | 37,602 | +0.032 | +0.373 | +0.032 |
| 16 | 37,547 | +0.476 | −0.190 | −0.190 |

On average 37,559 ALMs (37,400 before, +159). Seven seeds pass every clock
(eleven in the closure sweep). The core clock passes in 15 of 16 seeds; the
failures are elsewhere. On the HDMI clock the scaler's polyphase filter and
counters fail (seeds 1, 5, 7, 12, 14, −0.118 to −0.470). Seed 12 also fails
holds on the video clock (−0.651), the core clock and the HPS clock. Seed 13
fails the read-data copy `dq_rsn` into the renderer's `tdesc`/`regs` (−0.191).

Seed 10 is the build: worst +0.246 ns, core +0.444 ns, HDMI +0.348 ns. HDMI
check: TMDS PLL locked, VIC 1, 59.52 Hz (the TV in standby). On the device all
eight golden scenes and `frame_sequence` (both framebuffers, 49,152 words, and
the last frame's bins) are bit-exact. Log:
`$PND_WORK/out/device/20261028-194405/`.

## 2026-10-28 — Closure after H: no shift register merging across blocks, shorter cache paths (PASSED on the device with seed 13)

The project no longer lets Quartus merge shift registers across
hierarchies (`ALLOW_SHIFT_REGISTER_MERGING_ACROSS_HIERARCHIES OFF`): with
Auto it had packed the 4-deep chains of the setup unit, the lanes, the
texture environment, `record_prep` and the cache into the same few M10Ks,
which then had to reach all of those blocks (H's sweep, seeds 3 and 6).
In the cache (`TIMING.md` §3.6, "Closure"): `M_CHK` no longer compares the
missing line with the fill table and a completion history (a missing line
is never in either), `M_ALLOC` takes the set's round-robin pointer read at
`M_CHK`, a completing fill writes its tag through the per-way write
registers, and the next miss entry is found both with and without the
one L4 chooses.

The cache's testbench is cycle-identical in all nine modes at 16 entries
and passes at 8 and 4. Every unit testbench passes, and the eight golden scenes are
bit-exact in the renderer, doorbell and ring testbenches. All 19 game frames are bit-exact,
with the same clocks per frame as H. Probe at 16 entries:
4,152 ALMs at 121.2 MHz (4,439 at 105.7 with H), the worst path `m_line`
-> `m_prot`.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 37,429 (89 %) | +0.304 | +0.161 | +0.152 |
| 2 | 37,406 | +0.603 | +0.377 | +0.038 |
| 3 | 37,465 | −0.403 | +0.458 | −0.536 |
| 4 | 37,344 | +0.586 | +0.235 | +0.235 |
| 5 | 37,466 | +0.147 | +0.301 | +0.119 |
| 6 | 37,347 | +0.735 | −0.141 | −0.141 |
| 7 | 37,425 | +0.352 | +0.075 | +0.075 |
| 8 | 37,327 | +0.214 | +0.341 | +0.191 |
| 9 | 37,389 | +0.402 | +0.252 | +0.200 |
| 10 | 37,379 | +0.159 | +0.217 | +0.159 |
| 11 | 37,403 | +0.786 | −0.143 | −0.143 |
| 12 | 37,412 | +0.272 | +0.326 | +0.162 |
| **13** | **37,373 (89 %)** | **+0.514** | **+0.581** | **+0.139** |
| 14 | 37,344 | +0.582 | +0.338 | +0.250 |
| 15 | 37,472 | −0.426 | +0.473 | −0.426 |
| 16 | 37,415 | +0.304 | −0.023 | −0.023 |

On average 37,400 ALMs (37,601 with H, −201); RAM blocks 446 of 553 (438
with H), since the shift registers no longer share M10Ks. Eleven seeds
pass every clock (four with H, nine before H). The only registers still
packed into another hierarchy's RAM belong to direct neighbours: the
bilinear filters' into `tex_unit`'s `tp_pay`, the setup register file
ports' into `setup_fp`, and the delays behind the texture unit's output
(`out_meta`, the lanes' `mf`) into `u_of` and `out_cov` (seed 3's map
report). No failing path is in the cache: `quad_planes`' `d0B` ->
`zsC` and a hold on the video clock (seed 3, −0.403 / −0.536),
`dq_rsn` -> `regs` (seed 15, −0.426), and the scaler's polyphase filter
on the HDMI clock (seeds 6, 11, 16, −0.023 to −0.143).

Seed 13 is the build: worst +0.139 ns (hold, core clock), core
+0.514 ns, HDMI +0.581 ns. HDMI check: TMDS PLL locked, VIC 1,
59.52 Hz (the TV in standby). On the device all eight golden scenes are bit-exact over
the command ring, in the framebuffer and in the bins. Clocks per scene are −1.6 to +0.3 % against seed 8:
the simulation is cycle-identical, so the difference is the DDR's. Log:
`$PND_WORK/out/device/20261028-161657/`.

## 2026-10-28 — Lines being filled in the tags, sixteen miss entries (PASSED on the device with seed 8)

Change H of `doc/BUDGET.md` (`TIMING.md` §3.6): an allocation writes the
new line into the tags marked pending with its fill slot, a pair whose
taps all hit, some on pending lines, takes a miss entry at once instead of
the miss steps, and an entry waits for a mask of fill slots with its read
addresses in an MLAB, so there are sixteen instead of four. The fill
table's "outstanding" vector no longer wraps wrongly past slot 7.

Every unit testbench (the cache's `make check` and five random seeds at 4,
8 and 16 entries), the eight golden scenes in the renderer, doorbell and
ring testbenches, and the 19 game frames bit-exact. Clocks per frame:
Quake II −9.2 to −13.5 %, Descent −3.8 to −16.0 %. Probes: 4 entries
3,262 ALMs at 107.9 MHz, 8 entries 4,086 at 109.9, 16 entries 4,439 at
105.7 (the four entries before: 3,365).

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 37,628 (90 %) | −0.149 | +0.009 | −0.149 |
| 2 | 37,649 | −0.069 | +0.149 | −0.069 |
| 3 | 37,655 | −0.276 | −0.109 | −0.276 |
| 4 | 37,556 | +0.076 | +0.194 | +0.076 |
| 5 | 37,708 | +0.076 | −0.258 | −0.258 |
| 6 | 37,584 | −0.173 | −0.162 | −0.173 |
| 7 | 37,513 | +0.138 | −0.035 | −0.035 |
| **8** | **37,541 (90 %)** | **+0.386** | **+0.494** | **+0.134** |
| 9 | 37,632 | −0.550 | −0.288 | −0.550 |
| 10 | 37,588 | −0.242 | +0.017 | −0.242 |
| 11 | 37,672 | −0.396 | +0.155 | −0.396 |
| 12 | 37,586 | −0.962 | +0.178 | −0.962 |
| 13 | 37,619 | −0.557 | −0.538 | −0.557 |
| 14 | 37,565 | −0.207 | +0.042 | −0.207 |
| 15 | 37,483 (89 %) | +0.090 | +0.330 | +0.090 |
| 16 | 37,633 | +0.051 | +0.515 | +0.051 |

37,601 ALMs on average (36,065 before, +1,536). Four seeds pass every
clock (nine before). The cache's own paths fail in four seeds: the miss
steps (seed 3, `m_line` -> `m_fi`/`tw_wd`, −0.276; seed 11, `m_line`/
`ft_line` -> `m_way`/`ft_line`), the tag write's two sources (seed 11,
`c_v` -> the tag RAM's data, −0.396), the miss-entry MLAB's read address
(seed 2, `pt_use[4]`, −0.026, behind a lane's buffer select at −0.069) and
the fill table head into the fill buffer (seed 9, −0.305, behind the
walker's `chunk` -> `rx_left` at −0.550). In seeds 3 and 6 the MLAB's
read register is also reached from the RAM block into which Quartus packs
every 4-deep shift register of the design across hierarchies (the setup
unit's float pipelines, the lanes' enables, the texture environment's
bases, `record_prep`'s `c0`, the cache's `l_ep`: one 225-bit-wide M10K
that must reach all of them), −0.252 and −0.119. The others are in
untouched blocks: the write-out address into the DDR arbiter (seed 1),
the framework's `LFB_BASE` (seed 10), `regs` into a lane's slot RAM and
the read data copies (seed 12, −0.962), a lane, the stepper and the
scanout (seed 13), `regs` into `g_zs` (seed 14).

Seed 8 is the build: worst +0.134 ns, HDMI +0.494 ns.
HDMI check 59.51 Hz. Device: all eight golden scenes bit-exact over the
command ring, framebuffer and bins; clocks per scene against seed 11:
the textured scenes −4.1 to −14.6 % (`textured_cube` 55,009 -> 47,531,
`blend_alpha_multitex` 107,191 -> 91,568, `floor_fog` 75,470 -> 72,393),
the others −0.1 to −0.3 %. Log:
`$PND_WORK/out/device/20261028-093302/`.

## 2026-10-28 — Snapshot read before the slot wait, level bases one a clock (PASSED on the device with seed 11; HDMI checked by the transmitter)

Change C of `doc/BUDGET.md`, reduced to what the measurement left of it
(BUDGET.md "The texture cache"): a record with a new state reads its
snapshot into `regs` and `tdesc` at once (`S_SNAP_RD`, `S_SNAP`) and only
then waits for the other slot (`S_SNAP_SLOT`); once the slot is free the
level bases take one clock per level (the size of the next level beside
the running sum) up to the last level either stage's descriptor allows,
instead of two clocks for each of 12. Nothing in flight reads `regs` or
`tdesc`, and `tex_lod` clamps every level to `max_level`, so the bases
above it were never read.

Every unit testbench, the eight golden scenes in the renderer, doorbell
and ring testbenches, and the 19 game frames bit-exact. Clocks per frame:
Descent −2.5 to −5.0 %, Quake II −1.5 to −1.9 %.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 36,157 (86 %) | +0.154 | +0.065 | +0.065 |
| 2 | 35,960 | +0.644 | −0.109 | −0.109 |
| 3 | 35,974 | −0.113 | +0.256 | −0.113 |
| 4 | 35,997 | −0.285 | +0.034 | −0.285 |
| 5 | 36,061 | +0.334 | +0.365 | +0.153 |
| 6 | 36,041 | +0.636 | +0.421 | +0.190 |
| 7 | 36,023 | −0.325 | +0.058 | −0.325 |
| 8 | 36,119 | +0.542 | −0.201 | −0.201 |
| 9 | 36,135 | −1.178 | +0.359 | −1.178 |
| 10 | 36,079 | +0.461 | +0.230 | +0.230 |
| **11** | **36,033 (86 %)** | **+0.450** | **+0.451** | **+0.181** |
| 12 | 36,135 | +0.192 | +0.092 | +0.092 |
| 13 | 36,164 | −0.137 | −0.147 | −0.147 |
| 14 | 36,017 | +0.078 | +0.198 | +0.078 |
| 15 | 36,103 | +0.150 | +0.365 | +0.011 |
| 16 | 36,044 | +0.289 | +0.083 | +0.083 |

36,065 ALMs on average (35,950 before). Nine seeds pass every clock (six
before), two of them with an HDMI margin above 0.41 ns (6 and 11). None of
the failing paths is in the sequencer: the read data copies (seeds 3 and
4: `dq_data` -> `dq_tex`, `dq_rsn` -> `regs[24]`), a tile lane's buffer
select (seed 7, `rd_buf` -> `cdf2a`), the stepper's plane pipeline and
the plane slopes (seed 9, −1.178 ns, `r_c1` -> `r_pc1`), the resolve FIFO
(seed 13); seeds 2 and 8 fail the HDMI clock only.

**HDMI check without the TV.** `tools/core/hdmi_check.py` (run by
`device_session.sh` after every load) reads the ADV7513 over I2C (bus 1,
0x39) and measures the refresh rate it sends from its vsync flag against
the HPS clock: 59.51 to 59.54 Hz on every build (640 × 480 at 25.0 MHz is
59.52 Hz). To see a failure, the build with the lowest HDMI margin
(seed 8, −0.201 ns) went on the device: the C1 showed the picture. All
16 seeds of the sweep then loaded one after the other: every one sent
59.5 Hz with the TMDS PLL locked. The `pll_hdmi` margin does not predict
the predecessor's failure here, so the check replaces the look at the C1
and the 0.41 ns pre-filter (`TIMING.md` §5); it has not met a failing
build yet.

Seed 11 is the build: worst +0.181 ns, HDMI +0.451 ns, HDMI check 59.51 Hz.
Device: all eight golden scenes bit-exact over the command ring,
framebuffer and bins; clocks per scene −0.3 to −4.8 % against seed 6
(`clear_sequence` 61,592 -> 58,624, `blend_alpha_multitex` 110,595 ->
107,191). Log: `$PND_WORK/out/device/20261028-012123/`.

## 2026-10-27 — Rows outside the triangle end with their first quad (PASSED on the device with seed 6)

Change B of `doc/BUDGET.md`. Per edge the walker steps the edge's largest
value over the box's row; a row that lies outside one edge ends with its
first quad, and the whole record when that edge does not rise downwards
(`TIMING.md` §3.4). Rows still begin at the box's first column, so the
stepper is unchanged.

Walker testbench 3 seeds × 3,000 records, every unit testbench, the eight
golden scenes in the renderer, doorbell and ring testbenches, and the 19
game frames bit-exact. Clocks per frame: Descent −4.5 to −14.9 %, Quake II
−1.9 to −5.2 %.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 35,969 (86 %) | −0.812 | −0.344 | −0.812 |
| 2 | 35,908 | −0.408 | −0.227 | −0.408 |
| 3 | 36,013 | −0.090 | +0.276 | −0.536 |
| 4 | 35,932 | −0.001 | +0.100 | −0.001 |
| 5 | 36,040 | +0.551 | +0.325 | +0.253 |
| **6** | **35,963 (86 %)** | **+0.540** | **+0.421** | **+0.165** |
| 7 | 35,854 | +0.362 | +0.148 | +0.120 |
| 8 | 35,945 | −0.694 | −0.072 | −0.694 |
| 9 | 35,945 | +0.377 | +0.197 | +0.129 |
| 10 | 35,893 | −0.348 | +0.043 | −0.348 |
| 11 | 35,950 | +0.302 | +0.331 | +0.135 |
| 12 | 35,937 | +0.736 | +0.350 | +0.113 |
| 13 | 35,959 | +0.044 | −0.164 | −0.164 |
| 14 | 36,038 | −0.979 | +0.172 | −1.027 |
| 15 | 35,982 | +0.370 | −0.035 | −0.035 |
| 16 | 35,876 | −0.029 | −0.027 | −0.029 |

The area grows by 207 ALMs (35,950 on average, 35,743 before): the row
values per edge and the products of the column count and the x slopes.
Six seeds pass every clock (ten before), one of them with an HDMI margin
above 0.41 ns (seed 6); the core clock passes on eight seeds (ten
before), its median slack +0.02 ns (+0.10 before). None of the worst
paths is in the walker; the failures are in blocks this change does not
touch:

- seeds 1 and 14: the texture cache (`bl_wd` into the line RAM, the tag
  RAMs' address and data, −0.86 ns), the record words into the plane
  slopes (`rw_p` -> `r_pc2`, −0.81 ns), the read data copies; on seed
  14 the worst is a renderer register into a tile lane's slot RAM
  (`regs[11]` -> `slots[0].d_en`, −0.979 ns);
- seed 8: the OSD's info registers from `gp_outr`, −0.694 ns;
- seed 2: the read data copies (`dq_data` -> `dq_rsn`), −0.408 ns;
- seed 10: the stepper's context switch (`fresh` -> `org`, `row`),
  −0.348 ns;
- seeds 3 and 16: the record words into the slopes (`rw` -> `r_dedy`,
  `rw_p` -> `r_pc2`), −0.09 and −0.03 ns;
- seeds 4, 13, 15: within 0.17 ns, the HDMI clock or the record words.

Seeds 3 and 14 also fail hold, on the divided clocks of the HDMI PLL
and the core PLL (−0.536 and −1.027 ns); not looked into, as neither
seed is a candidate.

The change as first planned was built and swept as well: rows that begin
below the start of the row above and move left or right to their own
start, the walker handing the stepper each quad's move (right, left, down)
and a flag on the row's start, the stepper's plane adders subtracting for
a left move. On top of the row test it saved 0.1 to 0.5 % of a frame
(alone 0.3 to 1.3 %) for 268 ALMs more (36,218 on average). Its sweep
passed every clock on eleven seeds (seed 13: worst +0.252 ns, HDMI
+0.535 ns, all eight scenes bit-exact on the device), and it brought the
only new path near the limit: the column compare that decides whether a
row's start moves further left, into the row registers (`cur_qx` ->
`row`, −0.541 ns on its seed 11). Dropped for the area; the difference in
passing seeds lies in blocks neither version touches.

Seed 6 is the build: worst +0.165 ns, HDMI +0.421 ns; the LG C1 shows
the picture. Device: all eight golden scenes bit-exact over the command
ring, framebuffer and bins; clocks per scene −1.7 to +0.5 % (`gradients`
52,262 -> 51,385, `mesh_seams` 87,544 -> 88,008). Log:
`$PND_WORK/out/device/20261027-224620/`.

## 2026-10-27 — A whole-tile clear merged into the start value (PASSED on the device with seed 2)

Change A of `doc/BUDGET.md`: while a tile holds nothing but its start value
(no framebuffer load, no triangle, no sweep yet), a clear that covers the
whole tile merges into the buffer's start value in two clocks instead of
sweeping the tile. Two states before the sweep (`S_CLEAR_DEC` compares the
scissor rectangle with the tile, `S_CLEAR_FOLD` merges or goes on to the
sweep) and two flags; the sweep itself is unchanged.

Unit testbenches, the eight golden scenes (new: `clear_sequence`, 104
clears merged, 31 swept) in the renderer, doorbell and ring testbenches,
and the 19 game frames bit-exact. Descent: all 768 clears of a frame merge,
−17 to −24 % clocks per frame; the Quake II frames are unchanged to the
clock.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 35,751 (85 %) | +0.063 | +0.258 | +0.063 |
| **2** | **35,775 (85 %)** | **+0.435** | **+0.556** | **+0.165** |
| 3 | 35,757 | +0.300 | +0.168 | +0.168 |
| 4 | 35,694 | +0.136 | +0.381 | +0.136 |
| 5 | 35,726 | +0.414 | +0.050 | +0.050 |
| 6 | 35,761 | −0.010 | −0.068 | −0.068 |
| 7 | 35,623 | +0.278 | +0.019 | +0.019 |
| 8 | 35,864 (86 %) | −0.016 | −0.065 | −0.065 |
| 9 | 35,786 | +0.046 | +0.079 | +0.046 |
| 10 | 35,732 | +0.550 | +0.177 | +0.173 |
| 11 | 35,782 | −0.042 | +0.159 | −0.042 |
| 12 | 35,690 | +0.284 | +0.501 | +0.202 |
| 13 | 35,733 | −0.242 | +0.391 | −0.242 |
| 14 | 35,719 | −0.367 | +0.101 | −0.367 |
| 15 | 35,724 | −0.257 | +0.427 | −0.257 |
| 16 | 35,774 | +0.472 | +0.176 | +0.176 |

The area is unchanged (35,743 ALMs on average). Ten seeds pass every clock
(ten before), two of them with an HDMI margin above 0.41 ns (seeds 2 and
12; three before); the core clock passes on ten seeds (twelve before), its
median slack +0.10 ns (+0.19 before). The failures:

- seeds 6 and 8: inside a tile lane (`dir_mode` -> `qw.color`, `wr_addr`
  -> `head.slot`), −0.01 ns;
- seeds 14 and 15: the read data copies, placement as seed 5 before:
  `dq_data` into the copies −0.367 ns, `dq_rsn` into the snapshot
  register `regs[24]` −0.257 ns (9.8 ns for a register copy);
- seeds 11 and 13: one RAM that Quartus built from shift registers,
  named after the binary32 adder's exponent pipeline (`f32_add`
  `s1_exp_big`) but also feeding the texture unit's tap address: the
  setup register file into it (seed 13, −0.242 ns), it into
  `tex_tap.blk5` (seed 11, −0.042 ns; +0.43 on seed 15). The RAM sits
  between the setup unit and the texture unit and stretches both. Not
  caused by this change; keeping the two apart (no shift-register
  recognition for one of them) is a candidate for the next closure step.

Seed 2 is the build: worst +0.165 ns, HDMI +0.556 ns; the LG C1 shows the
picture. Device: all eight golden scenes bit-exact over the command ring,
framebuffer and bins (`clear_sequence` 61,995 clocks). Log:
`$PND_WORK/out/device/20261027-175719/`.

## 2026-10-27 — The renderer's read data copied per register group, plane words with their own copy (PASSED on the device with seed 3)

After a032043 the most frequent failure was the renderer's one copy of the
read data (`dq_ren`) into registers spread over the whole renderer, and
the received record word (`rw`) into the plane slopes beside the stepper.
Now:

- `core_top.sv` gives the renderer four copies, one per group of
  registers it is loaded into: record words (`ddr_dout`), sequencer
  (`sq_dout`: descriptor, tile table entry, record pointers), state
  snapshot (`sn_dout`), tile load (`ld_dout`). All four come from
  `dq_data` in the same stage as before, so nothing is a clock later.
- The plane words get their own copy of the record word (`rw_p`, 48
  bits), and the write enables of `r_c0`, `r_c1` and the 11 slope pairs
  are decoded in R0 into one register each; the slopes no longer depend
  on the sequencer's state register.

Unit testbenches, the seven golden scenes in the renderer, doorbell and
ring testbenches, and the whole-core frames Quake II 150 and 620 and
Descent 2500 bit-exact (framebuffer and bins) with the same clock counts
as a032043.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 35,761 (85 %) | +0.366 | +0.214 | +0.149 |
| 2 | 35,698 | +0.335 | +0.454 | +0.214 |
| **3** | **35,726 (85 %)** | **+0.446** | **+0.459** | **+0.235** |
| 4 | 35,770 | +0.281 | +0.358 | +0.240 |
| 5 | 35,704 | −1.744 | −0.106 | −1.744 |
| 6 | 35,734 | +0.062 | +0.506 | +0.062 |
| 7 | 35,703 | +0.012 | +0.291 | +0.012 |
| 8 | 35,797 | +0.235 | +0.238 | +0.166 |
| 9 | 35,787 | −0.389 | +0.057 | −1.273 |
| 10 | 35,761 | −0.166 | +0.276 | −0.166 |
| 11 | 35,748 | +0.445 | −0.099 | −0.099 |
| 12 | 35,812 | +0.243 | +0.019 | +0.019 |
| 13 | 35,680 | +0.329 | +0.283 | +0.189 |
| 14 | 35,812 | +0.138 | −0.010 | −0.010 |
| 15 | 35,761 | +0.019 | +0.155 | +0.019 |
| 16 | 35,750 | −0.052 | +0.055 | −0.052 |

About 335 ALMs more (35,415 -> 35,750 on average, still 85 %). The core
clock passes on 12 seeds (9 before), its median slack moves from +0.15 to
+0.19 ns; ten seeds pass every clock (five before), three of them with an
HDMI margin above 0.41 ns (seeds 2, 3, 6; one before). No class of path
dominates any more:

- seed 5 is a bad placement: `dq_data` into the copies −1.744 ns (the
  port register and the copies at opposite ends of the die), the
  stepper's `fresh` -> `org` −1.4 ns;
- seed 9: the state snapshot (`regs`) into the tile lanes' state RAM,
  −0.389 ns;
- seed 10: the texture cache's replacement state (`rr` -> `m_way`),
  −0.166 ns;
- seed 16: `stall` into the stepper, −0.052 ns.

Seeds 5 and 9 also fail hold by −1.2 ns on the 25 MHz video clock
(`general[1]`), inside the framework (`dv_vs` -> `hdmi_dv_vs`, OSD ->
`hdmi_dv_data`, `cfg_done` -> `pll_hdmi_adj`; 1.6 ns of clock skew): like
the HDMI clock, placement luck in the framework. The "worst" column of
`seed_sweep.sh` sorted under build host A's German locale, where `sort -g` reads
the decimal point as a stop: the sign was right, a negative value could be
the wrong one (seed 5 printed −1.223, a hold path, for −1.744). It now
sorts with `LC_ALL=C`; the table above has the true values.

Seed 3 is the build: worst +0.235 ns, HDMI +0.459 ns; the LG C1 shows the
picture. Device: all seven golden scenes bit-exact over the command ring,
framebuffer and bins. Log:
`$PND_WORK/out/device/20261027-111741/`.

## 2026-10-27 — The DDR port driven from registers, the read data copied per reader (PASSED on the device with seed 2)

The two longest classes of 302e722 both crossed the die between the
f2sdram port and the masters. Now:

- `ddr_arb.sv` puts what the grant accepts (a read command or a write
  beat) into a two-entry queue whose head drives the port; a master sees
  busy when the queue is full. The multiplexer of the masters' outputs
  ends in the queue, and the port's waitrequest only pops it.
- `core_top.sv` keeps the port's read-data register (`dq_data`) and adds
  one `dont_merge` copy per reader: renderer, texture cache (a new
  `tm_dout` port of `tile_renderer`), command processor, vertex fetch,
  scanout. The ready vector is registered with them.

Commands reach the port one clock later, read data the readers two
clocks later (one before). All unit testbenches, the scanout testbench
and the seven golden scenes in the renderer, doorbell and ring
testbenches pass. Whole-core frames, bit-exact framebuffer and bins,
clocks from the epoch to the fence:

| Frame | 302e722 | now | |
|---|---|---|---|
| Quake II 150 | 3,916,256 | 3,967,121 | +1.3 % |
| Quake II 620 | 4,776,181 | 4,835,324 | +1.2 % |
| Descent 2500 | 4,002,281 | 4,062,534 | +1.5 % |

The extra clocks are the added latency on every read and command.

The first sweep of this step never built: Quartus 17 rejects a named
assignment pattern with a variable index (`'{rd: m_rd[g], ...}`, "g is
not a constant"), and `seed_sweep.sh` printed the previous sweep's
reports for every seed. It now reads the build's exit line and says
`build failed` instead.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 35,467 (85 %) | +0.637 | +0.223 | +0.170 |
| **2** | **35,443 (85 %)** | **+0.236** | **+0.426** | **+0.102** |
| 3 | 35,559 | −0.377 | +0.372 | −0.377 |
| 4 | 35,351 | +0.217 | −0.083 | −0.083 |
| 5 | 35,478 | −0.407 | +0.330 | −0.407 |
| 6 | 35,376 | +0.136 | −0.276 | −0.276 |
| 7 | 35,388 | +0.311 | −0.057 | −0.057 |
| 8 | 35,325 | +0.278 | −0.193 | −0.193 |
| 9 | 35,464 | −0.225 | +0.202 | −0.225 |
| 10 | 35,386 | +0.188 | +0.237 | +0.112 |
| 11 | 35,467 | +0.361 | +0.298 | +0.205 |
| 12 | 35,362 | −0.610 | +0.027 | −0.610 |
| 13 | 35,446 | −1.555 | −0.454 | −1.555 |
| 14 | 35,400 | −0.256 | +0.162 | −0.256 |
| 15 | 35,385 | −0.158 | +0.186 | −0.158 |
| 16 | 35,333 | +0.161 | +0.002 | +0.002 |

About 170 ALMs more than 302e722 (35,245 -> 35,415 on average; the copies
are 320 registers, the queue 228). The core clock passes on 9 seeds (8
before), its median slack moves from −0.06 to +0.15 ns, and only seed 13
fails it by more than 0.61 ns (four seeds before). Five seeds pass every clock, as
before; the HDMI clock is placement luck and only seed 2 clears 0.41 ns.
The arbiter class is down from −1.790 to −0.407 ns (seed 5, scanout
address into the queue). What fails now:

- the renderer's copy of the read data into its many destinations
  (`dir_color`, `fence_val`, `state_base`, `fb_base`, `rw`, `regs`;
  seeds 9, 12, 14; up to −0.610 ns): one copy still serves registers
  spread across the whole renderer;
- the record-word decode (seed 3, `rw` -> `r_pc2`, `r_es`, −0.377 ns;
  `r_c1` -> `r_pc1`, seeds 3 and 13);
- the texture cache's output FIFO write (seeds 3 and 13, `wp`, `rob_qv`);
- seed 13 is a bad placement: a dozen unrelated paths at −1.0 to −1.6 ns.

Seed 2 is the build: worst +0.102 ns, HDMI +0.426 ns; the LG C1 shows the
picture. Device: all seven golden scenes bit-exact over the command ring,
framebuffer and bins. Log:
`$PND_WORK/out/device/20261027-003942/`.

## 2026-10-26 — Game frames through the whole core (19 frames bit-exact, bins record for record)

The 19 game frames of 2aa25cc ran in the renderer testbench from bins the
model had made, so the command processor, vertex fetch, setup unit and
binner had only ever seen the seven 256 × 192 scenes. `sim/core_ring/
gen_trace_ring.py` now turns a game frame into a command ring for
`tb_core_ring`: the frame's packets behind packets that restore the state
the earlier frames left (SET_FB, every register, the bound textures; a
ring session starts from reset values), the memory as it was before the
frame (vertex data, texture heap, framebuffer) moved onto the device map,
and the model's bins of the same ring. `check.py bins.pickle` compares the
bins the hardware wrote with them record by record (`+dumpheap` keeps the
dump to the control block and the bin heap).

Every frame passes both checks: framebuffer bit-exact, and the same tiles,
records, state snapshots and texture descriptors as the model (DDR model:
14-clock read latency, waitrequest 25 % of the clocks, the scanout
reading as on the device; 302e722).

| Frame | triangles | front half | renderer | ring to fence | clocks per triangle (front) | fps |
|---|---|---|---|---|---|---|
| Quake II 100 | 3,968 | 469,068 | 2,936,573 | 3,405,641 | 118 | 29 |
| Quake II 150 | 5,424 | 665,262 | 3,250,994 | 3,916,256 | 123 | 26 |
| Quake II 250 | 4,388 | 510,117 | 3,196,041 | 3,706,158 | 116 | 27 |
| Quake II 400 | 3,223 | 371,561 | 2,847,450 | 3,219,011 | 115 | 31 |
| Quake II 500 | 6,713 | 804,774 | 3,582,275 | 4,387,049 | 120 | 23 |
| Quake II 620 | 7,305 | 902,055 | 3,874,126 | 4,776,181 | 123 | 21 |
| Quake II 664 | 6,742 | 798,670 | 3,430,297 | 4,228,967 | 118 | 24 |
| Quake II 750 | 3,497 | 447,136 | 3,376,390 | 3,823,526 | 128 | 26 |
| Quake II 1500 | 1,746 | 201,543 | 814,321 | 1,015,864 | 115 | 98 |
| Quake II 2500 | 2,344 | 250,451 | 682,366 | 932,817 | 107 | 107 |
| Descent flight 2500 | 477 | 121,912 | 3,880,369 | 4,002,281 | 256 | 25 |
| Descent flight 3500 | 295 | 82,699 | 2,925,255 | 3,007,954 | 280 | 33 |
| Descent flight 4705 | 370 | 106,554 | 3,691,538 | 3,798,092 | 288 | 26 |
| Descent flight 6000 | 222 | 78,892 | 2,959,966 | 3,038,858 | 355 | 33 |
| Descent flight 7000 | 208 | 72,956 | 2,796,649 | 2,869,605 | 351 | 35 |
| Descent flight 8000 | 219 | 90,932 | 3,257,787 | 3,348,719 | 415 | 30 |
| Descent flight 9000 | 353 | 104,930 | 3,713,278 | 3,818,208 | 297 | 26 |
| Descent flight 9500 | 297 | 133,884 | 3,944,059 | 4,077,943 | 451 | 25 |
| Descent (menu) 8000 | 475 | 112,194 | 3,381,634 | 3,493,828 | 236 | 29 |

"Front half" is the ring's start to the renderer's start: ring reads,
state snapshots, vertex fetch, setup, binning and the tile table. It does
not overlap the renderer: FRAME_END bins the whole frame first, and the
next packet is read only after the frame is in memory. Setup runs at its
budget (SPEC §10: at most 120 clocks per triangle, discarded ones
included), which costs Quake II 0.2 to 0.9 M clocks per frame on top of
the renderer, frame 150 26 fps instead of the renderer's 31. Descent sends
few, large polygons (about 22 tiles each) with a state change for nearly
every one. The renderer takes 3 to 4 % more clocks than in its own
testbench: the scanout shares the DDR and the model's waitrequest is
busier.

## 2026-10-26 — Resets last in their blocks (PASSED on the device with seed 7)

The 32 seeds of the last step failed on paths from the reset synchronizer
into wide datapath registers (seed 5: −1.107 ns into the renderer's plane
slopes). Rule 10 says only FSM state and valid bits are reset, but about 30
blocks were written `if (rst) begin ... end else begin body end`: the else
form holds every register of the body during reset, so the reset sat in
the enable of about 600 datapath registers. Every such block now ends with
the reset (`body; if (rst) begin ... end`); the registers the reset branch
names are the same, the rest no longer see it. Rule 10 now says so.

Behaviour is unchanged: unit testbenches, the seven golden scenes in the
renderer, doorbell and ring testbenches, Quake II frames 150 and 620 and
Descent 2500 bit-exact with the same clock counts (3,115,288, 3,730,311,
3,756,431). A reset in mid-run (every register random, reset held 3,000
clocks, six seeds, three testbenches) passes too, here and at 2aa25cc,
once the testbenches' memory models ignore the bus during reset (they took
a random write at clock 0 and waited for its burst forever).

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 35,378 (84 %) | −0.818 | −0.491 | −0.491 |
| 2 | 35,218 | +0.246 | +0.306 | +0.225 |
| 3 | 35,210 | −0.528 | +0.086 | −0.528 |
| 4 | 35,156 | +0.332 | +0.183 | +0.183 |
| 5 | 35,262 | −1.790 | −0.023 | −1.790 |
| 6 | 35,393 | +0.270 | +0.439 | +0.134 |
| **7** | **35,182 (84 %)** | **+0.262** | **+0.437** | **+0.249** |
| 8 | 35,259 | +0.476 | −0.013 | −0.013 |
| 9 | 35,210 | +0.260 | +0.422 | +0.217 |
| 10 | 35,196 | −0.576 | +0.049 | −0.576 |
| 11 | 35,303 | −0.725 | −0.022 | −0.022 |
| 12 | 35,235 | −0.244 | +0.092 | −0.244 |
| 13 | 35,202 | −0.340 | −0.498 | −0.340 |
| 14 | 35,290 | −0.652 | +0.400 | −0.652 |
| 15 | 35,149 | +0.414 | −0.421 | −0.421 |
| 16 | 35,270 | +0.115 | −0.089 | −0.089 |

About 950 ALMs fewer than 2aa25cc (36,170 -> 35,230 on average, 86 % ->
84 %). Five seeds pass every clock (eight of the same 16 seeds before),
three of them with an HDMI margin above 0.41 ns (none of 32 before). The
core clock is no better: the reset paths are gone from the worst lists,
and what fails now is wire length the reset paths had hidden:

- the DDR read data, one register (`dq_data`) for every reader on the
  die: into the state registers and texture descriptors of the renderer,
  the texture cache's fill buffer and the scanout's line buffer (seeds 3,
  10, 11, 14; up to −0.725 ns);
- a master's address straight through the arbiter's output multiplexer
  into the HPS port (seed 5, scanout −1.790 ns, write-out −1.540 ns;
  seed 1, write-out −0.818 ns);
- the received record word into its many decode registers (seed 5,
  `rw` -> `r_pc2`, `item_c1`, `ddr_burstcnt`, −1.2 ns; seed 14);
- the texture cache's tag path (seed 5, −0.892 ns).

Seed 7 is the build: worst +0.249 ns, HDMI +0.437 ns; the LG C1 shows the
picture. Device: all seven golden scenes bit-exact over the command ring.
Log: `$PND_WORK/out/device/20261026-223307/`.

## 2026-10-26 — Rows end at the triangle's right side, record reads overlap; 19 game frames bit-exact (PASSED on the device with seed 24)

- Walker: a quad outside an edge that does not rise to the right ends its
  row (every later quad of the row is outside that edge too); the stepper
  notices the next row by its first column and needs nothing. On Quake II
  frame 150 the walker takes 951,632 quads instead of 1,370,660.
  `sim/quad_coverage` now generates the walker's order and checks against
  the model that every skipped quad covers nothing.
- Records: the rest of a triangle record is requested as soon as its
  first word is decoded, behind the first line's burst (the arbiter keeps
  several reads of one master in flight).

| Quake II frame 150, 1024 × 768 | clocks |
|---|---|
| two tile buffers (966d7af) | 3,357,139 |
| + rows end at the triangle's right side | 3,158,532 (−6 %) |
| + the record's rest requested at its first word | 3,115,288 (−1 %), bit-exact |

Golden scenes in the renderer testbench: 55,862 to 109,705 clocks, 0.1 to
9 % fewer.

**Game frames in the RTL.** `gen_trace_frame.py` now takes several frames
in one replay and reads `apitrace pickle` output from a file, so the
captures run on build host A (19 in parallel, 2 to 16 minutes each). Every frame
renders bit-exact in the renderer testbench at 1024 × 768 (Quake II from
its 640 × 480 trace, Descent at its own size):

| Frame | records | clocks | fps at 100 MHz |
|---|---|---|---|
| Quake II 100 | 10,718 | 2,818,712 | 35 |
| Quake II 150 | 12,612 | 3,115,288 | 32 |
| Quake II 250 | 11,861 | 3,068,110 | 33 |
| Quake II 400 | 8,738 | 2,748,793 | 36 |
| Quake II 500 | 14,388 | 3,449,530 | 29 |
| Quake II 620 | 17,189 | 3,730,311 | 27 |
| Quake II 664 | 13,484 | 3,279,367 | 30 |
| Quake II 750 | 12,316 | 3,280,331 | 30 |
| Quake II 1500 | 3,149 | 793,203 | 126 |
| Quake II 2500 | 2,199 | 665,820 | 150 |
| Descent flight 2500 | 10,435 | 3,756,431 | 27 |
| Descent flight 3500 | 7,257 | 2,829,320 | 35 |
| Descent flight 4705 | 10,485 | 3,492,374 | 29 |
| Descent flight 6000 | 7,422 | 2,917,068 | 34 |
| Descent flight 7000 | 7,434 | 2,709,326 | 37 |
| Descent flight 8000 | 9,260 | 3,197,831 | 31 |
| Descent flight 9000 | 10,279 | 3,546,979 | 28 |
| Descent flight 9500 | 15,281 | 3,702,421 | 27 |
| Descent (menu) 8000 | 8,932 | 3,249,784 | 31 |

What limits them: state changes. Descent changes state for nearly every
polygon (frame 2500: 5,082 snapshots for 8,899 records); its walker and
stepper stand idle 1.28 M of 3.76 M clocks, 0.63 M of them waiting for the
older state slot, and its 3.0 M covered pixels alone take 1.5 M clocks at
two per clock. Quake II frame 620: 3,949 snapshots, 0.81 M idle, 0.31 M of
it in slot waits, 0.35 M during record fetches. A light frame (Quake II
2500, 26,494 pixels) is bound by the write-out, 393,216 beats.

**Doorbell testbench.** `sim/core_top` failed the textured scenes because
the scene image left textures at their model addresses while the core
maps every address into 0x2000_0000 .. 0x3FFF_FFFF. The image now puts
what the scene wrote into the texture heap (0x3200_0000) and the state
snapshots point there (`build_image(tex_offset=...)`); all seven golden
scenes pass, and `tools/core/run_frame.py` can send textured scenes to the
device.


Probes: `dut_quad_coverage` 128.78 MHz; `dut_tile_renderer` 107.78 MHz,
24,644 ALMs (worst path the chunk entry lookup, as before).

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 36,174 (86 %) | −0.183 | +0.233 | −0.183 |
| 2 | 36,172 | +0.282 | +0.320 | +0.078 |
| 3 | 36,194 | −0.188 | +0.295 | −0.188 |
| 4 | 36,162 | +0.387 | +0.155 | +0.155 |
| 5 | 36,168 | −1.107 | +0.146 | −1.107 |
| 6 | 36,195 | −0.213 | −0.114 | −0.114 |
| 7 | 36,254 | −0.295 | −0.005 | −0.005 |
| 8 | 36,170 | +0.485 | +0.082 | +0.082 |
| 9 | 36,128 | −0.273 | −0.527 | −0.273 |
| 10 | 36,155 | −0.467 | +0.393 | −0.467 |
| 11 | 36,222 | +0.584 | +0.060 | +0.060 |
| 12 | 36,168 | +0.332 | −0.087 | −0.087 |
| 13 | 36,127 | +0.185 | +0.151 | +0.151 |
| 14 | 36,208 | +0.062 | +0.339 | +0.062 |
| 15 | 36,134 | +0.425 | +0.274 | +0.146 |
| 16 | 36,146 | +0.340 | +0.007 | +0.007 |
| 17 | 36,178 | −0.004 | +0.212 | −0.004 |
| 18 | 36,104 | +0.162 | −0.122 | −0.122 |
| 19 | 36,096 | −0.492 | +0.176 | −0.492 |
| 20 | 36,102 | +0.266 | −0.232 | −0.232 |
| 21 | 36,152 | −0.061 | +0.416 | −0.061 |
| 22 | 36,097 | +0.147 | +0.190 | +0.147 |
| 23 | 36,091 | +0.414 | −0.237 | −0.237 |
| **24** | **36,225 (86 %)** | **+0.331** | **+0.338** | **+0.181** |
| 25 | 36,296 | −0.121 | −0.433 | −0.121 |
| 26 | 36,177 | −0.345 | +0.253 | −0.345 |
| 27 | 36,177 | −0.296 | −0.056 | −0.056 |
| 28 | 36,222 | −0.506 | +0.224 | −0.506 |
| 29 | 36,116 | +0.219 | −0.090 | −0.090 |
| 30 | 36,242 | +0.244 | +0.174 | +0.155 |
| 31 | 36,241 | −0.187 | +0.074 | −0.187 |
| 32 | 36,144 | +0.391 | +0.011 | +0.011 |

No seed of 32 passes every clock with an HDMI margin above 0.41 ns; 15
fail the core clock or a framework path. The failing core paths are
routing and fan-out, spread over the chip rather than in this change: the
reset synchronizer into wide datapath registers (seed 5, −1.107 ns, into
the renderer's plane slopes), the stepper's plane adders (seed 10,
−0.467 ns), the DDR read data into the vertex fetch, the tile counters
and the texture cache. Seed 24 is the best placement (worst +0.181 ns,
HDMI +0.338 ns) and the LG C1 shows the picture with it: a first build
below the 0.41 ns pre-filter that works, one data point, so the
pre-filter stays. Device (seed 24): all seven golden scenes bit-exact over
the command ring. Log: `$PND_WORK/out/device/20261026-183212/`.

Open: needing the best of 32 seeds breaks the rule of §5 (at most three);
the next step takes resets out of the datapath (rule 10) and is measured
by a 16-seed sweep before and after.

## 2026-10-26 — Two tile buffers: no drain at a tile's end, no sweep at its start (PASSED on the device with seed 16)

With the non-blocking cache, Quake II frame 150 at 1024 × 768 spent 0.80 M
of its 3.90 M clocks draining the pipeline at tile ends and 0.40 M in the
sweep that resolved one tile and started the next.

- The lanes' banks are 1,024 entries deep; address bit 9 picks the tile
  buffer, tiles with records take the buffers in turn, and every pixel
  carries its buffer (in the stepper's slot field, then in the tile
  address).
- A tile starts without writing its buffer: each entry keeps the
  generation of the tile that last wrote it (a 1,024 × 10 RAM per lane
  beside the banks, compared before the data register), and an older
  generation reads as the buffer's start value. At a frame's start every
  entry is marked unwritten (1,024 clocks beside the first tile's reads).
- A tile's end waits for nothing. Its resolve starts once the stepper holds
  none of its records, every pixel of it is written (counted per lane and
  buffer) and the write engine is free; it takes the banks' read port for a
  clock between pixels, in both lanes at once, never while an expander
  holds now or in the next clock.
- Loads and clears still drain the pipeline and keep the resolve off the
  direct ports (found in simulation: the resolve could start in the one
  clock of S_CLEAR_SET).

| Quake II frame 150, 1024 × 768 | clocks |
|---|---|
| non-blocking cache (e5c8f00) | 3,901,478 |
| two tile buffers | 3,357,139 (−14 %), bit-exact |

Golden scenes in the renderer testbench: 16 to 31 % fewer clocks (e.g.
`gradients` 79,439 -> 58,198, `blend_alpha_multitex` 142,663 -> 110,967).
The state-slot waits that the tile-end drains used to hide are now the
largest idle time: 3,079 state changes, 900 of them waiting more than 256
clocks for the older slot (walker and stepper idle 0.67 M clocks in all,
0.39 M of them in slot waits). The renderer's pixel counter added one
pixel when both lanes wrote in the same clock; fixed.

Probes: `dut_tile_pixel_lane` 136.07 MHz, 2,251 ALMs, 40 M10K (was 143
MHz, 26 M10K); `dut_tile_renderer` 107.99 MHz, 24,746 ALMs, 303 M10K (its
worst path is the chunk entry lookup, as before). `sim/tile_px` runs the
tile in either buffer with resolve reads on up to 90 % of the clocks and
checks that the other buffer reads as its start value.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 36,225 (86 %) | −1.101 | −0.591 | −1.101 |
| 2 | 36,333 | +0.511 | +0.300 | +0.236 |
| 3 | 36,317 | −0.084 | +0.267 | −0.084 |
| 4 | 36,316 | +0.382 | +0.216 | +0.088 |
| 5 | 36,379 | +0.170 | +0.239 | +0.101 |
| 6 | 36,411 | +0.228 | −0.624 | −0.624 |
| 7 | 36,367 | −0.246 | −0.043 | −0.043 |
| 8 | 36,323 | +0.547 | +0.131 | +0.131 |
| 9 | 36,334 | +0.153 | +0.189 | +0.105 |
| 10 | 36,240 | +0.426 | +0.410 | +0.167 |
| 11 | 36,316 | +0.323 | +0.263 | +0.147 |
| 12 | 36,282 | +0.292 | +0.208 | +0.146 |
| 13 | 36,265 | +0.120 | +0.143 | +0.120 |
| 14 | 36,302 | +0.066 | +0.238 | +0.066 |
| 15 | 36,336 | −0.144 | +0.162 | −0.144 |
| **16** | **36,352 (87 %)** | **+0.193** | **+0.423** | **+0.193** |

About 160 ALMs and 29 M10K more than e5c8f00. Seed 16 is the one build
with every clock passing and an HDMI margin above 0.41 ns; the LG C1 shows
the picture. Device: all seven golden scenes bit-exact over the command
ring.

## 2026-10-26 — Non-blocking texture cache (PASSED on the device with seed 4)

On Quake II frame 150 at 1024 × 768 the blocking cache held the texture
passes for 2.59 M of 5.24 M clocks: 45,453 line fills of about 57 clocks
each, one at a time, with every lookup stopped behind them.

The cache is now non-blocking (`TIMING.md` §3.6):

- A pair whose taps all hit reads its texels at once into a 64-pair
  reorder buffer that hands the pairs on in order.
- A pair with a miss takes one of four miss entries. Each missing line is
  matched against the eight lines being filled (fill table) and the four
  last completed (history), or gets a way by round robin that skips ways
  being filled and ways a miss entry still reads.
- Fills go out back to back, up to four in flight, through one line
  buffer.
- The lookup buffer holds eight pairs (lines and offsets in two RAM
  copies, read a clock ahead); the tags are one RAM per way and copy with
  a single write port each, and the next miss read is chosen a clock
  ahead.

Found on the way:

- The texture unit's row side FIFO (64 rows) overflowed: the reorder
  buffer keeps more rows in flight (71 seen). A row now starts only with
  room in that FIFO; a started row's further passes never wait for it
  (that would deadlock).
- 15,004 fills of a line that had just completed: the history removes
  them (2,633 fills remain for a line its set already holds).
- Quartus 17.0 stopped with an internal error (`veriname_elab`) on an
  automatic function and on a cast with a parameter width, and built the
  tags in logic (17,716 ALMs) while a tag copy had two write statements.

| Quake II frame 150, 1024 × 768 | clocks |
|---|---|
| empty quads (0dd8880) | 5,236,405 |
| non-blocking cache | 4,427,022 |
| + history of completed fills | 4,360,963 |
| + lookup buffer of eight pairs instead of four | 3,975,047 |
| + merged FSM states, area cuts, miss read chosen ahead | 3,901,478 (−25 %), bit-exact |

3.90 M clocks are 39 ms at 100 MHz, 25.6 frames per second. What remains:
record starts waiting for the walker 1.20 M, tile ends 0.80 M (0.35 M of
it after the walker is done), the sweep 0.40 M, passes waiting in the
cache 0.90 M (way allocation 0.38 M, other 0.46 M), the walker and the
stepper idle during record fetches 0.32 M and state changes 0.21 M.
Fills now take 33 clocks on average (48,578 of them).

Probes: `dut_tex_cache` 118.81 MHz, 3,368 ALMs, 98 M10K (blocking: 126
MHz, 2,264 ALMs, 67 M10K); `dut_tile_renderer` 110.93 MHz, 24,522 ALMs
(101.93 MHz before the miss read was chosen a clock ahead). `sim/tex_cache`
`make check` runs four modes: plain, eight textures fighting over the sets
at DDR latency 60, the same at 120 with the output stalled, and a hit-only
stream behind a stalled output; every rare path the testbench counts
(allocation waits, a line already in flight, miss entries full, reorder
buffer full, a tag write clash, a completion at the hand-over) is taken,
each at least 173 times in one of the modes.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 36,315 (87 %) | +0.609 | +0.408 | +0.236 |
| 2 | 36,235 | +0.173 | +0.105 | +0.105 |
| 3 | 36,399 | −0.084 | +0.267 | −0.084 |
| **4** | **36,194 (86 %)** | **+0.153** | **+0.499** | **+0.153** |
| 5 | 36,370 | +0.247 | −0.156 | −0.156 |
| 6 | 36,233 | +0.445 | +0.196 | +0.131 |
| 7 | 36,207 | +0.314 | −0.102 | −0.102 |
| 8 | 36,309 | +0.508 | +0.287 | +0.250 |
| 9 | 36,262 | +0.287 | +0.195 | −0.038 |
| 10 | 36,261 | −0.094 | −0.073 | −0.073 |
| 11 | 36,320 | −0.005 | +0.536 | −0.005 |
| 12 | 36,318 | −0.419 | +0.199 | −0.419 |
| 13 | 36,352 | −0.214 | +0.282 | −0.214 |
| 14 | 36,313 | +0.053 | +0.395 | +0.053 |
| 15 | 36,299 | +0.587 | +0.304 | +0.198 |
| 16 | 36,209 | +0.430 | +0.254 | +0.193 |

About 920 ALMs more than 0dd8880; 86 %. Only seed 4 passes every clock
with an HDMI margin above 0.41 ns (seed 1 misses it by 2 ps); seven seeds
fail the core clock or a framework path. The LG C1 shows the picture with
seed 4. Device: all seven golden scenes bit-exact over the command ring,
twice.

Open: the doorbell testbench (`sim/core_top`) fails `textured_cube` and
`floor_fog` (8,572 and 10,631 of 24,576 words differ) at 0dd8880 as well,
so it is not this change; `gradients` passes. The same scenes pass in the
renderer testbench, in the whole-core ring session and on the device. The
cause is not found yet.

## 2026-10-26 — Empty quads cost the front end almost nothing (PASSED on the device with seed 11)

On Quake II frame 150 at 1024 × 768, 976,334 of the 1,370,660 quads the
walker visits (71 %) cover no sample: thin triangles with large boxes.
Each cost the walker two clocks and the stepper four emissions with two
texture stages.

- The stepper takes an empty quad (its planes step past it) but emits
  nothing: the texture LOD needs only the rows of quads with a covered
  pixel. Rows emitted 5,063,002 -> 1,465,898.
- The walker steps, beside each origin value, the edge's largest value
  over the quad (E + 512 (max(dEdx, 0) + max(dEdy, 0)), exact in 48 bits);
  a quad outside an edge (a sign bit of the three) takes one clock and
  leaves with mask 0.

| Quake II frame 150, 1024 × 768 | clocks |
|---|---|
| state slots (5a83c08) | 7,156,843 |
| + stepper skips empty quads | 5,808,599 (−19 %) |
| + walker rejects empty quads in one clock | 5,236,405 (−10 %), bit-exact |

What remains: tile-end drains 1.39 M (0.92 M after the walker is done)
and sweeps 0.40 M; the walker waits for the stepper's four emissions per
two-stage quad (the design rate); 45,453 texture cache misses on a
blocking cache; record fetches 0.31 M and state handling 0.39 M with the
front end idle. Front-end probe (`dut_raster_front`) 120.12 MHz.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 35,371 (84 %) | +0.563 | +0.283 | +0.185 |
| 2 | 35,251 | +0.399 | +0.191 | +0.162 |
| 3 | 35,316 | +0.320 | +0.154 | +0.154 |
| 4 | 35,303 | +0.739 | −0.165 | −0.165 |
| 5 | 35,373 | −0.022 | +0.320 | −0.022 |
| 6 | 35,380 | +0.470 | +0.424 | +0.072 |
| 7 | 35,298 | +0.286 | −0.229 | −0.229 |
| 8 | 35,365 | +0.521 | +0.210 | +0.171 |
| 9 | 35,316 | +0.321 | −0.091 | −0.091 |
| 10 | 35,335 | +0.544 | +0.426 | +0.246 |
| **11** | **35,275** | **+0.586** | **+0.444** | **+0.123** |
| 12 | 35,373 | +0.469 | +0.237 | +0.146 |
| 13 | 35,359 | +0.334 | +0.063 | +0.063 |
| 14 | 35,407 | −0.078 | +0.221 | −0.078 |
| 15 | 35,245 | +0.726 | +0.363 | +0.206 |
| 16 | 35,364 | +0.353 | +0.358 | +0.164 |

About 400 ALMs more (the walker's three far-value accumulators); 84 %.
The framework's HDMI margin shrinks as the chip fills: of 16 seeds, three
pass with an HDMI margin above the 0.41 ns below which the predecessor's
LG C1 failed (pRDP lore: Main's untimed one-shot PLL reconfiguration
latches wrong on marginal placements). The project builds with seed 11.

Device (seed 11, all seven golden scenes from command rings in one
session): every picture and every bin bit-exact. Frame cycles:
textured_cube 102,785, floor_fog 107,939, blend_alpha_multitex 195,789,
gradients 85,633, mesh_seams 108,514, partial_clears 98,841,
discard_depth_clear 56,943. The LG C1 shows the picture over HDMI
(confirmed by eye).
Log: `$PND_WORK/out/device/20261026-104725/`.

## 2026-10-26 — Two state slots; a Quake II frame in the RTL simulation (PASSED on the device with seed 4)

- **State slots** (CORE.md §4): a state change no longer drains the
  pipeline; it waits until the other of two slots is free (the stepper's
  `slot_use`, per-slot pixel counters given back by the lanes' new retire
  output). The texture unit's configuration is indexed {slot, stage} at
  each point that reads it; its level bases moved from 624 registers and
  two 12:1 selectors into two small RAMs read as a pass is issued
  (`tex_tap` takes the one base). Renderer probe 110.63 MHz, 23,743 ALMs
  (232 fewer than before), 245 RAM blocks; `tex_tap` probe 146.78 MHz.
- **A real frame in the RTL simulation:** `sim/tile_renderer/gen_trace_frame.py`
  turns a frame of a game trace into the renderer testbench's image
  (bins, texture heap, expected framebuffer from the model). Quake II
  frame 150 of `q2.trace` at 1024 × 768 (768 tiles, 12,612 record
  references, `DISCARD`): bit-exact in both versions, all 393,216
  framebuffer words. It runs on build host A in about 40 s single-threaded
  (Verilator with 8 threads was 4 times slower).

| Quake II frame 150, 1024 × 768 | without slots (0db3b23) | with slots |
|---|---|---|
| clocks | 7,569,985 (75.7 ms) | 7,156,843 (71.6 ms) |
| waiting for a state slot / drain | 2,620,894 | 349,893 |
| next record waits for the walker | 1,994,646 | 3,638,265 |

With slots, of 7.16 M clocks: 3.55 M the next record waits for the
walker, 1.33 M tile ends wait for the walker and 0.54 M for the pipeline
behind it, 0.97 M record fetches in series, 0.40 M sweeps, 0.35 M slot
waits; the stepper stood on a full texture queue for 0.26 M clocks and on
its credits for 0.43 M. The front end (walker and stepper: two emissions
per row with two texture stages, every quad of a record's box in the
tile) is the limit, not the texture unit or the lanes.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 34,830 (83 %) | +0.430 | +0.463 | +0.130 |
| 2 | 34,930 | +0.527 | −0.138 | −0.138 |
| 3 | 34,862 | +0.573 | +0.309 | +0.189 |
| **4** | **34,946** | **+0.659** | **+0.471** | **+0.115** |
| 5 | 34,917 | +0.469 | +0.377 | +0.252 |
| 6 | 34,840 | +0.436 | +0.465 | +0.033 |
| 7 | 34,894 | −0.039 | +0.281 | −0.039 |
| 8 | 34,869 | +0.631 | +0.178 | +0.178 |

Six of eight seeds pass everything; 372 RAM blocks (+6), 88 DSP blocks.
The project builds with seed 4.

Device (seed 4, all seven golden scenes from command rings in one
session): every picture and every bin bit-exact. Frame cycles:
textured_cube 104,945, floor_fog 111,822, blend_alpha_multitex 217,238
(−3.4 %), gradients 95,800, mesh_seams 111,520, partial_clears 105,275,
discard_depth_clear 61,770; the golden scenes change state almost only at
tile starts, where the tile has drained anyway.
Log: `$PND_WORK/out/device/20261026-094051/`.

## 2026-10-26 — The next tile starts in the sweep that resolves the last one (PASSED on the device with seed 5)

At a tile's end the renderer only drains; the tile stays in the lanes
while the next tile's table entry, first record and state are read. A
tile that needs no load (whole-tile color clear with a full mask, or any
tile under `DISCARD`) starts in the same sweep that resolves the previous
one: each of the 512 entries is read for the resolve, then written with
the new tile's start value (one value for every entry). Otherwise the
resolve runs alone and the tile loads; the frame's last tile is resolved
before the fence. The separate first clear (519 clocks per tile) is gone;
the sweep takes 528. Renderer probe 105.17 MHz (worst path in the pixel
lane's blender, which did not change).

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 34,613 (83 %) | +0.298 | +0.219 | +0.219 |
| 2 | 34,642 | +0.593 | +0.052 | +0.052 |
| 3 | 34,617 | +0.170 | −0.038 | −0.038 |
| 4 | 34,510 | +0.295 | +0.069 | +0.069 |
| **5** | **34,696** | **+0.456** | **+0.517** | **+0.255** |
| 6 | 34,639 | +0.232 | +0.252 | +0.100 |
| 7 | 34,571 | +0.008 | +0.035 | +0.008 |
| 8 | 34,631 | +0.699 | −0.095 | −0.095 |

The core clock passes on every seed; two seeds miss on the framework's
HDMI path. The project builds with seed 5.

Device (seed 5, all seven golden scenes from command rings in one
session): every picture and every bin bit-exact. Frame cycles against
db51cd4: textured_cube 105,978 (−18 %), floor_fog 111,669 (−18 %),
blend_alpha_multitex 224,989 (−10 %), gradients 95,514 (−21 %),
mesh_seams 114,081 (−16 %), partial_clears 105,029 (−4 %, it loads),
discard_depth_clear 61,778 (−26 %). gradients took 207,590 before the
per-tile work started (6ac4e37): −54 %. The sweep now sometimes waits for
the previous tile's write-out (the FIFO holds one tile): up to 2.5 % of a
frame in simulation.
Log: `$PND_WORK/out/device/20261026-001236/`.

## 2026-10-25 — Tile load skip, write-out behind the next tile, DISCARD after swaps (PASSED on the device with seed 6)

- **Load skip** (SPEC §4.3): the load waits for the tile's first record
  and is skipped for a whole-tile color clear with a full mask.
- **Write-out behind the next tile:** the resolve streams the tile into a
  512-entry FIFO (517 clocks for 32 × 32 instead of 641 with a write
  burst after each row) and a write engine, DDR arbiter master 6, writes
  it out while the sequencer starts the next tile.
- **`DISCARD`** (SPEC D18): `FRAME_END` A bit 0, descriptor word 2 bit
  33; the driver sets it after every swap. Nothing is loaded; a whole-tile
  clear of any buffers (Quake II's depth clear) starts the tile, any other
  first record follows a 519-clock sweep that writes the fresh tile.
- New goldens `partial_clears` (tiles that load next to tiles that skip)
  and `discard_depth_clear` (Quake II's frame start).
- Probes: renderer 110.71 MHz (unchanged; worst paths in the walker and
  the texture cache), arbiter with seven masters 167.64 MHz. The first
  sweep failed every seed on the arbiter's grant: `(g + k) % N` became a
  divider in Quartus, which seven masters pushed past 10 ns; it is one
  conditional subtract now. `video_calc`'s measurement registers into its
  `clk_sys` read register are a false path (hold failed on one seed of the
  last sweep; every seed holds now).

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 34,487 (82 %) | +0.432 | +0.349 | +0.219 |
| 2 | 34,489 | +0.947 | −0.288 | −0.288 |
| 3 | 34,499 | +0.382 | +0.769 | +0.134 |
| 4 | 34,525 | +0.882 | +0.076 | +0.076 |
| 5 | 34,461 | +0.501 | +0.456 | +0.242 |
| **6** | **34,498** | **+0.420** | **+0.775** | **+0.203** |
| 7 | 34,616 | +0.579 | +0.315 | +0.146 |
| 8 | 34,474 | −0.098 | +0.091 | −0.098 |

Six of eight seeds pass everything; 88 DSP blocks, 366 RAM blocks. The
project builds with seed 6 (the best HDMI margin).

Device (seed 6, all seven golden scenes from command rings in one
session): every picture and every bin bit-exact. Frame cycles, against
the scanout build (6ac4e37): textured_cube 129,738 (−41 %), floor_fog
136,914 (−39 %), blend_alpha_multitex 249,523 (−26 %), gradients 120,262
(−42 %), mesh_seams 136,390 (−40 %); partial_clears 109,870,
discard_depth_clear 83,183. What is left in series per tile: the clear
sweep (519 clocks), the drain at the tile's end and the resolve (517);
blend_alpha_multitex also drains the pipeline before each state change
in a tile (107k clocks in simulation).
Log: `$PND_WORK/out/device/20261025-231549/`.

## 2026-10-25 — 15 kHz: the core's own scanout on the analog port (PASSED on the device with seed 7)

- **Scanout** (`rtl/core/scanout.sv`, CORE.md §7): 480p, 480i, 240p,
  576i, 288p from the framebuffer of the last finished frame, nearest
  neighbour to 640 pixels and the mode's lines, DDR arbiter master 5.
  Probe alone: 149.25 MHz, 361 ALMs, 10 M10K, 1 DSP. `sim/scanout`: 15
  cases (every mode, 256 × 192 to 2048 × 1536, 40–50 % busy DDR, mode
  switches) bit-exact against an independent reference, no underruns.
- **Video clock** 25 MHz from the core PLL (one integer PLL now, the
  fractional 25.175 MHz PLL is gone), one SDC group with `clk_core`.
- **Native analog chain back** (`VGA_SCALER` = 0): VGA OSD 545 ALMs,
  output stage 125, composite sync 26; `video_calc` in hps_io +84.

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 34,689 (83 %) | −0.159 | +0.046 | −0.159 |
| 2 | 34,661 | −0.482 | +0.256 | −0.482 |
| 3 | 34,718 | +0.432 | +0.445 | +0.130 |
| 4 | 34,725 | +0.521 | +0.224 | +0.179 |
| 5 | 34,591 | −0.032 | +0.078 | −1.361 (hold) |
| 6 | 34,711 | +0.802 | +0.440 | +0.167 |
| **7** | **34,636** | **+0.455** | **+0.530** | **+0.244** |
| 8 | 34,692 | +0.284 | +0.182 | +0.182 |

Five of eight seeds pass everything. The failures are not in the new
logic (its crossings into the video clock keep 2.7 ns or more): seed 2
misses on the framework's configuration registers (`gp_outr` →
`HDMI_PR`, `vrr_mode`, `cfg_done`), which run on `clk_sys`, our 100 MHz
clock; seed 5 on the DDR read-data fan-out (−0.03) and on hold from
`video_calc`'s video-clock counters into its `clk_sys` read register
(1.7 ns of skew between the PLL outputs; a quasi-static value the HPS
reads, a false-path candidate for the next build). The renderer packs
517 ALMs looser at 83 % with no change of its own. 88 DSP blocks, 364
RAM blocks. The project builds with seed 7 (HDMI +0.530, above the
LG C1's ~0.45).

Device (seed 7, all five golden scenes from command rings): every
picture and every bin bit-exact. Frame cycles, 1 to 4 % up from the
scanout's DDR reads: textured_cube 221,234, floor_fog 223,535,
blend_alpha_multitex 337,066, gradients 207,590, mesh_seams 227,748.
`tools/core/test_pattern.py` writes a 640 × 480 pattern into the reset
framebuffer for checking the analog modes by eye: on a VGA monitor at
480p (Auto with `forced_scandoubler=1`) and on HDMI it is complete
(border on the outermost pixels, corners in place, the circle round).
The 15 kHz modes share every block with 480p but their timing
constants, pixel rate and interlace field logic, which only the
simulation has checked so far: no 15 kHz display was at hand.
Log: `$PND_WORK/out/device/20261025-212404/`.

## 2026-10-25 — Linux sound on, analog video through the scaler; every seed passes (PASSED on the device with seed 4)

- **ALSA on** (`MISTER_DISABLE_ALSA` removed): `alsa.sv` 265 ALMs plus
  120 in the mixer, whose Linux input is now live. On the device
  `speaker-test` opens ALSA's default device at 48 kHz stereo and plays
  through; audible sound is not checked yet.
- **Analog video from the scaler** (`VGA_SCALER` = 1 in the core): the
  core's own video is only a test raster, so the analog output now
  mirrors the HDMI picture with its OSD. The framework's native analog
  chain becomes dead logic and is dropped (VGA OSD 492 ALMs, output stage
  108, composite sync and scanlines about 40).

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 32,995 (79 %) | +0.350 | +0.108 | +0.108 |
| 2 | 33,033 | +0.536 | +0.540 | +0.228 |
| 3 | 33,033 | +0.729 | +0.423 | +0.092 |
| **4** | **32,975** | **+0.623** | **+0.540** | **+0.248** |
| 5 | 33,064 | +0.849 | +0.585 | +0.180 |
| 6 | 32,912 | +0.255 | +0.357 | +0.217 |
| 7 | 32,977 | +0.616 | +0.567 | +0.238 |
| 8 | 33,062 | +0.449 | +0.197 | +0.147 |

All eight seeds pass every clock, the scaler's HDMI path included (it
failed on three of eight before; the routing around it is lighter
without the native analog chain). 87 DSP blocks. The project builds with
seed 4.

Device (seed 4, all five golden scenes from command rings in one
session): every picture and every bin bit-exact. Frame cycles:
textured_cube 212,644, floor_fog 220,369, blend_alpha_multitex 332,877,
gradients 205,558, mesh_seams 222,129.
Log: `$PND_WORK/out/device/20261025-182608/`.

## 2026-10-25 — Core clock independent of the seed: DDR read data registered, level bases in two steps, stall registered (PASSED on the device with seed 8)

The three structural paths of the sweep below are gone:

- DDR read data and valid are registered where they enter the core
  (`core_top.sv`); the arbiter and every reader see one more clock of
  read latency.
- The level-base computation of a state snapshot takes two clocks per
  level (the level's size in lines, then a running sum) instead of one
  path from the descriptor through a shift and a 12-way read to `lbase`.
- The credit stall is a register, decided a clock early at two below the
  credit limit (a lane issues at most one pixel per clock).

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 33,611 (80 %) | +0.475 | +0.300 | +0.235 |
| 2 | 33,847 (81 %) | +0.535 | -0.423 | -0.423 |
| 3 | 33,628 (80 %) | +0.611 | +0.149 | +0.149 |
| 4 | 33,644 (80 %) | +0.468 | +0.323 | +0.251 |
| 5 | 33,841 (81 %) | +0.534 | +0.317 | +0.244 |
| 6 | 33,900 (81 %) | +0.398 | -0.356 | -0.356 |
| 7 | 33,554 (80 %) | +0.408 | -0.335 | -0.335 |
| **8** | **33,828 (81 %)** | **+0.682** | **+0.360** | **+0.244** |

The core clock passes on every seed (+0.398 to +0.682 ns, against -0.142
to +0.516 before). Only the framework scaler's path on the HDMI clock
still depends on placement (three seeds of eight); the project builds
with seed 8.

Cost: one clock more per DDR read costs the bring-up renderer, which
reads one burst at a time, 1.4 % of its frame cycles (gradients 210,595
against 207,693 in Verilator); record prefetch and tile overlap, the known
follow-ups, take this back.

Device (seed 8, all five golden scenes from command rings in one
session): every picture and every bin bit-exact. Frame cycles:
textured_cube 212,792, floor_fog 220,539, blend_alpha_multitex 333,358,
gradients 205,726, mesh_seams 221,649.
Log: `$PND_WORK/out/device/20261025-173918/`.

## 2026-10-25 — Blender in DSP; seed sweep; shared stage and blender bit-exact on the device (PASSED with seed 5)

The tile lanes' blend equation moves into DSP blocks: the equation's sign
goes onto the factors (SUBTRACT negates fd, REVERSE_SUBTRACT fs), so each
channel is one signed sum of two products, src × fs + dst × fd, one DSP
block (eight 8×8 products in ALMs per lane before; `sim/tile_px` covers
all three equations).

Eight seeds of the same tree (`tools/probe/seed_sweep.sh`, full builds
in parallel on build host A), 87 DSP blocks each:

| Seed | ALMs needed | Core clock | HDMI clock | Worst |
|---|---|---|---|---|
| 1 | 33,390 (80 %) | +0.269 | +0.584 | +0.197 |
| 2 | 33,539 | +0.363 | -0.115 | -0.115 |
| 3 | 33,430 | +0.265 | +0.324 | +0.228 |
| 4 | 33,362 | +0.087 | -0.213 | -0.213 |
| **5** | **33,403** | **+0.516** | **+0.479** | **+0.142** |
| 6 | 33,513 | +0.515 | +0.132 | +0.132 |
| 7 | 33,449 | -0.101 | +0.124 | -0.101 |
| 8 | 33,396 | -0.142 | +0.298 | -0.142 |

The project now builds with seed 5. The core-clock failures are
structural and get fixed next: the DDR read data leaves the `f2sdram`
interface unregistered and fans out to the texture cache and the
snapshot registers (seed 7, 8.8 ns), the level-base computation is one
combinational path from the descriptor to `lbase` (seed 8, 9.4 ns), and
the credit stall reaches every stepper register in 9.2 ns (+0.085 ns in
seed 7). The HDMI-clock failures are the framework scaler path of the
entry below.

Device (seed 5, all five golden scenes from command rings in one
session): every picture and every bin bit-exact. Frame cycles:
textured_cube 209,696, floor_fog 217,320, blend_alpha_multitex 327,717
(+2.2 % from the shared stage), gradients 202,779, mesh_seams 218,638.
Log: `$PND_WORK/out/device/20261025-170710/`.

## 2026-10-25 — Texture stage 1 shares the coordinate path of stage 0; paired lerps in DSP (PASSED in Verilator; core clock met, one framework path short)

- **Shared stage 1:** the stepper emits a two-stage row twice (stage
  0's s, t, then stage 1's, in the same two slots), so the dividers carry
  one s, t pair per pixel (four coordinate paths to two per lane) and one
  `tex_lod` serves both stages; the texture unit merges the emissions
  back into one quad entry, everything after it is unchanged. A
  two-stage quad holds the walker for four clocks: +2.6 % cycles on
  `blend_alpha_multitex` (331,836 against 323,555), the single-stage
  scenes unchanged.
- **Paired lerps:** two lerps with the same weight share one DSP block,
  (|d1| << 16 | |d0|) × f (`lerp8x2.sv`, checked against two `lerp8` over
  all 2^24 inputs of one lane): six blocks per bilinear filter instead
  of twelve, and the eight trilinear lerps move from ALMs to four blocks.

| Build | ALMs needed | DSP | Core clock | HDMI clock |
|---|---|---|---|---|
| stepper mantissas (entry below) | 36,752 (88 %) | 91 | +0.094 ns | +0.351 ns |
| shared stage 1 + paired lerps | 34,174 (82 %) | 79 | +0.189 ns | **-0.147 ns** |

Fit per block (ALMs, before and after): plane stepper 4,973 / 4,430, two
dividers 2,871 / 2,109, texture unit 10,529 / 8,874 (one LOD unit of
615 instead of two, own logic 2,516 / 1,723).

The failing path is the framework's scaler alone: `ascal` `o_newres` to
`o_hpix1/2` (6.57 ns of logic against the 6.73 ns of the 148.5 MHz HDMI
clock). The previous build passed it by 0.351 ns, so it is placement;
seeds decide (next entry). Verilator: stepper vectors with random stage
enables (137,108 emissions), all five golden scenes bit-exact.

## 2026-10-25 — The textured core fits, closes 100 MHz and renders bit-exact on the device: framework trimmed, stepper hands over mantissas (PASSED)

Two cuts that change no feature and no result:

- **Framework trim** (`TIMING.md` §1): the scaler without the bicubic
  interpolator, the adaptive polyphase and the downscaling of the core's
  own video; no IIR filter and DC blockers for core sound (Linux audio
  keeps the mixer and every output). Analog video and both OSDs stay.
- **Mantissas from the stepper:** the dividers only ever used
  SATS_28(P >> 5) of the 64-bit plane value P, so the stepper now hands
  over that mantissa as sign and 27-bit magnitude (a 27-bit negate and
  two bit tests in its last stage). The pixel registers between stepper
  and dividers shrink from 64 to 28 bits and the dividers lose their two
  input stages (latency 19 to 17 clocks).

| Build | ALMs needed | DSP | Core clock setup slack |
|---|---|---|---|
| texturing integrated (entry below) | 41,926 (100 %) | 109 | no fit |
| framework trim + stepper mantissas | 36,752 (88 %) | 91 | +0.094 ns |

Fit per block (ALMs, before and after): scaler 2,227 / 1,626, audio 759 /
54, plane stepper 6,177 / 4,973, two dividers 3,748 / 2,871. About 1,500
ALMs of the total are packing: the fitter is no longer at 100 %.

Verilator: stepper 98,959 pixels and divider 20,000 vectors against the
model, all five golden scenes bit-exact through the whole core, frame
cycles unchanged (gradients 207,693 against 207,784 before). RBF:
`$PND_WORK/out/device/Pinedra_tex_diet_m28.rbf`.

Device (commit c6723d2, all five golden scenes from command rings in one
session, 256 × 192): every picture bit-exact (0 of 24,576 framebuffer
words differ from the model) and every bin exact, the textured scenes
included: the texture cache, decode, filters and texture environments
work in hardware. Frame cycles on the device:

| Scene | Cycles (device) | Cycles (Verilator) |
|---|---|---|
| textured_cube | 210,305 | 213,742 |
| floor_fog | 216,783 | 220,794 |
| blend_alpha_multitex | 320,567 | 323,555 |
| gradients | 202,811 | 207,693 |
| mesh_seams | 218,695 | 221,980 |

Log: `$PND_WORK/out/device/20261025-162317/`.

Next: stage 1 shares the texture-coordinate path of stage 0 (stepper
slots, dividers, LOD unit), and two lerps with a shared weight share one
DSP block.

## 2026-10-25 — Texturing integrated: bit-exact in Verilator, does not fit the chip (OPEN)

`rtl/texture/tex_unit.sv` in the renderer renders all five golden scenes
bit-exact through the whole core (command rings, five scenes per
session). The full builds do not fit:

| Build | ALMs needed | Note |
|---|---|---|
| untextured core (front end verified on the device) | 26,270 (63 %) | core clock +0.178 ns |
| first textured core | 42,527 (101 %) | Fitter: 4,293 LABs for 4,191 |
| long delay lines in RAM (`delay_ram.sv`) | 42,448 (101 %) | Quartus had already moved most of them |
| + stepper contexts, divider delay in RAM, pass generator on the FIFO head, bilinear in DSP | 41,926 (100 %) | 109 of 112 DSP; synthesis -335 LUTs, -435 registers |

Synthesis per block, textured core (LUTs / registers): plane stepper with
ten planes 7,966 / 12,854; texture unit 18,045 / 16,733 (cache 2,503 /
3,992, two LOD units 2,291 / 1,666, two tap units 2,046 / 1,224, two
bilinear 2,780 / 1,392, four texture environments 3,522 / 2,204, own
3,216 / 4,636); two perspective dividers with texture coordinates 6,464 /
5,206; two tile lanes 5,574 / 6,756; walker 3,166 / 3,126; setup 3,481 /
3,980; framework about 9,500 / 10,000.

Texturing adds about 16,250 ALMs; the target for closing 100 MHz is about
80 % (33,500 ALMs). Savings that apply in any case are being made (stepper
contexts, divider delay in RAM, pass generator on the FIFO head, bilinear
products in DSP, resolve row in a RAM FIFO, about 3,600 ALMs expected in
all). The rest needs a design decision (one texture stage in hardware, or
texturing at one pixel per clock, or no MSAA), still to be made.

## 2026-10-25 — Front end in hardware: setup, command processor, vertex fetch, binner, DDR arbiter (PASSED on the device)

The whole core now draws from a command ring on the MiSTer at 100 MHz:
the golden scenes' command streams go into a ring in DDR, the core sets up
and bins the triangles and renders the frame, and the result matches the
model on the device:

| Scene | Ring words | Framebuffer words differing | Bins (records against the model) |
|---|---|---|---|
| gradients | 25 | 0 of 24,576 | 199 of 199 equal |
| mesh_seams | 25 | 0 of 24,576 | 900 of 900 equal |
| textured_cube | 38 | (no texture unit yet) | 124 of 124 equal |
| floor_fog | 40 | (no texture unit yet) | 494 of 494 equal |
| blend_alpha_multitex | 72 | (no texture unit yet) | 230 of 230 equal |

The same with every draw indexed (16-bit indices starting mid-beat,
vertices 4 bytes past a beat boundary), nine ring sessions in one core
session (epochs 9 to 17). Full build (commit after fc9aac0, Quartus 17.0.2
on build host A, RBF md5 `fb34a05b137fafc4f0af13bdb4cba9b4`): core clock **+0.178 ns**
at 100 MHz, framework HDMI clock +0.198 ns; 26,270 of 41,910 ALMs (63 %),
204 of 553 M10K, 57 of 112 DSP.

A device-only failure found on the way was the test harness's: the scene
images carried only non-zero memory words, so a vertex's zero `t1` read
whatever an earlier run had left in DDR (a NaN, which gave exponents of
-127). Simulation starts from zeroed memory and could not see it; the
images now carry every region the scene wrote, and the ring testbench runs
several scenes in one session (`+scenes=N`) as the device does.

Every new block measured alone first (probe harness, 7 ns constraint):

| Module | Fmax | ALMs | M10K | DSP | Builds |
|---|---|---|---|---|---|
| `rtl/setup/setup_fp.sv` (binary32 program unit) | 150 MHz | 831 | 35 | 1 | 1 |
| `rtl/setup/setup_unit.sv` (with the integer front end and record buffer) | 130 MHz | 2,539 | 42 | 2 | 113 → 130: box clamp over three stages |
| `rtl/core/cmd_proc.sv` | 130 MHz | 1,915 | 4 | 0 | 124 → 130 and 2,975 → 1,915 ALMs: register file as two RAMs |
| `rtl/core/vtx_fetch.sv` | 130 MHz | 455 | 4 | 0 | 91 → 130: vertex address over three stages |
| `rtl/core/binner.sv` | 131 MHz | 906 | 10 | 2 | 1 |
| `rtl/core/ddr_arb.sv` (four masters) | 208 MHz | 95 | 0 | 0 | 1 |

The first full core build skipped that rule for the four core blocks and
missed 100 MHz by 2.87 ns: the command processor computed a ring burst
(32-bit subtract, mask, two compare-and-selects, add) in one cycle, and
3,000 of 3,000 failing paths were there. Ring indices are now 20 bits and
the computation takes two registered stages.

Verification (Verilator, all bit-exact against the model):

- `setup_fp`: 20,000 random triangles, every program variant, swapped
  vertex order; `setup_unit`: 13,000 triangles with random input gaps and
  binner delays, header words included.
- Whole core (`sim/core_ring`): each golden scene's command stream runs
  from a ring; the framebuffer is compared, then the bins the hardware
  wrote are decoded and compared record by record with the model's
  (`check.py`). All five scenes bin exactly (textured, culled, two-stage
  and polygon-offset triangles); gradients and mesh_seams render exactly.
  The same with a 16-word ring that wraps, and with every draw indexed
  over vertices 4 bytes past a beat boundary.

Front-end cost on mesh_seams (432 triangles): about 139 clocks per
triangle from the first ring read to the last record, the setup program
being the limit; fetch and binning never stall it.

## 2026-10-25 — Bring-up core: first pixels on the MiSTer at 100 MHz (PASSED, bit-exact on the device)

The back half of the pipeline runs on the DE10-Nano at the design clock
and renders the golden scenes word for word like the model.
`rtl/core/core_top.sv` starts `rtl/core/tile_renderer.sv` from a doorbell
in DDR (`CORE.md` §6); the host fills the bin heap from a model-generated
image (`tools/core/`), since setup and binning are not yet in hardware.
The renderer holds the tile walker, the record reader, `record_prep`, the
quad walker, the plane stepper, two perspective dividers, two fog and
alpha units, the two pixel lanes, clear, resolve and write-out.

Renderer alone (probe harness, 7 ns constraint), one build per fix:

| Build | Fmax | Fix |
|---|---|---|
| 1 | 60 MHz | (sequencer computed tile addresses with multiplies and a divide) |
| 2 | 101.7 MHz | incremental tile and row addresses; resolve average in its own stage |
| 3 | 107 MHz | walker and stepper store a third and a half of their per-record constants (17,100 to 15,200 ALMs) |
| 4 | **110.28 MHz** | record words registered with their decoded position before the plane-slope registers |

Build 4: 15,149 ALMs, 86 M10K, 22 DSP. Worst path: a pixel lane's job
valid through the queue-head update (`j5.v` to `head.color`), 8.4 ns.

Full core (`fpga/`, Quartus 17.0.2 on build host A), commit
de94805, RBF md5 `5b277ff4d50b790745a857d1f6711669`:

| Clock | Setup slack |
|---|---|
| core, 100 MHz | +0.811 ns |
| framework HDMI pixel clock | +0.120 ns |
| HPS user clock | +2.690 ns |

| | ALMs | M10K | DSP |
|---|---|---|---|
| core (`core_top`) | 14,485 | 85 | 22 |
| framework (scaler, HPS I/O, video) | 6,543 | 59 | 31 |
| total | 21,028 of 41,910 (50 %) | 144 of 553 | 53 of 112 |

Device: two scenes, 256 × 192 without multisampling, rendered from the
doorbell, read back over `/dev/mem` (`tools/core/device_session.sh`):

| Scene | Record references | Device cycles | Simulator cycles (25 % DDR wait) | Framebuffer words differing |
|---|---|---|---|---|
| gradients | 199 | 193,629 | 198,477 | 0 of 24,576 |
| mesh_seams | 900 | 214,427 | 217,331 | 0 of 24,576 |

The simulator's DDR model (14-clock latency, 25 % random waitrequest) is
2 % pessimistic, so simulated cycle counts can stand in for the device.

**Where a tile's time goes.** 4,100 to 4,500 cycles per tile, of which
2,900 are fixed and run in series with the rendering (simulator,
gradients, per tile):

| Phase | Cycles |
|---|---|
| load the tile from the framebuffer | 1,036 |
| clear | 519 |
| resolve | 641 |
| write-out | 713 |
| records, raster and drain | 1,230 (mesh_seams: 1,620) |

At 1024 × 768 (768 tiles) the fixed part alone is 2.2 M cycles, 22 ms,
over the 16.7 ms of a 60 Hz frame. The bring-up renderer does not yet do
what SPEC §4.3 and §10 already require: skip the load when a tile's first
record is a full color clear, and hide resolve and write-out behind the
next tile's rendering with a double-buffered tile buffer (28 more M10K
for the second copy of the two lanes' banks; the RAM is there). With both, the fixed cost per tile drops to
the clear's 512 cycles, 0.39 M cycles per 1024 × 768 frame.

**HDMI clock margin.** The framework's HDMI pixel clock path closes with
+0.12 ns. It is the framework's path, not ours, and seed-dependent; a
picture failure on a TV would show there first. The memory test above
does not depend on it.

## 2026-10-25 — Tile buffer pixel lane (PASSED, bit-exact)

`rtl/tile/tile_pixel_lane.sv`, the organization chosen from the measured
sample and blend-split statistics (`TIMING.md` §3.7): **143 MHz** on the
first build, about 2,180 ALMs per lane (4,705 registers), 26 M10K
(14 for the 512 × 4-sample bank pair, the rest delay lines Quartus maps
to shift registers), no DSP. Worst path: the head of the input queue
through the hazard check into the queue update, four levels, 6.3 ns.

Verification: 86,000 operations generated by the model's `write_pixel`
in four- and one-sample mode, including coverage modifiers, every test,
stencil, blend and logic mode, address reuse and state changes; 8,775 of
them were split pixels that took the multi-job path. The banks end
identical to the model's tile.

Two lanes cost about 4,360 ALMs, against 8,400 for the eight sample lanes
of the first design.

**Running ALM tally** (modules alone, two pixels per clock where it
applies): quad walker 4,015, interpolators 5,067, texture LOD and taps
2,120, bilinear 1,491, tile buffer 4,360, binary32 unit 410: about
17,500. Still to build: texture cache and decode, TexEnv, fog and alpha
test, attribute and depth plane evaluation, setup sequencer, binning,
tile walker, DDR arbiter, command processor, resolve and load; estimated
10,000 to 13,000 more, which would put the core at 27,000 to 30,000
against the plan of 25,000. Trimming candidates in order: the quad
walker's offset banks and multiples table, the interpolators' delay
lines and shifter windows, the tile lanes' pipeline registers.

## 2026-10-25 — Interpolators, tile lane, texture addressing; texture cache and tile buffer sized by measurement

| Module | builds (MHz) | final Fmax | ALMs | DSP | M10K | verification |
|---|---|---|---|---|---|---|
| `rtl/interp/persp_divide.sv`, two pixels per clock (incl. two reciprocals) | 104, 131 | 131 | 5,067 | 26 | 23 | 100,000 model vectors |
| `rtl/tile/tile_lane.sv`, one sample per clock | 104, 112, 134, 140 | 140 | 1,152 (lane alone 1,051) | 0 | 11 | 60,000 model operations with address reuse and state changes |
| `rtl/texture/tex_lod.sv` + two `tex_tap.sv` | 140 | 140 | 2,120 | 0 | 5 | 70,000 model quads, every wrap and filter mode |

What the failed builds taught:

1. **persp_divide at 104 MHz**: the shift amount (k + d) was added in the
   stage that also selected a two-sided barrel shift and its overflow
   test. Now the right-shift amount is computed with the products, each
   attribute has one right shifter with a narrow output window in two
   stages (coarse by 8, fine by 1), and overflow comes from the
   product's leading-zero count: 131 MHz, and 2,300 fewer ALMs.
2. **tile_lane at 104 MHz**: the tests consumed the RAM output in the
   cycle it appeared (rule 6 broken). With a data register after the
   M10K and the tests split into compare and select stages: 112 MHz,
   limited now by the input FIFO, which Quartus had inferred as an M10K
   with address-stall logic because it was an array with a
   combinational read. As a head register plus a three-entry shift queue
   in flip-flops: 134 MHz.
3. **One product per DSP block, again**: the lane's eight blend products
   went into eight DSP blocks. Eight lanes would have needed 64, more
   than the budget leaves; as ALM multipliers (parameter, default) the
   lane measures 140 MHz and 1,050 ALMs.
4. **Quartus 17 rejects named assignment patterns with non-constant
   values** (`'{field: signal}`), error 10734; Verilator accepts them.
   Field-by-field assignments everywhere; since every probe project
   compiles all RTL files, one such line failed every build.

**Texture cache, simulated on game frames at 1024 × 768**
(`model/pinedra/texcache.py`, quads rejected by early Z excluded):

| Frame | lines per quad and stage | quads with ≤ 4 lines | miss per line, 8 KB 2-way / 16 KB 4-way / 32 KB 4-way / 64 KB 4-way | traffic at 60 fps, 16 KB |
|---|---|---|---|---|
| Quake II 400 | 1.72 | 100.0 % | 2.0 / 1.75 / 1.53 / 1.29 % | 51 MB/s |
| Quake II 620 | 1.83 | 100.0 % | 4.7 / 4.00 / 3.67 / 3.20 % | 152 MB/s |
| Descent 2500 | 1.16 | 100.0 % | 4.3 / 3.60 / 3.07 / 2.32 % | 120 MB/s |
| Descent 8000 | 1.07 | 100.0 % | 1.1 / 1.01 / 0.95 / 0.94 % | 25 MB/s |

Size buys little (most misses are first touches of a line in the frame);
latency hiding is what matters: blocking on 0.03 to 0.09 misses per quad
at 22 clocks each would cost up to a whole quad slot. Decision
(`TIMING.md` §3.6): 16 KB, 4-way, 64-byte lines, four texel-parity banks
in two copies (32 M10K), two tag lookups per clock, tags checked at the
entry of a FIFO of at least 32 clocks so misses are fetched before the
quad reaches the data read.

**Tile buffer load**, same frames: written pixels carry 3.85 to 3.98
covered samples; blended pixels are 0, 37.5 and 100 % of writes (Quake II
400, 620, Descent 8000); blended pixels whose covered samples hold
different stored colors are 0, 1.29 and 0.05 % of all writes. Decision
(`TIMING.md` §3.7): two pixel lanes with one blender each and per-sample
tests, instead of eight sample lanes with eight blenders; split pixels
take extra cycles. Estimated 3,000 ALMs instead of 8,400.

## 2026-10-25 — Probes 5 and 8: binary32 unit and bilinear filter (PASSED, bit-exact); the probe campaign is complete

| Module | Fmax MHz | worst path | ALMs | regs | DSP | verification |
|---|---|---|---|---|---|---|
| `rtl/setup/f32_mul.sv` (5 stages) | 180 | 5.0 ns, product bit to exponent sum | 107 | 263 | 1 | 50,000 vectors from `f32.py` |
| `rtl/setup/f32_add.sv` (7 stages) | 154 | 6.2 ns, align shifter (7 levels) | 303 | 447 | 0 | 50,000 vectors incl. exact cancellation, ties, infinities |
| `rtl/texture/bilinear.sv`, two pixels per clock, ALM products | 152 | 6.3 ns, the 8×8 product stage | 1,491 | 1,987 | 0 | 100,000 vectors from `lerp8_bin` |
| same with inferred DSP products | 165 | 5.5 ns | 759 | 1,323 | **24** | |

Findings:

1. **Quartus 17 maps one inferred product per DSP block, whatever its
   width.** The 9×9 probe had already shown it (three products, three
   blocks) and the first bilinear build repeated it with 24 blocks for 24
   lerps. The three-multiplier 9×9 mode of the Cyclone V block is reachable
   only through the `altera_mult_add` megafunction, not inference. All
   8-bit color math therefore goes into ALMs: the bilinear filter at two
   pixels per clock costs 1,491 ALMs and no DSP; the blender's 64 mul8
   per clock will cost about 2,500 ALMs. The DSP budget of `TIMING.md`
   §3.5 was corrected accordingly and is now comfortable.
2. **lerp8 with an unsigned magnitude product** (`|b − a| · f`, rounding
   constant 127 for the negative case) is exactly the signed definition
   of SPEC §9.8.3 and costs 35 ALMs per product; the signed 10×8 form
   would not have fitted the 9×9 mode anyway.
3. **The binary32 unit** holds the SPEC §2 rules bit for bit: RNE with
   one rounding per operator, flush to zero, NaN to +0, overflow to
   infinity. One rule was tightened on the way: zero results carry no
   sign. The model's Python floats had kept the sign of an exact zero
   product but not of a flushed one; nothing downstream can observe the
   sign of a zero, and hardware should not have to replicate the quirk.
   Tests and golden scenes were unchanged by the model edit.

With probes 1 to 8 done, every arithmetic shape of the pipeline has a
measured Fmax above the 120 MHz mark and four modules exist as
bit-exact RTL: the reciprocal, the quad walker, the binary32 unit and
the bilinear filter.

## 2026-10-25 — Probes 6 and 7: reciprocal pipeline and quad walker (PASSED, bit-exact)

First two pipeline modules, each verified bit for bit against the model
under Verilator before its Fmax probe (`sim/recip27`, `sim/quad_coverage`,
vectors generated by the model itself).

| Module | Fmax MHz | worst path | ALMs | regs | DSP | verification |
|---|---|---|---|---|---|---|
| `rtl/interp/recip27.sv` (SPEC §9.7.1 at 27 bits, 12 stages) | 143 | 6.0 ns, a DSP product stage | 155 | 413 | 4 | 25,010 vectors incl. edge cases, pipeline bubbles |
| `rtl/raster/quad_coverage.sv` (SPEC §9.5, one quad per two clocks) | 138 | 6.9 ns, box test (6 levels) | 4,015 | 7,171 | 0 | 4,500 records / 730 k quads, random triangles to the guard band, 4× and 1×, random stalls, overlapped record loads |

The quad walker took three builds, and the two failures are worth
recording as rules:

1. **102 MHz** (first version): the phase mux sat in the adder stage and
   was selected by the state register, which fanned out to 1,152 mux bits
   (1.8 ns of interconnect on one net); the edge AND and the box mask
   shared the adder's stage. Worst path 9.0 ns, 5.0 of them routing.
2. **113 MHz** (mux in its own stage fed by a dedicated phase register,
   AND and mask in a separate stage, 31-bit offsets, sequential setup):
   the walk paths were fine, the worst path had moved into the setup,
   where the pass counter selected operands through 10:1 muxes into an
   adder in one stage, 6.0 ns of routing from its fan-out.
3. **138 MHz** (setup pipelined into index, select and add stages): the
   worst path is now the bounding-box test, 6.9 ns, and the walk's own
   add-and-test path is 6.5 ns.

Also added on the way, after a side note about setup cost: the setup
(9 clocks per record) runs into a second offset bank while the previous
record walks, so a record costs max(setup, walk) and not the sum; with
the 20 clocks of the sequential version exposed, Quake II's 6.8 k to
10.8 k records per frame would have cost 8 to 13 % of a frame.

Testbench lessons (Verilator `--timing`): drive inputs 1 ns after the
clock edge, never at it, or a clocked block may see the new value in the
same step; and check counters one step after the edge that updates them.

## 2026-10-25 — Probes 2 to 4: carry chains, DSP shapes, M10K (PASSED with two rules learned)

Commit of `rtl/probe/fmax/` (24 DUTs), `fpga/probe/` harness project and
`tools/probe/fmax_build.sh`. Each DUT built alone on build host A (seed 1,
retiming and combinational physical synthesis off, 7 ns constraint so the
fitter works for speed), reports at the Slow 1100 mV 100 °C corner. Pass
mark: Fmax ≥ 120 MHz. The harness feeds registered LFSR bits and
XOR-reduces the registered outputs, so the limiting path is register to
register inside the DUT.

| DUT | what | Fmax MHz | data delay ns (cell + route) | ALMs | DSP | M10K |
|---|---|---|---|---|---|---|
| add32 | 32-bit add alone | 291 | 3.17 (1.3 + 1.8) | 35 | | |
| add48 | 48-bit add alone | 242 | 3.85 (2.0 + 1.9) | 51 | | |
| add64 | 64-bit add alone | 178 | 4.95 (1.6 + 3.4) | 68 | | |
| cmp32 | 32-bit signed compare + equality | 245 | 3.83 | 29 | | |
| mux4_add32 | 4:1 mux then 32-bit add | 225 | 4.13 (1.4 + 2.7) | 58 | | |
| add48_cmp | 48-bit add, sign test, 2:1 select | 229 | 4.07 (1.3 + 2.8) | 96 | | |
| lut6 | six LUT levels of random logic | 216 | 4.33 (2.3 + 2.0) | 123 | | |
| mul27_p1 | 27×27 signed, I/O registers | 226 | 4.44 (3.5 + 1.0) | 25 | 1 | |
| mul27_p2 | same plus a pipeline register | 225 | 4.45 | 32 | 1 | |
| mul18_p1 | 18×18 signed | 214 | 4.09 | 15 | 1 | |
| mul9x3_p1 | three 9×9 unsigned | 236 | 3.65 | 22 | 3 | |
| mul32_p1 | 32×32 unsigned, I/O registers | 142 | 6.43 (2.8 + 3.7) | 44 | 3 | |
| mul32_p2 | same plus a pipeline register | 191 | 4.98 (2.0 + 2.9) | 69 | 3 | |
| mac27 | 27×27 product + 64-bit accumulate, one stage | **118** | 8.18 (4.8 + 3.4) | 42 | 1 | |
| mac27_p2 | product registered, then accumulate | 207 | 4.20 | 42 | 1 | |
| mul8 | SPEC mul8 (product + rounding), one stage | **119** | 8.14 (5.1 + 3.1) | 16 | 1 | |
| mul8_p2 | product registered, then rounding | 182 | 4.91 | 16 | 1 | |
| mul8x8_alm | bare 8×8 product in ALMs | 171 | 5.55 (4.6 + 0.9) | 35 | 0 | |
| lerp8 | SPEC lerp8 (diff, product, rounding, add), one stage | **106** | 9.20 (6.0 + 3.2) | 15 | 1 | |
| ram_sdp | 1024×32 simple dual port, registered output | 362 (block limit 240) | 2.38 | 31 | | 4 |
| ram_bank64 | 4096×64 simple dual port, registered output | 248 (block limit 240) | 3.77 | 56 | | 32 |
| ram_rmw | 1024×32 read-modify-write with one-register bypass + 32-bit add | 183 | 4.20 (1.9 + 2.3) | 45 | | 4 |
| ram_8bank_xbar | eight 1024×32 banks, 8×8 crossbar of 32 bits | 176 | 4.42 (2.1 + 2.3) | 495 | | 32 |
| mlab_infer | 32×32 LUTRAM from an SV array with `ramstyle = "MLAB"`, synchronous read | 310 | 2.66 | 49 | | 1,024 MLAB bits |

Findings:

1. **Carry chains are cheap.** 32-bit add 3.2 ns, 48-bit 3.9, 64-bit 5.0;
   a 48-bit add with a sign test and a select in the same stage is
   4.1 ns. Rule 5 was too strict: adders up to 48 bits may share a stage
   with a few logic levels, and even a 64-bit add alone is fine.
2. **Six LUT levels cost 4.3 ns** (0.7 ns per level including routing in
   this small, uncongested build). Rule: ≤ 6 levels stays, with the
   note that congestion in the full core will push routing up.
3. **A DSP product must land in a register, nothing else.** 27×27 with
   I/O registers runs at 226 MHz (cell 3.5 ns); every DUT that put ALM
   arithmetic behind the product in the same stage failed the mark
   (MAC 118, mul8 119, lerp8 106 MHz). Registering the product first
   brings them to 182 to 207 MHz. The DSP's own pipeline register does
   not change the number (Quartus 17 already places the I/O registers
   inside the block).
4. **32×32 is three DSP blocks** (27×27 plus partial products and ALM
   adders) and needs the pipeline register: 142 MHz without, 191 with.
   This confirms the §3.5 plan of two stages and the upper end of the
   DSP tally.
5. **8-bit color math in ALMs is not free:** a bare 8×8 product is
   5.5 ns and 35 ALMs, so an ALM mul8 is two stages and about 40 ALMs;
   lerp8 is three stages (difference, product, rounding plus add)
   whether in ALMs or DSP.
6. **M10K is fast**: 2.4 ns for a registered read, 3.8 ns for a 4096×64
   bank, and the block's own limit of 240 MHz is what restricts it.
   The RMW loop with the bypass (183 MHz) and the 8-bank crossbar
   (176 MHz, 495 ALMs for 8 × 8 × 32 bits) both clear the mark.
7. **Quartus 17 does infer MLABs** from a SystemVerilog array with the
   `ramstyle` attribute when the read is synchronous (1,024 MLAB bits,
   310 MHz). The predecessor's trap concerned asynchronous reads; rule
   7 is narrowed to that.

Consequences: `TIMING.md` §1 carries these numbers instead of the
planning figures; rules 4, 5 and 7 are rewritten; §3.5 to §3.7 get the
stage counts and the DSP tally, which now exceeds the budget and raises
the 27-bit question (see there).

## 2026-10-25 — Probe 1: the DDR port (PASSED, one port suffices)

Commit 96e22c1 (`rtl/probe/ddr_probe.sv`, `fpga/Pinedra_MiSTer.sv`), build
on build host A in 4 min, seed 1, retiming off. Timing clean; core clock 100 MHz
with 2.60 ns setup slack (the probe is small; this is not a timing
result for the pipeline). Framework alone: 7,006 ALMs, 32 DSP blocks,
385 kbit of block RAM. pll_hdmi margin 0.110.

Method: the probe drives the framework's 64-bit DDRAM port at 100 MHz
with 20 traffic patterns of 2^24 clocks (168 ms) each, while the
framework's scaler reads a 32bpp framebuffer of the selected size from
DDR on its own port and the ARM runs the MiSTer main process. Counters
per test: beats moved, cycles the port held the command off with
waitrequest, and the idle read latency. Read back with devmem. The
framebuffer pattern the probe writes was verified pixel by pixel at
four positions for every size, so the write path is proven end to end.

Throughput in MB/s (1 beat = 8 bytes), framebuffer 1024 × 768; the
640 × 480, 1280 × 1024 and 1920 × 1080 runs differ by at most 1 % in every
row, i.e. the scaler's own traffic (75 to 500 MB/s on its port) does
not touch the core's port:

| test | pattern | burst | W | R | W + R | busy | idle read latency |
|---|---|---|---|---|---|---|---|
| 0–3 | write sequential | 8 / 16 / 32 / 64 | 708 / 750 / 772 / 784 | | | < 1 % | |
| 4–7 | read sequential, one burst in flight | 8 / 16 / 32 / 64 | | 275 / 406 / 537 / 645 | | 0 % | 13.3 clk |
| 8–11 | read sequential, 4 bursts in flight | 8 / 16 / 32 / 64 | | 773 / 795 / 796 / 796 | | 0 % | 14 clk |
| 12–15 | alternate write/read bursts | 8 / 16 / 32 / 64 | 274 / 403 / 532 / 568 | same | 547 / 805 / 1065 / 1135 | 0 / 0 / 3 / 26 % | 13–16 clk |
| 16 | write 32 seq + read 32 random | 32 / 32 | 521 | 521 | 1043 | 3 % | 15 clk |
| 17 | write 32 seq + read 8 random | 32 / 8 | 708 | 177 | 885 | 1 % | 17 clk |
| 18 | read 8 random, one in flight | 8 | | 255 | | 0 % | 15 clk |
| 19 | read 32 random, 4 in flight | 32 | | 790 | | 0 % | 15 clk |

Findings:

1. **The port is full duplex.** Writes reach 784 MB/s (98 % of the
   800 MB/s channel) and pipelined reads 796 MB/s, and both run at the
   same time: alternating 32-beat bursts move 1,065 MB/s combined,
   64-beat bursts 1,135 MB/s. The 800 MB/s "peak" of `TIMING.md` §4 was
   per direction, not in total.
2. **Reads are latency-bound unless pipelined.** One burst in flight
   gives 275 MB/s at 8 beats and 645 at 64; four in flight give the
   full rate from 16 beats up. The idle read latency is 13 to 14 clocks
   (130 to 140 ns) from acceptance to the first beat: the HPS bridge is
   fast, and a texture miss costs about 22 clocks for a 64-byte block.
3. **Random addresses cost nothing** at 32-beat bursts (790 MB/s
   pipelined, equal to sequential); 8-beat random reads one at a time
   give 255 MB/s, the same latency bound as sequential.
4. **The scaler and the ARM do not interfere** at any framebuffer size
   up to 1080p; the SDRAM controller behind the bridges has the
   headroom (1 % spread across the four runs).
5. **Write backpressure appears only at 64-beat alternation** (busy
   26 to 28 %); 32-beat bursts see 3 %.

Consequences for the design (`TIMING.md` §4 updated accordingly):

- One port suffices for 1024 × 768 and for 1080p60 (resolve 500 MB/s on
  the write side, bins + textures + vertices ≈ 400 to 500 MB/s on the
  read side, each under 65 % of its direction).
- Bin records stay at the model's 200-byte layout; no triangle-table
  redesign of SPEC §9.4 is needed for bandwidth.
- The DDR arbiter must keep at least four read bursts in flight and
  issue record reads as 32-beat bursts; resolve writes go out as 32-beat
  bursts (64-beat gains 1.5 % and costs 26 % busy).
- A second port stays unnecessary; the framework's `sys/` layer is not
  touched.

Raw outputs: `$PND_WORK/out/probe/probe_*.txt`.
