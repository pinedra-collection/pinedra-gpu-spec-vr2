#!/usr/bin/env python3
"""flycast_entry.py - the machine as a NAOMI BIOS hands it to the game, saved by Flycast (doc/DECOMP.md, section 7).

Run in a Flycast source tree (a local patch for measurements, like the PND_TADUMP one). It adds to
core/hw/sh4/dyna/driver.cpp: with PND_ENTRY=ADDR in the environment (hex: the game's entry from the board's header,
tools/decomp/naomi_rom.py), the first time the SH-4 is about to run code at ADDR Flycast writes into PND_TADUMP_DIR

    entry_ram.bin     system RAM (32 MB on a NAOMI, 16 MB on a Dreamcast)
    entry_aram.bin    sound RAM
    entry_regs.txt    the SH-4's registers: pc, pr, sr, gbr, vbr, fpscr, fpul, mach, macl, r0-r15, fr0-fr15, xf0-xf15

and goes on. That is the state a port's runtime has to set up in place of the BIOS, and the state from which the
decomp's simulator (tools/sim/sh4sim.py, "dump") can run the game's first functions. The hook is where the recompiler
meets an address it has no block for, which for the entry is the moment before its first instruction runs.
"""
import pathlib
import sys

p = pathlib.Path("core/hw/sh4/dyna/driver.cpp")
if not p.exists():
    sys.exit("flycast_entry.py: run it in a Flycast source tree (no core/hw/sh4/dyna/driver.cpp here)")
s = p.read_text()
if "pnd_entry" in s:
    sys.exit("flycast_entry.py: driver.cpp has it already")
old = """DynarecCodeEntryPtr DYNACALL rdv_FailedToFindBlock(u32 pc)
{
"""
new = """// Pinedra (local, for measurements only; tools/decomp/flycast_entry.py): PND_ENTRY=ADDR saves the machine the first time the
// SH-4 is about to run code at ADDR (a NAOMI game's entry: the state its BIOS hands over) into PND_TADUMP_DIR: entry_ram.bin,
// entry_aram.bin, entry_regs.txt
#include "hw/aica/aica_if.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
static void pnd_entry(u32 pc)
{
	static u32 want;
	static int state;
	if (state == 0) {
		const char *e = getenv("PND_ENTRY");
		want = e ? (u32)strtoul(e, nullptr, 16) : 0;
		state = want ? 1 : 2;
	}
	if (state != 1 || ((pc ^ want) & 0x1FFFFFFF))
		return;
	state = 2;
	const char *dir = getenv("PND_TADUMP_DIR");
	if (!dir)
		dir = ".";
	char path[512];
	snprintf(path, sizeof path, "%s/entry_ram.bin", dir);
	if (FILE *f = fopen(path, "wb")) { fwrite(&mem_b[0], 1, RAM_SIZE, f); fclose(f); }
	snprintf(path, sizeof path, "%s/entry_aram.bin", dir);
	if (FILE *f = fopen(path, "wb")) { fwrite(&aica::aica_ram[0], 1, ARAM_SIZE, f); fclose(f); }
	snprintf(path, sizeof path, "%s/entry_regs.txt", dir);
	if (FILE *f = fopen(path, "w")) {
		fprintf(f, "pc %08x\\npr %08x\\nsr %08x\\ngbr %08x\\nvbr %08x\\nfpscr %08x\\nfpul %08x\\nmach %08x\\nmacl %08x\\n", pc, Sh4cntx.pr,
				Sh4cntx.sr.getFull(), Sh4cntx.gbr, Sh4cntx.vbr, Sh4cntx.fpscr.full, Sh4cntx.fpul, Sh4cntx.mac.h, Sh4cntx.mac.l);
		for (int i = 0; i < 16; i++)
			fprintf(f, "r%d %08x\\n", i, Sh4cntx.r[i]);
		for (int i = 0; i < 16; i++) { u32 v; memcpy(&v, &Sh4cntx.fr[i], 4); fprintf(f, "fr%d %08x\\n", i, v); }
		for (int i = 0; i < 16; i++) { u32 v; memcpy(&v, &Sh4cntx.xf[i], 4); fprintf(f, "xf%d %08x\\n", i, v); }
		fclose(f);
	}
	fprintf(stderr, "pnd_entry: %08x: RAM (%u bytes), sound RAM and the registers saved in %s\\n", pc, (unsigned)RAM_SIZE, dir);
}

DynarecCodeEntryPtr DYNACALL rdv_FailedToFindBlock(u32 pc)
{
	pnd_entry(pc);
"""
if s.count(old) != 1:
    sys.exit("flycast_entry.py: rdv_FailedToFindBlock not found as expected")
p.write_text(s.replace(old, new))
print("flycast_entry.py: core/hw/sh4/dyna/driver.cpp patched")
