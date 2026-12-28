"""A program's own lines in MiSTer's OSD (core 0.3.0, interface level 22; doc/CORE.md section 6): the core's string
in its two parts (fpga/mkconfstr.py), the kit's file of the core's own lines behind a port's, and the kit's calls
that read a line while the port runs (tools/vr2/port_kit/port/runtime/pnd_osd.c). The copy into the string is
sim/osd_lines' and sim/own_ctl's."""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
MK = os.path.join(ROOT, "fpga", "mkconfstr.py")
KIT = os.path.join(ROOT, "tools", "vr2", "port_kit", "port")
sys.path.insert(0, os.path.join(ROOT, "tests", "osd"))
import main_menu  # noqa: E402  (main's two counts of the menu's lines)

HEAD = 96                                          # the string's characters that are the core's alone
ROOM = 1024 - HEAD - 1                             # a program's text, and its zero
MASKS = tuple(a | b for b in (0, 32) for a in (0, 1, 2, 3))     # the daemon's bits 0 and 1, the VR2 build's bit 5


def string_of(*more):
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "s.hex")
        subprocess.run([sys.executable, MK, os.path.join(ROOT, "fpga", "confstr", "pinedra.txt"), out, *more],
                       check=True, stdout=subprocess.DEVNULL, cwd=d)
        b = bytes(int(l, 16) for l in open(out))
        rest = open(os.path.join(d, "rest.txt")).read() if "--rest" in more else None
    return b[:b.index(0)].decode("ascii"), b, rest


def test_the_strings_two_parts():
    for more in ((), ("--name", "Pinedra VR2 A"), ("--name", "Twenty characters ok")):
        s, b, _ = string_of(*more)
        head, rest = s[:HEAD], s[HEAD:]
        assert head.endswith(";") and rest, more
        items = head.split(";")[2:-1]              # behind the name and the core's own options field
        assert re.fullmatch(r"(?:[Hh].)*-\.*", items[-1]), "%s: the core's part ends with its filled separator" % (more,)
        assert not any(i.lstrip("HhDd0123456789").startswith(("J", "j", "V", "I")) for i in items), more
        tail = rest.split(";")
        assert [i[:2] for i in tail[-3:]] == ["J,", "jn", "V,"], "%s: what main does not draw stands at the end" % (more,)
        assert all(items) and all(tail), "%s: an empty item ends main's reading of the menu" % (more,)
        assert len(rest) <= ROOM and len(b) == 1024 and not any(b[len(s):]), more
        assert main_menu.in_step(s, MASKS) is None, "%s: %s" % (more, main_menu.in_step(s, MASKS))


def test_main_takes_the_line_it_draws():
    """The check itself: an item main does not draw, before a line, puts the lines behind it out of step."""
    assert main_menu.in_step("X;;O[1],A,B,C;O[2],D,E,F;J,A;") is None
    assert "line 1" in main_menu.in_step("X;;O[1],A,B,C;J,A;O[2],D,E,F;")


def test_the_builder_refuses_an_order_main_gets_wrong():
    with tempfile.TemporaryDirectory() as d:
        for text, why in (("Pinedra X;;-;\n@lines\nJ,A;\nO[1],A,B,C;\n", "does not draw"),
                          ("Pinedra X;;-;\nJ,A;\n@lines\nO[1],A,B,C;\n", "separator"),
                          ("Pinedra X;;O[1],A,B,C;\n@lines\nJ,A;\n", "separator")):
            src = os.path.join(d, "bad.txt")
            open(src, "w").write(text)
            r = subprocess.run([sys.executable, MK, src, os.path.join(d, "bad.hex")], capture_output=True, text=True, cwd=d)
            assert r.returncode != 0 and why in r.stderr, (text, r.stderr)


def test_the_kits_lines_are_the_cores():
    s, _, rest = string_of("--rest", "rest.txt")
    committed = open(os.path.join(KIT, "mister", "osd_rest.txt")).read()
    assert rest == committed, "port_kit/port/mister/osd_rest.txt: write it again with fpga/mkconfstr.py --rest"
    lines = "".join(l.strip() for l in committed.splitlines() if l.strip() and not l.startswith("#"))
    assert lines.rstrip(";") == s[HEAD:].rstrip(";")


STAND_INS = r"""
#include <stdio.h>
#include <stdlib.h>
#include "dev.h"
#include "pnd_runtime.h"
static int have, level = 22;
static uint64_t opt, pul;
pnd_dev *pnd_vr2_dev(void) { return have ? (pnd_dev *)&have : 0; }
int dev_emulated(const pnd_dev *d) { (void)d; return 0; }
uint32_t dev_core_version(const pnd_dev *d) { (void)d; return (uint32_t)level; }
uint64_t dev_osd_word(pnd_dev *d, int which) { (void)d; return which ? pul : opt; }
int main(void)
{
    /* before the core is open: the choices the start passed on, one past its choices as the first */
    printf("%d %d %d %d %d %d\n", pnd_osd_value("Detail"), pnd_osd_value("sound"), pnd_osd_value("coin"),
           pnd_osd_pressed("coin"), pnd_osd_pressed("detail"), pnd_osd_value("none"));
    /* the core's words: an option's bits; a press is a flip of its bit, the first against the start's word */
    have = 1; opt = 1ull << 25 | 1ull << 27; pul = 0;
    printf("%d %d %d ", pnd_osd_value("detail"), pnd_osd_value("sound"), pnd_osd_pressed("coin"));
    pul = 1ull << 28; opt = 3ull << 25;
    printf("%d %d %d\n", pnd_osd_pressed("coin"), pnd_osd_pressed("coin"), pnd_osd_value("detail"));
    /* a core that takes no lines is not asked for its words */
    level = 20; opt = 0;
    printf("%d %d\n", pnd_osd_value("detail"), pnd_osd_pressed("coin"));
    return 0;
}
"""


def test_the_kits_calls():
    cc = shutil.which("cc") or shutil.which("gcc")
    if not cc:
        return                                     # no compiler here: the build of a port is the check then
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "t.c"), "w").write(STAND_INS)
        exe = os.path.join(d, "t")
        subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-I", os.path.join(ROOT, "driver", "src"),
                        "-I", os.path.join(KIT, "runtime"), os.path.join(d, "t.c"),
                        os.path.join(KIT, "runtime", "pnd_osd.c"), "-o", exe, "-lpthread"], check=True)
        env = dict(os.environ, PND_OSD_MAP="detail:25:2:3,sound:27:1:2,coin:28:0:0,bad", PND_OSD_PULSED="0x10000000",
                   PND_OSD_DETAIL="2", PND_OSD_SOUND="7")
        out = subprocess.run([exe], check=True, capture_output=True, text=True, env=env).stdout.split("\n")
        assert out[0] == "2 0 -1 0 -1 -1", out
        assert out[1] == "1 1 1 1 0 0", out        # a press is a flip, against the start's word first: two, then none
        assert out[2] == "2 0", out
