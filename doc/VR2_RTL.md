# Pinedra GPU SPEC VR2: RTL plan

Started 2026-12-01: the RTL plan and the command-word front end first, a design of our own. Informative, like doc/TIMING.md; the contract is
doc/SPEC_VR2.md, its executable form `model/pinedra/vr2/`. Every block follows doc/TIMING.md's design rules (§2) and
closure workflow (§5): bit-exact in Verilator against the model's traces first, then a timing probe alone at 100 MHz,
then integration.

## 1. The core, front to back

1. **Command processor** (Pinedra's `cmd_proc.sv`): the ring, fences, `SET_FB`, `FRAME_END`, and `VR2_TA_FRAME` (0x09),
   which hands the frame descriptor's address to the front end.
2. **Frame loader** (new): reads the descriptor, then from the register block the dozen registers the spec uses (§4),
   the fog table (128 words) and the palette (1,024 words) into on-chip RAM, and the background plane and the region
   array's first tile from the texture memory's object area.
3. **TA reader** (new): the parameters in 64-bit beats, in bursts, into a FIFO of whole parameters (32 or 64 bytes).
4. **Parameter decoder** (new): list state, global parameters (PCW, ISP/TSP, TSP, TCW, face colours), the 15 vertex
   kinds into one vertex form (x, y, 1/w, u, v as binary32; base and offset colour as ARGB8, float and intensity colours
   converted), sprites, modifier volume triangles, end of list.
5. **Strip assembler** (new): from the third vertex of a strip on, a triangle a vertex, every second one swapped.
6. **Front-end arithmetic** (new): one small binary32 unit, microcoded: the culling area (§6.3), fog at the vertices
   (§6.8), a sprite's fourth corner (§3), clipping to the guard band (§6.4, its slow path); x and y to S14.8.
7. **State translator** (new): ISP/TSP/TCW into Pinedra's state registers and snapshots (depth test and write, blend
   factors, combiner stages 0 and 1, fog, texture configuration with the VR2 formats), a snapshot per distinct state.
8. **Setup** (Pinedra's `rtl/setup/`): a VR2 program set: the offset colour's three class A planes, the W plane as the
   depth; the rest as today.
9. **Binner** (Pinedra's `binner.sv`): four lists a tile (§3, R1).
10. **Tile renderer** (Pinedra's): the background at each tile's start, then the opaque list, punch-through, the opaque
    modifier volumes (a depth-only walk, parity and in-volume bits), the translucent list through the sort buffer
    (PV2); the texture unit with the VR2 formats; resolve and scanout as today.

## 2. Kept, gone, new

| | Blocks |
|---|---|
| Kept as they are | the framework and its video and analog paths, `ddr_arb`, `scanout`, `input_bridge`, the ring, fences and frames in flight, `rec_fetch`, the quad walker and stepper, interpolation and the dividers, the texture cache and its filtering, the combiner, fog, blending, the tile buffer and resolve |
| Kept with changes | the scanout (its own pixel clock, R8), `cmd_proc` (one opcode), setup (a program set), the binner (lists by class), the texture unit's fill path (VR2 formats), the tile buffer's start (background) and depth (1/w) |
| Gone (switch `VR2`) | `vtx_fetch` and the index path, multisampling (measured: 4,567 ALMs and 83 RAM blocks), the second texture stage's own fetch path (stage 1 keeps its combiner for the offset colour) |
| New | frame loader, TA reader, parameter decoder, strip assembler, front-end arithmetic, state translator, sort buffer, volume walk, VR2 texture addressing (twiddled, VQ codebook, palettes, YUV422, mip offsets, flip) |

## 3. Decisions of this plan

To be logged in doc/SPEC_VR2.md as each is built, with the model changed with it where it draws.

| # | Decision | Why |
|---|---|---|
| R1 | Four lists a tile in the binner's table, by class: opaque, punch-through, volumes, translucent; the renderer walks them in that order | The chip draws in that order whatever order the game sends its lists (Crazy Taxi sends opaque, volume, translucent, translucent volume; a game may send punch-through last). 640 x 480 has 300 tiles: 1,200 entries of the table's 2,048. Built 2026-12-19 (section 17): until then the lists were drawn in the order sent, which is the chip's order for Crazy Taxi alone |
| R2 | The front end translates ISP/TSP/TCW into Pinedra's state snapshots. Revised 2026-12-01: the headers go on with their raw words for now; the translation is designed with the renderer's texture state (step 6), which needs fields of its own for the chip's formats anyway | The renderer's interfaces stay as they are. Crazy Taxi has 61 to 406 distinct states a frame |
| R3 | Culling, fog at the vertices, sprites and clipping in one binary32 unit in the front end, microcoded; clipping its slow path | The spec computes them in binary32 from the floats as sent, before x and y become S14.8 |
| R4 | The background as a constant fill at each tile's start when its corners are equal; otherwise through a plane (a spec change, measured first) | Constant in all 28 Crazy Taxi frames. The model's general formula is in double precision, not hardware |
| R5 | Depth as 1/w in the tile word's 24 depth bits: a float of 8 exponent and 16 fraction bits, rounded down | Measured 2026-12-01 in the model, six Crazy Taxi frames (1500, 2700, 4200, 4500, 6300, 8400): 0 to 4 pixels of 307,200 differ, where near-coplanar surfaces meet (largest 76 levels, three pixels). The tile word stays 64 bits; the model takes the same rounding when the tile buffer is built |
| R6 | Modifier volumes: depth-only walks of a volume's triangles, parity and in-volume bits in the stencil's 8 bits; volumes shared with the translucent list applied at the sort buffer's blend | No new per-pixel storage. The shared case (Crazy Taxi's translucent car) is sized after the plain one |
| R7 | One source tree: the VR2 core is Pinedra's sources with the switch `VR2`; the framework side (`fpga/own`) changed with doc/FRAMEWORK_INTERFACE.md | Fixes reach both cores |
| R8 | The analog picture's horizontal size set by the pixel clock: a PLL of its own for the scanout (reconfigured as HDMI's is), so that a line's 640 pixels take less of it and the picture is narrower on a CRT without losing a pixel | Wanted for this core from the start (2026-12-01): the picture's horizontal size on a CRT without losing resolution. Today the GL core narrows the picture in the driver (the visible area, fewer pixels drawn) and its scanout's pixel clock is a fixed quarter or eighth of the core clock (doc/CORE.md §7). The scanout then runs in the pixel clock's domain behind a dual-clock FIFO; the clock is the framework's (fpga/own, with doc/FRAMEWORK_INTERFACE.md). Its cost: a second PLL Reconfig block, about 1,000 ALMs (the HDMI clock's measured 1,032.5, doc/BUDGET.md), for the visible area's 1 % steps (fixed PLL outputs behind a clock switch would be cheaper but give about 3 % steps). This core gets it; the GL core, at 98.5 % of the ALMs with one seed of 16 closing, has no room for it. 2026-12-02: fixed PLL outputs turned out to give two widths only (a clock control block switches between two PLL clocks); chosen then: a second PLL sharing the HDMI PLL's Reconfig block (option C, doc/FRAMEWORK_INTERFACE.md section 8.1): built (`fpga/own/vid_width.sv`, the width at +0x48 [24:20], the clock measured at +0x80) and proven on the device, 1 % steps 100 to 80 %, HDMI's own reprogramming unharmed. The scanout in the video clock's domain is built too (`rtl/vr2/vr2_scanout.sv`: the line's length and its sync scaled with the width so that both keep their time, the time the narrower picture leaves half to each porch, the 640 pixels kept; the fetch on the core clock behind a dual-clock line buffer; `sim/vr2_scanout`: the GL scanout's 54 cases at the full width identical to its reference, 16 more with widths), the framework's measurements in that clock (W19, W20 for main's colour carrier), and HDMI under `vsync_adjust` followed each width's refresh on the device; with the volume walk's thresholds in DSP blocks two seeds of 16 closed (14, 15; 41,370 ALMs, doc/TIMING_LOG.md). Still to come: the picture seen on a CRT, and the setting in Pinedra Collection. 2026-12-19: the OSD's own line did not reach the width; section 20 |
| R9 | The parameters streamed (SPEC_VR2 PV18, 2026-12-02): the descriptor's fill word and render register block; the TA reader reads up to the fill word's count and reads it again (one beat, every 64 clocks, nothing of its own in flight) until bit 31; the frame loader in two phases, the front end's registers and the fog table at the packet, the drawing's registers, palette, background polygon, region tile and the texture memory's address at FRAME_END once the frame before is drawn (the command processor's S_FE_LDB after S_FE_PREV); the volume mode table in two banks by the bin heap's half. A session dropped with a streamed frame open (2026-12-03: Crazy Taxi killed at the end of a run left the reader polling a fill word that never became final, and the next session never started): the command processor's S_DROP tells the reader (abort) to take the count as final, and the decoder starts its parse anew (clear) at every frame's start and once the dropped frame's reader has stopped, so a frame cut between the halves of a 64-byte parameter leaves nothing behind (tb_core_ring +abandon with +fill, +abandon_at=) | The chip's TA takes the parameters while the game sends them; given them whole at STARTRENDER, the front end (about 8 ms of Crazy Taxi's drive frames) ran after it. With the front end and the drawing of two frames overlapping, what the drawing reads must be the frame's own: the palette, background and shadow scale were loaded with the packet while the frame before was drawn, and the mode table written by the front end |

## 4. What it has to carry (Crazy Taxi, the original game, 28 frames)

- Parameters: 0.3 MB a frame at the median, 0.44 MB at most. Lists opened in the order opaque, opaque volume,
  translucent, translucent volume in every frame; no punch-through.
- Triangles: 5,629 a frame at the median, 7,978 at most; strips of 6 vertices on average; volume triangles up to 450;
  sprites up to 91. Vertex kinds: 7 (textured, intensity) in 89 % of the polygons, then 8, 3 and 0.
- Culling (§6.3, in the front end, before setup) drops 41 % of the triangles (54,459 of 132,459 in the 28 frames); 3 %
  need the guard band's clipping, about 140 a frame.
- Clocks: the renderer 0.39 to 1.03 million a frame, the volumes' walks up to 0.70 million more (doc/VR2_VARIANT.md
  section 14). Setup at today's 150 clocks a triangle, of the triangles left after culling and the volumes' triangles:
  at most 0.73 million (frame 2700: 4,566 and 298), 7.3 ms. It overlaps the frame before (SPEC D19) and is never the
  longest stage.
- The front end: one parameter in four clocks reads a 64-bit beat a clock; 0.44 MB is 55,000 clocks (0.55 ms). It must
  hand setup a triangle at least every 20 clocks; it is never the limit.

## 5. Area

**The GL core** (1.5.0, own framework, seed 15 of the 2026-11-30 sweep): 41,307 ALMs (99 %), all 553 RAM blocks and all
112 DSP blocks; the renderer 29,566 ALMs, its texture unit 15,741 (52 DSP blocks), setup 2,417, the command processor
1,395, the vertex fetch 265, the framework about 5,500 (the HDMI PLL's reconfiguration 1,029).

**The VR2 core's starting point** (step 2, 2026-12-01; the macro `VR2`, seeds 1 to 4): the texture unit with one
path, one sample a pixel (the lanes' banks half as wide), no vertex fetch, the front end in: **34,240 to 34,469 ALMs
(82 %), 422 RAM blocks (76 %), 91 DSP blocks (81 %)**, every seed's timing met (the core's clock +0.116 to
+0.547 ns, HDMI +0.136 to +0.321, hold positive). By entity (seed 4): the texture unit 8,552 ALMs (stage 1's
combiner went with its path: stage 1 never samples, so its result is never used), the rest of the renderer 11,011 (the
second sample's tests, walker and stepper parts gone: 2,814 less), the front end 3,994 (decoder 1,877, engine 1,677,
reader 120, loader 228, the adapter to setup 92: the loader's palette and renderer outputs are not connected yet, so
its logic for them is not counted), setup 2,375, the command processor 1,119, the binner 553.

**What is still to come**, by the probes and estimates: the two lanes' sort buffers 2,208 ALMs and 56 RAM blocks (probe
34); the volume walk of four quads 1,000 to 1,500; the texture formats about 1,500 and the palette's and VQ codebook's
RAM; the offset colour (PV8) as an adder in stage 1's place, about 150, not the combiner back; the state translation and
the background about 500; the loader's outputs in use about 300; the blend jobs' factors in the lanes about 300; the CRT
width's PLL with 1 % steps 1,029 (R8). Together about 7,000 to 7,500: **41,200 to 42,000 ALMs, 98 to 100 %**, where a
core that closes at 100 MHz should stay near 93 to 95 %. The RAM blocks: about 480 plus the formats'.

**After the first trims** (2026-12-02, seeds 1 and 2): the decoder's tokens a word a clock, the dividers with stage 0's
coordinates only (the stepper then drops stage 1's planes by itself): **31,980 and 31,987 ALMs (76 %), 416 RAM and 87
DSP blocks**, both seeds met timing (+0.344, +0.640 ns). The dividers 643 and 624 ALMs (1,002 before), the stepper 1,757
(2,426), the texture unit 8,037 (8,552), the decoder 1,748 and the engine 1,494 in place. With what is built since (the
sort buffers 2 x 1,104, the volume walk 3,032) and the rest estimated (formats about 1,500, the offset colour, state
translation, background, the loader's outputs and the lanes' job factors about 1,600, the GL combiner replaced by the
four shading modes about -650, the CRT width's PLL 1,029): about 40,700 ALMs (97 %); with the CRT width in fixed steps
about 39,800 (95 %).

Ways to the room, by what they cost: the decoder's token path narrowed (its output skid alone 516 ALMs and the two exact
colour lanes 470, about -1,000, nothing visible); the CRT width in fixed steps of about 3 % (-900); the volumes on the
existing walker in a depth-only mode instead of a walker of four quads (-1,000 to -1,500; Crazy Taxi's frame 4500 then
15.7 ms by the count instead of 10.5). The first two make about 2,000: 39,200 to 40,000 ALMs, 94 to 95 %.

**With the opaque volumes** (2026-12-02): 42,216 ALMs (101 %, the walk 2,821) did not fit. The combiner under VR2 then
became stage 0 with the shading modes' settings only and stage 1 an adder for the offset colour (-1,436 together, nothing
visible, no clock more), the walk's depth thresholds a stage later (the block read's RAM output had fed them in one
clock, -2.6 ns): **40,973 and 40,985 ALMs (98 %)**, both seeds met timing (doc/TIMING_LOG.md). The walk at half rate
saved only 88 ALMs for 1.25 % more clocks and was dropped. The CRT width's PLL (R8, about 1,000) needs room first: the
decoder's token path narrowed (about -1,000) is next.

## 6. Order of work

**Status** (2026-12-01): step 1's parameter decoder is built (`rtl/vr2/vr2_ta_decode.sv`): bit-exact against the model on
four synthetic streams and Crazy Taxi's 28 frames, 152 MHz alone, 2,974 ALMs, 2 DSP blocks (doc/TIMING_LOG.md, probe 30).
The front-end arithmetic (R3) is a small microcoded engine, its programs written and checked first
(`tools/vr2/fe_ucode.py`, as setup's): a register file of 512 words (the token, constants, scratch, two buffers of eight
clipped vertices), Pinedra's binary32 add, multiply and divide, conversions (S14.8, colour bytes), the fog table, compares
into flags, three sticky bits (beyond the guard band, 1/w not above 0, beyond 2^64: PV16), branches, calls, index
registers over the clip buffers, and an output buffer that a token's own words fill as they load. 1,018 instructions: a
triangle (culling, guard band, 1/w, fog, positions; about 50 clocks), its clipping (Sutherland-Hodgman, the fan), a sprite's
fourth corner, a modifier volume's triangle. Against the model's output at setup's input (render.py's fe_trace): Crazy
Taxi's 28 frames and four synthetic streams, every drawn triangle and volume triangle the same. By its timing estimate
(one instruction a clock in order, results after 8 clocks, a division after 30): at most 0.76 million clocks a frame
(frame 2700, 7.6 ms), beside setup's 7.3 and under the drawing's 10 to 11. Its RTL (`rtl/vr2/vr2_fe_engine.sv`) is built: every output
word the same on all those streams, 133 MHz alone, 1,876 ALMs, 2 DSP blocks, 17 M10K (doc/TIMING_LOG.md, probe 31).
The parameter reader and the frame loader are built (`vr2_ta_reader.sv`, `vr2_frame_loader.sv`, both
through Pinedra's DDR arbiter): the front end runs from memory to setup's input, every word the model's on the 28 frames
and four synthetic streams with random register blocks and texture memory; reader 200 MHz, loader 135 MHz alone (probes
32, 33). Step 1 is done but for the state translation, moved to step 6 (R2).

Step 2's compile is done (§5): the VR2 core's starting point, 82 % of the ALMs with the front end, all four seeds met
timing. Step 3's sort buffer is built alone (`rtl/vr2/vr2_sort_buf.sv`, one a pixel lane): four fragments a pixel {1/w as R5's
24 bits, colour, blend factors}, the farthest of five sent at once as a blend job, two tile buffers of 13 M10K each so
that one is flushed (far first, the pixels left empty) beside the next tile's inserts; inserts one a clock. Against the
model's rule on random streams (`sim/vr2_sort`), probe 34 122.82 MHz alone, 1,104 ALMs, 28 RAM blocks (doc/TIMING_LOG.md).
Its flush walked every pixel of the tile once (a clock a pixel, a clock a held fragment); in the core it walks once per
layer, a clock a pixel (step 7 below).
The blend jobs carry their factors (the state slot that drew a fragment may be gone when it is blended): the lane's
blend takes them from the job (step 7). The model sorts on 1/w at full precision; with R5 in the model (step 7) both
the depth buffer and the sort key take the 24-bit code.

Step 4, the volume walk (`rtl/vr2/vr2_vol_walk.sv`), works and is exact (`sim/vr2_vol`: random tiles and Crazy Taxi's
frame 4500, every pixel the model's rule with depths as R5 codes) but is too large. What the walk really costs, counted
on the captured frames (frame 4500): the model's count (a quad a clock, 20 clocks a triangle) had 0.70 million clocks;
the hardware reads a volume record for every tile it touches (12,831 triangle-tile pairs for 250 triangles), so a span
walk with the next record prepared during the current one comes to 0.42 million with 1 quad a clock, 0.25 with 2, 0.16
with 4 (the RTL measured 0.25 and 0.15), plus the records' memory reads (12 words, two lines: about 0.2 million clocks a
frame however wide the walk, unless volume records are packed into one line). A volume's end costs nothing (applied
lazily), where the model's count had a second pass. The size: probes 35 and 36 (doc/TIMING_LOG.md) measured a first
version far too large; a lean one is estimated at about 3,500 ALMs (4 quads, 16 DSP blocks for the depth compares) or
2,600 (2 quads, 8), not 1,000 to 1,500.
The lean walk of two quads was chosen (2026-12-01). Built and probed (2026-12-02): 3,032 ALMs, 115.74 MHz alone,
5 RAM blocks, no DSP; exact on the random tiles and frame 4500, which it walks in 330,475 clocks (3.3 ms; the frame's
floor about 12 ms). Two ways on if needed: the depth thresholds' shifters as DSP multipliers (8 blocks for about 240
ALMs), and the next record's prep beside the walk (a second copy of the constants the issue and X read, about 430
registers, for about 0.06 million clocks on frame 4500).


1. **The front end** (this step). The model's traces at its output: per frame the triangles at setup's input as the
   model's `Renderer.draw` builds them (list, order, state, flat, three vertices in Pinedra's form), the states and the
   volumes (`tools/vr2/fe_trace.py`). The RTL in `rtl/vr2/`: TA reader, parameter decoder with strips, sprites and
   volumes, front-end arithmetic, state translator; the bench in `sim/vr2_fe/` on the 28 Crazy Taxi frames and
   synthetic parameters; each block probed alone at 100 MHz.
2. **The skeleton compile:** Pinedra with `VR2` (the savers on, `vtx_fetch` out, the front end in, stubs for the new
   renderer parts): the real starting area.
3. **The sort buffer:** RTL and probe early, the largest RAM.
4. **The modifier volumes:** a depth-only walker of four quads a clock, the parity bits; probe. Chosen 2026-12-01: Crazy Taxi's frame 4500 (the car's volume near the camera) from 15.7 to 10.5 ms by the model's count,
   the volumes from 0.70 to 0.18 million clocks.
5. **The faster setup** only if a game needs it: counting the triangles left after culling, setup takes Crazy Taxi at
   most 7.3 ms a frame (frame 2700), under the drawing; with the volumes walked fast the heaviest frames are the drawing
   of 5100 (10.8 ms by the count) and 4500 (10.5). A first count that left culling out had setup at 12.0 ms.
6. **The texture formats** in the texture unit's fill path. What Crazy Taxi draws with (six frames, the model):
   VQ RGB565 with mip levels and bilinear filtering 42 to 79 % of the textured pixels, plain RGB565 7 to 49 %, some
   ARGB4444 and ARGB1555, VQ ARGB4444 and 8-bit palettes (11 % of frame 4500, point sampled); 33 to 53 VQ codebooks a
   frame and 96 to 215 texture changes along the drawing order, more per tile. The parts:
   - **6a, addresses:** under `VR2` the tap units address the chip's layouts instead of Pinedra's blocks: twiddled
     (square runs of the shorter side, bits interleaved) or in rows (the width, or TEXT_CONTROL's stride), 16, 8 and 4
     bits a texel (the 4-bit texel's nibble beside the cache in the pass's payload).
   - **6b, decoding:** the format code is the TCW's (0 ARGB1555, 1 RGB565, 2 ARGB4444, 3 YUV422 (a texel pair shares
     a 64-bit word), 4 bump map (grey), 5 and 6 palettes, each decoder's palette RAM 1,024 entries of ARGB8888 written by
     the frame loader).
   - **6c, VQ in the fill path:** the taps and decoders see a VQ texture as a plain twiddled 16-bit texture in a
     virtual window (an index byte stands for its 2 x 2 block's eight bytes, so a level's virtual base is eight times
     its index data's address); a cache miss there reads the line's eight index bytes (one beat), then the eight
     codebook entries they name (eight single beats), and fills the line with the 32 texels. No codebook RAM, nothing
     to load when the texture changes, the memory traffic of an uncompressed texture. The window's spare address bits
     carry part of the codebook's address: two VQ textures sharing their index data with different codebooks could
     still share lines (a decision for the spec when built). Built (2026-12-02): the cache's layouts (`tex_cache.sv`
     under VR2), the taps (`rtl/vr2/vr2_tex_tap.sv`), the decoder (`tex_decode.sv` under VR2) and the VQ fill
     (`rtl/vr2/vr2_vq_fill.sv`: the cache's reads in order, the VQ lines' index words read ahead, each line's data reads
     in the cache's order, a tag a command for where its beats go), each against the model or by the content of every
     beat (`sim/tex_cache` make vr2, `sim/vr2_tap`, `sim/vr2_dec`, `sim/vr2_vq`). A VQ line costs nine single-beat reads
     where a real line takes one burst: how the DDR controller takes them is to be measured on the device; a small
     cache of codebook entries inside the VQ fill is the remedy if needed. The codebook's state slot comes with each
     fill (the cache carries the missing pair's slot).
   - **6d, the state translation (R2):** a header's ISP/TSP/TCW into the renderer's state: depth test and write, blend
     factors, the texture slot's size, format, layout, wrap, filters, D adjust as the level bias, the level bases (the
     chip's mip offsets; VQ's virtual ones), and the shading mode. Built (2026-12-02): `rtl/vr2/vr2_state.sv` (inside
     `vr2_to_setup`) gives a header that differs from the one before in what the drawing reads a snapshot of its own in
     the frame's state table, written on the frame loader's DDR port (master 8, idle once the frame is loaded); the
     indices count down from 4,095, the command processor's count up from 0 (2,048 a frame at most; Crazy Taxi's 28
     frames 4 to 637). The snapshot holds Pinedra's registers (depth, alpha test, blending by the list; the combiner, mode 5,
     with the shading mode's settings, the model's own; a texel's alpha ignored as the constant's 255 in its place) and
     stage 0's descriptor in VR2's layout: word 0 the TCW, word 1 Pinedra's fields with the format code the TCW's and
     {VQ, layout} in bits 31-28, word 2 the palette base and the texels a row, word 3 the D adjust as the level bias.
     The renderer makes the level bases from the TCW by the chip's mip offsets (`vr2_level.svh`: 16 bits a texel at 3 +
     the smaller squares, VQ index data after the codebook at 1 + the smaller half-sides squared, as the virtual
     window's address), and holds each slot's layout, row, palette base and codebook for the texture unit
     (`tex_unit.sv` under VR2: `vr2_tex_tap`, the VR2 decoders with the palette the frame loader writes, the VQ fill on
     the cache's port). Each vertex word carries its triangle's snapshot index and texturing to setup; "use alpha" off
     makes the vertex colours' alpha 255. Benches: `sim/vr2_state` (3 x 3,000 headers against the model: the lists'
     depth, alpha test and blending, the shading modes on random colours, the texture's fields, level selection
     against `native_levels`, every level's address; six planted faults caught), `sim/vr2_fe` (the snapshot writes on
     the loader's port, each setup word's index, texturing and alpha). Fog (PV4) and the offset colour (6f) are not
     set yet.
   - **6e, the combiner:** the four shading modes (REPLACE, MODULATE, INTERPOLATE by texel alpha, MODULATE both) and the
     offset colour's ADD in stage 1, in place of the GL combiner's general stages. Since 6d the GL combiner runs the shading modes with the model's settings;
     what is left here is whether a smaller combiner saves area, and stage 1's ADD with 6f.
   - **6f, the offset colour:** three more class A planes in setup's VR2 program set and the stepper. Built
     (2026-12-02): setup's VR2 program set (`setup_ucode.py` build_graph_vr2, `setup_ucode_vr2.hex`; variant bits
     stage 0 and the offset colour) makes the colours and the offset colour's r, g, b class A planes (screen-linear,
     PV3), the offset colour's in stage 1's place (record words 36 to 44), and no Z plane; the stepper keeps them as
     class A; the offset colour leaves it as bytes, waits beside the divider and rides in the pixel row's stage-1 s
     field into combiner stage 1, ADD(previous, offset) / REPLACE(previous), set by the translator for PCW bit 2. The
     record reader, the renderer and the binner take the longer records (45 words). PV3 was first decided for the
     PowerVR2's perspective-correct colours and built that way (commit 1974a33: every saved frame bit-exact), but the
     core needed 42,205 of the 41,910 ALMs before the volumes and the CRT width's PLL; screen-linear colours were chosen then (option 1 of three, 2026-12-02).
7. **The whole core in Verilator** on the 28 frames against the model, every pixel; then on the device, captured frames
   replayed through the ring from the ARM, pictures against Flycast's. The counts above are floors (no texture cache
   misses, state changes or memory contention); on gibletto's games the GL core took 1.6 to 1.7 times its floors.
   **Status** (2026-12-02): `sim/vr2_core` runs a saved Crazy Taxi frame through the whole core in `tb_core_ring`
   (the memory image of the TA's parameters, registers and texture memory; the ring SET_FB, VR2_TA_FRAME, FRAME_END,
   FENCE) and compares every pixel with the model's picture (`gen.py`; the model without volumes and offset colour,
   which the core does not draw yet; `diffmap.py` maps differences). Built for it: depth as R5's code from the W plane
   (PV17, the model with it); every tile starting from the background, a tile without records too (the record reader
   gives every tile); the translucent list through a sort buffer per lane (a fragment that passes its depth test leaves
   the lane for its sort buffer through a queue that holds the lane's front when it fills; the sort buffer's blend jobs
   go back into the lane ahead of the pixels, with their factors, no tests and no depth write; a buffer is flushed
   when its tile has ended, its fragments are all in (no pixel of it in flight, none queued, the last insert landed, and
   the end's few clocks for late records as the resolve waits them) and no other flush runs; its resolve waits for the
   flush and for its jobs to be written); table fog from the translator (FOG, FOG_COLOR; table 2 in the fog unit).
   All 35 saved frames (300 to 10500, Crazy Taxi's 28 and seven more) bit-exact, every pixel. The frames take 0.26 to
   2.15 million clocks; 1800, 5400 and 5700 go past a 60 Hz frame (16.8, 21.5, 17.6 ms; 1.12, 1.34, 1.75 million
   before the sort buffers): a tile's flush walks its 512 pixels a lane before the tile can be resolved. The plan's
   remedy is next to it: the flush walked by the resolve itself, a pixel's held fragments blended as it is read.
   Measured since (2026-12-02, `+prof` with the VR2 lane counters): the time was not the walk but the lanes. The flush
   sent a pixel's held fragments one after another, and every job but a pixel's first waited at the lane's front for
   the one before to leave its pipeline (frame 5400: 665,000 clocks a lane, a quarter of the frame, for 199,000 jobs,
   all but 800 the flush's). The flush now walks the tile once per layer (the most fragments a pixel of the buffer
   holds; none: no walk), the k-th walk sending each pixel's k-th fragment, so a pixel's jobs come a walk apart:
   all 35 frames bit-exact, 5.6 % fewer clocks over them (5400 -26.5 %, 1800 -23 %, 3000 -18 %, 9900 -11 %).
   Volume triangles go through setup as records of their own kind (2: the volume's number and open bit in the
   header), numbered from the volume headers the engine now passes on; the renderer prepares and skips them until the
   walk takes them.
   The volumes in the core (7d, next): the engine's VDRAW triangles (three corners' x, y, 1/w) become volume records
   (setup's W plane and edges only, a record kind of its own carrying the volume's number, open bit and instruction);
   the binner puts them in the tile lists in the order sent (Crazy Taxi sends the opaque volume list between the opaque
   and translucent lists; R1's list classes for games that do not: built 2026-12-19, section 17); the sequencer hands a tile's volume records to
   `vr2_vol_walk` (record_prep with the tile's first column) instead of the stepper, after the tile's opaque and
   punch-through pixels are written (the walk reads their depths); the walk's depth port reads the depth copy (two
   quads a block: its read widened to eight pixels); the frame's volume modes from the volume headers (a table written
   by the front end); the shadow bit (PCW bit 7) of the surface on top kept per pixel in the stencil's bits (R6); at the
   resolve each pixel in a volume and under a shadowed surface scaled by FPU_SHAD_SCALE; the translucent fragments,
   when the region array shares the volumes, scaled at the sort buffer's blend by their own depth's in-volume bit (a
   second read of the walk's state at the flush).
   **Built** (2026-12-02, the opaque volumes): the translator writes the surface's Shadow bit (PCW bit 7) into the
   stencil's bit 0 wherever an opaque or punch-through polygon is drawn (ALWAYS, REPLACE on pass, write mask 1); a
   tile's volume records (kind 2) are prepared from the tile's first column and handed to `vr2_vol_walk` once the
   tile's pixels are all in (five clocks after, the depth copy three behind the lanes); the walk reads the depth copy
   a 4 x 2 block at a time (an entry of another tile as the start depth); when the record after the tile's volumes
   (or the tile's end) comes, the walk done, a shading pass reads each block's in-volume bits and sends every pixel
   in a volume a shading job through its lane (after the sort buffer's jobs, before the pixels): where the stencil's
   bit 0 is set, r, g, b become (c k + 128) >> 8 with FPU_SHAD_SCALE's k, alpha kept; in two-volume mode nothing.
   The translucent list comes after the pass, so its blends (overflow or flush) find the surface shaded, as the
   model's. All 35 saved frames bit-exact against the model with the volumes (frame 4500's shadows change 11,505
   pixels); the volumes add about 16,000 clocks to frame 4500. The heaviest frame, 9900, takes 1.89 million clocks.
   The order the model keeps (render.py: the opaque and punch-through surface shaded by the volumes before the
   translucent list blends over it) asks for the shading before a pixel's first translucent blend: a blend job (an
   overflow's at insert, or the flush's) first scales its pixel's colour when the pixel is in a volume under a shadowed
   surface and clears the stencil's shadow bit; the resolve scales the pixels still marked. The walk of a tile must
   have ended before its first translucent record is loaded. The shared case (each translucent fragment against the
   volumes at its own depth, Crazy Taxi's translucent cars) is left out (PV11, 2026-12-02, after a side by side comparison of frames 4500 and 8400: 325 and 180 pixels); a second walk of the volumes against the sort
   buffer's held depths at the tile's end would add it when there is room.
   **On the device** (2026-12-02): the 35 frames replayed through the ring from the ARM (`gen.py` with
   `PND_VR2_DEV=1`, `tools/core/pack_ring_frame.py`, `tools/core/run_ring.py`), every pixel the model's; 0.22 to 2.08
   million clocks a frame, 30 of the 35 within a 60 Hz frame (over it: 5700 20.8 ms, 8700 19.8, 5400 18.9, 7800 and 1200
   16.8). A hang on the way: the parameter reader went on at the frame loader's done of the frame before (it fell a
   clock after the reader looked), so from a session's second frame the parameters were read while the registers loaded,
   and the setup feeder's snapshot writes came beside the loader's reads on DDR master 8, a read and a write in the same
   clock: the device's port takes one of them and the tag queue waits for the other's beats (the bench's memory served
   both). One to four sessions of three frames, then a frame that never ended. The loader's done now falls at
   VR2_TA_FRAME; 45 sessions (135 frames) without a hang, all bit-exact. The arbiter's bench check: no master asks for a
   read and a write at once. For a device's look at a frame that does not end: the command processor's, the renderer's
   and the front end's states at +0x2020 and +0x2028 at every refresh (doc/CORE.md, `tools/vr2/dbg_words.py`).
8. **The port side:** Crazy Taxi's runtime hands its parameters to the core (local), the CPU's time on the device.
   **Status** (2026-12-02): Crazy Taxi's port (the ARM build) runs with the core as
   its PowerVR, in place of the port's software TA and renderer, through the driver's device layer
   (`driver/src/dev.c`). The core has what the chip has: the console's 64-bit texture window (0xA4000000, where the
   game's code, DMA and store queues write) is the core's own memory (the driver's write-combined mapping of it moved
   there with mremap); the 32-bit path's structures the core reads (the background polygon and the region array's first
   tile, which Kamui writes into the port's separate 32-bit window) are put at their places in it; the TA's bytes as the
   game sends them go into an area per TA buffer; at STARTRENDER the register block and a descriptor, then SET_FB,
   VR2_TA_FRAME, FRAME_END and FENCE (three framebuffers in turn); the render's end interrupts are raised when the
   core's fence for the frame passes (the runtime's 4 kHz tick), not 100 us after STARTRENDER as the port's model did.
   Two fixes in the port's TA registers: TA_ITP_CURRENT starts at TA_ISP_BASE (0x128; the port took 0x124, TA_OL_BASE)
   and is not advanced, as in Flycast and MAME (neither models what the chip's TA stores for a parameter). Advanced by
   the bytes taken in from the object lists' base, it had put Kamui's background polygon (written after that pointer)
   past the parameter area into textures, the upper half of the font's VQ codebook ("PRESS START BUTTON" with a red
   outline and blue specks; Flycast's pictures of the original disc and the model's of its dumps are clean); now it is
   at the parameter area's start, the TA's working space, as in the emulators. Live frames saved by the runtime and
   drawn by the model: every pixel the same (`tools/vr2/shot_check.py`), the text as Flycast's. The demo drive at 1000
   MHz: 21 to 29 fps, the game thread 30 to 33 ms a frame (as without vertex parsing); the runtime's own part 0.03 ms a
   frame besides the copy of the parameters (350 to 500 KB); the core 8 to 17 ms on the drive's frames. Renders into a
   texture are not drawn (none in the attract mode).
   The CPU side made faster without changing what the game computes (the port's patches): calls through
   pointers to console addresses resolved from the function table instead of a fault (about 900 a frame, 4 us each), C
   for the one function the original enters in the middle (0x0C0784A0, interpreted until then), the 4 kHz tick
   signalled to the game thread only when it has something to do (a signal costs 10 us on the A9, a clock read 1.3),
   the TA parse left alone for the vertices the core takes. The drive's work on the game thread from about 25 to 15 ms
   a frame; the drive at 30 to 39 fps (from 21 to 29). What now holds it (the runtime's timeline): the game and the
   core take turns. STARTRENDER every 26 to 34 ms; the core's end 18 to 28 ms after it (its front end, about 8 ms, then
   the renderer, 8 to 17), the next STARTRENDER 5 to 12 ms after that, the core idle before every one. The chip's TA
   takes the parameters while the game sends them, so after STARTRENDER only the drawing is left; here the front end
   starts at STARTRENDER, because the runtime hands the core the frame's parameters whole.
   **Streamed** (R9, 2026-12-03): the runtime opens the frame at the list init (the front end's register block, a
   descriptor with its fill word, VR2_TA_FRAME on the ring at once), sets the fill word every 16 KB of parameters (the
   write-combined stores drained first), and at STARTRENDER writes the render's register block and the object area,
   sets the fill word final and sends SET_FB, FRAME_END and FENCE. In the bench (`gen.py` with PND_VR2_STREAM=1 and
   PND_VR2_REGSB=1, `tb_core_ring +fill=`): frames 4500 and 1500 bit-exact streamed, with a render block of its own
   (its shadow scale in the picture); frame 4500's parameters arriving over 0.7 million clocks, its fence 2.07 million
   clocks after the last of them (2.75 million from the packet when handed over whole).
   **Where the renderer's time goes** (2026-12-03, `tb_core_ring +prof`, Crazy Taxi's heavy frames; `+hdrdump=` logs each
   record header's snapshot and each record read with its tile, for the analyses below):

   | Frame | renderer clocks | pixel rows out | walker on empty quads | record fetch idle | snapshots | prep |
   |---|---:|---:|---:|---:|---:|---:|
   | 2700 | 0.93 M | 40 % | 14 % | 22 % | 6 % | 10 % |
   | 4500 | 1.70 M | 32 % | 25 % | 15 % | 16 % | 5 % |
   | 5400 | 2.07 M | 42 % | 13 % | 21 % | 4 % | 9 % |
   | 8700 | 2.21 M | 23 % | 22 % | 28 % | 13 % | 11 % |

   The DDR port's read side is about 80 % busy while the heavy frames draw (4500: 1.36 million read beats in 1.70
   million clocks), records most of it: each record is read once per tile it touches, 5.3 times on average, 46 beats a
   read. What the measurements say about the levers:
   - *Records kept on chip:* the record reads replayed through a cache of records: kept from the tile before, 70 to 75 %
     of the record beats saved, with the row above too 81 to 85 %; but a busy tile has 429 to 728 records (about 250 KB),
     and an LRU cache of 16 / 32 / 64 KB saves 10-38 / 20-43 / 60-70 %. 32 block RAMs are free (521 of 553 used, 52 % of
     their bits), about 40 KB.
   - *Records packed:* 48 significant bits a coefficient in 64-bit words (CORE.md §3.2's "first lever"); with the
     colour planes narrower, a VR2 record of 6 lines would take about 4, a third fewer record beats. The record format
     is the GL core's too (setup, binner, record reader, sequencer).
   - *Empty quad rows skipped:* a row of quads inside the record's box and the tile but outside the triangle is empty
     exactly when one edge is negative at both of its ends (the triangle's row is one interval); such rows are 150,000 of
     frame 4500's quads (9 % of its renderer), 145,000 of 8700's. The stepper steps its planes quad by quad and has to
     take a jump instead.
   - *A triangle's tiles tested:* more than half of the record visits drew nothing (2700: 2,966 of 5,727; 4500:
     10,289 of 16,965; 5400: 4,649 of 10,976; 8700: 10,183 of 17,687), the binner listing a record in every tile of its
     box. **Built** (2026-12-03, VR2): the binner lists a triangle record only in the tiles where one of its edges is
     not negative over the whole tile (each edge's largest value over the tile: its value at the tile's corner plus
     8192 times the rising slopes, as the walker's quad bound; formed while the record streams, stepped a tile and a
     row at a time; in units of 8192 in 41 bits, the box walked in serpentine order, one adder an edge: the first
     version, 52 bits with a row register, did not fit the device). The 35 saved frames bit-exact; the renderer 8.5 % fewer clocks over them (4500 -22.8 %, 5700 -20 %,
     9300 -18 %, 8700 -16 %), the whole frames 5.4 %; renderers over a 60 Hz frame from seven to three (5400, 5700,
     8700). Frame 4500: tile references 18,882 to 10,038, record beats 999,524 to 518,460, snapshot waits 277,000 to
     97,000 clocks; the texture unit's credit stalls now 146,000 (99,000). The GL core's binner is the same file; the
     test is in VR2 builds only.
   - *Snapshots:* the front end gives a header a new snapshot whenever it differs from the one before, so the same few
     states come back under new indices (frame 4500: 340 indices, 134 distinct snapshots). With the indices shared and
     the four slots kept by last use, the loads would drop by 77 % in frame 2700 but only 10 to 19 % in 4500, 5400 and
     8700 (8 slots: 34 to 40 %); the textures change from record to record within a tile.

PV3 (colours) is decided: screen-linear (2026-12-02, after perspective-correct colours were built and did not fit). PV4 (fog at the vertices) stands as the spec has it; Crazy Taxi's table fog matches the model with it.

## 7. Fields (2026-12-08)

SPEC_VR2 §6.13 (PV19): a frame drawn as one field of 240 lines. On 2026-12-08, with Crazy Taxi's CPU side at 60 frames a second and its busy scenes at the core's 45, the core's work was taken up again, the fields first.

**In the core:** the descriptor's field word (its fourth beat, which the reader already read: `vr2_ta_reader.sv`
`field`); the corners' y where they go to setup (`vr2_to_setup.sv`: a shift and a 26-bit increment); the scanout's
field for the runtime (`vr2_scanout.sv` `taken_il`, `taken_odd`; written at +0x2038 by the input bridge at every
take, doc/CORE.md). The framebuffer is `SET_FB`'s 640 x 240; the binner, the renderer and the scanout take that size as
any other, and the scanout in an interlaced mode shows a 240-line framebuffer's lines in whichever field it scans.
Checked in the whole-core bench (sim/vr2_core, `PND_VR2_FIELD=0|1`): the 35 saved Crazy Taxi frames as both fields
against the model.

**What a field costs.** The drawing: 0.60 of the whole frame's clocks, the heaviest of the 35 frames 12.4 ms. The front
end is the whole frame's (every corner is still read, set up and binned): 8 to 12 ms for a busy frame, so a field
handed over whole at `STARTRENDER` would take over 20 ms from there. The parameters therefore stay streamed (PV18),
the front end running while the game sends them, and only the drawing is left after `STARTRENDER`.

**Which field** (the runtime's part, the port's `pnd_vr2.c`). The front end needs the field word with the packet,
at the frame's list init. Kamui's frame: at a vertical blank its handler starts the render of the frame just sent and
inits the lists of the next one; that one is sent during the refresh, its render started at the next blank, drawn
within the refresh after it (a field's drawing fits), and shown from the blank after that. So a frame whose lists are
inited at the blank that begins field k is shown in field k + 2, which has field k's lines: the frame is drawn as the
field that begins at its list init. For that the runtime's vertical blank has to be the screen's: the port's timer
gives way to the scanout's takes (+0x2038's count), and the field word's bit 1 is the word's bit 17 as it stands at
the list init.

**A late frame.** A frame that misses its blank (the game late, or the drawing over a refresh) is shown one field
later, on the other field's lines: half a line off for that refresh, and the frame before it stays a field longer,
equally off. With the game at one frame a refresh that is rare. Drawing a frame again as its other field at every
blank it stays (what the Naomi core does, and the first choice considered on 2026-12-07) would
need the front end again, 8 to 12 ms a busy frame, while it is already at the next frame's parameters: not built. A
game that runs at 30 frames a second by its own choice should be drawn in whole frames (the runtime's choice per
frame: the scanout shows either).

**On the device** (2026-12-08; seed 108 of the sweep below as a test core, Crazy Taxi's Dreamcast port (build 20) with
`PND_VR2_FIELD=2`, 1000 MHz, the render waited for, the drive's first 80 s): 59.7 frames a second, 59.5 in the busy last
two fifths, against 45.5 and 38.0 in whole frames on the same core. Of the screen's 7,550 fields 7,475 showed a new
frame on its own lines, 24 a new frame on the other field's, 51 a frame that stayed. Four live fields with their
parameters saved (`tools/vr2/shot_check.py`, frames 2000, 3500, 4200, 5000): every pixel the model's, in the field the
port named. Nobody has looked at a CRT yet.

**The compile** (2026-12-08, `VR2 VR2_NO_TILETEST`, seeds 101 to 108): seven fit and miss the core clock by 0.541 to
1.412 ns, one does not fit; 41,303 to 41,420 ALMs. Seed 108: five paths over (0.577, 0.488, 0.333, 0.247, 0.226 ns:
the renderer's plane steps, the coverage box, a texture line buffer), none in the fields' logic. Seeds 109 to 124
started the same day.

**Progressive screens** (the analog output at 31 kHz, HDMI; asked for on 2026-12-08, with no 15 kHz screen at hand: both, bob and weave, switchable). A progressive screen shows every line each refresh, so a field's
240 lines alone are each shown twice, and two fields shown so in turn stand a line apart from where they belong. Both
ways of showing fields there start from one framebuffer of 480 lines into which each field is drawn on its own lines:
rows of 4096 bytes, an address that is a multiple of 8192, the even field's `SET_FB` at that address and the odd
field's 4096 above it, both 640 x 240 with rows of 8192 bytes. The renderer needs nothing for that; `SET_FB`'s address
carries two flags in its lowest bits, which no address uses:

- **Bit 0, weave:** when the field is drawn, the core hands the screens the whole framebuffer (the address without
  the odd field's row, 480 lines, rows of 4096 bytes: `core_top.sv`), which then holds the two newest fields on their
  lines. Nothing in the screens' paths. A still picture has all 480 lines; what moves shows the two fields' moments
  line by line. The field being drawn is written into the framebuffer on screen (the core's rule against that goes by
  the address, which the flags make different), so during its refresh its lines can be the field before last below
  where the renderer has come.
- **Bits 0 and 1, bob:** the address the screens get keeps bit 0 and has bit 1 for the odd lines' field; with bit 0
  each screen reads a line from the nearest line of that field at or above it (`bob_row` in `vr2_scanout.sv` and, in
  VR2 builds, `fpga/own/vid_fetch.sv`): each of the newest field's lines twice, the odd field a line lower than the
  even one. The picture stands still, every refresh is one moment, and a detail one line high is there every other
  refresh. The field's lines are shown only once it is drawn (the flags change with the frame's publication).

The fields go by turns (the frame's number), since no field of the screen's is to be met. In the port:
`PND_VR2_SHOW=weave|bob` and the word in `/tmp/pnd_vr2_show` while it runs (the port's `pnd_vr2.c`). Checked in
the bench (`PND_VR2_WEAVE=1|2` with `PND_VR2_FIELD`): the field's pixels on its lines, and the framebuffer the screens
get (22000000, 640 x 480, 4096 bytes a row; with bob 22000001 and 22000003). The screens' reading for bob is not in a
bench.

## 8. The renderer's time (2026-12-08)

With the fields at 60 frames a second and no seed clean yet, speed came before a clean seed. A profile of the whole-core bench (`+prof`, sim/core_ring/tb_core_ring.sv)
on Crazy Taxi's frame 8700 said where the renderer's 2.04 million clocks went, and each step below was taken from what
the profile then showed. Every step leaves the 35 saved frames as they were, whole and as both fields, pixel for pixel.

| Step | 35 frames whole, clocks | as fields | frame 8700 whole / field |
|---|---|---|---|
| before (the core of §7, no tile test) | 42.34 M | 25.50 M | 2,038,399 / 1,245,653 |
| the packed record, read to the word | 37.73 M | 21.98 M | 1,726,544 / 1,020,319 |
| the binner's tile test back in | 35.25 M | 20.65 M | 1,511,125 / 904,219 |
| a volume triangle's record short, the quads' bound at the pixel centers | | | 1,421,797 / 847,004 |
| a volume triangle handed over from its first edge | 33.46 M | 19.52 M | 1,390,537 / 826,609 |
| a row's start going along with its left quads | 33.18 M | 19.43 M | 1,338,635 / 807,821 |

Whole frames: 21.6 % fewer clocks, the mean frame 12.1 to 9.5 ms, the longest 21.9 to 16.1 ms (frame 5400; six frames
were over a refresh, none is). Fields: 23.8 % fewer, the mean 7.3 to 5.6 ms, the longest 12.4 to 9.2 ms.

**The packed record** (doc/CORE.md §3.4). A record is read again for every tile that lists it, 46 beats of the memory
port for a textured triangle with an offset colour, 1.40 million beats in frame 8700 against 96,000 of textures. The
port gives a beat a clock, so the stream, not its latency, held the renderer (a memory answering in one clock instead
of 14 changed 1.7 %). The colours' planes need 30 and 26 bits where they had three 64-bit words, the Z plane's three
words were never used, and whole lines were read where the record ended earlier: 33 beats now.

**The tile test** (`rtl/core/binner.sv`, built on 2026-12-03 and left out of the device builds for its area): with
the packed record it is worth another 6 to 7 % of all frames, 12 % of frame 8700.

**Modifier volumes.** Crazy Taxi's shadows are volumes of many triangles, and in the drive's frames 40 to 78 % of all
tile references are volume triangles (13,029 of 22,347 in frame 8700, in 142 tiles). Each was read and prepared as
a whole triangle and then waited for `record_prep`'s end before the volume walk was offered it. Now its record ends
with the W plane (12 words, a setup program of its own), and the walk takes it from its first edge's start value on,
an edge a clock as `record_prep` stores them, the W plane's value when it has come (`vr2_vol_walk.sv`: `r_p` with the
prep's last clock; `tile_renderer.sv` S_REC_LOAD; `record_prep.sv` `e0_valid`).

**The walker** (`rtl/raster/quad_coverage.sv`, VR2 builds). The bound that lets a quad leave in one clock is the
largest edge value over its four pixel centers, no longer over its area (52,000 of frame 8700's 309,000 evaluated quads
had no sample inside; 40,000 fewer are evaluated). And a row's quads left of the triangle are not walked again in the
rows below when an edge that holds them out cannot come back (dEdy <= 0): while a row's quads are all of that kind, the
row's start goes along with the walk, and the stepper's row values with it (`out_anc`, the stepper's `q_anc`): 177,000
quads left of their triangles in frame 8700, 67,000 after. For that the walker and the stepper step a value with one
adder (the row's start plus a row's step at a row's end, else the quad's plus a column's) where they had two and a
choice behind them, and the sum is the row's as well where the row's start moves.

**On the device** (2026-12-08, the dev card, Crazy Taxi's Dreamcast port (build 24), 1000 MHz, the drive's first 80 s, the
render waited for). The core of §7 (seed 102 of its sweep): fields shown bob 59.7 frames a second (59.6 in the busy
last two fifths), whole frames 47.8 (40.9). The first new core that fit (no tile test, the row's start in its first
form; seed 212, 1.42 ns short of the core clock, a test core): bob 59.8 (59.9), whole frames 54.6 (48.9). With the
tile test (seed 245 of the `rgd` form, 0.283 ns short at −40 °C): bob 59.9 (59.9), whole frames 58.2 (57.3). Live
frames with their parameters saved (`tools/vr2/shot_check.py`), on both cores: whole frames 2000, 3500 and 4200 and
fields 2000, 3500, 4200 and 5000, every pixel the model's.

**Measured and not built.**
- The record reader on a memory port of its own (the audio's port, the audio moved to the core's): 12 % of frame 8700
  with the old record, 5 % (whole) and 7 % (field) with the packed one and the tile test. Not worth the framework's
  change now.
- The record's end a clock earlier (S_REC_END with the last group's clock): nothing, the load waits for
  `record_prep` either way.
- Steps of four quads through a row's left part: 6 %, but the stepper's planes would need a second step width in their
  adders, which are the core clock's worst paths.

**What a frame's clocks are now** (frame 8700 whole, 1.34 million): the stepper's rows 513,000 (two pixels a clock),
the walk 207,000 (quads outside the triangle 97,000), the wait for records 203,000 (their own clocks 132,000, the
stream 71,000), volume triangles before the walk takes them 226,000 (the tile's pixels still on their way to the depth
buffer 87,000, the walk busy with the triangle before 64,000, the prep and hand-over 59,000, the walk's sweeps
16,000), state changes 94,000, the lanes' queues full 43,000. The pixels on their way are real work: often the lanes
blend the tile before's sorted layers, a fragment a clock, while this tile's opaque pixels queue behind them. The
front end takes 10.6 ms for that frame (setup's programs 5.3 ms: 3,925 triangles of 92 to 136 clocks) and runs
beside the frame before's drawing; the bench draws one frame alone, so what the two cost each other on the memory
port is not in these numbers.

**Area.** The first compile of the packed record did not fit by 7,500 ALMs: Quartus 17 did not take setup's record
memory, written by bytes, as a RAM (16,384 registers); it is two memories of half words now. The second missed by 11
LABs without the tile test and 22 with it (41,570 and 41,705 ALMs; the core of §7 fits with 41,438). Found on the
way: the record reader's three small FIFOs (`rec_fetch.sv` `u_cq`, `u_tq`, `u_sr`) were 704 registers, their "MLAB"
refused for a read during a write that a `sync_fifo` never does ("MLAB, no_rw_check" now: 606 registers and 233 LUTs
fewer). The third compile fit without the tile test and missed by 4 to 27 LABs with it: the row's start had first
been a copy of the stepper's values into its row registers a clock after the quad, 1,200 LUTs in `quad_planes` by the
synthesis report; the one-adder form above replaced it.

**Timing of the new logic.** The first seed that fit (no tile test, seed 212: 41,456 ALMs) missed the core clock by
1.42 ns, and 36 of its 80 worst paths were this work's: the planes' slopes written into their registers beside the
stepper from the record's group register and one copy (27 paths, to 1.42 ns), where the GL core has a copy for each
group of four planes (`rg_p1`, `rg_p2`), and the walker's row bound as a sum of a sum in one clock (9 paths, to 0.52
ns). A stage more from a copy of the group (`rgd`) left both stages 0.9 ns short in one sweep and passing in another;
the copies a group of planes are back (64 bits each now, every plane's slice fixed), and the walker's two bounds are
each one sum of three terms (`quad_coverage.sv` `n_fb`, `n_cmh`). The best seed of the `rgd` form with the tile test
(seed 245, 41,414 ALMs) met the core clock at 100 °C and missed it at −40 °C by 0.283 ns in one place, the scanout's
next line (`vr2_scanout.sv` `syb`: an add, a compare, an add, a compare and a choice in one clock); its first add and
compare are now registered a state earlier (`sy1_r`; sim/vr2_scanout's 70 cases pass), and a binner path of the GL
core's 0.012 ns short was left as it is. HDMI and hold met.

## 9. Faster clocks (2026-12-08)

With whole frames at 58 frames a second (section 8), the question was whether the core could run faster than it is timed for, with a switch: one core with 100, 109, 120, 133 and 150 MHz, and whether room could be found by leaving out what the GL core has and VR2 does not use.

**The trial** (the tree of commit d3fe023, the core PLL's output at 120, 133.3 or 150 MHz, the timing analysis told it
was 100 MHz: `create_clock` over the derived clock, so that the fitter builds what it builds for 100; with the PLL
honestly at 125 or 133 MHz the fitter, asked for more, made a design that did not route). At 120 MHz, seed 258 (0.444
ns short of 100 MHz at 100 °C), on the dev card with the framework on the same 120 MHz: live frames 2000, 3500, 4200
and 5000, whole and as fields, every pixel the model's; Crazy Taxi's drive (the Dreamcast port's build 24, 1000 MHz, the first 80 s):
whole frames 59.7 frames a second, 59.8 in the busy last two fifths (47.8 and 40.9 at 100 MHz on the core of section 8);
bob 59.8. Whole frames at 60 come from 120 MHz.

**One core, the clock chosen in the OSD** (`doc/FRAMEWORK_INTERFACE.md` section 8.2): a PLL of the core's own,
reprogrammed through the PLL Reconfig block as its third user (`fpga/own/gpu_clk.sv`), its output stopped at a clock
control block while that happens, the core and its memory port on it, the framework on its 100 MHz, two mailboxes
between them (`fpga/own/xmail.sv`). A change resets the core. The core reports the code and its clock as measured
(`doc/CORE.md` 0x80 [27:25], 0x88). Bench: `sim/own_gclk`.

**The room** (synthesis against the compile of section 8, then the fitter): the command processor without SET_REG,
DRAW, CLEAR, the texture descriptor's packet, its register file's snapshots and the host-binned frames (VR2's ring
has FRAME_END, FENCE, SET_FB and VR2_TA_FRAME only: the others are bad opcodes there), 456 LUTs and 653 registers
fewer, and with it setup's context constants; the pixel lanes with VR2's stencil (the test ALWAYS, bit 0 replaced or
kept), no logic op, every channel written, one sample, the blend codes 0 to 9 and a shading's 11, about 100 LUTs and
120 registers fewer each. Four seeds of that tree: 41,036 to 41,164 ALMs, against 41,330 to 41,500.

**On the device** (2026-12-09, seed 711 of the switch's tree, 0.607 ns short of 100 MHz: a test core; the code in
`config/Pinedra.CFG`, the core loaded; Crazy Taxi's Dreamcast port (build 24), the ARM at 1000 MHz, the drive's first 80 s):

| GPU clock | measured | live frames (2000, 3500, 4200; whole and fields) | bob | whole frames (busy last two fifths) |
|---|---|---|---|---|
| 100 MHz | 99.999 | the model's, every pixel | 59.9 | 59.2 (58.6) |
| 109.1 MHz | 109.090 | the model's | 59.9 | 59.7 (59.6) |
| 120 MHz | 119.999 | the model's | 59.9 | 59.3 (58.7) |
| 133.3 MHz | 133.333 | the model's | 59.9 | 59.6 (59.2) |
| 150 MHz | 149.999 | the core hangs before the first frame (it takes no session) | | |

Whole frames are near 60 at every clock up to 133 MHz on this tree; a run of the drive moves by about half a frame a
second from one run to the next, so the differences between 100 and 133 MHz are within that. At 150 MHz the core
does not work on this board: loading the core again with another code brings it back. Since 2026-12-10 150 is out of the menu; the "GPU clock" line has 100, 109, 120 and 133 MHz (O[65:64]).

## 10. A shadow under fog (2026-12-11)

SPEC_VR2 v0.4 (section 6.11, PV20): a modifier volume's scale leaves alone what the fog put into a pixel. Found with
the arcade Crazy Taxi in Flycast, where fog lies over the shadows (`doc/SPEC_VR2.md` PV20 has the numbers), and the design was changed.

The shading pass comes after the surface is drawn (step 7), so a pixel's colour before its fog is not there any more.
What is kept instead is the fog's share of it, and the pass puts the fog colour's part back:

- `fog_alpha.sv` gives each pixel its share beside its colour, `(255 - f) >> 1` where the colour is mixed towards the
  fog colour (FOG bit 0) and 0 else: two registers of 7 bits a lane.
- The share goes with the pixel through the lane's FIFO (152 bits instead of 145: the same memory blocks) and its
  queue into the stencil's reference, bits 7-1 beside the Shadow bit (`tile_pixel_lane.sv`, stage 1b); the write mask
  is the whole byte. The stencil's byte of a pixel is {the share, the Shadow bit} of the fragment written there last.
- `vr2_state.sv` leaves the Shadow bit clear for a polygon under table 2 fog (its pixels are the fog colour).
- `vr2_frame_loader.sv` makes the frame's constant G a channel, (fog colour (256 - k) + 128) >> 8, in one DSP block
  (three 9 x 9; 12 of the 112 were free). The fog colour is the front end's block's, taken when the drawing's block is
  read: the next frame's list init may come while this frame is drawn.
- A shading job's source is {B, G}, B the pixel's share from the stencil's byte as 8 bits, its factors SRC_ALPHA and
  the constant {255, k, k, k}: the lane's two products a channel give c k + G B, and (that + 128) >> 8 is the pixel
  (below 2^16 for every c, k, B: SPEC_VR2 section 6.11).

Benches: `sim/vr2_state` (the Shadow bit under table 2 fog); the whole core on the 35 saved frames, whole and as both
fields: every pixel the model's, the clocks as before (33.18 million for the 35 whole frames). None of those frames has
fog on a shadow (198,852 shaded pixels, none with a share), so six of them with a fog table that rises with its index
and a fog colour of three different channels (33,651 shaded pixels, every one with a
share): five whole and two as fields, every pixel the model's; the core before this change differs in 16,807 words of
one of them.

**The sweep** (the own framework, 14 seeds on two build hosts: 801 to 808 and 811 to 816). Three did not fit (805, 808, 811: the placer gave up at 98 to 99 % of the ALMs); none meets the GPU
clock's 100 MHz constraint at the slow corner, as before this change (the tree before it: seed 711, 0.607 ns short):

| seed | core clock | HDMI | worst (the GPU clock) | hold | ALMs |
|---|---|---|---|---|---|
| 801 | 0.998 | -0.214 | -0.381 | 0.061 | 41,289 |
| 802 | 1.446 | 0.192 | -0.663 | 0.110 | 41,355 |
| 803 | 1.532 | -0.104 | -0.660 | 0.079 | 41,231 |
| 804 | 1.866 | 0.155 | -4.469 | -0.371 | 41,383 |
| 806 | 1.287 | 0.308 | -0.646 | 0.013 | 41,295 |
| 807 | 1.500 | 0.239 | -1.247 | 0.060 | 41,317 |
| 812 | 1.939 | 0.113 | -1.015 | 0.014 | 41,427 |
| 813 | 1.295 | 0.068 | -1.204 | -0.389 | 41,304 |
| 814 | 1.752 | -0.295 | -1.511 | -0.011 | 41,303 |
| 815 | 1.502 | 0.010 | -0.704 | 0.067 | 41,331 |
| 816 | 1.039 | -0.124 | -0.935 | -0.038 | 41,391 |

**On the device** (2026-12-11, test cores; Crazy Taxi's Dreamcast port (build 36), the ARM at 1000 MHz, the drive's first 80 s,
whole frames; live frames 2000 and 4200 against the model with this change, `tools/vr2/shot_check.py`):

| seed | GPU clock | live frames | frames a second in the drive (600 frames each, those with a frame saved left out) |
|---|---|---|---|
| 802 | 133 MHz | 4,645 to 6,092 of 307,200 pixels differ (three frames), single pixels all over the picture | 58.7 to 59.8 |
| 802 | 120 MHz | the model's, every pixel | 59.0 to 59.7 |
| 801 | 133 MHz | the model's, every pixel | 59.2 to 59.8 |
| 806 | 133 MHz | the model's, every pixel | 59.1 to 59.8 |

So the change is the model's on the device, and the slack on paper does not say which seed holds 133 MHz: 802 and 806
are 0.02 ns apart there, one sparkles and one does not. Seed 806 is the test core on the dev card
(`/media/fat/_Other/PinedraVR2pv20.rbf`, the HDMI check OK: PLL locked, 59.99 Hz), the core before it stays beside it
(`PinedraVR2clk.rbf`). A core for players needs the timing closed first: a live frame against the model at the clock
it is to run at is the test until then, for every seed.

## 11. A frame that does not end (2026-12-11)

Crazy Taxi, played on the test core of section 10, was stuck at its title screen. Started again, the game stopped after 38,144 frames (10.6 minutes): the port's watchdog (`pnd_vr2.c`: `frame N not done after
3 s`) saves the frame the core is at (`vr2hang_N.bin`, a tadump) and the three state words (`doc/CORE.md`, +0x2020 to
+0x2030; `tools/vr2/dbg_words.py`). Three such frames are on record:

| when | core, clock | frame | the renderer's state |
|---|---|---|---|
| 2026-12-07 | field drawing's test core, 100 MHz | 5,432 | `S_SNAP_SLOT`, everything idle; lane 0 has one credit out and one pixel counted for the next slot, its FIFO empty |
| 2026-12-09 | the clock switch's test core | 314,710 | not looked at then (no words kept) |
| 2026-12-11 | section 10's (seed 806), 133 MHz | 38,144 | `S_REC_LOAD`, the walker, the stepper and the texture unit not idle, both lanes busy with pixels in their FIFOs, a resolve begun and not ended |

**The first is found.** Frame 5,432 hangs the simulated core the same way (`sim/vr2_core`, `make run FRAME=5432
DUMPS=...`): the same state, the same counts. One pixel of the frame has a 1/w that is not above 0 in the plane's
fixed point. Such a pixel is not drawn (SPEC_VR2): `tile_renderer.sv` clears its coverage, it still goes through the
dividers and the texture unit for its row's LOD, and the texture unit passes no pixel without coverage on. But it had
been *issued*: it had taken a credit and was counted for its state slot and its tile buffer, and those counts come
back when a pixel leaves its lane's FIFO, which this one never enters. The slot is never free again, and the renderer
waits for it at a later change of state, in the same frame or a later one (the counts are not cleared between frames;
`drained` and `buf_done` wait on the same counts). Now a pixel takes a credit, and is counted, only when it enters the
pipeline with coverage (`issue_c`). Frame 5,432 then ends, every pixel the model's.

**The bench checks it from now on**: at the end of every run of `tb_core_ring` the credits and every slot's and
buffer's count must be 0 ("pixels issued and not retired" is an error), and it prints how many pixels were issued with
a 1/w not above 0. All 40 saved frames pass (the 35 of the drive, section 10's three, the two hang frames): one such
pixel among them, frame 5,432's. That is why 135 frames of benches never met it: it takes one pixel in tens of
thousands of frames.

**The third is not found.** Frame 38,144 alone ends in the simulated core, every pixel the model's, and has no such
pixel; so do 240 runs of it with the memory port's stalls and latency varied (0 to 90 % busy, latency 2 to 40), the
frame three and four times in a row (the next one's front end beside the one being drawn), and synthetic frames of 24
and 40 translucent layers over one place, with the sort buffers overflowing all the time (27 runs). Its state is not
the first one's: pixels wait in both lanes' FIFOs and are not taken. Whether a pixel lost earlier could leave that
state was tried too: a build of the bench that loses one pixel on demand (a scratch copy, not in the tree), at twenty
places of the frame drawn twice. Every one stalls, in `S_LDEC` (8), `S_SNAP_SLOT` (6) or `S_REC_LOAD` (6: a modifier
volume's triangle waits for the tile's pixels to be in, and one never is), so the first fault has more faces than the
one seen on 2026-12-07; but all of them are idle with one count out, and the third hang's words are not that. What
that leaves for it: a wait between the lanes, their sort buffers and the resolve that these runs did not reach, or the
clock (133 MHz on a compile that misses 100 MHz on paper). The state words did not say what the lanes waited for. From this build on they
do: +0x2030 [10:0] has the stepper's stall, the resolve's hold on the lanes' read port, a direct write, and per lane
ready, held by its sort queue, a blend job waiting, a shading job waiting; +0x2028 [35:29] the DDR arbiter (the tag
queue nearly full, in a write burst, a command queued, the grant).

The bench prints the same three words when a run does not end (`STUCK words`), so a device's state and a simulated
one can be compared bit for bit.

After a hang the core has to be loaded again before the game starts (the renderer does not leave its wait).

**The third is the clock: the memory port's busy at 133 MHz** (the same day). The tree with the fix and the new bits,
seeds 821 to 828 (two did not fit, none meets 100 MHz on paper, as before), each on the device with the Dreamcast port's build 37, the
drive's first 85 s, live frames 2000 and 4200 against the model:

| seed | GPU clock short of 100 MHz by | at 133 MHz | at 120 MHz | busy late at 7.5 ns (8.33 ns): endpoints, worst |
|---|---|---|---|---|
| 823 | 1.062 ns | the model's, every pixel | the model's | 137, 1.05 ns (2, 0.21) |
| 824 | 0.777 | 634 and 1,700 pixels wrong | the model's | 13, 0.99, the port's stage only (4, 0.16) |
| 825 | 1.332 | hangs at frame 5 | | 170, 1.02 (57, 0.19) |
| 826 | 0.576 | 9 and 3 pixels wrong | the model's | 11, 0.43 (0) |
| 827 | 0.989 | the model's | | 13, 0.59, the port's stage only (0) |
| 828 | 0.610 | takes no session; loaded again, hangs at frame 864 | the model's | 190, 1.19 (21, 0.36) |
| 806 (section 10's, the third hang's) | 0.646 | the model's on 2026-12-11; hung twice in play, then ran 4 hours | | 174, 0.75 (0) |

How short a compile is of 100 MHz says nothing about 133: the nearest seed has wrong pixels there and the second
farthest none. The two new hangs have the new bits: in both the arbiter has a command counted in its queue, the grant
stands still, no write burst is open, the tag queue is not full, and every unit that needs memory waits (in one the
renderer for a record in `S_REC_LOAD` with nothing in its lanes, in the other the texture unit for its texels; the
command processor in `S_FE_PREV`). That is the third hang's picture too: a resolve begun and not ended, the texture
unit and the front end's reader not idle, pixels waiting in both lanes.

The last column is each compile analysed again with the GPU clock at 7.5 ns (and 8.33 ns), which the compile itself
does not do (section 9: the fitter and the analysis are told 100 MHz). The port's read data and its valid are taken by
flip-flops at the port and hold 7.5 ns with 1.8 ns to spare. Its busy does not: it leaves the port 1.2 ns after the
clock and goes through two LUTs into the arbiter's queue (`ddr_arb.sv`: `pop`, into the head's 115 flip-flops, the
second entry, the count and the tags' write) and into the port's stage's counters (`mem_guard.sv`); the fitter, with
10 ns to fill, put the first LUT 22 columns from the port (3.1 ns of wire) and the flip-flops back beside it. A queue
whose flip-flops do not all see the same busy does not come right again: a head taken twice makes the count wrap to
"full" with nothing at the head, and every master is busy for ever. Seeds 825, 828 and 806 are three of the four with
more than 130 such endpoints; 823 is the fourth, and passed its 85 s. On paper is the slow corner; a device at room
temperature is faster, which is why such a path fails after ten minutes on one seed and after five frames on another.

What is done about it:

- **The game ran at 120 MHz for the time being** (seed 823, `/media/fat/_Other/PinedraVR2hf.rbf`; 181,200 frames, 50
  minutes, no hang), where these paths hold or miss by
  0.2 ns on paper and every seed tried draws the model's pixels. The drive's busy parts are about half a frame a
  second slower than at 133 MHz (59.0 to 59.1 against 59.5 to 59.8). In play, counted in windows of 600 frames: the
  morning's four hours at 133 MHz (seed 806) had a mean of 59.57 frames a second and 5 % of the windows under 59.0;
  the first 45 minutes at 120 MHz a mean of 59.40 and 16 % under 59.0 (not the same play, so only a hint).
- **The port's paths are timed at 7.5 ns** from now on (`fpga/own/Pinedra.sdc`, the VR2 part: `set_max_delay` from
  and to the port's flip-flops on the GPU clock), so the fitter keeps them short whatever the rest is timed at.
  Seeds 831 to 838 with it: three did not fit, five did, and in all five no path from the port or to it is late
  at 7.5 ns (before: 11 to 231 from it in every compile). The rest of the GPU clock is where it was: 831, 834 and 838
  are 0.5 to 0.8 ns short of 100 MHz, 832 and 836 more than 2 ns (not used). On the device at 133 MHz: 834 and 838
  draw the model's pixels in both live frames and do not hang in the drive; 831 takes no session and shows no
  picture (as 828 did on its first load: that fault is not the port's busy and is not looked at yet). The game
  runs on 834 at 133 MHz from 14:22 (`/media/fat/_Other/PinedraVR2hf3.rbf`). 834 misses hold by 0.05 ns on two
  flip-flops of lane 1's reciprocal at the -40 degree corner only; 838 was left because its HDMI scaler misses
  148.5 MHz by 0.4 ns.
- **Three more bits** for the next hang (+0x2028 [3], [2], [0]: the port busy, the queue's head asking, the queue
  full): a port that stays busy and a queue that has lost count look different there.

Not done: everything else at 133 MHz is as untimed as before (12,000 to 15,000 endpoints late on paper at 7.5 ns,
5,000 at 8.33; the worst the texture cache's addresses). Wrong pixels at 133 MHz are those; a hang from another
control path is possible.

## 12. Where a frame's time goes (2026-12-11)

With Crazy Taxi at 59.5 frames a second on the core of section 11, a profile: steady frame rates are the aim, and more demanding titles may come.

**The measure.** Three things side by side, on the drive (the Dreamcast game's port (build 37), the ARM at 1000 MHz,
seed 834 at 133 MHz): the port's own events and each frame's work on the game thread (`PND_EVLOG`, `PND_WORK`); the core's count of each frame's drawing clocks (`doc/CORE.md` 0x08, read at every change on the MiSTer with the clock the port's events have); and frames saved from the same runs through `sim/vr2_core` with `+prof`
(`tools/vr2/bench_classes.py`). The bench is the device: a frame drawn alone there (the game thread busy saving it)
takes 1,433,000 and 1,379,000 clocks on the device and 1,460,000 and 1,390,000 in the bench.

**On the device.** Of the drive's 7,122 frames 39 took a second V-blank or more: 20 because the core was still
drawing at the V-blank, in runs of consecutive frames in the busiest scenes, 17 for one long frame of the game
thread's (loads, and the route table's frames, which the port's build 38 halves), 2 for
neither. The front end is not what is late: the drawing begins 0.5 to 1 ms after STARTRENDER, so the next frame's
parameters are taken beside the drawing as PV18 meant. The drawing itself is: 8.6 ms at the median, 14.3 ms for 99
of 100 frames, up to 16.8 ms (2.24 million clocks) in the heaviest stretch, with 16.7 ms to a V-blank. The next
frame's front end beside it costs the drawing 13 to 16 % on the device (the frame saved against its neighbours:
1,433,000 clocks against 1,617,000 to 1,663,000); the bench, where only the core's own masters share the port, has 3
to 8 %.

**A heavy frame's drawing, by what the renderer does** (two frames of the drive, alone in the bench):

| | frame 1686 | frame 4692 |
|---|---|---|
| the drawing's clocks | 1,893,000 | 1,537,000 |
| pixel rows, two pixels a clock | 42 % | 39 % |
| a modifier volume's triangle waiting to be taken | 22 % | 28 % |
| waiting for record words | 13 % | 9 % |
| the walker over quads with nothing out | 8 % | 9 % |
| the rest (state changes, slots, credits, the tile's ends) | 15 % | 15 % |

Since the course's objects cast shadows (the Dreamcast port's build 36) every one of the 300 tiles has volume triangles: 9,900 and
19,600 references in these frames, 200,000 blocks of the volume walk. Of a volume triangle's wait (410,000 and
418,000 clocks) the largest parts were the tile's opaque pixels not all in yet (184,000 and 203,000) and the walk
busy with the triangle before (129,000 and 163,000: the walk does a block a clock, which is its design).

**A pixel before a blend job.** The wait for the tile's pixels began with a few dozen of them in flight and lasted
1,000 to 1,900 clocks (`+dbgdrain`): the lanes were blending the tile before's sorted layers, which is the other
buffer's flush, and a lane took a blend job before any pixel. Now a pixel that is not for the sort buffer and not
for the job's buffer goes first when no shading job waits (`tile_renderer.sv` `px_over`), and the flush runs in the
lanes' free clocks, most of them while the volumes are walked. Nothing a pixel or a job reads or writes changes: they
are in different tile buffers. The frames above: 3.0 and 3.7 % fewer clocks for the whole frame, 4.7 and 5.6 % of the
drawing; the wait for the tile's pixels 184,000 to 94,000 and 203,000 to 139,000. What is left of it is not the
lanes' order (`PROF vol_drain_by`): 56,000 and 98,000 clocks with the tile's last pixels still in the texture unit
or before it, 33,000 and 35,000 with a lane not taking what waits. That is the pipeline's depth between the stepper
and the depth buffer; the volumes need every opaque pixel's depth.

**A flush that ended a clock early.** With that change one frame in the bench came out with a wrong pixel pair in
some runs, always a tile's last pair (row 31, columns 30 and 31), and only with other timings of the memory port
than the bench's usual ones (5 of 12; the design before it passed all 12). `+dbgpix` showed the tile written out
before its last blend job was done. `vr2_sort_buf.sv` took its flush as ended when no job was at its job FIFO's
output; a job is in that FIFO's memory for a clock before it is at the output, so when the FIFO had run empty before
the walk's last job (the last address's), the flush was over with that job still in it, the renderer began the
tile's write-out, and the job came after the write-out had read its pixel. Before the change a lane took a job the
clock it appeared, which hid it unless the lane's queue was full just then; it was there all the same. The flush
now ends by the FIFO's count, and the shading pass's end, which read its queues the same way, by theirs. With that
both frames pass the 12 timings.

**Checked in the bench.** The 48 saved frames (the drive's 35, section 10's three, the two hang frames and eight of
this profile's), each with and without the change: every pixel the model's in all 96 runs and no count left out;
0.9 % fewer clocks in sum, the heaviest frames 3.0 to 6.6 % of the whole frame (front half and drawing), none more
than 0.3 % slower. Seven of the heavy frames each with twelve timings of the memory port (0 to 90 % busy, latency 2
to 40) and three of them drawn three and four times in a row: 90 runs, all the model's. `sim/vr2_sort` now says when
a job of a buffer stands at the sort buffer's output after that buffer's flush is over (with the old end of the
flush one of its twelve runs fails, with the new one none).

**On the device** (seeds 841 to 848 of this tree: five did not fit, one fit with the GPU clock 9 ns short; 845 and
847 are 1.7 and 0.9 ns short of 100 MHz, their memory port's paths in time at 7.5 ns). Both draw the model's pixels
in the live frames at 120 MHz; at 133 MHz 847 does too and 845 hangs at frame 807 (the renderer in `S_SNAP` with
nothing in flight and the arbiter at work: a state snapshot's words that do not come, not the port's busy; one more
compile that does not carry 133 MHz). The drive on 847 at 133 MHz against seed 834's of the morning, by the core's
own count: the heaviest stretch's drawings 3.9 to 5.0 % fewer clocks in the mean and the longest 2,089,000 clocks
(15.7 ms) for 2,239,000 (16.8 ms); V-blanks lost to the core 7 to 9 in a drive for 20. The game runs on it
(`/media/fat/_Other/PinedraVR2hf4.rbf`).

**A core that does not come up.** A load now and then leaves no picture and takes no session (`the core did not
take epoch`): the control block is not written at all, at 100, 120 and 133 MHz alike, 4 of 94 loads of seed 847 and
none of 24 of three other seeds on that day (seen once each on 828 and 831 before). The next load works. Not looked
into; a start script has to look at the control block's display word before it starts the game.

**Tried and not kept.** The drawing's masters before the front end's at the memory port (a priority in
`ddr_arb.sv`): 0.2 to 1.4 % of a frame drawn beside the next one's front end in the bench. It is the port's beats
that are shared, not the order they are given in.

**Not built, and what a heavier title would need.** The volumes' walk right after the tile's last opaque pixel is
issued, and no opaque pixel textured that another hides: both ask for the opaque depth at the stepper, before the
texture unit, instead of at the lanes' end (an exact depth test at two pixels a clock there). The volume walk at two
blocks a clock. A memory port of the drawing's own. None fits the area left as the core stands (41,400 of 41,900
ALMs).

## 13. The builds of 2026-12-11 evening, and a switch that was taken out again

**Every polygon smooth, for an afternoon.** With the faceted people of Crazy Taxi's port in view again, the repair went into the core first, and a frame got a request for every polygon smooth (SPEC VR2 v0.5, PV21: the descriptor's
field word, bit 2; commit e130121, the front end's `st_flat`). A PowerVR2 is not asked that way but with each polygon's Gouraud bit, so the fault was the port's to repair, not the core's. Taken out again (60603c3); the port sets the bit where the original does.

**The builds.** Seeds 861 to 868 were compiled with the switch in (all eight fit; 865 is 0.22 ns short of 100 MHz,
the nearest a VR2 compile has come, 867 0.60, 862 0.86). 865, 867 and 862 at 133 MHz: live frames 2000 and 4200 the
model's, the drive without a hang. The game runs on 865 (`/media/fat/_Other/PinedraVR2hf5.rbf`): it has the switch,
which nothing asks for now (without the request it draws as the tree's core does: the 48 saved frames clock for
clock). The next compile is of the tree, without it.

**The core that does not come up** (section 12): the test build with the PLL block's wires in the status word
(`PND_DBG_START`; seed 851 of its own sweep) came up 45 times of 45, its wires as they should be (both PLLs locked,
the block at rest). It was seed 847 that failed 5 times of about 100; not caught with the wires yet.

## 14. Sixteen megabytes of texture memory (2026-12-12)

SPEC_VR2 v0.6, PV22 (`doc/VR2_VARIANT.md` section 16 for why
and for the model against Flycast). A NAOMI board wires 16 MB to the chip where a Dreamcast has 8; the frame's
descriptor says which (the field word's bit 3), read with the descriptor (`vr2_ta_reader.sv`) and kept with the
texture memory's address for the frame being drawn (`vr2_frame_loader.sv`: `big_r` beside `vram_r`).

**What it touches.**
- A texture's address (`vr2_level.svh`): the TCW's bit 20 counts, the offset of a level wraps at 16 MB.
- A VQ texture's virtual window: the window's address is {1, codebook bits, eight times the index data's offset}; the
  offset has a bit more, so the window keeps four bits of the codebook's address (14 to 11) where it had five. They
  only keep two textures that share index data apart in the cache. With 8 MB the window is bit for bit what it was.
- The VQ fill's index read (`vr2_vq_fill.sv`) and a slot's codebook address (`tile_renderer.sv`): a bit more.
- The 32-bit path (the frame loader's background plane and region array): the bank bit stays 22, the address's bit
  23 is passed on.
About 30 flip-flops and a few choices; no new memory, no new arithmetic.

**The bench** (`sim/vr2_core`; `gen.py` sets the bit for a 16 MB capture):
- the 48 saved Dreamcast frames: every pixel the model's, and the same clock counts as before the change, frame for
  frame (the 8 MB case is the old logic bit for bit);
- the 49 renders saved from the arcade game in Flycast: every pixel the model's (1.76 to 3.23 million clocks a
  frame), six of them also with three other timings of the memory port and three frames in a row, one streamed;
- the core as it was fails them at the first word, so the frames do test it.

**Two pixels that were not the memory's.** Renders 2700 and 8700 each came out with one pixel off the model's, the
same pixel in every run. Traced (`tb_core_ring`'s `+dbgqx`, `+dbgqy`: every quad the walker gives at a place; the
model drawing one triangle at a time): each is the one pixel a sliver triangle covers, a triangle 0.02 pixels thin
and 74 long whose colours differ at its corners, inside by 1.3 and 0.4 of a 256th of a pixel. Such a triangle's
colour slope saturates (SPEC 9.3.7), its plane is then no longer the triangle's, and at the pixel the plane's value
lay outside the 30 bits the stepper keeps: the core wrapped, the model saturated the exact value. SPEC 9.3.7 had
said the value stays inside 30 bits wherever a colour is used, which holds only without the saturation. The rule
(D54) and the model now say what the core does, as the GL core does too; three colour values of ten million in
those two frames, none in the Dreamcast frames. All 49 pass.

**The builds and the device.** Eight seeds, 871 to 878: 41,300 to 41,400 ALMs; the GPU
clock 0.31 to 1.44 ns short of its 100 MHz in the ones that fit (873: 0.51, its hold clean; 877: 0.41 with a hold
path 0.02 short; 875 does not fit). Seed 873 on the MiSTer at 133 MHz
(`/media/fat/_Other/PinedraVR2v16.rbf`): the 49 arcade renders replayed through the ring (`gen.py` with
`PND_VR2_DEV=1`, which puts 16 MB at 0x36000000; `tools/core/pack_ring_frame.py`, `tools/core/run_ring.py`), every
one the model's picture to the pixel; the renderer's own count 0.19 to 1.77 million clocks a frame, the heaviest
(render 9900) 13.3 ms, none over a refresh. The front end's share is not in that count: in the bench it is another
1.4 million clocks for that render, which a game's runtime streams while it makes the frame. The Dreamcast game
(the Dreamcast port's build 42) on the same core: live frames 2000 and 4200 the model's, every pixel.

**Tools:** `tools/vr2/fc_check.py` (a Flycast capture drawn by the model against Flycast's picture);
`tb_core_ring`'s `+dbgpix=N` and `+dbgtile=T` (a pixel pair of a tile), `+dbgqx`, `+dbgqy`.

## 15. The core's own tag (2026-12-18)

SPEC_VR2 v0.7, PV23. Since the split the core still wrote the GL core's identity, "PNDR" with level 20, so the GL
driver would have taken it for its core and a port the GL core for this one. The rule is the one Pinedra's ES2
profile got in the GL repository (its `doc/SPEC_ES2.md` section 8: "PES2", a level of its own from 1, the shared
parts' level a constant of the device layer). The tag is "PVR2", after the variant's first name.

**What it touches.** Two constants: the tag `cmd_proc.sv` writes at 0x10 after reset (0x32525650, "PVR2") and
`core_top.sv`'s `VERSION`, now the variant's level, 1. The version at 0x58 stays (1.6.2, the GL core the shared
parts are from). The device layer (`driver/src/dev.c`) asks for the tag before it writes anything, takes the bin
heap's place from `PND_VR2_SHARED` (20) and gives the variant's level as `dev_vr2_level`; the ports' stand-in for
SDL asks for the tag before it reads the input ring.

**The bench:** `sim/vr2_core`, saved frame 4500: every pixel the model's (1,081,767 clocks). The model's tests pass
(139).

**The builds.** Eight seeds, 41,309 to 41,419 ALMs; 871 and 881 do not fit:

| seed | core clock | HDMI | worst | hold | ALMs |
|---|---|---|---|---|---|
| 873 | 0.695 | 0.123 | -0.592 | 0.074 | 41,419 |
| 874 | 0.778 | 0.043 | -0.823 | -0.001 | 41,309 |
| 877 | 1.736 | -0.665 | -0.727 | 0.019 | 41,359 |
| 879 | 1.439 | -0.398 | -2.863 | 0.041 | 41,389 |
| 880 | 1.126 | -0.077 | -0.774 | 0.058 | 41,332 |
| 882 | 2.028 | -0.212 | -0.315 | -0.046 | 41,363 |

Seed 873 again: the only one with the HDMI clock and the hold both clean; its worst is the GPU clock, 0.59 ns short
of the 100 MHz it is timed at (the build before: 0.51).

**On the device,** seed 873 at 133 MHz (`/media/fat/_Other/PinedraVR2id.rbf`, md5 9d6cab0d...):
- 0x10 reads 0x32525650 with level 1, 0x58 version 1.6.2;
- the 49 arcade renders replayed through the ring, three times each in a session: every one the model's picture
  to the pixel, the renderer 0.19 to 1.77 million clocks a frame, the heaviest (render 9900) 13.3 ms, as on the
  build before;
- who starts where:

| program | core | result |
|---|---|---|
| the arcade port from before (build 77) | new | ends: "no Pinedra core (identity 32525650)" |
| the Dreamcast port from before (build 42) | new | ends, the same line |
| a GL game (Quake II of Pinedra Collection) | new | ends: Pinedra's SDL finds no video device |
| the arcade port with the tag's check (build 78) | new | runs: "VR2 level 1, shared level 20, core 1.6.2" |
| the Dreamcast port with it (build 44) | new | runs, the same line |
| the arcade port's build 78 | the build before (seed 873 of section 14) | ends: "no core of the VR2 variant (identity 52444e50: Pinedra's GL core, or a VR2 core from before its own tag)" |

- the arcade attract mode for 175 s on the arcade port's build 78, whole frames (480p): the windows of 600 frames after the
  start at 59.5 to 59.8 frames a second, the last one (the busiest street) 57.5; no V-blank with the core still
  drawing. The same run on the build before (2026-12-16, the arcade port's build 76): 59.6 to 59.8, 57.3, three. The
  Dreamcast game for 90 s on the Dreamcast port's build 44, whole frames: 59.7 in every window after the first.

**The core that does not come up** (sections 12 and 13), once more: the first load of the new core, from a GL game
running on the 125 MHz GL core, left the control block untouched for the 40 s looked at; the next six loads came
up (five of this core, one of the build before). The tag makes such a load plain to a script: 0x10 cleared before
the load is still clear after it. The device's start script and the test scripts now do that and load again.

## 16. The load that does not come up: the core's PLL without lock (2026-12-19)

Sections 12, 13 and 15 left it open: now and then a load leaves a core that never writes its control block, with no
HDMI picture, and the next load works. It is found. The core's own PLL (section 9, `gpu_clk.sv`) did not lock again
after being reprogrammed, and nothing could reprogram or reset it afterwards.

**How often, and after what** (2026-12-18, seed 873 of section 15, the tag cleared before each load and read after):
none of 60 loads after the menu core or after itself; after Pinedra Collection's GL core with its program running 1
of 30, 2 of 50 and 5 of 90. Why the GL core before it matters is not known. In all five of the last census the HDMI
transmitter saw no frames though its own PLL was locked: so not the memory port, the clock's gate or the port's
stage, which stop the core alone.

**Caught with wires.** A test build (`PND_DBG_START`, seed 874): 48 wires of the framework's clock and PLL logic in
sixteen pages of three in the status word's bits 27:21, read by a loop on the ARM. 100 loads, each after the GL
core: 3 did not come up, all three in one state:

| wire | value |
|---|---|
| the core's PLL locked | no (the HDMI PLL and the video PLL: yes) |
| the PLL Reconfig block | `gpu_clk`'s, its wait signal up |
| `gpu_clk` | writing (the first word of its sequence), the core held, its clock stopped |
| the block's resets since the first (`vid_mode`'s watchdog) | one |
| HDMI | not running: the block is never at rest for `vid_mode` |

**What happens.** Every load reprograms the core's PLL: once from the block's reset (its settings count as stale
then), and again when main sends the saved clock. In these loads it was the first. Intel's block, in the way of
working used here, holds its wait
signal up for as long as the PLL it is wired to has no lock (`altera_pll_reconfig_core.v`, `slave_waitrequest`).
Three times in a hundred the fractional PLL does not lock again after the start. `gpu_clk` then waits for the
block, with the block its own. Main's HDMI mode waits behind it; after half a second `vid_mode`'s watchdog resets
the block and the HDMI PLL (section 8 of `doc/FRAMEWORK_INTERFACE.md`), but not the core's PLL, which had no reset
at all. `gpu_clk` begins again, is given the block (for three clocks after the turn changes the block still shows
the HDMI PLL's lock, through its synchronizer), puts out its first write, and the block's wait goes up for good.
From there nothing moves: the watchdog fires once per mode, and no write can reach a PLL that is not locked.

Intel's rule for fractional PLLs (AN 661, Implementing Fractional PLL Reconfiguration with Altera PLL and Altera
PLL Reconfig IP Cores, its design considerations) is to assert the PLL's reset after each reset of the block and
after each reconfiguration, so that the locking begins anew. The HDMI PLL gets a reset from the watchdog when it
needs one; the core's PLL and the video PLL never got any.

**The change.**
- `gpu_clk.sv`: 4,096 clocks behind each start the PLL is reset (the core's clock is stopped then anyway); the
  sequence ends when the block's wait has been low for 4,096 clocks running. Whenever the block makes it wait for
  2^20 clocks (21 ms) while it has the block, the PLL is reset again. A core that does not report rest within 2^20
  clocks is stopped all the same. The block's reset no longer starts the core's clock and lets go of the core for a
  clock in the middle of a sequence: both stay as they are and the sequence begins again.
- `vid_width.sv`: the same watchdog (the PLL reset after 21 ms of the block's wait); no reset behind every start,
  since the video clock is not stopped meanwhile.
- `pinedra_top.sv`: the two PLLs' resets wired. And one thing found by reading, not seen on the device: a write of
  main's taken in the very clock the lock of the start before it is found opened the next HDMI sequence and was
  then forgotten (the sequence's end was noted a clock later), so that `gpu_clk` or `vid_width` could have been
  given the block inside an HDMI sequence. The end is now noted first.
- The bench (`sim/own_gclk`): its PLL locks by itself after a start three times of four, otherwise only after its
  reset, and does not hear one reset in eight; the block's wait is up without lock, as Intel's; the block's reset in
  the middle of a sequence; a core that reports no rest. Every sequence ends with the code asked for, the clock
  never runs while the PLL is without lock, and the reset never comes before the block's writes to the PLL are
  done. `sim/own_vwidth` (new) does the same for the width's sequence, and checks that a PLL which locks by
  itself is not reset.

**Not explained.** Two test builds of 2026-12-18 (other wires: a counter on the core's clock, taps in the memory
port's stage, and the wires' lowest bit in the status word's bit 20) stood still at every load, in another state:
`vid_mode`'s write up with the block free and its wait low, which the logic as written cannot hold for more than a
clock. Main reads bit 20 as the HDMI transmitter's interrupt line (`fpga_get_hdmi_int`), which is why a test
build's wires now keep away from it; but a build with bit 20 raised and nothing else changed came up, and so did
the build with the same wires in bits 27:21. Those builds' other taps are gone and the state was not seen again.

**On the device** (2026-12-19; the censuses as before: each load after Pinedra Collection's GL core with its program
running, a load up when its tag is there and its display word moves):

| build | loads | not up |
|---|---|---|
| the test build before the change (seed 874) | 100 | 3, all in the state above |
| the test build with the change (seed 876) | 200 | 0 |

The core's clock measured after the change's reset behind the start: 0x2AAAA clocks in 2^16 of the board's 50 MHz,
133.33 MHz, the code main had sent: the PLL keeps its multiplier through the reset.

**The build with the change** (no test wires; sixteen seeds, 871 to 886: five did not fit (871, 875, 877, 880, 881;
875 gave up only after more than two hours of routing); slack in ns at the slow corner, the core's clock analysed at
100 MHz):

| seed | core's clock | framework | HDMI | hold | ALMs |
|---|---|---|---|---|---|
| 872 | -1.423 | 1.001 | -0.594 | -0.018 | 41,234 |
| 873 | -0.974 | 0.441 | -0.130 | 0.076 | 41,345 |
| 874 | -0.677 | 0.904 | -0.162 | -0.155 | 41,420 |
| 876 | -1.739 | 0.725 | -0.087 | -0.007 | 41,301 |
| 878 | -0.534 | 1.176 | -0.146 | 0.053 | 41,375 |
| **879** | -0.616 | 1.660 | 0.118 | 0.059 | 41,389 |
| 882 | -1.729 | 1.512 | -0.412 | -0.188 | 41,429 |
| 883 | -1.058 | 0.938 | 0.143 | 0.064 | 41,335 |
| 884 | -0.328 | 0.902 | -0.420 | 0.060 | 41,399 |
| 885 | -0.620 | 0.440 | -0.163 | 0.056 | 41,323 |
| 886 | -2.632 | -0.157 | -0.120 | -0.165 | 41,354 |

Seed 879 (md5 cda1d70a...) on the device at 133 MHz, as section 15's checks:
- the 49 arcade renders replayed through the ring, three times each in a session: every one the model's picture
  to the pixel, the renderer 0.19 to 1.78 million clocks a frame, the heaviest (render 9900) 13.3 ms;
- the arcade attract mode for 175 s (the arcade port's build 78), whole frames: the windows of 600 frames after the first at
  59.7 to 59.8 frames a second, the last one (the busiest street) 57.3, with four V-blanks there that found the core
  still drawing (none on section 15's seed, three on the build before it);
- the Dreamcast game for 90 s (the Dreamcast port's build 44), whole frames: 59.7 in every window after the first;
- the core's clock measured 133.33 MHz before and after the games.

The core's clock still misses 100 MHz on paper in every seed, as in every build of this core so far.

## 17. Frames made here, a self-test, and what they found (2026-12-19)

Every check of the whole core so far drew frames saved from Crazy Taxi: the bench (`sim/vr2_core`), the replays on
the device. A tree without a title's data has none of them, and a board other than ours has no way to say whether it
holds the core at a faster clock. So the frames are made here.

**The frames.** `tools/vr2/synth_frames.py` writes thirteen frames in the file a saved frame has (`tadump.py`'s), so
the bench, the packer and `run_ring.py` take them as they are. The numbers come from a generator written out in the
file and the texels from SHAKE-256, without a library's random numbers, sine or logarithm: a frame is the same bytes
on every machine (`tests/test_synth.py` pins them).

| Frame | What it sends |
|---|---|
| `syn_flat` | untextured polygons of the three colour kinds, the opaque list's eight depth tests, the culling modes, the three lists |
| `syn_tex` | every texture format and layout without mip levels (twiddled, in rows, with the stride, VQ, 4- and 8-bit palettes, YUV422 in rows, the bump map's grey), every filter, wrap and shading mode, 16-bit and float texture coordinates, the offset colour; the palette ARGB8888 |
| `syn_mip` | mip levels (16-bit, VQ, both palettes): planes into the distance, every D adjust, nearest level and trilinear; the palette RGB565 |
| `syn_blend` | the translucent list with all 64 pairs of blend factors, sprites in the three lists; the palette ARGB4444 |
| `syn_order` | the translucent list in the order sent (ISP_FEED_CFG bit 0), a high punch-through threshold; the palette ARGB1555 |
| `syn_fog`, `syn_fog2` | table fog and "table 2" in the three lists with a title's kind of table, and with a table of anything at a small density |
| `syn_vol` | modifier volumes (closed, under two headers, open, a face alone, inside and outside) over polygons with and without the Shadow bit, fogged and not; two-set polygons (vertex kinds 9 to 14); the region array sharing the volumes; a translucent volume list |
| `syn_clip` | corners up to 30,000 pixels out, slivers, polygons under a pixel, a culling threshold of 2; a textured background plane with a tag offset in the second bank |
| `syn_load` | 16,400 small textured triangles in long strips |
| `syn_deep` | six translucent layers over the whole screen and a pile of forty: the sort buffers overflowing |
| `syn_big` | 16 MB of texture memory, other texels in the upper half, the background plane there |
| `syn_odd` | what a title should not send and the specification answers: values that are not numbers or subnormal, corners at 2^64 and beyond, 1/w of 0 and below, triangles without area, strips cut short, a list opened again, sprites with corners on a line |

Between them: all fifteen vertex kinds, both header sizes, the skipped parameters (user tile clip, object list
set), 1,000 to 1,300 state changes in the busiest. A frame keeps to what the core holds (2,000 headers that differ
from the one before; the state table has 2,048).

**In the bench:** `make -C sim/vr2_core syn` draws the thirteen and four of them as fields, each against the model:
every word of every picture the model's (6 minutes). With the 35 saved Crazy Taxi frames, eight field runs, a weave
run and a second register block: 58 runs, all the model's.

**The self-test.** `tools/vr2/selftest_pack.py` packs the thirteen frames, four more as fields and one streamed
(eighteen runs) in the device's layout into one file of 7.8 MB, each picture as a CRC-32 a tile.
`tools/vr2/selftest.py` runs on the MiSTer with nothing but Python's standard library: it writes the two texture
memories once, then for each frame its parameters, registers and object area, a framebuffer of a pattern no frame
draws, the ring, a new epoch; waits for the fence; and compares the tiles. Each frame several times (`--loops`), at
the clock the core has, or with `--core FILE.rbf` at each of the four in turn (the saved option's byte and a load
of the core each). It says which frames differ and in which tiles, the renderer's clocks a frame, and returns 0
only when every frame was right every time.

**What the frames found.** The first runs had most frames wrong. Two faults were the core's and are corrected:

- **The taps' sub-texel bit** (a 4-bit texel's nibble, a YUV pair's half) was read from the cache pass's payload at
  bit 64, where it lies at bit 57 (32 fraction bits, 17 of the pass's own, 8 of its sequence number, then the eight
  taps' bits): `tex_unit.sv` named the place by a number that had been right for a wider payload. Tap 0 of lane 0
  took tap 7's bit and the others 0: 4-bit palettes showed the other texel of each byte, YUV422 the other half of
  each pair. Wrong since the formats were built (2026-12-02); the unit benches of the taps and of the decoder each
  pass, and Crazy Taxi uses neither format (its palettes are 8-bit). Now `b_pay[32 + PPW + 8 + ...]`.
- **"Table 2" fog's alpha.** `fog_alpha.sv` put the fog colour into the pixel and kept the polygon's own alpha
  where SPEC_VR2 §6.8 has 255 - f, for the alpha test (the punch-through threshold, the translucent list's alpha
  of 0) as for the pixel. Crazy Taxi draws no fog.

One was the design's, written down as decision R1 and never built:

- **The lists were drawn in the order sent.** The binner kept one chain a tile, so a translucent list sent before
  the punch-through list had its fragments tested (and, where a pixel had more than four, blended) before the
  punch-through surface was there: a translucent polygon behind a punch-through one showed through. The volumes'
  walk likewise ran before a punch-through list sent after the volume list. Crazy Taxi sends 0, 1, 2, 3 and has no
  punch-through list, in every saved frame (84 here, 36 on the build host). The other titles at hand send the lists by their numbers,
  punch-through last: Marvel vs. Capcom 2 (NAOMI and Dreamcast), Capcom vs. SNK 2 and Ikaruga in 96 of 96 saved
  renders (the build host's `fcgames`).
  **Built now:** the binner's tile state has a chain a class at {class, tile} (opaque, punch-through, volumes,
  translucent: four times 512 tiles in its 2,048 entries, as R1 sized it). The class comes with the record: a
  volume's by its kind, a polygon's in bits 13:12 of the state index `vr2_state.sv` hands on (the snapshot's place
  is bits 11:0; the record reader masks them). At `FRAME_END`, before the tile table, each tile's chains are joined
  in class order: the last chunk of one gets the first chunk of the next in its entry 15, and the record reader goes
  on to entry 15 from a chunk's first empty entry instead of ending the tile there. A frame with nothing but
  opaque records skips the pass; otherwise it is 17 clocks a tile and a single-beat write a join (300 tiles:
  about 5,000 clocks, 50 µs at 100 MHz). The renderer is unchanged: it sees one chain a tile, in the chip's order.

**What the core still does not draw as the specification has it** (frames `known_plane` and `known_textures`,
which fail in the bench: `make -C sim/vr2_core known`; none of it is in the self-test):

- a background plane whose corners differ in colour: the core fills it with the first corner's (R4; SPEC_VR2 §6.2
  has the gradient). Every saved frame of the titles at hand has the three alike;
- YUV422 twiddled: the core pairs a texel with the one below it, the specification with the one beside it (the
  pair's two halves are two texels apart in the twiddled order). In rows, as a video frame lies, it is right;
- with the stride, texels past the row's length (a texture's columns from the stride on): the core reads other
  texels than the next row's. Within the row, as a title uses it, it is right (`syn_tex` has such polygons);
- a texture that runs past the texture memory's end: the core reads on, the model starts again at offset 0.

**What the specification's text lacked** and has now (SPEC_VR2 v0.8, PV24; the model and the core did all of it
before): a frame's state changes are limited to 2,048; a triangle of the fan with a corner's 1/w not above 0 is not
drawn; an infinite 1/w or texture coordinate is not defined (the model stops on one).

**Two unit benches were out of date.** `sim/vr2_vol` had failed since 2026-12-08: the walk has read a record's W
plane two clocks after its start since the packed records (section 8), and the bench changed its inputs the clock
after; it holds them now and passes again. `sim/vr2_state` now expects the class bits in the index. Every bench of
`sim/` run again (2026-12-19): 30 pass; the four GL-side ones kept for their files do not build, as known; and two
more belong with them, which the split's note had counted as passing: `sim/quad_coverage` and `sim/quad_planes`
expect the GL core's walk (its early depth rejection and order) and fail against this tree's walker, on the tree
of the split too. The whole-core runs are what checks the walker here. (All six went out the same day: section 18.)

**The clock, once more.** The worst paths of the core's clock in four builds of this tree with the two corrections
(seeds 887, 888, 890, 909: `report_timing` to that clock, 400 paths each): each build misses somewhere else (the
record reader's snapshot queue, the texture taps into their FIFO, the volume walk, the VQ fill's address, a write
queue's reload), as every look before found. One group comes back in three of the four, with 100 to 330 endpoints
each time, 0.44 to 0.51 ns short: the sort buffer's insert, from the fragment's delay line through four depth
comparisons, their sum and the four entries' selects into the word written back. The comparisons are now made a stage
earlier, on the stored word as the RAM gives it (`vr2_sort_buf.sv`: four flip-flops more, the same values a clock
sooner; `sim/vr2_sort` and the 58 runs pass).
With it the group was gone from three builds' lists (0, 1 and 1 endpoints left). The same count over eleven builds
(six without that change, five with) then had the walker's row bookkeeping in front, in five of them: whether a quad
is the row's last column, compared from `cur_qx` each clock, chose the operands of the six 40-bit sums that step the
edges' values. The walker now keeps that bit, and the one for the record's last row, beside `cur_qx` and `cur_qy`
and writes them with them (`quad_coverage.sv`: the comparisons were there for `gen_last` already). And the scanout's
snapshot compares its 171 bits a clock ahead of its enable (`vr2_scanout.sv`, in two builds' lists). What is left in
several builds is not of that kind: the volume walk's row step (four builds), record words into the plane
registers and the memory port's data into its readers' registers, which are a flip-flop to a flip-flop and short
only by their routes.

**On the device** (2026-12-19, the dev card; each frame twice, the last row three times):

| Core | Frames | Right of 18 |
|---|---|---|
| seed 879 of section 16, before the corrections | a first packing, punch-through before translucent in every frame; 133.3 MHz | 1: `syn_flat`, the untextured one |
| the same | that packing without 4-bit palettes, YUV422 and "table 2" fog | 18 |
| seed 909 with the two corrections (md5 47e0eb7c...), lists still in the order sent | the frames as they are, most with punch-through last; 133.3 MHz | 7: `syn_mip`, `syn_order`, `syn_fog`, `syn_fog2`, `syn_deep`, `syn_odd` and `syn_mip` as a field, the ones that send punch-through first or have none |
| seed 914 with the list classes too (md5 032acdb4...) | the same frames, at each of the four clocks in turn (`--core`: 100.0, 109.1, 120.0 and 133.3 MHz measured) | 18 at every clock |

**Seed 914 on the device** (the tree with the two corrections and the list classes, without the sort buffer's
change; slack at the slow corner: the core's clock -0.717 at 100 MHz, the framework 1.698, HDMI 0.120, hold 0.041;
41,341 ALMs, no more than before), at 133 MHz as section 16's checks:
- the 49 arcade renders replayed through the ring: every one the model's picture to the pixel, the heaviest (render
  9900) 1.78 million clocks, as on seed 879: the classes cost the renderer nothing that shows;
- the arcade attract mode for 175 s (the arcade port's build 78), whole frames: 59.7 to 59.8 frames a second in the windows of
  600 frames after the first, 57.4 in the last (the busiest street: 27 V-blanks lost, three with the core still
  drawing, eighteen with the game thread over 15.5 ms; seed 879: 57.3, 28, four, twenty-one);
- the Dreamcast game for 90 s (the Dreamcast port's build 44), whole frames: 59.7 in every window after the first;
- the core's clock 133.33 MHz before and after.
- the arcade attract mode for 30 minutes more (106,415 frames, 177 windows of 600): 150 windows at 59.7 or 59.8
  frames a second, 13 at 59.5 or 59.6, 13 between 56.5 and 59.2 (the busiest street, once a loop of the attract
  mode) and the first; 847 V-blanks lost in all, 25 of them with the core still drawing; no stop, the clock
  133.33 MHz at the end.

**The builds of the day** (slack in ns at the slow corner, the core's clock analysed at 100 MHz; "usable" has HDMI
and hold met):

| Tree | Seeds | Fitted | Usable | The core's clock, the fitted ones |
|---|---|---|---|---|
| the two corrections | 887 to 893 and 903 to 910 (the rest stopped for the next ones) | 8 of 12 | 888, 909 | -0.636 to -1.352 |
| + the list classes | 911 to 920 and 922 (the rest stopped) | 7 of 11 | 914, 920 | -0.453 to -2.723, and one at -12.8 |
| + the sort buffer's change | 927 to 942 | 8 of 10 reported | 931, 932, 936, 938 | -0.695 to -1.555 |
| + the walker's and the scanout's | 943 to 958 | 7 of 13 reported | 947, 948, 955, 956 | -0.257 (948), -0.258 (954), -0.715 to -1.125 |

The list classes cost no area that shows (41,188 to 41,465 ALMs in every tree). No build meets 100 MHz on the
core's clock; with the three timing changes two of seven fitted seeds are a quarter of a nanosecond short, where
the trees before them had their best at 0.45 to 0.7.

**Seed 948** (the tree as it is: md5 c4a9ceaa..., the core's clock -0.257, the framework 2.004, HDMI 0.042, hold
0.040; 41,312 ALMs) on the device:
- the self-test at each of the four clocks, every frame three times: 18 of 18 at 100.0, 109.1, 120.0 and 133.3 MHz;
- the 49 arcade renders at 133 MHz: every one the model's picture to the pixel, the heaviest 1.77 million clocks;
- the arcade attract mode for 175 s, whole frames: 59.7 to 59.8 frames a second, 57.8 in the last window (23
  V-blanks lost, three with the core still drawing);
- the Dreamcast game for 90 s, whole frames: 59.7 in every window after the first;
- the core's clock 133.33 MHz before and after.
- the arcade attract mode for 30 minutes more (106,466 frames, 177 windows of 600): 157 windows at 59.7 or 59.8
  frames a second, 8 at 59.4 to 59.6, 11 between 57.5 and 58.8 (the busiest street, once a loop) and the first; 796
  V-blanks lost in all, 34 of them with the core still drawing; no stop, the clock 133.33 MHz at the end.

## 18. What was the GL core's alone, taken out (2026-12-19)

The split of 2026-12-15 left the driver, Pinedra Collection and the old framework behind and kept the rest as "the
shared base". Part of that was not shared at all: it was the GL core's, and stood in this tree unused or failing.


**Out:**

- **Benches that expected the GL core.** `sim/quad_coverage` and `sim/quad_planes` (the GL walk: early depth
  rejection, its order), `sim/tile_renderer` (its own target drives the GL renderer), `sim/own_top` (the framework
  with a stand-in core) and the part of `sim/own_ar` that used it. `sim/own_top` was tried first: its stand-ins
  for Intel's blocks already had this core's two PLLs, and with the six pins this core has more it built and ran,
  then failed where the core's requests for option bits are answered (this top level passes them between two
  clocks) and did not reach its end in its 4 s. `sim/own_ar` keeps its own bench, the HDMI picture's stages
  (`make -C sim/own_ar`, passes); the two fault scripts (`sim/own_ar/faults.py`, `sim/own_yc/faults.py`) lose the
  28 faults that only the whole framework's bench could catch.
- **`sim/core_ring`,** but for what `sim/vr2_core` took from it: the testbench (`sim/vr2_core/tb_core_ring.sv`),
  its profile's reader (`budget.py`) and where the ring, the control block and the bin heap lie
  (`ring_layout.py`, which the bench's generator, `tools/core/pack_ring_frame.py`, `run_ring.py` and the
  self-test's packer read). Its golden scenes through the ring, their check of the bins and the GL game traces went.
- **Units this core never instantiates,** with their benches: the GL scanout (`rtl/core/scanout.sv`,
  `sim/scanout`; its reference of the analog modes is now `sim/vr2_scanout/scan_ref.py`, which that bench always
  used), the vertex fetch (`rtl/core/vtx_fetch.sv`), Pinedra's texel addressing (`rtl/texture/tex_tap.sv`,
  `sim/texaddr`) and the GL tile lane (`rtl/tile/tile_lane.sv`, `sim/tile`). Three of them were in the build's
  file list and compiled into nothing; their probe wrappers went with them (`rtl/probe/fmax`).
- **The GL driver's model** (`model/pinedra/gl`: the driver, its ordering of translucent draws, its traces) with
  its three test files and the two trace tools; the device tools of the GL core's golden scenes and the studies of
  its game frames (`tools/core/run_frame.py`, `scene_image.py`, `device_session.sh`, `test_pattern.py`,
  `hidden_pixels.py`, `rect_model.py`, `sprite_trim.py`, `walk_model.py`, `walk_split.py`); `run_ring.py`'s
  golden-scene mode.

**Stays, because this core stands on it:** `doc/SPEC.md`, the specification of 2026-10-24 ("version 0.1"), which
`doc/SPEC_VR2.md` is written on: the sources, the model and the variant's documents cite its sections some 200
times (setup §9.3, frames §4.3, the texture unit §9.8, the per-sample operations §9.10), and its decisions (D28, D29, D19) as often again.
Its first lines now say which parts this core uses and which are the GL core's. Likewise `doc/CORE.md`,
`doc/TIMING.md` and `doc/FRAMEWORK_INTERFACE.md`; `doc/BUDGET.md` and `doc/TIMING_LOG.md` are the GL core's
measurements and the log up to the split, which the shared units' comments and this document cite, each now with a
note of what it is here. The model in `model/pinedra/` with its golden scenes and tests (the variant's model draws
with it), the shared units' benches, the probe files.

**Checked:** seed 948 compiled from the tree after the removals gives the same core file as before (md5
c4a9ceaa..., the same slacks and 41,312 ALMs); the self-test's packed file is the same bytes (md5 0a28bfa0...);
the whole-core bench rebuilt from the shorter file list draws the 58 runs as before; every bench that has a
Makefile passes (28 with `sim/own_ar`, and `sim/vr2_core`); the model's tests pass (79: the 63 that went were the
GL driver's).

**Not touched:** `fpga/confstr/cores.txt`, `sdk.txt` and `proto_quake2.txt` (Pinedra
Collection's and the SDK's strings, which `fpga/own/build.sh cores` reads), `fpga/own/README.md` (the framework's
own account, with the GL repository's history in it), the probe projects (`fpga/probe`, `rtl/probe`,
`tools/probe/fmax_*`), `sim/fog_alpha` (a bench's files without a Makefile, as at the split).

## 19. For a public tree: the core's own name, the documents without what is private (2026-12-19)

**The name.** The core called itself "Pinedra", as the GL core's plain build does, and saved its options in the same
file. Its string is now "Pinedra SPEC VR2" (`fpga/confstr/pinedra.txt`; the file `Pinedra_SPEC_VR2.rbf`, the
options `config/Pinedra SPEC VR2.CFG`). A name is the string's first field and not part of the fit, but the build
script swaps a string only in a compile that met every clock, so seed 948 was compiled again whole.
`sim/own_ctl`'s check of the string's file no longer counts the name's letters; the self-test's `--core` writes the
clock's code into the new options file.

**The documents.** `tools/public_export.py --check` found some 400 places in five documents that a public tree is
not to hold: who decided what in whose words, the build hosts' names, paths on the machines here, the ports' file
and program names. They are reworded at the source: a decision stands as a decision with its date, the hosts are
"the build host" or A, B and C, work files are under `$PND_WORK` or simply "outside the repository", a port's
program is "the arcade port's build 78". `doc/BUDGET.md` and `doc/TIMING_LOG.md` go into a public tree too, since
19 of its files cite them. The check now finds nothing in 302 files.

**Seed 948 under its name** (the same tree and seed, md5 f154f658...): the same figures to the last digit (the core's
clock -0.257, the framework 2.004, HDMI 0.042, hold 0.040; 41,312 ALMs), since the string is no part of the fit. On
the device: the self-test with `--core`, which now sets the clock through `config/Pinedra SPEC VR2.CFG`, 18 of 18 at
100.0, 109.1, 120.0 and 133.3 MHz, three times each; the 49 arcade renders to the pixel at 133 MHz; the arcade
attract mode for 175 s in whole frames 59.6 to 59.8 frames a second in every window after the first, the Dreamcast
game 59.7.

## 20. The OSD's "CRT visible area" and the picture's width (2026-12-19)

The core's OSD has the Video page of the GL core. Its "CRT visible area" line (the option word's bits 24:20) is
read there by the GL driver, which then draws fewer pixels. This core narrows the picture by its video clock
instead and keeps the 640 pixels (R8), and it takes the width from the control block's 0x48 alone, under that
word's tag. So with a program that does not write the word the line did nothing: with the options saved as 90 %
the core loaded at the full width (the video clock's measure at +0x80: 0x3FFFF, width 0). The position and the
flicker filter were the OSD's all along, while 0x48 has no tag (`core_top.sv`).

**Now, in a program's runtime** (no compile; the port kit's `pnd_vr2.c`, runtime 0.1.1). The runtime keeps 0x48 as
the OSD has all four values (the width, the position's two, the filter), with the tag, because a word with the tag
is taken whole. It looks when the core is turned on and at every 32nd frame. Bit 31 of the word, which the core
does not read, marks a word written this way; a word that has the tag without the mark is someone else's (Pinedra
Collection's daemon writes the position for its titles, whose OSD hides these lines) and is left alone. On the
device, the options saved as 90 % wide, 4 pixels right, a line up and the light filter (0x00A7E202): the word
0x80A11F02, the video PLL at width 10 and 3.6000 of the framework's clocks a pixel (27.78 MHz, 25 MHz / 0.9), in
both ports (the arcade port's build 80, the Dreamcast port's build 46), each at 59.7 frames a second as at the
full width; a word given the tag by hand before the program started stayed as it was.

**With the next compile, in the core.** The width from the option word's bits 24:20 whenever 0x48 has no tag, as
the position and the filter are taken (`cmd_proc.sv`'s `analog_w`, `core_top.sv` beside `pos_h`), a value above 20
as 0. That core gets a level of its own (2) and its own version number: the OSD's V line and 0x58 still name the
GL core the shared parts came from (1.6.2). A runtime that copies the values is harmless beside it.

The same compile makes 133 MHz the GPU clock a core without saved options starts with (decided 2026-12-19: it is
the clock this core is meant to run at). Today that is the option's first entry, 100 MHz: read on the device with
the options file taken away, 0x1FFFF at +0x88, and 0x2AAAA with a file whose byte 8 is 3. Until then a release
carries such an options file beside the core.

**Still to come:** the narrowed picture seen on a CRT.

## 21. HDMI modes whose pixel clock is not between 133 and 200 MHz (2026-12-19)

A tester of the beta (20261219, seed 948) reported the same evening: with `video_mode=8` his display shows the
core, with `video_mode=1440,1080,60` or `1280,1080,60` it says "unsupported", out of range. It is the core's fault,
and every load shows it.

**Measured** on the dev card (a section for the core put behind MiSTer.ini for each case and taken away after, the
menu core and then the core loaded, the refresh rate read at the HDMI transmitter from its vertical sync flag against
the ARM's clock, twice, 9 s apart; the GPU clock at 133 MHz):

| MiSTer.ini | main asks for | sent | loads |
|---|---|---|---|
| `video_mode=8` (1920 x 1080), `vsync_adjust=0` | 148.5 MHz, 60.00 Hz | 60.00 Hz | 2 of 2 |
| `1920,1080,60,cvt`, `vsync_adjust=1` (the card's own) | 59.97 Hz | 59.97 Hz | 2 of 2 |
| `1440,1080,60`, `vsync_adjust=0` | 106.5 MHz, 59.91 Hz | 79.89 Hz | 4 of 4 |
| the same with `vsync_adjust=1` and `2` | 59.97 Hz | 79.96 Hz | 6 of 6 |
| `1280,1080,60`, `vsync_adjust=0` | 95.75 MHz, 59.85 Hz | 99.75 Hz | 4 of 4 |
| the same with `vsync_adjust=2` | 59.97 Hz | 99.96 Hz | 3 of 3 |
| `video_mode=0` (1280 x 720, MiSTer's default) | 74.25 MHz, 60.00 Hz | 120.00 Hz | 2 of 2 |
| `video_mode=4` (1280 x 1024) | 108 MHz, 60.02 Hz | 80.02 Hz | 1 of 1 |

The transmitter's PLL is locked in all of them: a steady picture at the wrong rate.

**What it is.** Main sets a pixel clock as M.K (the VCO) and the output counter C, with C the smallest that puts
50 MHz x M.K at 400 MHz or more: 3 for 133.3 to 200 MHz, 4 below that down to 100, 5, 6 and so on. The rates sent
are the asked ones times C / 3: 4/3, 5/3, 6/3. M and K arrive (the rate follows `vsync_adjust`'s trimming), C does
not: the HDMI PLL keeps the 3 it is compiled with (148.5 MHz). It is what `gpu_clk.sv`'s head has said since
2026-12-08 of its own PLL: the PLL Reconfig block's C counter numbers go through lookup cells the fitter fills for
one PLL, and three PLLs share the block here. `gpu_clk` and `vid_width` write M and K only for that reason. Main's
writes for the HDMI PLL were left as they are, and nobody looked at an HDMI mode with another C: the dev card's
MiSTer.ini gives every Pinedra core 1920 x 1080.

Not measured: since when. The older builds on the card still carry Pinedra Collection's name, Collection's daemon
loaded Collection over the first of them, and the run was ended there.

The GL core does not have it: its PLL Reconfig block is the HDMI PLL's alone and its core PLL has no reconfiguration
port. Measured there on 2026-12-20 (core 1.6.3 at 125 MHz): 1280 x 720 with C 6 and 640 x 480 with C 16 at 60.0 and
59.9 Hz, a mode of 106.5 MHz with C 4 at the rate its timing asks.

**Until the next compile:** `video_mode=8` (or any mode of 133.3 to 200 MHz) for the core in MiSTer.ini, and a line
for it in the release's known limits.

**The repair, built as a test (2026-12-20; in the tree with core 0.2.0, section 22).** The HDMI PLL
gets a PLL Reconfig block of its own again, as in the GL core and in MiSTer's framework, so that the fitter fills
that block's cells for this PLL alone; the video PLL and the core's PLL share a second block, with M and K only.
`pinedra_top.sv` alone changes: `vid_mode`, `vid_width` and `gpu_clk` are as they were. The HDMI sequence is out of
the sharing with it (section 16's waiting behind `gpu_clk`), and `vid_mode`'s watchdog resets the HDMI PLL's block
alone; the second block is reset once, after configuration.

A block is 1,000 ALMs, and the device was 99 % full with one (41,312 of 41,910): with a second whole block the fitter
wants 4,217 LABs of 4,191. Intel's core has the cells of its counter lookup marked not to be touched, so nothing of a
block goes by itself. What does go is what no write can reach: the second block's address is put together from two
bits of its masters' (0, 2, 4 and 7 are all they write), and the counters, the phase shift, bandwidth and charge
pump leave the build: 202 look-up tables and 136 registers instead of 1,421 and 593. The HDMI block keeps everything
main writes (a write to the phase shift or above 15 is turned to the status register). The design: 41,379 to 41,450
ALMs in three seeds.

On the dev card, seed 1012 of that test (not a release's timing: the HDMI clock 0.015 ns short, the worst 0.6), the
modes set with main's `video_mode` command, so that no file of the card changes, and the reading at a real-time
priority:

| mode | C | asked | the released core | the test build |
|---|---|---|---|---|
| 1920 x 1080 | 3 | 60.00 Hz | 59.99 | 60.00 |
| `1440,1080,60` | 4 | 59.91 | 79.88 | 59.89 |
| `1280,1080,60` | 5 | 59.85 | 99.75 | 59.89 |
| 1280 x 720 | 6 | 60.00 | 119.99 | 60.00 |
| 1280 x 1024 | 4 | 60.02 | 80.03 | 60.02 |
| 640 x 480 | 16 | 59.94 | 319.70 | 59.93 |

The analog widths (0, 4, 10, 12, 15, 18 and 20 percent: 25.000 to 31.250 MHz, read at 0x80) are right in both, the
core's clock is 133.3 MHz in both, and the self-test passes on the test build at all four clocks, 18 of 18.

**With core 0.2.0** (section 22): this change, a sweep for a seed of a release's timing, and the table above on
that seed. And into the checks of a build from now on: one HDMI mode with C other than 3 (`video_mode` through main's
command file does it without a change to the card).

## 22. Core 0.2.0, level 2 (2026-12-20)

The next compile after the beta of 2026-12-19 (core 1.6.2 by its OSD, level 1, seed 948), as one piece of work:

| | what | where |
|---|---|---|
| the HDMI clock | a PLL Reconfig block of its own for the HDMI PLL, a second, cut down to M and K, for the video PLL and the core's (section 21) | `fpga/own/pinedra_top.sv` |
| the interface level | the control block's 0xC0 written after reset beside 0x10: "PVR2", the level, 20 (Pinedra's rule for all its cores, `doc/CORE.md` section 6, "Levels") | `rtl/core/cmd_proc.sv` (`S_IFL`, `IFACE`), `core_top.sv` |
| level 2 | SPEC_VR2 v0.9, PV25: nothing a port sends; a port made for level 1 runs unchanged | `core_top.sv` `VERSION` |
| the core's own version | 0.2.0 in the OSD's V line and at 0x58: MAJOR 0 while the core is a beta, MINOR the level, PATCH a fix or another seed (chosen 2026-12-20). The builds of level 1 said 1.6.2, the GL core's | `core_top.sv` `VER_*`, `fpga/confstr/pinedra.txt` |
| the width from the OSD | the Video page's "CRT visible area" (option bits 24:20) taken by the core while 0x48 has no tag, as the position and the filter (section 20) | `core_top.sv` (`vid_width` beside `pos_h`) |
| 133 MHz without saved options | the GPU clock's option moved to bits 67:66 with its list from 133 MHz down; bits 65:64, the list from 100 MHz up, are left unused, so an options file saved for a build of level 1 (the beta's, with 3 for 133 MHz) chooses nothing here | `pinedra_top.sv` (`gc_code`), `fpga/confstr/pinedra.txt` |

With it, outside the core: `tools/vr2/selftest.py --core` writes the clock for both kinds of build (the options
file's byte 8, bits 1:0 and 3:2) and says when the core does not run at the clock asked; the port kit's runtime
0.1.4 leaves 0x48 alone on a core of level 2 (the core follows the OSD by itself) and its start animation names the
core's version there instead of its level.

Before the builds: `make -C sim/vr2_core syn`, seventeen of seventeen; `run FRAME=4500`, 0 of 153,600 words; the
testbench now also reads 0xC0 and 0x58 after the identity. `tests/run_tests.py`: 81.

**On the device** (2026-12-20, seed 3006 of the seeds below, the first with about the beta's timing: a fault in the
new parts would have made every seed after it worthless). Nothing on the card is changed for good: the HDMI modes
are asked through main's `video_mode` command, the saved options are rewritten for single loads and put back.

| | result |
|---|---|
| identity | "PVR2", level 2; 0xC0 holds the tag, 2 and 20; 0x58 holds 0.2.0; 0x48 is 0 after reset, whatever stood there |
| the clock a core starts with | 133.3 MHz with the beta's options file (byte 8 = 3), with no file, and with bits 65:64 at 0 and 1; bits 67:66 at 1, 2, 3 give 120.0, 109.1, 100.0 MHz |
| the width from the OSD's option | 10, 20 and 1 give a video clock of 27.778, 31.250 and 25.253 MHz, 25 and 31 give the full width; a program's word at 0x48 (4 %) goes before the option, and the option holds again when the word's tag is taken away |
| a program's width (level 1's way) | 0, 4, 10, 12, 15, 18, 20 %: the video clock right to 1 kHz |
| HDMI | 1920x1080, 1440x1080, 1280x1080, 1280x720, 1280x1024, 640x480: 60.00, 59.90, 59.85, 59.99, 60.01, 59.93 Hz sent, the rates asked |
| forty loads | every one up, at 59.96 to 59.98 Hz and 133.3 MHz |
| the self-test | 18 of 18 at 100, 109.1, 120 and 133.3 MHz |
| the two ports (runtime 0.1.4) | 59.5 to 59.7 frames a second in whole frames, both; the start animation says "core 0.2.0"; 0x48 left at 0 |

A seed is a build of its own, so the one that goes out gets the same runs. Seed 3059, the best of the first two
hundred, had them the same morning: every row as above (the HDMI rates within 0.01 Hz of these, forty loads up, 18
of 18 at all four clocks, the ports at 59.5 to 59.7), and the start animation's frame, drawn by the core, the same
as seed 3006's pixel for pixel.

Not checked: the OSD as it looks, the narrower picture on a CRT, and "Quit to Pinedra Collection" (Collection's
daemon acts on the cores in its list, and this one is not in it yet). For the day it is: the daemon writes 0x48 with
its tag for Collection's games, position and filter, with 0 in the width's bits, and under the tag the core takes the
word's width, not the option's. Collection's own "CRT visible area" has to reach 0x48 [24:20] then.

**Seeds.** The beta's seed was the best of sixteen with 0.26 ns missing. For this one the compiling goes on, on
both build servers, until a seed has positive timing or the seeds run out (the GL core once needed seventy).

What the first 32 seeds showed, compiled as before (`tools/probe/own_sweep.sh` with a list, sixteen at a time on one
server and eight on the other):

- **About four seeds in ten do not route.** "Can't fit design in device", after the router gave up on congestion.
  The beta's sixteen had eight such. The design fills the device (41,300 of 41,910 ALMs, the router's peak use 66 to
  76 % of a region's wires), and the fitter adds some 4,000 ns of wire to the GPU clock's own paths for their hold
  time, which the beta's build had as well.
- **The long compiles are the bad ones.** Where eight ran at a time, a seed within 0.7 ns of the target took 25 to
  29 minutes; the ones that took 37 and 45 came out 4.1 and 8.2 ns short. Four of sixteen on the other server were
  still in the router after two hours.
- **A list waits for its slowest seed.** Those four kept up to twelve places idle for an hour.

So `tools/probe/own_pool.py` since: each place takes the next seed when its last one is done, and a compile over a
time limit is ended (40 minutes where eight run at a time, 50 where sixteen do). It stops by itself at a seed whose
worst setup and hold slack are both not below 0.

**A lost connection.** In the pool's second hour the network between the workstation and both servers went for a
minute, and the calls of four compiles came back without a result. The compiles went on on the servers. The pool took
the empty rows for seeds that did not route and started four more: ten compiles ran where it was set to eight, the
four had no time limit any more, and two of them came out with results that the pool never saw (0.38 and 1.19 ns
short; a positive one would have been missed the same way). Since then the pool goes by the server, not by the
connection. A call that comes back without the server's word that the compile ended is followed up there (a compile
is its container, which has the seed's copy mounted), waited for, and its row read from the table. A pool that is
started again takes up the compiles it finds running and reads the rows of those that ended meanwhile, so it can be
ended and started at any time. A seed that gives nothing within three minutes was not compiled: it is tried again,
and after three tries the pool stops instead of using up its seeds on a server that does not compile.

**What the seeds came to** (2026-12-20, noon). 388 seeds were compiled by then, 2001 to 2254 on one
server and 3001 to 3158 on the other, less the 24 still in the fitter:

| | seeds |
|---|---|
| came out with a result | 214 |
| of them with hold met on every clock | 128 |
| did not route | 86 |
| ended for their time (82 at the limit, 6 by hand) | 88 |

None has positive timing. The best with hold met, by the worst setup slack, which is the GPU clock's at its 100 MHz
target in every one of them (ns):

| seed | GPU clock | HDMI clock | worst hold | ALMs |
|---|---|---|---|---|
| 3119 | -0.104 | 0.089 | 0.002 | 41,267 |
| 3059 | -0.140 | 0.099 | 0.082 | 41,412 |
| 2127 | -0.149 | 0.211 | 0.050 | 41,361 |
| 2105 | -0.246 | 0.160 | 0.005 | 41,395 |
| 2067 | -0.261 | 0.127 | 0.080 | 41,334 |

Seed 2169 has -0.138 on the GPU clock and on the HDMI clock; 2106 and 3037 have -0.127 and -0.199 and miss hold by
0.015 and 0.019. The beta's seed 948 had -0.257. Going by how the best eight are spread (about 2.7 times fewer seeds
for every 0.08 ns), a seed at 0 is one in about a thousand of this tree: seeds alone will not make it timing-clean,
and the next gain has to come from the design (the 4,000 ns of wire that the fitter adds for hold in the GPU clock's
domain, and the 98 % of the device in use, are where to look).

**The slack does not say which seed holds 133 MHz.** Seed 3119 was taken for its slack, the best in every corner of
the analysis (in the fast ones too: its slowest path is 6.5 ns there, seed 3059's 7.0). On the device it passed
everything but the self-test at the clock the core starts with:

| seed | 100 MHz | 109.1 MHz | 120 MHz | 133.3 MHz |
|---|---|---|---|---|
| 3119, first run | 18 of 18 | 18 of 18 | 18 of 18 | 11 of 18 |
| 3119, second | 18 of 18 | 18 of 18 | 18 of 18 | 6 of 18 |
| 3059, right after it | 18 of 18 | 18 of 18 | 18 of 18 | 18 of 18 |
| 3119, third | 18 of 18 | 18 of 18 | 18 of 18 | 6 of 18 |

The wrong frames have single tiles wrong, up to nineteen of three hundred, some in one drawing of three and more of
them as the board warmed: paths too slow for 7.5 ns. They are not the paths the analysis has as its slowest, or seed
3059 would fail first. So the slack at the 100 MHz target ranks the seeds for 100 MHz and not for the clock the core
runs at, and a seed is chosen by the self-test at 133 MHz, among those whose analysis is near the target. Which
paths they are was not looked for. (A guess: paths through a hard block, the memory bridge, a RAM or a multiplier,
whose share of the delay does not shrink on real silicon the way wire and logic do.) Both games ran on seed 3119 at
their frame rate and the start animation's frame came out right: a build can look well and still draw wrong tiles.

**The seed that goes out: 3059** (2026-12-20, chosen with these figures). 0.14 ns short on the GPU clock at
the 100 MHz target, hold met by 0.08 ns, every other clock positive; the beta's seed was 0.26 short. On the device it
had the whole of the table above twice, and after the runs of the table before this one, with the board warm, every
frame of the self-test sixty times at 133.3 MHz: 1,080 drawings, all right. The seeds go on to the end of their
ranges (2400 and 3300) in case one comes out with positive timing; it would have to pass the same runs.

**Two seeds with positive timing after all** (2026-12-20, afternoon). The seeds went on to the first one clean on
every clock, seed 3200, the 207th on its server, and of the compiles left to finish on the other, seed 2328 came
out clean as well. All in all 534 seeds:

| | seeds |
|---|---|
| came out with a result | 306 |
| of them with hold met on every clock | 179 |
| did not route | 116 |
| ended for their time (106 at the limit, 6 by hand) | 112 |

| seed | GPU clock | HDMI clock | worst hold | ALMs |
|---|---|---|---|---|
| 3200 | 0.039 | 0.083 | 0.015 | 41,398 |
| 2328 | 0.028 | 0.203 | 0.004 | 41,364 |

So a clean seed is about one in 270 of this tree, not the one in a thousand that the best eight of the first 388
suggested: the extrapolation from so few was too dark by a factor of four. Seed 3200 on the device, the same
afternoon: every row of the table above (the six HDMI modes at their rates, forty loads up, the ports at 59.7), the
self-test 18 of 18 at all four clocks, and every frame sixty times at 133.3 MHz, all right. Seed 2328 was not put on
the device. The core that went out in the morning was seed 3059. Seed 3200 replaced it the same day (the release
"beta 20261220b"): the same source and the same version, 0.2.0, since a number of its own would have meant another
compile and another fit. It is the first build of this core that meets its timing on every clock.

**The self-test's own fault, found on the way.** With `--core` it opened MiSTer's command file with an open that
waits for a reader. MiSTer makes that file anew each time it starts, which it does behind every core's load, and an
open begun in that moment waits on the old file for good: a run stood for 25 minutes behind another script's load of
the menu core, with the clock setting it had written still in the saved options. It opens without waiting now and
tries for ten seconds, and a kill or a closed session puts the saved setting back as an interrupt always did.

## 23. The analog width set by eye (2026-12-20)

The width (R8) had a value and no way to choose it but numbers: the OSD's "CRT visible area" or a program's write of
0x48. `tools/vr2/adjust.py` is the way to see it. It runs on the MiSTer with the core loaded and no game: it draws a
test picture whose outermost pixels are marked (two yellow columns left and right, two rows at the top and the
bottom, marks every 8 pixels from the sides), the pad's left and right change the width a percent a step, A keeps
the value and B puts the word back as it was found. The value kept is a line of Pinedra Collection's settings
(`vr2_width=N`, 80 to 100, in `settings/all.cfg`), which Collection's daemon writes into 0x48 at every load of this
core, so one value holds for every title of the core. Collection starts the tool from the core's folder
(`pinedra/vr2core/adjust.sh`) as it starts a title: the core is loaded for it.

The picture is made in the tool, as a title's frame is: one opaque list of 1,200 untextured rectangles, the eleven
registers the core reads, the background plane's polygon and the region array's first tile, and the frame's four
ring packets, a session started for each frame as the self-test does. No data file goes with it.
`tests/test_adjust.py` draws the same parameters with the model and finds every outermost pixel marked and no other.

On the device (seed 3200, the analog output at 31 kHz):

| | |
|---|---|
| the picture | the framebuffer read back is the model's, for two widths (CRC-32 over its 1.2 MB); the display word names the framebuffer just drawn: a frame sent this way is shown |
| a redraw | 15 ms at the ARM's stock clock (the fixed part of the list is made once, 100 ms); the two framebuffers take turns, the one on the screen is not drawn into |
| a step of the width | the core has the new width at the first read after the write, the video clock measured is the wanted one to 1 kHz (25.000, 25.253, 25.510, 25.773, 27.778, 31.250, 30.864 MHz for 0, 1, 2, 3, 10, 20, 19), and the field count never waits: at most 17.4 ms between two counts in the 1.5 s after a step, as with no step (17.1 ms, the reader's own 0.5 ms in it) |
| its ends | SIGTERM: the word back as found, status 3. The menu core loaded over it: status 75 after 1.5 s without a field counted, nothing written |

Not seen yet: the picture on a CRT while the width changes (whether the screen shows the PLL's change as more than
the picture's new size), and the pad, which is read as the input ring gives it (`doc/CORE.md` section 6) and tried
with made-up events only.

## 24. The first line counted one clock too long (2026-12-20)

A tester porting a game to the core reported that S-Video had no colour until MiSTer's `yc.txt` was given a line of
its own, and that main showed the video clock as 25.020 MHz where it is 25.000. The number led to
`fpga/own/vid_vmeter.sv`, which counts the core's video in the analog video clock for main (section 8.1 of
`doc/FRAMEWORK_INTERFACE.md`): `de1`, the first active line's data enable in video clocks, was one too many. The
count started at 1 in the data enable's first clock and went on in the clock after its last, because the flag that
ends it falls a clock late. 1,281 for the 1,280 clocks of a line at 15 kHz, 641 for the 640 at 31 kHz.

What main makes of it (`set_yc_mode`, `video_info`):

| | |
|---|---|
| the video clock it prints | `de1` x 100 MHz over the same line in the framework's clock: 25.0195 MHz at 15 kHz, shown as 25.02 |
| the colour carrier, a main that has the frame count | locked to the frame's clocks (W19, W20) and the field time: not touched by `de1` |
| the colour carrier, an older main | from that video clock: 0.078 percent low, 2.8 kHz at 3.58 MHz, and a TV shows no colour |
| the picture's width at 31 kHz | 641 pixels (at 15 kHz the count is halved and the bit is lost) |

`bp1` and `frame` were exact. The fix is one condition: the count goes on only while the data enable is up. A line
in `yc.txt` that sets the carrier for 25 MHz, the tester's way round it, holds for the full width alone: the width
(R8) changes the video clock, and main follows it by its own computation, not by such a line.

No bench instantiated the unit, which is how it stayed since the unit was written. `sim/own_vmeter` (new) gives it a
made-up video with registered syncs, as the scanout does, in seven kinds (480p, 240p and 480i at 15 kHz, a line of
one pixel, a pixel right behind the sync, small ones) and checks the three numbers to the clock, that they change
only with the toggle and that the toggle comes once a field. Before the fix it finds `de1` one too many in every
kind, after it nothing.

It is a change to the core and so a compile and a fit of its own: version 0.2.1 (PATCH, a fix: section 22). A program
sees nothing of it, the level stays 2. Before the builds: `make -C sim/vr2_core syn`, seventeen of seventeen, and
`run FRAME=4500`, 0 of 153,600 words.

## 25. The "GPU clock" line, not in the OSD of Pinedra Collection's titles (2026-12-21)

Since Pinedra Collection 0.46.0 the clock of this core is a row of Collection's settings (Settings, General, "GPU clock
(SPEC VR2)"): Collection writes the option word's bits 67:66 into the saved options of each of the core's titles,
and main gives them to the core at its load. The OSD's line set the same bits, so a title of Collection's had two
places for one setting, and the OSD's was the one a player finds while the game runs. A clock chosen there holds
until the core is loaded again and is nowhere in Collection's settings.

The line and the rule under it now carry `H0` in front of their `h5` (`fpga/confstr/pinedra.txt`): hidden where
the menu mask's bit 0 is set, which Collection's daemon does for Collection and its titles (the control block's
0x60, `doc/CORE.md` section 6), as it does for the Video page's lines. Main takes several such flags on one line. A
program started without Collection (a port being made, the self-test) has the line as before, and the bits are read
as before: only the menu changes.

It is the OSD's text alone, a memory's contents, but the memory is part of the fit: the seeds compiled for section
24's tree (342 by then, none with positive timing on every clock, the best 0.115 ns short) do not count for this
one, and the search started again from this tree. Core 0.2.1 is both changes.

Before the builds: `sim/own_ctl`, which reads the text as main does, passes; `make -C sim/vr2_core syn`, seventeen of
seventeen, and `run FRAME=4500`, 0 of 153,600 words.

**The seed: 6066** (2026-12-21). The search over this tree came to a seed with positive timing on every clock two
and a half hours after its start, the 99th of its seeds to end. The search stopped there and the compiles still
running were left to finish, 119 seeds in all:

| | seeds |
|---|---|
| came out with a result | 68 |
| of them with hold met on every clock | 37 |
| did not route | 27 |
| ended for their time | 24 |

| seed | GPU clock | HDMI clock | worst hold | ALMs |
|---|---|---|---|---|
| 6066 | 0.024 | 0.049 | 0.048 | 41,391 |

One clean seed in a hundred here, one in 270 for section 22's tree and none in 342 for section 24's: the three
trees differ by a condition and a line of text, so this is the spread of the draw and says nothing about the trees.

On the device it had the runs of seed 3200: the tag, level 2, interface level 20 and version 0.2.1 at 0x58; the
four clocks from the saved options' bits; the HDMI modes at their rates and the analog widths; forty loads, all up;
the self-test 18 of 18 at 100, 109.1, 120 and 133.3 MHz; both ports in whole frames at their rate (the Dreamcast
game 59.5 to 59.7 frames a second, the arcade game a frame every 16.73 ms); then every frame of the self-test sixty
times at 133.3 MHz, all right.

The line, as far as it can be read without eyes on the screen: started through Pinedra Collection (the seed's file
in the place of Collection's core for one start of its Crazy Taxi), the core runs as "p_Crazy Taxi" and the
daemon's word at 0x60 is 1 under its tag, mask bit 0, the bit the text's `H0` hides the line on. After the loads
without Collection the word was 0. The OSD itself nobody has looked at with this build.

What main prints as the video clock (section 24's 25.02 MHz) was not read on the device. Main prints nothing
unless `debug` is set in MiSTer.ini, and a main started by hand with its output in a file shows that: its start
lines and no line about the video.

Seed 6066 did not go out. The same morning a player's report showed that the start of every core since 0.2.0
can hang (section 26), and core 0.2.1 was held for the repair: its two changes go out with core 0.2.2.

## 26. A start that hangs: the block at rest without the video PLL's lock, and a K of 0 (2026-12-21)

A player reported a core that does not come up on a DE10-Nano (issue 1 of the public repository): the core loads
and its name is read, so the link on the framework's clock answers, but the tag, the level and the version at
0x10 and 0x58 stay 0, at every clock of the OSD. It is not every load: the first load of a cold board came up,
with a stable picture and the self-test right, and the loads after it did not, about eleven of twelve in all.
Two fits of core 0.2.0 behave alike there, and the GL core comes up at once. Section 16's dead loads were three
in a hundred on the board here.

Read again with that, the start has two faults. Neither can be shown on the board here, whose PLLs lock.

**The block at rest watches the video PLL, and nothing resets that PLL then.** Intel's block holds its wait up
whenever the PLL it is wired to has no lock, in the way of working it has after its reset and that the
sequences write: `slave_waitrequest = (slave_mode==mode_WR) ? ((locked === 1'b1) ? ... : 1'b1) : 1'b0`
(`altera_pll_reconfig_core.v` of Quartus 17.0), `locked` being the PLL's lock through three flip-flops. Section 16
took that in for a sequence that has the block. It holds at rest too, and at rest the second block is wired to
the video PLL (`from_pll2 = own_g ? from_gpll : from_vpll`). Both grants waited for the wait to fall; both
sequences' watchdogs count only once the block is theirs; the video PLL's reset came from `vid_width`'s watchdog
alone; `gpu_clk` asks with the core's clock already stopped, has no time-out there, and is not given the block
while `vid_width` asks. So a video PLL that stands without lock while the block is nobody's, behind the FPGA's
configuration or at any time later, left both sequences asking for good and the core without a clock. The first
beta did not have this: its one block watched the HDMI PLL at rest, which `vid_mode`'s watchdog resets. It came
in with the second block of core 0.2.0 (sections 21 and 22).

**A K of 0.** Both sequences write the multiplier's fraction as it comes out of the division: 0 for widths 0 and
20 (800 / 100 and 800 / 80) and for the clock code 0 (96 / 12), and 0.989 for width 11. Width 0 is what every
card starts with, so the video PLL was given a K of 0 at every load. Intel's PLL takes a K from 1 on
(`pll_hw.tcl` of Quartus 17.0: `gui_frac_multiply_factor ALLOWED_RANGES {1:4294967296}`) and the PLLs here are
compiled with 1; AN 661 recommends 0.05 to 0.95; and MiSTer's main never writes 0 to the HDMI PLL
(`k = ko ? ... : 1` in its `video.cpp`, with fractions below 0.05 and above 0.95 moved to the whole number
beside them). Section 16's three dead loads were all in the core PLL's first sequence, which wrote the code the
core then started with, 0: a K of 0. The second sequence of those loads, 133 MHz with a K of 0.667, never
failed. That was read as "a fractional PLL now and then does not lock again" and not connected with K.

**What the reporter's board says** (the same day, with the two test builds below; five loads of each from the
menu, the board warm, the tag cleared before each):

| build | came up |
|---|---|
| A, the start as released | 1 of 5 |
| B, with the two changes | 5 of 5, and the self-test 18 of 18 at all four clocks |

The wires of a dead load of A:

| wire | value |
|---|---|
| the second block's wait | up, the block nobody's |
| `vid_width` and `gpu_clk` | both asking; `gpu_clk` in its asking state |
| the video PLL, the core's PLL | neither locked |
| the HDMI PLL | locked |
| the core's clock | not let through, not running; the core held |
| the video clock | toggling (a PLL without lock still puts out a clock) |
| the PLLs reset for want of lock | neither |
| the clock code the PLL has | 0: no sequence ever began |

It is the first fault, to the wire. On that board the two fractional PLLs that get no reset behind the FPGA's
configuration, the video PLL and the core's, stand without lock after a warm load, and the one that is reset
with its block at the start, the HDMI PLL, locks. The board here differs only in that its PLLs lock by
themselves. No K was written in a dead load, so the K of 0 is not what stops that board; whether it has cost a
lock anywhere but in section 16's three loads is not known. In build B the new watchdog resets the video PLL
after 21 ms, `vid_width` is given the block, and when the block is `gpu_clk`'s and watches the core's PLL, the
watchdog `gpu_clk` has had since section 16 resets that one: the core starts some 45 ms later than on a board
whose PLLs lock by themselves. A warm load of B read back on that board shows just that: the block's watchdog
had acted and `gpu_clk`'s had, `vid_width`'s own had not, all three PLLs locked and the core at 133 MHz. Not done: a reset of the two PLLs behind configuration, as the HDMI PLL has it.
The watchdogs are what was tried on that board, and they also cover a lock lost later.

**The change (core 0.2.2).**
- `fpga/own/pll_share.sv` (new) has the second block's turns, taken out of the top level so that a bench can hold
  them, and a watchdog: a request that has waited 2^20 clocks (21 ms) on a block that is nobody's with its wait
  up resets the video PLL, and again after as many more.
- `vid_width.sv` and `gpu_clk.sv` keep K legal where their tables are made: a fraction below 0.05 is M with a K
  of 1, one above 0.95 is M + 1 with a K of 1. Widths 0 and 20 and code 0 are M whole with K 1; width 11 is 9
  whole, 28.125 MHz for 28.090, an eighth of a percent of the picture's width.
- The test build's wires (`PND_DBG_START`) are a new set for a core that never writes its tag: the block and who
  has it, the three locks, the parts of the core's stop, the clocks alive, whether the core's write reached and
  left the memory port, the clock code asked and had, the three watchdogs. `tools/vr2/vr2state.py` reads them on
  the MiSTer through the FPGA manager's input word and prints them by name; it writes nothing.

**The bench** (`sim/own_pshare`, new): `pll_share`, `vid_width` and `gpu_clk` wired as the top level wires them,
against a stand-in of the block whose wait is up without the lock of the PLL it is wired to, at rest too, and of
the two PLLs. Six cases: both PLLs locked behind configuration, with changes of width and clock after it; the
video PLL without lock from the beginning; the same and deaf to its first reset; the lock lost at rest before a
clock change and before a width change; the core's PLL without lock from the beginning. Every one ends with the
width and the clock asked for, the core's clock let through and the core let go; the watchdog resets the video
PLL only after its 2^20 clocks, never when the PLLs lock by themselves and never while a sequence has the block;
no K of 0 is written. With the watchdog's reset cut off (`+nowd`) the second case ends as the report does: both
sequences asking, the block nobody's, the core's clock stopped. `sim/own_vwidth` and `sim/own_gclk` check the
legal K (width 11 added).

**Two test builds for the reporter**, from core 0.2.1's tree with the wires: A with the start as released, B
with K written as 1 for 0 and the watchdog in a first form. On the board here both came up with every wire as it
should be, and each passed what a seed passes: the level's checks, the HDMI modes and widths, forty loads, the
self-test at all four clocks. B's watchdog did not act here, as it cannot on a board whose video PLL locks.

Before the builds: `sim/own_pshare`, `sim/own_vwidth`, `sim/own_gclk`, `sim/own_ctl`; `make -C sim/vr2_core syn`,
seventeen of seventeen, and `run FRAME=4500`, 0 of 153,600 words.

**The seed: 9038** (2026-12-21). The search over the repaired tree came to a seed with positive timing on every
clock an hour and a half after its start, the 37th of its seeds to end:

| seed | GPU clock | HDMI clock | worst hold | ALMs |
|---|---|---|---|---|
| 9038 | 0.005 | 0.242 | 0.061 | 41,391 |

On the device, section 25's runs: the tag, level 2, interface level 20 and version 0.2.2; the four clocks and the
widths from the saved options, width 0 and the clock code 0 now with a K of 1 (25.000 and 100.0 MHz measured);
the HDMI modes; forty loads, all up; the self-test 18 of 18 at 100, 109.1, 120 and 133.3 MHz and every frame of
it sixty times at 133.3 MHz; both ports in whole frames at their rate (the Dreamcast game 59.7 frames a second,
the arcade game a frame every 16.76 ms); started through Pinedra Collection the core runs as "p_Crazy Taxi" with
mask bit 0 set. The watchdog does not act on this board, so what it does on a board that needs it is known from
build B on the reporter's alone.

## 27. A frame's height is the frame before's (2026-12-21)

A second report of the same day, a picture that jumps and flashes on a 15 kHz CRT with the arcade Crazy Taxi: in
every other field the logo's polygons end at a line at half the screen's height and the background plane is
whole. Two things meet, both in the sequence of frames and neither in the drawing of a field.

- **The loop.** With the OSD's "15 kHz lines" on Auto the scanout interlaces only while the framebuffer has more
  than 240 lines (`vr2_scanout.sv`, `il_now`). A runtime that draws "fields while the analog output is interlaced"
  (the kit's `auto`, section 7) takes its cue from that: a whole frame makes the screen 480i, the runtime answers
  with a field, whose framebuffer has 240 lines, the screen goes 240p, the runtime answers with a whole frame.
  A change of mode every field. It needs the fields shown each on its own framebuffer, which the runtime does
  while the vertical sync follows the scanout: the OSD's choice, or no HDMI screen connected. With the vertical
  sync on HDMI it weaves the fields into one framebuffer of 480 rows and the screen stays interlaced.
- **The cut.** `cmd_proc` takes a streamed frame's scissor and the binner its tile rows at `VR2_TA_FRAME`, the
  frame's start, from the framebuffer's size as it stands, and the runtime sends a frame's `SET_FB` at its end:
  the size is the frame before's. Where every frame has the same size nothing shows. A whole frame behind a
  field is cut at line 240; the background plane, which no scissor touches, is not.

Both were read in the code first and then shown. On the MiSTer, the released program with the analog output held
at 15 kHz, the lines on Auto and the vertical sync on the scanout: of 180 fields in three seconds 91 were
interlaced and 89 not, 88 changes of mode, fields and whole frames by turns, and the core stopped inside thirty
seconds: a whole frame behind a field is drawn over seven tile rows its own lists never filled, and what older
frames left there can be a list without an end. The player's own test agreed: with the lines on Interlaced
neither fault, back on Auto both.

The runtime is where both are mended (the kit's runtime 0.1.6, the ports' 0.1.2; `doc/PORTING.md` chapter 12): a
field goes into its own lines of a framebuffer of 480 rows, so the screens are handed 480 lines whatever is drawn,
and a frame's `SET_FB` goes out before its parameters, as the self-test and the bench have always sent it (which
is why a whole frame behind a field passes there). With it every field of the same run was interlaced and the
game ran on. For the core it stays a note: the size a frame is drawn with should be its own wherever its `SET_FB`
comes.

## 28. The colour carrier alone, for a board with an encoder of its own (2026-12-23)

A report of the core in black and white on composite, with both Crazy Taxi programs, from a MiSTer-compatible
console whose composite and S-Video sockets have an encoder chip behind them. Its default is MiSTer.ini's
`vga_mode=subcarrier`: the chip makes the colour from R, G, B and composite sync and wants the carrier on the
vertical sync pin. The framework took command 0x41's words for its own encoder and passed over the last of them, P6,
which asks for this. So the colour encoder (section 24 has its carrier's history) was there and the carrier was not.
That this is the reporter's fault is read from the code and the console's documentation, and not confirmed yet.

The encoder's phase runs whether it is on or off, so the change is its top bit led out (`yc_enc.sv`, `o_car`), P6's
bit kept (`ctl_system.sv`, `yc_sub`), the conditions (`pinedra_top.sv`, `sub_on`) and the pin (`analog_out.sv`):
`doc/FRAMEWORK_INTERFACE.md` section 19.9. The GL core's framework has the same change, made there by hand.

The carrier is the video clock's (R8), so its edges fall on steps of 40 ns at the full picture's width and 32 ns at
80 %. Main takes the increment from the frame's clocks (W19, W20) and sends it again when the width changes, as for
the core's own encoder.

Shown: `sim/own_yc` and `sim/own_ctl` with the new cases, seven faults put in and caught. A fix, so PATCH: version
0.2.3, level 2 as before, nothing for a program to see.

**The seed: 10575** (2026-12-23). The search over this tree took 23 hours, the longest so far: the 754th of its
seeds to end and the 348th with a result (the others did not route or went over their time) was the first with
positive timing on every clock. Its spread is the earlier searches' (the best five between 0.13 and 0.19 ns short
on the GPU clock, as 0.2.0's and 0.2.1's were beside their hits); of all of them about one result in 140 had every
clock met.

| seed | GPU clock | HDMI clock | worst hold | ALMs |
|---|---|---|---|---|
| 10575 | 0.022 | 0.129 | 0.052 | 41,487 |

On the device, section 26's runs with version 0.2.3 expected: the tag, level 2, interface level 20 and the version;
the four clocks and the widths from the saved options; the HDMI modes; forty loads, all up; the self-test 18 of 18
at 100, 109.1, 120 and 133.3 MHz and every frame of it sixty times at 133.3 MHz; both ports in whole frames at
their rate (the Dreamcast game 59.7 frames a second, the arcade game a frame every 16.73 ms), with the figures
seed 9038 gave. The carrier itself is not among them: it comes with `vga_mode=subcarrier` in MiSTer.ini, which
these runs leave as it is, and it wants the console's composite output to be judged.

## 29. Core 0.3.0, level 3: a port's own OSD lines, and the framework's parts of the GL core's 1.7.0 (2026-12-26)

The GL core's 1.7.0 gave a program lines of its own in MiSTer's OSD, and its framework had gained three things since
the files this core shares were taken (interface level 20): the 15 kHz pixel named by the core (its 1.6.3), the
interlaced field sync's place (1.6.5) and the overlay turned for a screen that stands turned (1.7.0). This core takes
the lines and the first two in one compile, as one new design; the turned overlay found no room (below):

| | what | where |
|---|---|---|
| a port's own OSD lines | the string's memory writable from character 96 on; the core copies 928 characters from the control block's 0x3000 at a new number in 0x60 [23:16], sixteen a poll (`doc/CORE.md` section 6, "A program's own OSD lines") | `rtl/core/cmd_proc.sv` (`S_LINES`), `core_top.sv` (`str_we`, `str_wa`, `str_wd`), `fpga/own/conf_rom.sv`, `ctl_core.sv`, `fpga/mkconfstr.py` and the line `@lines` of `fpga/confstr/pinedra.txt` |
| the string's memory on two clocks | the copy runs on the core's clock, main reads the string on the framework's: the write port has a clock of its own (the GL core has one clock for both) | `conf_rom.sv` (`wclk`), `ctl_core.sv` (`str_clk`), `pinedra_top.sv` |
| the analog pixel named by the scanout | `vid_pe`, the scanout's pixel clock a clock later, in place of the top level's divider that ran free: a 15 kHz line of an odd number of video clocks (widths 13 and 20 among others, a program's refresh) left the analog path a clock longer and shorter in turn (`doc/FRAMEWORK_INTERFACE.md` section 28) | `rtl/vr2/vr2_scanout.sv`, `core_top.sv`, `pinedra_top.sv` (`ce_vid`) |
| the interlaced field sync's place | it begins and ends with a line sync's beginning in the field of the upper lines and half a line before one in the other field, where it began with the line (section 30 there); the framework's count of lines above the picture is the smaller of the last two fields' | `vr2_scanout.sv` (`vs_h1`), `fpga/own/vid_meter.sv` (W18) |
| level 3, interface level 22 | SPEC_VR2 v0.11, PV27: nothing a port sends; 0xC0 holds "PVR2", 3 and 22, so the tool that writes the lines and Pinedra Collection's daemon take this core as they take the GL core | `core_top.sv` (`VERSION`, `IFACE`) |
| the version | 0.3.0 in the OSD's V line and at 0x58 | `core_top.sv` `VER_*`, `fpga/confstr/pinedra.txt` |

Not taken, because they are what the GL core draws with: three points within a texture level and its alpha blend
(the GL core's SPEC D56 and D58). The interface level counts what the cores share, and says 22 without them.

With it, outside the core: the device layer takes the interface level from the core's word (`dev_core_version`,
20 for a core that does not say) and reads the OSD's two words (`dev_osd_word`); the kit has `pnd_osd.c`, the two
calls a port reads its lines with, and `osd_rest.txt`, the core's own lines for a port that is started without
Pinedra Collection (`doc/PORTING.md` chapter 11). `tools/vr2/dbg_words.py` names the command processor's states by
the core's level (`--level`): the copy's state stands in the middle of the list and moves every number behind it, as
the interface level's state did at level 2, which the tool's table had missed (a state past `S_REL` read from a core
of level 2 was named as the one before it; `tests/test_dbg_words.py` now holds the table to the source).

**Before the builds.**

| bench | what it shows | result |
|---|---|---|
| `sim/osd_lines` | this core's command processor with the string's memory behind it, read on another clock: the copy at a new number, none at 0 or at the same number, a new number during a copy, the mask and the polls beside it, 0xC0 with "PVR2", 3 and 22 | 8 seeds, 7,185 checks each, no error |
| `sim/own_ctl` | the framework's control part with the string written on a clock of its own while main reads it; nothing written below character 96 | 12 seeds, no error |
| `sim/vr2_scanout` | every mode, the positions' ends, sixteen cases with the picture 1 to 20 percent narrower and refresh entries against the reference with the new field sync; the line sync taken where `vid_pe` says, as long as the scanout's line in every case, and a clock shorter and longer in turn with the old divider wherever a line has an odd number of clocks | all cases pass |
| `sim/vr2_ana` (new) | the scanout itself in front of the framework's analog path: the pins' line sync, the composite sync's edges, direct video's data enable, W18 after every field, in fourteen cases. With the scanout and the meter as they were it reads what section 30 says of before | all cases pass |
| `sim/own_osd` | the overlay, which is as it was, against its reference (56,603,280 pixels a seed) | 4 seeds, no error |
| `sim/vr2_core` `syn` | the whole core against the model, seventeen scenes; the testbench reads 0xC0 with interface level 22 | seventeen of seventeen, 0 words differ |
| the other framework benches | `own_flt`, `own_yc`, `own_ar`, `own_vid`, `own_vmeter`, `own_vwidth`, `own_mode`, `own_gclk`, `own_pshare`, `own_guard`, `own_snd`, `own_board`, each built again from nothing | pass |
| `tests/run_tests.py` | with `test_osd_lines.py` (the string's two parts, main's two counts of the menu's lines at every mask this core uses, the kit's file and calls) and `test_dbg_words.py` | 103 (108 with section 30's `test_packet_len.py`) |

Two of these were first reported from binaries built before the change (the overlay's bench and the whole core's,
which make had not built again because the testbench did not compile, and a binary run by hand): a bench's result
counts with a binary younger than its sources, and the runs above were checked for that.

**The turned overlay found no room.** The design filled the device before (core 0.2.3: 41,487 of 41,910 ALMs after
the fitter's packing), and the overlay that turns is about 200 ALUTs and 53 registers larger, in each of the two
overlays (518 and 541 ALUTs where they have 319 and 336). A first compile of both trees, twenty seeds with the
turned overlay and four without:

| tree | seeds | did not fit or route | over its time | with a result | worst setup slack of those |
|---|---|---|---|---|---|
| everything (60,953 ALUTs, 68,314 registers after synthesis) | 20 | 10 | 4 | 6 | -0.51 to -2.20 ns |
| without the turned overlay (60,490 and 68,201) | 4 | 0 | 1 | 3 | -0.15, -0.58, -0.98 ns |

Two of the ten ended with the fitter's count (4,192 and 4,197 logic blocks needed of the device's 4,191), the others
in its last fitting attempt. The tree of core 0.2.3, of which four seeds in ten did not route, took 754 seeds to
one with every clock met; a tree of which half do not fit, and whose best of twenty is half a nanosecond short, was
not the one to search. So core 0.3.0 is the tree without the turned overlay: the lines, the pixel's enable and the
field sync, which is what a port and a CRT gain. On this core a menu asked turned (`osd_rotate` in MiSTer.ini) lies
on its side, as before. The turned overlay is the GL core's file as it is (`fpga/own/osd_layer.sv` of its 1.7.0,
with its bench): it goes in when about 400 ALUTs are found elsewhere.

The worst paths of two of these compiles are the core's known ones (the input bridge's event word, the volume
walker, the fog's products, the record fetch): nothing of the string's write port or the copy is among the fifteen
longest. Synthesis counts 576 ALUTs fewer in the plane stepper than for core 0.2.3, from the same source file,
with the same registers and nearly the same estimate of ALMs (44,856 for 44,888): adders counted otherwise, not
logic gone.

**The seeds** (2026-12-26, from 13:00): `tools/probe/own_pool.py` on both build servers, 16 and 8 compiles at a
time, from seed 22005 and from 23001, until one meets every clock.

## 30. The device layer counts a packet's words by its whole opcode (2026-12-26)

Not the core's, and in no compile: the device layer a port takes (`driver/src/dev.c`).

**What was asked.** The ES2 profile's driver of Pinedra GPU had a packet of three words in its table as one. The
device layer keeps packets whole at the ring's end by that table (`submit_words`: as many whole packets as fit before
the end, NOPs before one that does not), so the walker took that packet's later words for opcodes, and with one or
two words left the NOPs went into its middle. Whether this tree's device layer has the same fault.

**What it had.** Not the fault: the four packets a port sends (`pnd_vr2.c`: `SET_FB`, `VR2_TA_FRAME`, `FRAME_END`,
`FENCE`) were counted right. But one of them by chance. The table was Pinedra's eight opcodes, read with the opcode's
low three bits (`pnd_packet_words[(word >> 24) & 7]`), and `VR2_TA_FRAME` is opcode 9: it got its two words because
opcode 1 has two as well. The core reads the opcode's whole byte (`cmd_proc.sv`, `pkt_len`). Of the 256 values the
old expression counted 155 other than the specification, among them 0x08 (`VR2_FRAME`, one for two), 0x0A (four for
one) and 0x0E (nine for one). A packet added to the core with an opcode from 10 up would have been cut or run past
the caller's words.

**What is changed.** `pnd_packet_len(word)` in `dev.c` and `dev.h`: opcodes 0 to 7 from the table, 0x08 and 0x09 two
words, every other value one. Both walkers call it (`submit_words` and the copy thread's items in `dev_submit`).
For the four packets sent today nothing changes, so a port's copy of the older file is right as it is: the arcade
port's repository has it (the table, the mask, these four packets), and the Dreamcast port's runtime 0.1.6 files send
the same four.

**The test.** `tests/test_packet_len.py` with `tests/dev/ring_end.c`, the device layer itself built for the
workstation and opened emulated:

- The three counts agree for every opcode byte: the specification's (the model's `commands.py`, SPEC_VR2 section 2's
  rows), the core's (read from `pkt_len`'s source) and the device layer's (printed by the built file).
- One packet with 1 to 12 words left before the ring's end, alone and behind three one-word packets of the same
  call, a one-word packet behind it: the ring must hold the packet whole before the end, or NOPs to the end and the
  packet whole at the start, the next packet right behind it, every other word untouched. For opcodes 0x00 to 0x0F,
  0x19, 0x89 and 0xFF: 456 placements. The packet's later words carry opcode 6 in the top byte (nine words), so a
  walker that counts short shows it. The words to the end are filled with a pattern first: NOPs must be written.
- The check finds the fault's kind: told that an opcode the device layer counts as one word has three, it reports
  that opcode's packet cut with 1 and with 2 words left, and no other.
- Both walkers use the one function (the source's text).

Against the committed file with its mask the same check reports 148 of the 456 placements (opcodes 0x08, 0x0A, 0x0D,
0x0E, 0x0F, 0x19, 0x89, 0xFF) and none for the four opcodes sent. The copy thread's walker does not run in the
test: an emulated device has no copy thread, and no port of this core opens one (`dev_open(0, 0)`).

**One difference stays, without effect.** SPEC_VR2 section 2 gives `VR2_FRAME` (0x08) two words. The core does not
take that packet (the list input is the model's) and its `pkt_len` does not name it: it passes over the opcode's
word and then the header's address as a packet of its own, also unknown, since an address of the window has 0x30 to
0x3F in its top byte. The flag is set as specified, the count of packets is one too high. Nothing sends 0x08 to a
core. `pkt_len` can name it with two words at the next change to `cmd_proc.sv`: not now, the seeds of section 29 are
running on this source. The device layer counts two, which is right for both.

The Python tools that write a ring (`tools/vr2/selftest.py`, `adjust.py`, `tools/core/run_ring.py`, `gpu_loop.py`)
start a session with their words at the ring's first word and never reach its end.

## 31. The core stops in the middle of a frame: the binner's queue written while it is full (2026-12-27)

**What was reported** (issue 2 of the public repository). On one board the core stops while a game runs, after 1,000
to 20,000 frames: cores 0.2.2 and 0.2.3, at 133, 120 and 100 MHz, less often at the lower clocks and sooner with the
ARM under load. A second player has it on core 0.2.0. The reporter has it without a game: one saved frame sixty times
in one ring, session after session (a script of their own on `tools/vr2/selftest.py`'s functions); the self-test's
frames, one at a time, never in 72,180 draws. The state words stand still, the display word counts on, and the core
has to be loaded again. Two pictures in the words, each frame with its own: the command processor in `S_FE_PREV`, the
renderer in `S_ENTRY`, everything idle and no record coming; or the renderer in `S_REC_LOAD`, the walker, the stepper
and the texture unit not idle, pixels counted for slots whose lanes' FIFOs are empty.

**What it is.** The binner's writes wait in two queues, the beats in `u_df` (64 entries and the one at its output)
and each burst's address and length in `u_qf`. `sync_fifo` has no full flag: a write with its memory full takes the
place of the oldest entry not yet read, and whoever writes keeps count. At a frame's end the binner counted wrong.
The tile table goes out in bursts of 32 beats, and a burst was started when `df_count` was at most 32, in the clock
after the burst before's last request to the tile state. That burst's last two beats are still in the tile state's
read then (three clocks from the address to the entry) and not in the count. So with the count at 32 there were 34
beats, 32 more came, and a port that took none of them in the meantime got 66 into 65 places.

What stands at the front of the queue then is what was waiting before the table: the frame's last list links. SPEC
VR2's list classes (R1; built 2026-12-19, section 17) are joined at the frame's end by one beat a link, the first
chunk of the next class into entry 15 of the last chunk of the class before, half a word with its byte enables. With
exactly two links waiting when the table begins and the port silent from then through the table's first two bursts,
about 130 clocks, the second link's beat is the oldest in the queue's memory. The first burst is started on a count
of 2 and the second on one of 32, with 34 beats there. The table's 64th beat takes its place: the link's address is
written with a whole table word, two tiles' first chunks, into the chunk's entries 14 and 15. The two are the frame's
last links and the one lost is the very last. The nearer to the table a frame's last two links are written (a few
clocks, when both are the last tile's), the shorter the silence that does it: the fault depends on the frame, and a
frame stops at the same place each time.

Entry 14 is then a chunk's address where a record's stands, and a record's entry carries its length in its low four
bits, which a chunk's address has at 0. The record reader asks for a read of no beats (`rec_fetch.sv`: three beats a
group). The arbiter counts a read's beats against its tag, and a tag of no beats is done after 256 (`ddr_arb.sv`:
`used + 1 == count`): the next 256 beats the port returns, whoever asked for them, go to the record reader, and every
read behind them is given to the wrong master too. Nothing in the core that reads memory goes on: the record reader,
the texture unit, the command processor at its ring. The scanout has a memory port of its own and goes on, so the
display word counts. Which picture the state words show is where the renderer was when that read was taken.

Without links waiting the same count is wrong at the later bursts, when two beats of the burst before are still in
the queue as the next one's check comes and the port then takes nothing for 64 clocks. A table word is replaced by
the one 64 words later: two tiles draw two other tiles' lists for a frame. That is all a frame of one class can get,
and the lists of Pinedra GPU's own core, whose binner has the same check, are of one class.

It is in every released core: the list classes came with the first beta's tree. It needs a port that takes nothing
of the binner's for 130 clocks, 1.0 microseconds at 133 MHz and 1.3 at 100 MHz, beginning within a few clocks of the
table's start. The binner shares the port with the frame before, which is still being drawn (the renderer's reads
and writes, the texture unit's), and the core's port shares the memory with the ARM, the scanout and the sound.
Frames sent one at a time, as the self-test sends them, end with the renderer at rest. In the bench, with a port
that is only busy (60 clocks in 100, no silence), the binner's writer waits up to 178 clocks in the middle of a
frame and up to 74 at a frame's end, in twenty frames; with nothing else on the port, 54 and 19.

**How it was found.** Not by reading: the arbiter, the readers and the port's timing were read first and are as they
should be (the port's paths of section 11 hold in the released compile, every one timed; the LUT memories' write and
read of one entry in the same clock, which Quartus does not time in a `sync_fifo`, has 2.7 ns in Intel's own model).
The saved frame chained twenty times in `sim/vr2_core`'s bench, with a port that falls silent for hundreds to
thousands of clocks now and then (a scratch copy of the bench: each read's latency its own, the read's data as the
command is taken): 3 of the 672 runs with silences stop, after 3, 11 and 15 frames, and none of the 267 without
them. Each of the three stops with the device's first picture, the three state words the same field for field, and
in each the queue is written full once (this section's check, put into the bench). In the one traced it is the
table's second burst, with two links in front: the chunk's word 7 is written with the table's 64th beat and all byte
enables, where the frames before wrote the next class's chunk with `be f0`.

The second picture comes from the same entry at another place: a list entry without a length put into one tile's
list of that frame, at five tiles, stops the core in `S_LDEC`, in `S_REC_LOAD` twice (the walker, the stepper and the
texture unit not idle, pixels counted, the lanes' FIFOs empty) and in `S_ENTRY` twice. A table word replaced by
another's, at six places, stops nothing: the two tiles are drawn with the other tiles' records.

**What is changed.**

- `binner.sv`: a table burst starts with nothing on its way to the queue (`fe_rv == 0 && !df_wr`), so the count it
  reads is the queue's. Four clocks a burst, 16 for a frame of 300 tiles. The binner's other checks come two clocks
  or more after the last write they have to see and were right (a record: 16 and at most 40 beats; a list entry: 52
  and 9; a link: 60 and 1).
- `sync_fifo.sv`, in simulation only: a write with the memory full stops the run. Every bench with a `sync_fifo` has
  the check from now on.
- `ddr_arb.sv`, in simulation only: a read of no beats stops the run.

**The bench** (`sim/binner`, new): the binner alone with a frame's records, the heap read back as the record reader
reads it: every record's words, every tile's list in class order and in the order sent, each chunk one tile's. Two
frames of 300 tiles, one with the classes (the last tile with three, a tile with more than a chunk of one class) and
one of a single class. For each the port silent for 70, 140, 300 and 900 clocks from every clock of the frame's last
700 (the last tiles' links and the table), then 40 runs with the port busy and silent at random. Before the change 43
of the 4,278 frames are binned wrong: 37 of the first frame's (the last tile's list through a link that is a table
word, from five to thirteen clocks in a row; two tiles with another tile's list, from two single clocks) and 6 of the
second's (two tiles with another's list, the silence from clock 101 or 166 of the frame's end). With it all pass.

**What was run.** On this tree with the three changes: `make -C sim/vr2_core syn` (17 of 17) and the saved Crazy
Taxi frame 4500, no pixel different; every bench with a Makefile, 33 beside `sim/vr2_core`; the Python tests. On core
0.2.3's sources, the chained frame with and without the condition, the same seeds for both: of 20 runs with short
silences (300 clocks, often) the released binner writes the queue full in three, once each, and two of them stop
with a read of no beats, after 5 and 10 frames; the third draws its twenty frames, a table word lost. With the
condition all 20 end and the queue is never written full, and so do the three runs above and 87 more of every kind.

**On the device** (2026-12-27, the dev board, HDMI, the reporter's generated frame in sessions of 60 copies, two
processes of the ARM copying memory all the while; every 20 sessions the frame once alone, its picture compared).
The released core 0.2.3 at 133 MHz stops after 4,504 draws, with the reporter's words (+0x2028 and +0x2030 the same
to the bit).

A test build of 0.2.3 with four more state words (the record reader, the arbiter's tags and counts, the texture
fills; made for this fault, not part of a release) and without the condition, at 120 MHz, where its compile holds:
five runs, five stops, after 1,442, 8,167, 2,463, 481 and 17,295 draws, one in 5,970. Each time the arbiter's word
has the fault's mark, and the same as at the simulated stop: the tag at the queue's head is the record reader's
with no beats, 96 beats counted against it, four tags behind it; the reader stands in the last tile with three
reads accepted and not finished.

The same build with the condition (another seed), the same clock and load: 251,070 draws in two runs, an hour and a
half together, no stop, no picture wrong. At the other build's rate 42 stops were due.

**On players' boards** (2026-12-28): Tourniquet, who reported it and sent the frame, and gibletto, who had it on
core 0.2.0, were given the build with the condition, to be run at 120 MHz or lower. Both report no more stops. Their
word, with no counts of frames.

**For Pinedra GPU's core.** Its `binner.sv` has the same check and its `sync_fifo.sv` is the same file. The queue has
the same 64 entries in the GL core and 256 in the ES2 core, where the two beats fit. Without the classes' links it
is the table word alone that can be replaced in the GL core: two tiles with other tiles' lists for a frame, no stop.
Derived from its code and shown here with a frame of one class; nothing was run there. The condition and the two
checks carry over as they are.

**What is not done.** The second picture is shown with an entry put into the list by the bench, not from the frame
that made it on the device, which we do not have, and the device runs were with one frame on one board. The record
reader still makes a read of no beats out of such an entry and the arbiter still takes one: nothing of the core
writes such an entry any more, and a heap written wrong by something else would still stop the core this way. A
reading of every other `sync_fifo`'s room found one more place that counts on what a program sends: the command
processor's queue of single words (`u_wd`, 16 entries and the one at its output) is written without a look at its
count by a fence that finds no frame being drawn and by a session's end. A frame's status, the four fences kept for
it, ten more out of the ring words already read and the session's three words are 18: fourteen fences behind one
frame's end, at a session's end, with the port silent through all of them. The kit's runtime sends one fence a
frame. Read, not shown in a bench; changed in section 32.

## 32. A smaller core: three savings from Pinedra GPU's pull request 53 (2026-12-28)

Core 0.3.0 with section 31's change took about 41,300 of the device's 41,910 ALMs, and of 478 seeds 243 gave timing at
all; the best missed by 0.039 ns. Three savings that Grant McNaught made for the ES2 core (Pinedra GPU's pull request
53) are carried over by hand. The rest of that request is the ES2 core's alone.

- **The HDMI PLL's reconfiguration block.** `vid_mode.sv` passes on only the registers main writes, as one of eight
  codes, and the 18 upper bits of the data for K alone. `ip/pll_one.sh` makes a copy of the block's core from the
  Quartus installation's file at each build, without the 18 copies of the C counters' values: one reconfiguration here
  sets one counter at most. It stops when the file is not the one it knows. The address map in `pinedra_top.sv` that did
  a part of this is gone.
- **The texture cache's way state** (`tex_cache.sv`, both modules): busy, slot and victim pointer in LUT memories by set
  instead of 640 registers. An allocation and a release each turn a bit of their own, and a way is busy while the two
  differ. The invalidation clears them, before which every way is released; a reset asks for one. Quartus does not time
  a word read in the clock after its write. An allocation's set is read two clocks after its write at the earliest. A
  release can write the set in the clock before `S_PREP` reads it, so `S_PREP` waits one clock then (`rl_hit`): ours,
  for 133 MHz.
- **The poll's words** (`cmd_proc.sv`): the five that stand for themselves are decoded as they come, and the
  registers for them go.

With it, `cmd_proc.sv` looks for room in its write queues in the two places that did not (section 31's last paragraph):
a fence written at once and the three status words at the ring's end. Pinedra GPU's core has had these since
2026-12-16 (its pull request 24, a day after the split).

**What it gives.** 40,774 to 41,015 ALMs in eight compiles, about 450 less. The first six seeds without the queue
checks all gave timing, one of them clean on every clock. With them seed 27002, one of the first to finish, was clean (setup 0.068, hold 0.079).

**What was run.** `make -C sim/vr2_core syn` (17 of 17) and frame 4500, no pixel different, with the final sources; all
33 other benches and the Python tests before the queue checks went in. `sim/own_mode` sends the block addresses main
has no use for and expects them kept from it.

On the MiSTer, seed 27002 (2026-12-28): the self-test 18 of 18 at all four clocks, 150 rounds of it at 133 MHz and in
each of 40 loads; section 31's frame for an hour at 133 MHz with two programs loading the ARM, 178,229 draws in 2,968
sessions, no stop and no wrong picture. Section 21's table, read at the transmitter: the seven HDMI modes at their rates
(the PLL's output counter at 3, 4, 5, 6 and 16), the analog widths right, 20 more loads all up with the right rate. Both
Crazy Taxi versions, the released programs built for core level 2, ran 100 seconds each at 59.5 to 59.8 frames a second
in 480p once started.
