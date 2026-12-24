# Decompiling NAOMI and Dreamcast titles for the VR2 core

How a NAOMI or Dreamcast game becomes a program of its own on the MiSTer's ARM, drawing through a SPEC VR2 core
(`doc/SPEC_VR2.md`). Decided 2026-12-11, between an SH-4 emulator on the ARM and a decomp for the arcade Crazy Taxi: the decomp. It teaches the most on the way, and it is to be written down: how NAOMI and Dreamcast titles are decompiled is what this core is for.

This file is that documentation: the method, the tools, what goes wrong, and the log of the titles done. It is written
as the work goes; a section says what was done and measured, and says so where something is only planned. The manual
drawn from it, in the order a port's work is done, is `doc/PORTING.md`. Related:
`doc/VR2_VARIANT.md` (sections 11 to 16: the decomps looked at, Crazy Taxi's captures and its CPU side on the ARM),
the log of the Dreamcast Crazy Taxi's port on the VR2 core (kept with that port; cited here and in `doc/PORTING.md` as the *DC log*), `tools/decomp/` (the tools of this file).

## 1. Why decompile

The VR2 core is a PowerVR2 and nothing else: it takes the tile accelerator's command words and the texture memory, as
the chip does. The game's program has to run somewhere, and on a DE10-Nano that is the two Cortex-A9 cores of the HPS
(800 MHz, 1000 MHz with the player's clock setting).

- **As native code it fits.** The Dreamcast Crazy Taxi, built from its decomp's C for the A9, holds 60 fps on the CPU
  side (`doc/VR2_VARIANT.md` section 15, commit 38d0ca5): the game's logic, the model library's transforms and the
  command words. Of the 3,222 functions in its dispatch table 3,060 are the decomp's C, 112 host versions in the
  runtime, 47 stubs for code never reached, and three run in an SH-4 interpreter (the ones with no C; four with the
  shadows' kernel, section 5.2). Everything else is the compiler's ARM code.
- **The game becomes readable.** The taxi's shadow lay turned and too far from the car because one library function's
  C loaded a matrix the wrong way round; with the C in hand that was found and repaired in a night (section 5.1). The
  same goes for a title's sound, its input, its timing.
- **The originals stay the reference.** Every frame of the running program can be compared with the model and with
  Flycast running the original (section 6), so the core is checked on real games' frames.

An emulator would need none of this work per title, and gives none of it. The choice made is the decomp.

## 2. What a title is made of

Both machines are the same computer at heart: an SH-4, a PowerVR2 (CLX2) behind the Holly system bus, an AICA sound chip
with an ARM7. A program written for one runs on the other where it touches only that. The differences decide what a
port's runtime has to stand in for.

| | Dreamcast | NAOMI |
|---|---|---|
| system RAM | 16 MB at 0x0C000000 | 32 MB at 0x0C000000 |
| texture memory | 8 MB | 16 MB |
| sound RAM | 2 MB | 8 MB |
| the program | `1ST_READ.BIN` (named in the disc's IP.BIN), loaded by the boot ROM, linked at 0x0C010000 | regions of the ROM board the BIOS copies into RAM, named in the board's header (section 2.2); two programs, the game and its test mode |
| the data | files on the GD-ROM, read through the boot ROM's GD-ROM calls and the SDK's file system | the rest of the ROM board, read by offset through the board's registers (0x005F7000 to 0x005F707C) |
| the libraries in the program | the Katana SDK's: Shinobi (system), Kamui (PowerVR), the sound and ADX libraries; for an arcade port, the NAOMI library on top of them | the NAOMI library itself, on the hardware |
| what the system ROM leaves | system calls through vectors at 0x8C0000B0 to 0x8C0000BC and 0x8C0000E0 | no such vectors used; the board's header copied to 0x0C01F400 and data of the BIOS around it |
| input | controllers on the Maple bus | a JVS I/O board (sticks, buttons, coins) behind a Maple device |
| what is kept | memory cards (VMU) | an EEPROM (settings, book-keeping), 32 KB of battery-backed RAM |

(Sizes from Flycast's platform table, `core/emulator.cpp`; the registers and vectors from the two Crazy Taxi programs,
section 7.5.)

### 2.1 A Dreamcast disc

The pipeline of section 3 starts from the disc as a `.gdi`. IP.BIN names the boot file; that file is the whole program,
one image at a fixed address (the pipeline stops at a disc whose boot file only loads modules, and at a Windows CE
title). The disc's other files are the data. Which release it is matters: another region's disc is another build with
other addresses (Crazy Taxi's European boot file is 1,477,040 bytes, the USA one 1,468,208), and a decomp is of one
build.

### 2.2 A NAOMI ROM board

A NAOMI game is a board of ROMs: a program ROM (EPR, "ic22") and mask ROMs (MPR), each at its place in the board's
address space. A ROM set (`crzytaxi.zip`) is those chips as files; where each lies is in MAME's and Flycast's tables
(`core/hw/naomi/naomi_roms.cpp`). `tools/decomp/naomi_rom.py SET.zip OUTDIR` lays the set out as one image, reads the
header and writes the two programs as they lie in RAM.

The board's first 0x500 bytes are the header the BIOS reads (field names after Flycast's `naomi_cart.h`):

| offset | size | field |
|---|---|---|
| 0x000 | 16 | hardware name, "NAOMI" |
| 0x010 | 32 | maker |
| 0x030 | 8 x 32 | the game's name, one for each region (Japan, USA, Export, Korea, Australia, three more) |
| 0x130 | 4 | date: year (16 bits), month, day |
| 0x134 | 4 | game ID (also kept in the EEPROM) |
| 0x138 | 2, 2 | ROM mode, ROM wait flag (then 8 words of G1 bus timings) |
| 0x15C | 22 x 6 | checksums of the ROMs |
| 0x1E0 | 8 x 16 | coin settings for each region |
| 0x260 | 8 x 32 | texts ("CREDIT TO START", ...) |
| 0x360 | 8 x 12 | the game's load regions: offset in the ROM, address in RAM, length; an offset of 0xFFFFFFFF ends the list |
| 0x3C0 | 8 x 12 | the test mode's load regions, the same way |
| 0x420 | 4, 4 | the game's entry point, the test mode's |
| 0x428 | 6 | regions it runs in (a bit each), players, monitor rate (0: 31 kHz, 1: 15 kHz), monitor direction (1: horizontal, 2: vertical), serial check, service mode |
| 0x42E | 210 | reserved; 0xFF in the last byte says the header is plain (else it is encrypted from 0x010) |

The BIOS copies the regions and jumps to the entry: the game's, or the test mode's when the test switch asks for it.
The loaded image is the counterpart of `1ST_READ.BIN`. It is linked low: Crazy Taxi's at 0x0C020000, and the header
itself is the first 0x500 bytes of what is loaded (the entry is 0x0C021000).

The rest of the board is data with no file system: no file names in the program, the data found by ROM offsets the
program holds. In Crazy Taxi's set the pieces are recognisable by their first bytes (model data in floats, textures as
16-bit pixels, a block of ARM code for the sound chip, sample data headed "SPSD"); 62 % of the first 8 MB (the program
ROM's space) and all of 0x4000000 to 0x4FFFFFF are empty.

## 3. The pipeline we build on

The Dreamcast Crazy Taxi's decomp, and those of Virtua Tennis, Power Stone and others (`doc/VR2_VARIANT.md` 11), were
made with one pipeline, dc-decomp-kickoff (github.com/consolesplayingconsoles; a skill for a coding agent, with its tools copied into every
decomp it starts). We use it as it is and add what NAOMI needs. The states used: dc-decomp-kickoff at c26723f (2026-12-08), the Dreamcast decomp at 86f4006.

| # | step | what it does | what it needs |
|---|---|---|---|
| 1 | project setup | reads the disc, finds the boot file, its link address and the SDK release it was built with | the disc as a `.gdi`; a Katana SDK |
| 2 | baseline | Ghidra finds the functions (`DcPre.java`, `DcReport.java`; `seed_funcs.py` and `SeedFuncs.java` for what it missed); the program is split into one assembly file a function and rebuilt byte for byte with the SDK's assembler and linker; functions named from the SDK's libraries by signature (`sdk_sigs.sh`, `sdk_masked.py`) | Docker (the Ghidra image is amd64); the SDK |
| 3 | asset mapping | the text map, the model map, the texture list, the audio map | the disc |
| 4 | boosts | what the user hands over: a later port that kept its symbols, a prototype, a sibling decomp (`port_equiv.py`, `sibling_names.py`) | optional |
| 5 | generated decomp | C written by a generator for the functions that need no thinking, each kept only when it passes the check | the SDK's compiler |
| 6 | agentic decomp | the rest, function by function: C and test cases until each passes | the SDK's compiler |
| 7 | size reduction | the C shrunk until what it compiles to fits where the original was | |
| 8 | build from C | the executable built from the C; a disc image with it | the disc |
| 9 | runtime repairs | the built game run in Flycast (with its GDB stub), repaired until stable | Flycast |
| 10 | native port | the same C built for a host, the console's RAM mapped at its addresses, a runtime in place of the hardware (`port/`) | Docker |

**What "done" means there.** A function is done when its C is *Equivalent*: `tools/sim/equiv.py` compiles the C with
the SDK's own compiler (Hitachi `shc`), runs the original's bytes and the compiled C in an SH-4 simulator
(`tools/sim/sh4sim.py`) on the function's test cases, and the two agree on the calls they make (target and arguments),
on every memory write (the final value at each address), on device accesses and on the result. *Matching* C, which
compiles to the original's very bytes, is the stricter tier and is done too. A function is only as proven as its
cases: the check prints how many of the original's instructions they ran, and the decomp's badge states the total (the
Dreamcast Crazy Taxi: all 3,188 functions that can be C done, the cases running 81.5 % of their instructions; 8
functions have no C form, and 76 of the SDK's 2,132 stay object code).

**The SDK.** The check and the byte-for-byte rebuild run the Katana SDK's tools (`shc`, `asmsh`, `lnk`, `elf2bin`:
Windows programs, run by `wibo` in the pipeline's `dc-tools` image, amd64). The pipeline never fetches an SDK: it is
the user's to bring. Ours is Release 10.1 of May 2000 (`shc` 5.1 Release 11; the release the pipeline's own samples build with), 989 MB in 4,188 files. It lies outside every repository; a decomp finds it by `SDK_PATH` in its `.env`. Two builds say it is the right one: the Dreamcast
decomp's `build.sh` (3,434 assembly files, two C units compiled by `shc`) gives the disc's `1ST_READ.BIN` byte for
byte, and the arcade tree's gives the ROM's program (7.4). Without an SDK, steps 1 to 4 work as far as they do not
rebuild, a finished decomp's port builds (step 10 needs only clang), and nothing new can be proven the pipeline's way;
section 6 has the checks that need none.

## 4. From proven C to a program on the MiSTer

The pipeline's port (`port/` of a decomp) is built for x86-64 Linux with OpenGL. Its design carries over to the ARM:

- **The console's RAM lies at its addresses** (0x0C000000 and its mirrors), the program's image loaded into it; the C
  is compiled "with the SH-4's sizes", so a pointer the game stores in a word is that word. The MiSTer's 32-bit ARM
  suits this better than x86-64. The kernel keeps the top gigabyte, so the store queues (0xE0000000) and the SH-4's
  own registers (0xFF000000) move to windows lower down, by a pass over the compiler's IR (`doc/VR2_VARIANT.md` 15).
- **A runtime stands in for the hardware and the system ROM** (`port/runtime/`): the registers the C touches (system
  bus, interrupts, timers, DMA), the boot ROM's calls, the disc's files from a folder, the memory card as files, the
  sound chip with its ARM7 emulated, ADX music. A library function that only makes sense on the console has a host
  version there, taking the place of the library's own by name.
- **An SH-4 interpreter for what has no C** (`port/runtime/sh4.c`, 500 lines): functions written in assembly whose
  instructions C cannot say. It runs single functions on the mapped RAM; it has no privileged instructions and is not
  an emulator of the machine.
- **The PowerVR is the core.** The port's own tile accelerator and OpenGL renderer are replaced: the command words the
  game's library writes through the store queues, and the texture memory, go to the VR2 core as they are, with the
  registers a frame is drawn with (that port's `pnd_vr2.c`, which the port kit's has grown from).
- **Pinedra's side**: input from the core's input ring, sound to the framework's audio device, thread placement on the
  two cores, the frame's hand-over (the *DC log*; all local additions to the decomp's tree).

What a port costs on the A9 is not the game's C. The first ARM build ran the demo drive at 12 to 23 fps, the game's own
C 3.7 ms of a 23 ms frame; the rest was the runtime's design for exact results on x86: calls made through memory
faults, FIPR, FTRV and FSCA computed in integers, the interrupt and timer model, the matrix functions moving XMTRX
through memory (`doc/VR2_VARIANT.md` 15, the *DC log*). Expect the same of the next title: measure
with the profiler first (`PND_PROF`), then replace what the profile names.

## 5. What the proof does not cover

Equivalent C is proven on the SH-4, compiled by the SDK's compiler, a function at a time, on its cases. A port runs it
compiled by another compiler for another processor, all of it together, on states no case had. These are the gaps met
so far; each is a thing to look for in the next title.

### 5.1 Pair moves (the taxi's shadow)

The SH-4 moves floats a pair at a time when FPSCR.SZ is set (`fschg`, then `fmov @Rm,DRn`): 8 bytes in memory into a
register pair, the two singles in memory order. The library moves matrices that way. Some of the decomp's generated C
has each pair the other way round. The port's author met it in `nlPushMatrix`, `nlPopMatrix` and `nlGetMatrix8` (a
model on its side in the player-select screen) and wrote those again in the runtime (`port/runtime/nlib.c`). A fourth,
`nlMakeFastModelProjectMatrix`, stayed: its one user is the modifier volumes' kernel (the taxi's shadow), which the
port's own renderer never drew, so nobody saw it; on the VR2 core the shadow lay turned and too far from the car.
Found by running one call of the kernel in the decomp's simulator from the port's memory (section 6.1). **Look
for:** any function that loads or stores XMTRX or pairs of floats whose result the port's renderer did not show; the
check of section 6.3 finds them without looking.

### 5.2 A stand-in nobody sees

The port's runtime had an empty function in place of `nlObjPutMVAsm` (a model drawn as a modifier volume): its own
renderer had no modifier volumes. With a core that draws them, the course objects' shadows were simply missing. A
stand-in written for one renderer is wrong for another. **Look for:** every function the runtime replaces
(`port/runtime/*.c`, the `__asm__("name")` definitions) when the thing behind it changes; list them once per title.

### 5.3 Labels that are not functions

Assembly-only code has inner labels, and where the decomp gives such a label C, the interpreter calls the host's
function there. Two labels inside `nlObjPutMVAsm` are entered with the assembly's values in whatever registers it has
them in, a store queue's address among them: host code cannot be called like that (a memory fault at 0xE0EA43F8). The
interpreter goes on interpreting at those two. **Look for:** C for a label that no C function calls.

### 5.4 The store queues as a place to keep things

The port models a store queue as memory at the address written to, read back at the address flushed. Hand-written
SH-4 code uses the queues as registers: it stores a word at the address of a block already flushed and flushes to the
next block's address (only bit 5 of an address picks the queue, bits 4 to 2 the word). In the volume kernel 49 of 122
words of a first volume were the triangle before's. The interpreter's stores now go to the queue's own words
(the Dreamcast port's `ct_shadow.py`). **Look for:** any assembly that writes a queue at one address and flushes at
another.

### 5.5 Sizes the tools assume

The pipeline's tools and our model were written for a Dreamcast: the simulator takes system RAM as 16 MB
(`sh4sim.py`: `RAM_HI = 0x0D000000`; beyond it an access counts as a device's), the model and the core take texture
memory as 8 MB. A NAOMI title has 32 and 16 (section 2). The arcade Crazy Taxi's frames came out with wrong textures
until the model's masks were 16 MB (`doc/VR2_VARIANT.md` 16).

### 5.6 Three kinds of float

The SH-4 computes FIPR, FTRV, FSCA and FSRRA with approximating hardware, and the game runs with rounding toward zero.
The port has a library for them (`port/third_party/sa_numeric`), and three results are in play:

- **the console's bits**: the library built with `SA_NUMERIC_CONSOLE`. Against the decomp's simulator's model of the
  hardware (`tools/sim/sh4fpu.py`) on random values: FIPR 300 of 300 equal, FTRV 200 of 200, FSCA 300 of 300, FSRRA
  300 of 300 (FIPR FVm,FVn is `sa_fipr(FVn, FVm)`; the other order differs in 1 of 300);
- **the library's default build, which is what the port links**: FIPR 285 of 300, FTRV 111 of 200, FSRRA 136 of 300,
  and FSCA rounded to nearest (equal to the model's round-to-nearest, 149 of 300 to its round-toward-zero). So the
  port as published, and ours with `PND_FAST_MATH=0`, is a last bit off the console in these four. That is what the
  "1 ULP" rest was when the taxi's shadow was compared with the simulator (1,864 of 2,130 words equal);
- **the host's own single precision** (`PND_FAST_MATH`, our default on the A9, where the exact ones cost 3.7 ms a
  frame).

The port's interpreter had a fourth: double precision for all four and for FMAC. A comparison with the original
(section 6) needs the first kind on both sides; `tools/decomp/port_check` builds the library that way and gives the
interpreter the same functions.

### 5.7 Carried C that still points into the other game

The pipeline carries proven C between games that share library code (`port_equiv.py`): it translates the addresses a
function loads from its literal pool. An address the code makes relative to itself (`mova`: constants behind the
function's own code) is not in the pool, and stays the other program's. `nlObjPutCheapEnvMap` came to Crazy Taxi from
the Virtua Tennis decomp reading its scale and its mesh flag at 0x8C0F24CC, where Crazy Taxi has a 70.0 and another
word; its own constants (1/256 and 0x100) are at 0x8C089F2C. The proof passed, and with the SDK here it can be asked
again: `tools/sim/equiv.py --fresh sdk/naomi/vt_gen_ar.c nlObjPutCheapEnvMap` says EQUIVALENT, 36 cases, *27 of 146
instructions*: the cases leave by the early exit and never reach the constants. In the port every environment-mapped
vertex got other coordinates (1,090 words a call; the caller is the SEGA logo's drawing). **Look for:** in carried C
(`vt_*` files there, the arcade tree's carried files here), a number that is an address inside the *source* program's
copy of the function (`tools/decomp/carry_audit.py`, 5.10), and read the coverage the proof prints: a function whose
cases ran a fifth of it is a fifth proven.

### 5.8 Bit-fields

The SDK's compiler lays bit-fields out from the most significant bit of their word; gcc and clang, on a little-endian
target, from the least. Hand-written C that declares a flags word as bit-fields in the SDK's order is right in the
proof (compiled by the SDK's compiler) and mirrored in the port. Crazy Taxi's passengers (`src/psg.c`,
`src/psgenter56.c`: the word at 0x148, a byte of the driver's record) set bit 22 where the game sets bit 10, and the
rest of the game's C reads the word by masks. **Look for:** any `: n;` in the C; declare the fields last first for a
compiler that defines `__GNUC__`.

### 5.9 What the SDK's compiler made of plain C

`nlLength`'s source says sqrt(x x + y y + z z), and that is its C. The SDK's compiler made FIPR of the sum, and the
console's FIPR is an approximation: the port's three products and two sums are a last bit off in two calls of three.
The same in `nlUnitVector` and `nlUnitVectorsd` (1 / sqrt became FSRRA), and in `CheckColliWallEdge`, where a b + c d
became FMAC: FMAC rounds once, the port's product and sum twice, and where the two terms nearly cancel the result is
256 units of the last place away. Matching C, the strictest tier, is not the console's bits on another compiler. For
play it does not matter; a comparison has to know these functions.

### 5.10 Carried C: what its proof is worth

A carried function is proven on the cases that came along with it, and those were written for the other program. The
proof compares what a call writes, calls and returns; a *read* from an address nobody set gives 0 on both sides, the
original reading its own address and the C the other program's. When the arcade tree had taken its C from the
Dreamcast decomp (7.9), `tools/decomp/carry_audit.py` found in C the pipeline's proof had passed:

- **Addresses the code makes relative to itself** (5.7), three: `carGripCurve`, `Put_TotalDrum_Digits`, and
  `nlObjPutCheapEnvMap` once more, with the Dreamcast's repaired address this time, one program on. The place is not
  "as far from the function's entry": behind `carGripCurve` lies a table of floats that is one entry longer in the
  Dreamcast build, so its last entry is 4 bytes nearer in the arcade's. The `mova` that makes the address has its twin
  at the same count in the other copy, and that gives the place.
- **Addresses the code adds up**, 92 in 25 functions. Generated C writes "pool word + distance" as one number (a
  table's base and a field's offset), sometimes in a `#define` at the top of the file. The carrier translates numbers
  that are pool words. A flaw of the carrier adds to them: a second run wrote the functions of the first again with
  its own, smaller address map (7.9; after a first run that left none, a second brought four back).
- **Constants.** Two copies whose code is the same with the pool left out can load other constants from it:
  `Result_Class_Put` asks for another sound (0x1805A9; the Dreamcast 0x405A9), `syCachePREF` masks with 0x1FFFFFE0
  (0x9FFFFFE0), `setObjHitBreakSide` reaches three fields 0x90 lower in a record that grew. The C said the
  Dreamcast's numbers and passed.
- **Functions that are not the same code**, more than 50 of 402. The carrier also takes a copy that is 0.9 alike
  ("another compiler schedule"). Between two programs from one compiler, code that differs is source that differs
  (`nlLoadMatrix8`: 48 bytes against 40, and a constant only one of them loads), and the newer version's C passed the
  newer version's cases on the older code.
- **And in the Dreamcast decomp itself**: `syTmrInt1SetEx` and `syTmrGenSetInt`, carried there from Virtua Tennis,
  name 0x8C461B7C to 0x8C461B88 and 0x8C1E90CC, 0x8C1E90F0: beyond Crazy Taxi's program, Virtua Tennis's addresses
  still. (The port has the runtime's timers in their place; the published C is wrong all the same.)

**What we do:** carry only the same code; compare the constants the two copies load; write the addresses the pools do
not give as the receiving program's, in the C and in its cases, *before* the proof runs; leave out a function with an
address that cannot be placed (`port_equiv_fix.py` makes the pipeline's carrier do all four, with `carry_audit.py`).
Read the coverage the proof prints. And take the proof for what it is: the check that settles a function is the
original beside the C in the running program (6.3), on the states the game reaches.

### 5.11 Where a pc-relative load reads

`mov.l @(disp,PC),Rn` reads at ((the instruction's address + 4) & ~3) + 4 disp: the *address* is rounded down to a
multiple of 4. The pipeline's `sdk_masked.py` (`mask` and `pool_longs`, which are behind the naming from the SDK's
libraries, `port_equiv.py`, `sibling_names.py` and `fcmp.py`) rounds the distance from the function's start, which is
the same thing only for a function that starts at a multiple of 4. The SDK's compiler aligns sections, not functions:
1,025 of the Dreamcast Crazy Taxi's 3,416 functions start at 2 mod 4 (470 of the arcade's 2,122), and for them the
tools read 5,696 of 23,486 pool words two bytes off (3,675 of 17,243): half of the word and half of its neighbour.
Such a function, compared with its copy in another program, has half of every address left in the comparison; and its
pool tells the carrier nothing, or something wrong. `tools/decomp/sibling_match.py` has its own reader and was right;
`port_equiv_fix.py` repairs the pipeline's two functions in a tree (the mask takes the start's parity; its default is
the old behaviour, for the callers that compare two copies masked alike).

### 5.12 A shift the check cannot see

The arcade game's `courseStatusGet` (0x0C036168): the generator's C shifts left by a negative count where the original's
`shad` shifts right (SH-4 `shad` takes the count's sign as the direction). The SDK's compiler turns the C's shift into the
very same `shad`, so the pipeline's check, which runs the compiled C on the SH-4, finds it Equivalent on every case;
compiled for x86 or ARM, where a shift by a negative count is undefined and gives other bits, the function returns
0x2000 where the original returns 2. Found because a caller reads that value. A class of fault no SH-4-side proof can
catch: the native port's run-time check (6.3) does.

### 5.13 The model kernel's boundary

The arcade library's model kernel (about 4,000 instructions of hand-written assembly at 0x0C071000 to 0x0C07B600, 85 % of
the instructions the city runs from the original) uses registers in its own conventions between its routines: the
list pointers, the store queue's address, a bit queue, its stack frame. Replaced one routine at a time, each native
routine has to leave every register, the store queue's state and the instruction budget exactly as the original
does, and that bookkeeping costs most of what native code wins (the strip loop, 37 % of those instructions, made
native: 0.6 ms of a 22 ms frame on the Cortex-A9). One level up there is a clean boundary: the game's compiled C enters
the whole kernel only through one function a drawn object (`FUN_0c065b60`, via `nlObjPut`'s tail jump), and from C only
memory, the tile accelerator's input, the return value and the callee-saved registers can be seen. The Dreamcast port
replaced its library at that same level (`nlib.c`). Lesson: find where compiled code calls in before writing native
code for assembly.

## 6. Checking against the original

### 6.1 One call, in the simulator, from the running port's memory

The method that found the shadow:

1. Wrap the function in the port (the build adds `--wrap` for any `__wrap_<name>` in a runtime file). At a chosen
   call the wrapper writes the console's RAM (16 MB at host 0x8C000000), the arguments and XMTRX to files, lets the
   call run and records what it did: its result, and for a drawing function the store-queue blocks it sent.
2. Run the same call in the decomp's simulator on the original's bytes: `tools/sim/sh4sim.py run case.json --deep`,
   the case naming the dump, the entry, the end, the registers (`xf0` to `xf15` for XMTRX) and `"trace": true` when
   the path matters.
3. Compare. For code that keeps data in the store queues, replay both sides' queue writes through two 8-word buffers
   and compare the flushed blocks, not memory by address.

It needs no SDK: the original's bytes are the reference, the port's own build is what is tested. It tests exactly what
ships (the host compiler's code), on a state the game really reached. It is slow to set up for each function, so it
is for the functions a symptom points at.

### 6.2 Whole frames

`PND_TADUMP` (a local patch, in the port and in Flycast) saves a frame's command words, the PowerVR2's registers and
the texture memory. The model draws the dump; Flycast's picture of the same frame is the reference; the RTL
simulation and the core's own output are compared with the model pixel by pixel (`doc/VR2_VARIANT.md` 12, 14 and 16,
`doc/VR2_RTL.md`). The arcade board runs in Flycast from the ROM set and the BIOS set (`naomi.zip`), so an arcade
title has its reference frames before any of it is decompiled.

### 6.3 The original beside the C, in the running port

Built on 2026-12-11 (`tools/decomp/port_check/`: `port_check.py` puts it into a decomp's port, `pnd_check.c` is the
check). It needs no SDK and no test cases: the reference is the original's bytes in the console's RAM, what is tested
is the port's own build, and the states are the ones the game reaches.

**How.** With `PORT_CHECK=N` the game's main function runs in the port's SH-4 interpreter instead of as C. Every call
the interpreter makes to a function that has C then goes one of three ways:

- **a check**, the first N calls of each function: the process forks. The child takes a copy of the console's RAM of
  its own, calls the function's C exactly as the port would, and leaves the result, XMTRX and its RAM in a buffer it
  shares with the parent. The parent interprets the function's original bytes and compares: the value returned (by
  the type the C declares), XMTRX, and all 16 MB of RAM except the stack below the function's entry. The game goes on
  from the parent's state, the original's;
- **interpreted**, after that, for as long as any function it can reach still has checks left (only an interpreted
  function's calls are seen; what a function can reach is read from its code: the function addresses in its literal
  pool, its `bsr` and `bra`, and a call through a pointer the first time one is seen);
- **the C**, after that: the port as it is, at its speed.

The fork is what makes running a function twice harmless: what the C does to anything but RAM (the store queues, the
registers, the runtime's state) happens in the child and is gone with it. The child closes every file it inherited,
takes no interrupts and checks nothing itself. In the parent interrupts wait for the first two million instructions of
a check, so a short function is compared whenever it is called; a call an interrupt did come into is not compared (the
handler changes RAM), and one that runs twenty million instructions is given up (the main loop).

**What is not checked.** A function the runtime replaces (112 of the Dreamcast Crazy Taxi's 3,222: hardware-facing
library code) runs as the runtime's; a function whose arguments the interpreter cannot hand to C (a struct by value,
more than eight words, a variable list: 23) is always interpreted; a function nothing interpreted ever calls is not
seen. A function only an interrupt handler or a callback of the runtime's calls is among those.

**Three kinds of difference**, kept apart in the log and the summary:

1. RAM or XMTRX differs and nothing but the game's own code was in the call: the C is wrong on that state, or the
   check is (see the traps below);
2. the same with the runtime or a device in the call: expected wherever the runtime stands in for hardware (Kamui's
   set-up registers a different interrupt handler in the port, by design);
3. only the value returned differs: nearly always a function that returns nothing, typed `int` by the generator; the
   SDK's compiler left the same leftover in r0 by chance of its code, another compiler does not.

**Traps met while building it** (each cost a wrong first answer):

- **The interpreter's own floats.** It computed FSCA, FIPR, FTRV, FSRRA and FMAC in double precision, so every sine
  was a last bit off the C's. And the C's were not the console's either: section 5.6. Both now use the library's
  console build.
- **Arguments on the stack.** `kmiWriteFBRegister` takes 29 words by value; called from the interpreter its C got
  four of them, and eleven words of Kamui's state "differed". Such functions are found from their definitions and left
  to the interpreter.
- **The registers that act, listed twice.** `nlsndInit`, interpreted, ran for more than twenty million instructions,
  returned an error, and the game stopped in its own error loop (`InitSys`); as C it passes. It waits for the sound
  driver's ready word in sound RAM, four million reads at most. The port paces those reads in its hardware model so
  that the wait lasts as on the console, for the C: the build's list of addresses that go through the model has that
  word, the interpreter's own list did not; it has it now. Any place where the runtime knows something about an
  address is in two places like this.
- **The port's own memory.** The runtime hands the game pointers into its own data (the pad's state from
  `pdGetPeripheral`), and the interpreter read every address outside the console's windows as zeros: with the game's
  code interpreted the game never saw a button and sat at the memory card prompt (the port's scripted keys,
  `--keys 400:A,700:A`, pass it in a headless run). The interpreter now reads and writes the port's memory where a
  pointer leads there, and calls a C function whose own address it finds in a function pointer.
- **Two addresses of one function.** The original stores a function's console address, C code the C function's own
  address in the port. The two are the same pointer in a comparison of RAM.

**The referee.** The check compares the port's C with the port's interpreter, and the interpreter is the younger and
less used of the two (it ran three functions before this). So a difference of the first kind is taken to the decomp's
own simulator, the one the C was proven in: `PORT_CHECK_SAVE=<function>` saves RAM before the call, after the
original and after the C, with the registers, and `check_repro.py` runs the call in `tools/sim/sh4sim.py` from them
and says which side has the simulator's RAM. In every case so far it was the interpreter's, all 16 MB, and the C's
was not.

**First results: the Dreamcast Crazy Taxi's port** (2026-12-11; the x86 build as the decomp publishes it):

- **The attract mode**, thirty minutes with `PORT_CHECK=3`: 2,254 calls compared, of 848 functions (3,036 can be
  checked; 645 more calls not compared for an interrupt). 9 functions differ in RAM or XMTRX with nothing but the
  game's code in the call, 33 more only with the runtime or a device in it, 52 more only in the value returned; 48
  were called and never compared, 2,164 never called. The attract loop calls about 900 functions and brings nothing
  new after its first three minutes. **In a game** (scripted keys through the menus, the taxi standing, twenty
  minutes, on the tree with the two repairs below): 2,165 calls of 888 functions, two new names among the first kind.
- **The differences of the first kind:**

| function | what differs | the referee | why |
|---|---|---|---|
| `nlMakeFastModelProjectMatrix` | XMTRX, all 16 elements | the C | pairs the other way round (5.1); known, the check found it again |
| `nlObjPutCheapEnvMap` | 1,090 words a call: every mapped vertex's coordinates | the C | constants read at another game's address (5.7) |
| `psgEnterState0` (and with it its callers `psgCallEnter`, `psgSetState`) | one bit of a passenger's flags | the C | bit-fields (5.8) |
| `CheckColliWallEdge` | one float, 256 units of the last place | the C | FMAC (5.9) |
| `nlUnitVector`, `nlUnitVectorsd`, `nlLength` | floats, a last bit | the C | FIPR, FSRRA (5.9) |
| `nlLookAt`, `HomingPosX`, `calcCurvePoint` | floats, a last bit or two (one call of three for the last) | not asked yet | most likely the same |

- **The two with a cause in the C's text are repaired in our port** (the Dreamcast port's `ct_fixes.py`), and the check
  names them no more: five minutes of the attract mode with the fixes, 2,256 calls of 854 functions compared, four
  functions left of the first kind (the matrix, which this pristine tree still has, and three of the float ones). The
  ARM build with them, the Dreamcast port's build 37, runs the drive on the MiSTer as before (59.4 to 59.8 fps, two live frames the
  model's, every pixel).
- **The second kind** (the runtime or a device in the call) holds followers of the first (the volume kernel writes
  4,000 to 5,000 other words a call after the wrong matrix), Kamui's and the library's set-up (interrupt vectors the
  runtime handles its own way), and more last bits (`nlRotateV`, `fcvSolveIK`). Not gone through one by one; some
  are neither (three words of the memory card window's state, 0x0C2A1A84 on, differ by far more than a last bit
  in `windowSaveData` and its callers) and wait for a look. The referee cannot judge these: it would run the
  original of the hardware's code.
- **The third kind**, only the value returned: about 130 calls. Read as leftovers in r0; none looked at as a real
  result that a caller uses.
- **Not reached**: more than 2,100 of the 3,060 functions with C are never called in these scenes (the other modes
  and menus, the endings, library code the runtime's replacements leave without a caller).

So of some 890 functions compared on real states, two were wrong in what they do, one more was known, and under ten
differ in the floats' last bits for a reason that is the compiler's. The two were both outside what the pipeline's
proof can see: one proven on cases that never reached its constants, one right on the SDK's compiler and mirrored on
ours.

## 7. An arcade title beside its Dreamcast decomp: Crazy Taxi

The first NAOMI title. Its Dreamcast release is decompiled completely; the arcade original (the ROM set `crzytaxi`) is
what is wanted on the core (decided 2026-12-11).

### 7.1 The ROM set

`naomi_rom.py` on `crzytaxi.zip`: one program ROM (`epr-21684.ic22`, 4 MB) and thirteen mask ROMs of 8 MB
(`mpr-21671` to `mpr-21683`), 128 MB of address space. The header is plain; date 1999-02-19; game ID "BAC0"; all
regions; 31 kHz, horizontal.

| | ROM offset | RAM address | bytes | entry |
|---|---|---|---|---|
| the game | 0x000000 | 0x0C020000 | 3,014,656 | 0x0C021000 |
| the test mode | 0x300000 | 0x0C020000 | 1,048,576 | 0x0C020000 |

The Dreamcast release is dated 2000-01-20, eleven months later, and is 1,477,040 bytes at 0x0C010000.

### 7.2 How much of the Dreamcast decomp is in it

`tools/decomp/sibling_match.py` looks for every function of the Dreamcast decomp in the arcade program by its masked
code (the pipeline's mask: load, branch and `mova` displacements and the literal pool's words left out), needing no
analysis of the arcade program. Functions of 16 bytes or more:

| the Dreamcast decomp's | functions | bytes | found whole | near (0.90 or more, or a changed constant) | part (0.50 to 0.90) | nothing like it |
|---|---|---|---|---|---|---|
| game code | 1,091 | 319,074 | 324 (11 % of the bytes) | 59 (7 %) | 104 (11 %) | 604 (71 %) |
| NAOMI library and C runtime | 598 | 78,530 | 294 (25 %) | 36 (15 %) | 74 (14 %) | 194 (46 %) |
| Katana SDK libraries, boot block | 1,185 | 163,528 | 64 (2 %) | 22 (4 %) | 111 (15 %) | 988 (80 %) |

- **It is the same source, earlier, through the same compiler.** Functions found whole are the compiler's same output
  with other addresses in the pool. Where a function differs, the difference is in the source: the Dreamcast's
  `CalcShadow2Matrix` is the arcade's with two more library calls at the end, and the compiler's choice of registers
  changed with them, so most of its instruction words differ although the function is plainly the same. A count of
  equal words underestimates how much is shared.
- **The small functions carried over, the big ones changed.** A third of the game's functions are found whole, but
  they are 11 % of its bytes. The Dreamcast release added a city, a mode and its own system layer; nearly every big
  function was touched in those eleven months.
- **The libraries are the board's own.** The NAOMI library is there in an earlier version (a quarter of the Dreamcast's
  library bytes unchanged). What is found of the Katana SDK's block is Kamui (46 `km*` names carried) and a few system
  functions (the timers, `syTmr*`): the arcade program has its own build of the PowerVR library and of a system
  library, not the Dreamcast's. The disc, memory card and controller libraries have no counterpart.

The table is in `sibling.tsv`: each Dreamcast function with its verdict and the arcade address.

### 7.3 The address map

A function found whole loads the same things in both programs, load for load: where the Dreamcast's code loads the
address of a function or a variable, the arcade's loads its own address of it. `sibling_match.py` writes those pairs as
votes (`map.tsv`): 916 Dreamcast addresses placed in the arcade program, 915 of them with every vote for one place.
That places functions the match itself did not find (changed ones, named by their unchanged callers) and the game's
variables and tables. Only functions of 32 bytes or more vote: with smaller ones voting, a library function of the
memory card turned up as the caller of the matrix code (two small functions whose masked code is the same).

`carry_names.py` turns the two files into names for the arcade program, and leaves out what the evidence does not
settle: a place two differently named functions claim (the Dreamcast program has the same code twice: `nlSin` and
`nlFastSin`), a name whose neighbours do not agree with it, names of libraries the board cannot have. The order is the
strongest test: two builds of one source tree link their files in much the same order, and of 607 names carried only
5 did not stand among their Dreamcast neighbours; those 5 were the doubtful ones (a disc function's name on a stub, a
second sine, two memory copies, a G2 bus function).

### 7.4 The baseline

Done, and since the SDK is here rebuilt: the tree's `build.sh` assembles the 2,123 pieces with the SDK's `asmsh`,
links them with `lnk`, and the result is the ROM's program byte for byte (MATCH; again after every renaming). The tree
is a decomp tree of its own, outside this repository, laid out
as the pipeline lays a decomp
out (its template and its `tools/` copied in), a local git repository, outside this one. The game's image is stored
there as `1ST_READ.BIN`, the name the pipeline's tools read; `BASE` is `0C020000`.

| step | tool | result |
|---|---|---|
| the analysis | Ghidra in the pipeline's image, on the build server, import at 0x0C020000 (`DcPre.java`, `DcReport.java`) | 1,601 functions, 289,563 bytes |
| missed starts | `seed_funcs.py` (261 seeds, and the header's entry), `SeedFuncs.java`, the analysis again | 1,871 functions, 333,727 bytes |
| the split | `split_asm.py` (three "functions" inside the header's text taken out first) | 1,868 pieces |
| what listed code reaches | `boundaries.py --discover --apply`, three rounds | 2,090 functions |
| sizes over pools in mid-function | `checksizes.py --extend --write` | 548 entries longer, 419,944 bytes |
| the Dreamcast decomp's names | `sibling_match.py`, `carry_names.py`, then the pipeline's `rename.py` and `boundaries.py` | 597 names (565 on listed functions, 32 on functions added by them), 59 variables |
| the library block | by the names and by the 16-byte alignment library code has | 0x0C05E7D0 to 0x0C09D80A |

The state (`tools/progress.py` runs on the tree): 2,122 functions, 421,604 bytes of the 513 KB between the header and
the end of the code; 1,818 that can be C (353,138 bytes), 48 with no C form (the model kernel's assembly); 934 in the
library block; 597 named (215 of them `nl*`, 46 `km*`), 1,525 still `FUN_...`. Found whole from the Dreamcast decomp, at an arcade entry: 551
functions, 50,932 bytes (448 of them of 32 bytes or more: 48,570 bytes); near: 102 more, 35,890 bytes. The pipeline's
own carrier, `port_equiv.py --dry`, plans 391 functions (it wants the pools to agree word for word and refuses a
function with several look-alikes).

Three things a NAOMI title needed that a disc does not:

- **The report's strings.** `DcReport.java` writes strings as `S` lines, and a string with a line break in it whose
  second line starts with "F " reads as a function line; the pipeline's tools stop there. Filter the report to lines
  of the form `F <8 hex digits> <size> <name>` first.
- **The header is in the image.** The first 0x500 bytes are text and tables, and the analysis finds "functions" in
  them. The entry is the header's, 0x1000 into the image, not the image's start.
- **The Ghidra image is amd64.** On an ARM workstation it does not run; the analysis was done on the build server.

What is left is most of the program: about 1,470 functions and 335 KB without proven C, for most of which the
Dreamcast decomp has a later version of the same function to start from.

### 7.5 The hardware it names

Words in the two programs that are addresses of hardware registers, by group (a count of distinct addresses):

| registers | Dreamcast | arcade | in both |
|---|---|---|---|
| system bus (0x005F68xx) | 35 | 34 | 34 |
| Maple (0x005F6Cxx) | 8 | 7 | 7 |
| G1: GD-ROM on a Dreamcast, the ROM board on a NAOMI (0x005F70xx) | 4 | 15 | 0 |
| G1 DMA (0x005F74xx) | 7 | 10 | 6 |
| G2 (0x005F78xx) | 41 | 36 | 36 |
| PowerVR DMA (0x005F7Cxx) | 8 | 8 | 8 |
| PowerVR (0x005F8xxx) | 35 | 24 | 22 |
| AICA (0x0070xxxx, 0x0071xxxx) | 17 | 9 | 7 |
| the SH-4's own (0xFFxxxxxx) | 58 | 37 | 32 |

The arcade program drives the same chips the same way; the port's runtime for those registers applies. What is new is
the ROM board (0x005F7000 to 0x005F7074, where the Dreamcast program names four GD-ROM registers) and what goes over
the Maple bus (the JVS board and the EEPROM instead of controllers and memory cards). The arcade program names none of
the boot ROM's vectors (the Dreamcast program: 0x8C0000B0, B8, BC and E0, 21 times); it names 0x0C01F000 to 0x0C01F5E0,
where the BIOS leaves the header and data of its own.

### 7.6 What the BIOS hands over

`tools/decomp/flycast_entry.py` patches Flycast to save the machine the first time the SH-4 is about to run code at an
address (`PND_ENTRY=0c021000`, the game's entry): system RAM, sound RAM, the registers.

- The image at 0x0C020000 is the ROM's region, every word (753,664 of them): `naomi_rom.py`'s `game.bin` is what runs.
- Below it the BIOS leaves 5,400 words that are not zero in 0x0C000000 to 0x0C01FFFF: its exception vectors (VBR is
  0x0C000000), code and data of its own, the header's copy at 0x0C01F400. Above the image 199 words to 16 MB, nothing
  from 16 to 32 MB. The sound RAM holds the BIOS's own sound program (395 KB not zero).
- The registers: SR 0x60000001 (privileged, register bank 1), FPSCR 0x00040001, the stack pointer 0x0CC00000, PR in the
  BIOS's RAM copy (0xAC01965E), r5 and r6 the ROM board's registers (0xA05F7000, 0xA05F7008).
- The game's first three million instructions run in the decomp's simulator from that state
  (`tools/sim/sh4sim.py run case.json --deep`, the dump as the case's RAM, the simulator's own SR: it does not model the
  bank bit) without stopping: 198,615 words of RAM written (its data set up) and 88 accesses to devices: the cache
  control register, the G2 bus's registers, its interrupt vectors, the interrupt masks at 0x005F6920, the SH-4's
  interrupt priorities and DMA controller, the PowerVR's ID and then its video registers. By then its stack is at
  0x0DE00000: the program lives in all 32 MB.

That state is what a port's runtime has to give the game in the BIOS's place; whether the game calls into what the
BIOS left (it names 0x0C0001C0, 0xAC002108 and 0xAC018000) is the next thing to read.

Where the state's bytes come from (2026-12-20, `tools/decomp/entry_recipe.py`, for a player who has the two ROM sets
and no emulator): nearly all of it is copies out of the two ROMs. The image is the game ROM's first 0x2E0000 bytes.
Below it, 0x7000 bytes at 0x0C018000 are the BIOS ROM's from 0x60000 and 0x2800 bytes at 0x0C001000 its from 0x800;
the header's copy is the game ROM's first 0x500 bytes. The sound RAM is the BIOS ROM's from 0x147280 (756 KB, at
0x10000) and from 0x70510 (23 KB), then tables of small repeated pieces. What is in neither ROM: 757 words, the
BIOS's variables, its vectors' block at 0x0C0001C0 (66 words: built while it starts, not copied) and what its stack
left. So the state can be passed on as a recipe and built from a player's own ROMs (`doc/PORTING.md` 15.4), and the
BIOS need not be run for it.

### 7.7 What the arcade title needs from the core

- **16 MB of texture memory** (`doc/VR2_VARIANT.md` 16): SPEC_VR2 v0.6, PV22, in the model and the RTL since 2026-12-12
  (`doc/VR2_RTL.md` section 14).
- **Shadows under fog as the chip mixes them**: SPEC_VR2 v0.4, PV20 (done in the model and the RTL).
- Render to texture: none in the 49 attract-mode captures.

### 7.8 The plan

Planned, not done. In this order, each step giving something that runs or a number:

1. **The baseline** (7.4): the arcade program's functions, the names and variables the Dreamcast decomp gives them, the
   library block marked. Done.
2. **Carry the C over.** For a function found whole the Dreamcast decomp's C is the arcade's with the addresses of
   7.3; `port_equiv.py` does this between two decomps and lets the check decide. Done for the same code (7.9). For a
   changed function the Dreamcast's C is the draft to be edited against the arcade's code: the pipeline's agentic
   step, next.
3. **A runtime for the board**: the ROM board's registers reading the set's image, the JVS board and the EEPROM on the
   Maple bus, 32 MB of RAM, the entry from the header, the state the BIOS leaves (7.6).
4. **Bring it up with the original first.** Where a function has no C yet, the port runs the original's bytes in the
   interpreter. The more of the program runs that way at the start, the sooner there is a picture, and each function
   moved to C is checked against the original beside it (6.3, which runs a whole game's main this way already). The
   interpreter has to grow for the arcade program: its start code and its exception handlers are the program's own
   (the Dreamcast port calls the libraries' handlers as C), so interrupts have to enter the hardware's way (SSR, SPC,
   the register bank, the vector at VBR + 0x600). It sets the speed until the hot functions are C.
5. **Decompile by the profile**: the functions the game spends its time in first.

Decided 2026-12-11: the SDK (section 3), so the arcade decomp is a decomp like the Dreamcast
one, provable function by function, and checked natively besides (6.3) once it has a runtime. Open then: where the arcade decomp's tree is to live (outside the repository, like the game data; since 2026-12-16 a project of its own, public since 2026-12-19: `doc/PORTING.md`, appendix B).

### 7.9 The Dreamcast decomp's C carried over

`port_equiv.py <Dreamcast decomp> <arcade tree> --tag dc` on the build server, where the SDK and the tools image are. What it gave,
and what it took to get it:

| | functions matched | proven (Equivalent in the arcade tree) |
|---|---|---|
| the pipeline's carrier as it comes | 391 | 181 |
| repaired (`port_equiv_fix.py`), run three times, copies 0.9 alike taken as before | | about 400, more than 50 of them not the same code, 92 addresses the Dreamcast's (5.10) |
| repaired, from the baseline, the same code only, the audit before the proof | 468 | 383 file by file; 380 when all are proven again together |

The repairs, each in the script's header:

1. **Where a pc-relative load reads** (5.11): a quarter of all functions had their pools read two bytes off.
2. **The address map by votes.** Every address two matched functions placed differently was thrown away with every
   function that loads it: 262 functions lost to a few wrong pairs. Now the functions that matched exactly vote, an
   address goes where more than half of them say, and only those that voted against it are dropped.
3. **Look-alikes placed by their callers.** A function whose masked code is at several places in the arcade program
   (about 300: getters, setters, stubs), or a small one, is taken when a function that matched loads its address
   where the copy loads that place's.
4. **Constants compared**, **only the same code carried**, **the audit before the proof** (5.10).
5. **A compile error costs one function, not the file**; what still fails is kept in the tree's `state/port-failed/`.
6. **Cases on a RAM dump stay behind.** A case can start from a dump of the running game's memory
   (`build/ram/live.bin`: the Dreamcast game's); the checker fell over at the first one and 84 functions came back
   with "no result".
7. **A second run leaves the first one's functions alone.** It used to write them again with its own address map,
   which knows only the functions still to be carried: translated addresses went back to the Dreamcast's in functions
   already counted.

What the last run left out, by reason:

| reason | functions |
|---|---|
| no copy with the same code in the arcade program (most of the Dreamcast's libraries and its newer game code) | 2,112 |
| the same masked code at several places, and no matched caller names one | 235 |
| a copy 0.9 alike: another version of the function, a draft | 172 |
| a small game function with one look-alike, and no matched caller names it | 40 |
| calls something the map does not place | 37 |
| the proof says it differs | 29 |
| its pool disagrees with the map, or names an address placed two ways | 39 |
| its pool's constants differ | 17 |
| does not compile in the arcade tree; every case on the RAM dump; an address the audit cannot place | 11 |

Proven again all together, three more fall out: `kmSetBorderColor`, `kmSetColorClampValue` and `kmSetFogVertexColor` are
declared `void` in the Dreamcast decomp, the original leaves a value in r0, and a carried caller uses it (the proof
checks that across files, so it shows only once the caller is there too).

The tree afterwards (`tools/progress.py`): 678 of 2,122 functions named, C for 7.5 % of the bytes that can be C (326,820 of 353,138 left), 210 of the library block's 934 functions with C. The game's image still builds byte for byte: equivalent C
is not linked into it (that is step 8), the proof compiles each function on its own.

**For the next title:** run the carrier once from a clean tree, then until it adds nothing; read `carry_audit.py`'s
summary; do not count a function whose copy is not the same code. A sibling decomp gives names for about a third of
the functions and proven C for about a sixth; the rest is the agentic step, with the sibling's C as the draft.

## 8. The tools (`tools/decomp/`)

| tool | what it does |
|---|---|
| `naomi_rom.py SET.zip OUTDIR` | a NAOMI ROM set laid out as the board's address space; the header's fields; the game's and the test mode's programs as they lie in RAM, with their base addresses |
| `sibling_match.py SIBLING_DIR SIBLING_BIN TARGET_BIN TARGET_BASE [OUT.tsv [MAP.tsv]]` | which functions of a finished decomp are in another program, by masked code, and the address map the found ones give |
| `carry_names.py SIBLING_DIR SIBLING.tsv MAP.tsv TARGET_REPO OUTDIR [--skip REGEX]` | the names that evidence carries to the other program's functions and variables, as files the pipeline's `rename.py` and `boundaries.py` take |
| `port_check/port_check.py` (run in a decomp's root), `port_check/pnd_check.c` | the original beside the C in the running port (section 6.3) |
| `port_equiv_fix.py` (run in the root of the decomp that receives C) | the pipeline's carrier of proven C between sibling decomps repaired and made to claim less (sections 5.10, 5.11, 7.9) |
| `carry_audit.py SOURCE_REPO DEST_REPO [--fix] [FILE.c ...]` | carried C looked at for what the proof does not see: self-relative addresses, summed addresses, constants; which copies are not the same code (section 5.10) |
| `flycast_entry.py` (run in a Flycast source tree) | Flycast saves RAM, sound RAM and the registers the first time code at `PND_ENTRY` is about to run (section 7.6) |

All are plain Python with no dependencies and write only where they are told: nothing of a game goes into the
repository.

## 9. Log

- **2026-12-11.** The decision (above). The pipeline read. The arcade set laid out, its header and programs (7.1); the
  survey against the Dreamcast decomp and the address map (7.2, 7.3); the baseline tree with the Dreamcast decomp's
  names (7.4); the registers (7.5); the state the BIOS hands over, from Flycast, and the game's start in the simulator
  from it (7.6). The check of the original beside the C in the running port, built and run on the Dreamcast Crazy
  Taxi's port (6.3): the port's float library is not built for the console's bits (5.6), the environment map's
  constants (5.7), the passengers' bit-fields (5.8), last bits where the SDK's compiler made FIPR, FSRRA and FMAC
  (5.9). Open: the SDK's compiler or not (7.8); a runtime for the board; the interpreter as a machine (interrupts the
  hardware's way, the register bank), which the arcade program's own start code needs.
- **2026-12-11, later.** The Katana SDK, R10.1 (section 3); the Dreamcast decomp and
  the arcade tree both rebuild byte for byte with it (7.4). The pipeline's own proof asked about the environment map:
  Equivalent on 27 of 146 instructions (5.7). The Dreamcast decomp's proven C carried into the arcade tree (7.9): 181
  functions with the carrier as it comes, 380 with it repaired and made stricter. On the way: the pipeline reads
  the pools of functions at 2 mod 4 two bytes off (5.11); carried C that passes its proof can still name the other
  program's addresses and constants, and a copy 0.9 alike is another version of the function (5.10);
  `carry_audit.py`, `port_equiv_fix.py`. Next: the agentic step on the arcade tree (the changed functions, the
  Dreamcast's C as the draft), and the runtime for the board, so that the check of 6.3 can run on it.
- **2026-12-12.** The order of the work: the 16 MB of texture memory first, then a port that works completely, and if it is too slow (the interpreter), speed until it is full.
  - *The core*: 16 MB of texture memory (7.7; SPEC_VR2 v0.6, `doc/VR2_RTL.md` section 14), on the MiSTer: the 49
    renders saved from Flycast every pixel the model's, the heaviest drawn in 13.3 ms at 133 MHz.
  - *The runtime for the board* (7.8 step 3) and *the original first* (step 4), in a day because nothing in the way
    was hard: the arcade program runs in the port's interpreter from the state the BIOS hands over. A working tree of
    its own (the arcade port's, its notes in `port/README-naomi.md`): the machine's sizes as numbers
    (`port/port.conf`, `machine.h`: 32 MB, 16 MB, 8 MB, the entry, the vector base), the ROM board (`naomi_rom.c`:
    PIO, DMA, the BIOS ROM and its battery RAM at their addresses; the game copies the BIOS's service block out of
    the ROM itself), the Maple bus with the JVS bridge, one I/O board and the EEPROM (`naomi_maple.c`), interrupts
    into handlers that are the game's own code (the BIOS's vector code jumps through a table at 0x0C0001C0 that the
    game fills: the runtime reads that table and runs the handler in the interpreter; the interpreter's saved state
    had to nest for it). The interpreter lacked nothing the program uses in 30 billion instructions. What stands in:
    the ROM board's cipher (the game deciphers 0x500 bytes and compares them with the ROM's header, a byte a frame:
    the model hands out the header), a blank EEPROM (coin mode), the start from Flycast's dump of the hand-over.
  - It boots to the advisory screen, the SEGA logo, the title, the attract mode's drives; a coin and start enter a game
    and the taxi drives. Against Flycast's pictures: the advisory screen and the logo 100 % of the pixels within 8
    levels, the title 98.8 % (ours asks for coins).
  - *On the MiSTer*, the core drawing (`pnd_vr2.c` with 16 MB): the pictures right; the logos and the title 30 to 36
    frames a second, the city 4.4 to 7. The interpreter does 9.9 million instructions a second on the Cortex-A9 at
    1000 MHz (`a9bench`; 207 to 217 million on the build server), a city frame is 1.5 to 1.8 million instructions of
    work with 16,500 FTRV and 18,500 FIPR. A game's drive by function: the wait for the frame's end 63 % of the
    instructions (nothing on the device, where the wait sleeps), then a long tail, the ten busiest functions 60 % of
    the work. So the speed is a question of how much of the program is C, not of a few functions: at least 97 % of
    the instructions run have to be native.
  - *The C* (step 2 and the pipeline's step 5): the generator on a copy of the arcade tree gave C proven Equivalent for 1,228 more functions (275 KB of the original's code) in
    half an hour, beside the 380 carried over.
  - *All of it together*: 1,722 functions with proven C (76 % of the code's bytes); the 400
    the generator cannot read (the library's model kernel in assembly conventions: registers read but never set, the T
    bit as an input, MACH, the FPU's modes) and the C a run-time check rejected run as *register-level translation*: each
    instruction the interpreter's own statement with its opcode a constant, compiled (checked
    register for register against the interpreter: 600 million instructions from the entry, recorded calls, calls
    beside the interpreter; 8.5 times the interpreter's speed on the Cortex-A9). On the MiSTer the logos and the title
    run at 60 frames a second and the attract mode's city at 30, the game thread 21 to 22 ms a frame there.
  - *Lessons of the day.* (1) Look at the pictures before believing a frame rate: a switch of the translator that read
    the FTRV's matrix in place read a copy that was no longer made, every transform was garbage, the game culled its
    models, and the city "ran" at 60 with nothing in it. (2) On a 32-bit ARM the console's addresses above 3 GB (the
    store queues, the SH-4's registers) cannot be mapped where they are: the runtime maps them elsewhere, and every
    access the C makes at the console's address faults and is fixed up, 70 to 80 a frame for the store queues'
    address registers alone; the build now moves such constant addresses (`native_build.py`, ARM only). (3) A call
    through a pointer to code no listed function owns took a fault as well; the runtime's call helper now runs it
    without one. (4) The NAOMI game's sound driver has the Dreamcast driver's empty-slot scan with 32-byte entries
    (63 % of the sound CPU's instructions): in C as the Dreamcast one, the sound thread from 45 to 29 % of a core.
  - *Where the city's frame goes* (the device's profile): translated code 43 % (the model kernel 33 %), the runtime
    36 % (the store queue to the tile accelerator for every vertex 14 %, the hand-overs between C and translated code
    9 %), the game's C 16 %. Next: the model kernel as native C written for the job, the vertices written straight to
    the core, validated against the translated code call by call and frame by frame.
  - *Full speed* (the evening, the port at a0be72d). The model kernel at its boundary (5.13) in plain C,
    kind by kind, every kind of the city's objects, clipping included (`pnd_kernel.c`: `pnd_ob_draw`; a plan walk
    first, then the blocks; checked by whole frames against the translation and object by object in a forked child,
    also on the device). Its vertex loops on a worker thread on core 1, their places in the core's memory taken in
    order on the game thread. The rest: the interrupts held back without the signal mask, the generated C's copies of
    the back float bank out and in as single stores, the worker's waiting (it spun 150 us at a real-time priority
    above the sound thread's, which then fell behind in the game's busy city). The city in the attract mode from 22 to
    12.8 ms of game thread a frame (V-blanks lost from about 28 to 1 %); a scripted game 59.9 frames a second in
    every five-second window, the heaviest 14.1 ms, the sound never late. Measured on the Cortex-A9 itself:
    plain-C float code is 0.6 to 0.8 us a vertex (scalar VFP chains), the game thread runs 0.47 instructions a cycle
    and waits on the instruction cache 18 % and on the data cache 15 % of its cycles (`perf_event_open` per thread);
    the worker alone saved 0.3 ms, taking the objects off the original saved the rest. Left: core 1 is full in a
    game's busy stretch (sound thread 60 %, worker 22 %, ticker 17 %, MiSTer's main program the rest); the objects'
    record walks (cache misses on model data read once a frame) are now the largest part of the game thread.
  - *The busy scenes* (found in play: scenes with big slow-downs). A long session
    showed one scene of the attract loop at 30 to 45 frames a second, every loop; the scripted drives had never
    reached it (it comes at frames 8,700 to 9,400 from the start). Its frames were 14.5 to 15 ms of work and lost
    V-blanks two ways: work over the frame (more objects, so per-object costs: the matrix functions, the record walks)
    and the render's end reaching the flip late (the wait for the flip polled for it only every 3.2 ms and left it to
    a ticker thread that cost 20 % of core 1). In the port at a9bed71: the worker computes four
    vertices at a time in NEON lanes (the game's FPU rounds toward zero, which NEON cannot, so the arithmetic itself
    stays one VFP instruction per lane; the loads, transforms by FTRV/FIPR, tests and stores are vector), 13 of the
    library's matrix functions in host C beside the generated C (checked call by call against it), the worker reads
    the model data itself and writes the store queue area's markers (checked: the game never changed model data
    before the worker read it, 63 million vertices), the ticker sleeps to its next deadline and the flip's wait polls
    on every nap. The scene from 14.2 to 14.9 ms to 13.2 ms of game thread a frame, every second at 60 frames, one
    V-blank lost in it; a scripted game at 60 frames a second in every second but the first (loading). Each switch
    keeps the old way (`PND_WORKER_NEON=0`, `PND_NL=0`, `PND_WORKER_DIRECT=0`, `PND_TICK_US=250 PND_WAIT_POLL=32`),
    and each new way has a check mode run on the device. The whole-frame check on x86 (frames 1500 to 3000 against
    the reference): of six runs of the merged build two differed from frame 2000 on, the first run after a build
    (its loading slower, cold caches) and one with the old ticker's settings; three more runs on the idle build
    server, each with the same V-blanks taken in the loading, matched in all four frames. Frames past the loading
    depend on how many V-blanks the loading took, so a single run after a build proves nothing either way. On the
    device after the change: a ten-minute session (attract and play) 60 frames a second in every ten
    seconds but the first (loading), three scripted games on different routes none of 116 seconds under 59. Lesson:
    a measurement drive that is short misses the scenes a player reaches; a player's session with statistics a
    second found them.
- **2026-12-13.** A session ended after 18 minutes of play: an integer division by zero in the game's C. The
  SDK's division helpers give 0 for it and the x86 build's fault handler did the same; on the ARM libgcc's
  `__aeabi_idiv0` raises SIGFPE. The runtime has its own now, which return 0, count and keep the caller, reported at
  the end (the port's 961c92e). The caller is the start of a stream voice, which divides by a table's entry for a
  format byte; scripted sessions of ten games (18 minutes) had 12 to 24 such divisions. The ROM board's reads of the
  stream headers are right (`NAOMI_LOG_PIO`), so the byte goes wrong after them; where, is not found. A "hang" of
  12-12 was a core loaded under the game: the watchdog now compares what MiSTer's main program runs with what it ran
  at the start and says so (f2d792d).
- **2026-12-14.** *The sound* (heard in play: no music in a game, the effects gone after a while). The port's model of the
  sound chip against the NAOMI driver's check of a channel: the driver frees a looping channel by the envelope state
  and level in the channel's status word and a one-shot by the play position back at 0, and the model gave neither, so
  the channels leaked until the music's streams and the effects had none. As Flycast's sound generator has those
  fields, the music plays through the replay of a recorded 13-minute session (before: 24 seconds). A player's moves
  recorded by frame and played back (`PND_INPUT_REC`, `PND_INPUT_PLAY`): a recorded drive is the benchmark since.
  *Four game functions written by hand from the original* (the traffic's course sections, a course line's nearest
  point, the collision pass without its length calls, the library's arc tangent with its last 256 results kept): the
  game thread 10.12 to 9.94 ms a frame in the attract mode and 11.44 to 11.26 in the drive, the attract mode's frames
  over 14 ms from 55 to 5. Tried and not merged: the store queue's words written lazily (no gain on the A9), the
  kernel's write pass on the worker (faster on average, 186 V-blanks lost to spikes of 63 ms). The port's ecaadd1; an
  attract mode left running for seven hours: 1.52 million frames at 59.9 a second, 191 V-blanks lost.
- **2026-12-14 and 12-15.** *The demo drive* (it looked wrong beside a cabinet's video; the aim set then: better than Flycast). The attract mode's demo replays recorded controls; ours drove
  into a wall after the pick-up and never reached the bank, as Flycast's own run does. A build that runs every game
  function from the original code with the float library's console build drives as two cabinets' recordings do. A
  state log a frame (the random seeds, a hash of the car's record: `PND_RNG_LOG`) and a bisection over the functions
  run as C named `nlInnerProduct` (three products summed where the original is a FIPR), then FMAC written as a product
  and a sum (206 in 87 functions) and FSRRA taken as 1 / sqrtf. With those repaired and the console's bits where the
  car's state is computed (the kernel, the drawing callers of the matrix library and everything while a game is
  played stay on the host's floats), the demo takes the cabinet's route (4b3f76e); the bits cost the attract mode's
  busy frames 3 to 5 ms. So the taxi's and the camera's states of every replay frame are recorded once by the
  reference build and copied back on the device (8fe6a9d): the attract mode on the host's floats at 59.9 frames a
  second, every replay frame with the reference's taxi. `doc/PORTING.md` chapters 7.7 and 8.
- **2026-12-15.** The statistics overlay, drawn by the core as a translucent sprite list the runtime appends at
  STARTRENDER, its font in texture memory the game leaves free (1667237). SPEC VR2 in a repository of its own.
- **2026-12-16.** Fields only while the analog output is interlaced, whole frames otherwise, decided for every frame
  (f13b616): the attract mode's core time 7.9 ms a frame whole and 5.3 as fields, its busiest street 57.7 and 59.7
  frames a second; the switch seen on the screen when the OSD went to 480i. The arcade decomp's tree and the
  port, the Dreamcast decomp with our port of it, and the pipeline are kept as private projects (7.8's open point;
  `doc/PORTING.md`, appendix B).
- **2026-12-17.** The repository is also the manual for porting a title: `doc/PORTING.md`.
- **2026-12-18.** The core says what it is: "PVR2" and a level counted from 1 at the start of its control block, where
  it had the GL core's "PNDR" and level 20 (SPEC VR2 v0.7, PV23; the rule is the ES2 profile's of Pinedra's GL
  repository). The device layer asks for the tag before it writes anything, the stand-in for SDL before it reads the
  input. Both ports built with them: the arcade port's build 78 (d73f0f1), the Dreamcast port's build 44 (its branch `dreamcast`, 3b63204). A program from before does not start on a core with the tag, nor these on a core from
  before, nor a GL game on this core: each tried on the device. The core with the tag is seed 873 again, at 133 MHz:
  the 49 saved arcade renders the model's pictures to the pixel; the attract mode in whole frames at 59.5 to 59.8
  frames a second, 57.5 in its busiest street, as on the core before (`doc/VR2_RTL.md` section 15).
- **2026-12-19.** A title on the core starts with the SPEC VR2 mark, as Pinedra's GL games start with Pinedra's logo
  (wanted as the GL games have theirs; drawn by the core rather than played as a film; and with something of its own where the master had a shine near its end). `pnd_splash.c` in the runtime (`doc/PORTING.md` section 12.2): the animation's
  master, a film of four seconds, measured frame by frame for its timing (the plate's opening and closing cubic
  curves over 0.25 and 0.27 s, the four pens' speeds, the three reveals, the 2's slide and fade) and its still frame
  traced for the letters (`tools/vr2/splash/spec_vr2_logo.svg`: 14 letters, 157 corners; Pinedra's P from its own
  artwork, fitted). Drawn as one translucent list in the order sent: at rest 1,365 parameters a frame, 4,029 (125
  KB) while the P turns as a slab, which stands where the master had its shine. In the margin: "core level 1",
  "clock 133 MHz", "runtime 0.1.0" (the kit's files now carry a version, `pnd_runtime.h`). The sound is the
  master's recording as 4-bit ADPCM, 72 KB.
  Checked: six moments through `sim/vr2_core` and three of them as fields, the core's picture the model's in every
  word; on the MiSTer (seed 948 under its name, 133 MHz) eight moments held with `PND_SPLASH_AT` and read from the
  framebuffer, in both ports: 0 of 307,200 pixels off the model's each time. A start plays 257 frames in 4.27 s (a
  frame every field) with the audio queue between 88 and 101 ms throughout; then the arcade game at 59.8 frames a
  second and the Dreamcast game at 59.7, as before. Not again on the same core load; not with `PND_SPLASH=0`;
  silent with `PND_SPLASH_SOUND=0`. Builds: the arcade port's build 79 (its branch `port` at 494bd9a), the Dreamcast port's build 45 (its branch `dreamcast` at 50909a3, its `ct_splash.py`).
  Two things found on the way. A letter cut into triangles on the artwork's corners showed seams once the corners
  were moved half a pixel in for the soft edge: three corners of the 2 lie nearly in a line, and their thin
  triangle turned over (23 pixels drawn twice at half alpha); the cutting is now done on the moved corners. And the
  test scripts of 2026-12-18 and 12-19 had stopped the shell around the Dreamcast game, not the game, which then
  lost its core to the menu's and wrote a hang dump each time (seven files of 8 MB on the dev card, removed; the
  script corrected): none of those was a frame the core did not finish.
- **2026-12-19, later.** The OSD's "CRT visible area" did not work. The core narrows
  the analog picture by its video clock and keeps the 640 pixels (built on 2026-12-02), but takes the width from a
  word of its control block that no runtime wrote; the OSD's line is the GL core's, read there by the driver. The
  ports' runtime now keeps that word as the OSD has it, with the position and the flicker filter, which the word
  carries too (`doc/VR2_RTL.md` section 20; runtime 0.1.1; the ports' builds 80 and 46: 62fe420 and cd535de). With the options saved
  as 90 %: the video clock at 27.78 MHz in both games, 59.7 frames a second each. The core itself is to read the
  line at its next compile. Nobody has seen the narrowed picture on a CRT yet.
- **2026-12-19, evening.** A start of the arcade game stood at a black screen after the animation: no frame for nine
  minutes, the game thread at 100 % in Kamui's wait for a DMA's end, no interrupt ever delivered. The ticker thread,
  which brings the interrupts, had been made by the game thread after that thread was pinned to core 0 at its
  real-time priority, so it was born there at that priority and never ran (0 clock ticks used, state runnable).
  Allowed onto core 1 by hand, it ran and the game came to life at once. The runtime made the ticker in that order
  since 2026-12-08; it had always got its first run while the game thread slept in opening the device, which the
  start animation now does earlier. `hw.c` now makes the ticker with its own core and priority in its attributes,
  before the pinning, in both ports (the ports' builds 82 and 48: 1d462c2 and 9b730a5; the Dreamcast port's `ct_ticker.py`;
  `doc/PORTING.md` section 9.5). The fault did not come back by itself: 25 starts in a row of the program that had
  it, each with the animation, all came up (as did 20 of a first repair and 13 of the final programs). So the case
  is made on purpose: with `PND_TICKER_TEST=old` (the ticker made the old way, the game thread kept busy for two
  seconds) the ticker ran 0 times; with `PND_TICKER_TEST=1` 4,222 times in the arcade program and 7,408 in the
  Dreamcast one.
  More dropped frames than before had been seen in the attract mode's street with the trams. The ten seconds
  of that street (frames 9,000 to 9,600) in a run of this evening against the same window at 13:20 (`arm78`, the same
  core): 57.9 and 57.8 frames a second, 22 and 23 of 600 V-blanks lost (17 and 16 the game thread's work over 15.5
  ms, 2 and 3 the core still drawing), the game thread 14.84 and 14.86 ms a frame, the core done 12.04 ms after
  STARTRENDER in both. No difference measured. (Two files of 10 MB copied to the card while the game ran cost a
  window of 51.6: nothing is copied to the card under a running game.)
- **2026-12-19, night.** With a first outside port of a NAOMI title in view: would the start animation be right on a turned monitor? It would have lain on its side: a game for a turned monitor draws its own picture
  turned, and nothing in the core or behind it turns one. `pnd_splash_turn(90)` (or 270, 180; `PND_SPLASH_TURN` from
  outside) now lays the animation out for a screen 480 wide and 640 high, the three lines under the plate, and
  turns each corner as the last step (`doc/PORTING.md` sections 12 and 12.2; runtime 0.1.2; the ports' builds 83 and 49: 6a520d4 and b79b3d5). Turned back, the model's turned picture is the upright one's but for 1 to 33 of the plate's
  160,000 pixels, each a rounding step apart. Three turned moments through `sim/vr2_core` and one as a field: the
  core's picture the model's; three read from the MiSTer's framebuffer in both ports (90 and 270): 0 of 307,200
  pixels off the model's. The game's own picture is not turned for an upright screen; that would be the runtime's
  to do on the corners, when a title asks for it.
- **2026-12-19, late.** Another session loaded other cores under the running arcade game: the game did not end, it sat
  in the flip's wait for half an hour with a processor busy and the ARM at 1000 MHz. The 3 s check of a frame that
  does not end is in the list init's wait alone, and with the nap the game waits elsewhere. The watchdog now calls
  `pnd_vr2_watch` once a second (runtime 0.1.3; the arcade port's build 84, its 757302f): with the menu core loaded under the
  attract mode the program said which core main runs now and ended within a second, status 3.
- **2026-12-19, night.** The two ports public, each a repository of its own with one commit (`doc/PORTING.md`,
  appendix B). Each tree was first built from a fresh copy by its README's recipe alone and the program compared
  with ours. The arcade port's: the translator's 2,202 functions the same files, the program the same file. The
  Dreamcast port's not at first: without what the decomp's `setup.sh` makes from the disc the build linked a program
  with one file failed (`sdk/runtime/gen_ev.c`), an empty table of forwarded arguments (ours has six functions) and
  four functions' stack frames where ours has two, and said nothing; and `.env.sample` builds the widescreen
  picture. With `setup.sh` run and `PORT_WIDESCREEN=0`: the same file as ours. Both are in the README now, and the
  rule in `doc/PORTING.md` 5.3. The ARM image's Dockerfile had been a file beside the trees: it is `port/arm/Dockerfile`
  in both.
- **2026-12-20.** Both versions as a player gets them, through Pinedra Collection (`doc/PORTING.md` chapter 15). The
  arcade game's data folder from `crzytaxi.zip` and `naomi.zip` alone: `entry_recipe.py` turned the saved state
  into 4,143 copies out of the two ROMs and 757 words, and the folder built from them on the MiSTer is the one the
  port ran with, byte for byte (33 s). The Dreamcast game's from the disc image: 62 files, the same bytes. Each
  port's repository has a release with the program's package (11.2 MB and 2.5 MB; the arcade program without its
  120 MB of debug information), which Collection pins and unpacks. Started by Collection's daemon on core 0.2.0
  with the processor at 1000 MHz: 60 finished frames a second for both, counted by the core. The Dreamcast program
  draws a field a frame unless told otherwise (`PND_VR2_FIELD=0`): the start script says so. No change to either
  program: the builds are the ones of the day before.
- **2026-12-20, evening.** A `.chd` of the Dreamcast disc, for the port's next version (`doc/PORTING.md` 15.10).
  The image's reader is a file of its own now, `gdrom.py`, in the porting kit and in the port. The European disc as
  a `.chd` (77 MB; LZMA 61,277 hunks of the data track, zlib 1,743, none as FLAC) against its extraction: every
  sector of the data track the same, and `prepare.py`'s 62 files the same as from the `.gdi`, in 1.4 s on a PC
  against 0.05 s for the `.gdi` (which only copies). chdman's own files of a made-up disc showed what the one disc
  did not: hunks of data packed as FLAC, for which the reader got a FLAC of its own. The disc's sound track, 727 hunks
  as FLAC, came out as the extracted track has it.
- **2026-12-21.** Version 0.1.1 of both programs, runtime 0.1.5, after two players' reports of a game that "falls
  back to Collection" with nothing said (their causes turned out to be the install's; this one was read in the
  code): a core that had a frame for 3 s ended the arcade program with status 3, the same as a core taken away,
  which Collection takes as its own doing. Now status 6 and a last line for the player, and the frame's dump (the
  game's textures, 9 or 17 MB, left in the program's folder at every such end) only with `PND_TADUMP_DIR` set. The
  Dreamcast program had no 3-second check at all: a core that stopped left it waiting for good. It has the
  arcade's now. On the MiSTer, both programs from the shortcut: the attract modes (the Dreamcast one 8.4 minutes
  without a false alarm of its new check); the menu core loaded under each, status 75 as before, nothing shown;
  `PND_VR2_STOP_TEST=900`, status 6 and Collection 0.46.3's error screen with the line as the log's last, no dump;
  the same with a folder named, the dump there (8.4 and 17.0 MB). No core stopped by itself in any of it.
  `prepare.py` there: 86 to 90 s from the `.chd`, 22 to 24 s from the `.gdi` (`doc/PORTING.md` 15.10).
- **2026-12-21, later.** Version 0.1.2 of both programs, runtime 0.1.6, after a player's video of the arcade game
  on a 15 kHz CRT: a picture that jumps, the logo cut at half the screen's height in every other field, and a
  stop when the attract mode's 3D begins. Read in the code first, then shown on the MiSTer with the analog output
  held at 15 kHz, the lines on Auto and the vertical sync on the scanout: the default show mode and the scanout
  changed each other with every field (91 of 180 fields interlaced in 3 s, 88 changes of mode), whole frames and
  fields by turns, and the program ended with status 6 inside 30 s. The player's own test said the same: with the
  lines on Interlaced neither fault, on Auto both. A whole frame behind a field was drawn with the field's
  scissor and tile rows, because the core takes them at the frame's start and the runtime sent the frame's size
  at its end. Now a field goes into its own lines of a framebuffer of 480 rows and the size goes out first
  (`doc/PORTING.md` chapter 12). After: every field interlaced in four samples of 3 s, 4,206 fields and no whole
  frame in 70 s, 4,195 of them shown on their own lines, 59.7 a second, a whole 3D picture read back; and the show
  mode changed 101 times between whole and field while the game ran, where the program before stopped after
  four changes each way. The Dreamcast program, which draws whole frames, 59.7 as before. Both end with status 7
  and a line for the player when the core did not start. Not seen on a CRT here.
- **2026-12-22.** Version 0.1.3 of the Dreamcast program, after a player missed the engine's sound: the port had no
  AICA DSP, and the game makes the engine with it (`doc/PORTING.md` chapter 10). Compared with Flycast's DSP on 8 s
  of captured inputs: 98.5 % of the samples the same, the rest one off. The sound thread looks only at the channels
  that play and has a short path for the ARM's common instructions: 57 % of a core before, 48 % with the DSP. The
  sound's queue is filled again after a stall. The program has the arcade port's runtime now, with the statistics
  overlay. In a session of nine minutes the thread was late 8 times by 50 ms and the queue never empty. The arcade
  program loads no DSP program in two drives of 3,547 frames; it keeps 0.1.2.
