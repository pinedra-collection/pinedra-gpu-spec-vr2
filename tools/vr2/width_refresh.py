#!/usr/bin/env python3
"""The VR2 core's analog picture narrowed (doc/VR2_RTL.md R8), seen through HDMI: run on the MiSTer with the VR2 core
loaded and vsync_adjust set (HDMI then follows the core's field time):

    ssh mister-fpga python3 - [w ...] < tools/vr2/width_refresh.py        (default widths 0 10 20 5 0)

For each width w it writes the control block's +0x48 (the picture 100 - w percent wide), waits for main to measure
the core's video again and set HDMI after it, and times HDMI's vertical syncs for eight seconds (the transmitter's
flag, as tools/core/hdmi_check.py). The scanout keeps each line's time within half a video clock, so each width has a
refresh of its own: printed beside the measure, for 480p and for 480i (the video clock 3.125 MHz x M.K, M.K =
floor(800 x 2^32 / (100 - w)) / 2^32; the line 794 pixels, 1,588 periods at 15 kHz, times S / 2^16 rounded)."""
import ctypes
import fcntl
import os
import sys
import time

BUS = "/dev/i2c-1"
ADDR = 0x39                                  # ADV7513 main map
I2C_SLAVE_FORCE = 0x0706
I2C_SMBUS = 0x0720
SMBUS_READ, SMBUS_WRITE = 1, 0
SMBUS_BYTE_DATA = 2
# what a TV takes; the bad builds were far outside (the 322 Hz above). Up to 101 since the driver's
# fixed frame rates (PND_HZ, driver 0.5.12) set modes of up to 100 Hz: with the old upper end of
# 76 a game at 100 Hz was called bad (2026-11-14)
REFRESH_OK = (23.0, 101.0)


class SmbusData(ctypes.Union):
    _fields_ = [("byte", ctypes.c_uint8), ("word", ctypes.c_uint16), ("block", ctypes.c_uint8 * 34)]


class SmbusIoctl(ctypes.Structure):
    _fields_ = [("read_write", ctypes.c_uint8), ("command", ctypes.c_uint8),
                ("size", ctypes.c_uint32), ("data", ctypes.POINTER(SmbusData))]


class Adv:
    def __init__(self):
        self.fd = os.open(BUS, os.O_RDWR)
        # the kernel has no driver on 0x39 (Main talks to it from user space as well)
        fcntl.ioctl(self.fd, I2C_SLAVE_FORCE, ADDR)

    def _xfer(self, rw, reg, value=0):
        d = SmbusData()
        d.byte = value
        a = SmbusIoctl(rw, reg, SMBUS_BYTE_DATA, ctypes.pointer(d))
        fcntl.ioctl(self.fd, I2C_SMBUS, a)
        return d.byte

    def rd(self, reg):
        return self._xfer(SMBUS_READ, reg)

    def wr(self, reg, value):
        self._xfer(SMBUS_WRITE, reg, value)



import mmap, struct

CTRL = 0x31000000


def refresh(adv, seconds):
    stamps = []
    adv.wr(0x96, 0x20)
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if adv.rd(0x96) & 0x20:
            stamps.append(time.monotonic())
            adv.wr(0x96, 0x20)
    return (len(stamps) - 1) / (stamps[-1] - stamps[0]) if len(stamps) > 2 else 0.0


def predicted(w):
    fv = 3.125e6 * ((800 << 32) // (100 - w)) / 2 ** 32
    s = (6553600 + (100 - w) // 2) // (100 - w)
    p480 = fv / (((794 * s + 32768) >> 16) * 525)
    i480 = fv / (((1588 * s + 32768) >> 16) * 262.5)
    return fv, p480, i480


def main():
    widths = [int(a) for a in sys.argv[1:]] or [0, 10, 20, 5, 0]
    fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
    m = mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=CTRL)
    old = struct.unpack_from("<Q", m, 0x48)[0]
    adv = Adv()
    try:
        for w in widths:
            struct.pack_into("<I", m, 0x48, (w << 20))
            struct.pack_into("<I", m, 0x4C, 0x534F5041)
            time.sleep(4)                        # main's measure (15 fields), its HDMI mode, the TV's lock
            hz = refresh(adv, 8.0)
            s = struct.unpack_from("<Q", m, 0x80)[0]
            fv, p480, i480 = predicted(w)
            print("width %2d (%3d %%): video clock %.4f MHz (asked %.4f), HDMI %.4f Hz; predicted 480p %.4f, 480i %.4f"
                  % (w, 100 - w, 65536 * 100.0 / (s & 0xFFFFF), fv / 1e6, hz, p480, i480))
    finally:
        struct.pack_into("<Q", m, 0x48, old)


main()
