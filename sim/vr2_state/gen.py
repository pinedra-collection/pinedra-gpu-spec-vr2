"""sim/vr2_state: random polygon headers for vr2_state (hdr.txt), then the check of its snapshots (out.txt) against the
model: the depth test and write, the alpha test and blending of each list (render.py raster), the shading mode's
combiner on random colours (texenv_combine as render.py calls it), the texture's fields, filtering by level (native_levels
against Pinedra's select_levels with the snapshot's filters) and every level's address (native_desc's tops).
  python3 gen.py gen N SEED     python3 gen.py check"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "model"))
from pinedra.vr2 import frame as P                                  # noqa: E402
from pinedra.vr2 import texture as T                                # noqa: E402
from pinedra.vr2.ta import TaState                                  # noqa: E402
from pinedra.vr2.render import SHADING, blend_state                 # noqa: E402
from pinedra.texenv import texenv_combine, compare                  # noqa: E402
from pinedra.texture import select_levels                           # noqa: E402
from pinedra.state import BLEND, TextureDescriptor                  # noqa: E402

VRAM_AT, BIN_BASE = 0x2C000000, 0x24000000


def gen(n, seed):
    rnd = random.Random(seed)
    tc = rnd.getrandbits(5)
    aref = rnd.getrandbits(8)
    fogc = rnd.getrandbits(24)
    lines = [f"C {VRAM_AT:08x} {BIN_BASE:08x} {tc:08x} {aref:02x} {fogc:06x}"]
    last = None
    for _ in range(n):
        if last is not None and rnd.random() < 0.3:
            l, pcw, isp, tsp, tcw = last
            if rnd.random() < 0.5:                  # a change the state does not read
                pcw ^= 1 << rnd.choice((0, 1, 18, 19, 29))
                isp ^= 1 << rnd.choice((0, 5, 20, 25))
        else:
            l = rnd.choice((0, 2, 4))
            pcw = rnd.getrandbits(32)
            isp = rnd.getrandbits(32)
            tsp = rnd.getrandbits(32)
            tcw = rnd.getrandbits(32)
            if rnd.random() < 0.5:
                tsp = (tsp & ~0x3F) | (rnd.choice((0, 1, 2, 3, 4, 5, 6, 7)) * 9)    # square textures often
        last = (l, pcw, isp, tsp, tcw)
        lines.append(f"H {l} {pcw:08x} {isp:08x} {tsp:08x} {tcw:08x}")
    open("hdr.txt", "w").write("\n".join(lines) + "\n")


def check():
    hl = open("hdr.txt").read().split("\n")
    _, va, bb, tc, aref, fogc = hl[0].split()
    tc, aref, fogc = int(tc, 16), int(aref, 16), int(fogc, 16)
    hdrs = [tuple(int(x, 16) if i else int(x) for i, x in enumerate(h.split()[1:])) for h in hl[1:] if h]
    out = [o.split() for o in open("out.txt").read().split("\n") if o]
    rnd = random.Random(5)
    errs, snaps, prev_key, prev_idx, next_idx = 0, 0, None, None, 4095
    i = 0
    st_of = {}

    def err(msg):
        nonlocal errs
        errs += 1
        if errs < 20:
            print("ERROR", msg)

    for h in hdrs:
        l, pcw, isp, tsp, tcw = h
        while out[i][0] != "S":
            i += 1
        _, idx, tex, ua = out[i]
        idx, tex, ua = int(idx), int(tex), int(ua)
        i += 1
        st = TaState.of(pcw, isp, tsp, tcw)
        key = (l, (pcw >> 2) & 63, isp >> 26, tsp, tcw if pcw & 8 else 0)
        if key != prev_key:
            exp_idx = next_idx
            next_idx = max(next_idx - 1, 2048)
        else:
            exp_idx = prev_idx
        prev_key, prev_idx = key, exp_idx
        # the index the triangles carry: the snapshot's place, and the list's class in bits 13:12 for the binner
        # (0 opaque, 1 punch-through, 3 translucent: rtl/core/binner.sv)
        cls = 1 if l == 4 else 3 if l == 2 else 0
        if (idx, tex, ua) != (exp_idx | (cls << 12), st.textured, st.use_alpha):
            err(f"header {h}: S {idx} {tex} {ua}, expected {exp_idx | (cls << 12)} {st.textured} {st.use_alpha}")
        idx &= 0xFFF
        if idx in st_of and st_of[idx] == key:
            continue
        st_of[idx] = key
        # the snapshot
        while out[i][0] != "W":
            i += 1
        addr = int(out[i][1], 16)
        beats = [int(out[i + 1 + k][1], 16) for k in range(32)]
        i += 33
        levels = []
        while i < len(out) and out[i][0] == "L":
            levels.append(int(out[i][2], 16))
            i += 1
        snaps += 1
        if addr != (BIN_BASE >> 3) + idx * 32:
            err(f"snapshot {idx} at {addr:x}")
        regs = []
        for b in beats[:16]:
            regs += [b & 0xFFFFFFFF, b >> 32]
        td = []
        for b in beats[16:20]:
            td += [b & 0xFFFFFFFF, b >> 32]
        lst = {0: P.OPAQUE, 2: P.TRANS, 4: P.PUNCH}[l]
        d = regs[3]
        exp_d = (1, st.depth, st.zwrite) if lst == P.OPAQUE else (1, P.GEQUAL, 1 if lst == P.PUNCH else 0)
        if (d & 1, (d >> 1) & 7, (d >> 4) & 1) != exp_d:
            err(f"{h}: depth {d:x}, expected {exp_d}")
        a = regs[8]
        clear0 = lst == P.TRANS and st.src == P.SRC_ALPHA and st.dst in (P.INV_SRC_ALPHA, P.ONE)
        for al in range(256):
            model_skip = (lst == P.PUNCH and al < aref) or (clear0 and al == 0)
            rtl_pass = not (a & 1) or compare((a >> 1) & 7, al, (a >> 8) & 255)
            if rtl_pass == model_skip:
                err(f"{h}: alpha test {a:x} at {al}")
                break
        b = regs[9]
        exp_b = 0 if lst == P.OPAQUE else blend_state(st).regs[BLEND]
        if (b if b & 1 else 0) != exp_b:
            err(f"{h}: blend {b:x}, expected {exp_b:x}")
        exp_fog = (1 if st.fog == P.FOG_TABLE else 0) | (2 if st.fog == P.FOG_TABLE2 else 0)
        if regs[13] != exp_fog or regs[14] != (((fogc & 255) << 16) | (fogc & 0xFF00) | (fogc >> 16)):
            err(f"{h}: FOG {regs[13]:x} FOG_COLOR {regs[14]:06x}, expected {exp_fog} from {fogc:06x}")
        if regs[2] != ((1 << 8) if lst == P.TRANS else 0):
            err(f"{h}: CULL {regs[2]:x}")
        # the Shadow bit, but not under table 2 fog (SPEC_VR2 6.11, PV20)
        exp_sf = 0xFFFF0000 if lst == P.TRANS else (0x01FF000F | ((((pcw >> 7) & 1) and st.fog != P.FOG_TABLE2) << 8))
        exp_so = 0 if lst == P.TRANS else (2 << 6)
        if regs[6] != exp_sf or regs[7] != exp_so:
            err(f"{h}: stencil {regs[6]:08x} {regs[7]:x}, expected {exp_sf:08x} {exp_so:x}")
        if regs[4] or regs[5] or regs[0] != 0 or regs[1] != 0xFFFFFFFF or regs[12] != 0xF:
            err(f"{h}: fixed registers {regs[:16]}")
        if st.textured:
            if regs[16] & 7 != 5:
                err(f"{h}: TEXENV0 {regs[16]:x}")
            env = regs[19]
            cc = (env & 255, (env >> 8) & 255, (env >> 16) & 255, env >> 24)
            for _ in range(40):
                tx = tuple(rnd.getrandbits(8) for _ in range(4))
                base = tuple(rnd.getrandbits(8) for _ in range(4))
                txm = tx if st.tex_alpha else (tx[0], tx[1], tx[2], 255)
                sh = SHADING[st.shading]
                cm = texenv_combine(sh[0], sh[1], txm, (0, 0, 0, 0), base, base)
                cr = texenv_combine(regs[17], regs[18], tx, cc, base, base)
                if cm != cr:
                    err(f"{h}: shading {st.shading} tex_alpha {st.tex_alpha}: {cr}, model {cm}")
                    break
            nd = T.native_desc(st, tc)
            w1 = td[1]
            gd = TextureDescriptor.from_words(td)
            cls = (w1 >> 28) & 7
            exp_cls = (4 if nd.fmt == 3 else 3) if nd.scan else 0 if nd.vq else 2 if nd.fmt == 5 else 1 if nd.fmt == 6 else 0
            got = (gd.log2w, gd.log2h, gd.fmt, w1 >> 31, gd.wrap_s, gd.wrap_t, gd.mag_filter, gd.levels, gd.lod_bias,
                   cls, td[2] & 0x7FF, (td[2] >> 16) & 0x3FF, td[0])
            exp = (nd.log2w, nd.log2h, nd.fmt, int(nd.vq), nd.wrap_s, nd.wrap_t, int(nd.linear), len(nd.tops),
                   nd.lod_bias, exp_cls, nd.row, nd.palbase, tcw)
            if got != exp:
                err(f"{h}: texture {got}, model {exp}")
            for lam in range(-700, 12 * 256, 23):
                l0, l1, f, lin = select_levels(gd, lam)
                m = T.native_levels(nd, lam if len(nd.tops) > 1 else None)
                if (l0, l1, f, lin) != (m[0], m[1], m[2], nd.linear):
                    err(f"{h}: levels at {lam}: {(l0, l1, f, lin)}, model {m} {nd.linear}")
                    break
            tops = [nd.top] + list(nd.tops[1:]) if len(nd.tops) > 1 else [nd.top]
            for k, t in enumerate(tops):
                t &= 0x7FFFFF
                e = ((1 << 31) | (((tcw >> 8) & 31) << 26) | (t << 3)) if nd.vq else VRAM_AT + t
                if k >= len(levels) or levels[k] != e:
                    err(f"{h}: level {k} {levels[k] if k < len(levels) else None:x}, model {e:x}")
                    break
            if len(levels) != len(tops):
                err(f"{h}: {len(levels)} levels, model {len(tops)}")
        elif regs[16] & 7:
            err(f"{h}: untextured with TEXENV0 {regs[16]:x}")
    print(f"{len(hdrs)} headers, {snaps} snapshots, {errs} errors: {'PASS' if errs == 0 else 'FAIL'}")


if __name__ == "__main__":
    if sys.argv[1] == "gen":
        gen(int(sys.argv[2]), int(sys.argv[3]))
    else:
        check()
