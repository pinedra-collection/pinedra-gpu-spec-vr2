# tools/decomp

Tools for decompiling NAOMI and Dreamcast titles (`doc/DECOMP.md` is the method; this is what each tool takes and
gives). They add to the pipeline the decomps come from (dc-decomp-kickoff, whose own tools are in every decomp's
`tools/`); nothing here replaces one of those. Plain Python, no dependencies. Nothing of a game is written into this
repository: every tool writes where it is told.

| tool | takes | gives |
|---|---|---|
| `naomi_rom.py SET.zip OUTDIR` | a NAOMI ROM set (the layout of `crzytaxi` is built in; `--layout FILE` for another) | `rom.bin` (the board's address space), `header.txt`, `regions.txt`, `game.bin` with `BASE`, `test.bin` with `TEST_BASE` |
| `sibling_match.py SIBLING_DIR SIBLING_BIN TARGET_BIN TARGET_BASE [OUT.tsv [MAP.tsv]]` | a finished decomp, its executable, another program as it lies in RAM | each of the decomp's functions with where it is in the other program (same, masked, near, part, nothing); the address map the found ones give |
| `carry_names.py SIBLING_DIR SIBLING.tsv MAP.tsv TARGET_REPO OUTDIR [--skip REGEX]` | the two files above, the other program's decomp tree | `names.map` for the pipeline's `tools/common/rename.py`, `candidates.txt` for its `tools/common/boundaries.py`, `globals.txt`, `carried.tsv` (where each name came from), `report.txt` (what was left out and why) |
| `port_check/port_check.py` | run in the root of a decomp with a port | the port with the check of `port_check/pnd_check.c` in it: `PORT_CHECK=N` runs the game's main in the port's interpreter and compares the first N calls of every function, the original's bytes against the C, at the states the game reaches |
| `port_equiv_fix.py` | run in the root of a decomp that is to receive C from a sibling decomp | that tree's copies of the pipeline's `tools/4-boosts/port_equiv.py` and `tools/1-2-baseline/sdk_masked.py` repaired (where a pc-relative load reads in a function at 2 mod 4) and made to give more and claim less: the address map by votes, look-alikes placed by their callers, constants compared, only the same code carried, the audit below before the proof (the script's header has each) |
| `carry_audit.py SOURCE_REPO DEST_REPO [--fix] [FILE.c ...]` | two decomps, the second with C carried from the first | what the proof does not see in carried C: an address the code makes relative to itself (mova), an address it adds up from a pool word and a distance, a constant the two copies load differently; `--fix` writes the destination's where one reading is left, in the C and in the function's cases |
| `flycast_entry.py` | run in a Flycast source tree | Flycast with `PND_ENTRY=ADDR`: system RAM, sound RAM and the SH-4's registers saved (into `PND_TADUMP_DIR`) the first time code at ADDR is about to run: the state a NAOMI BIOS hands its game |
| `entry_recipe.py make RAM ARAM REGS BIOS ROM OUT` | the state `flycast_entry.py` saved, the BIOS ROM, the game's ROM image (`naomi_rom.py`'s `rom.bin`) | a recipe: the state as copies out of the two ROMs and the words found in neither, with its checksums. `apply RECIPE BIOS ROM OUTDIR` builds the state again from a player's ROMs (`doc/PORTING.md` 15.4) |

## An arcade title beside its Dreamcast decomp, start to baseline

As done for Crazy Taxi (`doc/DECOMP.md` section 7). `K` is a clone of dc-decomp-kickoff, `S` the Dreamcast decomp with
its `1ST_READ.BIN` in place, `W` a work folder, `R` the new tree.

    python3 tools/decomp/naomi_rom.py crzytaxi.zip $W                       # the header, game.bin, BASE
    python3 tools/decomp/sibling_match.py $S $S/1ST_READ.BIN $W/game.bin $(cat $W/BASE) $W/sibling.tsv $W/map.tsv

    # the functions: Ghidra in the kickoff's image (amd64), then its own follow-ups
    cp $W/game.bin $W/ghidra/1ST_READ.BIN
    docker run ... dc-ghidra /work proj -import /work/1ST_READ.BIN -overwrite -loader BinaryLoader \
        -loader-baseAddr 0x$(cat $W/BASE) -processor SuperH4:LE:32:default -scriptPath /scripts \
        -preScript DcPre.java -postScript DcReport.java /work/report.txt
    grep -E '^(F [0-9a-f]{8} [0-9]+ [^ ]+$|[^F])' report.txt > report1.txt  # a string's second line is no function
    python3 $K/scripts/tools/1-2-baseline/seed_funcs.py $W/game.bin $(cat $W/BASE) report1.txt > seeds.txt
    # ... the analysis again with -preScript SeedFuncs.java /work/seeds.txt after DcPre.java

    # the tree: the kickoff's template and tools, the image as 1ST_READ.BIN, then
    python3 tools/1-2-baseline/split_asm.py 1ST_READ.BIN $(cat BASE) report.txt .
    python3 tools/common/boundaries.py --discover --apply
    python3 tools/1-2-baseline/checksizes.py --extend --write

    # the names
    python3 tools/decomp/carry_names.py $S $W/sibling.tsv $W/map.tsv $R $W/names --skip '^(ADX|adx|gd|bu[A-Z]|pd[A-Z])'
    (cd $R && python3 tools/common/rename.py $W/names/names.map --apply \
           && python3 tools/common/boundaries.py $W/names/candidates.txt --apply \
           && python3 tools/1-2-baseline/split_asm.py 1ST_READ.BIN $(cat BASE) functions.txt .)

## The sibling's proven C into the new tree

Needs a Katana SDK (`SDK_PATH` in both trees' `.env`) and the pipeline's `dc-tools` image, so on an amd64 machine.

    cd $R && mkdir -p src tests docs
    python3 <this repo>/tools/decomp/port_equiv_fix.py          # once: patches this tree's copies of the pipeline's tools
    python3 tools/4-boosts/port_equiv.py $S . --tag dc          # again until it adds nothing
    python3 <this repo>/tools/decomp/carry_audit.py $S .        # what is left to look at
    python3 tools/1-2-baseline/split_asm.py 1ST_READ.BIN $(cat BASE) functions.txt . && bash build.sh    # the names changed: MATCH

`state/port-log/` has what the checker said about each carried file, `state/port-failed/` the files it could not
compile. A function "not found in the destination" has no copy with the same code: its C in the sibling is the draft
for the agentic step.

## The check in a port

    cd <the decomp>                       # with port/ and tools/10-port
    python3 <this repo>/tools/decomp/port_check/port_check.py
    docker run --rm -v "$PWD":/work -w /work $PORT_IMAGE python3 tools/10-port/native_build.py --keep-objects
    PORT_CHECK=3 "build/native/<name>" --data build/native/data --headless --keys 400:A,700:A --seconds 1500
    # a difference to be judged: run again with PORT_CHECK_SAVE=<function> PORT_CHECK_SAVE_DIR=DIR, then
    python3 <this repo>/tools/decomp/port_check/check_repro.py . DIR/<function>.1

`check.log` has each difference as it is found, `check.tsv` a line a function at the end, the summary goes to stderr.
A difference is one of three kinds: RAM or XMTRX differs and nothing but the game's code was in the call (the C is
wrong, or the check is); the same with the runtime or a device in the call (expected where the runtime stands in for
hardware); only the value returned differs (a function that returns nothing, typed `int` by the decomp).
`check_repro.py` runs a saved call in the decomp's own simulator, the reference, and says whether it agrees with the
port's interpreter (then the C is what differs) or with the C (then the interpreter is wrong).
