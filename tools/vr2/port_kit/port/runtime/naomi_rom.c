/* naomi_rom.c: a NAOMI's ROM board and what else the board has that a Dreamcast has not, for a game run from its entry
   point (port/port.conf: MACHINE = naomi).

   The state. A NAOMI game does not start a bare machine: the BIOS has run, loaded the game's image from the ROM board
   and left its own code and data in RAM below it, which the game uses: the exception vectors (VBR 0x0C000000) with the
   table of interrupt handlers at 0x0C0001C0 + INTEVT / 8, and the header's copy and system data at 0x0C01F000. So the
   runner starts from the machine as Flycast saved it at the game's entry (Pinedra's tools/decomp/flycast_entry.py):
   entry_ram.bin (system RAM), entry_aram.bin (sound RAM), entry_regs.txt (the registers).

   The BIOS ROM (bios.bin, 2 MB: epr-21576h.ic27 of the user's naomi.zip) is mapped at its address. The game copies a
   block of the BIOS's services out of it itself (0x00060000, 28 KB, to 0x0C018000) and calls them through the table at
   that block's start; without the file the copy the state already holds is what runs. The services keep their records
   in the board's battery RAM (0x00200000, 32 KB: sram.bin, read at the start and written back at the end).

   The ROM board (rom.bin: the ROM set laid out as one image, tools/decomp/naomi_rom.py) through its registers:
     0x005F7000 ROM_OFFSETH   bits 14-0 the offset's bits 30-16, bit 15 "the offset moves on after each word read"
     0x005F7004 ROM_OFFSETL   the offset's bits 15-0
     0x005F7008 ROM_DATA      a 16-bit word at the offset
     0x005F700C DMA_OFFSETH, 0x005F7010 DMA_OFFSETL, 0x005F7014 DMA_COUNT: where a G1 DMA reads
   and the G1 DMA (0x005F7404 the destination, 0x005F7408 the length, 0x005F7414 enable, 0x005F7418 start), which ends
   with SB_ISTNRM bit 14. Crazy Taxi's board is the kind MAME and Flycast call M2: with bit 29 of the PIO offset clear
   it is in its "4 MB mode", where the offset's bits 26-22 move up one place.

   THE CIPHER IS A STAND-IN. The M2 board has Sega's 315-5881 chip: the game writes enciphered bytes into the board's
   RAM (offsets 0x4xx2xxxx), gives the chip an address there and a key (offsets 0x4001FFF8, FFFA, FFFC) and reads the
   plain words back at 0x4001FFFE. The cipher itself is not modelled here (its tables are known only from MAME's
   315-5881_crypt.cpp). Crazy Taxi uses it for one thing: at its start it deciphers 0x500 bytes of ROM 0x3FF000 with
   the key 0x219, and from then on compares that block, a byte a frame, with the ROM header in RAM (its image's first
   0x500 bytes), spoiling its own memory when a byte differs. So the plain text is the ROM header, and that is what a
   read of 0x4001FFFE hands out here, from the header's start after each key written. Any other key is reported.
   The other registers of the block (the communication board, the DIMM board, the multiboard, the LED) read as Flycast's
   cartridge answers them (0xFFFF, the DIMM status 0x7FFF, the multiboard's two 1), and take writes without effect. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#include "port.h"
#include "naomi.h"

#define REG(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define BIOS_AT 0xA0000000u
#define BIOS_SIZE 0x00200000u
#define SRAM_AT 0xA0200000u
#define SRAM_SIZE 0x00008000u

const char *port_data_dir = "data";

static const uint8_t *rom;
static uint32_t rom_size;
static uint32_t pio_off, dma_off, dma_count;
static uint32_t plain_at;                /* the cipher's stand-in: where in the ROM header the next plain word is */
static int pio_inc, debug;
static unsigned long n_pio, n_dma, dma_bytes;

/* NAOMI_LOG_PIO=1 (Pinedra, 2026-12-13, a probe): the PIO reads from one offset written to the next as a sequence; a
   sequence's first 16 bytes reported when they are a stream's header ("SPSD") whose format byte (8) is not 0-3, when
   they are no such header, and when the offset was not where the sequence's reads had left it (someone else, an
   interrupt's handler, used the board meanwhile). At most 400 lines; the counts at the end (naomi_rom_report) */
static int log_pio = -1, seq_n, seq_bad;
static uint32_t seq_off;
static uint8_t seq_b[16];
static unsigned long n_seq, n_spsd, n_odd, n_moved, n_lines;
static void seq_word(uint32_t at, uint32_t v)
{
    if (log_pio < 0)
        log_pio = getenv("NAOMI_LOG_PIO") && atoi(getenv("NAOMI_LOG_PIO")) != 0;
    if (!log_pio)
        return;
    if (seq_n == 0)
        seq_off = at, seq_bad = 0, n_seq++;
    else if (at != seq_off + 2u * (uint32_t)seq_n && !seq_bad)
        seq_bad = 1, n_moved++;
    if (seq_n < 8) {
        seq_b[2 * seq_n] = (uint8_t)v;
        seq_b[2 * seq_n + 1] = (uint8_t)(v >> 8);
    }
    if (++seq_n == 8) {
        int spsd = !memcmp(seq_b, "SPSD", 4), odd = spsd ? seq_b[8] > 3 : 1;
        n_spsd += spsd && !odd;
        n_odd += spsd && odd;
        if ((odd || seq_bad) && n_lines < 400) {
            n_lines++;
            fprintf(stderr, PORT_NAME ": PIO sequence %lu at %08X%s%s:", n_seq, seq_off, spsd ? " (a stream's header, format odd)" : "",
                    seq_bad ? " (the offset moved under it)" : "");
            for (int i = 0; i < 16; i++)
                fprintf(stderr, " %02X", seq_b[i]);
            fprintf(stderr, "\n");
        }
    }
}
void naomi_rom_report(void)
{
    if (log_pio > 0)
        fprintf(stderr, PORT_NAME ": PIO sequences %lu: stream headers %lu right, %lu with an odd format; %lu with the offset "
                "moved under them\n", n_seq, n_spsd, n_odd, n_moved);
}

static void data_path(const char *name, char *out, size_t size) { snprintf(out, size, "%s/%s", port_data_dir, name); }

/* a file of the data folder read to a place; the bytes read, or -1 without the file */
static long read_file(const char *name, void *to, size_t max)
{
    char path[1024];
    data_path(name, path, sizeof path);
    FILE *f = fopen(path, "rb");
    if (!f)
        return -1;
    size_t n = fread(to, 1, max, f);
    fclose(f);
    fprintf(stderr, PORT_NAME ": %s, %zu bytes at 0x%08X\n", path, n, (unsigned)(uintptr_t)to);
    return (long)n;
}

static void need(long n, const char *name, const char *what)
{
    if (n >= 0)
        return;
    fprintf(stderr, PORT_NAME ": no %s in the data folder %s (%s; --data DIR, port/README-naomi.md)\n", name, port_data_dir, what);
    exit(2);
}

void naomi_save(void)
{
    char path[1024];
    data_path("sram.bin", path, sizeof path);
    FILE *f = fopen(path, "wb");
    if (!f)
        return;
    fwrite((const void *)(uintptr_t)SRAM_AT, 1, SRAM_SIZE, f);
    fclose(f);
}

void naomi_load_state(void)
{
    char path[1024];
    debug = getenv("NAOMI_DEBUG_ROM") != 0;
    need(read_file("entry_ram.bin", (void *)(uintptr_t)0x8C000000u, PORT_RAM_SIZE), "entry_ram.bin", "system RAM at the game's entry");
    need(read_file("entry_aram.bin", (void *)(uintptr_t)0xA0800000u, PORT_ARAM_SIZE), "entry_aram.bin", "sound RAM at the game's entry");

    /* the registers: "name hex" a line. The start code sets its own stack and clears the rest */
    uint32_t vbr = PORT_VBR, sr = 0x600000F0u, gbr = 0, fpscr = 0x00040001u, r15 = PORT_INTERP_STACK;
    data_path("entry_regs.txt", path, sizeof path);
    FILE *f = fopen(path, "r");
    need(f ? 0 : -1, "entry_regs.txt", "the registers at the game's entry");
    char name[32];
    unsigned v;
    while (fscanf(f, "%31s %x", name, &v) == 2) {
        if (!strcmp(name, "vbr")) vbr = v;
        else if (!strcmp(name, "sr")) sr = v;
        else if (!strcmp(name, "gbr")) gbr = v;
        else if (!strcmp(name, "fpscr")) fpscr = v;
        else if (!strcmp(name, "r15")) r15 = v;
        else if (!strcmp(name, "pc") && v != PORT_ENTRY)
            fprintf(stderr, PORT_NAME ": the state's pc is %08X, this build's entry %08X\n", v, PORT_ENTRY);
    }
    fclose(f);
    interp_set_start(vbr, sr, gbr, fpscr, r15);
    fprintf(stderr, PORT_NAME ": entry %08X, VBR %08X, SR %08X, FPSCR %08X\n", PORT_ENTRY, vbr, sr, fpscr);

    /* the ROM set's image, as the board's address space */
    data_path("rom.bin", path, sizeof path);
    int fd = open(path, O_RDONLY);
    struct stat st;
    if (fd < 0 || fstat(fd, &st) < 0)
        need(-1, "rom.bin", "the ROM set laid out as one image, tools/decomp/naomi_rom.py");
    rom_size = (uint32_t)st.st_size;
    rom = mmap(0, rom_size, PROT_READ, MAP_PRIVATE, fd, 0);
    if (rom == MAP_FAILED) {
        perror(path);
        exit(2);
    }
    fprintf(stderr, PORT_NAME ": %s, %u bytes: the ROM board\n", path, rom_size);

    if (read_file("bios.bin", (void *)(uintptr_t)BIOS_AT, BIOS_SIZE) < 0)
        fprintf(stderr, PORT_NAME ": no bios.bin in %s: the BIOS's services run as the state holds them\n", port_data_dir);
    read_file("sram.bin", (void *)(uintptr_t)SRAM_AT, SRAM_SIZE);
    atexit(naomi_save);
    naomi_maple_init();
}

/* an offset of the board's address space as the image's: the M2 board's 4 MB mode, then its 29 bits */
static uint32_t board_offset(uint32_t off)
{
    if (!(pio_off & 0x20000000u))
        off = (off & 0x103FFFFFu) | ((off & 0x07C00000u) << 1);
    return off & 0x1FFFFFFFu;
}

static uint32_t pio_read(void)
{
    uint32_t v = 0xFFFF;
    if (pio_off & 0x40000000u) {                       /* the cipher's plain words, the high byte the first: see the top */
        if ((pio_off & 0x1FFFFu) == 0x1FFFEu && plain_at + 1 < rom_size) {
            v = (uint32_t)rom[plain_at] << 8 | (uint32_t)rom[plain_at + 1];
            plain_at += 2;
        }
        return v;                                      /* (the offset stays: every word is read at 0x4001FFFE) */
    } else {
        uint32_t o = board_offset(pio_off);
        if (o + 1 < rom_size)
            v = (uint32_t)rom[o] | (uint32_t)rom[o + 1] << 8;
        seq_word(pio_off, v);
    }
    if (pio_inc)
        pio_off += 2;
    n_pio++;
    return v;
}

/* the G1 DMA: GDLEN bytes (in units of 32) from the board at the DMA offset to system RAM or to the sound RAM (a game's
   music: the arcade Crazy Taxi fills its stream buffers at the top of the sound RAM this way), at once; its end's
   interrupt a little later */
static void g1_dma(void)
{
    uint32_t dst = REG(0xA05F7404u) & 0x1FFFFFE0u, len = (REG(0xA05F7408u) + 31u) & ~31u;
    uint32_t o = board_offset(dma_off);
    if (debug || n_dma < 4)
        fprintf(stderr, PORT_NAME ": G1 DMA %u: ROM %08X (offset %08X) -> %08X, %u bytes\n", (unsigned)n_dma, o, dma_off, dst, len);
    uint8_t *to = 0;
    if ((dst & 0x1C000000u) == 0x0C000000u && (dst & PORT_RAM_MASK) + len <= PORT_RAM_SIZE)
        to = (uint8_t *)(uintptr_t)PORT_CANON(dst);
    else if (dst >= 0x00800000u && dst - 0x00800000u + len <= PORT_ARAM_SIZE)
        to = (uint8_t *)(uintptr_t)(0xA0800000u + (dst - 0x00800000u));
    if (to) {
        uint32_t have = o < rom_size ? rom_size - o : 0, n = len < have ? len : have;
        memcpy(to, rom + o, n);
        memset(to + n, 0, len - n);                    /* past the board's end */
    } else {
        static int said;
        if (said++ < 8)
            fprintf(stderr, PORT_NAME ": G1 DMA to %08X, %u bytes: neither RAM nor sound RAM, dropped\n", dst, len);
    }
    dma_off += len;
    n_dma++, dma_bytes += len;
    REG(0xA05F74F4u) = dst + len;                      /* SB_GDSTARD, SB_GDLEND: where the transfer stands */
    REG(0xA05F74F8u) = len;
    REG(0xA05F7418u) = 0;
    hw_raise_later(14, 100);
}

int naomi_mmio_read(uint32_t a, int size, uint32_t *v)
{
    (void)size;
    if (a >= 0xA05F6C00u && a < 0xA05F6D00u)
        return naomi_maple_read(a, v);
    if (a == 0xA05F7418u) {                            /* SB_GDST: a DMA is done when it is started */
        *v = 0;
        return 1;
    }
    if (a < 0xA05F7000u || a >= 0xA05F7100u)
        return 0;
    switch (a) {
    case 0xA05F7000u: *v = ((pio_off >> 16) & 0x7FFF) | (pio_inc ? 0x8000u : 0); break;
    case 0xA05F7004u: *v = pio_off & 0xFFFF; break;
    case 0xA05F7008u: *v = pio_read(); break;
    case 0xA05F700Cu: *v = (dma_off >> 16) & 0xFFFF; break;
    case 0xA05F7010u: *v = dma_off & 0xFFFF; break;
    case 0xA05F7014u: *v = dma_count & 0xFFFF; break;
    case 0xA05F704Cu: *v = 0x7FFF; break;              /* the DIMM board's status */
    case 0xA05F7050u: case 0xA05F7054u: *v = 1; break; /* the multiboard's offset and data */
    case 0xA05F7078u: *v = 1; break;                   /* the board ID's serial line */
    default: *v = 0xFFFF; break;
    }
    if (debug && a != 0xA05F7008u)
        fprintf(stderr, PORT_NAME ": ROM board read %08X = %04X\n", a, *v);
    return 1;
}

int naomi_mmio_write(uint32_t a, uint32_t v, int size)
{
    (void)size;
    if (a >= 0xA05F6C00u && a < 0xA05F6D00u)
        return naomi_maple_write(a, v);
    if (a == 0xA05F7418u) {                            /* SB_GDST */
        if ((v & 1) && (REG(0xA05F7414u) & 1))
            g1_dma();
        return 1;
    }
    if (a < 0xA05F7000u || a >= 0xA05F7100u)
        return 0;
    if (debug)
        fprintf(stderr, PORT_NAME ": ROM board write %08X = %04X\n", a, v);
    switch (a) {
    case 0xA05F7000u:
        pio_inc = (v & 0x8000u) != 0;
        pio_off = (pio_off & 0x0000FFFFu) | ((v & 0x7FFFu) << 16);
        seq_n = 0;
        break;
    case 0xA05F7004u: pio_off = (pio_off & 0xFFFF0000u) | (v & 0xFFFFu); seq_n = 0; break;
    case 0xA05F7008u:                                  /* a write to the board: the cipher's RAM, address and key */
        if ((pio_off & 0x40000000u) && !(pio_off & 0x00020000u) && (pio_off & 0x1FFFFu) == 0x1FFFCu) {
            plain_at = 0;                              /* the key: a new stream */
            if ((v & 0xFFFF) != 0x219)
                fprintf(stderr, PORT_NAME ": the ROM board's cipher asked with the key %04X: not modelled, the ROM header is "
                                "handed out (naomi_rom.c)\n", v & 0xFFFF);
            else
                fprintf(stderr, PORT_NAME ": the ROM board's cipher (key 0219): the ROM header handed out in its place\n");
        } else if (!(pio_off & 0x40000000u)) {
            static int said;
            if (!said++)
                fprintf(stderr, PORT_NAME ": a write to the ROM board (offset %08X, %04X): dropped\n", pio_off, v);
        }
        if (pio_inc)
            pio_off += 2;
        break;
    case 0xA05F700Cu: dma_off = (dma_off & 0x0000FFFFu) | ((v & 0x7FFFu) << 16); break;
    case 0xA05F7010u: dma_off = (dma_off & 0xFFFF0000u) | (v & 0xFFFFu); break;
    case 0xA05F7014u: dma_count = v; break;
    default: break;
    }
    return 1;
}
