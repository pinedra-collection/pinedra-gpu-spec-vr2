"""A ring packet's length is counted in three places that must agree: the specification's tables (SPEC section 7.2
in the model's commands.py, SPEC_VR2 section 2), the core's command processor (rtl/core/cmd_proc.sv, pkt_len) and the
device layer (driver/src/dev.c, pnd_packet_len), which keeps a packet whole at the ring's end by its count. A driver
that counts a packet too short takes its later words for opcodes and can put NOPs into its middle there: the fault
found on 2026-12-26 in the ES2 profile's driver of Pinedra GPU (its table had a three-word packet as one word). Until
then this device layer read its table with the opcode's low three bits, which gave VR2_TA_FRAME (0x09) its two words
only because opcode 1 has two as well.

The check with the device layer itself (emulated, built for this machine): tests/dev/ring_end.c."""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "model"))
from pinedra.commands import PACKET_WORDS  # noqa: E402
from pinedra.vr2.lists import OP_VR2_FRAME, OP_VR2_TA_FRAME  # noqa: E402

SPEC = dict(PACKET_WORDS)
SPEC[OP_VR2_FRAME] = 2
SPEC[OP_VR2_TA_FRAME] = 2
CASES = 19 * 12 * 2             # ring_end.c's nineteen opcodes, 1 to 12 words left, alone and behind three packets


def spec_words(op):
    return SPEC.get(op, 1)


def core_words():
    src = open(os.path.join(ROOT, "rtl", "core", "cmd_proc.sv"), encoding="utf-8").read()
    m = re.search(r"function automatic logic \[3:0\] pkt_len\(input logic \[7:0\] o\);(.*?)endfunction", src, re.S)
    assert m, "rtl/core/cmd_proc.sv: pkt_len not found"
    named = {int(a, 16): int(b) for a, b in re.findall(r"8'h([0-9A-Fa-f]{2}):\s*return 4'd(\d+);", m.group(1))}
    other = re.search(r"default:\s*return 4'd(\d+);", m.group(1))
    assert named and other, "rtl/core/cmd_proc.sv: pkt_len is not the case list this test reads"
    return [named.get(op, int(other.group(1))) for op in range(256)]


def ring_end(lengths):
    """The device layer's own count of each opcode, the fail lines, the number of checks; None without a compiler."""
    cc = shutil.which("cc") or shutil.which("gcc")
    if not cc:
        return None
    with tempfile.TemporaryDirectory() as d:
        exe = os.path.join(d, "ring_end")
        subprocess.run([cc, "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-I", os.path.join(ROOT, "driver", "src"),
                        os.path.join(ROOT, "tests", "dev", "ring_end.c"), os.path.join(ROOT, "driver", "src", "dev.c"),
                        "-o", exe, "-lpthread"], check=True)
        out = subprocess.run([exe, *[str(n) for n in lengths]], check=True, capture_output=True, text=True).stdout
    lines = out.strip().split("\n")
    own = [int(ln.split()[2]) for ln in lines if ln.startswith("len ")]
    fails = [ln for ln in lines if ln.startswith("fail ")]
    last = lines[-1].split()
    assert last[0] == "checks" and int(last[3]) == len(fails), lines[-1]
    return own, fails, int(last[1])


def test_the_specifications_table():
    """SPEC_VR2 section 2's rows are the model's two packets."""
    text = open(os.path.join(ROOT, "doc", "SPEC_VR2.md"), encoding="utf-8").read()
    sec = text[text.index("## 2. Commands"):text.index("The frame descriptor")]
    rows = {int(a, 16): int(n) for a, n in re.findall(r"^\| 0x([0-9A-Fa-f]{2}) \| `\w+` \| (\d+) \|", sec, re.M)}
    assert rows == {OP_VR2_FRAME: 2, OP_VR2_TA_FRAME: 2}, rows


def test_the_core_counts_as_the_specification():
    core = core_words()
    for op in range(256):
        if op == OP_VR2_FRAME:
            # the core does not take the model's list frames: it passes the packet over as two unknown one-word
            # packets (SPEC_VR2 section 7), its second word being an address of the window (top byte 0x30 to 0x3F)
            assert core[op] in (1, 2), core[op]
            assert all(core[b] == 1 for b in range(0x30, 0x40))
        else:
            assert core[op] == spec_words(op), "opcode 0x%02X: the core counts %d words, the specification %d" \
                % (op, core[op], spec_words(op))


def test_the_device_layer_counts_as_the_specification():
    r = ring_end([spec_words(op) for op in range(256)])
    if r is None:
        return                                     # no compiler here: the build of a port is the check then
    own, fails, checks = r
    assert own == [spec_words(op) for op in range(256)], \
        ["0x%02X: %d, not %d" % (op, own[op], spec_words(op)) for op in range(256) if own[op] != spec_words(op)]
    assert checks == CASES, checks
    assert not fails, fails[:8]


def test_the_check_finds_a_packet_counted_too_short():
    """The ES2 fault's kind, made here by telling the check that an opcode the device layer counts as one word has
    three: its packet must be found cut at the ring's end (1 or 2 words left), and no other opcode's."""
    lengths = [spec_words(op) for op in range(256)]
    lengths[0x0A] = 3
    r = ring_end(lengths)
    if r is None:
        return
    own, fails, checks = r
    assert own[0x0A] == 1 and checks == CASES
    assert fails and all(ln.startswith("fail op 0a, 3 words, ") for ln in fails), fails[:8]
    left = {int(re.search(r"(\d+) left", ln).group(1)) for ln in fails}
    assert {1, 2} <= left, sorted(left)


def test_both_walkers_use_the_one_count():
    src = open(os.path.join(ROOT, "driver", "src", "dev.c"), encoding="utf-8").read()
    assert src.count("pnd_packet_len(words[j])") == 2          # submit_words and dev_submit's queue items
    assert len(re.findall(r"pnd_packet_words\[", src)) == 2    # the table and pnd_packet_len's read of it
    assert ">> 24) & 7]" not in src
