"""tools/vr2/port_kit/port/mister/gdrom.py, the reader of a Dreamcast disc image for a title's package: a made-up
disc as a .gdi, as a .cue and as .chd files, each read back and compared.

The disc is made here and holds nothing of a game. The three .chd files in tests/data are chdman's own (0.251):
`python3 tests/test_gdrom.py OUT` writes the disc as OUT/gdi, OUT/gdi2048 and OUT/cue, and `chdman createcd -i
OUT/gdi/disc.gdi -o gdrom_gdi.chd` (and so on) made each. A change to the disc below means making them again. A
.chd without compression is written here (chdman's is the whole disc's size); the reader took chdman's own
(`createcd -c none`) the same way when it was written."""

import hashlib
import os
import shutil
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools", "vr2", "port_kit", "port", "mister"))
import gdrom as G                                                   # noqa: E402

DATA = os.path.join(HERE, "data")
LOW, SOUND = 60, 40                                                 # the first track's sectors, the second's


def noise(n, seed):
    out, h = [], seed
    while len(out) * 32 < n:
        h = hashlib.sha256(h).digest()
        out.append(h)
    return b"".join(out)[:n]


FILES = {                                                           # the made-up disc's files
    "1ST_READ.BIN": bytes(range(256)) * 19 + b"the program's end",
    "TEXT.TXT": b"a made-up disc for the reader's test\r\n",
    "DATA/EMPTY.BIN": b"",
    "DATA/NOISE.BIN": noise(12000, b"noise"),
    "DATA/RAMP.BIN": b"".join(struct.pack("<I", k * k) for k in range(12000)),
    "DATA/ZERO.BIN": bytes(40000),
}


def both(v):
    return struct.pack("<I", v) + struct.pack(">I", v)


def record(name, lba, size, folder):
    ident = name if isinstance(name, bytes) else name.encode() + (b"" if folder else b";1")
    r = bytearray(33 + len(ident) + (1 - len(ident) % 2))
    r[0] = len(r)
    r[2:10], r[10:18] = both(lba), both(size)
    r[25], r[28:32], r[32] = 2 if folder else 0, b"\1\0\0\1", len(ident)
    r[33:33 + len(ident)] = ident
    return bytes(r)


def area():
    """the high-density area's sectors (2,048 bytes each, the first is sector 45000) and where the files are"""
    root, sub = G.HD + 20, G.HD + 21
    at, where = G.HD + 24, {}
    for name in sorted(FILES):
        where[name] = at
        at += (len(FILES[name]) + 2047) // 2048
    sec = {}
    pvd = bytearray(2048)
    pvd[0:6] = b"\1CD001"
    pvd[156:156 + 34] = record(b"\0", root, 2048, True)
    sec[G.HD + 16] = bytes(pvd)
    sec[G.HD + 17] = b"\xffCD001\1".ljust(2048, b"\0")
    d = record(b"\0", root, 2048, True) + record(b"\1", root, 2048, True) + record("DATA", sub, 2048, True)
    e = record(b"\0", sub, 2048, True) + record(b"\1", root, 2048, True)
    for name in sorted(FILES):
        r = record(name.split("/")[-1], where[name], len(FILES[name]), False)
        if "/" in name:
            e += r
        else:
            d += r
    sec[root], sec[sub] = d.ljust(2048, b"\0"), e.ljust(2048, b"\0")
    for name, data in FILES.items():
        for k in range(0, len(data), 2048):
            sec[where[name] + k // 2048] = data[k:k + 2048].ljust(2048, b"\0")
    last = at + 5                                                   # (not a multiple of four sectors)
    return [sec.get(n, bytes(2048)) for n in range(G.HD, last)], where


def whole(lba, data):
    """a sector as it is on the disc: its mark, its own number, the data (no error correction: all zero)"""
    m, s, f = (lba + 150) // 4500, (lba + 150) // 75 % 60, (lba + 150) % 75
    bcd = bytes((v // 10 << 4 | v % 10) for v in (m, s, f))
    return (b"\0" + b"\xff" * 10 + b"\0" + bcd + b"\1" + data).ljust(2352, b"\0")


def tracks():
    """the three tracks as files of whole sectors: the low-density data, the sound, the high-density area"""
    low = b"".join(whole(n, (b"low %d " % n) * 100) for n in range(LOW))
    # sound of five kinds, for FLAC's five ways: a ramp, noise, arcs (their two lowest bits empty), one value a
    # channel, silence. The noise and the one value fill a hunk each of the .chd made from the .gdi.
    ramp = b"".join(struct.pack("<h", (k * 37) % 2000 - 1000) for k in range(12 * 1176))
    arcs = b"".join(struct.pack("<h", 4 * ((k // 2 % 500) * (500 - k // 2 % 500) // 8 - 3000 + k % 2 * 7))
                    for k in range(8 * 1176))
    sound = ramp + noise(8 * 2352, b"sound") + arcs + struct.pack("<hh", 1234, -77) * (8 * 588) + bytes(4 * 2352)
    assert len(sound) == SOUND * 2352
    high = b"".join(whole(G.HD + k, d) for k, d in enumerate(area()[0]))
    return low, sound, high


def write(out, exact=False):
    """the disc as three images; the third track is named in another case than its file, unless `exact`"""
    low, sound, high = tracks()
    third = "t3.bin" if exact else "T3.BIN"
    for kind in ("gdi", "gdi2048", "cue"):
        d = os.path.join(out, kind)
        os.makedirs(d)
        for name, data in (("t1.bin", low), ("t2 sound.raw", sound), ("t3.bin", high)):
            if kind == "gdi2048" and name == "t3.bin":
                data = b"".join(data[k + 16:k + 2064] for k in range(0, len(data), 2352))
            with open(os.path.join(d, name), "wb") as f:
                f.write(data)
        if kind == "cue":
            text = ('REM SINGLE-DENSITY AREA\nFILE "t1.bin" BINARY\n  TRACK 01 MODE1/2352\n    INDEX 01 00:00:00\n'
                    'FILE "t2 sound.raw" BINARY\n  TRACK 02 AUDIO\n    INDEX 00 00:00:00\n    INDEX 01 00:00:20\n'
                    'REM HIGH-DENSITY AREA\nFILE "%s" BINARY\n  TRACK 03 MODE1/2352\n    INDEX 01 00:00:00\n' % third)
        else:                                                       # (chdman 0.251 reads a quoted name only with a
            text = '3\n1 0 4 2352 t1.bin 0\n2 %d 0 2352 "t2 sound.raw" 0\n3 %d 4 %d %s 0\n' % (     # space in it)
                LOW, G.HD, 2048 if kind == "gdi2048" else 2352, third)
        with open(os.path.join(d, "disc." + kind[:3]), "w") as f:
            f.write(text)


def plain_chd(path, gd=True, size=2352, sounds=1):
    """the disc as a .chd without compression; a hunk that is all zero is not written. `gd`: with a GD-ROM's list
    of tracks (the gap counted into the sound track), else a CD's (no gap: the third track starts the area)"""
    low, sound, high = tracks()
    if size == 2048:
        high = b"".join(high[k + 16:k + 2064].ljust(2352, b"\0") for k in range(0, len(high), 2352))
    turned = bytearray(sound)
    turned[0::2], turned[1::2] = sound[1::2], sound[0::2]
    gap = G.HD - LOW - SOUND if gd else 0
    hunks, meta, at = {}, [], 0
    for n, (kind, data, pad) in enumerate([("MODE1_RAW", low, 0)] + [("AUDIO", bytes(turned), gap)] * sounds +
                                          [("MODE1_RAW" if size == 2352 else "MODE1", high, 0)]):
        count = len(data) // 2352
        for k in range(count):
            h = hunks.setdefault((at + k) // 8, bytearray(8 * 2448))
            h[(at + k) % 8 * 2448:(at + k) % 8 * 2448 + 2352] = data[k * 2352:k * 2352 + 2352]
        if gd:
            meta.append((b"CHGD", "TRACK:%d TYPE:%s SUBTYPE:NONE FRAMES:%d PAD:%d PREGAP:0 PGTYPE:MODE1 PGSUB:NONE "
                         "POSTGAP:0" % (n + 1, kind, count + pad, pad)))
        else:
            meta.append((b"CHT2", "TRACK:%d TYPE:%s SUBTYPE:NONE FRAMES:%d PREGAP:0 PGTYPE:MODE1 PGSUB:NONE "
                         "POSTGAP:0" % (n + 1, kind, count)))
        at += count + pad + -(count + pad) % 4
    total = (at + 7) // 8
    first = (124 + 4 * total + 19583) // 19584                      # the hunks lie at whole hunks' places
    table, body = [], b""
    for n in range(total):
        table.append(first + len(body) // 19584 if n in hunks and any(hunks[n]) else 0)
        if table[-1]:
            body += bytes(hunks[n])
    metaat = first * 19584 + len(body)
    tail = b""
    for k, (tag, text) in enumerate(meta):
        text = text.encode() + b"\0"
        nxt = metaat + len(tail) + 16 + len(text) if k + 1 < len(meta) else 0
        tail += tag + b"\1" + len(text).to_bytes(3, "big") + nxt.to_bytes(8, "big") + text
    head = b"MComprHD" + struct.pack(">II", 124, 5) + bytes(16) + struct.pack(">QQQII", total * 19584, 124, metaat,
                                                                              19584, 2448) + bytes(60)
    with open(path, "wb") as f:
        f.write((head + struct.pack(">%dI" % total, *table)).ljust(first * 19584, b"\0") + body + tail)


def check(folder):
    disc = G.Disc(folder)
    files = disc.files()
    secs, where = area()
    assert [f[0] for f in files] == sorted(FILES), files
    for path, lba, size in files:
        assert lba == where[path] and disc.read(lba, size) == FILES[path], path
    n = len(secs)
    assert disc.tracks[0][0] == G.HD and disc.tracks[0][1].count == n
    assert disc.read(G.HD, n * 2048) == b"".join(secs)              # every sector, in one read
    assert disc.read(G.HD + 7, 5000) == b"".join(secs[7:10])[:5000]
    try:
        disc.read(G.HD + n - 1, 4096)
        assert False, "read past the track's end"
    except G.Stop:
        pass
    return disc


def folder_of(d, name):
    os.makedirs(os.path.join(d, name))
    shutil.copy(os.path.join(DATA, name + ".chd"), os.path.join(d, name, "Disc (Made Up).CHD"))
    return os.path.join(d, name)


def hunks_as_the_tracks(chd, high, sound=True):
    """every hunk of the file against the tracks' own bytes; the ways the hunks are packed. `sound`: the sound
    track's too (which of a file's frames chdman takes for it from a .cue is its own matter)"""
    low, snd, _ = tracks()
    turned = bytearray(snd)                                         # (a .chd holds sound with its bytes turned)
    turned[0::2], turned[1::2] = snd[1::2], snd[0::2]
    per, seen = chd.frames, {}
    for number, (kind, frames, first, _) in enumerate(chd.tracks()):
        ref = (low, bytes(turned), high)[number]
        for n in range(first // per, (first + frames + per - 1) // per):
            k = chd.map[n][0]
            s = chd.sectors(n)
            assert len(s) == per * 2352
            for j in range(per):
                frame = n * per + j - first
                if 0 <= frame < frames and (sound or kind != "AUDIO"):
                    want = ref[frame * 2352:frame * 2352 + 2352]
                    lo = 12 if kind == "MODE1_RAW" else 0           # (the mark may be left out, with the error
                    got = s[j * 2352 + lo:j * 2352 + 2064]          # correction)
                    assert got == want[lo:2064].ljust(2064 - lo, b"\0"), (n, j)
                    if kind == "AUDIO":
                        assert s[j * 2352:j * 2352 + 2352] == want.ljust(2352, b"\0"), (n, j)
            way = k if k >= 4 or k < 0 else chd.codecs[k]
            seen.setdefault(way, set()).add(kind)
    return seen


def test_a_gdi_and_a_cue():
    with tempfile.TemporaryDirectory() as d:
        write(d)
        for kind in ("gdi", "gdi2048", "cue"):
            check(os.path.join(d, kind))


def test_the_chd_made_from_a_gdi():
    with tempfile.TemporaryDirectory() as d:
        chd = check(folder_of(d, "gdrom_gdi")).tracks[0][1].chd
        got = chd.tracks()
        assert [(t[0], t[3]) for t in got] == [("MODE1_RAW", True), ("AUDIO", True), ("MODE1_RAW", True)]
        assert got[1][1] == G.HD - LOW                              # the gap is counted into the sound track
        # packed by LZMA, by zlib and as FLAC, and hunks that repeat another
        seen = hunks_as_the_tracks(chd, tracks()[2])
        assert set(seen) >= {b"cdlz", b"cdzl", b"cdfl", 5} and "AUDIO" in seen[b"cdfl"], seen


def test_the_chd_made_from_a_gdi_with_sectors_of_data_alone():
    with tempfile.TemporaryDirectory() as d:
        chd = check(folder_of(d, "gdrom_gdi2048")).tracks[0][1].chd
        assert chd.tracks()[2][0] == "MODE1"
        high = tracks()[2]
        high = b"".join(high[k + 16:k + 2064].ljust(2352, b"\0") for k in range(0, len(high), 2352))
        seen = hunks_as_the_tracks(chd, high)
        assert set(seen) >= {b"cdlz", b"cdzl", b"cdfl", 5}, seen
        # an empty hunk of data is one of sound to chdman: packed as FLAC, or a repeat of one that is
        empty = [n for n in range(chd.count) if chd.sectors(n) == bytes(8 * 2352)]
        ways = {chd.codecs[chd.map[chd.map[n][2] if chd.map[n][0] == 5 else n][0]] for n in empty}
        assert ways == {b"cdfl"} and any(n * 8 >= chd.tracks()[2][2] for n in empty), ways


def test_the_chd_made_from_a_cue():
    with tempfile.TemporaryDirectory() as d:
        chd = check(folder_of(d, "gdrom_cue")).tracks[0][1].chd
        assert [t[3] for t in chd.tracks()] == [True] * 3          # chdman knows a GD-ROM's sheet
        assert set(hunks_as_the_tracks(chd, tracks()[2], sound=False)) >= {b"cdlz", b"cdzl", 5}


def test_a_chd_without_compression():
    with tempfile.TemporaryDirectory() as d:
        for name, gd, size in (("gd", True, 2352), ("gd2048", True, 2048), ("cd", False, 2352),
                               ("cd2048", False, 2048)):
            os.makedirs(os.path.join(d, name))
            plain_chd(os.path.join(d, name, "disc.chd"), gd, size)
            chd = check(os.path.join(d, name)).tracks[0][1].chd
            assert [t[3] for t in chd.tracks()] == [gd] * 3
            high = tracks()[2]
            if size == 2048:
                high = b"".join(high[k + 16:k + 2064].ljust(2352, b"\0") for k in range(0, len(high), 2352))
            seen = set(hunks_as_the_tracks(chd, high))              # stored, and (the gap at least) never written
            assert {4} <= seen <= {4, -1} and (-1 in seen or not gd), seen
        # a track of whole sectors says where it is, whatever the list of tracks makes of it: a CD's list with a
        # second sound track, whose third track is not the area's first
        os.makedirs(os.path.join(d, "said"))
        plain_chd(os.path.join(d, "said", "disc.chd"), False, 2352, sounds=2)
        assert len(check(os.path.join(d, "said")).tracks[0][1].chd.tracks()) == 4


def test_what_is_not_read_is_told():
    src = open(os.path.join(DATA, "gdrom_gdi.chd"), "rb").read()

    def said(data):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "disc.chd"), "wb") as f:
                f.write(data)
            try:
                disc = G.Disc(d)
                for _, lba, size in disc.files():
                    disc.read(lba, size)
            except G.Stop as e:
                return str(e)
        return None

    assert said(src) is None
    assert "version 4" in said(src[:12] + struct.pack(">I", 4) + src[16:])
    assert "parent" in said(src[:104] + b"\1" * 20 + src[124:])
    assert "not a .chd" in said(b"x" + src[1:])
    assert "Zstandard" in said(src[:16] + b"cdzs" + src[20:])        # (in the place of LZMA's name: the data's hunks)
    assert "is damaged" in said(src[:16] + b"cdfl" + src[20:])     # (LZMA's bytes are not FLAC's)
    assert "not read here (abcd)" in said(src[:16] + b"abcd" + src[20:])
    at = struct.unpack_from(">Q", src, 40)[0]                       # the map: a bit turned, a byte short
    assert "map is damaged" in said(src[:at + 40] + bytes((src[at + 40] ^ 4,)) + src[at + 41:])
    assert "ends inside its map" in said(src[:at + 100])
    first = int.from_bytes(src[at + 4:at + 10], "big")              # the first hunk's place: the hunks turned to zero
    assert "is damaged" in said(src[:first] + bytes(at - first) + src[at:])
    with tempfile.TemporaryDirectory() as d:
        try:
            G.Disc(d)
            assert False
        except G.Stop as e:
            assert "no disc image" in str(e)
        open(os.path.join(d, "disc.gdi"), "w").write("1\n1 45000 4 2352 gone.bin 0\n")
        try:
            G.Disc(d)
            assert False
        except G.Stop as e:
            assert "gone.bin, which is not there" in str(e)


def test_the_map_s_codes():
    # lengths 1, 2, 3, 3 and twelve codes not used, as chdman packs them: 1 1 (a single 1), 2, 3, 3, 1 0 9 (a run)
    table = G.huffman(G.Bits(bytes((0x11, 0x23, 0x31, 0x09))))
    # the longest codes have the lowest numbers: 000 and 001, then 01, then 1
    assert table[0x00] == table[0x1F] == (2, 3) and table[0x20] == table[0x3F] == (3, 3)
    assert table[0x40] == table[0x7F] == (1, 2) and table[0x80] == table[0xFF] == (0, 1)
    b = G.Bits(b"\xa5\x0f")
    assert (b.read(3), b.peek(5), b.read(5), b.read(8), b.read(9)) == (5, 5, 5, 15, 0)
    assert G.address(bytes((0x10, 0x02, 0x00, 1))) == G.HD and G.address(bytes((0x10, 0x02, 0x00, 2))) is None
    assert G.address(bytes((0x1a, 0x02, 0x00, 1))) is None and G.address(bytes((0, 2, 0, 1))) == 0


if __name__ == "__main__":
    write(sys.argv[1], exact=True)
