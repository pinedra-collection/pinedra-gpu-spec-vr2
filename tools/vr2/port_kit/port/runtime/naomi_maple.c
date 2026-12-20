/* naomi_maple.c: what a NAOMI has on its Maple bus: the bridge to the cabinet's JVS bus (Sega's 315-6149, "MIE") on
   port A, behind it one JVS I/O board with the controls and the coin chute, and the board's 128-byte serial EEPROM, which
   is read and written through the bridge too. Written from the protocol's behaviour; Flycast's model of the same parts
   (core/hw/maple/maple_jvs.cpp, maple_if.cpp) was read as the description of what the hardware answers.

   The bus. The game points SB_MDSTAR (0x005F6C04) at a list in RAM and starts it with SB_MDST (0x005F6C18), then polls
   SB_MDST until it reads 0; here the whole list is answered at the start, and SB_ISTNRM bit 12 follows. A list entry
   is two words (bit 31 the last entry, bits 17-16 the port, bits 10-8 the pattern: 0 a frame, others one word long,
   bits 7-0 the frame's words less one; then where the answer goes) and the frame: a word of command, recipient,
   sender and count of the words that follow, then those words. A port with nothing on it answers one word of ones.

   The bridge's commands:
     0x01, 0x02  device request           answers 0x05 / 0x06, no words
     0x03, 0x04  reset, kill              answers 0x07
     0x82        its ID                   two answers 0x83 with the ID's text, 28 and 20 bytes
     0x80        firmware upload          a block for its Z80: answers 0x80 with the bytes' sum, then 0x07; the game
                                          sends its own firmware, and what 0x86 means below is that firmware's meaning
     0x84        self test                answers 0x85, a word of 0
     0x86        JVS and EEPROM           by its first byte:
        0x13  send a JVS message to a node (the game's firmware; the BIOS's firmware has 0x13 and 0x17 the other way round)
        0x17  keep a message for a node, to be sent with every later 0x19 / 0x21
        0x19, 0x21  send the kept message with a new one (before it, after it)
        0x15  hand over what the nodes answered since the last send
        0x27, 0x35, 0x33  several of the above in one
        0x0B  write the EEPROM, 0x03 read it
        0x31  the board's DIP switches and the monitor's kind
   A JVS answer is kept per channel as (0, its length, its bytes: the sync 0xE0, the master's address 0, a length, a
   status, then a report and the data of each command, a checksum).

   The I/O board (837-13551: two players of 13 switches, two coin slots, eight analog channels, six outputs) answers
   the JVS commands a game sends: 0xF0 reset, 0xF1 its address, 0x10 its name, 0x11-0x13 versions, 0x14 what it has,
   0x15 the main board's name, 0x20 switches, 0x21 coins, 0x22 analog channels, 0x30 coins taken, 0x32 / 0x33 outputs.
   Crazy Taxi's controls (naomi.h): the wheel on channel 0, the accelerator on 1, the brake on 2 (16 bits, the value in
   the high byte); player 1's start, service, up as the drive gear and down as the reverse gear; test; a coin.

   The EEPROM is eeprom.bin in the data folder: read at the start (zeros without it, which the game takes as never
   written and fills in), written back at every write.
   NAOMI_MAPLE_LOG=N: the first N frames and their answers on stderr. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "port.h"
#include "naomi.h"

#define REG(a) (*(volatile uint32_t *)(uintptr_t)(a))

static uint8_t eeprom[128];
static long maple_log;
static unsigned long n_frames, n_lists;

/* --- the controls --------------------------------------------------------------------------------------------------- */

static struct { int steer, accel, brake; unsigned buttons; } in;
static unsigned coins;
static int coin_was;

/* Pinedra (local, 2026-12-14): a player's moves recorded and played back. PND_INPUT_REC=FILE: a line "frame steer accel
   brake buttons" (buttons in hex) whenever the inputs change, the frame port_frames; written out every 600 frames and
   at the end (naomi_input_flush). PND_INPUT_PLAY=FILE: the inputs of such a file in place of the controls', each from
   its frame on (the controls then do nothing but the test switch's keys go on working through the file only) */
static FILE *rec_f;
static int rec_on = -1, rec_last[4] = { 999, 999, 999, -1 };
static struct mv { unsigned long frame; int steer, accel, brake; unsigned buttons; } *play;
static size_t play_n, play_i;
void naomi_input_flush(void)
{
    if (rec_f)
        fflush(rec_f);
}
static void moves_start(void)
{
    rec_on = 0;
    const char *r = getenv("PND_INPUT_REC"), *pl = getenv("PND_INPUT_PLAY");
    if (pl && *pl) {
        FILE *f = fopen(pl, "r");
        size_t cap = 0;
        struct mv m;
        while (f && fscanf(f, "%lu %d %d %d %x", &m.frame, &m.steer, &m.accel, &m.brake, &m.buttons) == 5) {
            if (play_n == cap)
                play = realloc(play, (cap = cap ? 2 * cap : 4096) * sizeof *play);
            play[play_n++] = m;
        }
        if (f)
            fclose(f);
        fprintf(stderr, PORT_NAME ": the moves of %s played back (%zu changes, to frame %lu)\n", pl, play_n,
                play_n ? play[play_n - 1].frame : 0);
    } else if (r && *r) {
        rec_f = fopen(r, "w");
        if (rec_f) {
            setvbuf(rec_f, 0, _IOFBF, 1 << 16);
            rec_on = 1;
            fprintf(stderr, PORT_NAME ": the moves recorded into %s\n", r);
        }
    }
}

void naomi_inputs(int steer, int accel, int brake, unsigned buttons)
{
    extern unsigned long port_frames;
    if (rec_on < 0)
        moves_start();
    if (play) {
        while (play_i + 1 < play_n && play[play_i + 1].frame <= port_frames)
            play_i++;
        if (play[play_i].frame <= port_frames)
            steer = play[play_i].steer, accel = play[play_i].accel, brake = play[play_i].brake, buttons = play[play_i].buttons;
        else
            steer = 0, accel = 0, brake = 0, buttons = 0;
    } else if (rec_on > 0) {
        if (steer != rec_last[0] || accel != rec_last[1] || brake != rec_last[2] || (int)buttons != rec_last[3]) {
            fprintf(rec_f, "%lu %d %d %d %x\n", port_frames, steer, accel, brake, buttons);
            rec_last[0] = steer, rec_last[1] = accel, rec_last[2] = brake, rec_last[3] = (int)buttons;
        }
        if (port_frames % 600 == 0)
            fflush(rec_f);
    }
    in.steer = steer < -128 ? -128 : steer > 127 ? 127 : steer;
    in.accel = accel < 0 ? 0 : accel > 255 ? 255 : accel;
    in.brake = brake < 0 ? 0 : brake > 255 ? 255 : brake;
    in.buttons = buttons;
    int coin = (buttons & NAOMI_IN_COIN) != 0;
    if (coin && !coin_was)
        coins++;
    coin_was = coin;
}

/* --- the JVS I/O board ---------------------------------------------------------------------------------------------- */

static const char board_name[] = "SEGA ENTERPRISES,LTD.;I/O BD JVS;837-13551 ;Ver1.00;98/10";

/* one JVS message for the board (its commands' bytes, without the bus's framing): its answer's bytes at out, their count;
   0 for a message nothing answers */
static int jvs_message(const uint8_t *m, int len, uint8_t *out)
{
    int n = 0;
    if (len < 1 || m[0] == 0xF0)                       /* the bus reset */
        return 0;
    if (m[0] == 0xF1 && (len < 2 || m[1] != 1))        /* an address for another board */
        return 0;
    out[n++] = 0xE0;                                   /* sync */
    out[n++] = 0;                                      /* to the master */
    n++;                                               /* the length, below */
    out[n++] = 1;                                      /* status: normal */
    switch (m[0]) {
    case 0xF1:                                         /* the address is taken */
        out[n++] = 1;
        out[n++] = 5;
        break;
    case 0x10:                                         /* the name */
        out[n++] = 1;
        memcpy(out + n, board_name, sizeof board_name);
        n += (int)sizeof board_name;
        break;
    case 0x11: out[n++] = 1; out[n++] = 0x11; break;   /* command format 1.1 */
    case 0x12: out[n++] = 1; out[n++] = 0x20; break;   /* JVS 2.0 */
    case 0x13: out[n++] = 1; out[n++] = 0x10; break;   /* communication 1.0 */
    case 0x14: {                                       /* what the board has */
        static const uint8_t has[] = { 1, 2, 13, 0,  2, 2, 0, 0,  3, 8, 0x10, 0,  0x12, 6, 0, 0,  0 };
        out[n++] = 1;
        memcpy(out + n, has, sizeof has);
        n += (int)sizeof has;
        break;
    }
    case 0x15: out[n++] = 1; break;                    /* the main board's name: taken */
    default:
        for (int i = 0; i < len && n < 200;) {
            switch (m[i]) {
            case 0x20: {                               /* switches: m[i+1] players, m[i+2] bytes a player */
                out[n++] = 1;
                out[n++] = (in.buttons & NAOMI_IN_TEST) ? 0x80 : 0;
                for (int p = 0; p < m[i + 1]; p++)
                    for (int b = 0; b < m[i + 2]; b++) {
                        uint8_t v = 0;
                        if (p == 0 && b == 0)
                            v = (uint8_t)(((in.buttons & NAOMI_IN_START) ? 0x80 : 0) | ((in.buttons & NAOMI_IN_SERVICE) ? 0x40 : 0) |
                                          ((in.buttons & NAOMI_IN_GEAR_DRIVE) ? 0x20 : 0) | ((in.buttons & NAOMI_IN_GEAR_REVERSE) ? 0x10 : 0));
                        out[n++] = v;
                    }
                i += 3;
                break;
            }
            case 0x21:                                 /* coins: m[i+1] slots, 14 bits each under two bits of state */
                out[n++] = 1;
                for (int s = 0; s < m[i + 1]; s++) {
                    unsigned c = s == 0 ? coins : 0;
                    out[n++] = (uint8_t)((c >> 8) & 0x3F);
                    out[n++] = (uint8_t)c;
                }
                i += 2;
                break;
            case 0x22:                                 /* analog channels: m[i+1] of them, 16 bits, the high byte first */
                out[n++] = 1;
                for (int ch = 0; ch < m[i + 1]; ch++) {
                    unsigned v = ch == 0 ? (unsigned)(in.steer + 128) << 8 : ch == 1 ? (unsigned)in.accel << 8 :
                                 ch == 2 ? (unsigned)in.brake << 8 : 0x8000u;
                    out[n++] = (uint8_t)(v >> 8);
                    out[n++] = (uint8_t)v;
                }
                i += 2;
                break;
            case 0x30:                                 /* coins taken: slot, count */
                if (m[i + 1] == 1)
                    coins -= ((unsigned)m[i + 2] << 8) + m[i + 3];
                out[n++] = 1;
                i += 4;
                break;
            case 0x32: case 0x33:                      /* outputs (the lamps), analog outputs: m[i+1] bytes of them */
                out[n++] = 1;
                i += m[i + 1] + 2;
                break;
            default: {
                static int said;
                if (said++ < 8)
                    fprintf(stderr, PORT_NAME ": JVS command %02X not known to the I/O board\n", m[i]);
                out[n++] = 2;                          /* report: unknown command; the rest is not read */
                i = len;
                break;
            }
            }
        }
        break;
    }
    out[2] = (uint8_t)(n - 2);                         /* what follows the length byte, the checksum with it */
    uint8_t sum = 0;
    for (int i = 1; i < n; i++)
        sum = (uint8_t)(sum + out[i]);
    out[n++] = sum;
    return n;
}

/* --- the bridge ----------------------------------------------------------------------------------------------------- */

#define CHANNELS 32
#define NODES 32
static uint8_t rx[CHANNELS][512];                      /* what the nodes answered, per channel */
static int rx_len[CHANNELS];
static uint8_t kept[NODES][256];                       /* a node's kept message: its length, its bytes */
static uint8_t *op;                                    /* the answer being written */

static void w8(unsigned v) { *op++ = (uint8_t)v; }
static void w32(uint32_t v) { memcpy(op, &v, 4); op += 4; }
static void reply(unsigned code, unsigned words) { w8(code); w8(0x00); w8(0x20); w8(words); }

/* a message to a node (0xFF: all of them, which is the one board); its answer joins the channel's */
static void jvs_send(unsigned node, unsigned channel, const uint8_t *m, int len)
{
    uint8_t ans[256];
    if (node != 1 && node != 0xFF)
        return;
    int n = jvs_message(m, len, ans);
    if (n <= 0 || rx_len[channel] + n + 2 > (int)sizeof rx[0])
        return;
    uint8_t *p = rx[channel] + rx_len[channel];
    p[0] = 0;                                          /* arrived well */
    p[1] = (uint8_t)n;
    memcpy(p + 2, ans, (size_t)n);
    rx_len[channel] += n + 2;
}

/* a message with the node's kept one before or after it */
static void jvs_send_kept(unsigned node, unsigned channel, const uint8_t *m, int len, int kept_first)
{
    uint8_t buf[512];
    int k = node >= 1 && node <= NODES ? kept[node - 1][0] : 0;
    if (len < 0 || len > 255)
        return;
    if (kept_first) {
        memcpy(buf, kept[node >= 1 && node <= NODES ? node - 1 : 0] + 1, (size_t)k);
        memcpy(buf + k, m, (size_t)len);
    } else {
        memcpy(buf, m, (size_t)len);
        memcpy(buf + len, kept[node >= 1 && node <= NODES ? node - 1 : 0] + 1, (size_t)k);
    }
    jvs_send(node, channel, buf, len + k);
}

/* the channel's answers handed over */
static void jvs_receive(unsigned channel)
{
    int n = rx_len[channel];
    if (n == 0) {
        reply(0x87, 5);
        w8(0x32); w8(0xFF); w8(0xFF); w8(0xFF);
        w32(0xFFFFFF00u); w32(0); w32(0); w32(0);
        return;
    }
    int words = (n + 22) / 4 + 1;                      /* the whole answer in words, its first one counted */
    uint8_t *start = op;
    reply(0x87, (unsigned)words);
    w8(0x16); w8(0xFF); w8(0xFF); w8(0xFF);
    w32(0xFFFFFF00u); w32(0); w32(0);
    w8(0); w8(channel); w8(0x8E);                      /* 0x8E: no further board asks for an address */
    memcpy(op, rx[channel], (size_t)n);
    op += n;
    while (op - start < words * 4)
        w8(0);
    rx_len[channel] = 0;
}

static void eeprom_save(void)
{
    char path[1024];
    snprintf(path, sizeof path, "%s/eeprom.bin", port_data_dir);
    FILE *f = fopen(path, "wb");
    if (f) {
        fwrite(eeprom, 1, sizeof eeprom, f);
        fclose(f);
    }
}

/* command 0x86: d its bytes after the frame's first word, count of them */
static void bridge_86(const uint8_t *d, int count)
{
    if (count < 1) {
        reply(0x87, 0);
        return;
    }
    unsigned sub = d[0], node = 0, channel = 0;
    const uint8_t *m = 0;
    int len = 0;
    if (count >= 3) {
        if (sub != 0x17 && count >= 8) {               /* 0x17, keeping a message, has the short form */
            channel = d[5] & (CHANNELS - 1);
            node = d[6];
            len = d[7];
            m = d + 8;
            if (len > count - 8)
                len = count - 8;
        } else {
            node = d[1];
            len = d[2];
            m = d + 3;
            if (len > count - 3)
                len = count - 3;
        }
    }
    switch (sub) {
    case 0x17:                                         /* keep a message for a node */
        if (len > 0 && node >= 1 && node <= NODES) {
            kept[node - 1][0] = (uint8_t)len;
            memcpy(kept[node - 1] + 1, m, (size_t)len);
        }
        reply(0x87, 1);
        w8(sub + 1); w8(0); w8((unsigned)len + 1); w8(0);
        break;
    case 0x13:                                         /* send a message */
        rx_len[channel] = 0;
        if (m)
            jvs_send(node, channel, m, len);
        reply(0x87, 1);
        w8(0x18); w8(channel); w8(0x8E); w8(0);
        break;
    case 0x19: case 0x21:                              /* send with the kept message before it, after it */
        rx_len[channel] = 0;
        if (m)
            jvs_send_kept(node, channel, m, len, sub == 0x19);
        reply(0x87, 1);
        w8(0x18); w8(channel); w8(0x8E); w8(0);
        break;
    case 0x15:                                         /* hand over the answers */
        jvs_receive(count >= 2 ? d[1] & (CHANNELS - 1) : 0);
        break;
    case 0x33:                                         /* hand over, then send with the kept message */
        jvs_receive(channel);
        if (m)
            jvs_send_kept(node, channel, m, len, 0);
        reply(0x87, 1);
        w8(0x18); w8(channel); w8(0x8E); w8(0);
        break;
    case 0x35:                                         /* hand over, then several messages */
        jvs_receive(channel);
        /* fall through */
    case 0x27: {                                       /* several messages: a count, then node, length, bytes each */
        rx_len[channel] = 0;
        int k = count > 6 ? d[6] : 0, at = 7;
        for (int i = 0; i < k && at + 2 <= count; i++) {
            unsigned nd = d[at];
            int l = d[at + 1];
            if (at + 2 + l > count)
                break;
            jvs_send_kept(nd, channel, d + at + 2, l, 0);
            at += l + 2;
        }
        reply(0x87, 1);
        w8(0x26); w8(channel); w8(0x8E); w8(0);
        break;
    }
    case 0x0B: {                                       /* write the EEPROM: where, how many, a spare byte, the bytes */
        int at = count > 1 ? d[1] % (int)sizeof eeprom : 0, n = count > 2 ? d[2] : 0;
        if (n > (int)sizeof eeprom - at)
            n = (int)sizeof eeprom - at;
        if (n > count - 4)
            n = count - 4;
        if (n > 0) {
            memcpy(eeprom + at, d + 4, (size_t)n);
            eeprom_save();
        }
        reply(0x87, 1);
        memcpy(op, eeprom, 4);
        op += 4;
        break;
    }
    case 0x03: {                                       /* read the EEPROM from an address on */
        int at = count > 1 ? d[1] % (int)sizeof eeprom : 0;
        reply(0x87, sizeof eeprom / 4);
        memcpy(op, eeprom + at, sizeof eeprom - (size_t)at);
        op += sizeof eeprom - (size_t)at;
        break;
    }
    case 0x31:                                         /* the DIP switches (all off) and the monitor: 31 kHz */
        reply(0x87, 5);
        w8(0x32); w8(0xFF); w8(0xFF); w8(0xFF);
        w8(0x00); w8(0xFF); w8(0xF9); w8(0xFF);
        w32(0); w32(0); w32(0);
        break;
    case 0x01:
        reply(0x87, 1);
        w8(2); w8(0); w8(0); w8(0);
        break;
    default: {
        static int said;
        if (said++ < 8)
            fprintf(stderr, PORT_NAME ": Maple command 0x86, sub-command %02X: not known to the bridge\n", sub);
        reply(0xFD, 0);
        break;
    }
    }
}

/* a frame for the bridge (words of it) and its answer; the answer's words */
static int bridge_frame(const uint32_t *frame, int words, uint32_t *out)
{
    static const char id[] = "315-6149    COPYRIGHT SEGA ENTERPRISES CO,LTD.  1998";
    const uint8_t *b = (const uint8_t *)frame, *d = b + 4;
    int count = words * 4 - 4;
    unsigned cmd = b[0], to = b[1], from = b[2];
    memset(out, 0, 1024);
    op = (uint8_t *)out;
    switch (cmd) {
    case 0x01: w8(0x05); w8(from); w8(to); w8(0); break;
    case 0x02: w8(0x06); w8(from); w8(to); w8(0); break;
    case 0x03: case 0x04: w8(0x07); w8(from); w8(to); w8(0); break;
    case 0x84: w8(0x85); w8(from); w8(to); w8(1); w32(0); break;
    case 0x82:
        reply(0x83, 7);
        memcpy(op, id, 28), op += 28;
        reply(0x83, 5);
        memcpy(op, id + 28, 20), op += 20;
        break;
    case 0x80: {                                       /* a block of firmware: 0xFF in its second byte ends the upload */
        if (count >= 2 && d[1] == 0xFF) {
            reply(0x07, 0);
            break;
        }
        uint8_t sum = 0;
        for (int i = 0; i < 0x1C && i < count; i++)
            sum = (uint8_t)(sum + d[i]);
        reply(0x80, 1);
        w32(sum);
        reply(0x07, 0);
        break;
    }
    case 0x86:
        bridge_86(d, count);
        break;
    default: {
        static int said;
        if (said++ < 8)
            fprintf(stderr, PORT_NAME ": Maple command %02X: not known to the bridge\n", cmd);
        reply(0xFD, 0);
        break;
    }
    }
    int n = (int)(op - (uint8_t *)out);
    return (n + 3) / 4;
}

/* --- the bus -------------------------------------------------------------------------------------------------------- */

static uint32_t *ram_at(uint32_t a)
{
    if ((a & 0x1C000000u) != 0x0C000000u)
        return 0;
    return (uint32_t *)(uintptr_t)PORT_CANON(a & ~3u);
}

static uint32_t swap32(uint32_t v) { return v >> 24 | ((v >> 8) & 0xFF00u) | ((v << 8) & 0xFF0000u) | v << 24; }

static void log_words(const char *what, const uint32_t *w, int n)
{
    fprintf(stderr, "maple %s:", what);
    for (int i = 0; i < n * 4 && i < 96; i++)
        fprintf(stderr, " %02X", ((const uint8_t *)w)[i]);
    fprintf(stderr, n * 4 > 96 ? " ...\n" : "\n");
}

static void maple_dma(uint32_t addr)
{
    int swap = REG(0xA05F6CE8u) == 0;                  /* SB_MMSEL 0: the words' bytes the other way round */
    n_lists++;
    for (int guard = 0; guard < 256; guard++) {
        uint32_t *e = ram_at(addr);
        if (!e)
            break;
        uint32_t h = e[0];
        int last = (int)(h >> 31), words = (int)(h & 0xFF) + 1, pattern = (int)((h >> 8) & 7), port = (int)((h >> 16) & 3);
        if (pattern == 0) {
            static uint32_t in_buf[256], out[256 + 8];
            uint32_t *to = ram_at(e[1] & 0x1FFFFFE0u);
            int n = 1;
            for (int i = 0; i < words; i++)
                in_buf[i] = swap ? swap32(e[2 + i]) : e[2 + i];
            if (port == 0)
                n = bridge_frame(in_buf, words, out);
            else
                out[0] = 0xFFFFFFFFu;                  /* nothing on this port */
            if (maple_log > 0 && port == 0) {
                maple_log--;
                log_words("to the bridge", in_buf, words);
                log_words("its answer   ", out, n);
            }
            if (to)
                for (int i = 0; i < n; i++)
                    to[i] = swap ? swap32(out[i]) : out[i];
            n_frames++;
            addr += (uint32_t)(2 + words) * 4;
        } else
            addr += 4;
        if (last)
            break;
    }
    hw_raise_later(12, 50);                            /* the list's end */
}

int naomi_maple_read(uint32_t a, uint32_t *v)
{
    if (a == 0xA05F6C18u) {                            /* SB_MDST: the list is done when it is started */
        *v = 0;
        return 1;
    }
    return 0;
}

int naomi_maple_write(uint32_t a, uint32_t v)
{
    if (a == 0xA05F6C18u) {
        if ((v & 1) && (REG(0xA05F6C14u) & 1)) {
            if (n_lists == 0)
                fprintf(stderr, PORT_NAME ": the first Maple list, at %08X, after %llu instructions\n", REG(0xA05F6C04u), interp_icount);
            maple_dma(REG(0xA05F6C04u) & 0x1FFFFFE0u);
        }
        return 1;
    }
    return 0;
}

void naomi_maple_init(void)
{
    char path[1024];
    maple_log = getenv("NAOMI_MAPLE_LOG") ? atol(getenv("NAOMI_MAPLE_LOG")) : 0;
    REG(0xA05F6CE8u) = 1;                              /* SB_MMSEL as a reset leaves it */
    snprintf(path, sizeof path, "%s/eeprom.bin", port_data_dir);
    FILE *f = fopen(path, "rb");
    if (f) {
        size_t n = fread(eeprom, 1, sizeof eeprom, f);
        fclose(f);
        fprintf(stderr, PORT_NAME ": %s, %zu bytes: the EEPROM\n", path, n);
    }
}
