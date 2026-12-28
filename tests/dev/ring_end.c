/* The device layer's ring walker at the ring's end (driver/src/dev.c, emulated), for tests/test_packet_len.py.
 *
 *     ring_end LEN0 LEN1 ... LEN255
 *
 * LENn is the number of words of a packet whose opcode byte is n, as the caller counts them. The program prints the
 * driver's own count of every opcode byte ("len OP N"). Then it puts one packet into the ring with 1 to 12 words left
 * before its end, alone and behind three one-word packets of the same call, a one-word packet behind it: for the
 * opcodes 0x00 to 0x0F and three more whose low bits are opcode 9's (a full turn of the ring each, so not all 256:
 * the walker knows a packet by its count alone, and the counts are printed for all).
 * The ring must then hold what SPEC section 7.1 asks for by the caller's counts: the packet whole before the end, or
 * NOPs to the end and the packet whole at the start, the next packet right behind it. Every other word of the ring
 * is compared too. A packet's later words carry opcode 6 in their top byte (nine words): a walker that counts the
 * packet too short takes them for packets and shows it. Lines "fail ...", then "checks N fails M". */
#include "dev.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MASK (PND_RING_WORDS - 1)
#define POISON 0xDDDDDDDDu

static unsigned want[256];
static uint32_t zero[PND_RING_WORDS];       /* NOPs */
static uint32_t expect[PND_RING_WORDS];     /* the ring as it should be */
static uint32_t t;                          /* ... and its tail */
static pnd_dev *d;

static uint32_t *ring(void)
{
    return (uint32_t *)dev_ptr(d, PND_RING);
}

static void fresh(void)
{
    if (d)
        dev_close(d);
    d = dev_open(1, 0);
    memset(expect, 0, sizeof expect);
    t = 0;
}

/* the tail to `to`, with NOPs */
static void go(uint32_t to)
{
    uint32_t n = (to - t) & MASK;
    dev_submit(d, zero, n);
    if (t + n <= PND_RING_WORDS)
        memset(expect + t, 0, n * 4);
    else {
        memset(expect + t, 0, (PND_RING_WORDS - t) * 4);
        memset(expect, 0, (t + n - PND_RING_WORDS) * 4);
    }
    t = to;
}

/* whole packets by the caller's counts: NOPs to the end before one that does not fit there */
static void place(const uint32_t *w, unsigned n)
{
    for (unsigned i = 0; i < n;) {
        unsigned len = want[w[i] >> 24];
        if (len > PND_RING_WORDS - t) {
            while (t < PND_RING_WORDS)
                expect[t++] = 0;
            t = 0;
        }
        memcpy(expect + t, w + i, len * 4);
        t = (t + len) & MASK;
        i += len;
    }
}

int main(int argc, char **argv)
{
    if (argc != 257) {
        fprintf(stderr, "usage: ring_end LEN0 ... LEN255\n");
        return 2;
    }
    for (int i = 0; i < 256; i++) {
        want[i] = (unsigned)atoi(argv[1 + i]);
        if (want[i] < 1 || want[i] > 9)
            return 2;
        printf("len %02x %u\n", i, pnd_packet_len(((uint32_t)i << 24) | 0x00FFFFFFu));
    }
    unsigned checks = 0, fails = 0;
    fresh();
    static const uint8_t ops[] = { 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 0x19, 0x89, 0xFF };
    for (unsigned o = 0; o < sizeof ops; o++)
        for (unsigned left = 1; left <= 12; left++)
            for (unsigned before = 0; before <= 3; before += 3) {
                unsigned op = ops[o];
                uint32_t buf[64], n = 0;
                for (unsigned i = 0; i < 64; i++)
                    buf[i] = 0x5A5A5A5Au;               /* what a walker reads when it runs past the packets given */
                for (unsigned i = 0; i < before; i++)
                    buf[n++] = 0x04A00000u | i;         /* one word each (FRAME_END's opcode) */
                buf[n++] = (op << 24) | 0x00C0FFEEu;
                for (unsigned i = 1; i < want[op]; i++)
                    buf[n++] = 0x06000000u | (op << 8) | i;
                buf[n++] = 0x04B00000u | left;          /* the next packet */
                uint32_t at = PND_RING_WORDS - left - before;
                go(at);
                for (uint32_t i = at; i < PND_RING_WORDS + 32; i++)
                    ring()[i & MASK] = expect[i & MASK] = POISON;
                dev_submit(d, buf, n);
                place(buf, n);
                checks++;
                if (memcmp(ring(), expect, sizeof expect)) {
                    uint32_t k = 0;
                    while (ring()[k] == expect[k])
                        k++;
                    for (uint32_t i = at; i < PND_RING_WORDS + 32; i++)     /* the first one from the packets' place on */
                        if (ring()[i & MASK] != expect[i & MASK]) {
                            k = i & MASK;
                            break;
                        }
                    printf("fail op %02x, %u words, %u left%s: ring word %u is %08x, should be %08x\n", op, want[op],
                           left, before ? " behind three packets" : "", k, ring()[k], expect[k]);
                    fails++;
                    fresh();                            /* the tail is not known any more */
                }
            }
    printf("checks %u fails %u\n", checks, fails);
    dev_close(d);
    return 0;
}
