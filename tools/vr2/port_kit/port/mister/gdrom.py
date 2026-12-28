"""gdrom.py - A Dreamcast disc image read with Python alone: the files of a GD-ROM's high-density area.

    disc = gdrom.Disc(FOLDER)           # a .gdi or a .cue with its track files, or a .chd
    for path, sector, size in disc.files(): ...
    data = disc.read(sector, size)

FOLDER holds one image. A .gdi and a .cue name their track files, which are read where they lie. A .chd (chdman's
compressed image, MAME's CHD version 5) holds everything in one file: its hunks are taken apart here, the ones a read
asks for and no others, so a disc whose files fill a tenth of it costs a tenth of the work.

What of a .chd is read: hunks packed with LZMA or zlib ("cdlz", "cdzl", and plain "lzma", "zlib"), hunks packed
as FLAC sound ("cdfl"), hunks stored as they are, and hunks that repeat another. chdman takes for each hunk whatever
makes it smallest, so a hunk of data comes as FLAC now and then: an empty one does, and one of plain sound inside a
file may. FLAC is taken apart in Python here, about a hundred times slower than the other two, which is no matter
for the few hunks a disc of data has. What is not read: Zstandard ("cdzs", "zstd"), which Python 3.9 has no reader
for, a .chd that needs a parent, and the versions before 5. Each is told with a line that says so (Stop). A
sector's 2,048 bytes of data are all that is taken: the error correction bytes that chdman leaves out are not made
again, since nothing here reads them.

Nothing of a disc is in this file. Python 3 (3.9 on the MiSTer) with its standard library alone."""
import binascii
import lzma
import os
import struct
import zlib

HD = 45000                                                  # the high-density area's first sector
SECTOR = 2352                                               # a sector as it is on the disc
FRAME = 2448                                                # a .chd's frame: the sector and 96 bytes of subcode


class Stop(Exception):
    """what is wrong with the image, as a line for the player"""


WAY = ": chdman extractcd makes a .cue with its tracks from it"   # for a .chd that is whole but not read here


# ---- a .chd ------------------------------------------------------------------------------------------------------

class Bits:
    """a byte string read from its highest bit on; past its end the bits are 0"""

    def __init__(self, data):
        self.data, self.at, self.acc, self.have = data, 0, 0, 0

    def read(self, n):
        while self.have < n:
            self.acc = (self.acc << 32) | int.from_bytes(self.data[self.at:self.at + 4].ljust(4, b"\0"), "big")
            self.at += 4
            self.have += 32
        self.have -= n
        v = self.acc >> self.have
        self.acc &= (1 << self.have) - 1
        return v

    def peek(self, n):
        v = self.read(n)
        self.acc |= v << self.have
        self.have += n
        return v


def huffman(bits):
    """the map's code table as chdman writes it: sixteen codes of up to eight bits, a length a code, runs of a
    length packed. The result is the table for eight bits looked at: (code, its length), None where no code is."""
    codes, longest = 16, 8
    lengths = []
    while len(lengths) < codes:
        n = bits.read(4)
        if n != 1:
            lengths.append(n)
            continue
        n = bits.read(4)
        if n == 1:
            lengths.append(1)
        else:
            lengths += [n] * (bits.read(4) + 3)
    if len(lengths) != codes or max(lengths) > longest:
        raise Stop("the .chd's map is damaged")
    # the longest codes have the lowest numbers
    count = [lengths.count(k) for k in range(longest + 1)]
    start, at = [0] * (longest + 1), 0
    for k in range(longest, 0, -1):
        start[k] = at
        at = (at + count[k]) >> 1
    table = [None] * (1 << longest)
    for code, n in enumerate(lengths):
        if n:
            v = start[n]
            start[n] += 1
            for i in range(v << (longest - n), (v + 1) << (longest - n)):
                table[i] = (code, n)
    return table


def flac(src, want):
    """FLAC frames without a file's head, as chdman packs a hunk as sound: two channels of sixteen bits. The
    result is `want` bytes, a sample's high byte first. What follows the frames in src is not looked at."""
    bits = bin(int.from_bytes(b"\1" + src, "big"))[3:]      # the bits as a text: its searches find a code's end
    pos = 0

    def take(n):
        nonlocal pos
        pos += n
        return int(bits[pos - n:pos], 2) if n else 0

    def signed(n):
        v = take(n)
        return v - (1 << n) if n and v >> (n - 1) else v

    def residual(count, order):
        nonlocal pos
        wide = 4 + take(2)                                  # the two ways of the code: its size in 4 or 5 bits
        parts = take(4)
        out = []
        for p in range(1 << parts):
            n = (count >> parts) - (order if p == 0 else 0)
            k = take(wide)
            if k == (1 << wide) - 1:                        # not coded: as many bits a value as it says
                k = take(5)
                out += [signed(k) for _ in range(n)]
                continue
            for _ in range(n):
                e = bits.index("1", pos)
                v = (e - pos) << k | (int(bits[e + 1:e + 1 + k], 2) if k else 0)
                pos = e + 1 + k
                out.append(v >> 1 ^ -(v & 1))
        return out

    def channel(count, size):
        take(1)
        kind, waste = take(6), take(1)
        while waste and not take(1):
            waste += 1
        size -= waste
        if kind == 0:                                       # one value for all
            out = [signed(size)] * count
        elif kind == 1:                                     # as they are
            out = [signed(size) for _ in range(count)]
        elif 8 <= kind <= 12:                               # the next from the last ones by a fixed rule
            out = [signed(size) for _ in range(kind - 8)]
            rule = ((), (1,), (2, -1), (3, -3, 1), (4, -6, 4, -1))[kind - 8]
            for r in residual(count, kind - 8):
                out.append(r + sum(c * out[-1 - j] for j, c in enumerate(rule)))
        elif kind >= 32:                                    # ... by a rule that comes with it
            order = kind - 31
            out = [signed(size) for _ in range(order)]
            precise = take(4) + 1
            shift = signed(5)
            rule = [signed(precise) for _ in range(order)]
            for r in residual(count, order):
                out.append(r + (sum(c * out[-1 - j] for j, c in enumerate(rule)) >> shift))
        else:
            raise ValueError("FLAC")
        return [v << waste for v in out] if waste else out

    out, have = [], 0
    while have < want:
        if take(14) != 0x3FFE:
            raise ValueError("FLAC")
        take(2)
        block, rate, how, size = take(4), take(4), take(4), take(3)
        take(1)
        first = take(8)                                     # the frame's number, as long as its first byte says
        while first & 0x80:
            first = first << 1 & 0xFF
            if first & 0x80:
                take(8)
        count = (192, 576, 1152, 2304, 4608)[block - 1] if 1 <= block <= 5 else take(8) + 1 if block == 6 else \
            take(16) + 1 if block == 7 else 256 << (block - 8)
        take(8 if rate == 12 else 16 if rate in (13, 14) else 0)
        take(8)
        size = {1: 8, 2: 12, 4: 16, 5: 20, 6: 24}.get(size, 16)
        if how not in (1, 8, 9, 10) or block == 0:
            raise ValueError("FLAC")
        a = channel(count, size + (how == 9))
        b = channel(count, size + (how in (8, 10)))
        if how == 8:                                        # the left and the difference
            b = [x - y for x, y in zip(a, b)]
        elif how == 9:                                      # the difference and the right
            a = [x + y for x, y in zip(a, b)]
        elif how == 10:                                     # the middle and the difference
            mid = [m << 1 | d & 1 for m, d in zip(a, b)]
            a, b = [(m + d) >> 1 for m, d in zip(mid, b)], [(m - d) >> 1 for m, d in zip(mid, b)]
        pos = (pos + 7 & -8) + 16                           # whole bytes, and the frame's check
        both = [0] * (2 * count)
        both[0::2], both[1::2] = a, b
        out.append(struct.pack(">%dh" % len(both), *both))
        have += 4 * count
    return b"".join(out)[:want]


class Chd:
    """a CHD version 5 file: its hunks' sectors, its tracks"""

    def __init__(self, path):
        self.f = open(path, "rb")
        head = self.f.read(124)
        if head[:8] != b"MComprHD":
            raise Stop("%s is not a .chd" % os.path.basename(path))
        length, version = struct.unpack_from(">II", head, 8)
        if version != 5 or length != 124 or len(head) != 124:
            raise Stop("this .chd is version %d, made by an old chdman, and is not read here" % version + WAY)
        self.codecs = [head[16 + 4 * i:20 + 4 * i] for i in range(4)]
        self.bytes, mapat, self.meta = struct.unpack_from(">QQQ", head, 32)
        self.hunk, self.unit = struct.unpack_from(">II", head, 56)
        if head[104:124] != bytes(20):
            raise Stop("this .chd needs its parent .chd and is not read here" + WAY)
        if self.hunk == 0 or self.hunk % FRAME or self.unit != FRAME:
            raise Stop("this .chd is not a disc's image")
        self.frames = self.hunk // FRAME                    # a hunk's
        self.count = (self.bytes + self.hunk - 1) // self.hunk
        self.size = os.path.getsize(path)
        self.kept = (-1, b"")                               # the hunk read last
        try:
            self.map = self.plain_map(mapat) if self.codecs[0] == bytes(4) else self.packed_map(mapat)
        except (OverflowError, ValueError, IndexError, struct.error):
            raise Stop("the .chd's map is damaged")

    def plain_map(self, at):
        """a .chd without compression: a hunk's place, counted in hunks (0: never written, all zero)"""
        self.f.seek(at)
        raw = self.f.read(4 * self.count)
        if len(raw) != 4 * self.count:
            raise Stop("the .chd ends inside its map")
        return [(4, self.hunk, v * self.hunk) if v else (-1, 0, 0) for v in struct.unpack(">%dI" % self.count, raw)]

    def packed_map(self, at):
        """every hunk's (kind, bytes in the file, place in the file or the hunk it repeats)"""
        self.f.seek(at)
        head = self.f.read(16)
        size, first = struct.unpack_from(">I", head)[0], int.from_bytes(head[4:10], "big")
        crc = head[10] << 8 | head[11]
        lbits, sbits, pbits = head[12], head[13], head[14]
        packed = self.f.read(size)
        if len(head) != 16 or len(packed) != size:
            raise Stop("the .chd ends inside its map")
        bits = Bits(packed)
        table = huffman(bits)
        kinds, last, rep = [], 0, 0
        for _ in range(self.count):
            if rep:
                rep -= 1
            else:
                e = table[bits.peek(8)]
                if e is None:
                    raise Stop("the .chd's map is damaged")
                bits.read(e[1])
                if e[0] == 7:                               # the last kind, a few times more
                    rep = 2 + self.code(bits, table)
                elif e[0] == 8:                             # ... many times more
                    rep = 2 + 16 + (self.code(bits, table) << 4)
                    rep += self.code(bits, table)
                else:
                    last = e[0]
            kinds.append(last)
        out, raw = [], bytearray(12 * self.count)
        at, last_self, last_parent = first, 0, 0
        for n, kind in enumerate(kinds):
            size, where, check = 0, at, 0
            if kind < 4:                                    # packed by the file's first to fourth way
                size, check = bits.read(lbits), bits.read(16)
                at += size
            elif kind == 4:                                 # stored as it is
                size, check = self.hunk, bits.read(16)
                at += size
            elif kind == 5:                                 # the same as another hunk
                where = last_self = bits.read(sbits)
            elif kind == 6:
                where = last_parent = bits.read(pbits)
            elif kind in (9, 10):                           # ... as the hunk named last, or the one after it
                last_self += kind - 9
                kind, where = 5, last_self
            elif kind == 11:
                kind, where = 6, n * self.hunk // self.unit
                last_parent = where
            elif kind in (12, 13):
                last_parent += (kind - 12) * (self.hunk // self.unit)
                kind, where = 6, last_parent
            else:
                raise Stop("the .chd's map is damaged")
            raw[12 * n:12 * n + 12] = bytes((kind,)) + size.to_bytes(3, "big") + where.to_bytes(6, "big") + \
                check.to_bytes(2, "big")
            out.append((kind, size, where))
        if binascii.crc_hqx(bytes(raw), 0xFFFF) != crc:
            raise Stop("the .chd's map is damaged")
        return out

    @staticmethod
    def code(bits, table):
        e = table[bits.peek(8)]
        if e is None:
            raise Stop("the .chd's map is damaged")
        bits.read(e[1])
        return e[0]

    def metadata(self):
        """the entries: (tag, text)"""
        out, at = [], self.meta
        while at:
            self.f.seek(at)
            head = self.f.read(16)
            if len(head) != 16 or len(out) > 1000:
                raise Stop("the .chd's track list is damaged")
            out.append((head[:4], self.f.read(int.from_bytes(head[5:8], "big"))))
            at = int.from_bytes(head[8:16], "big")
        return out

    def tracks(self):
        """the disc's tracks in order: (kind, frames, first frame in the file, whether a GD-ROM's list)"""
        out, at = [], 0
        for tag, text in self.metadata():
            if tag not in (b"CHGD", b"CHGT", b"CHT2", b"CHTR"):
                continue
            v = dict(w.split(":", 1) for w in text.split(b"\0")[0].decode("ascii", "replace").split() if ":" in w)
            try:
                frames = int(v["FRAMES"])
            except (KeyError, ValueError):
                raise Stop("the .chd's track list is damaged")
            out.append((v.get("TYPE", ""), frames, at, tag in (b"CHGD", b"CHGT")))
            at += frames + -frames % 4                      # chdman starts a track at a fourth frame
        if not out:
            raise Stop("this .chd is not a disc's image")
        return out

    def sectors(self, n):
        """the hunk n: its sectors one after the other, without their subcode"""
        if self.kept[0] == n:
            return self.kept[1]
        want = self.frames * SECTOR
        for _ in range(8):                                  # (a hunk that repeats one that repeats one)
            if not 0 <= n < self.count:
                raise Stop("the .chd's map is damaged")
            kind, size, where = self.map[n]
            if kind != 5:
                break
            n = where
        else:
            raise Stop("the .chd's map is damaged")
        if self.kept[0] == n:
            return self.kept[1]
        if kind == -1:
            data = bytes(want)
        elif kind == 6:
            raise Stop("this .chd needs its parent .chd and is not read here" + WAY)
        else:
            self.f.seek(where)
            src = self.f.read(size)
            if len(src) != size or where + size > self.size:
                raise Stop("the .chd ends inside its hunk %d" % n)
            if kind == 4:
                data = b"".join(src[k * FRAME:k * FRAME + SECTOR] for k in range(self.frames))
            else:
                data = self.unpack(self.codecs[kind], src, want, n)
        self.kept = (n, data)
        return data

    def unpack(self, codec, src, want, n):
        try:
            if codec in (b"cdlz", b"cdzl"):
                # a byte for eight sectors (which had their error correction taken out), the sectors' packed length,
                # the sectors, the subcode
                head = (self.frames + 7) // 8
                wide = 2 if self.hunk < 65536 else 3
                size = int.from_bytes(src[head:head + wide], "big")
                body = src[head + wide:head + wide + size]
                if len(body) != size:
                    raise Stop("the .chd's hunk %d is damaged" % n)
                data = self.lzma(body, want) if codec == b"cdlz" else zlib.decompressobj(-15).decompress(body)
            elif codec == b"lzma":
                data = self.lzma(src, self.hunk)
            elif codec == b"zlib":
                data = zlib.decompressobj(-15).decompress(src)
            elif codec == b"cdfl":
                data = flac(src, want)
            elif codec in (b"cdzs", b"zstd"):
                raise Stop("this .chd is packed with Zstandard, which is not read here" + WAY)
            else:
                raise Stop("this .chd is packed in a way that is not read here (%s)" % codec.decode("ascii", "replace")
                           + WAY)
        except (lzma.LZMAError, zlib.error, EOFError, ValueError, IndexError, struct.error):
            raise Stop("the .chd's hunk %d is damaged" % n)
        if codec in (b"lzma", b"zlib"):                     # the whole frames: the sectors out of them
            if len(data) != self.hunk:
                raise Stop("the .chd's hunk %d is damaged" % n)
            return b"".join(data[k * FRAME:k * FRAME + SECTOR] for k in range(self.frames))
        if len(data) != want:
            raise Stop("the .chd's hunk %d is damaged" % n)
        return data

    @staticmethod
    def lzma(src, size):
        """chdman's LZMA: the stream alone, its length known. Read as an .lzma file with the head put in front."""
        head = b"\x5d" + struct.pack("<IQ", max(4096, 1 << (size - 1).bit_length()), size)
        return lzma.LZMADecompressor(lzma.FORMAT_ALONE).decompress(head + src)


class ChdTrack:
    """a data track in a .chd: `count` sectors from the file's frame `first` on, their data `skip` bytes in"""

    def __init__(self, chd, first, count, skip):
        self.chd, self.first, self.count, self.skip = chd, first, count, skip

    def data(self, i, n):
        """the data of n sectors from the track's sector i on"""
        out, per = [], self.chd.frames
        for frame in range(self.first + i, self.first + i + n):
            s = self.chd.sectors(frame // per)
            at = frame % per * SECTOR + self.skip
            out.append(s[at:at + 2048])
        return b"".join(out)


class FileTrack:
    """a data track in a file of its own: sectors of `size` bytes from the file's byte `off` on"""

    def __init__(self, path, size, off):
        self.f, self.size, self.off = open(path, "rb"), size, off
        self.skip = 16 if size == SECTOR else 0
        self.count = max(0, os.path.getsize(path) - off) // size

    def data(self, i, n):
        self.f.seek(self.off + i * self.size)
        raw = self.f.read(n * self.size)
        if len(raw) != n * self.size:
            raise Stop("the image ends inside a track")
        if self.size == 2048:
            return raw
        return b"".join(raw[k * self.size + self.skip:k * self.size + self.skip + 2048] for k in range(n))


# ---- the disc ----------------------------------------------------------------------------------------------------

class Disc:
    """the data tracks of the disc's high-density area, and the file system in them"""

    def __init__(self, folder):
        self.tracks = []                                    # (first sector, track)
        names = sorted(os.listdir(folder))
        gdi = [n for n in names if n.lower().endswith(".gdi")]
        cue = [n for n in names if n.lower().endswith(".cue")]
        chd = [n for n in names if n.lower().endswith(".chd")]
        if gdi:
            self.gdi(folder, gdi[0])
        elif cue:
            self.cue(folder, cue[0])
        elif chd:
            self.chd(os.path.join(folder, chd[0]))
        else:
            raise Stop("no disc image (a .gdi or a .cue with its track files, or a .chd) in %s" % folder)
        if not self.tracks:
            raise Stop("the image has no data track in the disc's high-density area")

    @staticmethod
    def path(folder, name):
        path = os.path.join(folder, name)
        if not os.path.exists(path):                        # the name in another case
            low = {n.lower(): n for n in os.listdir(folder)}
            if name.lower() not in low:
                raise Stop("the image names %s, which is not there" % name)
            path = os.path.join(folder, low[name.lower()])
        return path

    def gdi(self, folder, name):
        for line in open(os.path.join(folder, name), errors="replace").read().splitlines()[1:]:
            line = line.strip()
            if not line:
                continue
            # number, first sector, type (4 data), sector size, file (may be quoted), offset
            head, rest = line.split(None, 4)[:4], line.split(None, 4)[4]
            if rest.startswith('"'):
                fname, off = rest[1:].split('"', 1)
            else:
                fname, off = rest.rsplit(None, 1)
            if int(head[2]) == 4 and int(head[1]) >= HD:
                self.tracks.append((int(head[1]), FileTrack(self.path(folder, fname.strip()), int(head[3]),
                                                            int(off.strip() or 0))))

    def cue(self, folder, name):
        """Redump's sheet: a file a track; the high-density area starts with the third track, at sector 45000, and
        each track follows the one before"""
        files, cur = [], None
        for line in open(os.path.join(folder, name), errors="replace").read().splitlines():
            v = line.strip()
            if v.upper().startswith("FILE "):
                cur = [v[v.index('"') + 1:v.rindex('"')] if '"' in v else v.split()[1], None]
                files.append(cur)
            elif v.upper().startswith("TRACK ") and cur is not None:
                cur[1] = v.split()[2].upper()
        lba = HD
        for fname, mode in files[2:]:
            size = 2048 if mode == "MODE1/2048" else SECTOR
            if mode and mode.startswith("MODE"):
                t = FileTrack(self.path(folder, fname), size, 0)
                self.tracks.append((lba, t))
                lba += t.count
            else:                                           # sound: only its length counts, if it is there
                try:
                    lba += os.path.getsize(self.path(folder, fname)) // size
                except Stop:
                    pass

    def chd(self, path):
        """chdman's list of tracks: a GD-ROM's counts the gap before the high-density area into the track before
        it; a list made from a CD's sheet does not, so there the third track starts the area, as in a .cue. A track
        of whole sectors says its own first sector, and that is taken."""
        chd = Chd(path)
        lba = 0
        for k, (kind, frames, first, gd) in enumerate(chd.tracks()):
            if k == 2 and not gd:
                lba = HD
            if kind in ("MODE1", "MODE1_RAW"):
                t = ChdTrack(chd, first, frames, 16 if kind == "MODE1_RAW" else 0)
                at = lba
                if kind == "MODE1_RAW" and frames:
                    said = address(chd.sectors(first // chd.frames)[first % chd.frames * SECTOR + 12:][:4])
                    if said is not None:
                        at = said
                if at >= HD:
                    self.tracks.append((at, t))
            lba += frames

    def read(self, lba, n):
        """n bytes from the sector lba on"""
        out, left = [], n
        while left > 0:
            for first, t in self.tracks:
                if first <= lba < first + t.count:
                    break
            else:
                raise Stop("the image ends before sector %d" % lba)
            k = min((left + 2047) // 2048, first + t.count - lba)
            out.append(t.data(lba - first, k))
            left -= k * 2048
            lba += k
        return b"".join(out)[:n]

    def files(self):
        """every file: (path, first sector, bytes)"""
        pvd = self.read(HD + 16, 2048)
        if pvd[1:6] != b"CD001":
            raise Stop("the image's high-density area holds no file system")
        lba, n = struct.unpack_from("<I", pvd, 156 + 2)[0], struct.unpack_from("<I", pvd, 156 + 10)[0]
        out, todo = [], [("", lba, n)]
        while todo:
            base, lba, n = todo.pop()
            d, p = self.read(lba, n), 0
            while p < len(d):
                ln = d[p]
                if ln == 0:
                    p = (p // 2048 + 1) * 2048              # the rest of this sector is empty
                    continue
                elba, esize = struct.unpack_from("<I", d, p + 2)[0], struct.unpack_from("<I", d, p + 10)[0]
                flags, nl = d[p + 25], d[p + 32]
                name = d[p + 33:p + 33 + nl]
                p += ln
                if name in (b"\0", b"\1"):
                    continue
                name = name.decode("ascii", "replace").split(";")[0]
                if flags & 2:
                    todo.append((base + name + "/", elba, esize))
                else:
                    out.append((base + name, elba, esize))
        return sorted(out)


def address(head):
    """a whole sector's own number from its four address bytes (minutes, seconds, frames in BCD, the mode), or None"""
    if len(head) != 4 or head[3] != 1 or any(b >> 4 > 9 or b & 15 > 9 for b in head[:3]):
        return None
    m, s, f = ((b >> 4) * 10 + (b & 15) for b in head[:3])
    if s > 59 or f > 74:
        return None
    return (m * 60 + s) * 75 + f - 150
