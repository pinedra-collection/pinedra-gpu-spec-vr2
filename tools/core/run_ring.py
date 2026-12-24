#!/usr/bin/env python3
"""Run a packed frame on the MiSTer through the core's command ring and compare the framebuffer with the model's
picture.

    run_ring.py FRAMEDIR [--host mister-fpga] [--out DIR]

FRAMEDIR is a frame packed by tools/core/pack_ring_frame.py (its ring several times in one session): the image is
loaded with tools/core/mister_mem.py and a new ring epoch written to the control block (doc/CORE.md §6). The fence
times, taken on the MiSTer's CPU from the store that starts the session, give the frame period in clocks of the
100 MHz design clock; the framebuffer is compared with the model's word for word. The core must be loaded.
(tools/vr2/selftest.py does the same on the device itself, for the synthetic frames.)
"""
import argparse
import gzip
import json
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(ROOT, "sim", "vr2_core"))
sys.path.insert(0, os.path.join(ROOT, "model"))
import ring_layout as R                           # noqa: E402
from pinedra.image import write_png               # noqa: E402


def sh(host, cmd):
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", host, cmd], capture_output=True, text=True)
    out = (r.stdout + r.stderr).strip()
    out = "\n".join(l for l in out.splitlines() if "post-quantum" not in l and "store now" not in l and "openssh.com/pq" not in l)
    if r.returncode != 0:
        raise SystemExit("remote command failed (%d): %s\n%s" % (r.returncode, cmd, out))
    return out


def fetch(host, addr, n, path):
    sh(host, "python3 /tmp/mister_mem.py read 0x%x %d /tmp/pnd_read.raw" % (addr, n))
    subprocess.run(["scp", "-q", "-o", "BatchMode=yes", "%s:/tmp/pnd_read.raw" % host, path], check=True)
    return open(path, "rb").read()


def game(a):
    d = a.scene.rstrip("/")
    name = os.path.basename(d)
    meta = json.load(open(os.path.join(d, "device.json")))
    fbase, w, h, stride = meta["fb"]
    print("%s: %dx%d, %d ring words (the frame %d times), image %.1f MB"
          % (name, w, h, meta["ring_words"], meta["frames"], meta["image_bytes"] / 1e6))
    blob = "/tmp/pnd_frame.blob.gz"
    subprocess.run(["scp", "-q", "-o", "BatchMode=yes", os.path.join(HERE, "mister_mem.py"), "%s:/tmp/" % a.host],
                   check=True)
    subprocess.run(["scp", "-q", "-o", "BatchMode=yes", os.path.join(d, "device.blob.gz"), "%s:%s" % (a.host, blob)],
                   check=True)
    print(sh(a.host, "python3 /tmp/mister_mem.py load %s; rm -f %s" % (blob, blob)))
    old = int(sh(a.host, "python3 /tmp/mister_mem.py peek 0x%x" % (R.CTRL + 0x30)), 16)
    epoch = (((old >> 20) & 0xFFF) % 0xFFF) + 1
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", a.host, "python3 /tmp/mister_mem.py start 0x%x 0x%x %s 5"
                        % ((epoch << 20) | meta["ring_words"], meta["fence_addr"],
                           ",".join("0x%x" % v for v in meta["fences"]))], capture_output=True, text=True)
    times = [float(l.split()[3]) for l in r.stdout.splitlines() if l.startswith("fence ")]
    if r.returncode:
        print(r.stdout.strip())
    st08 = int(sh(a.host, "python3 /tmp/mister_mem.py peek 0x%x" % (R.CTRL + 0x08)), 16)
    head = int(sh(a.host, "python3 /tmp/mister_mem.py peek 0x%x" % (R.CTRL + 0x38)), 16)
    st18 = int(sh(a.host, "python3 /tmp/mister_mem.py peek 0x%x" % (R.CTRL + 0x18)), 16)
    print("head %d epoch %d | packets %d, overflow %d, bad opcode %d | frame %d since the load, its renderer %d cycles"
          % (head & 0xFFFFFFFF, head >> 32, st18 & 0xFFFFFFFF, (st18 >> 32) & 1, (st18 >> 33) & 1,
             st08 & 0xFFFFFFFF, st08 >> 32))
    # microseconds -> clocks of the 100 MHz design clock
    clk = [round(100 * t) for t in times]
    print("fences after the start: " + ", ".join("{:,}".format(c) for c in clk) + " clocks")
    if len(clk) > 1:
        print("frame period %s clocks (between the last two fences), %.1f fps"
              % ("{:,}".format(clk[-1] - clk[-2]), 1e8 / (clk[-1] - clk[-2])))
    raw = fetch(a.host, fbase, h * stride, os.path.join(a.out, name + "_fb.raw"))
    exp = gzip.open(os.path.join(d, "expect.raw.gz")).read()
    bad = sum(1 for x, y in zip(struct.iter_unpack("<Q", raw), struct.iter_unpack("<Q", exp)) if x != y)

    def rows_of(b):
        return [list(struct.unpack_from("<%dI" % w, b, y * stride)) for y in range(h)]
    write_png(os.path.join(a.out, name + "_device.png"), rows_of(raw))
    if bad:
        write_png(os.path.join(a.out, name + "_model.png"), rows_of(exp))
    print("%d of %d framebuffer words differ from the model" % (bad, len(exp) // 8))
    sys.exit(0 if bad == 0 and r.returncode == 0 else 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene", metavar="FRAMEDIR")
    ap.add_argument("--host", default="mister-fpga")
    ap.add_argument("--out", default=".")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    return game(a)


if __name__ == "__main__":
    main()
