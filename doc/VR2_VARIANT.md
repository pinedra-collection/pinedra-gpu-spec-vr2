# Pinedra GPU SPEC VR2: a PowerVR2 variant of Pinedra (design sketch)

Written 2026-12-01 as the ground for a decision. The variant was first called Pinedra GPU SPEC PVR2 and renamed Pinedra GPU SPEC VR2 the same day (files, model and packets renamed with it; the decisions keep their PV numbers). Its model exists (section 9); no hardware is built. The idea: a PowerVR2 variant of Pinedra for ports like gibletto's, and for the more demanding NAOMI and Atomiswave titles where it could help.

## 1. What it is for

Decompiled ports of games written for Sega's NAOMI, the Dreamcast and Sammy's Atomiswave, running natively
on the MiSTer's ARM, as gibletto's Marvel vs. Capcom 2 and Capcom vs. SNK 2 do. Those games build the
PowerVR2's display lists themselves. Today a port turns the lists into OpenGL calls, and Pinedra's driver
turns those into its own packets: two conversions on the ARM, and the translucency sorting the PowerVR2
does in hardware done on the CPU.

The variant is a Pinedra core that reads the PowerVR2's display lists and textures as the game wrote them.
It is not a Dreamcast or NAOMI core: the game still runs on the ARM, and there is no SH-4.

### What we measured (1000 MHz, driver 0.5.68, 2026-12-01)

| | Game logic | Port's renderer (lists to GL) | Pinedra's driver thread | GPU |
|---|---|---|---|---|
| MvC2, character select | 3.5 ms | 6.0 ms | 11.1 ms | 10.7 ms |
| MvC2, fight | 2.6-3.1 ms | 3.0-3.4 ms | 5.8-6.6 ms | 8.7-9.3 ms |
| CvS2 attract, ordinary | ~1 ms | 0.7-1.7 ms | 2.3-3.1 ms | 3.5-6.5 ms |
| CvS2 attract, glow scene | 2.0 ms | 6.1 ms | 5.0 ms | 16.6 ms |

The game thread and the driver thread run on the ARM's two cores, the GPU beside them. Today's two games
fit (CvS2's glow scene is limited by the GPU's fill rate, not the ARM). Two figures decide for heavier games:

- **The driver costs about 3 µs per triangle** (MvC2's select: 11 ms for about 3,700 triangles, translucency
  order included). A 3D title with 10,000 triangles would need about 30 ms of the driver thread alone.
- **The core sets up one triangle per 120 to 150 clocks** (SPEC §10, doc/BUDGET.md), about 670,000 to 830,000
  a second at 100 MHz, so 11,000 to 14,000 triangles per frame at 60 fps. The PowerVR2 managed several times
  that.

So for the demanding titles, the variant has to move the list work off the ARM *and* set up triangles faster.
For today's two games it frees the CPU (gibletto wants 1-2 ms of game-thread time back in fights for rollback
netplay); it does not raise their frame rates.

### What his ports hand over (12 frames saved on the dev card, 2026-12-01)

His released MiSTer binaries save a frame as their renderer receives it (`MVC2_RDSAVE` / `CVS2_RDSAVE` with
`MVC2_SHOT` / `CVS2_SHOT`, which also write his GL picture and his software renderer's). Six frames of each game,
outside the repository (MvC2: title, character select, fight with a hyper beam; CvS2: ranking, logo,
volcano, the glow scene, title); `tools/vr2/rdframe.py` reads and summarizes them.

- **There is no stream of TA words.** The decompiled games call his reimplementation of Sega's graphics library,
  which fills three lists (opaque, punch-through, translucent) of screen-space triangles: x, y, 1/w, u, v, a base
  and an offset colour, 88 bytes each, with an index into a table of PowerVR2 states (depth mode, blend factors,
  shading mode, fog, clamp and flip, palette). His GL renderer (`rd_gl1.c`) turns these into GL calls.
- **Textures arrive untwiddled, VQ already unpacked,** once when the game loads them (cached on the CPU). No
  mipmaps in any of the 12 frames. Formats: ARGB1555, RGB565, ARGB4444 and, for MvC2's fighters, **4-bit
  palettes** (254 of 365 texture uses; 7-10 % of a fight's triangles). Those are the 28-60 uploads a frame
  in fights: today each new animation frame goes up expanded to 16 bits.
- **Per frame:** 660 to 3,800 triangles, 57 to 327 KB of triangle records (MvC2's select is the most: 3,500
  additive lines on the globe), 0.5 to 4.4 screens of translucent pixels (CvS2's glow scene: 4.4 screens from
  48 triangles).
- **Features in use:** modulate and modulate-alpha shading only (no decal), the offset colour, the fog table
  (switched on almost everywhere, its table zero but for the first entry), depth "greater" on 1/w, clamp and
  flip, bilinear filtering, flat shading in some states.
- **Translucency order:** MvC2's select is 93 % additive (`sa,1`, order-free). In fights 80-92 % of the
  translucent triangles have one depth across their corners, in CvS2 0-100 % by scene, so a key per polygon
  is not an exact sort for CvS2. The order has to match his renderer's (his software renderer is the reference).

## 2. The PowerVR2, in the parts that matter here

To be checked against the hardware documentation and against MAME's and Flycast's renderers before anything
is designed in detail.

- **Input (the tile accelerator, TA):** a stream of 32-byte parameters. Global parameters open a polygon,
  sprite or modifier volume with its ISP, TSP and texture control words; vertex parameters follow in one of
  several formats (packed, float or intensity colours, 32- or 16-bit texture coordinates, one or two
  parameter sets); end-of-list markers close one of five lists: opaque, opaque modifier volume, translucent,
  translucent modifier volume, punch-through. Vertices arrive in screen space with 1/w: the CPU did the
  transform and lighting.
- **Binning:** 32 × 32 pixel tiles, an object list per tile, a region array that names each tile's lists.
- **ISP (depth):** per tile, the opaque and punch-through lists are depth-tested first, and only the visible
  surface of each pixel is shaded (hidden surface removal). Eight depth compare modes, culling.
- **TSP (shading):** texture and Gouraud colour with four modes (decal, modulate, decal alpha, modulate
  alpha), an offset colour added on top, fog (a 128-entry table by depth, or per vertex), source and
  destination blend factors, a second accumulation buffer.
- **Translucency:** either in the order sent, or sorted automatically per pixel ("auto-sort").
- **Modifier volumes:** closed volumes that mark the pixels inside them; polygons with two parameter sets
  then use the second set there (shadows, light).
- **Textures:** 8-bit to 1024-texel sides, twiddled (a Morton order) or in rows, VQ (2 × 2 texel blocks from
  a 256-entry codebook), 4- and 8-bit palettes from a 1,024-entry palette memory, ARGB1555, RGB565, ARGB4444,
  YUV422 and bump maps, mipmaps, point, bilinear and trilinear filtering, clamp, repeat and flip.

## 3. What carries over from Pinedra

Pinedra is already a tile renderer of the same shape: 32 × 32 tiles, binning into a heap in DDR, a tile
buffer on the chip, frames in flight. Kept as they are:

- the framework (`fpga/own`), scanout, HDMI and analog video, the OSD, the input bridge, the DDR ports
- the command ring, fences, frames in flight, the bin heap and its records
- the tile renderer: the quad walker (Pineda), plane evaluation, 1/w division (perspective-correct texturing),
  the texture cache and its filtering, alpha test, blending, depth, stencil, resolve
- the screen-space vertex path the driver already has for window-space vertices (SPEC §4.7)

## 4. What is new, in stages

### Stage 1: lists and textures in hardware (useful for gibletto's two games)

- **A list reader at the front of the core.** It reads the port's triangle lists from DDR (for his ports:
  screen-space triangles with a state index, the form his library already builds, section 1), looks up each
  triangle's state and hands it to setup, list by list. Simpler than a parser of TA words, which would only be
  needed for a port that writes them. Its model is written first, in Python, bit-exact (as `model/pinedra/`).
  For scale: the Atomiswave core's list builder for a 2D subset is about 2,200 ALMs.
- **4- and 8-bit palettes in the texture unit,** with a palette memory of 1,024 entries (Pinedra's drivers expand
  palettes today, SPEC §8.3): MvC2's fighters' new animation frames would go up at 4 bits a texel instead of 16,
  palette swaps without any upload. Twiddled addressing, VQ and YUV422 only for ports that keep textures in the
  PowerVR2's layout (his unpack them once at load). ARGB1555, RGB565 and ARGB4444 are there already.
- **The shading modes through Pinedra's combiner:** decal, modulate, decal alpha and modulate alpha are
  combiner settings of stage 0; the offset colour is added by stage 1, with the interpolated offset colour
  in the place of its texel. No second texture path is needed.
- **Translucency sorted per pixel**, as the PowerVR2's auto-sort. The model (section 9) shows it is needed:
  one key per triangle leaves 35 % of CvS2's glow scene wrong, and his GL path on Pinedra today 19 %.
  Built as a buffer of four fragments per pixel in the tile buffer, the farthest blended at once when a
  fifth comes, the rest blended far to near when the tile ends; two such buffers, so a tile's blending runs
  beside the next tile's walk. Measured against passes per tile (the PowerVR2's way) in section 10: within
  8 levels everywhere, and no renderer clocks over drawing unsorted. It replaces the driver's ordered
  translucency (SPEC §4.6) for these ports.
- **Clipping to a guard band** in the front end: the games send triangles cut at their near plane whose
  corners lie up to 250 million pixels away; Pinedra's positions reach +-8,192 (SPEC §5.1). 1/w and every
  attribute times 1/w are linear on the screen, so the new corners keep the triangle's planes.
- **Depth as 1/w,** from the W plane setup already makes, compared as the PowerVR2 compares it.
- **Fog from the table at the vertices** (one lookup a vertex in the front end, then Pinedra's fog plane):
  the same as the per-pixel table in 10 of the 12 frames; in two MvC2 fight frames 0.2 and 0.3 % of the
  pixels are 9 to 32 levels off, a soft band along the horizon, where a ground triangle reaches from full
  fog to none (the stage fogs only the farthest distance). The table at every pixel would take a product
  of 1/w and the density per lane. Open.
- **Colours stay screen-linear** (Pinedra's D28): no pixel more than 8 levels off the PowerVR2's
  perspective-correct colours in the 12 frames.

What the port gains: its renderer's 3-6 ms on the game thread, and most of the driver thread's 5-11 ms.
The GPU's time stays about the same.

### Stage 2: what the 3D titles need

- **Faster triangle setup.** The vertices come in screen space, so the general setup program (about 150
  clocks a triangle) can give way to a fixed pipeline for screen-space triangles. Target: a few clocks a
  triangle, to be sized against the binner, which then has to keep up as well.
- **Hidden surface removal before shading** for the opaque lists: a depth-only pass over a tile's opaque
  polygons, then shading of the surviving pixel only. Pinedra rejects hidden pixels early only when the
  game draws front to back (SPEC §3.3, P4); a pass per tile makes it independent of the order.
- **Modifier volumes:** the inside-bit per pixel from the volumes' triangles, kept in the tile buffer's
  stencil, then the second parameter set where it is set.

### Stage 3: the rest of the chip's behaviour

- the fog table per pixel, perspective-correct colours, the second accumulation buffer, bump maps

## 5. Area

The chip is at 98.5 % of its logic with today's core, so the variant has to drop what the PowerVR2 does not
need. Measured savings (doc/BUDGET.md, "What each area saver frees"):

- **multisampling:** about 4,600 ALMs (the PowerVR2 has none)
- **the general triangle setup program**, replaced by the fixed screen-space pipeline of stage 2
- possibly the **second texture stage** beyond the offset colour's addition

For stage 1's new blocks the Atomiswave core gives an order of magnitude: its list builder (a 2D subset) is
about 2,200 ALMs, its whole tile core with texture unit, VQ codebooks, palettes and bilinear filtering about
3,200. Stage 1 should fit in the room multisampling frees. Its RAM: the fragment buffers, four fragments of
about 64 bits (colour, depth, blend factors) for each of a tile's 1,024 pixels, 256 kbit or about 26 RAM
blocks a buffer, 52 for two, against the 83 blocks multisampling frees (525 to 442, doc/BUDGET.md); the
palette 4 KB (4 blocks). Stage 2 and 3 have to be measured block by block
with probe compiles before anyone commits to them.

## 6. How a port uses it

- **One core file**, `Pinedra GPU SPEC VR2.rbf`, loaded per game the way Pinedra Collection loads its one
  core by setname. The GL core stays as it is for everything else.
- **Memory:** a window in DDR standing for the PowerVR2's texture memory, mapped into the port as Pinedra's
  texture memory is now, where the game's textures, palettes and codebooks lie as the game wrote them.
- **Submission:** a back end of the port's renderer. His library fills a frame structure that "a back end may
  give another" (`rd_list.h`): the back end gives it one in memory the core reads, so the game's library writes
  the triangles straight where the core fetches them, and handing over a frame is a doorbell with the frame's
  registers (background, fog table, palette) and a fence. No conversion on either ARM core.
- **Display:** Pinedra's existing framebuffer and scanout path, HDMI and analog video as now.

## 7. Risks and open questions

- **Software:** today only gibletto's two ports would use it. We can write and test the back end ourselves in
  a local copy of his repositories (both open); for players he has to take it
  into his releases. The demanding 3D titles need ports first.
- **Two cores to maintain:** the variant should share Pinedra's sources, with switches, so that fixes reach
  both.
- **Fidelity:** pictures checked against a reference (MAME's PowerVR2 renderer for frames dumped from the
  games, as the Atomiswave core's author did; gibletto's PC builds).
- **Area and timing:** only probe compiles will tell; the seed sweeps already need many seeds at 98.5 %.
- **Licences:** the Atomiswave core (GPL 3) and the ports are read for ideas only; no code of theirs enters
  Pinedra.

## 8. Plan

1. **Frames from his games** (done 2026-12-01): 12 frames saved by his released binaries on the dev card, section 1.
2. **The model** (done 2026-12-01): section 9.
3. **The sorting's design and the spec** (done 2026-12-01): section 10 and
   `doc/SPEC_VR2.md` v0.1, whose records the model now reads from memory.
4. **The RTL of stage 1**, simulated on the frames against the model, probe compiles for its size. Started
   2026-12-01 with the command-word input: doc/VR2_RTL.md.
5. **The variant core** and the back end in a local copy of his port; on the device: the ARM time saved, the
   pictures. Then offered to him.
6. **Stage 2** if a demanding title appears: setup speed first, then hidden surface removal and modifier volumes.

## 9. The model (2026-12-01)

`model/pinedra/vr2/`: the frame a port hands over (`frame.py`), the PowerVR2's texel formats in Pinedra's
block layout with 4-bit blocks of 16 x 8 for PAL4 and a palette memory of 1,024 entries (`texture.py`), and
the variant's front end around Pinedra's setup, perspective division, combiner and blend, all unchanged
(`render.py`). Tests in `tests/test_vr2.py`. `tools/vr2/model_frames.py` draws the 12 saved frames (3 to
18 s each) and sets each picture against his software renderer's (the PowerVR2's rules, the reference) and his
GL path's on the device (Pinedra's driver and core today).

**With the PowerVR2's rules every pixel of every frame is within 8 levels of his software renderer,** 93.5 to
100 % within 2. What remains is rounding: he widens 5- and 6-bit channels as `i * 255 / 31`, rounded down,
where Pinedra repeats the bits, and his modulate truncates where Pinedra's combiner rounds. His blend and
Pinedra's round the same.

Pixels more than 8 levels off his software renderer, in %:

| Frame | his GL path today | model, sorted per pixel | per triangle (one key) | in the order sent |
|---|---:|---:|---:|---:|
| MvC2 title (600) | 0.0 | 0.0 | 0.0 | 0.0 |
| MvC2 character select (1000) | 0.0 | 0.0 | 0.0 | 0.3 |
| MvC2 character select (1400) | 0.2 | 0.0 | 0.1 | 0.3 |
| MvC2 fight (2300) | 0.0 | 0.0 | 0.0 | 3.4 |
| MvC2 fight (2600) | 0.0 | 0.0 | 0.0 | 6.8 |
| MvC2 fight, hyper beam (2900) | 0.4 | 0.0 | 0.4 | 8.0 |
| CvS2 ranking (1300) | 2.5 | 0.0 | 0.0 | 7.1 |
| CvS2 logo (2500) | 0.0 | 0.0 | 0.0 | 0.0 |
| CvS2 volcano (3700) | 0.3 | 0.0 | 0.0 | 13.1 |
| CvS2 glow (4600) | 19.3 | 0.0 | 35.1 | 96.7 |
| CvS2 title (4900) | 0.4 | 0.0 | 0.6 | 1.1 |
| CvS2 title (5300) | 0.4 | 0.0 | 1.0 | 0.7 |

- **The translucency order decides.** CvS2's glow scene, side by side: sorted per pixel it is the reference; his GL path today shows
  wedges and edges where the glow's triangles cross; one key per triangle loses half the glow; unsorted, the
  scene is washed out.
- **Perspective-correct colours** (Options.persp_color) change no pixel by more than 8 levels in any frame.
  **The fog table taken at the vertices** instead of every pixel leaves 0.3 and 0.2 % of the pixels of two
  MvC2 fight frames (2300, 2600) 9 to 32 levels off, along the horizon (corrected 2026-12-01: an earlier
  version of this section said no pixel).
- **The offset colour** is switched on in most states and zero in all 12 frames.
- **Layers:** the deepest pixel has 3 to 6 translucent fragments in 11 frames, 14 in MvC2's hyper beam (10 % of its
  fragments beyond the sixth layer; 9,141 of its deep pixels mix additive and alpha blending, so their order
  matters). Sorting in passes per tile walks 1.0 to 7.1 times the fragments: 4.9 million pixel visits for
  the glow scene's 1.17 million, 2.8 million for the hyper beam's 0.39 million.

## 10. The sorting's design (2026-12-01)

Both ways of sorting the translucent list per pixel in the model
(`render.py`, Options.sort and Options.clocks), with Pinedra's rates (doc/BUDGET.md): the walker a quad a
clock, covered or not, the two lanes two pixels a clock, a record fetched in about 20 clocks (14 to 27
measured); a tile costs the larger of its quads and half its pixels, and its records' fetches. These are
floors: for the unsorted way they come to 5.3 to 9.6 ms where the device measured 8.7 to 16.6 ms for his GL
path (texture cache misses and state changes are left out). They compare the designs by the same rules.

**A buffer of K fragments per pixel**, held in order of depth and order sent; a full pixel blends its
farthest fragment at once (under anything that comes later, the error when a later one is farther). Pixels
more than 8 levels off his software renderer: with two layers 2.7 % of CvS2's glow scene and 0.5 % of MvC2's
hyper beam, with three 0.4 % of the hyper beam, **with four none in any frame** (78,760 of the hyper beam's
fragments blended early, none visibly). Six and eight: none.

**Renderer clocks, millions** (ms at 100 MHz: divide by 0.1):

| Frame | unsorted | buffer | two buffers | passes | passes, depth walk 4 quads a clock | setup (150 a triangle) |
|---|---:|---:|---:|---:|---:|---:|
| MvC2 title (600) | 0.580 | 0.850 | 0.580 | 1.668 | 1.117 | 0.520 |
| MvC2 select (1000) | 0.533 | 0.570 | 0.533 | 0.926 | 0.762 | 0.547 |
| MvC2 select (1400) | 0.628 | 0.676 | 0.628 | 1.034 | 0.846 | 0.570 |
| MvC2 fight (2300) | 0.531 | 0.587 | 0.531 | 0.665 | 0.572 | 0.316 |
| MvC2 fight (2600) | 0.548 | 0.620 | 0.548 | 0.800 | 0.644 | 0.325 |
| MvC2 hyper beam (2900) | 0.831 | 1.028 | 0.831 | 3.233 | 1.900 | 0.347 |
| CvS2 ranking (1300) | 0.496 | 0.579 | 0.496 | 0.684 | 0.570 | 0.151 |
| CvS2 logo (2500) | 0.203 | 0.219 | 0.203 | 0.222 | 0.210 | 0.099 |
| CvS2 volcano (3700) | 0.510 | 0.620 | 0.510 | 0.802 | 0.608 | 0.180 |
| CvS2 glow (4600) | 0.957 | 1.542 | 0.957 | 2.993 | 1.688 | 0.126 |
| CvS2 title (4900) | 0.523 | 0.650 | 0.523 | 0.825 | 0.634 | 0.218 |
| CvS2 title (5300) | 0.507 | 0.630 | 0.507 | 0.804 | 0.622 | 0.217 |

- **Unsorted** is Pinedra today: the translucent records walked once, blended as they come.
- **Buffer:** the same walk, and at each tile's end its held fragments blended, two a clock. **Two buffers:**
  that blending beside the next tile's walk; it is never the larger, so the sorting costs nothing.
- **Passes**, the PowerVR2's way on Pinedra's walker: per tile as many passes as its deepest pixel has
  layers, each a depth-only walk of all its translucent records and a walk of the records that won a pixel.
  Up to 3.9 times the unsorted clocks (the hyper beam: 14 passes in one tile), 1.8 to 2.3 times with a
  depth-only walker of four quads a clock.
- **Setup** at Pinedra's 150 clocks a triangle stays below the renderer's clocks in every frame (it overlaps
  the frame before, D19).

**Chosen for the spec:** two buffers of four fragments (doc/SPEC_VR2.md §7.9, PV2): exact within 8 levels in
the twelve frames, no clocks, about 52 RAM blocks. Passes would cost no RAM but up to four times the
clocks, and need the faster depth-only walker to stay within two.

**The spec through the model:** every frame written into memory as `doc/SPEC_VR2.md` lays it out, the ring's
packets run, the framebuffer read back (`tools/vr2/model_frames.py`, configuration "spec"): every pixel within
8 levels of his software renderer but for the fog band above (0.3 and 0.2 % of MvC2's fights 2300 and 2600).

## 11. Dreamcast decomps and their native ports (2026-12-01)

Beyond one author's ports: github.com/Subarasheese/powerstone-decomp (read here; nothing of it is in this repository).

- **Power Stone** (Capcom, a NAOMI game first): a Dreamcast decomp made with an AI-driven pipeline, every function
  that can be C proven equivalent, the game built from C plays on Flycast and a Dreamcast. No native port yet (its
  status has the column). It draws through Capcom's NAOMI library layer, the same `nl_*` layer gibletto rewrote for
  MvC2 and CvS2, over Kamui; the strip routines are SH-4 assembly with no C form. Power Stone 2 has a decomp too.
- **The pipeline,** dc-decomp-kickoff (github.com/consolesplayingconsoles): Crazy Taxi (complete, with a Linux
  port), Sonic Adventure, Illbleed, Boku Doraemon, Power Stone 1 and 2 so far. Its step 10 builds a native port:
  the game's C and the SDK's C compiled for the host "with the SH-4's sizes", the console's RAM mapped at its
  addresses, a runtime in place of the hardware. Its PowerVR (`port/runtime/pvr.c` of the Crazy Taxi decomp) is a
  software tile accelerator: the 32-byte parameters as the game's Kamui writes them (polygon headers, 15 vertex
  kinds, sprites), textures decoded from the console's texture memory (twiddled, VQ, 4- and 8-bit palettes,
  YUV422, mipmaps, strides), render to texture, drawn through OpenGL, translucent polygons sorted whole.

**What it changes:** such a port hands over what the real chip receives, the tile accelerator's command words and
its texture memory. A variant that takes those would run every game such a pipeline brings to a native program,
the runtime's PowerVR reduced to passing the words and the memory on. That reverses PV1 of `doc/SPEC_VR2.md` (lists
of screen-space triangles instead of command words) and moves twiddled, VQ, strided and YUV textures, mipmaps and
render to texture into stage 1. gibletto's lists stay possible beside it (his library could write command words, or a
second, simpler input). The MiSTer's 32-bit ARM suits "the SH-4's sizes" better than x86-64, and the console's
addresses (0x0C000000, 0x8C000000, 0xA4000000) lie in a 32-bit Linux process's space; not tried. To measure: a
port's command words and texture memory captured at its runtime's `pvr.c` for a few scenes, through the model with
a parser of the words. Needs a disc of the game (none here).

**Crazy Taxi (2026-12-01).**
- The decomp's native port needs the European release (MK-51035, V1.000, boot file SHA-1 2756d6c8...). The USA disc is another build (its boot file is 1,468,208 bytes, not 1,477,040).
- The port was built in the decomp's own container (clang 16, SDL 3, Mesa). It runs the attract mode under Xvfb started by hand: `--keys 400:A,700:A` passes the memory card prompt. `xvfb-run` hangs as PID 1, so the container runs with `--init`.
- A local patch to its `port/runtime/pvr.c` saves chosen renders: `PND_TADUMP=n,...` writes the raw tile-accelerator bytes the render reads, the PowerVR2 registers (0x2000 bytes with the fog table and the palette) and the 8 MB of texture memory (the 64-bit view), as `PVRD` files.
- 35 captures, every 300th render of three minutes, with screenshots of the same frames (kept outside the repository). They cover logos, the title, city driving and rankings, from 448 bytes to 704 KB of command words a frame, with no render to a texture among them.
- The port's renderer is OpenGL 3.3 with shaders, which Pinedra's fixed-function driver cannot run. On the MiSTer this game needs either a fixed-function renderer in its runtime or this variant.
- The same patch exists for Flycast (`core/hw/pvr/Renderer_if.cpp`) for discs without a native port. Its build still lacks libcurl (to be switched off).
- Next: a parser of the command words and the PowerVR2's texture layouts in the model, to draw these captures.

## 12. Crazy Taxi through the command words (2026-12-01)

The model got a front end for the PowerVR2's own input (`model/pinedra/vr2/ta.py`):
- the tile accelerator's parameters (end of list, polygon and sprite headers with their four control words, the 15
  vertex kinds with packed, float and intensity colours, strips, sprites' four corners, two-volume polygons by their first
  set; modifier volumes counted, not drawn)
- the background plane from `ISP_BACKGND_T` / `ISP_BACKGND_D` in the object area
- the fog table as the chip holds it (an entry's start and end in bits 15-8 and 7-0, mixed by the fraction)
- `FOG_DENSITY` (mantissa / 128, signed exponent), `PT_ALPHA_REF`, `FPU_CULL_VAL`, `ISP_FEED_CFG`'s presort bit, the
  palette RAM in `PAL_RAM_CTRL`'s format
- textures read straight from the console's texture memory (`texture.py`): twiddled (Morton order in squares of the
  shorter side), VQ (2 KB codebook, twiddled indices), mip offsets (level 0 drawn), 4- and 8-bit palettes, rows with
  `TEXT_CONTROL`'s stride, YUV422

`tools/vr2/tadump.py` reads captures and counts what a frame uses. `tools/vr2/ta_frames.py` draws them and sets them
against screenshots. Tests in `tests/test_vr2.py` (Morton order, VQ, a strip and a sprite through the parser).

**Captures.** The decomp's native port (35 frames by frame number, version 2 with the
port's separate 32-bit view of texture memory, where Kamui's CPU stores put the background plane), and the original
disc in Flycast (patched the same way, built in a container, BIOS emulated, the memory card
prompt passed with xdotool: `ctcap/flycast`, 40 renders).

**What Crazy Taxi uses** (city frames): 5,000 to 9,300 triangles sent, about half culled by the state's winding in the
front end, 3,900 to 5,800 reaching setup; almost all opaque, no punch-through; the NAOMI library's lit models (vertex
kind 7, intensity colours with a face colour); VQ and mipmapped textures most, no palettes, no rows; 164 to 364
modifier-volume triangles a frame (shadows); fog enabled but its density 2^127 (none drawn).

**Against the port's pictures** (its OpenGL renderer at 1280 x 960, scaled down; no mip levels, no fog, translucent
polygons sorted whole, modifier volumes not drawn): the 2D screens 99.4 to 100 % of the pixels within 2 levels; the city
frames 86 to 99.6 % within 32, most of the rest the shading below, the rest the port's double size and filtering.

**A bug in the decomp found on the way.** The model shaded the port's lit models flat (facets on cars and people): every
one of their 186,597 triangles in the port's captures has the Gouraud bit (PCW bit 1) clear. The original game in
Flycast sets it on 143,323 of 179,089 (80 %). The decomp's C loses the bit somewhere between the model's strip flag
(gflag bit 6, its `docs/engine.md`) and the parameter; its port does not show it because its renderer ignores the bit
(smooth everywhere). With the bit ignored, as the port draws, the city frames come to 89 to 99 % within 32 levels. The
original game's captures also use vertex kind 8 (16-bit texture coordinates, 9,818 triangles), which the port's never
do: to be checked whether a second deviation.

Where it is lost (2026-12-11): the port's model kernel in C (`port/runtime/nlib.c`) sends each strip's header
with the strip's culling mode and without its Gouraud flag (the strip's flags, bit 6), which the original's kernel
puts into the PCW's bit 1. Our port sets it: 69 % of the lit
polygons' triangles have the bit in two frames of the drive, and the people and the cars are smooth on the core,
by the chip's own rule.

**Clocks** (the model's floors, section 10's rules): sorting with two buffers of four costs nothing over unsorted in every
frame, passes up to 1.9 times (5 times on the spinning SEGA logo); the deepest tile 12 layers. Triangle setup at 150 clocks
a triangle comes to 0.58 to 0.87 million clocks, as much as the renderer's 0.4 to 1.1 million: for Crazy Taxi the faster
setup of stage 2 is worth having in stage 1.

**For the spec (v0.2):** the front end takes the tile accelerator's parameters and the chip's registers and texture memory
as they are (PV1 reversed, now shown on a real game: the model draws Crazy Taxi's frames, the port's and the original's,
from them). Stage 1 then needs: the parameter parser; twiddled and VQ textures with mipmaps (level selection by the chip's
rules); modifier volumes (Crazy Taxi's shadows); the fog table in the chip's form; `PT_ALPHA_REF` (punch-through blended
with its factors, as Flycast and gibletto's renderer do). gibletto's lists stay possible through his library writing
parameters, or a second, simpler input.

## 13. Modifier volumes and mip levels in the model (2026-12-01)



**Modifier volumes** (`render.py`'s `_modifier_volumes`, the chip's rules as Flycast draws them with the stencil):
- The parser keeps every volume header (PCW: the Volume bit, 6, marks a volume's last polygon; ISP: the instruction
  in bits 31-29, 0 none, 1 inside, 2 outside; the culling in 28-27) with its triangles.
- After the punch-through list, each triangle of an opaque volume covers pixels by Pinedra's edges, culled by its
  header and clipped to the guard band. It flips a pixel's parity where its 1/w is greater than the surface's; a header
  with an instruction that is not its volume's last sets the parity instead (an open volume).
- At the last polygon, every pixel the volume's triangles cover takes the parity into its "in a volume" bit (inside: or'ed
  in; outside: kept only where the parity is clear).
- With `FPU_SHAD_SCALE` bit 8 (intensity mode), a pixel in a volume whose polygon has the Shadow bit (PCW bit 7) is
  scaled by bits 7-0 / 256.
- Not drawn: two-volume mode (the second parameter set inside a volume), translucent modifier volumes (kept, counted).

Crazy Taxi: closed volumes of 7 to 27 triangles, each closed by a one-triangle "inside" header; scale 0x50 (0.31); the
Shadow bit on 88 % of the polygons. The cars' shadows: 400 to 27,000 shadowed pixels a frame .

**Mip levels** (`texture.py`): each level's place (the smaller ones first; VQ: the levels' indices after the one codebook,
the 1 x 1 level at index 0), the level of detail per 2 x 2 quad (Pinedra's, SPEC §9.8.1) with the D adjust as a bias of
log2(D / 4). Point sampling and bilinear take the nearest level; trilinear (filter modes 2 and 3, the chip's two passes)
mixes two. Crazy Taxi: D = 4 everywhere (no bias), bilinear or point, no trilinear. Flycast's table of D-adjust biases
(0, -4, -2, -1, then 0) differs from the documented D / 4; it does not matter for this game.

**Cost** (`tools/vr2/ta_frames.py`'s clock table, the original game's 40 captures): the volumes' depth-only walks (the
parity pass and the covering pass), a quad a clock and 20 clocks a triangle's fetch, come to 0.02 to 0.51 million clocks a
frame, on top of the renderer's 0.2 to 1.1 million; the worst where a large volume passes near the camera. A depth-only
walker of four quads a clock would bring the worst near 0.13 million. Mip levels cost no clocks in this count (fewer cache
misses, not counted, in the hardware).

**Against the port's pictures** the differences grow (its renderer draws neither shadows nor mip levels): the port is no
longer a reference for these frames. The original game's frames are, through Flycast's own picture, still to be captured
(its patch saves the command words, not its picture).

Tests: `tests/test_vr2.py` (a closed volume over a shadow-enabled and a plain square; the level chosen across four
coloured mip levels).

**The volumes' gaps, measured on the titles at hand (2026-12-15).** Three things of the chip's modifier volumes are not
drawn: the opaque volumes on the translucent list where the region array shares them (PV11), translucent modifier
volumes of their own (list 3), and two-volume polygons' second parameter set. Flycast with its `PND_TADUMP` patch saved
24 renders of each title's attract mode over five minutes (every 600th):

| Title | Opaque volumes | Translucent volumes | Two-volume polygons | Region array shares the volumes |
|---|---|---|---|---|
| Crazy Taxi (NAOMI) | 8 of 12 frames (2,834 triangles); 37 of 49 in the earlier captures | none | none | every frame |
| Marvel vs. Capcom 2 (NAOMI, Dreamcast) | none | none | none | every frame |
| Capcom vs. SNK 2 (NAOMI GD-ROM) | none | none | none | every frame |
| Ikaruga (NAOMI GD-ROM) | none | none | none | every frame |

The sharing is Kamui's default and only matters where opaque volumes exist, so of these titles PV11 touches Crazy Taxi
alone; nothing here uses the other two (an emulator project names NAOMI 2's two-volume mode; no NAOMI 2 title was at
hand). The Dreamcast Crazy Taxi stayed at its title screen without input and is not counted. Crazy Taxi's 49 earlier
captures (renders 300 to 14700) drawn by the model with and without `Options(shared_volumes=True)`
(`shvol_cmp.py`): 19 frames differ, most in 3 to 240 pixels; render 12600, the taxi close from the side, in 7,034 pixels
(2.3 % of the picture: the car's shadow missing on the translucent layer of the road under it), up to 155 levels. PV11 was kept.

## 14. Against Flycast's own pictures, and spec v0.2 (2026-12-01)

Flycast's picture as the reference, then the spec.

**Flycast's picture.** Its patch (`core/hw/pvr/Renderer_if.cpp`, local) now also reads back the frame its renderer drew of
each saved render (`GetLastFrame` after `Render()`, at the output framebuffer's own size: 640 x 480), beside the
command words: `tadump_N.ppm`. Run with its OpenGL 4 renderer (`pvr.rend = 3`: translucency sorted per pixel,
modifier volumes per pixel), the original disc, 28 renders.

**Found on the way: the region array shares the volumes.** The car in front of the camera in frame 4500 is
translucent and shadowed in Flycast's picture, while the translucent modifier volume list is empty. Kamui points each
tile's translucent volume list at the opaque one; the chip then applies the opaque volumes to translucent polygons, and
Flycast reads it from the region array's first tile (word 2 equal to word 4). The model does the same (`ta.py`'s
`volumes_shared`, `render.py`: each translucent fragment with the Shadow bit tested at its own depth). Frame 4500 went from
85.3 % to 98.8 % of the pixels within 32 levels.

**The model against Flycast's pictures** (`tools/vr2/ta_frames.py`, the frames drawn through `VR2_TA_FRAME`, spec v0.2's
packet): every frame 98.6 to 100 % of the pixels within 32 levels, 87.9 to 100 % within 8; the 2D screens identical.

**Colours: screen-linear or perspective-correct** (PV3, open at the time; screen-linear since 2026-12-02). The spec's screen-linear colours (Pinedra's
D28) against the chip's perspective-correct ones: the same where colours are flat or far, but on a close-up Gouraud
surface (frame 1500, a car's body filling the screen) 12 % of the pixels 3 to 32 levels off (61.5 % within 2 levels against
99.8 % with perspective-correct colours); frames 2700 and 4200 a few percent within 2 levels. Perspective-correct colours
cost 1,727 ALMs and 8 DSP blocks (D28's measurement).

**Clocks** (the original game's 3D frames): the renderer 0.39 to 1.03 million a frame, the volumes' depth-only walks up to
0.70 million more (frame 4500, the car's volume near the camera): 15.7 ms at 100 MHz for that frame's floor, about 10.5
with a depth-only walker of four quads a clock.

**Spec v0.2** (`doc/SPEC_VR2.md`): the input is the TA's parameters, the chip's register block and texture memory through
one packet, `VR2_TA_FRAME` (a frame descriptor); the parameter formats, the registers used, the object area through the
32-bit path, the region array's sharing, the textures (twiddled, rows, VQ, palettes, YUV, mip levels), the drawing rules
(background, culling, clipping, Gouraud, shading, fog as the chip's table, depth, the lists, punch-through, modifier
volumes, sorting), what v0.2 leaves out, decisions PV1-PV13. v0.1's lists stay as appendix A (`VR2_FRAME`). The model
follows it: `execute()` runs both packets, `host.py` writes both (and mirrors the object area of a runtime that keeps the
32-bit view apart, as Crazy Taxi's port does), the sprite's fourth corner in binary32. Tests: 134 (a frame through the
ring).

## 15. Crazy Taxi's CPU side on the MiSTer (2026-12-01)

The real ARM build: the decomp's native port compiled for the MiSTer's Cortex-A9 and run on the dev card
at 1000 MHz, headless (no window, pad or sound output; the renderer replaced by stubs; the software TA kept, since it is
the part the variant would take over). The work is a local copy.

**The build.** clang for `arm-linux-gnueabihf` (`-mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -fsigned-char`), static, lld;
the SH-4's float rules (round toward zero, denormals as zero) through the FPSCR; a small SDL3 stand-in; libgcc's
division helpers left to libgcc.

**The address space.** The MiSTer's kernel keeps the top gigabyte, where the console's store queues (0xE0000000) and
SH-4 registers (0xFF000000) are. They are moved to windows at 0x70000000 and 0x74000000: a pass over the game's IR in the
port's build moves a literal only where it is an address (a constant pointer; a value that becomes a pointer, followed
back through or, add, sub, select and phi, an add's literal only when the other operand is provably small; the
store-queue idiom `(a & 0x3FFFFFF) | 0xE0000000` wherever it goes; a store-queue base passed to a call), and the runtime
does the same for its own accesses. Three traps on the way: 0xE0000000 is also -0x20000000 (`(c << 24) - (32 << 24)` in
the font code) and the TA's vertex control word (data), so a literal moved by its value alone broke the text and the
vertices; IR value names are per function; and a branch in ARM state drops bit 1 of the target, so a call to a game
function at 0x8C02BC7A faulted at 0x8C02BC78 (the fault handler now reads the whole address from the `blx` register).

**Measured** (`PND_STATS`: frame rate, the game thread's and the process's CPU time a frame, vsyncs a frame;
`PND_PROF`: the program counter every millisecond of CPU time with the thread and the last call by fault;
`PND_NO_TA=1`: the vertices left unparsed, the headers and the ends of list still run so the list interrupts come as
before). The workload is the attract mode's demo drive (about 85 s, the game steps its logic by elapsed time). The same
tree built for x86 runs the drive at 60 fps (one vsync a frame). The game waits for the flip in `kmFlipFrameBuffer`,
calling an empty callback through a pointer, so its thread is always busy; the profile separates the waiting.

| The drive at 1000 MHz | fps | game thread a frame | of it waiting | work a frame |
|---|---|---|---|---|
| the port as published (the numeric library's reference build) | 12-23 | 60-66 ms | little | about 60 ms |
| the library's fast build (its own advice for a program that plays, the same bits) | 25-30 | 34 ms | 16 % | 28 ms |
| and the vertices not parsed (what the variant's TA would take) | 30 | 30 ms | 23 % | 23 ms |

**Where the 23 ms go** (the last row's profile, ms a frame): the port's model drawing (`draw_model`, the game's
transforms and lighting) 3.8; calls made through a memory fault (about 900 a frame, about 4 us each) 3.8; the game's own
C 3.7; FIPR, FTRV and FSCA computed bit-exactly in integers 3.7; the interrupt and timer model 2.7; the TA's headers and
the store-queue writes 1.7; the runtime's shims 1.2. The sound chip's emulation runs on a second thread: about 0.45 of
the other core.

**What it says for the variant.** The software TA costs about 5 ms of the 28 (`parameter`, `add_tri`); with the variant
the words go to the core's memory instead: 0.3 MB a frame at the median (0.44 MB at most, Flycast's 28 captures),
0.5-0.7 ms at the write-combined 658 MB/s. That alone leaves the drive at 30 fps on this port. The rest is the port's
design for exact results on x86: calls through faults, integer float math, the interrupt model, and every load and store
of the game's C volatile. A port written for the A9 (table calls instead of faults, NEON for FIPR and FTRV where the bits
may differ, a lighter interrupt model) might come under the 16.7 ms of 60 fps (an estimate from the profile, about 16 ms,
not measured).

**With the core drawing** (2026-12-02, doc/VR2_RTL.md step 8): the port hands each frame to the VR2 core instead of its
software TA and renderer. The drive at 1000 MHz: 25 to 29 fps, the game thread 30 ms a frame, the
same as the row without vertex parsing; the title and menus at 55 to 60 fps. The core draws the drive's frames in 11 to
21 ms and never holds the game up; the frames it drew from the running game are the model's, every pixel. The CPU side
above is what is left between this and 60 fps.

## 16. The arcade Crazy Taxi in Flycast (2026-12-11)

The arcade board's files (`naomi.zip`, `crzytaxi.zip`) joined the others, first as the reference for the shadows, then for the arcade version itself on this core.

**The capture.** Flycast with the `PND_TADUMP` patch of section 12, in its container (the ROM set as the content, `naomi.zip` in `home/.local/share/flycast`, a virtual screen, the software OpenGL): the board's
BIOS, then the game's attract mode; every 300th render from 300 to 14,700 saved, 49 of them (`out/tadump_N.bin` with
the picture Flycast draws, `tadump_N.ppm`); 300 to 670 KB of parameters a frame in the city.

**The board's texture memory is 16 MB**, twice the Dreamcast's 8: the saved frames carry 16 MB, and a texture's address
in the TCW already spans it (21 bits of 8 bytes). The model, the tools and the core take 8 MB (the address masks, the
32-bit path's bank bit 22, the core's window): with them the model draws the arcade's frames with wrong textures where
those lie above 8 MB (29 to 56 % of a frame's pixels more than 32 levels from Flycast's). With the masks at 16 MB and
the bank bit 23 (a scratch run, the model unchanged) eight renders (1500 to 13500) are Flycast's: 98.9 to 99.9 % of
the pixels within 32 levels, 85 to 97 % within 8, as the Dreamcast disc's (section 14). For arcade games on this core
the texture memory has to be 16 MB.

**Done, 2026-12-12:** SPEC_VR2 v0.6, PV22. The frame's
descriptor says which memory it is (the field word's bit 3), offsets are taken modulo the size, and the 32-bit path
keeps the Dreamcast's interleave in each 8 MB half: that last point the scratch run above had wrong (one interleave
over the whole 16 MB, bank bit 23). The city's renders did not show it, their background plane is hidden; the logo's
and the title's screens did, black where Flycast's are white and yellow, because the plane was read from the wrong
place. Flycast's mapping (`pvr_map32`: the bank bit stays 22, the offset's bit 23 is passed on) is the rule now.
All 49 saved renders against Flycast's pictures (`tools/vr2/fc_check.py`): 95.1 to 99.9 % of the pixels within 32
levels (the median 99.8 %; under 98.5 % only renders 9600, 12600 and 4800), 90.5 to 99.7 % within 8. The RTL:
`doc/VR2_RTL.md` section 14.

**The shadows** are where Flycast has them (of the pixels the volumes shade, 97 to 100 % within 32 levels), but under
fog they were too dark: SPEC_VR2 v0.4, PV20, and `doc/VR2_RTL.md` section 10.

