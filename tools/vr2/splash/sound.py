#!/usr/bin/env python3
"""The start animation's sound, from a recording to the runtime's table.

    sound.py VOICE.wav > ../port_kit/port/runtime/pnd_splash_snd.h

VOICE.wav: 48 kHz, 16 bits, one channel, its start the animation's start (the recording made for the animation's
master, "pinedra-spec-vr2-japanese.wav": the name spoken as its parts appear). The silence before the first sound and
after the last is left out (the table says at which sample the sound begins), 2 ms faded at both ends, and the samples
are packed as IMA ADPCM, 4 bits each, which the runtime unpacks while it plays (pnd_splash.c): a quarter of the
recording's size for a signal-to-noise ratio the tool prints."""
import math
import struct
import sys
import wave

STEP = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107,
        118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876,
        963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
        5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086,
        29794, 32767]
INDEX = [-1, -1, -1, -1, 2, 4, 6, 8]
QUIET = 48                                              # below this a sample is silence


def step(code, pred, idx):
    """the decoder's step: the next sample and index for a 4-bit code"""
    s = STEP[idx]
    d = s >> 3
    if code & 4:
        d += s
    if code & 2:
        d += s >> 1
    if code & 1:
        d += s >> 2
    pred = max(-32768, min(32767, pred - d if code & 8 else pred + d))
    idx = max(0, min(88, idx + INDEX[code & 7]))
    return pred, idx


def encode(x):
    pred, idx = x[0], 0
    for k in range(89):                                 # a first step near the first difference
        if STEP[k] >= abs(x[1] - x[0]):
            idx = k
            break
    first = (pred, idx)
    codes, out = [], []
    for v in x:
        s = STEP[idx]
        d = v - pred
        code = 8 if d < 0 else 0
        d = abs(d)
        if d >= s:
            code |= 4
            d -= s
        if d >= s >> 1:
            code |= 2
            d -= s >> 1
        if d >= s >> 2:
            code |= 1
        pred, idx = step(code, pred, idx)
        codes.append(code)
        out.append(pred)
    return first, codes, out


def main():
    w = wave.open(sys.argv[1], "rb")
    assert (w.getframerate(), w.getsampwidth(), w.getnchannels()) == (48000, 2, 1), "48 kHz, 16 bits, one channel"
    x = list(struct.unpack("<%dh" % w.getnframes(), w.readframes(w.getnframes())))
    loud = [i for i, v in enumerate(x) if abs(v) > QUIET]
    a, b = max(0, loud[0] - 240), min(len(x), loud[-1] + 960)
    x = x[a:b]
    if len(x) & 1:
        x.append(0)
    for i in range(96):                                 # 2 ms in and out
        x[i] = x[i] * i // 96
        x[-1 - i] = x[-1 - i] * i // 96
    (p0, i0), codes, y = encode(x)
    noise = sum((u - v) ** 2 for u, v in zip(x, y))
    snr = 10 * math.log10(sum(u * u for u in x) / max(1, noise))
    data = bytes(codes[i] | codes[i + 1] << 4 for i in range(0, len(codes), 2))
    o = sys.stdout.write
    o("/* pnd_splash_snd.h - the start animation's sound (pnd_splash.c). Made by tools/vr2/splash/sound.py of the Pinedra\n"
      "   GPU SPEC VR2 repository from the animation's recording: %d samples at 48 kHz from sample %d of the animation\n"
      "   (%.3f s to %.3f s), IMA ADPCM, a sample 4 bits, the first of a byte in its low half. */\n"
      % (len(x), a, a / 48000.0, (a + len(x)) / 48000.0))
    o("#define SND_FIRST %d\n#define SND_SAMPLES %d\n#define SND_PRED %d\n#define SND_INDEX %d\n" % (a, len(x), p0, i0))
    o("static const unsigned char snd_data[%d] = {\n" % len(data))
    for i in range(0, len(data), 32):
        o("    " + ",".join(str(v) for v in data[i:i + 32]) + ",\n")
    o("};\n")
    sys.stderr.write("%d samples (%.3f s) from %.3f s, %d bytes, signal to noise %.1f dB\n"
                     % (len(x), len(x) / 48000.0, a / 48000.0, len(data), snr))


if __name__ == "__main__":
    main()
