#!/bin/sh
# Pinedra Collection's daemon starts this with the SPEC VR2 core loaded (its cores.txt line names the folder and
# "adjust"): the analog picture's width, set by eye with adjust.py beside it. Its status is the tool's: 0 after a
# save or a return without one, 75 when the core was taken away.
cd "$(dirname "$0")" || exit 1
exec python3 adjust.py "$@"
