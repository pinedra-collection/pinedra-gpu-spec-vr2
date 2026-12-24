/* Pinedra's local stand-in for SDL 3 (include/SDL3/SDL.h) on the MiSTer's ARM: threads, mutexes and clocks; the
   controller and the keyboard from the Pinedra core's input ring; the sound to MiSTer's audio device.

   The input ring (doc/CORE.md section 6; the same reading as Pinedra's SDL 2, ports/runtime/sdl2-2.30.9-pinedra.patch,
   SDL_pinedrainput.c): the core's control block at 0x3100_0000, +0x10 "PVR2" and the variant's level (every level has the ring),
   +0x2000 the events written, +0x2800 256 entries of 8 bytes ([63:48] the event's number, [47:44] its type, [31:0]
   its payload). Type 1 a key (hps_io's ps2_key: [9] pressed, [8] E0, [7:0] the PS/2 set 2 code), 3 joystick 0's
   buttons ([0] right [1] left [2] down [3] up, [4..15] A B X Y L R Select Start L2 R2 L3 R3, as the core's CONF_STR
   names them for MiSTer's main program), 4 its sticks ([7:0] left x, [15:8] left y, [23:16] right x, [31:24] right y,
   -127 to 127). The ring is read at most once a millisecond, from the thread that asks (the game's, once a frame).
   MiSTer's main program presses the d-pad too while the left stick is past its threshold: a d-pad direction the stick
   points beyond a quarter is the stick's alone (as SDL_pinedrajoystick.c). L2 and R2 are buttons on MiSTer's pads:
   the triggers are all or nothing. No rumble.

   The sound (as SDL 2's SDL_mraudio.c): /dev/MrAudio copies what is written into the kernel's ring, which the core
   plays at 48 kHz, 16-bit stereo; it never blocks, and read after an open it tells the bytes still to play ("len:").
   The port's sound thread makes the mix at 44.1 kHz in real time by the ARM's clock, about 50 ms ahead; here it is
   taken to 48 kHz (linear), the step nudged by up to 0.1 % (a quarter of a second's readings of the queue averaged over
   about 2.5 s) so that what is queued stays near 60 ms whatever the two clocks' difference. A period of silence first: a core that has played nothing since it was loaded skips to the
   first write it sees. The thread that writes is raised to nice -10 (as SDL raises its audio threads; real-time since
   2026-12-12 when the game thread is: SDL_PutAudioStreamData's comment): on core 1 it
   shares with MiSTer's main program, which otherwise takes as much (2026-12-10: glitchy sound in the game,
   the sound thread at 36 % of a core and behind, then catching up in bursts). With the game thread at a real-time
   priority (PND_GAME_RT, pnd_speed.c; with PND_WAIT_NAP it sleeps through the flip's wait) it may run on core 0 too,
   in what the game thread leaves: in play the AICA's ARM took 41 % of a core and core 1 had no more. More than 120 ms queued (after such a
   stall, or the start's loading) is not played late: what comes is dropped until 70 ms are left. Such a drop, and the queue found empty, are
   written to stderr (at most once a second). PND_SOUND=0: no sound device (as before); PND_SOUND_LOG=1: the queue and
   the step every 5 s. */
#define _GNU_SOURCE
#include <SDL3/SDL.h>
#include <fcntl.h>
#include <errno.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sched.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

bool SDL_Init(Uint32 flags) { (void)flags; return true; }
const char *SDL_GetError(void) { return "no SDL on this build"; }
bool SDL_GL_SetAttribute(SDL_GLAttr attr, int value) { (void)attr; (void)value; return false; }
SDL_Window *SDL_CreateWindow(const char *t, int w, int h, Uint64 f) { (void)t; (void)w; (void)h; (void)f; return 0; }
SDL_GLContext SDL_GL_CreateContext(SDL_Window *w) { (void)w; return 0; }
bool SDL_GL_SetSwapInterval(int i) { (void)i; return false; }
bool SDL_GL_SwapWindow(SDL_Window *w) { (void)w; return false; }
bool SDL_GetWindowSizeInPixels(SDL_Window *win, int *w, int *h) { (void)win; *w = 640; *h = 480; return true; }
Uint64 SDL_GetTicksNS(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (Uint64)t.tv_sec * 1000000000ull + (Uint64)t.tv_nsec;
}
void SDL_DelayNS(Uint64 ns)
{
    struct timespec t = {(time_t)(ns / 1000000000ull), (long)(ns % 1000000000ull)};
    while (nanosleep(&t, &t) != 0) {}
}
bool SDL_PollEvent(SDL_Event *e) { (void)e; return false; }
void SDL_free(void *m) { free(m); }

/* --- input: the core's ring ------------------------------------------------------------------------------------------- */

#define PND_CTRL 0x31000000u
#define PND_CTRL_SIZE 0x3000u
static volatile const uint32_t *ctl;
static int in_tried;
static uint32_t in_next;                         /* the next event to read */
static uint64_t in_last;                         /* the last poll */
static uint32_t pad_buttons;
static int8_t pad_lx, pad_ly, pad_rx, pad_ry;
static bool keys[512];

static int in_open(void)
{
    if (ctl || in_tried)
        return ctl != 0;
    in_tried = 1;
    int fd = open("/dev/mem", O_RDONLY | O_SYNC);
    if (fd < 0)
        return 0;
    void *p = mmap(0, PND_CTRL_SIZE, PROT_READ, MAP_SHARED, fd, PND_CTRL);
    close(fd);
    if (p == MAP_FAILED)
        return 0;
    volatile const uint32_t *c = p;
    if (c[0x10 / 4] != 0x32525650u || c[0x14 / 4] < 1) {       /* "PVR2" (doc/SPEC_VR2.md section 2, PV23) */
        fprintf(stderr, "input: no core of the VR2 variant at 0x%08X (the controller and keyboard stay idle)\n", PND_CTRL);
        munmap(p, PND_CTRL_SIZE);
        return 0;
    }
    ctl = c;
    in_next = ctl[0x2000 / 4];                   /* only what happens from now on */
    fprintf(stderr, "input: the core's ring (joystick 0, keyboard)\n");
    return 1;
}

/* the keys platform.c reads: the arrows, Z X C V, Enter, A and S */
static int key_of(uint32_t p)
{
    unsigned code = p & 0xFF;
    if ((p >> 8) & 1) {
        switch (code) {
        case 0x75: return SDL_SCANCODE_UP;
        case 0x72: return SDL_SCANCODE_DOWN;
        case 0x6B: return SDL_SCANCODE_LEFT;
        case 0x74: return SDL_SCANCODE_RIGHT;
        case 0x5A: return SDL_SCANCODE_RETURN;   /* the keypad's Enter */
        default: return -1;
        }
    }
    switch (code) {
    case 0x1A: return SDL_SCANCODE_Z;
    case 0x22: return SDL_SCANCODE_X;
    case 0x21: return SDL_SCANCODE_C;
    case 0x2A: return SDL_SCANCODE_V;
    case 0x5A: return SDL_SCANCODE_RETURN;
    case 0x1C: return SDL_SCANCODE_A;
    case 0x1B: return SDL_SCANCODE_S;
    case 0x2E: return SDL_SCANCODE_5;
    case 0x46: return SDL_SCANCODE_9;
    case 0x06: return SDL_SCANCODE_F2;
    default: return -1;
    }
}

static void in_poll(void)
{
    if (!in_open())
        return;
    uint64_t now = SDL_GetTicksNS();
    if (now - in_last < 1000000ull)
        return;
    in_last = now;
    uint32_t n = ctl[0x2000 / 4];
    if ((int32_t)(n - in_next) < 0)
        in_next = 0;                             /* the core was loaded since: its count starts over */
    if (n - in_next > 256)
        in_next = n - 256;                       /* the oldest the ring still holds */
    while (in_next != n) {
        volatile const uint32_t *e = ctl + 0x2800 / 4 + 2 * (in_next & 255);
        uint32_t p = e[0], h = e[1];
        if ((h >> 16) != (in_next & 0xFFFF))
            break;                               /* not in memory yet */
        switch ((h >> 12) & 15) {
        case 1: {
            int k = key_of(p);
            if (k >= 0)
                keys[k] = (p >> 9) & 1;
            break;
        }
        case 3:
            pad_buttons = p;
            break;
        case 4:
            pad_lx = (int8_t)p, pad_ly = (int8_t)(p >> 8), pad_rx = (int8_t)(p >> 16), pad_ry = (int8_t)(p >> 24);
            break;
        default:
            break;
        }
        in_next++;
    }
}

const bool *SDL_GetKeyboardState(int *n)
{
    in_poll();
    if (n)
        *n = 512;
    return keys;
}

static char the_pad;                             /* the one controller: MiSTer's joystick 0 */
SDL_JoystickID *SDL_GetGamepads(int *count)
{
    *count = 0;
    if (!in_open())
        return 0;
    SDL_JoystickID *ids = malloc(sizeof *ids);
    if (!ids)
        return 0;
    ids[0] = 1;
    *count = 1;
    return ids;
}
SDL_Gamepad *SDL_OpenGamepad(SDL_JoystickID id) { return id == 1 && ctl ? (SDL_Gamepad *)&the_pad : 0; }

#define STICK_DPAD 32
bool SDL_GetGamepadButton(SDL_Gamepad *g, SDL_GamepadButton b)
{
    if (!g)
        return false;
    in_poll();
    uint32_t on = pad_buttons;
    switch (b) {
    case SDL_GAMEPAD_BUTTON_SOUTH: return (on >> 4) & 1;
    case SDL_GAMEPAD_BUTTON_EAST: return (on >> 5) & 1;
    case SDL_GAMEPAD_BUTTON_WEST: return (on >> 6) & 1;
    case SDL_GAMEPAD_BUTTON_NORTH: return (on >> 7) & 1;
    case SDL_GAMEPAD_BUTTON_LEFT_SHOULDER: return (on >> 8) & 1;
    case SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER: return (on >> 9) & 1;
    case SDL_GAMEPAD_BUTTON_BACK: return (on >> 10) & 1;
    case SDL_GAMEPAD_BUTTON_START: return (on >> 11) & 1;
    case SDL_GAMEPAD_BUTTON_LEFT_STICK: return (on >> 14) & 1;
    case SDL_GAMEPAD_BUTTON_RIGHT_STICK: return (on >> 15) & 1;
    case SDL_GAMEPAD_BUTTON_DPAD_UP: return ((on >> 3) & 1) && !(pad_ly < -STICK_DPAD);
    case SDL_GAMEPAD_BUTTON_DPAD_DOWN: return ((on >> 2) & 1) && !(pad_ly > STICK_DPAD);
    case SDL_GAMEPAD_BUTTON_DPAD_LEFT: return ((on >> 1) & 1) && !(pad_lx < -STICK_DPAD);
    case SDL_GAMEPAD_BUTTON_DPAD_RIGHT: return (on & 1) && !(pad_lx > STICK_DPAD);
    default: return false;
    }
}
static Sint16 axis(int8_t v) { return (Sint16)(v < -127 ? -32767 : v * 32767 / 127); }
Sint16 SDL_GetGamepadAxis(SDL_Gamepad *g, SDL_GamepadAxis a)
{
    if (!g)
        return 0;
    in_poll();
    switch (a) {
    case SDL_GAMEPAD_AXIS_LEFTX: return axis(pad_lx);
    case SDL_GAMEPAD_AXIS_LEFTY: return axis(pad_ly);
    case SDL_GAMEPAD_AXIS_RIGHTX: return axis(pad_rx);
    case SDL_GAMEPAD_AXIS_RIGHTY: return axis(pad_ry);
    case SDL_GAMEPAD_AXIS_LEFT_TRIGGER: return (pad_buttons >> 12) & 1 ? 32767 : 0;
    case SDL_GAMEPAD_AXIS_RIGHT_TRIGGER: return (pad_buttons >> 13) & 1 ? 32767 : 0;
    default: return 0;
    }
}
SDL_PropertiesID SDL_GetGamepadProperties(SDL_Gamepad *g) { (void)g; return 0; }
bool SDL_GetBooleanProperty(SDL_PropertiesID p, const char *n, bool d) { (void)p; (void)n; return d; }
bool SDL_RumbleGamepad(SDL_Gamepad *g, Uint16 l, Uint16 h, Uint32 ms) { (void)g; (void)l; (void)h; (void)ms; return false; }

/* --- sound: MiSTer's audio device ------------------------------------------------------------------------------------- */

#define SND_DEV "/dev/MrAudio"
#define SND_RATE 48000
#define SND_TARGET_MS 60
struct SDL_AudioStream {
    int fd;
    int in_rate;
    double base, step;                           /* input frames per output frame: as the rates say, and nudged */
    double ph;                                   /* where the next output frame lies after `prev`, in input frames */
    int16_t prev[2];
    unsigned long in_frames, next_check;
    int log;
    uint64_t log_last;
    double q_avg;                                /* the queue in ms, averaged; < 0 before the first reading */
    int raised;                                  /* the writing thread's priority set */
    int dropping;                                /* a backlog is being dropped */
    unsigned long dropped, empties;              /* frames dropped, readings of an empty queue */
    uint64_t said;                               /* the last line about them */
};
static struct SDL_AudioStream snd;

/* bytes the core still has to play, or -1 */
static int snd_queued(void)
{
    char msg[96];
    int fd = open(SND_DEV, O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return -1;
    ssize_t n = read(fd, msg, sizeof msg - 1);
    close(fd);
    if (n <= 0)
        return -1;
    msg[n] = 0;
    const char *p = strstr(msg, "len:");
    return p ? atoi(p + 4) : -1;
}

static void snd_write(const void *b, size_t n)
{
    const uint8_t *p = b;
    while (n) {
        ssize_t w = write(snd.fd, p, n);
        if (w < 0 && errno == EINTR)
            continue;
        if (w <= 0)
            return;
        p += w;
        n -= (size_t)w;
    }
}

SDL_AudioStream *SDL_OpenAudioDeviceStream(SDL_AudioDeviceID d, const SDL_AudioSpec *s, void *c, void *u)
{
    (void)d; (void)c; (void)u;
    const char *e = getenv("PND_SOUND");
    if (e && e[0] == '0')
        return 0;
    if (!s || s->format != SDL_AUDIO_S16 || s->channels != 2 || s->freq <= 0)
        return 0;
    snd.fd = open(SND_DEV, O_WRONLY | O_CLOEXEC);
    if (snd.fd < 0) {
        fprintf(stderr, "sound: %s: %s\n", SND_DEV, strerror(errno));
        return 0;
    }
    snd.in_rate = s->freq;
    snd.base = snd.step = (double)s->freq / SND_RATE;
    snd.next_check = (unsigned long)s->freq / 4;
    snd.q_avg = -1;
    e = getenv("PND_SOUND_LOG");
    snd.log = e && e[0] == '1';
    static const int16_t silence[512 * 2];
    snd_write(silence, sizeof silence);
    fprintf(stderr, "sound: %s, %d Hz to %d Hz, about %d ms queued\n", SND_DEV, s->freq, SND_RATE, SND_TARGET_MS);
    return &snd;
}
bool SDL_ResumeAudioStreamDevice(SDL_AudioStream *s) { return s != 0; }

/* Pinedra (2026-12-22): the blocks the sound thread is asked to make beyond the clock's (platform.c takes them one at a
   time), so that a queue that has run low is filled again. The thread makes sound by the clock: what a dropped backlog at
   the start or a busy scene took from the queue stayed gone (30 ms queued instead of 60 in a start from Pinedra Collection,
   and each stall emptied it sooner than the last); the step's 0.1 % is for the two clocks' difference alone */
int pnd_sound_refill;
/* every quarter second of input: the step from what is queued, averaged (a millisecond off: 0.005 % the other way, at
   most 0.1 %, about 1.7 cents); a backlog dropped */
static void snd_steer(void)
{
    int q = snd_queued();
    if (q < 0)
        return;
    double ms = q / (SND_RATE * 4 / 1000.0);
    if (ms > 120) {
        if (!snd.dropping)                       /* read again 25 ms on: with the quarter second of the caller's the
                                                    drop was always 11,264 frames, 255 ms, and the queue ran dry */
            snd.next_check = snd.in_frames + (unsigned long)snd.in_rate / 40;
        snd.dropping = 1;
    } else if (ms < 70)
        snd.dropping = 0;
    if (ms < 2)
        snd.empties++;
    __atomic_store_n(&pnd_sound_refill, snd.dropping || ms > SND_TARGET_MS - 8 ? 0 : ms > SND_TARGET_MS - 16 ? 1 : 2,
                     __ATOMIC_RELAXED);           /* (at most 2 of 5.8 ms a quarter second: 5 % more work meanwhile) */
    uint64_t t = SDL_GetTicksNS();
    if ((snd.dropped || snd.empties) && t - snd.said >= 1000000000ull) {
        fprintf(stderr, "sound: %.1f s: %lu frames dropped (more than 120 ms queued), the queue empty %lu times\n",
                snd.in_frames / (double)snd.in_rate, snd.dropped, snd.empties);
        snd.dropped = 0, snd.empties = 0, snd.said = t;
    }
    snd.q_avg = snd.q_avg < 0 ? ms : snd.q_avg + (ms - snd.q_avg) * 0.1;
    double k = (snd.q_avg - SND_TARGET_MS) * 0.00005;
    k = k < -0.001 ? -0.001 : k > 0.001 ? 0.001 : k;
    snd.step = snd.base * (1.0 + k);
    if (snd.log) {
        uint64_t now = SDL_GetTicksNS();
        if (now - snd.log_last >= 5000000000ull) {
            snd.log_last = now;
            fprintf(stderr, "sound: %.1f s, %.0f ms queued (%.0f averaged), step %+.3f %%\n",
                    snd.in_frames / (double)snd.in_rate, ms, snd.q_avg, k * 100.0);
        }
    }
}

bool SDL_PutAudioStreamData(SDL_AudioStream *s, const void *b, int n)
{
    if (!s)
        return false;
    const int16_t *in = b;
    int frames = n / 4;
    if (!s->raised) {
        s->raised = 1;
        if (setpriority(PRIO_PROCESS, (id_t)syscall(SYS_gettid), -10) != 0)
            fprintf(stderr, "sound: the thread's priority stays (%s)\n", strerror(errno));
        const char *rt = getenv("PND_GAME_RT"), *pin = getenv("PND_PIN");
        if (rt && atoi(rt) > 0 && !(pin && strcmp(pin, "0") == 0)) {
            cpu_set_t both;
            CPU_ZERO(&both);
            CPU_SET(0, &both);
            CPU_SET(1, &both);
            if (sched_setaffinity(0, sizeof both, &both) == 0)
                fprintf(stderr, "sound: the thread on both cores (the game thread real-time)\n");
            /* ... and real-time itself, under the game thread (PND_SOUND_RT=n: that priority, 0: none). At nice -10
               it stayed on core 0 in what the game thread left, 44 % of a core where it needs as much, while MiSTer's
               main program, which is never idle, kept core 1's 52 %: the kernel moves a waiting thread of the fair
               class to a core that is idle, and none ever is. A real-time thread that waits is moved at once to a
               core running anything lower (2026-12-12, the sound's underruns back: the queue at 4 ms
               and empty in a third of the readings, 59 ms from the moment the running game's thread was given this
               with chrt). */
            const char *srt = getenv("PND_SOUND_RT");
            int prio = srt ? atoi(srt) : 1;
            if (prio >= atoi(rt))
                prio = atoi(rt) - 1;
            if (prio > 0) {
                struct sched_param sp = { .sched_priority = prio };
                int err = pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp);
                if (err == 0)
                    fprintf(stderr, "sound: the thread real-time, priority %d\n", prio);
                else
                    fprintf(stderr, "sound: the thread not real-time (%s)\n", strerror(err));
            }
        }
    }
    if (s->dropping) {
        s->dropped += (unsigned long)frames;
        s->in_frames += (unsigned long)frames;
        if (s->in_frames >= s->next_check) {
            s->next_check = s->in_frames + (unsigned long)s->in_rate / 40;   /* a reading every 25 ms while dropping */
            snd_steer();
        }
        return true;
    }
    int16_t out[1024 * 2];
    int o = 0;
    for (int i = 0; i < frames; i++) {
        int16_t l = in[2 * i], r = in[2 * i + 1];
        while (s->ph < 1.0) {
            double f = s->ph;
            out[2 * o] = (int16_t)(s->prev[0] + (l - s->prev[0]) * f);
            out[2 * o + 1] = (int16_t)(s->prev[1] + (r - s->prev[1]) * f);
            if (++o == 1024) {
                snd_write(out, sizeof out);
                o = 0;
            }
            s->ph += s->step;
        }
        s->ph -= 1.0;
        s->prev[0] = l, s->prev[1] = r;
    }
    if (o)
        snd_write(out, (size_t)o * 4);
    s->in_frames += (unsigned long)frames;
    if (s->in_frames >= s->next_check) {
        s->next_check = s->in_frames + (unsigned long)s->in_rate / 4;
        snd_steer();
    }
    return true;
}

/* --- threads ---------------------------------------------------------------------------------------------------------- */

SDL_Mutex *SDL_CreateMutex(void)
{
    pthread_mutex_t *m = malloc(sizeof *m);
    pthread_mutex_init(m, 0);
    return (SDL_Mutex *)m;
}
void SDL_LockMutex(SDL_Mutex *m) { pthread_mutex_lock((pthread_mutex_t *)m); }
void SDL_UnlockMutex(SDL_Mutex *m) { pthread_mutex_unlock((pthread_mutex_t *)m); }
struct shim_thread { SDL_ThreadFunction fn; void *data; };
static void *shim_start(void *p)
{
    struct shim_thread t = *(struct shim_thread *)p;
    free(p);
    t.fn(t.data);
    return 0;
}
SDL_Thread *SDL_CreateThreadRuntime(SDL_ThreadFunction fn, const char *name, void *data, void *b, void *e)
{
    (void)b; (void)e;
    struct shim_thread *t = malloc(sizeof *t);
    t->fn = fn, t->data = data;
    pthread_t id;
    if (pthread_create(&id, 0, shim_start, t) != 0)
        return 0;
    if (name) {                                  /* (15 characters at most: top -H and /proc show it) */
        char n[16];
        snprintf(n, sizeof n, "%s", name);
        pthread_setname_np(id, n);
    }
    pthread_detach(id);
    return (SDL_Thread *)(uintptr_t)1;
}
