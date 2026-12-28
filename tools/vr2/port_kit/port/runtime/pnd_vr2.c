/* pnd_vr2.c - Pinedra: a Pinedra GPU SPEC VR2 core on the MiSTer's FPGA as the console's PowerVR,
   in place of the port's software TA and renderer. PND_VR2=1 turns it on (the ARM build, run with --headless).

   The core is given what the chip has (the Pinedra repository's doc/SPEC_VR2.md §2):
   - texture memory: the console's 64-bit window (0xA4000000, where the game's code, DMA and store queues write) is the
     core's own memory, its part of the driver's write-combined mapping moved there at the start (mremap). The 32-bit
     path's structures the core reads, the background polygon and the region array's first tile, which Kamui writes
     into the port's separate 32-bit window, are put at their places in it (the chip's two paths share one memory: a
     32-bit offset a is 64-bit (a & 3) | ((a & 0x3FFFFC) << 1) | 4 in the upper bank);
   - the TA's input streamed (SPEC_VR2 §2, PV18): at the list init the register block as it is then (the front end's
     registers: fog, culling, TEXT_CONTROL, the alpha reference) and a descriptor with a fill word, and VR2_TA_FRAME on
     the ring at once, so the core's front end takes the parameters while the game sends them, as the chip's TA does;
     the bytes go into an area per TA buffer of pvr.c's, write-combined, and every 16 KB the stores are drained and
     the fill word set; at STARTRENDER the render's register block (the background plane, the region array, the
     palette, the shadow scale), the fill word final, then SET_FB, FRAME_END and FENCE, through the Pinedra driver's
     device layer (dev.c, its copy here). PND_VR2_STREAM=0: the whole frame at STARTRENDER instead;
   - the render's end interrupts (ISP, TSP, video: SB_ISTNRM bits 2, 1, 0) when the core has drawn the frame (its
     fence, asked on hw.c's 4 kHz tick), not at a fixed time after STARTRENDER.
   The core shows each frame when it is drawn. A render into a texture is not drawn by the core (counted; its end raised
   as before).

   Frames are drawn as fields (SPEC_VR2 §6.13, the Pinedra repository's doc/VR2_RTL.md §7; a core with the field word
   and the scanout's word at +0x2038) unless PND_VR2_FIELD=0 (whole frames; the default until the Dreamcast port's build 24,
   when fields needed PND_VR2_FIELD=1): a streamed frame's descriptor says which field, its framebuffer is 640 x 240. The port's
   vertical blank is the scanout's take instead of the port's timer (hw.c asks pnd_vr2_vblank_due and
   pnd_vr2_vblank_take, ct_field.py). PND_VR2_FIELD=1 also holds the analog output interlaced (the control block's
   +0x68, bits 4:3 of the option word), =2 at 15 kHz too, =3 at 31 kHz; without it the analog output is the OSD's.

   How the fields are shown, PND_VR2_SHOW at the start and, while the program runs, the word in the file
   /tmp/pnd_vr2_show (PND_VR2_SHOW_FILE; looked at every 30th frame):
     auto    the default: while the analog output is interlaced (480i, the OSD's choice), fields: "field" while the
             vertical sync follows that output (the display word's bit 16), else "bob" (2026-12-08: bob
             is the default there); otherwise "whole" (2026-12-16: whole frames unless the analog output is
             interlaced; on the MiSTer at 1000 MHz the attract mode's core time a frame was 7.9 ms whole, 5.3 ms as
             fields, the tram street 57.7 fps whole, 59.7 as fields). Looked at for every frame;
     field   as above: the field that begins on the screen (for an interlaced screen);
     even    every frame its even lines' field;
             both into their own lines of a framebuffer of 480 rows, one of three by turns, which the screens read
             as "bob" below (runtime 0.1.6). Until then a field had a framebuffer of 240 lines, and with the OSD's
             "15 kHz lines" on Auto the scanout interlaces only for a framebuffer of more than 240: "auto" then drew a
             whole frame, saw 480i, drew a field, saw 240p, and so on, a change of mode every field (a player's CRT,
             2026-12-21). With 480 rows the screens stay as they are whatever is drawn;
     weave   for a progressive screen (31 kHz, HDMI): the fields by turns, each into its own lines of one framebuffer
             of 480 lines (rows of 4096 bytes, the odd field a row above the even one, SET_FB's address bit 0: the
             core then hands the screens the whole framebuffer), so the two newest fields are woven;
     bob     the same framebuffer with SET_FB's address bit 1: the screens read every line from the newest field's
             nearest line, each of its lines twice, the odd field a line lower;
     whole   whole frames.

   PND_VR2_SHOT=n,m,...: those frames (port_frames, as PND_TADUMP numbers them) waited for and their framebuffer saved
   whole into PND_TADUMP_DIR (or .) as vr2shot_N.raw (640 x 480 words): with PND_TADUMP the same frames' parameters,
   registers and texture memory for the model to draw. A frame the core has not finished after 3 s: the core's state
   words printed and the program ended with status 6, its last line one for the player (the core is loaded and does not
   answer). With PND_TADUMP_DIR set the frame's parameters, register block and texture memory are read back from the
   core's memory into it first, as vr2hang_K.bin (a tadump, version 1): 9 or 17 MB with the game's textures, which is
   why it is written on request alone. Unless MiSTer's main program runs another core by then than at the start
   (someone loaded one under the game): that is said instead, nothing saved, status 3, which a start script hands on
   as "my core is gone". PND_VR2_STOP_TEST=N: from the Nth frame sent on the watch takes the core as stopped, for a
   test of that end. A core that is not there at the start, or does not take the session's first word (a load that
   did not come up): status 7 and a line for the player, from the device layer's dev_open (runtime 0.1.6). PND_STATS=N: every N frames the core's side (pnd_vr2_stats). */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <dirent.h>
#include <fcntl.h>
#include <time.h>
#include <unistd.h>

#include "dev.h"

#define PVR 0xA05F8000u
#define VRAM64 ((uint8_t *)(uintptr_t)0xA4000000u)
#define VRAM32 ((uint8_t *)(uintptr_t)0xA5000000u)
#include "machine.h"
#define VRAM_MASK PORT_VRAM_MASK        /* machine.h */
#define FIELD_VRAM16 (PORT_VRAM_SIZE == 0x01000000u ? 8u : 0u)  /* the descriptor field word, bit 3: 16 MB (SPEC_VR2 PV22) */

/* the core's memory: Pinedra's texture heap (doc/CORE.md §5) */
#if PORT_VRAM_SIZE == 0x01000000u
#define V_VRAM    0x39000000u           /* the texture memory, 16 MB (behind the frames' register blocks) */
#else
#define V_VRAM    0x35800000u           /* the texture memory, 8 MB: the game's 64-bit window */
#endif
#define V_TA      0x36000000u           /* the TA's parameters, an area a TA buffer of pvr.c's */
#define V_TA_SIZE 0x00400000u
#define V_TA_N    8
#define V_REGS    0x38000000u           /* a frame in flight's: the register block (0x2000), the descriptor (+0x2000), the
                                           fill word (+0x2040), the render's register block (+0x4000) */
#define V_REGS_SIZE 0x8000u
#define V_REGS_N  3
#define OP_VR2_TA_FRAME 0x09u

void hw_raise(int bit);

static pnd_dev *dv;
static int on = -1;
static volatile int ready;              /* the core is there and set up (what the tick and the ticker thread ask first) */
static uint32_t ta_off[V_TA_N], ta_fence[V_TA_N];
static int ta_slot = -1;
/* the TA's bytes straight into the slot's area through the write-combined mapping (dev_direct: no call into dev.c a
   parameter, whose dev_write checks the core's owner word with an uncached load each time); where the stores are
   strongly ordered, into a buffer here and to the core at STARTRENDER */
static uint8_t *ta_direct;
static uint8_t *ta_host[V_TA_N];
static volatile uint32_t frames;        /* frames sent: each one's fence value */
static int stream = 1;                  /* PND_VR2_STREAM */
static uint32_t open_k;                 /* the streamed frame open since its list init (0: none) */
static int open_slot;
static uint32_t fill_last;              /* its parameters' bytes at the fill word's last write */
#define FILL_STEP 16384u
static volatile uint32_t raised;        /* frames whose render end has been raised */
static uint32_t fr_slot[8], fr_len[8];  /* the last frames' TA slot and length (frame & 7) */
static uint32_t fr_field[8];            /* and field word */
static uint32_t fr_fb[8], fr_h[8], fr_stride[8];    /* and SET_FB (streamed frames) */
static uint8_t fr_turns[8];             /* its fields go by turns into one framebuffer (weave, bob) */
/* PND_STATS's timeline: each frame's STARTRENDER and the core's end (us), summed over the stats' window */
static double fr_start[8], last_done, sum_gpu, sum_gap, sum_period, last_start;
static unsigned long n_gpu, n_gap, n_period;
static double max_gpu;                  /* the window's longest time from a STARTRENDER to the core's end */
static unsigned long n_gpu_over;        /* and its frames over 14 ms */
static unsigned long rtt_skipped, ta_dropped;
static uint64_t ta_bytes;
static double busy_us;                  /* the game thread's time in here at list inits and STARTRENDER (the TA's bytes
                                           not timed: a clock read is a system call on the A9) */
/* PND_VR2_SKIP=1: a frame whose list init finds the core still at work on what the frame needs (the TA buffer's last
   frame, the register block's) is not sent: its parameters go into memory here, and its STARTRENDER raises the
   render's end at once; the picture stays the last frame the core drew. Without it the list init waits for the core
   (wait_fence, asleep), which is what held the "CPU only" drives of 2026-12-07 at the core's 45 frames a second in
   the busy scenes: PND_VR2_EARLY raises the render's end early but the buffers were still the core's to free */
/* PND_VR2_FIELD (the head's): the scanout's take count last made a vertical blank of; the open frame's field word */
static int field_mode = -1;
static uint32_t field_seen = ~0u, open_field;
static uint32_t open_fb, open_fb_h = 480, open_stride = 640 * 4;   /* the open frame's SET_FB */
static uint8_t open_turns;
enum { SHOW_FIELD, SHOW_EVEN, SHOW_WEAVE, SHOW_BOB, SHOW_WHOLE, SHOW_AUTO, SHOW_N };
static const char *const show_name[SHOW_N] = { "field", "even", "weave", "bob", "whole", "auto" };
static int show = -1;
static unsigned long n_show[SHOW_N];

static int show_of(const char *w)
{
    for (int i = 0; i < SHOW_N; i++)
        if (w && strncmp(w, show_name[i], strlen(show_name[i])) == 0)
            return i;
    return -1;
}

/* how this frame is to be shown: PND_VR2_SHOW, then the file's word whenever the file changes */
static int show_now(void)
{
    static unsigned calls;
    static time_t seen_s;
    static long seen_ns;
    if (show < 0) {
        show = show_of(getenv("PND_VR2_SHOW"));
        if (show < 0)
            show = SHOW_AUTO;
    }
    if (calls++ % 30 == 0) {
        const char *name = getenv("PND_VR2_SHOW_FILE") ? getenv("PND_VR2_SHOW_FILE") : "/tmp/pnd_vr2_show";
        struct stat st;
        if (stat(name, &st) == 0 && (st.st_mtim.tv_sec != seen_s || st.st_mtim.tv_nsec != seen_ns)) {
            seen_s = st.st_mtim.tv_sec, seen_ns = st.st_mtim.tv_nsec;
            char w[16] = "";
            FILE *f = fopen(name, "r");
            if (f) {
                if (fgets(w, sizeof w, f) && show_of(w) >= 0 && show_of(w) != show) {
                    show = show_of(w);
                    fprintf(stderr, "pnd_vr2: frames shown as: %s\n", show_name[show]);
                }
                fclose(f);
            }
        }
    }
    return show;
}
static unsigned long n_fields[2], n_whole;
/* what the scanout took at its fields: a frame new to the screen on its own field's lines or on the other's, a frame
   staying (a field the same picture again, which is then on the other field's lines), a whole frame */
static unsigned long shown_right, shown_wrong, shown_again, shown_whole, shown_woven;
static uint32_t shown_base;

static uint64_t scan_word(void)             /* +0x2038: [7:0] takes, [16] interlaced, [17] the lower lines' field begins */
{
    volatile uint32_t *c = dev_ptr(dv, PND_CTRL);
    return c[0x2038 / 4] | (uint64_t)c[0x203C / 4] << 32;
}

int pnd_vr2_on(void);

static int field_on(void)
{
    if (field_mode < 0) {
        /* fields unless PND_VR2_FIELD=0 (whole frames, which the core draws at about 46 a second in the drive's
           busy scenes). Until the Dreamcast port's build 24 fields needed PND_VR2_FIELD set, so PND_VR2_SHOW's default (bob on a
           progressive screen) showed only with it */
        const char *e = getenv("PND_VR2_FIELD");
        field_mode = !e || atoi(e) != 0;
        if (field_mode && pnd_vr2_on()) {
            /* PND_VR2_FIELD=1: the analog output interlaced whatever the OSD says: option bits 4:3 held at 1;
               PND_VR2_FIELD=2 (a test with nobody at the OSD): at 15 kHz too, bits 2:1 at 2; PND_VR2_FIELD=3: at
               31 kHz, bits 2:1 at 1 (no interlace there). Not set: the analog output as the OSD has it */
            volatile uint32_t *c = dev_ptr(dv, PND_CTRL);
            int how = e ? atoi(e) : 0;
            if (how) {
                c[0x68 / 4] = how == 2 ? (0x1Eu << 16) | (1u << 3) | (2u << 1) : how == 3 ? (0x1Eu << 16) | (1u << 3) | (1u << 1) :
                              (0x18u << 16) | (1u << 3);
                c[0x6C / 4] = 0x444C4F48u;
            }
            fprintf(stderr, "pnd_vr2: fields as PND_VR2_SHOW says (auto: while the analog output is interlaced), the vertical blank the scanout's\n");
        }
    }
    return field_mode > 0 && on == 1;
}

/* hw.c: -1 when the port's own timer makes the vertical blanks; else whether the scanout has taken a field since the
   last blank made (the ticker thread's question), and the same with that take counted as made (the tick's) */
int pnd_vr2_vblank_due(void)
{
    if (!ready || !field_on())              /* (not before the core is there: these are asked from the tick) */
        return -1;
    return (uint32_t)(scan_word() & 0xFF) != field_seen;
}
int pnd_vr2_vblank_take(void)
{
    if (!ready || !field_on())
        return -1;
    uint64_t w = scan_word();
    uint32_t n = (uint32_t)(w & 0xFF);
    if (n == field_seen)
        return 0;
    field_seen = n;
    /* the framebuffer taken is frame k's, the newest finished one of its three (pnd_fb(k % 3)) */
    uint32_t base = (uint32_t)(w >> 32) & ~3u, done = dev_fence_read(dv);
    for (uint32_t back = 0; back < 3 && back < done; back++) {
        uint32_t k = done - back;
        if ((fr_fb[k & 7] & ~0x1003u) != base)
            continue;
        if (fr_turns[k & 7])
            shown_woven++;
        else if (!fr_field[k & 7])
            shown_whole++;
        else if (base == shown_base)
            shown_again++;
        else if (!((w >> 16) & 1) || ((fr_field[k & 7] >> 1) & 1) == (uint32_t)((w >> 17) & 1))
            shown_right++;
        else
            shown_wrong++;
        break;
    }
    shown_base = base;
    return 1;
}

static int skip_mode = -1, skipping;
static uint8_t *skip_buf;
static volatile uint32_t skip_raise;    /* skipped frames whose render end is to be raised */
static unsigned long n_skipped;

static double now_us(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e6 + t.tv_nsec / 1e3;
}

/* the core MiSTer's main program runs: its argument (the core's file after a load_core, empty for the one it started
   with), "" without such a program (not on a MiSTer). Read at the start and when a frame does not end */
static char main_core[256];
static void main_core_now(char *out, size_t n)
{
    out[0] = 0;
    DIR *d = opendir("/proc");
    struct dirent *e;
    while (d && (e = readdir(d))) {
        if (e->d_name[0] < '1' || e->d_name[0] > '9')
            continue;
        char path[64], buf[512];
        snprintf(path, sizeof path, "/proc/%s/cmdline", e->d_name);
        int fd = open(path, O_RDONLY);
        if (fd < 0)
            continue;
        ssize_t k = read(fd, buf, sizeof buf - 1);
        close(fd);
        if (k <= 0)
            continue;
        buf[k] = 0;
        size_t l0 = strlen(buf);
        if (l0 < 7 || strcmp(buf + l0 - 7, "/MiSTer"))
            continue;
        snprintf(out, n, "%s", (ssize_t)l0 + 1 < k ? buf + l0 + 1 : "(its first core)");
        break;
    }
    if (d)
        closedir(d);
}

/* The analog picture as the OSD's Video page has it (2026-12-19). A core of level 1 takes the picture's width from the
   control block's 0x48 alone (the Pinedra repository's doc/VR2_RTL.md R8: bits 24:20 of that word under its tag,
   100 - w percent, the 640 pixels kept), not from the OSD's "CRT visible area" line, whose bits a program reads at
   0x2010; and once the word has its tag, the position and the flicker filter are the word's as well, no longer the
   OSD's. So the word is kept as the OSD has all four: looked at when the core is turned on and at every 32nd list
   init, written when they change. Bit 31 marks a word written this way. A word that has the tag without the mark is
   someone else's (Pinedra Collection's daemon writes the position for its titles, whose OSD hides these lines): it is
   left alone. PND_VR2_OSD=0: the word is not touched (the width then stays whatever a program gave it).
   A core of level 2 on (core 0.2.0) takes the width from the OSD itself while the word has no tag: there the word is
   left as it is. */
static void osd_follow(void)
{
    static int mine = -1;
    static uint32_t last = ~0u;
    volatile uint32_t *c = dev_ptr(dv, PND_CTRL);
    if (mine < 0) {
        const char *e = getenv("PND_VR2_OSD");
        mine = !(e && e[0] == '0') && dev_vr2_level(dv) < 2 && !(c[0x4C / 4] == 0x534F5041u && !(c[0x48 / 4] >> 31));
    }
    if (!mine)
        return;
    const uint32_t o = c[0x2010 / 4];
    uint32_t w = o >> 20 & 31, mix = o >> 18 & 3;
    if (w > 20)
        w = 0;
    if (mix == 3)
        mix = 0;
    const uint32_t word = 0x80000000u | w << 20 | mix << 16 | (o >> 13 & 31) << 8 | (o >> 8 & 31);
    if (word == last)
        return;
    /* the low word first: the core takes the word while its tag is there */
    c[0x48 / 4] = word;
    __sync_synchronize();
    c[0x4C / 4] = 0x534F5041u;                  /* "APOS" */
    __sync_synchronize();
    if (last == ~0u ? (word & 0x7FFFFFFFu) != 0 : 1)
        fprintf(stderr, "pnd_vr2: the analog picture as the OSD has it: %u %% wide, %+d pixels right, %+d lines down, "
                "flicker filter %u\n", 100 - w, 2 * (((int)(o >> 8 & 31) ^ 16) - 16), ((int)(o >> 13 & 31) ^ 16) - 16, mix);
    last = word;
}

int pnd_vr2_on(void)
{
    if (on < 0) {
        const char *e = getenv("PND_VR2");
        on = e && atoi(e) != 0;
        if (on) {
            dv = dev_open(0, 0);
            main_core_now(main_core, sizeof main_core);
            /* the 64-bit window becomes the core's texture memory: what the game has written so far copied in, then
               the core's 8 MB of the write-combined mapping moved onto the window (the port's own pages there go) */
            uint8_t *wc = dev_direct(dv, V_VRAM);
            if (!wc) {
                fprintf(stderr, "pnd_vr2: no write-combined mapping of the core's memory (PND_WC?)\n");
                exit(1);
            }
            memcpy(wc, VRAM64, VRAM_MASK + 1);
            dev_direct_done(dv);
            void *m = mremap(wc, VRAM_MASK + 1, VRAM_MASK + 1, MREMAP_MAYMOVE | MREMAP_FIXED, VRAM64);
            if (m != (void *)VRAM64) {
                perror("pnd_vr2: mremap of the texture memory");
                exit(1);
            }
            if (getenv("PND_VR2_STREAM"))
                stream = atoi(getenv("PND_VR2_STREAM")) != 0;
            fprintf(stderr, "pnd_vr2: frames drawn by the core, texture memory the core's%s\n",
                    stream ? ", the parameters streamed" : "");
            osd_follow();
            ready = 1;
        }
    }
    return on;
}

/* hw.c's tick (a signal on the game thread, 4 kHz): the render end of every frame the core has finished */
/* PND_VR2_EARLY=1, a measurement only: the render's end raised at STARTRENDER, as if the core drew in no time (the core
   still draws each frame, in order; a texture the game changes while a frame draws may show in it). Crazy Taxi's drive
   (2026-12-03): about 38 fps against 34, the game's own work the larger part of its frames */
static int early = -1;
static uint32_t started(void) { return open_k ? frames - 1 : frames; }
static volatile int held;               /* the start animation draws (pnd_vr2_hold): no render end is raised */

/* the statistics overlay's (pnd_hud.c): the key events in the core's input ring since *pos, read with that position of
   its own (the game's reader gets them too); their number, 0 without the core */
int pnd_vr2_keys(uint32_t *pos, uint32_t *keys, int max)
{
    return on == 1 && dv ? dev_input_keys(dv, pos, keys, max) : 0;
}

static double core_us_last = -1;        /* the core's time for the last frame it finished, us */
/* the statistics overlay's (pnd_hud.c): the core's time for the last frame it finished, ms; < 0 none */
double pnd_vr2_core_ms(void)
{
    return on == 1 && core_us_last >= 0 ? core_us_last / 1000.0 : -1;
}

void pnd_vr2_tick(void)
{
    if (early < 0)
        early = getenv("PND_VR2_EARLY") != 0;
    if (on != 1 || held)
        return;
    while (__atomic_load_n(&skip_raise, __ATOMIC_SEQ_CST)) {    /* frames not sent (PND_VR2_SKIP): their end at once */
        __atomic_fetch_sub(&skip_raise, 1, __ATOMIC_SEQ_CST);
        { extern void pnd_ev(int what, int arg); pnd_ev(15, 1); }
        hw_raise(2);
        hw_raise(1);
        hw_raise(0);
    }
    if (raised == frames)
        return;
    uint32_t f = early ? started() : dev_fence_read(dv);
    while ((int32_t)(f - raised) > 0 && raised != frames) {
        raised++;
        last_done = now_us();
        {
            double g = last_done - fr_start[raised & 7];
            core_us_last = g;           /* Pinedra (2026-12-15): for the statistics overlay (pnd_hud.c) */
            sum_gpu += g, n_gpu++;
            if (g > max_gpu)
                max_gpu = g;
            if (g > 14000)
                n_gpu_over++;
        }
        { extern void pnd_ev(int what, int arg); pnd_ev(15, 0); }
        hw_raise(2);                    /* TSP, ISP, video: the render's end */
        hw_raise(1);
        hw_raise(0);
    }
}

/* whether the core still draws a frame whose STARTRENDER it has (pnd_speed.c's account of the V-blanks lost) */
int pnd_vr2_busy(void)
{
    return on == 1 && !held && raised != started();
}

/* hw.c's ticker thread: whether a frame has finished whose render end is not raised yet (it then signals the tick) */
int pnd_vr2_due(void)
{
    return on == 1 && !held && (skip_raise || (raised != frames && (early == 1 ? started() : dev_fence_read(dv)) != raised));
}
/* Pinedra (local, 2026-12-12): a frame started on the core (STARTRENDER) whose render end is not raised yet: the ticker
   polls for it meanwhile. Not the frame the game is still filling (open_k: counted in frames from its first bytes) */
int pnd_vr2_in_flight(void)
{
    return on == 1 && !held && (skip_raise || raised != started());
}

/* The core is loaded and does not answer: status 6, and the player's line as the program's last, after whatever its
   exit handlers print (a destructor runs after them). Status 3 stays "my core is gone". */
#define EXIT_CORE_STOPPED 6
static int core_stopped;
static uint32_t stop_test;              /* PND_VR2_STOP_TEST=N */

__attribute__((destructor)) static void say_stopped(void)
{
    if (!core_stopped)
        return;
    fflush(NULL);
    fputs("The graphics core stopped answering. A lower GPU clock (SPEC VR2) in Settings, General may help.\n", stderr);
}

/* a frame that does not end; with PND_TADUMP_DIR set, what the core read is saved for the bench
   (tools/vr2/tadump.py's version 1) */
static void hang_dump(uint32_t want)
{
    uint32_t k = dev_fence_read(dv) + 1;
    char now[256];
    main_core_now(now, sizeof now);
    if (main_core[0] && strcmp(now, main_core)) {
        fprintf(stderr, "pnd_vr2: frame %u not done after 3 s, but MiSTer's main program now runs %s (at the start %s): "
                "a core loaded under the game, not a hang; nothing saved\n", k, now[0] ? now : "nothing", main_core);
        exit(3);
    }
    volatile uint32_t *c = dev_ptr(dv, PND_CTRL);
    fprintf(stderr, "pnd_vr2: frame %u not done after 3 s%s (waiting for %u, %u sent); +0x2020 %08x%08x +0x2028 %08x%08x "
            "+0x2030 %08x%08x\n", k, stop_test ? " (not so: PND_VR2_STOP_TEST)" : "", want, frames, c[0x2024 / 4],
            c[0x2020 / 4], c[0x202C / 4], c[0x2028 / 4], c[0x2034 / 4], c[0x2030 / 4]);
    core_stopped = 1;
    if (k > frames || !getenv("PND_TADUMP_DIR"))
        exit(EXIT_CORE_STOPPED);
    uint32_t slot = fr_slot[k & 7], n = fr_len[k & 7];
    static uint8_t regs[0x2000];
    uint8_t *ta = malloc(n + 8), *vram = malloc(VRAM_MASK + 1);
    dev_read(dv, V_TA + slot * V_TA_SIZE, ta, n);
    dev_read(dv, V_REGS + (k % V_REGS_N) * V_REGS_SIZE, regs, sizeof regs);
    memcpy(vram, VRAM64, VRAM_MASK + 1);    /* the core's texture memory is the window (dev.c's mapping of it moved) */
    char name[512];
    snprintf(name, sizeof name, "%s/vr2hang_%u.bin", getenv("PND_TADUMP_DIR"), k);
    FILE *f = fopen(name, "wb");
    if (f) {
        uint32_t hdr[8] = { 0x44525650, 1, k, n, sizeof regs, VRAM_MASK + 1, 0, 0 };
        fwrite(hdr, 4, 8, f);
        fwrite(ta, 1, n, f);
        fwrite(regs, 1, sizeof regs, f);
        fwrite(vram, 1, VRAM_MASK + 1, f);
        fclose(f);
        fprintf(stderr, "pnd_vr2: frame %u's parameters (%u bytes), registers and texture memory -> %s\n", k, n, name);
    }
    exit(EXIT_CORE_STOPPED);
}

static void wait_fence(uint32_t v)       /* the core is done with frame v */
{
    double t0 = now_us();
    while ((int32_t)(dev_fence_read(dv) - v) < 0) {
        if (now_us() - t0 > 3e6)
            hang_dump(v);
        usleep(50);
    }
}

static void close_frame(int to_texture);

/* a TA buffer of pvr.c's taken for a new frame's lists */
void pnd_vr2_list_init(int slot)
{
    if (!pnd_vr2_on())
        return;
    double t0 = now_us();
    {
        static unsigned n;
        if ((n++ & 31) == 0)
            osd_follow();                   /* the OSD's Video page, twice a second */
    }
    if (stream && open_k)
        close_frame(1);                     /* a list init with no STARTRENDER since: that frame drawn, not shown */
    ta_slot = slot % V_TA_N;
    ta_off[ta_slot] = 0;
    if (skip_mode < 0)
        skip_mode = getenv("PND_VR2_SKIP") && atoi(getenv("PND_VR2_SKIP")) != 0;
    skipping = 0;
    if (skip_mode && stream) {
        uint32_t done = dev_fence_read(dv), k = frames + 1;
        if ((int32_t)(done - ta_fence[ta_slot]) < 0 || (k > V_REGS_N && (int32_t)(done - (k - V_REGS_N)) < 0)) {
            if (!skip_buf)
                skip_buf = malloc(V_TA_SIZE);
            if (skip_buf) {
                skipping = 1;
                n_skipped++;
                ta_direct = skip_buf;
                busy_us += now_us() - t0;
                return;
            }
        }
    }
    wait_fence(ta_fence[ta_slot]);          /* the core is done with the frame that last read it */
    ta_direct = dev_direct(dv, V_TA + (uint32_t)ta_slot * V_TA_SIZE);
    if (!ta_direct && !ta_host[ta_slot])
        ta_host[ta_slot] = malloc(V_TA_SIZE);
    if (stream && ta_direct) {
        /* the frame opened: the front end's registers as they are now, the descriptor with its fill word at 0, the
           packet (its front end then takes the parameters as the fill word lets it) */
        uint32_t k = frames + 1;
        uint32_t blk = V_REGS + (k % V_REGS_N) * V_REGS_SIZE;
        if (k > V_REGS_N)
            wait_fence(k - V_REGS_N);       /* that block's frame is done */
        dev_write(dv, blk, (const void *)(uintptr_t)PVR, 0x2000);
        uint32_t d[16] = { V_TA + (uint32_t)ta_slot * V_TA_SIZE, 0, blk, V_VRAM, blk + 0x2040, blk + 0x4000 };
        open_field = 0, open_turns = 0;
        open_fb = pnd_fb(k % 3), open_fb_h = 480, open_stride = 640 * 4;
        if (field_on()) {
            int m = show_now();
            uint64_t w = scan_word();
            if (m == SHOW_AUTO) {           /* an interlaced analog output: fields (its own when the vertical sync
                                               follows it, else by turns); otherwise whole frames */
                volatile uint32_t *c = dev_ptr(dv, PND_CTRL);
                m = !((w >> 16) & 1) ? SHOW_WHOLE : !((c[0x2008 / 4] >> 16) & 1) ? SHOW_FIELD : SHOW_BOB;
            }
            n_show[m]++;
            if (m == SHOW_WEAVE || m == SHOW_BOB) {     /* the fields by turns into one framebuffer's lines */
                uint32_t p = k & 1;
                open_field = 1 | p << 1;
                open_fb = (PND_FB0 + p * 4096u) | 1u | (m == SHOW_BOB ? 2u : 0);
                open_fb_h = 240, open_stride = 8192;
            } else if (m != SHOW_WHOLE) {               /* the field that begins on the screen now, or the even one */
                /* into its own lines of this frame's framebuffer, 480 rows of 4096 bytes, which the screens read
                   from the field's nearest line (bob): they are handed 480 lines, so an analog output on "Auto"
                   lines stays interlaced, and a field on the other field's lines is still this picture */
                uint32_t p = m == SHOW_FIELD && ((w >> 16) & 1) ? (uint32_t)((w >> 17) & 1) : 0;
                open_field = 1 | p << 1;
                open_fb = (pnd_fb(k % 3) + p * 4096u) | 1u | 2u;
                open_fb_h = 240, open_stride = 8192;
            }
            open_turns = m == SHOW_WEAVE || m == SHOW_BOB;
        }
        if (open_field)
            n_fields[open_field >> 1]++;
        else
            n_whole++;
        d[6] = open_field | FIELD_VRAM16;
        dev_write(dv, blk + 0x2000, d, sizeof d);
        uint32_t z[2] = { 0, 0 };
        dev_write(dv, blk + 0x2040, z, sizeof z);
        /* The frame's SET_FB before its parameters as well as at its end (close_frame): the core takes the scissor
           and the tile rows for the frame's triangles at VR2_TA_FRAME from the framebuffer's size as it stands,
           which was the frame before's. A whole frame behind a field was cut at line 240 and drawn over tile rows
           its own lists never filled (runtime 0.1.6) */
        uint32_t ring[] = { OP_SET_FB << 24, open_fb, 640u | (open_fb_h << 16), open_stride,
                            OP_VR2_TA_FRAME << 24, blk + 0x2000 };
        dev_submit(dv, ring, 6);
        ta_fence[ta_slot] = k;
        frames = k;
        open_k = k, open_slot = ta_slot, fill_last = 0;
    }
    busy_us += now_us() - t0;
}

/* the streamed frame's fill word: what is written so far, final with bit 31 (the stores drained before it) */
static void fill_word(uint32_t k, uint32_t value)
{
    dev_direct_sync(dv);
    *(volatile uint32_t *)dev_ptr(dv, V_REGS + (k % V_REGS_N) * V_REGS_SIZE + 0x2040) = value;
}

uint32_t pnd_models_ta_limit(uint32_t off);     /* pnd_models.c */

/* the TA's bytes as the game sends them (whole 32-byte parameters) */
void pnd_vr2_ta(const void *data, uint32_t bytes)
{
    if (!pnd_vr2_on() || ta_slot < 0)
        return;
    bytes &= ~31u;
    if (ta_off[ta_slot] + bytes > V_TA_SIZE)
        ta_dropped += bytes;
    else {
        memcpy((ta_direct ? ta_direct : ta_host[ta_slot]) + ta_off[ta_slot], data, bytes);
        ta_off[ta_slot] += bytes;
        ta_bytes += bytes;
        /* the fill word no further than the first place another thread has still to fill (pnd_models.c) */
        uint32_t lim = pnd_models_ta_limit(ta_off[ta_slot]);
        if (open_k && lim > fill_last && lim - fill_last >= FILL_STEP) {
            fill_last = lim;
            fill_word(open_k, fill_last);
        }
    }
}

/* Pinedra (local, 2026-12-12): pnd_vr2_ta for one 32-byte parameter (hw.c's store queue flushes, pvr.c pvr_ta_write32):
   the copy as two 16-byte stores into the core's write-combined memory instead of a memcpy call */
#if defined(__ARM_NEON) || defined(__ARM_NEON__)
#include <arm_neon.h>
#endif
void pnd_vr2_ta32(const uint32_t *w)
{
    if (!pnd_vr2_on() || ta_slot < 0)
        return;
    if (ta_off[ta_slot] + 32 > V_TA_SIZE) {
        ta_dropped += 32;
        return;
    }
    uint8_t *d = (ta_direct ? ta_direct : ta_host[ta_slot]) + ta_off[ta_slot];
#if defined(__ARM_NEON) || defined(__ARM_NEON__)
    vst1q_u32((uint32_t *)d, vld1q_u32(w));
    vst1q_u32((uint32_t *)(d + 16), vld1q_u32(w + 4));
#else
    memcpy(d, w, 32);
#endif
    ta_off[ta_slot] += 32;
    ta_bytes += 32;
    uint32_t lim = pnd_models_ta_limit(ta_off[ta_slot]);
    if (open_k && lim > fill_last && lim - fill_last >= FILL_STEP) {
        fill_last = lim;
        fill_word(open_k, fill_last);
    }
}

/* Pinedra (local, pnd_kernel.c): pnd_vr2_ta32 for a caller that writes the 32-byte parameters itself: where the next
   goes and how many fit there (*room), 0 where pnd_vr2_ta32 puts nothing (the core not drawing); then, for n written
   there one after the other and dropped more that did not fit, pnd_vr2_ta32's counts and fill word for each in turn */
uint8_t *pnd_vr2_ta_next(uint32_t *room)
{
    if (!pnd_vr2_on() || ta_slot < 0) {
        *room = 0;
        return 0;
    }
    *room = (V_TA_SIZE - ta_off[ta_slot]) / 32;
    return (ta_direct ? ta_direct : ta_host[ta_slot]) + ta_off[ta_slot];
}
void pnd_vr2_ta_wrote(uint32_t n, uint32_t dropped)
{
    for (uint32_t i = 0; i < n; i++) {
        ta_off[ta_slot] += 32;
        ta_bytes += 32;
        uint32_t lim = pnd_models_ta_limit(ta_off[ta_slot]);
        if (open_k && lim > fill_last && lim - fill_last >= FILL_STEP) {
            fill_last = lim;
            fill_word(open_k, fill_last);
        }
    }
    ta_dropped += 32 * dropped;
}

/* the place of bytes (whole 32-byte parameters) in the frame's TA bytes, for another thread to fill (pnd_models.c: a
   strip's vertices from the second core): the place and its offset; 0 with *dropped where the area is full (the
   bytes counted as dropped, as pnd_vr2_ta's); 0 without it where this is not to be done (the core not drawing, the
   parameters not in the core's memory): the caller sends the bytes itself */
uint8_t *pnd_vr2_ta_reserve(uint32_t bytes, int *dropped, uint32_t *at)
{
    *dropped = 0;
    if (!pnd_vr2_on() || ta_slot < 0)     /* (the host's copy of the area, too: sent at the frame's close, after the wait) */
        return 0;
    bytes &= ~31u;
    if (ta_off[ta_slot] + bytes > V_TA_SIZE) {
        ta_dropped += bytes;
        *dropped = 1;
        return 0;
    }
    uint8_t *place = (ta_direct ? ta_direct : ta_host[ta_slot]) + ta_off[ta_slot];
    *at = ta_off[ta_slot];
    ta_off[ta_slot] += bytes;
    ta_bytes += bytes;
    /* the fill word as pnd_vr2_ta moves it: with whole meshes taken this way few bytes come through there */
    uint32_t lim = pnd_models_ta_limit(*at);
    if (open_k && lim > fill_last && lim - fill_last >= FILL_STEP) {
        fill_last = lim;
        fill_word(open_k, fill_last);
    }
    return place;
}

/* the calling CPU's write-combining buffers drained (the worker's, before a place it filled counts as filled) */
void pnd_vr2_wc_drain(void)
{
    if (dv)
        dev_direct_sync(dv);
}

/* words [a, a + 4 words) of the 32-bit path, from the port's 32-bit window into the one memory */
static void path32(uint32_t a, uint32_t words)
{
    for (uint32_t k = 0; k < words; k++) {
        uint32_t w = (a + 4 * k) & VRAM_MASK & ~3u;
        memcpy(VRAM64 + PORT_VRAM_MAP32(w), VRAM32 + w, 4);
    }
}

/* PND_VR2_SHOT: frame k (port_frames) waited for, its framebuffer saved */
static void shot(uint32_t k)
{
    extern unsigned long port_frames;
    const char *list = getenv("PND_VR2_SHOT");
    int want = 0;
    for (const char *q = list; q && *q; q = strchr(q, ',') ? strchr(q, ',') + 1 : 0)
        if ((unsigned long)atol(q) == port_frames)
            want = 1;
    if (!want)
        return;
    static uint32_t px[640 * 480];
    const unsigned lines = fr_h[k & 7] ? fr_h[k & 7] : 480;
    wait_fence(k);
    if (fr_h[k & 7])                        /* the frame's own lines, wherever SET_FB put them */
        for (unsigned y = 0; y < lines; y++)
            dev_read(dv, (fr_fb[k & 7] & ~3u) + y * fr_stride[k & 7], px + 640 * y, 640 * 4);
    else
        dev_read(dv, pnd_fb(k % 3), px, 640 * 4 * lines);
    char name[512];
    snprintf(name, sizeof name, "%s/vr2shot_%lu.raw", getenv("PND_TADUMP_DIR") ? getenv("PND_TADUMP_DIR") : ".", port_frames);
    FILE *f = fopen(name, "wb");
    if (f) {
        fwrite(px, 4, 640 * lines, f);
        fclose(f);
        fprintf(stderr, "pnd_vr2: frame %lu (core frame %u%s) -> %s\n", port_frames, k,
                !fr_field[k & 7] ? "" : fr_field[k & 7] & 2 ? ", its odd lines' field" : ", its even lines' field", name);
    }
}

/* the streamed frame closed: the object area and the render's registers, the fill word final, then SET_FB, FRAME_END
   and FENCE; a render into a texture (or a frame with no STARTRENDER) into the fourth framebuffer, not shown */
static void close_frame(int to_texture)
{
    uint32_t k = open_k, blk = V_REGS + (k % V_REGS_N) * V_REGS_SIZE;
    uint32_t tag = *(volatile uint32_t *)(uintptr_t)(PVR + 0x08C), param = *(volatile uint32_t *)(uintptr_t)(PVR + 0x020);
    path32((param & 0xF00000u) + ((tag >> 3) & 0x1FFFFFu) * 4, 3 + ((tag & 7) + 3) * (3 + ((tag >> 24) & 7)));
    path32(*(volatile uint32_t *)(uintptr_t)(PVR + 0x02C), 6);
    dev_write(dv, blk + 0x4000, (const void *)(uintptr_t)PVR, 0x2000);
    fill_word(k, 0x80000000u | ta_off[open_slot]);
    uint32_t ring[] = {
        OP_SET_FB << 24, to_texture ? PND_FB3 : open_fb, 640u | (open_fb_h << 16), to_texture ? 640 * 4 : open_stride,
        (OP_FRAME_END << 24) | (to_texture ? 2u << 16 : 0),
        OP_FENCE << 24, PND_FENCE, k,
    };
    dev_submit(dv, ring, sizeof ring / 4);
    fr_slot[k & 7] = (uint32_t)open_slot, fr_len[k & 7] = ta_off[open_slot];
    fr_field[k & 7] = open_field;
    fr_fb[k & 7] = to_texture ? PND_FB3 : open_fb, fr_h[k & 7] = open_fb_h, fr_stride[k & 7] = to_texture ? 640 * 4 : open_stride;
    fr_turns[k & 7] = open_turns;
    open_k = 0;
}

/* STARTRENDER of the frame in TA buffer slot: 0 with the core off; 1 when the port raises the render's end as before (a
   render into a texture, not drawn); 2 when the core draws it and its end is raised when it has */
int pnd_vr2_render(int slot, int to_texture)
{
    if (!pnd_vr2_on())
        return 0;
    if (skipping) {                         /* not sent: its end at the next tick */
        double t0 = now_us();
        if (last_start > 0)
            sum_period += t0 - last_start, n_period++;
        last_start = t0;
        skipping = 0;                       /* (ta_direct stays the memory here until the next list init) */
        __atomic_fetch_add(&skip_raise, 1, __ATOMIC_SEQ_CST);
        return 2;
    }
    if (open_k) {
        double t0 = now_us();
        if (last_start > 0)
            sum_period += t0 - last_start, n_period++;
        if (raised == frames - 1 && last_done > 0)
            sum_gap += t0 - last_done, n_gap++;
        last_start = t0;
        fr_start[open_k & 7] = t0;
        if (slot % V_TA_N != open_slot) {
            static int warned;
            if (!warned++)
                fprintf(stderr, "pnd_vr2: STARTRENDER of TA buffer %d, the open frame's is %d\n", slot, open_slot);
        }
        uint32_t k = open_k;
        close_frame(to_texture);
        if (to_texture)
            rtt_skipped++;
        shot(k);
        busy_us += now_us() - t0;
        return 2;
    }
    if (to_texture) {
        rtt_skipped++;
        return 1;
    }
    double t0 = now_us();
    if (last_start > 0)
        sum_period += t0 - last_start, n_period++;
    if (raised == frames && last_done > 0)
        sum_gap += t0 - last_done, n_gap++;  /* the core idle since its last end: the CPU's part after it */
    last_start = t0;
    slot %= V_TA_N;
    uint32_t k = frames + 1;
    fr_start[k & 7] = t0;
    uint32_t regs = V_REGS + (k % V_REGS_N) * V_REGS_SIZE, desc = regs + 0x2000;
    if (k > V_REGS_N)
        wait_fence(k - V_REGS_N);           /* that block's frame is done */
    /* the background polygon (ISP_BACKGND_T: after PARAM_BASE's megabyte, 3 + (skip + 3) x 3 words) and the region
       array's first tile (REGION_BASE: 6 words), as Kamui wrote them through the 32-bit path */
    uint32_t tag = *(volatile uint32_t *)(uintptr_t)(PVR + 0x08C), param = *(volatile uint32_t *)(uintptr_t)(PVR + 0x020);
    path32((param & 0xF00000u) + ((tag >> 3) & 0x1FFFFFu) * 4, 3 + ((tag & 7) + 3) * (3 + ((tag >> 24) & 7)));
    path32(*(volatile uint32_t *)(uintptr_t)(PVR + 0x02C), 6);
    if (!ta_direct && ta_host[slot])
        dev_write(dv, V_TA + (uint32_t)slot * V_TA_SIZE, ta_host[slot], ta_off[slot]);
    dev_direct_done(dv);                    /* the window's stores and the TA's drained at the submit */
    dev_write(dv, regs, (const void *)(uintptr_t)PVR, 0x2000);
    uint32_t d[16] = { V_TA + (uint32_t)slot * V_TA_SIZE, ta_off[slot], regs, V_VRAM, 0, 0, FIELD_VRAM16 };
    dev_write(dv, desc, d, sizeof d);
    uint32_t ring[] = {
        OP_SET_FB << 24, pnd_fb(k % 3), 640u | (480u << 16), 640 * 4,
        OP_VR2_TA_FRAME << 24, desc,
        OP_FRAME_END << 24,
        OP_FENCE << 24, PND_FENCE, k,
    };
    dev_submit(dv, ring, sizeof ring / 4);
    ta_fence[slot] = k;
    fr_slot[k & 7] = (uint32_t)slot, fr_len[k & 7] = ta_off[slot];
    frames = k;
    shot(k);
    busy_us += now_us() - t0;
    return 2;
}

/* The runtime's watchdog, once a second: the core is still the one this program started on. When another core is
   loaded, MiSTer's main program starts itself anew with that core's file: nothing this program sends is drawn then and
   no vertical blank comes, and a game that waits for either waits for good (a flip's wait naps and has no check of
   its own; the 3 s check above is the list init's). It is said and the program ends with status 3, as for a frame that
   does not end: a title started from Pinedra Collection is ended this way, by its core going away. Also here, for
   the same wait: a frame the core has had for 3 s. */
void pnd_vr2_watch(void)
{
    if (on != 1 || !ready)
        return;
    if (main_core[0]) {
        char now[256];
        main_core_now(now, sizeof now);
        if (strcmp(now, main_core)) {
            fprintf(stderr, "pnd_vr2: MiSTer's main program now runs %s (at the start %s): this program's core is gone, "
                    "and it ends\n", now[0] ? now : "nothing", main_core);
            exit(3);
        }
    }
    const uint32_t k = raised + 1;
    if (!held && raised != started() && (int32_t)(dev_fence_read(dv) - k) < 0 && fr_start[k & 7] > 0 &&
        now_us() - fr_start[k & 7] > 3e6)
        hang_dump(k);
    if (!stop_test && getenv("PND_VR2_STOP_TEST"))
        stop_test = (uint32_t)atoi(getenv("PND_VR2_STOP_TEST")) | 0x80000000u;
    if (stop_test && frames >= (stop_test & 0x7FFFFFFFu))
        hang_dump(k);
}

/* The start animation's (pnd_splash.c), which draws through the calls above before the game's code runs: the device
   layer's handle; the frames sent so far waited for; the fields the screen has taken (the scanout's count, 8 bits). */
pnd_dev *pnd_vr2_dev(void)
{
    return on == 1 ? dv : 0;
}
void pnd_vr2_wait(void)
{
    if (on == 1 && !open_k)
        wait_fence(frames);
}
uint32_t pnd_vr2_fields(void)
{
    return on == 1 ? (uint32_t)(scan_word() & 0xFF) : 0;
}
/* ... and its frames kept from the game: while held, no render end is raised (the tick and the ticker thread find
   nothing to do); at the release the frames sent are waited for and counted as ended, and the statistics are what
   they were before them */
void pnd_vr2_hold(int h)
{
    static uint64_t ta0;
    static double busy0;
    static unsigned long fields0[2], whole0, show0[SHOW_N];
    if (on != 1)
        return;
    if (h) {
        ta0 = ta_bytes, busy0 = busy_us, whole0 = n_whole;
        memcpy(fields0, n_fields, sizeof fields0);
        memcpy(show0, n_show, sizeof show0);
        held = 1;
        return;
    }
    if (!open_k)
        wait_fence(frames);
    raised = frames;
    __atomic_store_n(&skip_raise, 0, __ATOMIC_SEQ_CST);
    ta_bytes = ta0, busy_us = busy0, n_whole = whole0;
    memcpy(n_fields, fields0, sizeof fields0);
    memcpy(n_show, show0, sizeof show0);
    sum_gpu = sum_gap = sum_period = 0, n_gpu = n_gap = n_period = 0;
    max_gpu = 0, n_gpu_over = 0, last_start = 0, last_done = 0;
    held = 0;
}

/* PND_STATS: the core's side since the last call */
void pnd_vr2_stats(unsigned long n)
{
    static uint64_t ta0;
    static double busy0, wait0;
    static unsigned long rtt0, skip0;
    if (!pnd_vr2_on() || !n)
        return;
    uint32_t done, cycles;
    dev_status(dv, &done, &cycles);
    /* the core's clock as it measures it (doc/CORE.md 0x88: its clocks in 2^16 of the board's 50 MHz), else 100 MHz */
    volatile uint32_t *c = dev_ptr(dv, PND_CTRL);
    double mhz = c[0x8C / 4] == 0x4B4C4343u && (c[0x88 / 4] & 0xFFFFFu) ? (c[0x88 / 4] & 0xFFFFFu) * 50.0 / 65536.0 : 100.0;
    fprintf(stderr, "pnd_vr2: %u frames sent, %u done; a frame: TA %.0f KB, %.2f ms here (%.2f of it waiting for the "
            "core); the last frame's drawing %.2f ms (%u clocks at %.1f MHz); renders to a texture skipped %lu; frames "
            "not sent (PND_VR2_SKIP) %lu%s\n",
            frames, dev_fence_read(dv), (ta_bytes - ta0) / 1024.0 / n, (busy_us - busy0) / 1000 / n,
            (dev_wait_us - wait0) / 1000 / n, cycles / mhz / 1000.0, cycles, mhz, rtt_skipped - rtt0, n_skipped - skip0,
            ta_dropped ? " (TA bytes dropped: a buffer too small)" : "");
    if (field_mode > 0)
        fprintf(stderr, "pnd_vr2: fields: %lu of the even lines, %lu of the odd lines; whole frames %lu; the screen's fields: "
                "%lu a new frame on its own lines, %lu a new frame on the other field's, %lu a frame staying, %lu whole frames, "
                "%lu of the woven framebuffer; shown now as: %s\n",
                n_fields[0], n_fields[1], n_whole, shown_right, shown_wrong, shown_again, shown_whole, shown_woven,
                show >= 0 ? show_name[show] : "auto");
    fprintf(stderr, "pnd_vr2: timeline: STARTRENDER every %.2f ms, the core's end %.2f ms after it, the next STARTRENDER "
            "%.2f ms after the core's end (%lu of %lu frames with the core idle before it); the core's end at most %.2f "
            "ms after its STARTRENDER, %lu frames over 14 ms\n",
            n_period ? sum_period / 1000 / n_period : 0, n_gpu ? sum_gpu / 1000 / n_gpu : 0,
            n_gap ? sum_gap / 1000 / n_gap : 0, n_gap, n_period, max_gpu / 1000, n_gpu_over);
    sum_gpu = sum_gap = sum_period = 0, n_gpu = n_gap = n_period = 0;
    max_gpu = 0, n_gpu_over = 0;
    { extern void pnd_lost_stats(void); pnd_lost_stats(); }
    ta0 = ta_bytes, busy0 = busy_us, wait0 = dev_wait_us, rtt0 = rtt_skipped, skip0 = n_skipped;
}
