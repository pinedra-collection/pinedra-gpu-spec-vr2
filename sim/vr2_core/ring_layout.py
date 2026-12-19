"""Where the whole-core bench and the device tools put things in the FPGA's half of the memory (doc/CORE.md §5, §6):
the control block, the command ring and the bin heap. Used by gen.py (the bench), tools/core/pack_ring_frame.py and
run_ring.py (the device) and tools/vr2/selftest_pack.py."""
import os

CTRL = 0x3100_0000
RING = 0x3180_0000
# the bin heap in the window (doc/CORE.md §5); PND_SIM_HEAP and PND_SIM_HEAP_MB (or _KB) place and size it otherwise
HEAP = int(os.environ.get("PND_SIM_HEAP", "0x34000000"), 0)
HEAP_SIZE = int(os.environ.get("PND_SIM_HEAP_KB", "0")) << 10 or int(os.environ.get("PND_SIM_HEAP_MB", "16")) << 20


def ring_size(n):
    """the ring's size in words for n words of packets: a power of two, at least 16, with one word to spare"""
    s = 16
    while s < n + 1:
        s *= 2
    return s
