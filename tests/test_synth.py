"""The synthetic frames (tools/vr2/synth_frames.py): the same bytes everywhere, within what the core holds, and between
them every parameter kind of SPEC_VR2 §3. The self-test's packed file (tools/vr2/selftest_pack.py) is made from them:
a change here means packing it again."""

import hashlib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools", "vr2"))
import synth_frames as S                                            # noqa: E402
from pinedra.vr2 import ta as TA                                    # noqa: E402

# the parameters and register blocks of every frame, in order; the two texture memories. Changed on purpose with the
# frames (the numbers come from the generator written out in synth_frames.py, the texels from a hash: no library's
# random numbers, no sine or logarithm, so they do not depend on the Python or the machine)
FRAMES = "4488180d93ee940c83ab20c8fd478a72f2a1266d5f6107ce182b6da2c2f7ccdf"
MEMORY8 = "c721aa229d90af7db139b2c18fd92905e43f70915991aec76839c3f4f2b521f5"
MEMORY16 = "d4081bd472fe17a320db0caeead7ac86faa10faa04b16830280633d18aab2229"


def test_frames_are_the_same_bytes_everywhere():
    h = hashlib.sha256()
    for n in S.NAMES + ["known_" + f[0] for f in S.KNOWN]:
        ta, regs, _ = S.build(n)[1].parts()
        h.update(ta)
        h.update(regs)
    assert h.hexdigest() == FRAMES
    assert hashlib.sha256(S.texture_memory(False)).hexdigest() == MEMORY8
    assert hashlib.sha256(S.texture_memory(True)).hexdigest() == MEMORY16


def opened(ta):
    """the lists a frame opens, in order: the list type of each first global parameter after an end of list"""
    trace = []
    TA.parse(ta, bytes(0x2000), bytes(0x800000), trace=lambda tag, w: trace.append((tag, w[0] if w else None)))
    out, closed = [], True
    for tag, lst in trace:
        if tag == "EOL":
            closed = True
        elif closed and tag in ("HDR", "MVH"):
            out.append(lst)
            closed = False
    return tuple(out)


def test_frames_cover_the_parameters_and_fit_the_core():
    kinds, formats, lists, sprites, volumes, orders = set(), set(), set(), 0, 0, set()
    for n in S.NAMES:
        s = S.build(n)[1]
        ta, regs, vram = s.parts()
        orders.add(opened(ta))
        assert s.changes <= S.STATES_MAX and len(ta) % 32 == 0 and len(ta) < 4 << 20
        f = TA.parse(ta, regs, vram)
        assert f.stats["unknown"] == 0
        kinds |= set(f.stats["vertex_kinds"])
        sprites += sum(f.stats["sprites"])
        volumes += f.stats["modvol_triangles"][0]
        lists |= set(k for k, l in enumerate(f.lists) if l)
        for st in f.states:
            if st.textured:
                tcw = st.tcw
                formats.add(((tcw >> 27) & 7, (tcw >> 30) & 1, tcw >> 31, (tcw >> 26) & 1 if (tcw >> 27) & 7 < 5 else 0))
        # the background plane's corners alike: the core fills it with one colour (doc/VR2_RTL.md R4)
        assert len(set(v.base for v in f.background)) == 1
    assert kinds == set(range(15)) and lists == {0, 1, 2} and sprites > 200 and volumes > 400
    # the lists in the order of their numbers (punch-through last) and with punch-through before translucent
    assert {(0, 1, 2, 3, 4), (0, 2, 4), (0, 4, 2)} <= orders
    # every format but the bump map's twiddled, VQ and mipped where the chip has it, the 16-bit ones and YUV in rows
    assert {(0, 0, 0, 0), (1, 0, 0, 0), (2, 0, 0, 0), (4, 0, 0, 0), (5, 0, 0, 0), (6, 0, 0, 0),
            (0, 1, 0, 0), (1, 1, 0, 0), (2, 1, 0, 0), (0, 0, 1, 0), (1, 1, 1, 0), (5, 0, 1, 0), (6, 0, 1, 0),
            (0, 0, 0, 1), (1, 0, 0, 1), (2, 0, 0, 1), (3, 0, 0, 1)} <= formats


def test_known_frames_hold_what_the_core_differs_in():
    # each for one reason: the background plane's corners, the three texture cases
    f = TA.parse(*S.build("known_plane")[1].parts())
    assert len(set(v.base for v in f.background)) == 3
    assert len([t for t in S.TEXTURES if S.differs(t)]) == 4 and not any(S.differs(t) for t in S.PLAIN + S.MIPPED)
