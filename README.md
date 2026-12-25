# Pinedra GPU SPEC VR2

Pinedra GPU SPEC VR2 is the variant of the Pinedra GPU that takes the Dreamcast and NAOMI graphics chip's own
command words: the tile accelerator's parameters, the chip's registers and its texture memory. It is an FPGA core
for the DE10-Nano under MiSTer, made for programs that run natively on the board's ARM and hand the core what the
original hardware's graphics chip would have been given.

It is not a Dreamcast or NAOMI core: there is no SH-4, no sound chip and no BIOS in it. A program on the ARM (a
port of a title, with its own runtime) plays the machine's part; the core plays the PowerVR2's. In MiSTer's menu and
OSD the core is "Pinedra SPEC VR2" (`Pinedra_SPEC_VR2.rbf`; its saved options `config/Pinedra SPEC VR2.CFG`).

The first ports are Crazy Taxi's two versions, each in a repository of its own, without game data: the
[arcade game](https://gitlab.com/catallo/crazy-taxi-naomi-port) and the
[Dreamcast game](https://gitlab.com/catallo/crazy-taxi-dreamcast-port).

The core is built on Pinedra GPU's setup, binning, rasterization, texture and tile units and on Pinedra's own
MiSTer framework (`fpga/own`), with its own front end for the command words, sorting of the translucent list,
modifier volumes, scanout and clock switch.

## Download

The built core (`.rbf`) is in the zip on the [Releases](https://github.com/pinedra-collection/pinedra-gpu-spec-vr2/releases)
page, together with a self-test that needs no game. You do not have to compile anything to try it.

## What is here

| Where | What |
|---|---|
| `doc/SPEC_VR2.md` | the specification (normative), decisions PV1 on |
| `doc/VR2_VARIANT.md` | the design and its measurements |
| `doc/VR2_RTL.md` | the RTL plan, decisions R1 on, and the logs of the timing and speed work |
| `doc/SPEC.md` | Pinedra GPU's specification, the base `doc/SPEC_VR2.md` is written on (its first lines say which parts this core uses) |
| `doc/CORE.md`, `doc/FRAMEWORK_INTERFACE.md`, `doc/TIMING.md` | the core's formats and control block, the framework, the design rules: shared with Pinedra GPU, with this variant's rows and sections |
| `doc/BUDGET.md`, `doc/TIMING_LOG.md` | Pinedra GPU's measurements and its timing log up to the split, which the sources and the documents above cite (the build hosts are called A, B and C there, `$PND_WORK` is a work folder outside the repository) |
| `doc/PORTING.md` | the manual for porting a Dreamcast or NAOMI title: the route from the game to a program on the ARM that draws through this core, step by step, with what went wrong on the way |
| `doc/DECOMP.md` | the first title's decomp and port: the method with its evidence, and the log |
| `model/pinedra/vr2/` | the executable specification (pure Python, bit-exact), on the shared model in `model/pinedra/` |
| `rtl/vr2/`, `rtl/` | the core's own modules and its copies of the shared units |
| `fpga/own/` | the framework, top level `pinedra_top.sv` |
| `sim/vr2_*`, `sim/` | Verilator benches |
| `tests/` | the model's tests |
| `tools/` | frame tools, the device tools, the build sweep |
| `driver/src/dev.{c,h}` | Pinedra's device layer: how a program on the ARM finds the core and feeds it |
| `tools/vr2/port_kit/` | a runtime's side of the core, as a port uses it: the core in place of a port's own renderer, the statistics overlay, the start animation, a stand-in for SDL on the MiSTer, a NAOMI board; its README says what calls what |
| `tools/vr2/splash/` | the start animation's artwork and the tools that make its tables, with a viewer for a desk |
| `tools/decomp/` | tools for decompiling a NAOMI or Dreamcast title beside the pipeline the manual uses, and the check of a port's C against the original |

## What a program hands over

`doc/SPEC_VR2.md` sections 1 to 5: the TA's parameter lists as the chip takes them, the register block, and
texture memory (16 MB), through the command ring of `doc/CORE.md`. The core says what it is at the start of its
control block: the tag "PVR2" and a level (section 2 of the specification); `driver/src/dev.c` checks both.

## Checks

```
python3 tests/run_tests.py                  # the model's tests
make -C sim/<bench>                         # a bench (Verilator 5)
make -C sim/vr2_core syn                    # the whole core on frames made here, against the model
tools/probe/own_sweep.sh HOST SEED ...      # compiles on a build host (Quartus 17.0 Lite in Docker), one per seed
```

`sim/vr2_core` runs whole frames through the core and compares every pixel with the model's picture. Its frames are
made by `tools/vr2/synth_frames.py`: thirteen synthetic scenes that between them send every parameter kind, texture
layout, list, blend factor and fog mode the specification has, with no title's data in them (`make syn`: the
thirteen and four of them as fields, about six minutes). A frame saved from a title runs the same way
(`make run FRAME=... DUMPS=...`, the file format of `tools/vr2/tadump.py`). `make known` draws the few things the
core does not yet draw as the specification has it (`doc/SPEC_VR2.md` section 7); those frames fail.

Every bench passes.

## The self-test

The same frames, packed, drawn by the core on a MiSTer and compared pixel for pixel:

```
python3 tools/vr2/selftest_pack.py vr2_selftest.bin     # on a PC: the frames and the model's pictures (8 MB)
# copy tools/vr2/selftest.py and vr2_selftest.bin to the MiSTer, load the core, then there:
python3 selftest.py                                     # at the clock the OSD's "GPU clock" has
python3 selftest.py --core /media/fat/_Other/CORE.rbf   # at all four clocks, loading the core for each
```

It needs no program and no title: eighteen runs (whole frames, fields, one with its parameters streamed), each
several times, with the tiles that differ named when one does. This is how a board finds out which of the faster
clock settings it holds.

## The core's clock

The core runs on a clock of its own, set from the OSD: 100, 109.1, 120 or 133.3 MHz. It is analysed for 100 MHz,
and the builds so far miss that by a few tenths of a nanosecond in the slow-corner analysis (each build's figures
are in its notes); the faster settings are not timed at all, and whether a given build holds them on a given board
is found by trying (`doc/VR2_RTL.md` section 9). The device is nearly full (about 41,400 of 41,910 ALMs).

## Licences

The core, the model and the tools are under the GNU General Public License, version 3 (`COPYING`). What a port
takes in or is made with is under the GNU Lesser General Public License, version 3 (`COPYING.LESSER`): the device
layer, the porting kit, the decomp tools and the porting manual. Programs that link them keep their own licences.
`NOTICE.md` names the folders, and what has other terms: files generated by Intel's tools, the overlay's font and
the logo.
