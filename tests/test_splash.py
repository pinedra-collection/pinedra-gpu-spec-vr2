"""The start animation's tables in the port kit (tools/vr2/port_kit/port/runtime) are what tools/vr2/splash makes of
its sources: the shapes of the artwork (art.py: every letter cut into triangles that cover it once, which its main()
asserts for each), the sound's samples as the runtime unpacks them."""

import contextlib
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SPLASH = os.path.join(HERE, "..", "tools", "vr2", "splash")
KIT = os.path.join(HERE, "..", "tools", "vr2", "port_kit", "port", "runtime")
sys.path.insert(0, SPLASH)
import art                                                          # noqa: E402
import sound                                                        # noqa: E402


def test_shapes_table_is_the_artwork():
    out, err = io.StringIO(), io.StringIO()
    argv = sys.argv
    sys.argv = ["art.py"]
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            art.main()
    finally:
        sys.argv = argv
    assert out.getvalue() == open(os.path.join(KIT, "pnd_splash_art.h")).read()
    # four pens, the wordmark's seven letters, SPEC, VR and the 2
    assert err.getvalue().startswith("4 pens, 14 letters, ")


def test_sound_table_unpacks():
    h = open(os.path.join(KIT, "pnd_splash_snd.h")).read()
    d = {k: int(v) for k, v in re.findall(r"#define (SND_\w+) (-?\d+)", h)}
    body = h[h.index("snd_data["):]
    data = [int(v) for v in re.findall(r"\d+", body[body.index("{"):])]
    assert int(re.search(r"snd_data\[(\d+)\]", h).group(1)) == len(data) and d["SND_SAMPLES"] == 2 * len(data)
    # three seconds of the animation's four, from its first tenth of a second
    assert d["SND_FIRST"] < 4800 and 2.5 * 48000 < d["SND_SAMPLES"] < 3.5 * 48000
    pred, idx, peak, last = d["SND_PRED"], d["SND_INDEX"], 0, 0
    for i in range(d["SND_SAMPLES"]):
        pred, idx = sound.step(data[i >> 1] >> (4 if i & 1 else 0) & 15, pred, idx)
        peak = max(peak, abs(pred))
        last = pred
    # a voice near full level, and silence at the end (the fade)
    assert 16000 < peak <= 32767 and abs(last) < 600
