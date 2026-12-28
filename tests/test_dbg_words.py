"""tools/vr2/dbg_words.py names the command processor's states by their numbers (the control block's 0x2020
[63:58]): its list is rtl/core/cmd_proc.sv's, state for state. A state put into the middle of the source's list
moves every number behind it (S_IFL with level 2, S_LINES with level 3), and the tool must hear of it."""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "tools", "vr2"))
import dbg_words  # noqa: E402


def test_the_states_are_the_sources():
    src = open(os.path.join(ROOT, "rtl", "core", "cmd_proc.sv"), encoding="utf-8").read()
    m = re.search(r"typedef enum logic \[5:0\] \{(.*?)\} st_t;", src, re.S)
    assert m, "rtl/core/cmd_proc.sv: the sequencer's states not found"
    states = [s.strip() for s in m.group(1).replace("\n", " ").split(",") if s.strip()]
    assert states == dbg_words.CP, "tools/vr2/dbg_words.py: CP is not the source's list (a new state: SINCE too)"
    assert all(n in states for n in dbg_words.SINCE)


def test_a_level_names_its_own_states():
    poll = dbg_words.CP.index("S_POLL")                       # its number at level 3, and at level 2 (S_LINES is behind it)
    assert "S_POLL " in dbg_words.cp(poll << 58, 3) and "S_POLL " in dbg_words.cp(poll << 58, 2)
    assert "S_POLL " in dbg_words.cp((poll - 1) << 58, 1)     # level 1 has no S_IFL before it
    assert "S_LINES " in dbg_words.cp((poll + 1) << 58, 3) and "S_POLL_RX " in dbg_words.cp((poll + 1) << 58, 2)
    assert "S_IFL " in dbg_words.cp(3 << 58, 2) and "S_CLR " in dbg_words.cp(3 << 58, 1)
