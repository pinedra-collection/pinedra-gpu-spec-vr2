# Pinedra GPU SPEC VR2: specification v0.11 (draft)

The PowerVR2 variant of Pinedra (doc/VR2_VARIANT.md). Normative for the variant; its
executable form is `model/pinedra/vr2/`: `ta.py` reads the chip's input (§2 to §5), `texture.py` its textures, `render.py`
draws (§6), `lists.py` and `host.py` the second input (appendix A). Everything not said here is Pinedra's
(doc/SPEC.md): the conventions (§2), the ring, its packets and fences (§7), frames and frames in flight (§4.3), setup
(§9.3), coverage (§9.5), interpolation and perspective division (§9.6, §9.7), the texture unit (§9.8), the combiner
(§9.9.2), fog (§9.9), blending (§9.10.5), resolve and the framebuffer (§9.12).

v0.2 of 2026-12-01: the variant takes what the PowerVR2 takes. Measured on Crazy Taxi: frames of the decomp's native port and of the original disc in Flycast, drawn by the
model and set against Flycast's own pictures (doc/VR2_VARIANT.md sections 12 to 14). v0.1's input, lists of triangles
with state records, stays as a second input for ports like gibletto's (appendix A).

v0.3 of 2026-12-08: a frame can be drawn as one field of it (§6.13, PV19).

v0.4 of 2026-12-11: a modifier volume's scale leaves alone what the fog put into a pixel (§6.11, PV20).

v0.6 of 2026-12-12: the texture memory can be a NAOMI board's 16 MB (§2, PV22). (v0.5, a frame's request for every
polygon smooth, PV21, was taken out again the day it was written: the chip is asked with each polygon's Gouraud bit.)

v0.7 of 2026-12-18: the core says what it is, with a tag and a level of its own (§2, PV23).

v0.8 of 2026-12-19: what a frame may hold and what is left undefined, written down (§3 "Limits", §6.7, PV24); nothing
is drawn otherwise than before. With it a list of where the core falls short of this document (§7).

v0.9 of 2026-12-20: level 2 (§2, PV25). The core says its interface level in a word of its own, takes the analog
picture's width from the OSD's options itself, and has a version number of its own. Nothing is drawn otherwise.

v0.10 of 2026-12-25: a frame that is drawn and not shown, written down (§2, PV26), and with it how a runtime does a
render into a texture on the core as it is (§7). Nothing is drawn otherwise.

v0.11 of 2026-12-26: level 3 (§2, PV27). A program's own lines in MiSTer's OSD, and the interface level 22. Nothing
is drawn otherwise.

## 1. What a port hands over

A port of a game written for the PowerVR2 hands over what the game gives the chip: the parameters its graphics library
writes into the tile accelerator (TA) for a frame, the chip's registers as the game set them, and the chip's 8 MB of
texture memory (16 MB on a NAOMI board), where the game's textures, palettes' use, background plane and region array lie. The variant draws the
frame from them.

*Informative:* a native port's runtime (a Dreamcast decomp's, such as Crazy Taxi's `port/runtime/pvr.c`) already
receives exactly these: the TA's parameters through the store queues and DMA, the register writes, the texture memory at
the console's addresses. It passes them on instead of drawing them.

## 2. Commands

Two packets more than Pinedra's (SPEC §7.2):

| Opcode | Name | Words | Fields |
|---|---|---|---|
| 0x08 | `VR2_FRAME` | 2 | word 1 = a list frame's header (appendix A) |
| 0x09 | `VR2_TA_FRAME` | 2 | word 1 = a frame descriptor's address (64-aligned, below) |

The frame descriptor (32 bytes):

| Offset | Field |
|---|---|
| 0, 4 | the TA parameters' address (32-aligned) and their length in bytes (a multiple of 32): the frame's parameters from its list init on, in the order written. With a fill word (offset 16) the length is the fill word's |
| 8 | the register block's address (64-aligned): 0x2000 bytes, the chip's registers from 0x5F8000 (the fog table at +0x200, the palette at +0x1000) |
| 12 | the texture memory's address (64-aligned): 8 MB, or 16 MB with the field word's bit 3; the chip's 64-bit view |
| 16 | 0, or the fill word's address (4-aligned): the parameters streamed (below) |
| 20 | 0, or the render's register block's address (64-aligned): the registers read when the frame is drawn (below); 0 for the block at 8 |
| 24 | the field word: 0 for the whole frame; bit 0 set: one field of it (§6.13), bit 1 which (0 its even lines, 1 its odd lines); bit 2: 0; bit 3 set: the texture memory is 16 MB (a NAOMI board's, PV22), clear: a Dreamcast's 8 MB; read when the packet is taken |
| 28 to 31 | 0 |

A frame is `SET_FB` (its framebuffer, 640 x 480; a field's 640 x 240), the frame packet, then `FRAME_END`. The frame is drawn at
`FRAME_END`, after the frame before it; every tile starts from the background plane (§6.2). The memory the packet names
stays unchanged until a fence after the `FRAME_END` has been written. A texture address in a TCW (bits 20-0 times 8) is
an offset into the texture memory, taken modulo its size (in 8 MB the TCW's bit 20 does not count).

**A frame that is not shown** (PV26). `FRAME_END` with bit 17 of its word set: the frame is drawn into `SET_FB`'s
framebuffer as any other and its fence passes when it is drawn, but the screen keeps the frame it has. A runtime
draws a render into a texture that way (§7).

**Two moments for the registers** (PV18). The registers the front end turns into the frame's triangles and states
(`FPU_CULL_VAL`, `FOG_COL_RAM`, `FOG_COL_VERT`, `FOG_DENSITY`, the fog table, `TEXT_CONTROL`, `PT_ALPHA_REF`) are read
from the block at 8 when the packet is taken. The ones the drawing reads (the background plane's `PARAM_BASE`,
`ISP_BACKGND_T`, `ISP_BACKGND_D`; `REGION_BASE` and `FPU_PARAM_CFG`; `FPU_SHAD_SCALE`, `ISP_FEED_CFG`, `PAL_RAM_CTRL`
and the palette) and the object area are read from the render's block when the frame is drawn, after the frame before
it has been; the texture memory's address too.

**Streaming** (a fill word at 16). The packet may come before the frame's parameters are all written: at the list init.
The fill word says how far they are: bits 30-0 the bytes written so far (a multiple of 32), bit 31 that they are
complete. A runtime writes it after the parameters below it reach memory; the variant reads the parameters up to it,
asks again while bit 31 is clear, and draws the frame only once it is set. The register block at 8 is written before
the packet; the render's block (at 20) before `FRAME_END`.

Each frame's parameters are parsed from a fresh state, as the chip's list init leaves its TA: no list open, no
parameter begun, no strip. A session that ends with a frame open (its program killed between the packet and
`FRAME_END`, the fill word never complete) has that frame dropped: the parameters up to the fill word's last count are
read, nothing of the frame is drawn, and the next session starts with empty tile lists.

*Informative:* the chip reads all its registers when it draws. A game that changes the fog between a frame's list init
and its `STARTRENDER` has that frame drawn with the earlier fog when its runtime streams (Crazy Taxi's attract mode: 4
frames of 5,400, at scene changes).

**The core's identity** (PV23). The control block's word at 0x10 (doc/CORE.md §6) holds **"PVR2"** in `[31:0]`
(0x32525650, the letters in memory order) where Pinedra's GL core holds "PNDR" and its ES2 profile "PES2". A program
looks at it before anything else: a port for this variant starts on no other core, and the GL core's and the ES2
profile's drivers refuse this one. `[63:32]` is the variant's **level**, counted on its own from 1 and raised when
the core takes something a port has to ask for. Level 1 is this document up to v0.6: the parameters streamed (PV18),
fields (PV19), 16 MB of texture memory (PV22). **Level 2** (PV25, core 0.2.0) adds nothing a port sends: the word at
0xC0 below, the analog picture's width taken from the OSD's options by the core itself (doc/CORE.md §7; a core of
level 1 takes it from the tagged word at 0x48 alone, into which a runtime copies the OSD's), and the core's own
version at 0x58. **Level 3** (PV27, core 0.3.0) adds nothing a port sends either: a program's own lines in MiSTer's
OSD (doc/CORE.md §6, "A program's own OSD lines": options and actions of a port in the core's menu, which a port
reads at 0x2010 and 0x2018), and what the core's framework took from the GL core's of its 1.7.0 (the analog pixels
taken where the scanout names them, the interlaced modes' field sync at a line sync's beginning or half a line
before one, doc/CORE.md §7). A port that needs a later level says which and why when it finds an older core; a port
made for level 1 runs on levels 2 and 3 unchanged.

What the variant shares with the GL core (the control block, the ring and its fences, the display words, the
heartbeat, the input ring, the OSD's words) is that of one of the GL core's identity levels: 20 (core 1.6.0) in the
cores of levels 1 and 2, 22 (core 1.7.0) from level 3 on. That is the
core's **interface level**, the one number every program but a port's own runtime asks for (doc/CORE.md §6,
"Levels": Pinedra's rule for all its cores). A core of level 1 does not say it: the device layer has it as
`PND_VR2_SHARED` (`driver/src/dev.h`), and another program takes such a core's interface level for 0. From level 2
on the core writes it after reset, with the word at 0x10, into the control block's word at **0xC0**: `[15:0]` the
interface level (20, from level 3 on 22), `[31:16]` the level, `[63:32]` the tag; a program takes it only while the last two repeat the
word at 0x10. A level that changes what such a program can see raises the interface level too.

The version at 0x58 is written as in the GL core. In a core of level 1 it names the GL core the shared parts were
taken from (1.6.2). From level 2 on it is the variant's own, as its OSD shows it: MAJOR 0 while the core is a beta,
MINOR the level, PATCH for a fix or another seed (0.2.0 the first, 0.3.0 the first of level 3).

*Informative:* the cores built before 2026-12-18 (up to seed 873 of the 16 MB build) report the GL core's identity,
"PNDR" with level 20. A port built for the tag does not start on them, nor an older port on a core with the tag: the
core and the port are changed together.

## 3. The TA parameters

Parameters of 32 or 64 bytes, each starting with a parameter control word (PCW):

| PCW bits | Field |
|---|---|
| 31-29 | parameter type: 0 end of list, 1 user tile clip, 2 object list set, 4 polygon or modifier volume, 5 sprite, 7 vertex |
| 28 | vertex: end of strip |
| 26-24 | global parameter: list type (0 opaque, 1 opaque modifier volume, 2 translucent, 3 translucent modifier volume, 4 punch-through) |
| 7 | Shadow: modifier volumes act on the polygon (§6.11) |
| 6 | Volume: polygon: two parameter sets; modifier volume: the volume's last polygon |
| 5-4 | colour type: 0 packed, 1 float, 2 intensity with a face colour, 3 intensity with the last face colour |
| 3, 2, 1, 0 | texture, offset colour, Gouraud, 16-bit texture coordinates |

**Lists.** The first global parameter (type 4 or 5) after an end of list opens a list of its list type; the parameters
up to the next end of list belong to it. Types 1 and 2 are skipped.

**Global parameters.** Polygon (type 4): PCW, ISP/TSP word, TSP word, TCW, then: a face colour as four binary32 (a r g b)
at words 4-7 for colour type 2 without offset (32 bytes); for colour type 2 with the offset bit, 64 bytes with the face
colour at words 8-11 and the face offset colour at 12-15; for two parameter sets (Volume) with colour type 2, 64 bytes
with the face colours at 8-11 and 12-15; otherwise 32 bytes. Sprite (type 5): PCW, ISP/TSP, TSP, TCW, the base colour and
the offset colour (packed ARGB), 32 bytes. Modifier volume (type 4 in list 1 or 3): PCW, its ISP word (bits 31-29 the
volume instruction: 0 none, 1 inside, 2 outside; 28-27 culling), 32 bytes.

**Vertices** (type 7), by the polygon's PCW (two parameter sets: the first set is used, §7):

| Kind | PCW | Bytes | Words after the PCW: x, y, 1/w (binary32), then |
|---|---|---|---|
| 0 | untextured, packed | 32 | 4, 5 unused; 6 base colour |
| 1 | untextured, float | 32 | 4-7 base a r g b |
| 2 | untextured, intensity | 32 | 6 base intensity |
| 3 | textured, packed | 32 | 4, 5 u, v; 6 base; 7 offset |
| 4 | textured, packed, 16-bit uv | 32 | 4 u (bits 31-16) and v (15-0), the top halves of binary32; 6 base; 7 offset |
| 5 | textured, float | 64 | 4, 5 u, v; 8-11 base a r g b; 12-15 offset |
| 6 | textured, float, 16-bit uv | 64 | 4 uv; 8-11 base; 12-15 offset |
| 7 | textured, intensity | 32 | 4, 5 u, v; 6 base intensity; 7 offset intensity |
| 8 | textured, intensity, 16-bit uv | 32 | 4 uv; 6, 7 intensities |
| 9 | untextured, packed, two sets | 32 | 4 base (5 the second) |
| 10 | untextured, intensity, two sets | 32 | 4 intensity (5 the second) |
| 11 | textured, packed, two sets | 64 | 4, 5 u, v; 6 base; 7 offset (8-11 the second) |
| 12 | textured, packed, 16-bit uv, two sets | 64 | 4 uv; 6, 7 (8-11 the second) |
| 13 | textured, intensity, two sets | 64 | 4, 5 u, v; 6, 7 intensities (8-11 the second) |
| 14 | textured, intensity, 16-bit uv, two sets | 64 | 4 uv; 6, 7 (8-11 the second) |

A float colour channel v becomes 0 if not greater than 0, 255 if at least 1, else trunc(v x 255 + 0.5), computed exactly
(PV14). An intensity i gives a colour of the face colour's alpha and its red, green and blue times i, the product exact (the
offset: the face offset colour). The
offset colour is 0 when the PCW's offset bit is clear.

**Strips.** A polygon's vertices form strips: from the third vertex of a strip on, each vertex makes a triangle with the two
before it, every second one with those two swapped (so all keep one winding); a vertex with the end-of-strip bit ends the
strip.

**Sprites.** A vertex parameter of 64 bytes: corners A, B, C (x, y, 1/w at words 1-9), D's x, y (10, 11), and A's, B's,
C's 16-bit texture coordinates (13-15). D's 1/w and texture coordinates come from the plane through A, B, C (binary32, one
rounding an operation: k1, k2 from the determinant of the screen positions, then a + k1 (b - a) + k2 (c - a)). The
triangles A B C and A C D, the sprite's colours on every corner.

**Modifier volumes.** In list 1 or 3 each vertex parameter (64 bytes) is one triangle: x, y, 1/w of its three corners at
words 1-9.

**Limits** (PV24). A frame may have up to 2,048 states: a state is a global parameter of a polygon or sprite that differs
from the one before it in what the drawing reads, which is the list, PCW bits 7-2, ISP bits 31-26, the TSP word and, with
a texture, the TCW. A frame with more draws some polygons with another's state. The frame's records and tile lists go
into the bin heap the program names (doc/CORE.md §6); a frame that outgrows it is drawn without the rest, and the
control block's overflow flag says so. An infinite 1/w or texture coordinate is not defined: nothing here says what
such a triangle draws (x and y: §6.3).

*Informative:* Crazy Taxi's frames have 4 to 637 states; the frames of `tools/vr2/synth_frames.py` up to 1,300.

## 4. Registers and the object area

| Register | Use |
|---|---|
| `REGION_BASE` (0x02C), `FPU_PARAM_CFG` (0x07C) | the region array (below) |
| `PARAM_BASE` (0x020), `ISP_BACKGND_T` (0x08C), `ISP_BACKGND_D` (0x088) | the background plane (§6.2) |
| `FPU_SHAD_SCALE` (0x074) | bit 8 intensity volume mode, bits 7-0 the scale (§6.11) |
| `FPU_CULL_VAL` (0x078) | the culling threshold (binary32, §6.3) |
| `ISP_FEED_CFG` (0x098) | bit 0: the translucent list in the order sent (§6.12) |
| `FOG_COL_RAM` (0x0B0), `FOG_DENSITY` (0x0B8), `FOG_TABLE` (0x200) | fog (§6.8) |
| `TEXT_CONTROL` (0x0E4), `PAL_RAM_CTRL` (0x108), the palette (0x1000) | textures (§5) |
| `PT_ALPHA_REF` (0x11C) | the punch-through threshold (§6.10) |

**The object area** (the background plane, the region array) is read through the chip's 32-bit path: offset a in the
32-bit view is `(a & 3) | ((a & 0x3FFFFC) << 1) | (4 if a & 0x400000)` in the 64-bit view the frame names. In 16 MB
each half of the memory is interleaved that way by itself: the offset's bit 23 stays where it is (PV22).

*Informative:* a runtime that keeps the two views apart (Crazy Taxi's port does: the CPU's stores reach only its 32-bit
copy) writes these words into the 64-bit view at the mapped offsets.

**The region array's first tile** at `REGION_BASE`: when its word 2 (the opaque modifier volume list) equals its word 4
(the translucent one), the chip's opaque modifier volumes also act on the translucent list, its tiles then pointing both
lists at the same volumes; the variant does not draw that (§6.11, PV11). It bins itself and reads nothing else of the
array.

## 5. Textures

A polygon's TCW and TSP: the address (TCW bits 20-0 times 8), the format (TCW 29-27: 0 ARGB1555, 1 RGB565, 2 ARGB4444,
3 YUV422, 4 bump map, 5 4-bit palette, 6 8-bit palette), VQ (30), mipmapped (31), the size (TSP 5-3 and 2-0: 8 << n), the
filter (TSP 14-13: 0 point, 1 bilinear, 2 and 3 trilinear), clamp u, v (TSP 16, 15), flip u, v (TSP 18, 17), the D adjust
(TSP 11-8).

- **Twiddled** (the default): texel (x, y) at index `interleave(y, x)` (bit b of y at bit 2b, of x at 2b + 1) within
  squares of the shorter side, the squares one after another.
- **In rows** (TCW 26, formats 0 to 3, not VQ): row after row, the row TEXT_CONTROL bits 4-0 times 32 texels long when TCW
  25 is set, else the width.
- **VQ:** a codebook of 256 entries of four 16-bit texels (a 2 x 2 block: (0,0), (0,1), (1,0), (1,1)) at the address, then
  one byte a block, twiddled over the half-size picture.
- **Palettes:** palette RAM entry (base + index) mod 1024, the base TCW 26-21 times 16 (4-bit) or 26-25 times 256 (8-bit); the
  entries in PAL_RAM_CTRL's format (0 ARGB1555, 1 RGB565, 2 ARGB4444, 3 ARGB8888).
- **YUV422:** texel pairs sharing u and v.
- **16-bit texels:** ARGB1555 (`[15]` a), RGB565, ARGB4444, widened as Pinedra's (SPEC §8.3); bump maps not drawn (grey).
- **Mip levels** (square textures, not in rows): the smaller levels first. A level of side s starts at texel
  `3 + sum of t x t for t = 1, 2, 4 ... < s` (16-bit; half that in bytes for 4-bit, that in bytes for 8-bit); VQ: the levels'
  indices after the one codebook, the level of side s at index `1 + sum of (t/2)^2 for t = 2, 4 ... < s`, side 1 at 0.
- **Sampling:** Pinedra's (SPEC §9.8.2) on the chosen level. The level of detail per 2 x 2 quad as Pinedra's (§9.8.1) plus
  the D adjust as a bias of log2(D / 4) (D 0: none). Point and bilinear take the nearest level, trilinear mixes the two
  either side. Wrap per axis: clamp, else flip (mirror), else repeat.

## 6. Drawing a frame

### 6.1 Order

The palette and fog table come from the register block; every pixel starts as the background plane; then the opaque
list, the punch-through list, the opaque modifier volumes (§6.11), the translucent list, each in the order sent.

### 6.2 The background plane

`ISP_BACKGND_T` names a polygon in the object area at `(PARAM_BASE & 0xF00000) + tag address x 4` (tag address: bits
23-3): its ISP/TSP, TSP and TCW words, then vertices of `3 + skip` words (skip: bits 26-24), the first at the tag offset
(bits 2-0). Its three vertices' base colours (after x, y, z and, when textured, the texture coordinates) are the plane's
corners a, b, c at (-256, 0), (896, 0), (-256, 480); its depth is `ISP_BACKGND_D` (binary32) everywhere. At a pixel centre
(x', y') = (x + 0.5, y + 0.5): weights w0 = E(b, c), w1 = E(c, a), w2 = 1 - w0 - w1 with E(p, q) = ((q.x - p.x)(y' - p.y) -
(q.y - p.y)(x' - p.x)) / A and A the corners' doubled area; each channel `max(0, min(255, trunc(w0 ca + w1 cb + w2 cc +
0.5)))`; the same colour everywhere when the three are equal. A textured background is drawn in its colours (§7).

### 6.3 Culling

Of the triangle as sent, with A = (x1 - x0)(y2 - y0) - (y1 - y0)(x2 - x0) in binary32: dropped if A is 0 or not a number,
or if a corner's x or y is 2^64 or more from 0 (PV16);
culling mode (ISP bits 28-27) 1 to 3 drop |A| < FPU_CULL_VAL; 2 also A < 0; 3 also A > 0.

### 6.4 Clipping to the guard band

As v0.1 (appendix A, §A.6): corners outside +-4096 pixels clipped (binary32), the polygon drawn as a fan.

### 6.5 To Pinedra's triangle

x, y in S14.8 (nearest even), `rhw` = 1/w, the colour the base colour, s, t = u, v, `fog` = 255 - F (§6.8). Pinedra's
setup, coverage and planes: colours screen-linear (D28, PV3), fog and texture coordinates perspective-correct; the
offset colour three more class A planes. A corner the clipping makes takes each colour channel interpolated on the
screen, rounded to the nearest (ties to even) and clamped to 0-255. The PCW's Gouraud bit clear: the triangle takes vertex 2's colours (flat). TSP bit 20
clear: the colour's alpha is 255; TSP bit 19 set: the texel's alpha is 255.

### 6.6 Shading

TSP bits 7-6 through Pinedra's combiner, stage 0: decal REPLACE(texture) / REPLACE(texture); modulate MODULATE(texture,
primary) / REPLACE(texture); decal alpha INTERPOLATE(texture, primary, texture alpha) / REPLACE(primary); modulate alpha
MODULATE / MODULATE. Untextured: the vertex colour. The offset colour: stage 1, ADD(previous, offset) / REPLACE(previous).

### 6.7 Depth

A triangle (each of the fan's, §6.4) with a corner whose 1/w is not greater than 0 is not drawn (PV24).
A pixel's depth is its 1/w from the W plane (`eval_w`: mantissa m, exponent e_w; depth = m x 2^(e_w - 26)); pixels whose
depth is not greater than 0 are not drawn. The tile buffer holds a depth as 24 bits, binary32's 8 exponent bits and the
first 16 fraction bits of the exact value, rounded down (0 below 2^-126, exponent 254 and fraction 0xFFFF from 2^128
on; `render.py` r5); a pixel's depth takes that form before its test, which compares it with the stored one as numbers
(bigger is nearer), and is written so. The background's depth is ISP_BACKGND_D in that form. A modifier volume's
triangles compare their exact 1/w with the stored depths (§6.11).

### 6.8 Fog

TSP bits 23-22: 0 table, 1 vertex (not drawn, §7), 2 none, 3 table 2. Each corner's fog amount F (0 to 255) from the table
at its 1/w (after clipping): q = FOG_DENSITY's value (mantissa bits 15-8 over 128, times 2 to the signed exponent in bits
7-0) times 1/w, rounded to binary32; q < 1 or not a number counts as 1; q >= 256 counts as 256 - 2^-16. Of q's encoding,
e = exponent - 127, i = 16e + bits 22-19, r = bits 18-0: with table entry i's start s (bits 15-8) and end t (7-0),
`F = (s (2^19 - r) + t r + 2^18) >> 19`. Each pixel's fog value f is Pinedra's (class C); "table": the colour becomes
`lerp8(fog colour, colour, f)` per channel; "table 2": the fog colour with alpha 255 - f. The fog colour is FOG_COL_RAM.

### 6.9 The lists

| List | Depth test | Depth write | Colour |
|---|---|---|---|
| opaque | ISP bits 31-29 | ISP bit 26 clear | written |
| punch-through | GEQUAL | yes | dropped if its alpha < PT_ALPHA_REF (bits 7-0), else blended |
| translucent | GEQUAL | no | sorted and blended (§6.12) |

Blending is Pinedra's (SPEC §9.10.5) with the TSP's factors (bits 31-29 source, 28-26 destination): zero, one, "other"
(DST_COLOR as a source factor, SRC_COLOR as a destination factor), 1 - other, source alpha, 1 - source alpha, destination
alpha, 1 - destination alpha; equation add.

### 6.10 Punch-through

As the table above; the TSP's factors apply (as Flycast and gibletto's renderer draw it).

### 6.11 Modifier volumes

A volume is the triangles of the headers from one header with an instruction (1 inside, 2 outside: the volume's last
polygon, PCW bit 6) back to the last such header. For a depth z at a pixel, each of the volume's triangles covering the
pixel (Pinedra's coverage, culled by its header's mode as §6.3, clipped as §6.4) whose 1/w is greater than z flips the
parity; a header with an instruction that is not its volume's last sets it instead (an open volume). The volume then acts
on the pixels its triangles cover: "inside" or's the parity into the pixel's in-volume bit, "outside" keeps the bit only
where the parity is clear. The opaque volumes are tested at the opaque and punch-through surface's depth, after the
punch-through list. The translucent list is not shaded by them, even when the region array shares them (§4; PV11). With
FPU_SHAD_SCALE bit 8 (intensity mode), a pixel in a volume whose polygon has the Shadow bit has its red, green and blue
scaled by k / 256, k = bits 7-0, except what the fog put into them (the chip scales a colour before it fogs it; PV20).
Kept with each pixel of the opaque and punch-through surface, beside its polygon's Shadow bit, is the fog's share A of
the fragment written there last, 7 bits: `(255 - f) >> 1` under table fog, f the pixel's fog value (§6.8), and 0
without fog. With `B = (A << 1) | (A >> 6)` and for each channel `G = (fog colour x (256 - k) + 128) >> 8`, the pixel
becomes `(c x k + G x B + 128) >> 8`: without fog `(c x k + 128) >> 8`. A polygon under "table 2" fog, whose pixels
are the fog colour alone, is not shaded.

### 6.12 Sorting the translucent list

As v0.1 (appendix A, §A.7): per pixel, far to near and at one depth in the order sent, a buffer of four fragments, the
farthest of five blended at once. A fragment with alpha 0 under source-alpha blending with 1 - source alpha or one is not
held. ISP_FEED_CFG bit 0 set: blended as they come.

### 6.13 A field

A frame whose descriptor's field word (§2) has bit 0 set is drawn as one field of it: its even lines (0, 2, 4, ...; bit 1
clear) or its odd lines, into a framebuffer of half the frame's lines. Everything up to §6.5's corners is the whole
frame's: culling (§6.3) and clipping (§6.4) see the corners as sent. Then each corner's y in S14.8, Y, becomes
`floor(Y / 2) + 64` for the even field and `floor(Y / 2) - 64` for the odd one (y / 2 +- 1/4: the field's line n has its
centre where the frame's line 2n, or 2n + 1, has its own); a modifier volume's corners the same. Setup, coverage, the
planes, the tiles and the level of detail are then the field's own, as a frame's of that size. The background plane
(§6.2) is evaluated at the frame's line: y' = 2n + p + 0.5 for line n of field p.

*Informative:* which field a frame is drawn as is its runtime's choice: the one the screen scans when the frame is
shown (doc/VR2_RTL.md §7). A field's lines are two of the frame's lines apart, so where a texture's step down the
screen is the larger one, a field takes the next smaller level than the frame would. With corners on whole lines a
field's pixels are the frame's exactly; otherwise pixels on an edge can differ (the halving is of the rounded Y).

## 7. Not in v0.4

Two-volume polygons' second parameter set (the first is drawn); translucent modifier volumes of their own (list 3; counted);
vertex fog; bump maps; a textured background plane (its colours); render to a texture and the framebuffer's formats and
scaler (the frame goes to `SET_FB`'s 640 x 480 framebuffer); user tile clips; the colour clamp; the second accumulation
buffer; the TA's own object lists (the variant bins itself). The faster triangle setup stage 2 needs (doc/VR2_VARIANT.md
section 4).

**A render into a texture** is the runtime's to finish. It sends the frame not shown (§2) into a framebuffer of its
own, reads the picture there once the frame's fence has passed, and stores it in the texture memory at the render's
address, in the render's format and row length (the chip's `FB_W_SOF1`, `FB_W_CTRL`, `FB_W_LINESTRIDE`). The
polygons that use it read a texture in rows (§5), which needs `TEXT_CONTROL`'s row length in the block at 8
(`doc/PORTING.md` section 6.5).

Of the titles at hand (Crazy Taxi, Marvel vs. Capcom 2 on NAOMI and Dreamcast, Capcom vs. SNK 2, Ikaruga; Flycast's saved
renders of their attract modes, 2026-12-15) none sends two-volume polygons or translucent modifier volumes; only Crazy
Taxi uses modifier volumes at all, where PV11 leaves its translucent surfaces unshadowed (doc/VR2_VARIANT.md section 13).

**Where the core falls short of this document** (2026-12-19; doc/VR2_RTL.md section 17, with a frame for each in
`tools/vr2/synth_frames.py --known`): a background plane whose corners differ in colour is filled with the first
corner's (§6.2); twiddled YUV422 pairs a texel with the one below it instead of the one beside it (in rows it is as §5);
with the stride, the texels past the row's length are not the next row's; a texture that runs past the texture memory's
end is read on past it, not from offset 0. None of the titles at hand sends any of these. And the core takes the
chip's input alone: the list input of appendix A (`VR2_FRAME`) is the model's, and its packet is passed over with the
control block's unknown-opcode flag set. (The core counts opcode 0x08 as one word and passes the header's address
over as an unknown packet of its own, which an address of the window is: 0x30 to 0x3F in the top byte. A host keeps
the two words together as §2 has them.)

## 8. Decisions

| # | Decision | Why |
|---|---|---|
| PV1 (v0.2) | The input is the TA's parameters, the chip's registers and texture memory; lists of triangles a second input (appendix A) | Ports built on Kamui hand over exactly these (Crazy Taxi's native port, the original game in Flycast); the model draws Crazy Taxi from them |
| PV2 | Translucency sorted per pixel in a buffer of four fragments, the farthest blended when full | gibletto's frames: one key per triangle leaves 35 % of CvS2's glow scene wrong; four layers within 8 levels everywhere; two buffers cost no clocks; Crazy Taxi the same |
| PV3 | Colours screen-linear (Pinedra's D28), the offset colour's too. The PowerVR2's perspective-correct colours were tried first; built, every one of the 35 saved frames bit-exact, the core did not fit (42,205 of 41,910 ALMs before the volumes and the CRT width's PLL: doc/TIMING_LOG.md); screen-linear was chosen then (2026-12-02) | Screen-linear colours are within 8 levels on gibletto's frames but 3 to 32 levels off on 12 % of Crazy Taxi's frame 1500 (a car's Gouraud body filling the screen; doc/VR2_VARIANT.md section 14). Perspective-correct colours cost about 525 ALMs a channel (the divider's share and a 65-bit stepper plane), seven channels with the offset colour |
| PV4 | Fog from the table at the vertices (open) | One lookup a corner; gibletto's MvC2 fights 0.2-0.3 % 9-32 levels off along the horizon; Crazy Taxi draws no fog |
| PV5 | Depth as 1/w from the W plane | The PowerVR2's depth |
| PV6 | A guard band of +-4096 pixels, clipped in the front end | The games send triangles cut at their near plane reaching 2.5 x 10^8 pixels |
| PV7 | (v0.1's list input: the triangle record is gibletto's `RD_TRI` layout) | His lists can be handed over without a copy |
| PV8 | The offset colour through combiner stage 1, in its texel's place | No second texture path |
| PV9 | The Gouraud bit honoured (flat: vertex 2's colours) | The original Crazy Taxi sets it on 80 % of its lit models and clears it on the rest |
| PV10 | Punch-through blended with its factors, thresholded by PT_ALPHA_REF | Flycast and gibletto's renderer |
| PV11 | Opaque modifier volumes in intensity mode on the opaque and punch-through surface; not on the translucent list, even when the region array shares them (2026-12-02: left unshadowed for now) | Crazy Taxi's car shadows. Its region array shares the volumes in all 35 saved frames, but the chip's rule (each translucent fragment tested at its own depth) needs a second walk of a tile's volumes against every held layer, about 1,500 to 2,000 ALMs and 0.15 to 0.3 million clocks a heavy frame, with the core near the chip's limit. What it leaves out: the taxi's own see-through parts inside its shadow, 325 and 180 pixels of frames 4500 and 8400, up to 156 levels brighter. Taking the solid surface's shadow instead fixes almost none of them (62 of 325, 0 of 180). Flycast shades them; the model keeps the rule as an option. Measured again 2026-12-15 on 49 frames Flycast saved of the arcade set: 19 differ, most in 3 to 240 pixels, one (render 12600, the taxi close from the side) in 7,034, the car's shadow missing on the translucent layer of the road under it; kept as it is for now (doc/VR2_VARIANT.md section 13) |
| PV12 | Mip levels by Pinedra's per-quad level of detail with the D adjust as log2(D / 4) | The documented D / 4 scale; Flycast's table (0, -4, -2, -1, then 0) differs, Crazy Taxi uses D = 4 only |
| PV13 | The fog table as the chip's: each entry a start and an end, mixed by the fraction | Flycast's fog texture; v0.1 mixed neighbouring entries |
| PV14 | Float and intensity colours to 0-255 exactly: the intensity's product and v x 255 + 0.5 without rounding | Hardware keeps the 48-bit product and needs no rounding step; the model's binary64 rounded v x 255 in rare cases. Crazy Taxi's 28 frames: no vertex of 397,377 changed (2026-12-01) |
| PV15 | Every binary32 value the front end computes with (a corner's x, y, 1/w, u, v; a sprite's corners) is read by Pinedra's rules (SPEC §2): subnormals and NaN as +0 | The arithmetic is Pinedra's binary32 (one rounding an operation, FTZ), whose units flush their inputs; the model now flushes them where they enter. Crazy Taxi sends 31,845 negative subnormal v coordinates in 28 frames, which texturing already took as 0: no picture changes (2026-12-01) |
| PV17 | Depths kept as 24 bits: binary32's exponent and 16 fraction bits, the exact 1/w rounded down; a pixel's test on that form (doc/VR2_RTL.md R5) | The tile word stays 64 bits (24 depth, 8 stencil). Measured 2026-12-01 in the model, six Crazy Taxi frames: 0 to 4 pixels of 307,200 differ from exact depths, where near-coplanar surfaces meet. The lanes compare 24-bit depths as they are; the volume walk compares the exact 1/w with them (rtl/vr2/vr2_vol_walk.sv) |
| PV18 | The parameters streamed: the frame packet at the list init with a fill word, the front end's registers read then, the drawing's at `FRAME_END` (owner, 2026-12-02) | The chip's TA takes the parameters while the game sends them, so after `STARTRENDER` only the drawing is left; a variant handed the whole frame at `STARTRENDER` starts its front end only then. Crazy Taxi's drive measured on the MiSTer: the game sends a frame in about 10 ms, the variant's front end takes about 8 ms of the 18 to 28 after `STARTRENDER`, and the game waits for the drawing's end before it sends the next one. The front end computes fog at the vertices (PV4) and the states' alpha reference and stride, so it needs those registers when it starts; between Crazy Taxi's list inits and `STARTRENDER`s the fog table and density changed in 4 frames of 5,400, the others the front end reads never |
| PV20 (v0.4) | In intensity mode a volume's scale leaves alone the fog's share of a pixel: the share kept with the pixel in 7 bits, the shading `(c k + G B + 128) >> 8` (§6.11). v0.3 scaled the pixel as it stood, fog and all (changed 2026-12-11) | The chip scales a polygon's colour before the fog is mixed in (Flycast's per-pixel renderer: the factor, then the fog), so a shadow under fog is lighter than the same shadow without. Found on the arcade Crazy Taxi (the NAOMI board's, in Flycast: `doc/VR2_VARIANT.md`), where fog lies over the shadows (a share of 0.12 in renders 7500 and 9900): v0.3's shadows were 21 levels darker than Flycast's, 0 to 1 % of the shadowed pixels within 8 levels; with this rule 99.6 to 100 % (six of eight renders 99.5 % and more; the Dreamcast disc's render 2700, no fog on its shadows, the same before and after). The volumes are walked after the surface is drawn, so the colour before its fog is gone by then: the share is kept instead, 7 bits beside the Shadow bit in the pixel's word, and the fog colour's part comes back by one product more (at most 2 levels from scaling before the fog) |
| PV19 (v0.3) | A frame can be drawn as one field: each corner's S14.8 y halved and moved a quarter of a line where the corners go to setup, after culling and clipping (proposed 2026-12-07; 2026-12-08: the core's work taken up again, the fields first) | Crazy Taxi's busy scenes take the core 22 ms a frame, more than a refresh, while the game's CPU side holds 60 frames a second (the Dreamcast port's log, 2026-12-08); a 480i screen shows one field a refresh. Measured 2026-12-07 on the 35 saved frames with the halving done in the parameters, the RTL unchanged: a field takes 0.60 of the frame's clocks (0.51 to 0.70), the heaviest 12.4 ms, none over a refresh (seven of the whole frames are). Halving the rounded Y leaves the front end's arithmetic, culling and clipping the frame's and costs a shift and an adder; the binary32 y halved before its rounding would differ by 1/256 of a line at most |
| PV22 (v0.6) | The texture memory is 8 MB or 16 MB, said by the frame's descriptor (the field word's bit 3): offsets are taken modulo the size, and the 32-bit path keeps the Dreamcast's interleave in each 8 MB half (§2, §4) | The chip is the same on both boards; how much memory is wired to it is the board's. A NAOMI title's textures lie anywhere in 16 MB: with 8 MB, 29 to 56 % of an arcade Crazy Taxi frame's pixels were wrong. Flycast, the reference for the 49 frames this was checked on, maps the 32-bit path so (a first try with one interleave over the whole 16 MB read the background plane from the wrong place: the logo's and the title's screens black where they are white and yellow) |
| PV23 (v0.7) | The core says what it is: "PVR2" at the control block's 0x10 and a level of its own from 1; the shared parts' level (20) a constant of the device layer (§2) | The variant reported the GL core's identity ("PNDR", level 20): the GL driver would take it for its core, and a port the GL core for this one. The tag and the level follow the rule of Pinedra's ES2 profile ("PES2", levels from 1; its SPEC_ES2 §8, agreed 2026-12-15), so the three cores are told apart in one way |
| PV16 | A triangle with a corner's x or y at 2^64 or beyond (or infinite) is not drawn, like a culled one (polygons and modifier volumes) | Clipping such a corner can leave a new corner at infinity (t = 0 from inf / inf), which no position holds; below 2^64 every difference the clipping takes is finite. Games stay far below it (Crazy Taxi's farthest corners about 2.5 x 10^8 pixels) |
| PV25 (v0.9) | Level 2: the interface level in a word of its own (0xC0), the analog picture's width from the OSD's options in the core, the core's own version number (§2) | Pinedra's cores agreed on 2026-12-20 that a program which draws nothing asks for the interface level and never for a variant's own level (doc/CORE.md §6, "Levels"): Pinedra Collection's daemon took a VR2 core for level 0 and its OSD line "Quit to Pinedra Collection" did nothing. The width was a runtime's to copy since 2026-12-19 because the core read the tagged word alone (doc/VR2_RTL.md section 20). The version still named the GL core |
| PV24 (v0.8) | Written down, as the model and the core have done from the start: at most 2,048 states a frame (§3); a triangle of the fan with a corner's 1/w not above 0 is not drawn (§6.7); an infinite 1/w or texture coordinate is left undefined | Found with frames made for the purpose (`tools/vr2/synth_frames.py`, doc/VR2_RTL.md section 17): the core's state table has 2,048 places for a frame's polygons (`rtl/vr2/vr2_state.sv`), the front end and the model both leave out a fan triangle whose corner has no positive 1/w, and the model stops on an infinite 1/w, u or v, which no check of the core covers |
| PV26 (v0.10) | Written down: `FRAME_END`'s bit 17, the frame drawn and not shown (§2); a render into a texture is the runtime's to finish with it (§7) | The command processor is Pinedra's and has had the bit from the start (doc/SPEC.md §4.3, D25), but this document did not say so, and a port written from it could only leave such renders out: a NAOMI title that draws its title picture once into a texture and shows it as one polygon from then on (Virtua Tennis 2) had a black screen for 290 frames. On core 0.2.3 on the device, from that title's dumped frames (2026-12-25): the frame sent with the bit is the frame shown, pixel for pixel, while the screen keeps the frame before; with that picture stored as RGB565 in rows of 640 the polygon's frame is the model's in all 307,200 pixels. Storing the picture in the core itself would take a second pixel format and row length in the framebuffer's writer, in a device that is 99 % full |
| PV27 (v0.11) | Level 3: a program's own lines in MiSTer's OSD (the control block's 0x60 [23:16] and 0x3000, the GL core's contract of its level 22 word for word), interface level 22 (§2) | A port's options had no place a player could reach: MiSTer's menu showed the core's own lines only, and a port that wanted a page of options needed a main program of its own. With the GL core's contract the same tool and the same part of Pinedra Collection's daemon serve both cores, and they ask for the interface level alone. With the shared files came what the GL core's framework had gained since level 20 (the analog pixels where the scanout names them, the field sync's place), which the level's number now says honestly |

## Appendix A. The list input (v0.1)

### A.1 What a port hands over, and the packet

A port that builds lists of screen-space triangles (gibletto's library does) writes the lists, a state table, the
textures in Pinedra's block layout and a frame header into the core's memory and sends `VR2_FRAME` (§2) with the
header's address. The frame is drawn by §6; what differs is said here.

### A.2 The frame header (256 bytes)

| Offset | Type | Field |
|---|---|---|
| 0 | u32 | the state table's address (4-aligned, §5) |
| 4, 8 | u32, u32 | the opaque list's address (4-aligned) and its number of triangles |
| 12, 16 | u32, u32 | the punch-through list's |
| 20, 24 | u32, u32 | the translucent list's |
| 28 | u32 | the palette's address (4-aligned): 1,024 ARGB words (§A.5.3) |
| 32 | u32 | flags: bit 0 `PRESORT`: the translucent list is blended in the order sent (§6.12); other bits 0 |
| 36 | u32 | the fog colour, ARGB (alpha unused) |
| 40 | binary32 | the fog density |
| 44 | 3 x 28 bytes | the background plane: three vertices as in §4 (its corners; u, v and offset unused) |
| 128 | 128 x u8 | the fog table, 0 to 255 for no fog to all fog |

### A.3 Triangle records (88 bytes)

A list is its triangles' records one after another, the order they are drawn in.

| Offset | Type | Field |
|---|---|---|
| 0 | u16 | the state's index in the state table |
| 2 | u16 | unused (the port's) |
| 4 + 28k | | vertex k (k = 0, 1, 2): |
| +0, +4 | binary32 | x, y in pixels; the frame's top left corner is (0, 0), pixel centres at +0.5 |
| +8 | binary32 | 1/w, greater than 0; bigger is nearer |
| +12, +16 | binary32 | u, v: 1.0 is the texture's width, height |
| +20 | u32 | the base colour, ARGB (alpha in bits 31-24) |
| +24 | u32 | the offset colour, ARGB (alpha unused) |

*Informative:* this is the layout gibletto's library (`RD_TRI` of his ports' `rd_list.h`, 32-bit ARM) fills
already, so his lists can be written straight into the core's memory (PV7).

### A.4 State records (16 bytes)

| Word | Bits | Field |
|---|---|---|
| 0 | [2:0] | depth compare of the opaque list (never, less, equal, lequal, greater, notequal, gequal, always: SPEC §9.10.4's codes) |
| | [3] | depth write (opaque list) |
| | [6:4], [9:7] | source and destination blend factor: zero, one, other, 1 - other, source alpha, 1 - source alpha, destination alpha, 1 - destination alpha; "other" is the destination's colour for the source factor and the source's for the destination factor |
| | [11:10] | shading: decal, modulate, decal alpha, modulate alpha |
| | [12] | 1: the vertex colours' alpha is used; 0: taken as 255 |
| | [13] | 1: the texels' alpha is used; 0: taken as 255 |
| | [14] | 1: bilinear filtering; 0: point sampling |
| | [15] | 1: the offset colour is added |
| | [16] | 1: flat: the triangle takes vertex 2's colours |
| | [18:17] | fog: table, vertex (none, §8), none, table 2 |
| | [22:19] | clamp v, clamp u, flip v, flip u (bit 19 first) |
| | [26:23] | the mipmap D adjust (unused in v0.1, §8) |
| | [28:27] | culling: none, tiny, tiny and counter-clockwise, tiny and clockwise (§6.3) |
| | [29] | 1: textured |
| 1 | [31:0] | the texture's address (64-aligned) |
| 2 | [3:0], [7:4] | log2 of the texture's width and height (3 to 10) |
| | [10:8] | format (§A.5.1) |
| | [21:12] | the palette entry a paletted texture's index 0 reads |
| | [25:22] | the number of mip levels less one (v0.1 draws level 0) |
| 3 | | 0 |

### A.5 Textures and the palette

#### A.5.1 Formats

| Code | Format | Texel |
|---|---|---|
| 0 | ARGB1555 | `[15]` a (0 or 255), `[14:10]` r, `[9:5]` g, `[4:0]` b, 5 to 8 bits as SPEC §8.3 |
| 1 | RGB565 | Pinedra's RGB565 (SPEC §8.3), alpha 255 |
| 2 | ARGB4444 | `[15:12]` a, `[11:8]` r, `[7:4]` g, `[3:0]` b, each times 17 |
| 5 | PAL4 | a 4-bit index: palette[(entry + index) mod 1024] |
| 6 | PAL8 | an 8-bit index: palette[(entry + index) mod 1024] |

#### A.5.2 Layout

Pinedra's 64-byte blocks, rows of blocks, texels in a block row by row (SPEC §8.2): 8 x 4 texels of 16 bits,
8 x 8 of 8 bits and, new, 16 x 8 of 4 bits, texel n of a block in bits `[4(n mod 2) + 3 : 4(n mod 2)]` of
its byte n / 2.

#### A.5.3 The palette

1,024 ARGB words in the core: at a frame's start the front end loads them from the header's palette address.

#### A.5.4 Sampling

Pinedra's (SPEC §9.8.2) on level 0: point sampling or bilinear by the state, the texture coordinates u, v
scaled by the texture's size. Wrap per axis: clamp if its clamp bit is set, else mirror if its flip bit is
set, else repeat.

### A.6 Clipping to the guard band

A triangle with a corner outside -4096 <= x, y <= 4096 is clipped against x >= -4096, x <= 4096, y >= -4096, y <= 4096, in
that order, each by the polygon's edges from its last corner to its first and on round (Sutherland-Hodgman), in binary32.
Along an edge from a to b crossing the limit L, the new corner is a + t (b - a), t = (L - a) / (b - a) on the axis, for x,
y, 1/w, u / w, v / w and the colour channels (which are linear on the screen); then u = (u / w) / (1/w), v likewise. The
polygon is drawn as a fan from its first corner.

### A.7 Sorting the translucent list

Without `PRESORT`, a pixel's translucent fragments are blended far to near, fragments at one depth in the order sent (the
PowerVR2's auto-sort). Each pixel holds up to four fragments (colour, depth, blend factors) in order of (depth, order
sent); a fifth one is inserted and the farthest of the five blended at once. At the tile's end the held ones are blended,
farthest first. A fragment with alpha 0 whose state blends source alpha with 1 - source alpha or with one changes nothing
and is not held. With `PRESORT`, the fragments are blended as they come.

*Informative:* in gibletto's twelve frames four held fragments give every pixel within 8 levels of the exact order; with
two buffers (a tile's sorting blended beside the next tile's walk) the sorting costs no renderer clocks over drawing in
the order sent (doc/VR2_VARIANT.md, section 10).

### A.8 Fog in the list input

The list header's fog table holds one value an entry (0 to 255); F mixes entry i and i + 1 by the fraction:
`F = (table[i] x 2^19 + (table[i+1] - table[i]) x r + 2^18) >> 19` (F = table[127] for i = 127), the rest as §6.8.
