/* pnd_osd.c - Pinedra: a game's own lines in MiSTer's OSD, read while the game runs (the port kit of the Pinedra GPU
   SPEC VR2 repository, tools/vr2/port_kit; from core 0.3.0, interface level 22: doc/CORE.md section 6, "A program's
   own OSD lines", and doc/PORTING.md chapter 11).

   A port names its lines in a file, osd.txt: an option with its choices, an action, a page. What starts the port puts
   them into the core's menu with the Pinedra SDK's pinedra_osd.py (Pinedra Collection's daemon does it for a title
   whose folder holds the file; a port's own script calls the tool itself, with the core release's osd_rest.txt) and
   passes on what the tool prints:

       PND_OSD_<NAME>=n     an option's choice at the start, counted from 0
       PND_OSD_MAP=...      name:bit:bits:choices of every option and name:bit:0:0 of every action, with commas
                            between them: where each line stands in the core's option word
       PND_OSD_PULSED=0x..  the word of the pulsed lines as it was then

   The core passes the OSD's option word on at the control block's 0x2010 and flips a bit of 0x2018 each time a line is
   chosen. The two calls look a line up by its name:

       int pnd_osd_value(const char *name);      an option's choice now, counted from 0
       int pnd_osd_pressed(const char *name);    1 when an action was chosen since the call before

   On a core that takes no lines (before 0.3.0) the tool prints every option at its first choice and no map: both
   calls say -1 then, and a port goes by its own default. One thread at a time. */
#include <ctype.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#include "dev.h"
#include "pnd_runtime.h"

pnd_dev *pnd_vr2_dev(void);             /* pnd_vr2.c: the device layer's handle, 0 while the core does not draw */

#define OSD_MAX 38                      /* the option word's bits 25 to 62 are a game's */

struct osd_line {
    char name[32];
    unsigned char bit, bits, choices;   /* bits 0: an action */
    unsigned char seen;                 /* an action's bit of the pulsed word as taken last */
};

static struct osd_line lines[OSD_MAX];
static int count;
static pthread_once_t once = PTHREAD_ONCE_INIT;

/* PND_OSD_MAP into the table; a part that is not name:bit:bits:choices ends it (the parts before stay) */
static void read_map(void)
{
    const char *s = getenv("PND_OSD_MAP"), *p = getenv("PND_OSD_PULSED");
    unsigned long long pulsed = p ? strtoull(p, NULL, 0) : 0;

    while (s && *s && count < OSD_MAX) {
        struct osd_line *l = &lines[count];
        const char *c = strchr(s, ':');
        unsigned bit, bits, choices;
        int used = 0;

        if (!c || c == s || (size_t)(c - s) >= sizeof l->name)
            break;
        if (sscanf(c, ":%u:%u:%u%n", &bit, &bits, &choices, &used) != 3 || bit < 25 || bits > 38
            || bit + (bits ? bits : 1) > 63 || choices > 255 || (c[used] && c[used] != ','))
            break;
        memcpy(l->name, s, (size_t)(c - s));
        l->name[c - s] = 0;
        l->bit = (unsigned char)bit;
        l->bits = (unsigned char)bits;
        l->choices = (unsigned char)choices;
        l->seen = (unsigned char)(pulsed >> bit & 1);
        count++;
        s = c + used;
        if (*s == ',')
            s++;
    }
}

static struct osd_line *find(const char *name)
{
    pthread_once(&once, read_map);
    for (int i = 0; name && i < count; i++)
        if (!strcasecmp(lines[i].name, name))
            return &lines[i];
    return NULL;
}

/* the core's word (0: the options, 1: the pulsed lines); 0 while the core does not draw (PND_VR2=0, the host) */
static int osd_word(int which, uint64_t *w)
{
    pnd_dev *d = pnd_vr2_dev();

    if (!d || dev_emulated(d) || dev_core_version(d) < 22)
        return 0;
    *w = dev_osd_word(d, which);
    return 1;
}

/* An option's choice as the OSD has it now, counted from 0 (the first of its file's line). Without the core's word
   (before the core is open, on the host) the choice the start passed on in PND_OSD_<NAME>. -1: no option of that
   name (no lines were put: an older core, a start without them). A number past the choices, left by a file that had
   more of them, counts as the first. */
int pnd_osd_value(const char *name)
{
    struct osd_line *l = find(name);
    uint64_t w;

    if (!l || !l->bits)
        return -1;
    if (osd_word(0, &w)) {
        unsigned v = (unsigned)(w >> l->bit & ((1ull << l->bits) - 1));
        return v < l->choices ? (int)v : 0;
    }
    char env[48] = "PND_OSD_";
    size_t n = strlen(env);
    for (const char *c = l->name; *c && n < sizeof env - 1; c++)
        env[n++] = (char)toupper((unsigned char)*c);
    env[n] = 0;
    const char *v = getenv(env);
    int i = v ? atoi(v) : 0;
    return i >= 0 && i < l->choices ? i : 0;
}

/* 1 when the player chose an action in the OSD since the call before (the first call: since the lines were put),
   else 0. -1: no action of that name. Ask about once a frame: two choices between two calls would look like none,
   which a player's hands do not manage. */
int pnd_osd_pressed(const char *name)
{
    struct osd_line *l = find(name);
    uint64_t w;

    if (!l || l->bits)
        return -1;
    if (!osd_word(1, &w))
        return 0;
    unsigned char b = (unsigned char)(w >> l->bit & 1);
    if (b == l->seen)
        return 0;
    l->seen = b;
    return 1;
}
