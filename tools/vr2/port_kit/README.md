# The port kit: a runtime's side of the VR2 core

The files a port's runtime needs to draw through a SPEC VR2 core and to run on a MiSTer, as the arcade Crazy Taxi's
port has them (its branch `port` at 99942c7, 2026-12-21; `doc/PORTING.md` appendix B says where that tree is). They
are Pinedra's own and hold nothing of a game. `doc/PORTING.md` chapters 6, 10, 11 and 12 are the manual for them.

The kit is laid out as a port's tree is, so `cp -r tools/vr2/port_kit/port <port's root>/` puts every file in its
place. The device layer is not copied here a second time: take `driver/src/dev.c` as `port/runtime/pnd_dev.c` and
`driver/src/dev.h` beside it.

| file | what it is |
|---|---|
| `port/runtime/pnd_vr2.c` | the core in place of the port's software tile accelerator and renderer (`PND_VR2=1`): the texture memory, the command words streamed, the registers, the render's end, the vertical blank, fields, the watchdog. Its head comment is the reference |
| `port/runtime/pnd_hud.c`, `hud_font.h` | the statistics overlay, drawn by the core as a translucent sprite list (`PND_HUD=1`, Alt+Print Screen) |
| `port/runtime/pnd_splash.c`, `pnd_splash_art.h`, `pnd_splash_snd.h` | the start animation: the SPEC VR2 mark drawn by the core before the game's code runs, with the core's level, its clock and the runtime's version in the margin, and its sound (`doc/PORTING.md` section 12.2; the two tables are made by `tools/vr2/splash/art.py` and `sound.py`) |
| `port/runtime/pnd_runtime.h` | the runtime's version (`PND_RUNTIME_VERSION`, shown by the animation), the animation's call and the two calls of `pnd_osd.c` |
| `port/runtime/pnd_osd.c` | a port's own lines in MiSTer's OSD, read while it runs (core 0.3.0, level 3): `pnd_osd_value(name)` an option's choice now, `pnd_osd_pressed(name)` whether an action was chosen since the call before; -1 where no such line was put (`doc/PORTING.md` chapter 11) |
| `port/mister/osd_rest.txt` | the core's own lines behind a port's (the clock, the Video page, the buttons' names, the version), for a port that is started without Pinedra Collection and calls the lines' tool itself (`--rest`). Written by `fpga/mkconfstr.py --rest`; it belongs to the core of this tree, and a core's release carries its own |
| `port/runtime/machine.h` | the machine in numbers (a Dreamcast unless the build says otherwise: `-DPORT_RAM_SIZE=...`, `-DPORT_VRAM_SIZE=...`), and a 32-bit texture offset as the 64-bit path's |
| `port/arm/sdl_shim.c`, `port/arm/include/SDL3/SDL.h` | a stand-in for the SDL 3 calls the pipeline's runtime makes, for a headless ARM build: threads and clocks, the pad and the keyboard from the core's input ring, the sound to `/dev/MrAudio` |
| `port/runtime/naomi_rom.c` | a NAOMI board for a game run from its entry point: the state the BIOS hands over loaded from the data folder, the BIOS ROM and its battery RAM at their addresses, the ROM board's PIO and DMA registers, the G1 DMA (also into sound RAM) |
| `port/runtime/naomi_maple.c` | the board's Maple bus: the bridge to the JVS bus, one JVS I/O board with the cabinet's controls and the coin chute, the serial EEPROM; a player's moves recorded and played back (`PND_INPUT_REC`, `PND_INPUT_PLAY`) |
| `port/runtime/naomi.h` | what those two share with each other and with the runtime |
| `port/mister/gdrom.py` | for a title that comes on a disc: the disc's image read on the MiSTer, by the package's own `prepare.py` at the install. A `.gdi` or a `.cue` with its track files, or a `.chd` (`doc/PORTING.md` section 15.10). Python's standard library alone; from the Dreamcast Crazy Taxi's port, where it lies in `pinedra/mister/`. A title on a cartridge does not need it |

## Which core

A port's program starts on a SPEC VR2 core and on no other (`doc/SPEC_VR2.md` section 2, PV23). The core writes
"PVR2" and its level into its control block; Pinedra's GL core writes "PNDR" there and its ES2 profile "PES2".

| where | what is checked |
|---|---|
| `dev_open` (the device layer, called by `pnd_vr2_on()`) | the tag, before anything is written to the core: with another core loaded the program says which identity it found and ends. And that the core takes the session's first word, which a load that did not come up does not, also where the tag of the load before is still in memory. Either way the last line is one for the player and the status 7 (`driver/src/dev.c` as of the port's 99942c7) |
| `sdl_shim.c`, the first read of the input | the tag: without it the pad and the keyboard stay idle |
| a port that needs more than level 1 | `dev_vr2_level(dev)` after `dev_open`, with the reason in the message: "the core is too old: it has no ..." |

A core built before 2026-12-18 says "PNDR" with level 20, as the GL core does: a program with these files does not
start on it, and a program from before does not start on a core with the tag. Both are changed together.

## What the runtime calls

The pipeline's runtime (its `pvr.c`, `hw.c`, `platform.c`) gets a call at each of these places. In the arcade port
they are in the tree; for the Dreamcast port its patch scripts put them in (written for an older copy of
`pnd_vr2.c`: the places are the same, the calls have grown since).


| where | call | what it does |
|---|---|---|
| the runner's start, with the machine's memory mapped and before the game's image is loaded | `pnd_splash()` | the start animation, if this start is to have one (`PND_SPLASH`, `PND_SPLASH_SOUND`; once after a core load); it turns the core on (`pnd_vr2_on()`), draws through the calls below and leaves the registers and the memory as they were |
| before `pnd_splash()`, by a title whose picture is drawn turned | `pnd_splash_turn(degrees)` | the animation for a monitor that stands turned: 90 the picture a quarter clockwise (its top at the screen's right edge), 270 the other way, 180 upside down; `PND_SPLASH_TURN` from outside wins (`doc/PORTING.md` section 12.2) |
| anywhere, first | `pnd_vr2_on()` | whether the core draws; at its first call the console's 64-bit texture window becomes the core's own memory (what the game wrote so far is copied in) |
| the TA's list init, with the TA buffer taken | `pnd_vr2_list_init(slot)` | the frame's packet, with the front end's registers and a fill word; waits for the core if that buffer's last frame is still drawn |
| a parameter the TA receives | `pnd_vr2_ta(data, bytes)`, `pnd_vr2_ta32(w)` | the bytes into the core's memory, the fill word every 16 KB |
| a caller that writes parameters into place itself (a worker thread) | `pnd_vr2_ta_next`, `pnd_vr2_ta_reserve`, `pnd_vr2_ta_wrote`, `pnd_vr2_wc_drain` | the place, the counts, the write-combining buffers drained |
| STARTRENDER, before the render | `pnd_hud_frame()` | the overlay's list added to the frame (only for a render to the screen) |
| STARTRENDER | `pnd_vr2_render(slot, to_texture)` | 0: the core is off; 1: not drawn by the core (a render to a texture), the runtime raises the render's end as before; 2: the core draws it and its end is raised when it has |
| the runtime's tick | `pnd_vr2_tick()` | raises the render's end interrupts of every frame the core has finished |
| the ticker thread, deciding whether to poll | `pnd_vr2_due()`, `pnd_vr2_in_flight()` | a finished frame waits to be raised; a frame is on the core |
| the vertical blank | `pnd_vr2_vblank_due()`, `pnd_vr2_vblank_take()` | -1: the runtime's own timer makes it; else whether the core's scanout has taken a field since the last one |
| a watchdog thread, once a second | `pnd_vr2_watch()` | ends the program when MiSTer's main program has loaded another core under it (status 3, which a start script hands on as "my core is gone"), or when the core has had a frame for 3 s (status 6, the core is loaded and does not answer, with a last line for the player): a game waiting for a render's end or a vertical blank would wait for good |
| the statistics | `pnd_vr2_stats(n)`, `pnd_vr2_busy()` | the core's side of a window; whether the core still draws at a V-blank |

For a NAOMI title besides (`doc/PORTING.md` chapters 5.4 and 11):

| where | call | what it does |
|---|---|---|
| the runner's start, in place of the boot | `naomi_load_state()` | system RAM, sound RAM and the registers at the game's entry from the data folder (`--data DIR`), the ROM set's image mapped, the BIOS ROM and the battery RAM read, the Maple bus set up |
| a register access the runtime does not know | `naomi_mmio_read(a, size, &v)`, `naomi_mmio_write(a, v, size)` | 1 when it was the ROM board's, the G1 DMA's or the Maple bus's |
| the platform's input, once a frame | `naomi_inputs(steer, accel, brake, buttons)` | the cabinet's controls for the I/O board's answers |
| the program's end | `naomi_input_flush()`, `naomi_rom_report()` | the recorded moves written out; the probes' counts |

**What is one title's in them**, to be changed for the next: the controls (`naomi.h` and the I/O board's switches and
analog channels are a driving cabinet's: a wheel, two pedals, two gears), the kind of ROM board (the one MAME and
Flycast call M2, with its 4 MB mode), and the stand-in for that board's cipher chip, which knows the one thing the
arcade Crazy Taxi asks of it (`naomi_rom.c`'s head comment).

## What the kit needs from the runtime

| name | what |
|---|---|
| `hw_raise(bit)` | raises an interrupt of the system bus (bits 2, 1, 0: the render's ends) |
| `port_frames` | the frame counter (`PND_TADUMP` and `PND_VR2_SHOT` number frames by it) |
| `pvr_ta_write32(w)` | a 32-byte parameter into the TA, as the game's own go (the overlay's sprites) |
| `pnd_models_ta_limit(off)` | the first place a worker has not filled yet; without a worker, a function that returns `off` |
| `pnd_ev`, `pnd_lost_stats` | the event log's and the lost V-blanks' account (the port's `pnd_speed.c`); empty functions will do |
| `GAME_HUD_TEX` in `game.h` | 128 KB of texture memory the game leaves free, for the overlay's font; not defined: no overlay |
| a mapping at 0xA4000000 | the console's 64-bit texture window as the runtime maps it; `pnd_vr2_on()` moves the core's memory onto it |
| `interp_set_start(vbr, sr, gbr, fpscr, r15)`, `interp_icount`, `hw_raise_later(bit, us)`, `PORT_NAME` | the NAOMI files': the interpreter's start state and its instruction count, an interrupt raised after a while, the program's name for messages (the pipeline's `port.h`, as the arcade port has it) |
| the write-combined mapping | `dev_direct` of the device layer; the program runs as root on the MiSTer |
| mappings at 0xA05F8000 and 0xA5000000 | the chip's registers and the 32-bit texture window as plain memory, which `pnd_vr2.c` reads at a render and the start animation writes for its own frames |

## The runtime's version

`pnd_runtime.h`'s `PND_RUNTIME_VERSION` is the kit's, counted up with its files (0.1.0 on 2026-12-19: the first with
a number, the files of that day; 0.1.1 the same day: `pnd_vr2.c` keeps the analog picture as the OSD's Video page has
it, `doc/VR2_RTL.md` section 20; 0.1.2: the start animation for a turned monitor, `pnd_splash_turn`; 0.1.3:
`pnd_vr2_watch`, the program ended when its core is taken away; 0.1.4: on a core of level 2, core
0.2.0, the width is the core's own to take from the OSD and the animation names the core's version; 0.1.5: a core
that stops answering ends the program with status 6 and a line for the player, where it was 3 as for a core taken
away, and the frame's dump is written only with `PND_TADUMP_DIR` set; 0.1.6: a field is drawn into its own lines
of a framebuffer of 480 rows, a frame's `SET_FB` goes out before its parameters as well as at its end, and a core
that did not start ends the program with status 7 and a line for the player, `doc/PORTING.md` chapter 12). The start animation shows it under the core's version (its level on a core of level 1) and clock, as the GL driver's
animation shows the driver's: a port that takes a newer copy of the kit shows the newer number.

## Keeping it the ports' own

The kit is a copy; the ports are where these files are used and changed. `python3 tools/vr2/port_kit/kit_diff.py
PORT_ROOT` says which of a port's files differ from the kit's (and from `driver/src/dev.c`). A change to one of them
in a port comes here in the same piece of work, with the port's commit named below.

| file | md5 | the port's commit |
|---|---|---|
| `port/runtime/pnd_vr2.c` | a99c755e42ad4cc08104cb96e547832a | 99942c7, fields in a framebuffer of 480 rows and a frame's `SET_FB` before its parameters (7c2b44a9... at 3a206bb, status 6 for a core that stops answering) |
| `port/runtime/pnd_splash.c` | 0b8ddf8c00fbf62b4d4d13c3c3a0850c | 9f43d3d, the core's own version in its line (28e4c197... at 6a520d4, for a turned monitor) |
| `port/runtime/pnd_splash_art.h` | 54ad41673c85a3c12164331d5f25bd6c | 494bd9a |
| `port/runtime/pnd_splash_snd.h` | a02e50d47b8c2b409c00365e0d4bbcae | 494bd9a |
| `port/runtime/pnd_runtime.h` | 7eb5384ced713ae3c488b7426f2b198d | 99942c7, 0.1.6 |
| `port/runtime/pnd_hud.c` | 1f6f5645dc3707e03d363ff738dc33d1 | f13b616 |
| `port/runtime/hud_font.h` | 34884f4c91e7d3eff259ed49d8ffff22 | f13b616 |
| `port/runtime/machine.h` | 7a76018d9b42650d76230c8ba602c601 | f13b616 |
| `port/arm/sdl_shim.c` | b01993c0416df1ad35edf82624179878 | d9a921c, its comments for a public tree (0b9f23c4... at d73f0f1, the tag's check) |
| `port/arm/include/SDL3/SDL.h` | 5a525bdf04eba129eee721764c024546 | f13b616 |
| `port/runtime/naomi_rom.c` | 90de2d976573a479048659df38b02f57 | f13b616 |
| `port/runtime/naomi_maple.c` | a509021de34721149654af08fa8695f9 | f13b616 |
| `port/runtime/naomi.h` | 55eca9fe8f2c9137a79ac39157c2abb1 | f13b616 |

In no port yet, the kit's alone (2026-12-26): `port/runtime/pnd_osd.c` with its two calls in `pnd_runtime.h`,
`port/mister/osd_rest.txt`, the device layer's reading of the interface level and of the OSD's two words
(`dev_osd_word`), its count of a packet's words by the whole opcode (`pnd_packet_len`; the same count as before for
the four packets a port sends, `doc/VR2_RTL.md` section 30), and the animation's line that names the core
("vr2 0.3.0"; `pnd_splash.c`). The table's rows for
`pnd_runtime.h` and `pnd_splash.c` are the ports' copies, which lack these; the version's number counts up when a
port takes them.

The device layer is not in the table: a port takes `driver/src/dev.c` and `dev.h` of this repository as they are, and
`kit_diff.py` compares them too. The arcade port does so since d73f0f1; at f13b616 it had an older copy (other
comments, one line of `dev_input_pressed`, which now also counts the buttons of pads 1 to 5, and the GL core's tag).

Not in the kit, because they are a game's or its library's code in another form: the model kernel in C
(`pnd_kernel.c`), the library's matrix functions in host C (`naomi_nl.c`), the per-game addresses (`game.h`), the
recorded demo states, and the profiler and thread placement (`pnd_speed.c`), which has one library function's C from
the decomp in it. Not in it yet, though Pinedra's own: the tool that makes a NAOMI port's data folder
(`naomi_data.py`) and the port's stand-ins and demo pinning (`naomi_stubs.c`, one title's).

## Where the files come from

Looked at on 2026-12-17, before the NAOMI files were added. A practical reading, not a lawyer's:


- **Every file here was written for Pinedra**, in this work. None holds code of a game, of a BIOS, of the pipeline's
  runtime or of an emulator, and none holds a game's or a BIOS's data: those are read at run time from the user's own
  files.
- **`naomi_maple.c` was written from the protocol's behaviour with Flycast's model read as its description**
  (`core/hw/maple/maple_jvs.cpp`, `maple_if.cpp`; Flycast is under the GPL, version 2), as its head comment says. What
  was taken is what the hardware answers, not Flycast's text. `naomi_rom.c` names MAME and Flycast for the board's
  kind and for what unused registers read; `machine.h`'s texture address rule is the chip's, written after Flycast's
  function of the same job.
- **Two identification texts of Sega's hardware** are in `naomi_maple.c` (the JVS I/O board's name and the bridge's
  ID, the second with Sega's copyright line in it): what the real parts answer when asked who they are, which a game
  reads.
- **The cipher chip is not modelled**: no table of it is here. `naomi_rom.c` hands the arcade Crazy Taxi the plain
  text it would get (the ROM's own header, from the user's file), so the game's check of its board passes without the
  chip. That is no copying; it is the one place where the kit answers for a protection part, as every emulator of the
  board does in full.
- **`hud_font.h`** is made from DejaVu Sans Bold, whose licence allows it (the file's head).
