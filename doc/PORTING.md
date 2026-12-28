# Porting a Dreamcast or NAOMI title to the VR2 core: the manual

How a Dreamcast or NAOMI game becomes a program of its own on the MiSTer's ARM, drawing through a SPEC VR2 core, in
the order the work is done: what to do at each step, what to check before going on, and what went wrong when we did
it.


It is written from one game in two forms, and says which where it matters:

- **the Dreamcast Crazy Taxi**: a finished decomp with a native port for x86 and OpenGL, taken to the ARM and to the
  core (2026-12-01 to 12-12; that port's log is quoted here as *DC log*). Its tree:
  https://gitlab.com/catallo/crazy-taxi-dreamcast-port
- **the arcade Crazy Taxi** (NAOMI): decompiled here from the ROM set, with the Dreamcast decomp as its sibling, to
  full speed on the MiSTer (2026-12-11 to 12-16; the method and the evidence are `doc/DECOMP.md`, quoted as *D 5.7*
  for its section 5.7). Its tree: https://gitlab.com/catallo/crazy-taxi-naomi-port

Both trees are whole and build by their READMEs, so every file this manual names can be read there (appendix B says
what each holds).

This file is the method. The measurements behind a rule are in those two; the Dreamcast port's log is kept with that
port (`pinedra/README.md` in its repository, appendix B) and is cited so that a rule can be traced. `doc/SPEC_VR2.md` is what the
core takes, `doc/VR2_VARIANT.md` why it is built that way. A rule drawn from one game is a rule until the second game
says otherwise: when a port teaches something new, it goes in here.


| | chapter |
|---|---|
| 1 | The route at a glance |
| 2 | What you need |
| 3 | Before any work: is the title a fit? |
| 4 | The decomp: from the program to C |
| 5 | The runtime: the machine around the program |
| 6 | The PowerVR is the core |
| 7 | Checking against the original |
| 8 | Floats: where the console's bits matter |
| 9 | Speed on the Cortex-A9 |
| 10 | Sound |
| 11 | Input, and what the machine keeps |
| 12 | The picture: fields, screens, the overlay |
| 13 | On the MiSTer: running it, long sessions |
| 14 | The checklist for the next title |
| 15 | In Pinedra Collection: the title as a player gets it |
| A | The switches |
| B | Where our own trees are |

## 1. The route at a glance

The game's program runs as native ARM code; the core is the PowerVR2 and nothing else (D 1). Everything between the
two is a runtime that stands in for the rest of the machine. An SH-4 emulator on the ARM is not a way: interpreted,
the Cortex-A9 runs the arcade Crazy Taxi's city at 4 to 7 frames a second (D 9, 2026-12-12).

| step | what you have at its end | the arcade Crazy Taxi |
|---|---|---|
| reference frames (chapter 3) | the title's frames from Flycast drawn by the model and the core; what it needs of the core | 12-11: 49 frames; the core needed 16 MB of texture memory |
| the baseline (4) | the program split into functions, rebuilt byte for byte, named from a sibling | 12-11: 2,122 functions, 597 named |
| the C (4) | proven C for most of the code | 12-11 and 12-12: 380 functions carried, 1,228 generated |
| the runtime, the original first (5) | the game boots and plays from its own code in an interpreter; the pictures are right | 12-12: the city at 4 to 7 fps on the MiSTer |
| C and translated code beside it (5) | most instructions native | 12-12: the logos at 60, the city at 30 |
| the core as the PowerVR (6) | the port's renderer gone, the core drawing | came with the Dreamcast port's runtime |
| speed by the profile (9) | 60 frames a second, the busy scenes included | 12-12 evening, the busy scenes 12-13 |
| sound, input, long sessions (10, 11, 13) | a game one can play for an hour | 12-13 and 12-14 |
| fidelity (7, 8) | the game does what the cabinet does | 12-14 and 12-15: the attract mode's demo drive |
| the picture (12) | fields on a 480i screen, the overlay | 12-15 and 12-16 |

Six days, for a title whose Dreamcast release had a finished decomp and whose runtime we had already taken to the ARM
(that first port took ten days, 12-01 to 12-10, beside the core's own work). A title without a sibling has more of
the decomp to do by the pipeline's agentic step; none has been done here yet.

**The rules we work by** (each a decision, each from a mistake or a measurement):

- **A port's bug is fixed in the port.** The core is asked as the chip is asked. The faceted people of the Dreamcast
  port were a missing bit in the port's polygon headers; for an afternoon the core had a switch for it, and it was
  taken out again (*DC log*, "The faceted people").
- **The CPU side first.** No work on the core's speed counts before the game holds 60 frames a second with the
  render left out (chapter 9.1).
- **Full speed means 480p.** Fields cost the core a third less, and they do not count: a question of honour
  (chapter 12.1).
- **Exact first, then choose.** Every faster way is first made to give the same bits and checked; where it cannot,
  whether those bits matter is a decision of its own, made knowingly (chapter 8).
- **Every new way keeps the old one behind a switch, and has a check mode** that runs both and compares (chapter 7.6).
- **Look at the pictures before believing a number** (chapter 7.7).
- **Nothing of a game goes into a repository**: every tool writes where it is told, and a port's data folder is made
  from the user's own files.

## 2. What you need

- **The title, in the build the work is of.** A Dreamcast disc as a `.gdi` (another region's disc is another build
  with other addresses, and a decomp is of one build: D 2.1), or a NAOMI ROM set with the BIOS set (`naomi.zip`).
- **Flycast with two local patches**, as the reference: `PND_TADUMP` saves a render's command words, registers and
  texture memory (`tools/vr2/tadump.py` has the file's layout), `tools/decomp/flycast_entry.py` saves the machine at
  an address (the state a NAOMI BIOS hands its game).
- **The pipeline**, dc-decomp-kickoff (D 3), and its two Docker images. Both are amd64: Ghidra's, and the one that
  runs the Katana SDK's Windows tools. On an ARM workstation neither runs; ours run on the build server.
- **A Katana SDK**, for the pipeline's proof and the byte-for-byte rebuild. The pipeline never fetches one; ours is
  Release 10.1 (D 3). Without it a finished decomp's port still builds, and the checks of chapter 7 that need none
  still work.
- **This repository**: the model (`model/pinedra/vr2`), the frame tools (`tools/vr2`), the decomp tools
  (`tools/decomp`), the core.
- **The port's build**: clang 16 for `arm-linux-gnueabihf` (`-mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard
  -fsigned-char`), static, lld, in the port's container; an x86-64 build of the same tree beside it, for every check
  that does not need the device.
- **A MiSTer** with the VR2 core loaded and the ARM at 1000 MHz. At the stock 800 MHz only the forms that are not
  exact held 60 frames a second in the Dreamcast port (*DC log*, the table of 2026-12-08).

## 3. Before any work: is the title a fit?

A day of looking saves weeks. Four questions, in this order.

### 3.1 Is the program one image?

The pipeline starts from one program at a fixed address: a disc's boot file, or the regions a NAOMI board's header
names (D 2). It stops at a boot file that only loads modules and at a Windows CE title. `tools/decomp/naomi_rom.py
SET.zip OUTDIR` lays a ROM set out and prints the header: the load regions, the entry, the monitor rate, whether the
header is plain or encrypted (D 2.2).

### 3.2 Do its frames come out of the model?

An arcade title has its reference frames before any of it is decompiled: the board runs in Flycast from the ROM set.

1. Save every 300th render of the attract mode with `PND_TADUMP` (and Flycast's own picture of each).
2. `tools/vr2/tadump.py FILE ...` says what each frame uses: the lists, the vertex kinds, the texture formats.
3. `tools/vr2/fc_check.py FILE ... -o DIR` has the model draw each and sets it against Flycast's picture. Flycast is
   not the chip (its filter and fog differ in the last bits), so *within 32 levels* is the measure of a frame drawn
   right: 95 to 99.9 % of the pixels for the arcade Crazy Taxi's 49 frames.
4. `make -C sim/vr2_core run FRAME=N` runs a saved frame through the RTL against the model, and
   `tools/vr2/bench_classes.py` reads where the core's clocks go.

What this found for the arcade title: the board's texture memory is 16 MB, and with the Dreamcast's 8 MB the frames
came out with wrong textures (D 5.5, D 7.7; SPEC VR2 PV22). **Look for:** anything in `doc/SPEC_VR2.md` section 7
("Not in"): render to a texture (the runtime has to finish it, section 6.5; the kit's counts them), two-volume polygons,
translucent modifier volumes, bump maps, vertex fog, user tile clips. A title that needs one of these needs the
spec, the model and the RTL changed first, in that order.

### 3.3 Is there a sibling?

A finished decomp of another release of the game, or of a game on the same library, gives names and C.
`tools/decomp/sibling_match.py` looks for every function of the sibling in the new program by its masked code and
needs no analysis of the new program (D 7.2). Expect what the arcade Crazy Taxi gave: names for about a third of the
functions, proven C for about a sixth, and the library block marked. The small functions carry over; the big ones
were changed between the releases.

### 3.4 What does a frame cost the processor?

Run the program in the port's interpreter from its entry state and count: instructions a frame at work, and the
costly float instructions among them (FTRV, FIPR, FSRRA, FMAC, FSCA). The arcade city is 1.5 to 1.8 million
instructions a frame with 16,500 FTRV and 18,500 FIPR; the A9 interprets 9.9 million instructions a second
(`a9bench` in the port's tree). So the speed is a question of how much of the program is native: at least 97 % of
the instructions run. And it says where they are: of the instructions the city ran from the original, 85 % were in
4,000 instructions of the library's hand-written model kernel (D 5.13).

## 4. The decomp: from the program to C

`doc/DECOMP.md` is the full account; `tools/decomp/README.md` has the command lines. In short:

### 4.1 A Dreamcast disc

The pipeline's ten steps as they come (D 3): the baseline rebuilt byte for byte, names from the SDK's libraries by
signature, generated C, agentic C, the build from C, a native port for x86. A finished decomp gives all of it; go on
at chapter 5.3.

### 4.2 A NAOMI ROM set

The pipeline was written for discs. What an arcade title needs besides (D 7.4):

1. `naomi_rom.py` gives `game.bin` and its base; the tree stores it as `1ST_READ.BIN`, the name the pipeline reads.
2. Ghidra in the pipeline's image, imported at the base; then `seed_funcs.py` for the starts it missed, the split,
   `boundaries.py --discover`, `checksizes.py --extend`. Rebuild: the result must be the ROM's program byte for byte,
   and again after every renaming.
3. **Three traps:** a string with a line break in Ghidra's report reads as a function line (filter the report); the
   board's header is the first 0x500 bytes of the image, where the analysis finds "functions", and the entry is the
   header's, not the image's start; the tools take system RAM as 16 MB and texture memory as 8 (D 5.5).
4. Names: `sibling_match.py`, then `carry_names.py`, which leaves out what the evidence does not settle. The order
   of the functions is the strongest test: two builds of one source tree link their files in much the same order.

### 4.3 What "proven" is worth

The pipeline's proof runs the original's bytes and the C, compiled by the SDK's compiler, in an SH-4 simulator on
the function's test cases (D 3). Know its edges before trusting a count of proven functions:

- **Read the coverage it prints.** A function proven on cases that ran a fifth of its instructions is a fifth
  proven. One such function scaled every environment-mapped vertex by 70 instead of 1/256 (D 5.7).
- **It is proven on the SH-4, by the SDK's compiler.** Bit-fields, a shift by a negative count, a division by zero
  and a value left in r0 by chance are right there and wrong on another compiler (chapter 5.7).
- **Carried C is proven on the other program's cases.** Carry only the same code, compare the constants the two
  copies load, place the addresses the literal pools do not give, and run `carry_audit.py` before the proof
  (D 5.10). A copy "0.9 alike" is another version of the function: a draft, not C.
- **The pipeline reads the pools of functions at 2 mod 4 two bytes off** (a quarter of all functions);
  `port_equiv_fix.py` repairs a tree's copies of the tools (D 5.11).

The check that settles a function is the original beside the C in the running program (chapter 7.4).

### 4.4 Do not wait for all of it to be C

The generator gave proven C for 1,228 functions of the arcade program in half an hour. What it cannot read is the
code that matters most for speed: hand-written assembly in its own conventions (registers read but never set, the T
bit as an input, the FPU's modes). Three ways to run a function without C, slowest first:

1. **the interpreter**: the original's bytes, a statement an instruction. Always right, 9.9 million instructions a
   second on the A9;
2. **register-level translation**: each instruction the interpreter's own statement with its opcode a constant,
   compiled. 8.5 times the interpreter on the A9, checked register for register against it;
3. **C written for the job**, at the boundary where compiled code calls in (chapter 9.4).

With proven C for 76 % of the code's bytes and the rest translated, the arcade city ran at 30 frames a second. The
last step to 60 was the third way for one piece of assembly, and hand-written C for a few game functions the profile
named.

## 5. The runtime: the machine around the program

The design is the pipeline's port (D 4): the console's RAM mapped at its addresses with the program's image in it,
the C compiled with the SH-4's sizes, a runtime in place of the hardware and the system ROM, an SH-4 interpreter for
what has no C.

### 5.1 The machine as numbers, in one place

Sizes, the image's base, the entry, the vector base, the stack the BIOS enters with: one file (`port/port.conf`,
read by the build and by `machine.h`), so that a second machine is a second file. Everything that assumed a
Dreamcast (16 MB of RAM, 8 MB of texture memory, 2 MB of sound RAM, the mirrors) was found by a wrong picture or a
fault, one at a time. The game's own addresses the runtime needs (where it waits for the frame's end, its mode
words) go in one header too (`game.h`).

### 5.2 The address space on a 32-bit ARM

The MiSTer's 32-bit ARM suits "the SH-4's sizes" better than x86-64: a pointer the game stores in a word is that
word. Three things do not fit as they are:

- **The kernel keeps the top gigabyte**, where the store queues (0xE0000000) and the SH-4's own registers
  (0xFF000000) are. They move to windows lower down. A constant address is moved by the build (a pass over the
  compiler's IR, which has to know an address from a number: 0xE0000000 is also -0x20000000 in arithmetic and a
  vertex control word in data: `doc/VR2_VARIANT.md` 15); an address that reaches C any other way is moved at the
  fault. Count the faults (`PND_FAULTS`): one sprite function alone took 70 to 80 a frame.
- **A NAOMI game's C reads and writes at address 0** (the BIOS ROM). The program is linked above the RAM
  (`ARM_IMAGE_BASE = 0x10000000`) and maps the ROM at 0, which needs root.
- **A branch in ARM state drops bit 1 of its target**: a call through a pointer to a game function at an address 2
  mod 4 faulted two bytes early. The fault handler reads the whole address from the register.

RAM is also at its mirrors (a NAOMI's at 0x2C000000, 0x4C000000 and 0x6C000000 besides): the C follows pointers the
interpreter folds.

### 5.3 A Dreamcast title, from a finished decomp's port

Build the port as published, for x86, in its own container, and run its attract mode headless with scripted keys
(`--keys FRAME:KEY,...`) before changing anything. Then the ARM build beside it: the address windows above, a small
stand-in for SDL (threads and clocks; the pad, the keyboard and the sound come later, chapters 10 and 11), the
SH-4's float rules through the FPSCR (round toward zero, denormals as zero). The runtime already stands in for the
boot ROM's calls, the disc's files (a folder), the memory card (files) and the sound chip.

The port's build reads more than the tree: what the decomp's `setup.sh` makes from the disc (the executable, `asm/`)
goes into tables the build keeps in `build/native/` (which arguments a function forwards, the stack words it reads).
Without them it still links a program, with one file failed and those tables empty, and says nothing. And its
`.env.sample` builds a widescreen picture, which is not what the core shows. So build once from a fresh copy of the
tree, by the written recipe alone, and compare the program with the one you run: ours was the same file only after
`setup.sh` and `PORT_WIDESCREEN=0` were in the recipe (D 9, 2026-12-19).

Expect the first ARM build to be slow, and not for the game's C: the Dreamcast Crazy Taxi ran its drive at 12 to 23
frames a second, the game's own C 3.7 ms of a 23 ms frame (D 4). The rest was the runtime's design for exact results
on x86. Chapter 9 is what to do about it.

### 5.4 A NAOMI title

What the board has that a Dreamcast does not (the arcade port's `naomi_rom.c`, `naomi_maple.c`, in
`tools/vr2/port_kit/`):

- **The ROM board**: its PIO and DMA registers reading the set's image, the G1 DMA (also into sound RAM: the music's
  streams come that way). The board's cipher is a stand-in in our port: the game deciphers 0x500 bytes and compares
  them with the ROM's header, and the model hands out the header.
- **The BIOS**: its ROM and its battery RAM at their addresses (the game copies a service block out of the ROM
  itself), and **the state it hands over**. Save it from Flycast at the game's entry (`flycast_entry.py`,
  `PND_ENTRY=<entry>`: system RAM, sound RAM, the registers) and start the port from that (D 7.6). The BIOS's own
  start is never run: the port begins at the game's entry.
- **Interrupts into the game's own handlers.** The BIOS's vector code jumps through a table the game's library
  fills; the runtime reads that table and runs the handler. The interpreter's saved state has to nest for it.
- **The Maple bus with a JVS bridge**: one I/O board with the cabinet's controls and the coin chute, and the serial
  EEPROM (chapter 11).

A day's work for the first title, "because nothing in the way was hard" (D 9): the interpreter lacked nothing the
program uses in 30 billion instructions.

### 5.5 The original first

Bring the game up with all of it interpreted. There is a picture the same day, every later step has a reference to
be compared with (the same build with `PORT_GAME_C=0`), and the mode changes' frame numbers and the deterministic
screens' pictures must stay the same, bit for bit, as C comes in. Then let the C in:

- **A table of every listed function** with what it is (the game's C, interpreted or translated, the runtime's) and
  what its C returns; interpreted code's calls go through it, C calls C directly.
- **Exclusion lists**, each entry with its reason: C the checker or a run found wrong; C whose callers leave out
  arguments the callee uses (written by a tool that follows each caller's code: 49 callers); C that differs from the
  original only in the floats' last places (chapter 8).
- **Why is this interpreted?** A profile of what still runs from the original, by function and with the reason
  (`SH4_PROF`, `SH4_WHY`): a third of the interpreted work was once functions that *have* C, kept out by a rule
  that was too wide.

### 5.6 What crosses between C and the original

Each of these was found by a fault, a wrong picture or the checker (the arcade port's notes have the list in full):

- a call from C hands the interpreter twelve integer words (the C calls with up to ten), since the C does not say
  how many the original takes; a function of variable arguments gets its last named argument on the stack, as the
  SDK's compiler passes it;
- a call made in the FPU's pair mode is never given to C; a call on the other register bank is (the matrix routines
  leave FPSCR.FR switched for long stretches);
- a function that takes a struct by value, or more than eight words, stays interpreted (one took 29 words; its C
  got four of them);
- a label inside assembly that the decomp gave C is not a function: it is entered with the assembly's values in
  whatever registers it has them in (D 5.3);
- hand-written code uses the store queues as registers, writing a word at one block's address and flushing at the
  next: the queues have to be modelled as the two buffers they are, not as memory at an address (D 5.4);
- the runtime hands the game pointers into its own memory (the pad's state): the interpreter has to read there too,
  or the game never sees a button;
- any address the runtime treats specially is listed in two places, the build's and the interpreter's: keep them
  the same (a sound driver's ready word that only one list had cost a wait of twenty million instructions).

### 5.7 Where another compiler gives other results

Proven C is the SDK's compiler's C. On clang, for ARM:

| what | the SDK's compiler, the SH-4 | clang, the ARM | what to do |
|---|---|---|---|
| bit-fields | laid out from the top bit | from the bottom | declare them last first for `__GNUC__`; look for every `: n;` (D 5.8) |
| a shift by a negative count | `shad` shifts the other way | undefined | write the two directions out (D 5.12) |
| an integer division by zero | the helpers return 0 | libgcc raises SIGFPE | `__aeabi_idiv0` and `__aeabi_ldiv0` of our own that return 0, count and keep the caller |
| a "void" function's leftover in r0 | whatever the code left | something else | retype the function when a caller uses it (D 7.9) |
| x x + y y + z z | made into FIPR, FMAC, FSRRA | products and sums | chapter 8 |
| floats moved a pair at a time | the singles in memory order | generated C had some the other way round | D 5.1 |

The division by zero ended a game after 18 minutes of play: nothing shorter had reached it (chapter 13).

### 5.8 Stand-ins

List every function the runtime replaces, once per title (`port/runtime/*.c`, the definitions that take a game
function's name). A stand-in is written for the thing behind it: an empty function in place of the library's
modifier-volume kernel was right for the port's own renderer, which drew no volumes, and left the course objects'
shadows missing on the core (D 5.2).

## 6. The PowerVR is the core

The port's software tile accelerator and its OpenGL renderer go; what the game gives the chip goes to the core as
it is (`doc/SPEC_VR2.md` sections 1 and 2). The runtime's part is one file (`pnd_vr2.c`; its head comment is the
reference) over Pinedra's device layer (`driver/src/dev.c`, copied into the runtime). That file, the overlay and the
stand-in for SDL are in `tools/vr2/port_kit/`, whose README lists what a runtime calls in them and what they need
from it.

The core says what it is: "PVR2" and a level at the start of its control block (`doc/SPEC_VR2.md` section 2, PV23),
where Pinedra's GL core says "PNDR" and its ES2 profile "PES2". The device layer looks before it writes anything, so
a port's program ends with one line on any other core, and the GL drivers refuse this one. A port that needs
something a later core added asks for the level (`dev_vr2_level`) and says in its message what is missing.

### 6.1 What is handed over, and when

- **Texture memory.** The console's 64-bit window is the core's own memory, mapped write-combined: the game's code,
  its DMAs and its store queues write textures straight where the core reads them. The descriptor says whether it is
  8 or 16 MB. What the game writes through the 32-bit path (the background plane, the region array's first tile) is
  put at its place in the same memory.
- **The command words, streamed.** At the list init the runtime sends the frame's packet with the registers the
  front end reads (fog, culling, the alpha reference) and a fill word; the game's parameters then go into the core's
  memory as the game writes them, and the core's front end takes them meanwhile, as the chip's does. Whole store
  queue blocks go straight there (the store queue's way to the tile accelerator, vertex by vertex, was 14 % of a
  city frame).
- **The render.** At STARTRENDER the registers the drawing reads (the background plane, the region array, the
  palette, the shadow scale), the fill word final, then the framebuffer, the frame's end and a fence.
- **The render's end.** The game's interrupts (the lists' ends, the render's end) are raised when the core has drawn
  the frame, not at a fixed time after STARTRENDER.
- **The vertical blank** comes from the core's scanout, not from a timer of the runtime's (unless
  `PND_VR2_FIELD=0`): the game's frames and the screen's then keep step.

One thing differs from the chip: a game that changes the fog between a frame's list init and its STARTRENDER has
that frame drawn with the earlier fog (4 frames of 5,400 in Crazy Taxi's attract mode, at scene changes).

### 6.2 The port's own renderer hid things

The pipeline's port draws through OpenGL: no modifier volumes, no fog, no mip levels, translucent polygons sorted
whole, the Gouraud bit ignored. Whatever it never drew, nobody has seen. On the core:

- the taxi's shadow lay turned and too far from the car: the matrix it was made with was wrong in the C (D 5.1);
- the course objects had no shadows: an empty stand-in (D 5.2);
- the people and cars were faceted: the port's model kernel in C left the Gouraud bit out of every header.

Each was the port's, and each was repaired in the port. When a picture is wrong, first ask the model: draw the
frame's dump (`PND_TADUMP`) with `tools/vr2/ta_frames.py`. The model wrong too means the words are wrong (the port,
or the decomp); the model right and the core wrong is the core's.

### 6.3 A live frame against the model

`PND_TADUMP=N PND_VR2_SHOT=N PND_TADUMP_DIR=DIR` saves frame N twice: what the chip would read, and what the core
drew. `tools/vr2/shot_check.py DIR/tadump_N.bin DIR/vr2shot_N.raw` has the model draw the first and compares:
every pixel the same is the result to expect, and the check to repeat after every change to the hand-over.

### 6.4 A frame that does not end

A watchdog in the runtime: a frame the core has not finished after 3 s has its parameters, registers and texture
memory read back from the core's memory and saved as a dump the simulation can run, with the core's state words
(`tools/vr2/dbg_words.py`), and the program ends. The core's hangs were found that way: a saved frame hung the
simulated core in the same state (`doc/VR2_RTL.md` section 11). After a hang the core has to be loaded again before
the game starts. Before believing one: has someone loaded another core under the game? The watchdog compares what
MiSTer's main program runs with what it ran at the start and says so instead (a "hang" of 2026-12-12 was that).

### 6.5 A render into a texture

The chip can draw a frame into texture memory instead of a framebuffer, and games use that for a still picture.
Virtua Tennis 2 draws its title once (the logo over a photograph, sixteen triangles) and for the next 290 frames
sends one polygon over the whole screen with that picture as its texture, the credit text on top. The core has no
such target (`doc/SPEC_VR2.md` section 7). A hand-over that leaves the render out leaves the texture empty: the
title was black for five seconds with the text alone. That was another author's port with a hand-over of its own,
written from these documents, which did not say what follows.

**How to tell.** The picture goes black or stale while small things on top are still drawn. The frame's dump
(section 6.3) has a polygon whose texture is in rows with the stride bit (TCW 26 and 25), larger than the screen
(1024 x 512 RGB565 there, drawn with u up to 0.625 and v up to 0.9375: 640 x 480), at an address where the texture
memory is all zero. And the game's frame before it has no frame of the core's.

**What the program does**, with the core as it is:

1. It sends the render as any frame, into a framebuffer of its own that no screen frame uses, with `FRAME_END`'s
   bit 17 set (`doc/SPEC_VR2.md` section 2): drawn, not shown.
2. It waits for that frame's fence and reads the 640 x 480 words from the framebuffer (bytes B, G, R, x).
3. It stores them in texture memory at the render's address (the chip's `FB_W_SOF1`; a port that stands in for the
   SDK's library has it from the library's texture surface) in the render's format (`FB_W_CTRL`'s packing, RGB565
   for the title) and row length (`FB_W_LINESTRIDE` times 8 bytes, 640 texels there), before the first frame that
   uses the texture goes out. A runtime that keeps texture memory on its side and sends the changed pages marks
   those pages.
4. In every frame's register block `TEXT_CONTROL`'s bits 4-0 hold the row length in units of 32 texels (20 for
   640). The polygon's TCW has the stride bit: with 0 there every row is read from the texture's first line, and
   the screen is vertical stripes.

**Tried** on the device with core 0.2.3 (2026-12-25), from that title's dumped frames and without its port. The
frame sent with bit 17 came out pixel for pixel as the same frame shown, and the screen kept the frame before (the
control block's word at 0x2038 names the framebuffer the scanout took, `doc/CORE.md` section 6). The polygon's
frame with the stored picture came out as the model draws it in all 307,200 pixels, and it is the title again,
every colour within 7 of 255 of the live frame's (RGB565's rounding). With `TEXT_CONTROL` 0 it is stripes on the
core and in the model alike.

**What it costs** is the program's time: 1.2 MB read, 307,200 pixels packed, 150 pages of 4 KB written, once for
each render. A title that renders into a texture in every frame pays that in every frame, and waits for the
render's fence before it sends the frame that uses it.

The kit's runtime does not do steps 2 to 4 yet. In the streamed path it sends such a render not shown into its
fourth framebuffer and counts it ("renders to a texture skipped" in the statistics); with `PND_VR2_STREAM=0` it
does not send it. Neither of the kit's two titles has rendered into a texture in a logged run (the count stayed 0).

## 7. Checking against the original

The methods, from the cheapest. Each finds what the ones before it cannot.

| | method | needs | finds |
|---|---|---|---|
| 7.1 | frames from Flycast through the model (`fc_check.py`) | Flycast, the title | what the core lacks for this title, before any port |
| 7.2 | a live frame against the model (`shot_check.py`) | the port on the device | a fault of the hand-over or the core, to the pixel |
| 7.3 | the build without C as the reference | the port | C that changes a mode change's frame or a deterministic screen |
| 7.4 | the original beside the C, call by call (`PORT_CHECK`) | the port | C that is wrong on a state the game reaches |
| 7.5 | one call in the decomp's simulator | the decomp's tools | which of two sides is right (the referee) |
| 7.6 | a check mode for every fast path | the fast path | a host version that is not the original's bits |
| 7.7 | the reference build and a state log | the port, patience | behaviour that drifts over thousands of frames |

### 7.3 The build without C

Every 20th frame of the advisory screen, the logo and the title: the same pictures bit for bit with the C as without
(43 of 43 for the arcade port), and the mode changes at the same frames. Scenes with timing in them are not
comparable this way (7.7).

### 7.4 The original beside the C

`tools/decomp/port_check` (D 6.3). With `PORT_CHECK=N` the game's main runs interpreted, and the first N calls of
every function that has C are run twice: the C in a forked child on a copy of RAM, the original's bytes in the
parent; the result, XMTRX and all of RAM are compared. It needs no SDK and no test cases, and it tests what ships,
on states the game reaches. Run it over the attract mode and over a scripted game.

- Sort what it reports into three kinds: only the game's code in the call (look at each), the runtime or a device in
  the call (expected where the runtime stands in), only the returned value (nearly always a function that returns
  nothing).
- A function that reads a timer or a display register differs in every run and is not a fault: the forked copy
  reads at another moment.
- What it does not see: functions nothing interpreted calls, functions the scenes never reach (more than two thirds
  of the Dreamcast game's in the attract mode and a short game), and anything that is only wrong on another
  processor's floats.

First results on the Dreamcast port: of some 890 functions compared, two were wrong in what they do and one more
was known; the two were both outside what the pipeline's proof can see.

### 7.5 The referee

The check compares the port's C with the port's interpreter, and the interpreter is the younger of the two. A
difference of the first kind is taken to the decomp's own simulator: save RAM and the registers before the call
(`PORT_CHECK_SAVE=<function>`) and run the call there (`check_repro.py`). For a drawing function, wrap it in the
port, record the store-queue blocks it sent, and replay both sides' queue writes as queues (D 6.1).

### 7.6 A check mode for every fast path

Every host version of a game function, every native piece of the kernel and every worker thread was built with
three things: a switch back to the old way, a mode that runs both on the same state and compares (in a forked child
where the function has side effects), and a count in the statistics. Examples: `PND_NL_CHECK=1` (the matrix
functions, every call), `PND_NL_TEST=N` (N random states a function in eight float modes), `PND_NATIVE_KERNEL=check`
(every kernel call, and whole objects), a bench on recorded calls for timing (`kbench`). Run the check on the
device as well: NEON and the VFP are not the x86 build's floats.

The first run of such a check found, at once, that the game rewrites some models' data between two draws.

### 7.7 Behaviour that drifts

The arcade attract mode's demo drive is a replay of recorded controls with nothing correcting its course. Ours drove
into a wall and never reached the bank, and so does Flycast's (chapter 8.3). Found like this:

1. **A reference that is right.** A build that runs every game function from the original code (translated) with the
   float library's console build drove exactly like two recordings of real cabinets.
2. **A state log.** Each frame: the frame number, the V-blanks, the game's random seeds, a hash of the car's record
   (`PND_RNG_LOG`). Two runs are compared state for state, allowing a shift of a few frames.
3. **Bisection.** The C build leaves the reference at some frame; halve the set of functions that run as C
   (`PORT_EXCLUDE`) until one function is left. The first bisection named one function in 1,813 (an inner product
   the original computes with FIPR); a second, over the functions with FMAC, showed the rest (chapter 8.1).

**Traps of whole-run comparisons:**

- **Frames past the loading depend on how many V-blanks the loading took.** The first run after a build (cold
  caches) differs from the next. A single run proves nothing either way; pair frames by a counter of the game's own,
  not by the frame number, and compare the command words through the model rather than screenshots.
- **A frame rate without a picture is nothing.** A switch that made every transform garbage had the game cull all
  its models, and the city "ran" at 60 with nothing in it.
- **A short drive misses the scenes a player reaches.** The busiest scene of the attract loop comes at frames 8,700
  to 9,400; the scripted drives ended before it. A player's session with statistics every second found it.

## 8. Floats: where the console's bits matter

### 8.1 Three kinds of float

The SH-4 computes FIPR, FTRV, FSCA and FSRRA with approximating hardware, FMAC rounds once, and the game runs with
rounding toward zero and denormals as zero. A port has three results to choose from (D 5.6):

- **the console's bits**: the port's float library built for them (`SA_NUMERIC = console`), in integers;
- **the same bits, faster**: FIPR and FTRV in the VFP's doubles under the game's own FPSCR are exactly the
  library's rule (232 against 759 ns an FTRV, 118 against 402 ns a FIPR; compared bit for bit over 60 million
  cases: *DC log*, `fipr_test.c`). NEON cannot round toward zero: a NEON version keeps the arithmetic itself one
  VFP instruction a lane and vectorises the loads, tests and stores;
- **the host's single precision**: not the same bits.

And the C has a fourth where the SDK's compiler made one instruction of a source expression: three products summed
where the original is a FIPR, a product and a sum where it is one FMAC (256 units of the last place apart where the
terms nearly cancel), 1 / sqrtf where it is FSRRA (D 5.9). Proven C, and the strictest tier of it, is not the
console's bits on another compiler. The operand order matters too: FIPR FVm,FVn is the library's fipr(FVn, FVm).

### 8.2 Where they matter

- **What only goes to the screen** (the model kernel's transforms and lighting, the matrix functions called from
  drawing code): the host's floats. A last bit of a vertex is not seen.
- **What the player corrects**: while a game is played, the host's floats everywhere. The player closes the loop.
- **What nothing corrects**: a replay of recorded controls, anything deterministic that is compared with a
  cabinet. There the car's state needs the console's bits, in every function that computes it.

The arcade port decides by site: the kernel always fast, the matrix library by its caller (the return address
looked up; each of 18 drawing callers proven one by one not to change a car state), everything fast while the
game's mode word says a game is being played.

### 8.3 What the console's bits cost, and the way round

Computing them cost a busy frame of the attract mode 3 to 5 ms even after the choices above: the tram street ran at
38.6 frames a second. The way round is not to compute them on the device at all: the reference build records the
taxi's and the camera's state for every replay frame once (11.9 MB), and the port copies them back at each replay
frame's end and where the frame first draws the taxi. The attract mode then runs on the host's floats at 59.9
frames a second with the reference's taxi in every replay frame. Copy only at a moment the game is not using the
state: the camera's, copied in the middle of the drawing, sent the rest of the frame through another camera.

Flycast fails this demo drive (we ran it; its issue 644 says the same of other emulators and blames FIPR and FTRV).
The port does not, because the original's code can be run beside the C and the two compared.

## 9. Speed on the Cortex-A9

### 9.1 Measure first, and measure the right thing

- **A frame's budget is 16.7 ms, and a V-blank is lost from about 15 ms of the game thread's work**: after the work
  come the lists' ends, a DMA, the render's start, each a link of a chain.
- **The CPU side alone.** `PND_VR2_EARLY=1` raises the render's end at STARTRENDER, and `PND_VR2_SKIP=1` does not
  send a frame the core has no buffer for. Without the second, the drives called "CPU only" still waited for the
  core's buffers, and the tables made until then were partly of the core's speed (*DC log*, 2026-12-08).
- **Per frame, not per second.** A line a statistics window that says what the lost V-blanks went to (the core
  still drawing, the work over the limit, other), the work's mean and 99th percentile, the frames over a limit. The
  slow windows of a play log are single frames, not a high mean.
- **A profile of the work only.** The game waits for the flip by calling an empty callback in a loop, so its thread
  is always busy: the profiler has to know the wait from the work (`PND_PROF`, `prof_work.py`). Per-thread CPU time
  from `/proc`; the cache misses from `perf_event_open` per thread.
- **The same drive every time.** Record a player's session once (`PND_INPUT_REC`) and replay it for every
  comparison (`PND_INPUT_PLAY`): a replay tracks a 13-minute session within a millisecond a window, and two runs of
  one binary differ by about 0.03 ms a frame. The Dreamcast game steps its logic by elapsed time: compare the same
  stretches of the game's time, not of the frame count.

### 9.2 What the first profiles named

In the order they fell. The first column is what it cost when found.

| cost | what it was | what replaced it |
|---|---|---|
| 3.8 ms | calls made through a memory fault (900 a frame, 4 us each) | calls through the function table; names at function addresses linked |
| 3.7 ms | FIPR, FTRV, FSCA in integers | chapter 8.1 |
| 5 ms | the software tile accelerator parsing every vertex | the core takes the words (0.5 to 0.7 ms to write them) |
| 2.7 ms | the interrupt and timer model: a 4 kHz tick by signal | a tick only when something is due; the game thread takes its own ticks where it waits; held-back interrupts without the signal mask |
| 14 % of a frame | a call a vertex from the store queue to the core | whole blocks into the core's memory |
| 9 % of a frame | hand-overs between C and translated code | the matrix functions in host C on XMTRX where it lies; fewer crossings |
| 70 to 80 faults a frame | console addresses above 3 GB, fixed up at a fault | constant ones moved by the build |
| 177 of one function's 262 accesses | every load and store of the game's C volatile | a function's own stack frame not volatile |
| 20 ms in one frame of 145 | a route search called 585 times in a frame | its answers kept while the inputs are what they were |
| 1 ms | a scan taking a square root a point, 20,000 a frame | sums of squares compared first; a prefetch |
| 85 to 110 ms at a scene switch | the sound packs' hand-over spinning on the sound CPU, name look-ups, a library's free-list walks | the sound CPU given turns in the wait; names kept; the data read once into the page cache by a thread |

The matrix functions are the type of a whole class: generated C that is right and slow (it stores the whole matrix
to memory and loads it back for every two elements changed), with a host version that writes the same words with
the same bits.

### 9.3 What did not pay

So that nobody tries again without a new reason: the game's C at `-O2` (no change); the translated functions as
Thumb-2 (the text a fifth smaller, 1 % of a frame); a NEON transform that rounds to nearest (0.13 ms, and other
bits); a worker thread that takes over a whole kernel with the list pointers' page protected meanwhile (an
`mprotect` is 40 us: slower than without); a worker that copies every model before computing it (the copy costs
what the sums cost: the kernel waits for memory); store queue words written lazily (nothing); the write pass on the
worker (faster on average, 63 ms spikes); `mlockall` (more than the MiSTer's memory: the kernel ended the program);
`posix_fadvise` to warm the page cache (of a large file it read the beginning).

On the A9 itself: plain-C float code is 0.6 to 0.8 us a vertex; the game thread runs 0.47 instructions a cycle and
waits on the instruction cache 18 % and on the data cache 15 % of its cycles; a clock read is a system call, so
nothing a vertex or a parameter may be timed; a vertex is a cache line read once a frame.

### 9.4 Assembly: find the boundary first

The library's model kernel is hand-written assembly whose routines pass values to each other in registers by their
own conventions. Replaced one routine at a time, each native routine has to leave every register, the store queues
and the instruction count as the original does, and that bookkeeping costs most of what native code wins (37 % of
the instructions made native: 0.6 ms of 22). One level up there is a clean boundary: compiled C enters the whole
kernel through one function a drawn object, and from there only memory, the command words and the return value can
be seen (D 5.13). Written in plain C at that boundary, kind of object by kind, with a first walk that writes
nothing and decides whether the object is one the C knows (else the original runs), the city went from 22 to 12.8 ms
a frame.

**Before writing native code for assembly, find where compiled code calls in.** Count the calls into the range by
target and return address first.

### 9.5 The second core

The MiSTer has two cores, and the second is not free: MiSTer's main program runs on it and never sleeps.

- **The game thread alone on core 0**, at a real-time priority, asleep in short naps through the flip's wait
  (`PND_GAME_RT=3 PND_WAIT_NAP=100`).
- **A worker on core 1 for the vertex loops**, real-time below the game thread. It pays only when the game thread
  does not have to touch the vertices at all: the game thread takes each run's place in the core's memory in order
  and goes on, the worker reads the model data itself, four vertices at a time in NEON lanes. STARTRENDER, a list
  init and the DMAs wait for it.
- **Do not spin at a real-time priority.** A worker that waited awake for 150 us at a priority above the sound
  thread's starved the sound. Do not wake a sleeping thread for every piece either: a `sem_post` a run was 4.5 % of
  the game thread.
- **The fair class does not reach core 1.** The kernel moves a waiting fair-class thread to an idle core, and core
  1 never is. A thread that must run when it wants to (the sound) is real-time, below the game thread; it is then
  moved at once to whichever core runs something lower.
- **A ticker thread that polls costs a fifth of core 1.** It sleeps to its next deadline (the V-blank lines, the
  sound clock, a held-back interrupt), and the flip's wait polls for the render's end on every nap.
- **Make the other threads before the game thread is alone on its core.** A thread takes its maker's core and
  priority. The ticker, made by a game thread already pinned to core 0 at a real-time priority, was born there at
  that priority; its first line moves it to core 1, but it ran that line only once the game thread slept. A start
  whose first wait is a spin for an interrupt never sleeps and never gets one, because the ticker brings them: a
  black screen for good, the game thread at 100 % and the ticker runnable with no time used (`/proc/PID/task/*/stat`
  shows both; allowing the ticker onto core 1 by hand brought that start to life). It stayed hidden for a week
  because opening the device, with its sleeps, came after the ticker's making; the start animation moved the
  opening ahead of it. Such a thread is made with its own core and priority in its attributes, and before the
  pinning. The fault is rare (none in 25 starts of the program that had it), so the fix is checked by making the
  case on purpose: `PND_TICKER_TEST=old` makes the ticker the old way and keeps the game thread busy for two seconds
  ("the ticker ran 0 times"), `PND_TICKER_TEST=1` does the same with the ticker as it is made now (thousands).

### 9.6 Memory

The MiSTer has 491 MB and its `/tmp` is RAM. 211 MB of saved frames there left the page cache too little for the
game's 107 MB of files, so a scene's files came from the card again. Keep dumps off the device or delete them at
once; write logs small.

## 10. Sound

The port emulates the sound chip with its ARM7 running the game's own driver, mixes at 44.1 kHz on a thread of its
own, and on the MiSTer writes to `/dev/MrAudio` (48 kHz; it never blocks and tells how much is still queued).

- **The resampler holds a queue of about 60 ms**, its step nudged by at most 0.1 % for the two clocks' difference.
  More than 120 ms queued (after the start's loading, or a stall) is dropped down to 70 ms, reading the queue again
  after 25 ms: a drop that looked again only a quarter second later emptied the queue every time.
- **A thread that fell behind does not make it up.** The mix was counted from the thread's start, so a thread that
  got less processor than the sound needs was 114 seconds behind after an hour and worked that off in bursts. More
  than 50 ms late, it counts from where it is: a gap stays the gap it was.
- **The queue has to be filled again.** A thread that makes sound by the clock never replaces what a stall or a
  dropped backlog took: a game started from Pinedra Collection stood at 30 ms instead of 60, and busy scenes had
  gaps. The kit's `sdl_shim.c` says how many blocks are wanted beyond the clock's (`pnd_sound_refill`), and the
  sound thread moves its start back by a block for each: 57 ms steady, full again seconds after five stops of
  100 ms.
- **Most of the sound thread is the ARM7, and most of that the driver looking at empty slots.** A count of the
  ARM7's program counter put 60 % of its instructions in three scans; those iterations run as C, the instructions
  still counted against the sample. The NAOMI driver has the same scans with other entry sizes. Compare addresses
  within sound RAM: after a missed reset the driver ran at a mirror, and the C was never taken.
- **The chip's status has to be what the driver expects.** The arcade game lost its music after 24 seconds and its
  effects one by one: the driver frees a channel by the envelope state and level in the channel's status word and
  by the play position returning to 0 at a one-shot sample's end; the model reported neither, so channels leaked
  until none was free. Flycast's sound generator is the reference for these fields. A probe that prints each
  channel's level every two seconds (`PND_AICA_STATS`) shows it at once.
- **The chip has an effects DSP, and a title may make its main sound with it.** The Dreamcast Crazy Taxi plays the
  engine's sample almost silently and sends it to the DSP, whose program (86 steps) drives it through twelve gain
  stages into the limit and filters it. Without a DSP the car had no engine, and a player missed it. Look for a
  program at MPRO (0x3400) while the game plays, not at its start; the arcade version loads none. The Dreamcast
  port's `aica_dsp.h` runs any program, and `dspgen.c` turns one into C: step by step it cost 27 % of a core, as C 7 %.
  **Flycast has its DSP off by default** (`aica.DSPEnabled`) and lacks the same engine: a comparison with it called
  our fault the original's mix. Turn it on, and where an ear or a video of the console disagrees with an emulator,
  look again.
- **Music.** The Dreamcast title's ADX player read a whole song on the game thread when it started (29 ms): 64 KB
  first, the rest while it plays. The arcade title streams its music from the ROM board by G1 DMA into rings in
  sound RAM: the DMA has to be delivered there.
- **Listen in a game, not in the attract mode.** The title screen sounded right while the game's busy streets had
  gaps: the sound thread's share of a core grows with the channels in use.

Measuring: `/dev/MrAudio`'s `len:` read a hundred times a second; each thread's CPU time and the core it ran on.
One reader at a time: two readers tear each other's answers.

## 11. Input, and what the machine keeps

- **The pad and the keyboard come from the core's input ring** (the control block; `doc/CORE.md` section 6): key
  events, joystick 0's buttons, its sticks. MiSTer's main program presses the d-pad too while the left stick is past
  its threshold: a d-pad direction the stick points to is the stick's alone. L2 and R2 are buttons on MiSTer's pads,
  so triggers are all or nothing.
- **The buttons can carry the game's own names in MiSTer's button dialog** (OSD, Define buttons), from Pinedra
  Collection 0.54.0. The title's folder in Collection's repository gets a file `buttons.txt`: Pinedra's button, then
  the game's name for it, one a line, `-` for a button the game does not use. The buttons are the ring's twelve,
  bits 4 to 15: A B X Y L R Select Start L2 R2 L3 R3. Nothing changes in the core or in the port: the buttons keep
  their places, and a controller map a player saved stays valid. It is for a title that gets its pad through the
  core, as the kit's SDL stand-in does. A program that reads `/dev/input` itself never sees the dialog's mapping, so
  its buttons must not be named. The file's rules, and what Collection does with the menu entry, are in Collection's
  `ports/README.md`, "The buttons' names".
- **A port's own options and actions in MiSTer's OSD**, from core 0.3.0 (level 3) and Pinedra Collection 0.55.0: a
  page of settings a player reaches with the menu button, with no main program of the port's own. The title's
  folder in Collection's repository gets a file `osd.txt`, a line for each: `detail = Detail: Low, Medium, High` an
  option, `coin = Insert coin` an action, `-` a separator, `[Sound]` a page that the lines after it stand on. Right
  before the start script, Collection's daemon puts the lines into the core's menu (under "Quit to Pinedra
  Collection") and gives the script what the player has chosen: `PND_OSD_DETAIL=1`, and two variables by which the
  kit finds the lines. The port asks while it runs, about once a frame, with the kit's `pnd_osd.c`:
  `pnd_osd_value("detail")` is the choice now, counted from 0, and `pnd_osd_pressed("coin")` is 1 once for each time
  the action was chosen. Both say -1 where no such line was put, on an older core or at a start without the file:
  the port then goes by its own default, so the same program runs on every core. MiSTer keeps the choices under
  the title's name when the player picks "Save settings". A title has 786 characters of menu text and 38 bits (an
  option takes as many as its choices need, an action one); the tool that writes the lines says when a file is
  past either. The file's rules are in Collection's `ports/README.md`, "A title's own lines in the OSD"; what the
  core does with the text is in `doc/CORE.md` section 6, "A program's own OSD lines". A port started without
  Collection calls the tool itself, with the core's own lines from the core's release (`osd_rest.txt`), which
  leave it 42 characters unless it drops lines of the Video page it does not need.
- **A Dreamcast title** gets a controller in port A on the Maple bus, and the memory card as files in a folder that
  stays (`--vmu DIR`).
- **A NAOMI title** gets one JVS I/O board behind the Maple bridge: the switches (start, service, test, the
  cabinet's own buttons), the coin chute with its counter, the analog channels (Crazy Taxi: the wheel, the
  accelerator, the brake). The EEPROM and the BIOS's battery RAM are files the program writes; a blank EEPROM starts
  the game in coin mode, so a coin has to be a button.
- **Scripted keys with a duration** (`--keys 1000:C,1100:S,1700:Gx1500`) for every headless run, and **a player's
  moves recorded by frame** (`PND_INPUT_REC`, `PND_INPUT_PLAY`) for everything that has to be the same drive twice.
  The start script on the device records every session: a player's own sessions became the benchmark and found
  what the scripts did not.

## 12. The picture: fields, screens, the overlay

- **Fields.** A frame drawn as one field of 240 lines costs the core 0.6 to 0.7 of a whole frame (the arcade attract
  mode: 5.3 against 7.9 ms). On a 480i screen that is no loss at all: the screen shows a field at a time.
  `doc/SPEC_VR2.md` section 6.13; the runtime says in the frame's descriptor which field begins on the screen.
- **The default** (`PND_VR2_SHOW=auto`): fields while the analog output is interlaced, whole frames otherwise,
  looked at for every frame, so a change at the OSD takes effect while the game runs. On a progressive screen fields
  would have to be shown as bob (softer) or weave; `weave`, `bob`, `field` and `whole` can be asked for by name, also
  while the program runs (a word in `/tmp/pnd_vr2_show`).
- **Do not hold the analog output's mode from the program** unless asked: the OSD's setting is the player's. Forcing
  15 kHz from a test (`PND_VR2_FIELD=2`) sends 15 kHz to whatever is connected.
- **Take no cue from a mode your own choice changes.** With the OSD's "15 kHz lines" on Auto the scanout interlaces
  only while the framebuffer has more than 240 lines. Until runtime 0.1.6 a field had a framebuffer of 240 lines of
  its own, so the default above, on a screen led by the scanout (the OSD's "VSync follows: Analog video", or no
  HDMI screen connected), went: a whole frame, the screen 480i, a field, the screen 240p, a whole frame, a change
  with every field. A player's CRT showed it as a picture that jumps (2026-12-21); nobody here had seen it, because
  with an HDMI screen leading the fields go into one framebuffer of 480 rows. Now every field does: its own lines
  of a framebuffer of 480 rows (4096 bytes a row, `SET_FB`'s address bits 0 and 1), one of three by turns, which the
  screens read from the field's nearest line. They are handed 480 lines whatever is drawn, and a field that lands
  on the other field's lines is still that picture. Measured with the scanout's word at +0x2038, which says for
  every field whether it was interlaced: 91 of 180 fields in 3 s before, all of them after.
- **A frame's size before its parameters.** The core takes the scissor and the tile rows for a frame's triangles at
  `VR2_TA_FRAME`, the frame's start, from the framebuffer's size as it stands. A runtime that streams the
  parameters and sends `SET_FB` only at the frame's end draws every frame with the size of the frame before. Where
  all frames have one size nothing shows. A whole frame behind a field had its polygons end at line 240 with the
  background plane whole, and was drawn over seven tile rows its own lists never filled: what older frames had left
  there stopped the core as soon as a 3D scene began. `SET_FB` goes out at both ends now (the end's names the
  framebuffer once it is known whether the frame is a render into a texture). To see this class of fault without
  the screen that makes it: change the show mode between `whole` and `field` through the runtime's file while the
  game runs. The program before the change stopped after four changes each way, the one after ran through 101.
- **The overlay** (`pnd_hud.c`; `PND_HUD=1`, Alt+Print Screen toggles it): frame rate, frame time, the game thread's
  and the core's milliseconds, a graph of the last 64 frames, in the look of the GL driver's. It is drawn by the
  core like the game's own picture: a translucent sprite list appended to the frame's command words at STARTRENDER,
  its font uploaded into texture memory. That needs 128 KB the game leaves free: look for an area that is zero in
  every captured frame, upload only if it is all zero, and check a sum of it now and then (if the game has taken the
  area, the overlay stops rather than draw over a texture). 0.1 to 0.2 ms a frame.
- **The OSD's Video page.** The analog picture's position and the flicker filter are the core's own business: it
  takes them from the OSD. The picture's width ("CRT visible area": narrower on a CRT with all 640 pixels kept, by a
  faster video clock) a core of level 1 takes only from a word of its control block, so `pnd_vr2.c` keeps that
  word as the OSD has it, looking twice a second (`doc/VR2_RTL.md` section 20). A word someone else wrote (Pinedra
  Collection's daemon for its titles) is left alone. `PND_VR2_OSD=0`: not at all. A core of level 2 on (core 0.2.0)
  reads the option itself, and there the runtime leaves the word alone (runtime 0.1.4).
- **A turned monitor (tate).** Nothing in the core or behind it turns a picture. A game made for a turned monitor
  draws its own picture turned, as on the machine, so on a turned screen it is right with nothing done. What the
  runtime draws itself has to be told: the start animation takes `pnd_splash_turn(90)` (section 12.2), and the
  overlay is still upright only. MiSTer's own menu is upright only too on this core: with `osd_rotate` set in
  MiSTer.ini it lies on its side for the player (`doc/FRAMEWORK_INTERFACE.md` section 31). Turning a game's picture for a screen that stands upright is not there; its place
  would be the runtime, on the corners before they go to the core (the upright picture is then 360 pixels wide),
  not the core.
- **The start animation** (`pnd_splash.c`, section 12.2): four seconds of the SPEC VR2 mark before the game's code
  runs, at the first start after a core was loaded.

### 12.1 A question of honour

A field is half the lines, and the core draws it in about two thirds of a whole frame's time: the arcade attract
mode's 7.9 ms a frame become 5.3. A third of the core's work gone, for one bit in the frame's descriptor. It is the
cheapest third in this manual, and that is exactly what is wrong with it.

**A title is at full speed when it holds 60 frames a second in whole frames, at 480p.** The runtime draws whole
frames unless the analog output is interlaced, every frame rate of the arcade port in this manual is whole frames'
unless it says fields, and no port is called done on the strength of its fields. 480i is a present for the player
with a 15 kHz CRT, who gets the same game with a third of the core's time to spare. It is not a place for a slow
frame to hide.

**The machines themselves were 480p machines.** A NAOMI is a 31 kHz board: it puts out 640 x 480 progressive, the
NAOMI Universal cabinet came with a 29-inch 31 kHz monitor, and a ROM's header names the monitor its game expects
(the arcade Crazy Taxi's: 31 kHz, D 7.1). A switch on the board turns it down to 15 kHz for the operator whose
cabinet had only a standard-resolution monitor: the poor man's version. The Dreamcast
reached most living rooms through a TV's 480i, but Sega sold a VGA box for it (HKT-8100) that shows 480p on a
monitor; a disc says in its IP.BIN whether the game supports it, and most do. And at 15 kHz neither machine did
less work: a game still drew its 640 x 480 frames, and the screen showed every other line of each. Drawing only a
field is this core's own shortcut (SPEC VR2 PV19), which the original never had. Both our ports tell the game it
has the good screen, too: the Dreamcast port's runtime answers the cable question with "VGA", the arcade port's
bridge answers the monitor question with "31 kHz". So a port tuned for 480i is tuned for the screen that was
second best in 1999.

We know the temptation, because we gave in to it. On 2026-12-08 the Dreamcast drive ran at 45.5 frames a second
whole and at 59.7 as fields, and for two days our 60 frames a second were fields. Then the core earned the
difference the honest way (a renderer with a fifth fewer clocks a frame, and a faster clock, 133 MHz), and whole
frames have been the measure since.

Developers who optimize only for 480i will be made fun of. Not unkindly, but steadily, and with their own frame-time
graphs. The customary forms:

- being asked where the other 240 lines went;
- having their "60 fps" read out with the asterisk pronounced;
- being handed an HDMI cable in front of company: on a progressive screen the frames are whole again, and so is the
  bill.

So: optimize for 480p, enjoy 480i, and write a frame rate measured in fields as what it is ("59.7 fps, fields").

### 12.2 The start animation

A title on this core starts with the SPEC VR2 mark, as Pinedra's GL games start with Pinedra's logo: the plate
opens, four pens draw the P, the name is revealed, the 2 slides in, the P turns once as a wireframe slab and locks,
the plate closes; in the margin the core (`vr2` and its version), its clock and the runtime's version. There is
no driver here to play it, so it is the runtime's: `pnd_splash()`
(`tools/vr2/port_kit/port/runtime/pnd_splash.c`), one call in the runner after the machine's memory is mapped and
before the game's image is loaded. The core draws it. What that took is worth keeping for anything else a runtime
wants to draw itself:

- **Draw through the game's own path.** The animation sets the chip's registers, the background plane and the
  region array's first tile as a game's Kamui does, sends its parameters through `pnd_vr2_list_init`, `pnd_vr2_ta`
  and `pnd_vr2_render`, and puts everything back as it was (the registers, the object area's words, the 132 KB of
  texture memory it borrowed for the font). So fields, whole frames and the screen's choice are the game's without
  a line for them. `pnd_vr2_hold(1)` keeps the render's end interrupts from being raised into a game that has not
  started; at the release the frames are counted as ended and the statistics are what they were.
- **One translucent list in the order sent** (ISP_FEED_CFG bit 0) is a painter: no depths to think about, and
  nothing lies in the same plane as an opaque surface it would have to win a depth test against.
- **The chip smooths no edges, so a shape brings its own.** Each corner of an outline is moved half a pixel in for
  the solid part and half a pixel out, and a strip between the two has the shape's alpha inside and none outside:
  Gouraud shading does the rest. A line is the same thing along its two sides. A letter is cut into triangles on its
  own corners *as moved in*: cut on the artwork's corners, three corners nearly in a line gave a thin triangle that
  turned over when they moved, and a half-transparent 2 showed its seams.
- **A reveal is a cut, not a cover**: polygons are clipped at the reveal's edge with their colours, so it works
  over anything.
- **Look at it three ways.** `tools/vr2/splash/view.sh OUT` draws every frame on a desk and makes a film of them
  with the recording (shape, motion, timing; a second for the lot); `view.sh OUT --model 2.9,3.2` has the model draw
  chosen moments, which is the core's picture to the bit, and the same dumps go through `sim/vr2_core`;
  `PND_SPLASH_AT=2.9` holds that moment on the MiSTer for three seconds, long enough to read the framebuffer.
- **The sound** is written to `/dev/MrAudio` a tenth of a second ahead of the picture's clock, from the loop that
  draws: no thread. The recording is in the program as 4-bit ADPCM (72 KB for three seconds).
- **A title on a turned monitor says so**: `pnd_splash_turn(90)` before `pnd_splash()` when its picture is drawn
  turned a quarter clockwise (the picture's top at the screen's right edge; a monitor turned a quarter
  counter-clockwise shows it upright), `270` for the other way, `180` for upside down. The port knows it from its
  game (a NAOMI board keeps the monitor's way in its system settings; a Dreamcast title has its own option);
  `PND_SPLASH_TURN=degrees` says it from outside and wins. The animation is laid out for a screen 480 wide and 640
  high, its three lines under the plate, and each corner is turned as the last step before it is written. A quarter
  turn takes pixel centres to pixel centres, so nothing is resampled: turned back, the plate is the upright
  picture's but for a rounding step in a few pixels of 160,000 (`view --turn 90` shows it on a desk).
- **The artwork is a file** (`tools/vr2/splash/spec_vr2_logo.svg`; `art.py` makes the runtime's table from it,
  `sound.py` the sound's from the recording). A fork that ships its own builds replaces it.

`PND_SPLASH=0` never, `=1` at every start; otherwise once after a core load (the time of `/tmp/CORENAME`), and not
with `splash=0` in Pinedra Collection's settings, whose Start animation switch therefore covers these titles too.
`PND_SPLASH_SOUND=0` (or `splash_sound=0` there, or `PND_SOUND=0`) leaves the sound out. `PND_SPLASH_TURN=90`, `180`
or `270` turns it for a turned monitor. A button ends it.

## 13. On the MiSTer: running it, long sessions

- **Start** from a shell or a start script outside MiSTer's Scripts folder, as root, with the VR2 core loaded:
  `PND_VR2=1 PND_WAIT_NAP=100 PND_GAME_RT=3 PND_STATS=600 ./<program> --data data --headless`. The data folder is
  made by a tool from the user's own files (`naomi_data.py ROMS_DIR STATE_DIR`: the board's image, the BIOS ROM, the
  entry state).
- **A start script loads the core itself and checks that it came up.** Cores built before 2026-12-19 now and
  then came up dead after a load (the core's PLL without lock, `doc/VR2_RTL.md` section 16; the next load worked),
  and a script cannot know which core a card holds. The tag shows both that and a wrong core in one read: clear
  the word at 0x31000010, load the core, wait, and read "PVR2" there (0x32525650), or load again.
- **A picture that is wrong on one board or at one clock: the core's self-test first.** `tools/vr2/selftest.py`
  with its packed frames (`tools/vr2/selftest_pack.py`) draws eighteen synthetic frames on the device and compares
  every pixel with the specification's picture, at the clock the OSD has or at all four (`--core`). It needs no
  title and no program, so it tells a board or a build that does not hold a clock from a port's fault in a few
  seconds (`doc/VR2_RTL.md` section 17).
- **The program ends when its core goes away.** Another core loaded under a running game left it waiting for a
  render's end or a vertical blank that never came, a processor busy and the ARM at its raised clock, until someone
  stopped it. The runtime's watchdog now asks once a second whether MiSTer's main program still runs the core the
  program started on (`pnd_vr2_watch`: main's command line names the core's file) and ends the program when it does
  not. This is also how a title started from Pinedra Collection is ended: by its core being replaced.
- **... and when its core stops answering**, which is another end with another status. The same watchdog ends the
  program when the core has had a frame for 3 s: status 6 and a last line for the player, where "my core is gone"
  is 3. Until runtime 0.1.5 both were 3, so Collection's daemon took a core that had stopped for a core that was
  replaced and showed nothing (2026-12-21, read in the code after two players' reports; no core was seen to stop
  on a device). The frame is saved for the bench only when `PND_TADUMP_DIR` is set: the file holds the game's
  textures, 9 or 17 MB, and until then every such end left one in the program's folder on a player's card.
  A core that never started is a third end (runtime 0.1.6): the device layer finds no tag, or, behind the tag of the
  load before, a core that does not take the session's first word, and ends the program with status 7 and the
  line "The graphics core did not start. Start the game again." Until then that was status 1 and a line about an
  epoch.
  `PND_VR2_STOP_TEST=N` takes the core as stopped from the Nth frame on, to see that end without a core that stops:
  with it both Crazy Taxi programs ended with 6 on the MiSTer and Collection's error screen showed the line as the
  log's last. A watchdog needs such a switch: the Dreamcast program had the check for a core that is gone and not
  the one for a core that stops, and nothing had shown it, because its core never stopped.
- **Stop** with SIGTERM: the program then writes its reports (the profile, the counts, the divisions by zero with
  their caller).
- **Keep every binary** under a number (the game's name and `-arm42`), so that a report can be mapped with its own symbols
  (`llvm-addr2line`) and two builds can be compared on the same card in one sitting.
- **Run long.** An integer division by zero came after 18 minutes of play; the sound's channels ran out in the
  course of a game; the busiest scene comes two and a half minutes into the attract loop. Ten scripted games in a
  row (18 minutes), an attract mode left overnight (seven hours, 1.5 million frames, 191 V-blanks lost), and the
  a person playing are three different tests, and each found something the others did not.
- **"no core of the VR2 variant"** at the start: another core is loaded, or a VR2 core from before 2026-12-18,
  which still called itself the GL core. A core and a port's program are of one date (chapter 6).
- **When it "hangs"**, read the log before anything else: the watchdog's line says whether the core stopped, the
  game stopped, or someone loaded another core (chapter 6.4).
- The ARM runs at 1000 MHz for the session and goes back to its stock clock afterwards.

## 14. The checklist for the next title

Before starting:

- [ ] One program image; the header plain (3.1).
- [ ] Twenty or more frames from Flycast through the model: within 32 levels; nothing of the spec's "not in" list
      used (3.2).
- [ ] The machine's sizes known: RAM, texture memory, sound RAM (D 2).
- [ ] A sibling looked for and matched (3.3).
- [ ] Instructions a frame and the costly floats counted in the interpreter (3.4).

The decomp:

- [ ] The baseline rebuilds byte for byte, again after every renaming (4.2).
- [ ] The pipeline's pool reader repaired in the tree (D 5.11).
- [ ] Carried C: the same code only, the audit before the proof (D 5.10).
- [ ] The coverage read for every function that draws or computes state (4.3).

The runtime:

- [ ] The machine's numbers in one file; the game's addresses in one header (5.1).
- [ ] The whole game runs interpreted, and that build is kept as the reference (5.5).
- [ ] Every function the runtime replaces listed, and looked at for what the core now shows (5.8, 6.2).
- [ ] Bit-fields, shifts by a variable count, divisions, `void` functions whose result is used (5.7).
- [ ] The original beside the C over the attract mode and a game (7.4).

The core:

- [ ] A live frame the model's, every pixel (6.3).
- [ ] Shadows, fog, smooth shading, translucency looked at on the screen: the port's renderer may never have shown
      them (6.2).

Speed:

- [ ] The CPU side alone at 60 with `PND_VR2_EARLY=1 PND_VR2_SKIP=1` before any work on the core (9.1).
- [ ] The profile of the work, not of the wait; the lost V-blanks by cause (9.1).
- [ ] Calls through faults: none (9.2).
- [ ] A recorded session replayed for every comparison (9.1).
- [ ] Every fast path with its switch and its check mode, run on the device (7.6).
- [ ] 60 frames a second in whole frames, 480p; a number measured in fields labelled as one (12.1).

Play:

- [ ] Whether the title loads a DSP program, looked at while it plays (10); the sound beside a video of the console.
- [ ] Sound listened to in a busy game, for ten minutes; the queue between 50 and 70 ms (10).
- [ ] An hour's session without a crash; the log read afterwards (13).
- [ ] The attract mode's demo beside a cabinet's video (7.7, 8.3).
- [ ] 480i on an analog screen: fields; HDMI: whole frames (12).
- [ ] The start animation's call in the runner; it plays once after a core load and the game starts as before (12.2).
- [ ] A title for a turned monitor: `pnd_splash_turn` said before the call, a held moment looked at on the turned screen (12.2).

For players:

- [ ] The data folder made on the MiSTer from the player's own files alone, and the same bytes as the one the port
      was developed with (15.2, 15.3).
- [ ] The package unpacked by Pinedra Collection, the game started by its daemon, left through the OSD (15.4, 15.5).
- [ ] The processor's clock the player's choice while the game runs, and back afterwards (15.5).
- [ ] The buttons named as the game uses them, in a `buttons.txt` in Collection's folder for the title (11).
- [ ] The settings a player should reach, as lines of an `osd.txt` in Collection's folder for the title, read with
      `pnd_osd_value` and `pnd_osd_pressed`; every one with a default for a core that shows no lines (11).

## 15. In Pinedra Collection: the title as a player gets it

A port that runs from a developer's shell is not yet something a player can have. First done for the two Crazy Taxi
versions (2026-12-20). The rule it follows: a title installs once, in Pinedra Collection's own places, from the
player's own files. No setup of the port's, no main program of its own, no section in `MiSTer.ini`, no emulator on
the way.

### 15.1 Where everything lies

| What | Where on the card | Who puts it there |
|---|---|---|
| the start script, the pin of the port's release | `pinedra/DIR/` | Pinedra's release |
| the program and what it brings | `pinedra/DIR/` | Collection, from the port's own release, when the game is installed |
| the core | `pinedra/vr2core/` | Pinedra's release, with the first title that needs it |
| the player's files, what is made from them, the saves | `games/pinedra/DIR/` | Collection's Install game files, then the program's first start |

Pinedra's release carries nothing of the game and none of the program: the program is the game's own code, and
Collection's public CI could not build it without the game. So the port's repository releases a built package, and
Collection's folder for the title holds its address, SHA-256 and size (`source.txt`, with the word `unpack`).

### 15.2 The package

One `.tar.gz` with its files at the top, made by a script in the port (`pack.sh`) so that the same files give the
same archive (names in order, no owners, one date, `gzip -n`):

- the program, without its debug information (the arcade game's is 140 MB with it and 19 MB without; the functions'
  names stay, for a crash's addresses);
- `prepare.py`, which makes the data folder (15.3);
- what the program reads that is neither the game's nor the player's (the arcade game's recording for the attract
  mode, 8.3).

No script of the package runs at the install. Collection downloads it onto the card, checks size and SHA-256,
unpacks plain files and writes a list of them (`pinned.txt`, the SHA-256 first). By that list it knows the program
as installed, keeps the files where they are, and removes them with the game. A new release of the port is a new
pin in Collection's next release, which reaches a card with Pinedra's update. Collection fetches the new package
by itself when it is started next: in the background since Collection 0.49.0, one title after the other, with a
line in the footer and UPDATING on the game's picture (0.46.4 to 0.48 did it in a window that held everything up
until it was done; before, the game counted as not installed until its Launch had fetched it). Until its package
is unpacked that game cannot be launched from Collection; everything else can. Starting another game or leaving
Collection ends the fetch where nothing is half done (a package being unpacked is finished first), and it is tried
again at Collection's next start, as is a fetch that failed. With Check for updates off (Settings, General) nothing
is fetched at all, and the game's page says that a newer version waits. Nothing is fetched while Collection is not
started either, and a game started from MiSTer's menu meanwhile runs with the programs it has (its start waits
only for an unpacking that is under way). So the title's start scripts in Collection, `run.sh` and `prepare.sh`,
have to work with the programs of the pin before as well as with the new ones, and for as long as the player
likes: a new pin is not certain to be on the card after Collection's next start.

### 15.3 The data folder from the player's files

The player's files go into the data folder as they are, and what the program reads is made from them on the
MiSTer by `prepare.py`, Python with its standard library, which the MiSTer has. It runs right after the install, in
Collection's window (15.5), and not at the game's first start: this core shows nothing before its program's first
frame, so half a minute of preparing at the start is half a minute of black screen. The first try had it there.

- **Know the files by what they are.** A ROM is found by its CRC-32, which the zip records, whatever its name; a
  disc by the SHA-1 of its program file. A set of another revision is told by name and not run.
- **Write a mark last.** The files are written beside and put in place, then a file `prepared`. A first start that
  was cut short starts again.
- **Say how far it is**, a line a step: Collection's window counts the lines as its progress.
- **Say what is wrong in the last line**, with a status that is not 0: a missing file, another revision. Collection
  shows that line, and it is all the player gets: name which of their files it is about and what to do. The arcade
  port's first wording, "naomi.zip: epr-21576h.ic27 is missing", reads as the zip itself not being found when the
  BIOS set lacks that one file. Since its 0.1.3: "naomi.zip has no epr-21576h.ic27 (CRC-32 d4895685). Use the
  naomi.zip of a current MAME set." A better set must be put over the installed one in the data folder: Collection
  0.49.0 does not replace a file that is in place from the install folder, so a retry there prepares the old one.
- **Compare with the folder the port was developed with.** Both versions' folders made on the MiSTer were byte for
  byte ours: 128 MB of ROM image, the BIOS ROM and the machine's state for the arcade game in 33 s, the disc's 62
  files for the Dreamcast game in under 20 s.

### 15.4 The machine the BIOS hands over, as a recipe

An arcade title's program expects what its BIOS left (D 7.6), and a state saved from an emulator is the game's and
the BIOS's bytes: it cannot be passed on, and a player has no emulator on the MiSTer. But the state is made of the
two ROMs. `tools/decomp/entry_recipe.py make` looks every part of it that is not zero up in the BIOS ROM and the
game's ROM and writes down the copies: where to, where from, how long. What is in neither goes in as the words
themselves. For the arcade Crazy Taxi: 4,143 copies for 3.9 MB (the game's image in one, the BIOS's service code in
two, its sound program in two more, the rest small pieces of its tables) and 757 words that the BIOS computes.
`apply`, and the port's `prepare.py` with the same few lines, builds the state from a player's ROMs and compares its
SHA-256 with the recipe's.

The recipe is made once, from the state `flycast_entry.py` saved, on the developer's machine. A copy shorter than 16
bytes is not taken: such a match says nothing about where the bytes came from.

### 15.5 The start script

Collection's daemon starts `pinedra/DIR/run.sh` when the title's shortcut has loaded the core under the title's
name. The script, some thirty lines:

- reads the player's settings and the data folder's place (`settings.sh`), and ends without a data folder;
- runs the folder's `prepare.sh` for the version it starts, which does nothing where the files are made already.
  That script is what Collection runs after an install (`pinedra_engine.py prepare DIR`, and as the last step of
  its `install DIR`): its first line says how many lines follow, and each line is a step of the progress in
  Collection's window. The start script's call is for a data folder that was filled by hand;
- sets the processor's clock to the player's choice and puts it back after the game. The port's runtime does not do
  this yet, so the script asks Pinedra's library, which knows the kernel's order of steps, through Python's
  `ctypes` (`pnd_gl_cpu_set`). The clock's code belongs into the runtime, as it is in the driver;
- starts the program with the switches it was measured with, and for the Dreamcast port `PND_VR2_FIELD=0`: its own
  default is a field a frame, and full speed means whole frames (12.1);
- turns the program's status 3, "my core is gone" (13), into the daemon's 75, so that loading another core is no
  fault. Every other status is one: the daemon then shows that start's last lines on Collection's own core. So a
  program keeps 3 for that one case and ends with a status of its own for each other end: 6 for a core that is
  loaded and does not answer (13), with a last line written for the player.

### 15.6 The core in Collection

The core's file is in a folder its titles share, and each title names it for its shortcut (`cores.txt`'s fourth
field, Collection's `CORE_FILES`). At a load the daemon asks the core for its interface level (`doc/CORE.md`
section 6, "Levels": the word at 0xC0, 20 for this core from level 2 on) and writes what it writes into every core
of Pinedra's: the picture's position with its tag at 0x48, the held OSD lines at 0x68, the hidden ones at 0x60. The
core takes them as the GL core does, since the framework is the same. The OSD's Quit to Pinedra Collection needs
interface level 17 and is armed.

Under the daemon's tag at 0x48 the core takes the analog picture's width from that word's bits 24:20, which the
daemon writes as 0. Collection's own CRT visible area does not reach a title on this core yet.

### 15.7 Two versions of one title

The arcade game and the Dreamcast game are one entry in Collection, as a player sees one game: the entry's page
has a Version row, which lists the versions whose files are there, and Launch starts the chosen one. For that each
version has a folder of its own in both places: `pinedra/DIR/arcade` and `pinedra/DIR/dc` for the two packages
(`source.txt` has a line a package, with the folder as its fifth word, and the packages are the ports' releases as
they are), `games/pinedra/DIR/arcade` and `games/pinedra/DIR/dc` for the player's files and what is made from
them. One start script reads the row's value and takes the other version where the chosen one has no files. Either
version's files are enough, and the other can be installed later.

Two titles were the first try and went the same day: with them a player has two tiles for one game, two shortcuts,
and the same logo twice in the grid.

### 15.8 What was checked, and how

Without touching the pad: a shortcut loaded through `/dev/MiSTer_cmd`, then the daemon's log (`starting
DIR/run.sh on NAME`, later `DIR/run.sh ended with 75`), the core's count of finished frames at 0x08 read twice ten
seconds apart (60 a second for both), the kernel's file for the processor's clock (1000 MHz while a game runs with
that choice, 800 after), and Collection's own shortcut loaded over the running game, which is what the OSD's Quit
does. What needs a person: the picture, the sound, the pad, the OSD's line itself.

Seen by a person on the first day: the install with its preparing step, both versions from the one entry, the
OSD's Quit to Pinedra Collection.

On a card with a stock `MiSTer.ini` the arcade version draws fields: nothing forces the analog output to 31 kHz
there, so it is 15 kHz interlaced with or without a CRT on it, and the runtime's "auto" then draws fields and shows
them on HDMI line by line doubled (12, "fields"). A card whose ini forces 31 kHz, as a developer's tends to, never
shows that. It was left so (decided 2026-12-20: the picture as fields is right where 31 kHz is not forced);
`PND_VR2_SHOW=whole` in the start script would draw whole frames whatever the analog output does. Try a title on a
card set up as a player's before it goes out.

Not done yet: free play as the arcade game's first setting (a `.chd` of the Dreamcast disc is read from the
port's next version on: 15.10). A start takes ten to
twelve seconds with a black screen for most of them (the clock, the machine's state read from the card, the game's
own boot): the start animation could cover the loading if the program loaded while it plays.

### 15.9 A setting that is the core's own: the picture's width on a CRT

Collection's settings reach a title by two ways: the daemon writes into the core, which works for every core of
Pinedra's, and the start script hands variables to the GL driver, which a program on this core does not have.
Collection's "CRT visible area" is of the second kind (the driver draws into a smaller window), so it did nothing
for a title here. This core narrows its own picture instead: the scanout's pixel clock, 100 down to 80 percent, with
no pixel lost (`doc/VR2_RTL.md` R8). The setting is the core's, one value for all its titles, and it can only be
judged on the core's own picture. How it is made (Collection 0.45.0, 2026-12-20):

- **The value**: one line of Collection's `settings/all.cfg`, `vr2_width=N`, 80 to 100. No line is the full width.
- **The daemon delivers it** at every load of a core whose tag is "PVR2": into the control block's 0x48, bits
  24:20, under the word's tag, beside the position and the flicker filter. Other cores get no width bits.
- **It is set on the core.** The core's folder holds `tools/vr2/adjust.py` and `adjust.sh` (`doc/VR2_RTL.md`
  section 23): a test picture with the outermost pixels marked, drawn by the core with no game, the pad's left and
  right, A to keep the value, B to leave it. Collection's recipe for the folder takes the two files from a tag of
  the core's repository, each by its SHA-256.
- **A line in `cores.txt` that is not a game** starts it: `p_SPEC VR2 picture|vr2core|adjust|pinedra/vr2core/Pinedra
  SPEC VR2`. A row in Collection's Settings, there once the core and the tool are on the card, ends Collection as a
  game's start does; the daemon loads the core, starts the tool, and loads Collection again when it ends.

A program made for this purpose keeps to what a title does: it ends by itself when the core is taken away (status
75), touches only its own bits of a shared word, and puts the word back when it is told to end. Collection's own
`ports/CORES.md` has the same from its side, with the table of which setting reaches which core. A port's own
overlay and start animation read `all.cfg` themselves (`overlay=`, the start animation's line), as the GL driver
does: that is the third way, for a setting a program can honour without the core.

### 15.10 A disc's image read where it lies, a .chd too

A title on a disc hands its `prepare.py` an image, and players have theirs in three forms: a `.gdi` with its track
files, a `.cue` with its track files, and a `.chd`, chdman's packed image, which is what MAME's sets and many
collections hold. `tools/vr2/port_kit/port/mister/gdrom.py` reads all three with Python's standard library and
gives the files of the disc's high-density area: `Disc(folder).files()` and `read(sector, bytes)`. A title's
`prepare.py` keeps what is the title's: which release it is, the lines of its steps, the folder it fills.

- **A .chd is not unpacked first.** Its map says where each hunk (eight sectors) lies in the file, so only the
  hunks that hold the disc's files are taken apart. Crazy Taxi's 62 files are 103 MB of a 1.2 GB disc, in a `.chd`
  of 77 MB: 1.4 s on a PC, where the tracks beside a `.gdi` are 1.2 GB on the card.
- **chdman takes the smallest of three ways for each hunk**: LZMA, zlib or FLAC. A hunk of data comes as FLAC too:
  an empty one does (in an image whose sectors are 2,048 bytes every empty hunk of the data track repeats one that
  is packed as FLAC), and one of plain sound inside a file may. A reader with LZMA and zlib alone fails on such an
  image. Python has no FLAC, so the reader has its own, a hundred lines: 8 ms a hunk on a PC, which is no matter
  for the few a disc of data has.
- **Its LZMA is the bare stream**, with no end mark and a length the reader knows. Python reads it as an `.lzma`
  file with the thirteen bytes of a head put in front, which also tells a stream that does not end where it should.
- **The list of tracks**: a GD-ROM's counts the gap before the high-density area into the track before it, and each
  track starts at a fourth frame of the file. A sector of 2,352 bytes carries its own number, and the reader takes
  that over the list's arithmetic.
- **What is not read is told in a line**: a `.chd` packed with Zstandard (a choice of chdman's since 2024, not its
  default; Python 3.9 has no reader for it), one that needs a parent, one from before version 5. The line names
  `chdman extractcd` as the way out.
- **Test against the tool's own files.** The test's disc is made up (`tests/test_gdrom.py`), and its three `.chd`
  files are chdman's own, from the `.gdi`, from the `.gdi` with sectors of 2,048 bytes and from the `.cue`: that is
  where the FLAC hunks of data showed. A `.chd` written by the test's own code would have had none.
- **A second file beside `prepare.py`** is imported with `sys.dont_write_bytecode = True` set first, so that Python
  leaves nothing beside the package's files on the card.

Checked with the European Crazy Taxi: a `.chd` from a collection and one made by chdman 0.251 from a `.cue` over
the same tracks, each read sector by sector against the extracted data track (504,150 sectors, none differs), and
`prepare.py`'s folder from each the same as from the `.gdi`. The same under Python 3.9 with liblzma 5.2.5, the
MiSTer's versions.

On the MiSTer (2026-12-21, the ARM at its stock 800 MHz, Pinedra Collection running): 86 to 90 s from the `.chd`,
22 to 24 s from the `.gdi`, the same 63 files from both as the installed ones. Of the `.chd`'s time 15 s are its
map alone, 63,020 entries that Python decodes before the first sector is read, and the rest is the hunks taken
apart. So `prepare.py` prints its first step's line before it opens the image: with the line after it, as it stood
first, a quarter of a minute passed with nothing said. The longest wait between two lines is then 17 s, the disc's
largest file. A `.chd` costs a player a minute more once, at the install, and saves a gigabyte on the card.

## Appendix A. The switches

Environment variables of the ports' runtimes; most exist in both ports. The Dreamcast port's log and the arcade
port's notes list all of them with their defaults.

| purpose | switches |
|---|---|
| running | `PND_VR2=1` (the core draws), `PND_GAME_RT=3`, `PND_WAIT_NAP=100`, `PND_PIN=0` (threads left to the kernel), `PND_SOUND=0`, `PND_HUD=1` |
| the picture | `PND_VR2_SHOW=auto/field/even/weave/bob/whole`, `PND_VR2_FIELD=0/1/2/3`, `PND_VR2_OSD=0` |
| the start animation | `PND_SPLASH=0/1`, `PND_SPLASH_SOUND=0`, `PND_SPLASH_TURN=90/180/270`, `PND_SPLASH_AT=seconds` |
| input | `--keys FRAME:KEY[xFRAMES],...`, `PND_INPUT_REC=FILE`, `PND_INPUT_PLAY=FILE` |
| measuring | `PND_STATS=N`, `PND_PROF`, `PND_WORK=FILE`, `PND_EVLOG=FILE`, `PND_VR2_EARLY=1`, `PND_VR2_SKIP=1`, `PND_NO_TA=1`, `PND_FAULTS`, `PND_IRQ_STATS`, `SH4_PROF=FILE`, `SH4_WHY=FILE`, `PND_SOUND_LOG=1` |
| frames | `PND_TADUMP=n,m`, `PND_TADUMP_DIR=DIR`, `PND_VR2_SHOT=n,m` |
| checking | `PND_TICKER_TEST=1/old`, `PND_VR2_STOP_TEST=N`, `PORT_CHECK=N`, `PORT_CHECK_SAVE=NAME`, `PND_NL_CHECK=1`, `PND_NL_TEST=N`, `PND_NATIVE_KERNEL=check`, `PND_MODELS_CHECK=1`, `PND_STRIP_CHECK=1`, `PND_RNG_LOG` |
| floats | the build's `SA_NUMERIC` and `FLOATS` (`PORT_SA_NUMERIC`, `PORT_FLOATS`); `PND_FAST_MATH`, `PND_FAST_DRAW`, `PND_FAST_SITES`, `PND_NL_FAST_CALLERS`; `PND_DEMO_PIN=FILE`, `PND_DEMO_PIN_RECORD=FILE` |
| the old ways | `PND_WORKER=0`, `PND_WORKER_NEON=0`, `PND_NL=0`, `PND_OBJECT_C=0`, `PND_NATIVE_KERNEL=0`, `PND_MODELS=0`, `PND_VR2_STREAM=0` |
| probes | `PORT_BOOT_LOG=1`, `NAOMI_MAPLE_LOG=N`, `NAOMI_DEBUG_ROM=1`, `NAOMI_LOG_PIO=1`, `PND_DIV0_NOTE=1`, `PND_AICA_STATS=1`, `PORT_DEBUG_KEYON` |

## Appendix B. Where our own trees are

Nothing of a game is in this repository. The two ports have repositories of their own, each one commit (the
state of the work, without its history) and without any game data:

- **The arcade Crazy Taxi**: https://gitlab.com/catallo/crazy-taxi-naomi-port. The decomp tree and the port with its
  runtime (`port/runtime/`: `pnd_vr2.c`, `pnd_hud.c`, `pnd_kernel.c`, `naomi_rom.c`, `naomi_maple.c`;
  `port/arm/sdl_shim.c`; `port/README-naomi.md`) and the translator (`translator/`). Its README has the build as our
  program is built.
- **The Dreamcast Crazy Taxi**: https://gitlab.com/catallo/crazy-taxi-dreamcast-port. The Dreamcast decomp at 86f4006
  with our port of it on top, without the decomp's test cases and examples. `pinedra/` there is that port's log (the
  *DC log* cited here) and its changes as patch scripts.

- **In this repository**: `tools/decomp/` (the decomp tools of chapter 4 and the check of 7.4), `tools/vr2/` (the
  frame tools of chapters 3 and 6), `tools/vr2/port_kit/` (a runtime's side of the core as the arcade port has it: `pnd_vr2.c`, the overlay, the start animation, the stand-in for SDL,
  the NAOMI board, with the calls between them and a runtime, and where each file comes from), `driver/src/dev.{c,h}`
  (the device layer a port's runtime copies).

A new port starts from `tools/vr2/port_kit/`.

