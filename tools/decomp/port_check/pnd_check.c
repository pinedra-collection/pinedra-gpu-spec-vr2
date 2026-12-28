/* pnd_check.c - Pinedra: the original beside the C, in the running port (doc/DECOMP.md,
   section 6.3; put into a decomp's port by tools/decomp/port_check/port_check.py).

   A decomp's C is proven on the SH-4, a function at a time, on test cases. The port runs it compiled by another compiler
   for another processor, on the states the game reaches. This checks exactly that: with PORT_CHECK=N in the environment
   the game's main function runs in the port's SH-4 interpreter (sh4.c), which runs the original's bytes from the
   console's RAM, and at a call of a function that has C the interpreter does one of three things (pnd_check_decide):

     check      the first N calls of each function: the process forks. The child takes a copy of the console's RAM of its
                own, calls the function's C as the port would, and leaves the result and its RAM in a buffer shared with
                the parent. The parent interprets the function's original bytes, and then compares: the result, XMTRX,
                and every byte of RAM. The game goes on from the parent's state, the original's.
     interpret  after that, while any function it can reach still has checks left: only an interpreted function's
                calls are seen, so a function stays interpreted until everything below it has had its turn
     the C      after that: the port as it is

   The fork is what makes a second run harmless: what the C does to anything but RAM (the store queues, the registers,
   the runtime's own state) happens in the child and is gone with it. The child closes every file it inherited (the
   display's connection among them), takes no interrupts and makes no checks of its own.

   Not compared: a call an interrupt came into in the parent (the handler changes RAM; the child takes none); a call
   whose child did not come back (it waits for an interrupt, it called something that needs the display or a file).
   The bytes below the stack pointer the function was entered with are left out: the interpreter's frames lie there in
   RAM, the C's on the host's stack.

   The original stores a function's address as its console address, C code as the C function's own address in the port
   (a call through either arrives at the same function): the two count as the same word. The interpreter reads and
   writes the port's own memory where a pointer leads there (sh4.c), as the C does: the runtime hands the game such
   pointers (the pad's state).

   Only the game's own C is checked this way: a function the runtime replaces (port/runtime's host versions of
   hardware-facing library code) runs as the runtime's, as before, and a function with no C is interpreted, as before.

   PORT_CHECK=N            checks a function (0 or unset: off)
   PORT_CHECK_LOG=FILE     the differences as they are found (default check.log)
   PORT_CHECK_TSV=FILE     at the end, a line a function: what was seen of it (default check.tsv)
   PORT_CHECK_ONLY=a,b,c   only these functions are checked (names); the others count as done
   PORT_CHECK_SKIP=a,b,c   these are never checked or interpreted: the port's C runs for them
   PORT_CHECK_SAVE=a,b,c   for these, every compared call is saved into PORT_CHECK_SAVE_DIR (default .): RAM before the
                           call (<name>.<n>.pre.ram), after the original (.orig.ram) and after the C (.c.ram), and the
                           registers the call was made with (.regs). check_repro.py runs the call in the decomp's
                           simulator from these and says which of the two the reference agrees with

   A line a minute on stderr says how far the run is; the summary comes at the end (the runner's report). */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include "port.h"

extern const unsigned char port_table_kind[];   /* gen.c: 0 the game's C, 1 no C (interpreted), 2 the runtime's, 3 a stub */
extern const unsigned char port_table_ret[];    /* 0 void, 1 a word, 2 a float, 3 not known, 4 a byte, 5 two bytes; 0x80: its
                                                   arguments are more than the interpreter's host call passes */
extern unsigned long port_interrupts;           /* hw.c: interrupts delivered */
extern unsigned long port_frames;               /* platform.c: frames ended */

/* the registers a check's call is made with (sh4.c fills it before the fork) */
struct pnd_check_regs { uint32_t r[16], fr[16], xf[16], pr, fpscr, fpul, mach, macl, gbr; } pnd_check_regs;

int pnd_check_on;                               /* PORT_CHECK's N */
int pnd_check_child;                            /* this process is a check's child */
unsigned long pnd_check_touch;                  /* what reaches past RAM and the game's own code, counted: the interpreter's
                                                   accesses outside RAM (sh4.c), calls of the runtime's functions and of
                                                   functions that can reach them */

#define RAM 0x8C000000u
#define MAX_NEST 32
#define STACK_ZONE 0x80000u                     /* below the entry's stack pointer: the interpreter's frames */
#define CHILD_SECONDS 20
#define WAIT_MS 5000
#define MAGIC 0x504E4443u
#define IRQ_TRIES 20                            /* a function an interrupt always comes into is given up after these */
#define LOG_PER_FN 4

struct fn {
    int need;
    unsigned char open, dynamic, hw;            /* hw: its code names a device, or it can reach a function of the runtime's */
    unsigned seen, checked, differ, differ_hw, differ_ret, irq, lost;   /* differ: RAM or XMTRX, nothing but the game's code in
                                                   the call; differ_hw: the same with the runtime or a device in the
                                                   call; differ_ret: only the value returned */
    unsigned first, count;                      /* its callees in edges[] */
};
struct head {
    uint32_t done, r0, fr0;
    float xf[16];
};
static struct fn *F;
static unsigned *edges;
static int dirty = 1;
static struct { pid_t pid; uint8_t *buf; unsigned idx; unsigned long irqs, touch; int save; unsigned no; } slot[MAX_NEST];
static int nest;
static uint8_t *child_buf;
static FILE *logf;
static unsigned long n_checked, n_differ, n_differ_hw, n_differ_ret, n_irq, n_lost, n_forks, n_long;

static int lookup(uint32_t addr)
{
    addr = 0x8C000000u | (addr & 0x00FFFFFFu);
    unsigned lo = 0, hi = port_table_size;
    while (lo < hi) {
        unsigned mid = (lo + hi) / 2;
        if (port_table[mid].addr < addr)
            lo = mid + 1;
        else
            hi = mid;
    }
    return lo < port_table_size && port_table[lo].addr == addr ? (int)lo : -1;
}

/* the entry whose code holds addr: the nearest at or below it */
static int holder(uint32_t addr)
{
    addr = 0x8C000000u | (addr & 0x00FFFFFFu);
    unsigned lo = 0, hi = port_table_size;
    while (lo < hi) {
        unsigned mid = (lo + hi) / 2;
        if (port_table[mid].addr <= addr)
            lo = mid + 1;
        else
            hi = mid;
    }
    return (int)lo - 1;
}

static int is_ram(uint32_t v) { return v >> 24 == 0x0C || v >> 24 == 0x8C || v >> 24 == 0xAC; }

static void save_file(unsigned i, unsigned no, const char *what, const void *data, size_t size)
{
    char path[600];
    const char *dir = getenv("PORT_CHECK_SAVE_DIR");
    snprintf(path, sizeof path, "%s/%s.%u.%s", dir ? dir : ".", port_table[i].name, no, what);
    FILE *f = fopen(path, "wb");
    if (!f)
        return;
    fwrite(data, 1, size, f);
    fclose(f);
}

static int named(const char *list, const char *name)
{
    size_t n = strlen(name);
    for (const char *p = list; p && *p;) {
        const char *q = strchr(p, ',');
        size_t len = q ? (size_t)(q - p) : strlen(p);
        if (len == n && !memcmp(p, name, n))
            return 1;
        p = q ? q + 1 : 0;
    }
    return 0;
}

/* what each function's code can call, read from the original: the function addresses in its literal pool (a call
   through a register loaded from the pool) and the targets of its bsr and bra (the same source file's functions).
   Every word is read both ways, so a pool's data can give an edge that is none: a function then stays interpreted
   a little longer than needed. */
static void graph(void)
{
    unsigned cap = 1 << 16, n = 0;
    edges = malloc(cap * sizeof *edges);
    for (unsigned i = 0; i < port_table_size; i++) {
        F[i].first = n;
        if (port_table_kind[i] > 1)
            continue;
        uint32_t a = port_table[i].addr, end = i + 1 < port_table_size ? port_table[i + 1].addr : a;
        if (end - a > 0x10000u)
            end = a + 0x10000u;
        for (uint32_t p = a; p + 2 <= end; p += 2) {
            int j = -1;
            uint16_t op = *(const uint16_t *)(uintptr_t)p;
            if (op >> 12 == 0xA || op >> 12 == 0xB) {
                int d = op & 0xFFF;
                if (d & 0x800)
                    d -= 0x1000;
                j = lookup(p + 4 + (uint32_t)(d * 2));
            }
            if (j < 0 && !(p & 3) && p + 4 <= end) {
                uint32_t v = *(const uint32_t *)(uintptr_t)p;
                if (is_ram(v))
                    j = lookup(v);
                else if (v >> 24 == 0xA0 || v >> 24 == 0xA4 || v >> 24 == 0xA5 || v >> 24 == 0xFF || v >> 26 == 0xE0 >> 2 ||
                         (v >= 0x005F0000u && v < 0x00A00000u))
                    F[i].hw = 1;                /* a word that is a device's address (or looks like one) */
            }
            if (j < 0 || j == (int)i)
                continue;
            int have = 0;
            for (unsigned k = F[i].first; k < n && !have; k++)
                have = edges[k] == (unsigned)j;
            if (have)
                continue;
            if (n == cap)
                edges = realloc(edges, (cap *= 2) * sizeof *edges);
            edges[n++] = (unsigned)j;
        }
        F[i].count = n - F[i].first;
    }
    for (unsigned i = 0; i < port_table_size; i++)
        if (port_table_kind[i] >= 2)
            F[i].hw = 1;
    for (int changed = 1; changed;) {
        changed = 0;
        for (unsigned i = 0; i < port_table_size; i++) {
            if (F[i].hw)
                continue;
            for (unsigned k = 0; k < F[i].count; k++)
                if (F[edges[F[i].first + k]].hw) {
                    F[i].hw = 1;
                    changed = 1;
                    break;
                }
        }
    }
}

static void reopen(void)
{
    for (unsigned i = 0; i < port_table_size; i++)
        F[i].open = F[i].need > 0 || F[i].dynamic;
    for (int changed = 1; changed;) {
        changed = 0;
        for (unsigned i = 0; i < port_table_size; i++) {
            if (F[i].open || port_table_kind[i] != 0)
                continue;
            for (unsigned k = 0; k < F[i].count; k++)
                if (F[edges[F[i].first + k]].open) {
                    F[i].open = 1;
                    changed = 1;
                    break;
                }
        }
    }
    dirty = 0;
}

void pnd_check_init(void)
{
    const char *e = getenv("PORT_CHECK");
    pnd_check_on = e ? atoi(e) : 0;
    if (pnd_check_on <= 0) {
        pnd_check_on = 0;
        return;
    }
    const char *only = getenv("PORT_CHECK_ONLY"), *skip = getenv("PORT_CHECK_SKIP");
    F = calloc(port_table_size, sizeof *F);
    unsigned n = 0;
    for (unsigned i = 0; i < port_table_size; i++) {
        if (port_table_kind[i] != 0 || (port_table_ret[i] & 0x80) || (only && !named(only, port_table[i].name)))
            continue;
        if (skip && named(skip, port_table[i].name))
            continue;
        F[i].need = pnd_check_on;
        n++;
    }
    graph();
    const char *path = getenv("PORT_CHECK_LOG");
    logf = fopen(path ? path : "check.log", "w");
    if (logf)
        setvbuf(logf, 0, _IOLBF, 0);
    fprintf(stderr, PORT_NAME ": PORT_CHECK: %u functions to check, %d calls each; the game's main is interpreted\n", n,
            pnd_check_on);
}

/* a call the interpreter is about to make to a function with host code; from: the calling instruction's address.
   0: call the host's function; 1: interpret the original; 2: check */
int pnd_check_decide(uint32_t target, uint32_t from)
{
    if (!pnd_check_on || pnd_check_child)
        return 0;
    int i = lookup(target);
    if (i < 0)
        return 0;
    static unsigned long calls;
    static time_t told;
    if ((++calls & 0xFFFF) == 0 && time(0) - told >= 60) {      /* a line a minute: how far the run is */
        unsigned seen = 0, done = 0;
        for (unsigned k = 0; k < port_table_size; k++) {
            seen += port_table_kind[k] == 0 && F[k].seen > 0;
            done += port_table_kind[k] == 0 && F[k].checked > 0;
        }
        told = time(0);
        fprintf(stderr, PORT_NAME ": PORT_CHECK: frame %lu: %u functions called so far, %u compared (%lu calls; %lu differ in "
                "RAM or XMTRX, %lu with the runtime in the call, %lu in the value returned), %lu forks, %lu interrupts\n",
                port_frames, seen, done, n_checked, n_differ, n_differ_hw, n_differ_ret, n_forks, port_interrupts);
    }
    F[i].seen++;
    int c = holder(from);
    if (c >= 0 && port_table_kind[c] == 0 && !F[c].dynamic) {      /* a call the caller's code does not name: through a pointer */
        int have = 0;
        for (unsigned k = 0; k < F[c].count && !have; k++)
            have = edges[F[c].first + k] == (unsigned)i;
        if (!have) {
            F[c].dynamic = 1;
            dirty = 1;
        }
    }
    if (port_table_kind[i] != 0) {
        pnd_check_touch += port_table_kind[i] >= 2;
        return 0;
    }
    const char *skip = getenv("PORT_CHECK_SKIP");
    if (skip && named(skip, port_table[i].name)) {
        pnd_check_touch++;
        return 0;
    }
    if (port_table_ret[i] & 0x80)                /* the C cannot be handed its arguments from here: the original, always */
        return 1;
    if (F[i].need > 0 && nest < MAX_NEST)
        return 2;
    if (dirty)
        reopen();
    if (F[i].open)
        return 1;
    pnd_check_touch += F[i].hw || F[i].dynamic;  /* its C runs unseen: what it can reach counts as reached */
    return 0;
}

/* the check begins: 0 in the child (which goes on to call the C and then pnd_check_child_done), a handle above 0 in the
   parent (which interprets the original and then calls pnd_check_compare), below 0 when there is no check after all */
int pnd_check_fork(uint32_t target)
{
    int i = lookup(target);
    if (i < 0 || nest >= MAX_NEST)
        return -1;
    if (!slot[nest].buf) {
        void *p = mmap(0, PORT_RAM_SIZE + 4096, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
        if (p == MAP_FAILED)
            return -1;
        slot[nest].buf = p;
    }
    ((struct head *)slot[nest].buf)->done = 0;
    int pp[2];
    if (pipe(pp) < 0)
        return -1;
    fflush(stdout);
    fflush(stderr);
    pid_t pid = fork();
    if (pid < 0) {
        close(pp[0]);
        close(pp[1]);
        return -1;
    }
    const char *save = getenv("PORT_CHECK_SAVE");
    slot[nest].save = save && named(save, port_table[i].name);
    slot[nest].no = F[i].checked + F[i].irq + F[i].lost + 1;
    if (pid == 0) {
        pnd_check_child = 1;
        child_buf = slot[nest].buf;
        if (slot[nest].save) {                   /* RAM as the call finds it, and the registers */
            char text[2400];
            int n = snprintf(text, sizeof text, "entry %08x\npr %08x\nfpscr %08x\nfpul %08x\nmach %08x\nmacl %08x\ngbr %08x\n",
                             port_table[i].addr & 0x0FFFFFFFu, pnd_check_regs.pr, pnd_check_regs.fpscr, pnd_check_regs.fpul,
                             pnd_check_regs.mach, pnd_check_regs.macl, pnd_check_regs.gbr);
            for (int k = 0; k < 16; k++)
                n += snprintf(text + n, sizeof text - (size_t)n, "r%d %08x\n", k, pnd_check_regs.r[k]);
            for (int k = 0; k < 16; k++)
                n += snprintf(text + n, sizeof text - (size_t)n, "fr%d %08x\n", k, pnd_check_regs.fr[k]);
            for (int k = 0; k < 16; k++)
                n += snprintf(text + n, sizeof text - (size_t)n, "xf%d %08x\n", k, pnd_check_regs.xf[k]);
            save_file((unsigned)i, slot[nest].no, "regs", text, (size_t)n);
            save_file((unsigned)i, slot[nest].no, "pre.ram", (const void *)(uintptr_t)RAM, PORT_RAM_SIZE);
        }
        /* the console's RAM is one shared mapping seen three times: a copy of this process's own in its place */
        int fd = memfd_create("check-ram", 0);
        if (fd < 0 || ftruncate(fd, PORT_RAM_SIZE) < 0)
            _exit(90);
        for (size_t off = 0; off < PORT_RAM_SIZE;) {
            ssize_t w = pwrite(fd, (const void *)(uintptr_t)(RAM + off), PORT_RAM_SIZE - off, (off_t)off);
            if (w <= 0)
                _exit(90);
            off += (size_t)w;
        }
        static const uint32_t at[3] = {PORT_RAM, 0x8C000000u, 0xAC000000u};
        for (int k = 0; k < 3; k++)
            if (mmap((void *)(uintptr_t)at[k], PORT_RAM_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_FIXED, fd, 0) ==
                MAP_FAILED)
                _exit(91);
        if (write(pp[1], "r", 1) != 1)
            _exit(92);
        int null = open("/dev/null", O_RDWR);
        if (null >= 0) {
            dup2(null, 1);
            dup2(null, 2);
        }
        for (int k = 3; k < 1024; k++)
            close(k);
        signal(SIGALRM, SIG_DFL);
        alarm(CHILD_SECONDS);
        return 0;
    }
    close(pp[1]);
    char ch;
    ssize_t r;
    do
        r = read(pp[0], &ch, 1);
    while (r < 0 && errno == EINTR);
    close(pp[0]);
    n_forks++;
    if (r != 1) {
        waitpid(pid, 0, 0);
        F[i].lost++;
        n_lost++;
        return -1;
    }
    slot[nest].pid = pid;
    slot[nest].idx = (unsigned)i;
    slot[nest].irqs = port_interrupts;
    slot[nest].touch = pnd_check_touch;
    return ++nest;
}

void pnd_check_child_done(uint32_t r0, uint32_t fr0, const float *xf)
{
    struct head *h = (struct head *)child_buf;
    h->r0 = r0;
    h->fr0 = fr0;
    memcpy(h->xf, xf, sizeof h->xf);
    memcpy(child_buf + 4096, (const void *)(uintptr_t)RAM, PORT_RAM_SIZE);
    h->done = MAGIC;
    _exit(0);
}

/* a word the original has as a function's console address and the C as that function's own address in the port: the
   same pointer (C code stores a C function's address; a call through either arrives at the same function) */
extern char _end[];
static int same_fn(uint32_t orig, uint32_t c)
{
    if (c < 0x60000000u || c >= (uint32_t)(uintptr_t)_end || !is_ram(orig))
        return 0;
    int i = lookup(orig);
    return i >= 0 && (uint32_t)(uintptr_t)port_table[i].fn == c;
}

static void say(struct fn *f, unsigned i, const char *fmt, ...) __attribute__((format(printf, 3, 4)));
#include <stdarg.h>
static int said_hw;
static void say(struct fn *f, unsigned i, const char *fmt, ...)
{
    if (!logf || f->differ + f->differ_hw + f->differ_ret > LOG_PER_FN)
        return;
    va_list ap;
    va_start(ap, fmt);
    fprintf(logf, "%08X %s call %u%s: ", port_table[i].addr, port_table[i].name, f->checked, said_hw ? " [hw]" : "");
    vfprintf(logf, fmt, ap);
    fputc('\n', logf);
    va_end(ap);
}

/* the parent, after the original has run: r0, fr0 and XMTRX as the interpreter has them, sp the stack pointer the
   function was entered with */
void pnd_check_compare(int handle, uint32_t r0, uint32_t fr0, const float *xf, uint32_t sp)
{
    nest = handle - 1;
    unsigned i = slot[nest].idx;
    struct fn *f = &F[i];
    const struct head *h = (const struct head *)slot[nest].buf;
    int interrupted = port_interrupts != slot[nest].irqs, status = 0, gone = 0;
    if (interrupted)
        kill(slot[nest].pid, SIGKILL);
    for (int ms = 0; !gone; ms++) {
        pid_t w = waitpid(slot[nest].pid, &status, interrupted ? 0 : WNOHANG);
        if (w == slot[nest].pid || (w < 0 && errno != EINTR))
            gone = 1;
        else if (ms >= WAIT_MS) {
            kill(slot[nest].pid, SIGKILL);
            waitpid(slot[nest].pid, &status, 0);
            gone = 1;
        } else if (w == 0) {
            struct timespec t = {0, 1000000};
            nanosleep(&t, 0);
        }
    }
    if (interrupted) {
        n_irq++;
        if (++f->irq >= IRQ_TRIES && f->need > 0) {
            f->need = 0;
            dirty = 1;
        }
        return;
    }
    if (h->done != MAGIC) {
        n_lost++;
        if (++f->lost >= IRQ_TRIES && f->need > 0) {
            f->need = 0;
            dirty = 1;
        }
        return;
    }
    if (slot[nest].save) {
        struct { uint32_t r0, fr0; float xf[16]; } out;
        out.r0 = r0;
        out.fr0 = fr0;
        memcpy(out.xf, xf, sizeof out.xf);
        save_file(i, slot[nest].no, "orig.ram", (const void *)(uintptr_t)RAM, PORT_RAM_SIZE);
        save_file(i, slot[nest].no, "orig.out", &out, sizeof out);
        save_file(i, slot[nest].no, "c.ram", slot[nest].buf + 4096, PORT_RAM_SIZE);
        out.r0 = h->r0;
        out.fr0 = h->fr0;
        memcpy(out.xf, h->xf, sizeof out.xf);
        save_file(i, slot[nest].no, "c.out", &out, sizeof out);
    }
    f->checked++;
    n_checked++;
    if (--f->need == 0)
        dirty = 1;
    int bad = 0, ret = 0;
    said_hw = pnd_check_touch != slot[nest].touch;       /* the runtime or a device had a part in this call */
    switch (port_table_ret[i] & 0x7F) {
    case 1:
        if (r0 != h->r0 && !same_fn(r0, h->r0)) {
            ret = 1;
            say(f, i, "returns %08X, the C %08X", r0, h->r0);
        }
        break;
    case 2:
        if (fr0 != h->fr0) {
            ret = 1;
            say(f, i, "returns the float %08X, the C %08X", fr0, h->fr0);
        }
        break;
    case 4:
        if ((r0 ^ h->r0) & 0xFF) {
            ret = 1;
            say(f, i, "returns the byte %02X, the C %02X", r0 & 0xFF, h->r0 & 0xFF);
        }
        break;
    case 5:
        if ((r0 ^ h->r0) & 0xFFFF) {
            ret = 1;
            say(f, i, "returns %04X, the C %04X", r0 & 0xFFFF, h->r0 & 0xFFFF);
        }
        break;
    }
    if (memcmp(xf, h->xf, sizeof h->xf)) {
        bad = 1;
        for (int k = 0; k < 16; k++)
            if (memcmp(&xf[k], &h->xf[k], 4)) {
                say(f, i, "XMTRX[%d] %08X (%g), the C %08X (%g) (and maybe more)", k, *(const uint32_t *)&xf[k], (double)xf[k],
                    *(const uint32_t *)&h->xf[k], (double)h->xf[k]);
                break;
            }
    }
    const uint8_t *mine = (const uint8_t *)(uintptr_t)RAM, *its = slot[nest].buf + 4096;
    uint32_t spo = sp & 0x00FFFFFFu, lo = spo > STACK_ZONE ? spo - STACK_ZONE : 0;
    if (!is_ram(sp))
        spo = lo = 0;
    unsigned words = 0;
    uint32_t first = 0, last = 0;
    for (uint32_t o = 0; o < PORT_RAM_SIZE; o += 8) {
        if (*(const uint64_t *)(mine + o) == *(const uint64_t *)(its + o))
            continue;
        for (uint32_t q = o; q < o + 8; q += 4) {
            if (*(const uint32_t *)(mine + q) == *(const uint32_t *)(its + q) || (q >= lo && q < spo) ||
                same_fn(*(const uint32_t *)(mine + q), *(const uint32_t *)(its + q)))
                continue;
            if (!words)
                first = q;
            last = q;
            if (words < 6)
                say(f, i, "RAM %08X is %08X, with the C %08X", 0x0C000000u + q, *(const uint32_t *)(mine + q),
                    *(const uint32_t *)(its + q));
            words++;
        }
    }
    if (words) {
        bad = 1;
        say(f, i, "%u words of RAM differ, %08X to %08X", words, 0x0C000000u + first, 0x0C000000u + last);
    }
    if (bad) {
        if (said_hw) {
            f->differ_hw++;
            n_differ_hw++;
        } else {
            f->differ++;
            n_differ++;
        }
    } else if (ret) {
        f->differ_ret++;
        n_differ_ret++;
    }
}

/* the parent gives a check up: the function runs on and on (the main loop). It stays interpreted, unchecked */
void pnd_check_abandon(int handle)
{
    nest = handle - 1;
    kill(slot[nest].pid, SIGKILL);
    waitpid(slot[nest].pid, 0, 0);
    struct fn *f = &F[slot[nest].idx];
    f->need = 0;
    f->dynamic = 1;
    f->lost++;
    n_long++;
    dirty = 1;
    if (logf)
        fprintf(logf, "%08X %s: does not return within 20 million instructions: not checked, interpreted from now on\n",
                port_table[slot[nest].idx].addr, port_table[slot[nest].idx].name);
}

void interp_hist_dump(void);                    /* sh4.c: the interpreter's last program counters and its registers */

void pnd_check_report(void)
{
    if (!pnd_check_on || pnd_check_child)
        return;
    fflush(stderr);
    printf(PORT_NAME ": PORT_CHECK: where the interpreter was when the run ended:\n");
    interp_hist_dump();
    fflush(stdout);
    unsigned fns = 0, checked = 0, differ = 0, differ_hw = 0, differ_ret = 0, never = 0, part = 0;
    for (unsigned i = 0; i < port_table_size; i++) {
        if (port_table_kind[i] != 0)
            continue;
        fns++;
        checked += F[i].checked > 0;
        differ += F[i].differ > 0;
        differ_hw += F[i].differ == 0 && F[i].differ_hw > 0;
        differ_ret += F[i].differ == 0 && F[i].differ_hw == 0 && F[i].differ_ret > 0;
        never += F[i].seen == 0;
        part += F[i].seen > 0 && F[i].checked == 0;
    }
    fprintf(stderr, PORT_NAME ": PORT_CHECK: %lu calls compared: in %lu RAM or XMTRX differs, in %lu more with the runtime "
            "or a device in the call, in %lu only the value returned (%lu forks; not compared: %lu for an interrupt, %lu for "
            "a child that did not come back, %lu given up as too long)\n", n_checked, n_differ, n_differ_hw, n_differ_ret,
            n_forks, n_irq, n_lost, n_long);
    fprintf(stderr, PORT_NAME ": PORT_CHECK: of %u functions with C, %u checked: %u differ in RAM or XMTRX, %u more only "
            "with the runtime or a device in the call, %u more only in the value returned; %u were called and never "
            "compared, %u never called\n", fns, checked, differ, differ_hw, differ_ret, part, never);
    for (unsigned i = 0; i < port_table_size; i++)
        if (F[i].differ)
            fprintf(stderr, "  differs: %08X %-36s %u of %u calls\n", port_table[i].addr, port_table[i].name, F[i].differ,
                    F[i].checked);
    const char *path = getenv("PORT_CHECK_TSV");
    FILE *t = fopen(path ? path : "check.tsv", "w");
    if (!t)
        return;
    fprintf(t, "address\tname\tkind\tseen\tchecked\tdiffer\tdiffer_hw\tdiffer_ret\tinterrupted\tlost\tdynamic\thw\n");
    for (unsigned i = 0; i < port_table_size; i++)
        fprintf(t, "%08X\t%s\t%d\t%u\t%u\t%u\t%u\t%u\t%u\t%u\t%d\t%d\n", port_table[i].addr, port_table[i].name,
                port_table_kind[i], F[i].seen, F[i].checked, F[i].differ, F[i].differ_hw, F[i].differ_ret, F[i].irq,
                F[i].lost, F[i].dynamic, F[i].hw);
    fclose(t);
}
