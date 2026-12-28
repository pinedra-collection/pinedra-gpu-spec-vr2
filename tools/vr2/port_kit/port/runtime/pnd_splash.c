/* pnd_splash.c - Pinedra: the start animation of a title on a SPEC VR2 core, four seconds of the SPEC VR2 mark drawn by
   the core itself, as the GL driver plays Pinedra's logo before a game's first frame (and 3dfx's Glide played its own).

   The scene (after the animation's master, "Spec-VR2-Arcade-04", whose timing it keeps; its shapes are the artwork
   tools/vr2/splash/spec_vr2_logo.svg of the Pinedra GPU SPEC VR2 repository, as pnd_splash_art.h): on white a blue
   plate opens from a line; four pens with white tips draw Pinedra's P in yellow lines; "PINEDRA" is revealed from the
   left, then "SPEC" and "VR"; a 2 slides in from the right as it fades in. Then the P lifts off the plate as a
   wireframe slab, turns once about its upright axis in perspective and locks back flat with a white flash and a ring
   running outwards (the master had a shine passing over the logo here), and the plate closes to a line. A quarter
   second's fade to black follows, so that the game loads on a dark screen.

   From 1.35 s the right margin says what draws: the core's level, its clock as it measures it, and this runtime's
   version (PND_RUNTIME_VERSION), each line sliding in as it fades in, as the GL driver's animation names its core,
   clock and driver.

   Everything is the PowerVR's own kind of work: one translucent list of Gouraud-shaded polygons with packed colours,
   blended in the order sent (ISP_FEED_CFG's pre-sort bit), over a white background plane; the font is the overlay's
   (hud_font.h), a 256 x 256 ARGB4444 texture drawn as sprites. The chip has no edge smoothing, so every shape brings
   its own: its corners moved half a pixel in for the solid part and half a pixel out, with a strip between them whose
   alpha falls from the shape's to nothing. About 2,500 parameters a frame.

   The sound is the master's recording (pnd_splash_snd.h: 48 kHz, 4-bit ADPCM unpacked here), written to MiSTer's audio
   device a tenth of a second ahead of the picture's clock.

   When it plays: PND_SPLASH=0 never, PND_SPLASH=1 at every start; otherwise at the first start after a core was
   loaded (MiSTer's main program writes /tmp/CORENAME at every load; the time of that file is noted in
   /tmp/pnd_vr2_splash), and not at all with "splash=0" in Pinedra Collection's settings
   (/media/fat/pinedra/settings/all.cfg, its Start animation switch, which also sets PND_SPLASH=0 for what it starts).
   PND_SPLASH_SOUND=0, or "splash_sound=0" there, or PND_SOUND=0: without the sound. A key, a mouse button or a
   controller's button ends it early with a fade of a third of a second; the game gets the press as well.
   PND_SPLASH_AT=seconds, for a look at one moment: that frame for three seconds, silent, whatever PND_SPLASH says.

   A title whose monitor stands turned (a "tate" game draws its own picture turned; nothing in the core or behind it
   turns a picture) says so before the call: pnd_splash_turn(90) for a picture drawn turned a quarter clockwise (its
   top at the screen's right edge: a monitor turned a quarter counter-clockwise shows it upright), 270 for the other
   way, 180 for upside down. PND_SPLASH_TURN=degrees says it from outside and wins. The animation is then laid out
   for a screen 480 wide and 640 high, the three lines under the plate with name and value side by side, and every
   corner is turned as the last step before it is written: a quarter turn takes pixel centres to pixel centres, so
   nothing is resampled and the turned picture is the upright one's but for a rounding step in a few pixels.

   pnd_splash() is called once, before the game's code runs: it draws through pnd_vr2.c's own calls (list init, the
   parameters, STARTRENDER), with the chip's registers, the background plane and the region array set as a game's
   Kamui sets them and put back as they were afterwards, like the 132 KB of texture memory it borrows. pnd_vr2.c holds
   the render's end interrupts back meanwhile (pnd_vr2_hold). Without the core (PND_VR2 not set, an x86 build): nothing.

   With PND_SPLASH_VIEW defined the file is the scene alone, for tools/vr2/splash/view.c. */
#define _GNU_SOURCE
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "hud_font.h"
#include "pnd_runtime.h"
#include "pnd_splash_art.h"

#define SCREEN_W 640.0f
#define SCREEN_H 480.0f
#define PLATE_PX 400.0f                         /* the plate's side on the screen */
#define DEPTH 0.5f                              /* every corner's 1/w: the list is blended in the order sent */
#define T_END 4.0f                              /* the master's length */
#define T_BLACK 0.25f                           /* the fade to black after it */
#define SKIP_S 0.35f
#define SPLASH_TEX 0x010000u                    /* the font's place in texture memory while the animation plays */
#define SPLASH_TEX_BYTES (HUD_FONT_W * HUD_FONT_H * 2)

/* ---- the timeline (seconds), measured on the master's frames -------------------------------------------------------- */
#define T_OPEN0 0.030f                          /* the plate opens: a cubic ease-out */
#define T_OPEN 0.250f
#define T_SHUT0 3.717f                          /* and closes: a cubic ease-in */
#define T_SHUT 0.267f
static const float pen_t[4][2] = { { 0.166f, 0.895f }, { 0.234f, 0.775f }, { 0.517f, 0.704f }, { 0.808f, 0.997f } };
#define T_WORD0 0.958f                          /* "PINEDRA" revealed from the left, quadratic ease-out */
#define T_WORD 0.375f
#define T_SPEC0 1.665f
#define T_SPEC 0.175f
#define T_VR0 2.143f
#define T_VR 0.125f
#define T_TWO0 2.548f                           /* the 2: from 270 units to the right, a cubic ease-out ... */
#define T_TWO 0.308f
#define TWO_FROM 270.0f
#define T_TWOA0 2.563f                          /* ... its alpha a quadratic one */
#define T_TWOA 0.250f
#define T_SPIN0 2.950f                          /* the P's turn */
#define T_SPIN 0.560f
#define T_LOCK (T_SPIN0 + T_SPIN)               /* 3.51 s: flat again, the flash and the ring */
#define T_FLASH 0.240f
#define T_RING 0.300f
#define T_INFO0 1.350f                          /* the lines in the margin: each 0.12 s after the one before */
#define T_INFO_STEP 0.120f
#define T_INFO_IN 0.500f
#define T_INFO_OUT0 3.450f
#define T_INFO_OUT 0.250f

/* ---- small things ---------------------------------------------------------------------------------------------------- */

typedef struct { float x, y; uint32_t c; } vx;  /* a corner on the screen: pixels, ARGB */

static float sat(float x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
static float ph(float t, float t0, float d) { return sat((t - t0) / d); }
static float out2(float u) { u = 1 - sat(u); return 1 - u * u; }
static float out3(float u) { u = 1 - sat(u); return 1 - u * u * u; }
static float in3(float u) { u = sat(u); return u * u * u; }
static float inout3(float u) { u = sat(u); return u < 0.5f ? 4 * u * u * u : 1 - 4 * (1 - u) * (1 - u) * (1 - u); }

static uint32_t f2u(float f)
{
    uint32_t u;
    memcpy(&u, &f, 4);
    return u;
}

static uint32_t rgba(uint32_t rgb, float a)
{
    return (uint32_t)(sat(a) * 255.0f + 0.5f) << 24 | (rgb & 0xFFFFFFu);
}

static uint32_t mix(uint32_t a, uint32_t b, float t)        /* a's channels towards b's, the alpha too */
{
    uint32_t r = 0;
    t = sat(t);
    for (int s = 0; s < 32; s += 8) {
        float ca = (float)(a >> s & 255), cb = (float)(b >> s & 255);
        r |= (uint32_t)(ca + (cb - ca) * t + 0.5f) << s;
    }
    return r;
}

/* ---- the frame's parameters ------------------------------------------------------------------------------------------ */

#define TA_WORDS (8 * 6000)
static uint32_t ta_w[TA_WORDS];
static uint32_t ta_n;
enum { ST_NONE, ST_BLEND, ST_ADD, ST_TEXT };
static int ta_st;
static uint32_t ta_text_c;
static float clip_right;                        /* nothing is drawn to the right of it (a reveal's edge) */
static uint32_t splash_tex_at = SPLASH_TEX;

/* The screen the animation is laid out for, and how it lies on the real one: `turn` quarter turns clockwise
   (pnd_splash_turn). Turned by one or three, the layout is a screen 480 wide and 640 high. Everything is placed in
   that upright view; place() gives a view point's place on the real 640 x 480 screen. */
static int turn;
static float view_w = SCREEN_W, view_h = SCREEN_H;

void pnd_splash_turn(int degrees)
{
    turn = degrees == 90 ? 1 : degrees == 180 ? 2 : degrees == 270 ? 3 : 0;
    view_w = turn & 1 ? SCREEN_H : SCREEN_W, view_h = turn & 1 ? SCREEN_W : SCREEN_H;
}

static void place(float vx, float vy, float *x, float *y)
{
    switch (turn) {
    case 1: *x = SCREEN_W - vy, *y = vx; break;             /* the view's top along the screen's right edge */
    case 2: *x = SCREEN_W - vx, *y = SCREEN_H - vy; break;
    case 3: *x = vy, *y = SCREEN_H - vx; break;             /* the view's top along the screen's left edge */
    default: *x = vx, *y = vy;
    }
}

static void put8(const uint32_t *w)
{
    if (ta_n + 8 <= TA_WORDS) {
        memcpy(ta_w + ta_n, w, 32);
        ta_n += 8;
    }
}

/* the global parameter of what follows: translucent list, no depth test, no depth write, blended by the alpha (ST_ADD:
   added to what is there); Gouraud polygons with packed colours, or the font's sprites in one colour */
static void state(int st, uint32_t text_c)
{
    if (st == ta_st && (st != ST_TEXT || text_c == ta_text_c))
        return;
    ta_st = st, ta_text_c = text_c;
    uint32_t w[8] = { 0 };
    if (st == ST_TEXT) {
        w[0] = (5u << 29) | (2u << 24) | (1u << 23) | (1u << 3) | 1u;
        w[1] = (7u << 29) | (1u << 26) | (1u << 25) | (1u << 22);
        w[2] = (4u << 29) | (5u << 26) | (2u << 22) | (1u << 20) | (1u << 13) | (3u << 6) | (5u << 3) | 5u;
        w[3] = (2u << 27) | (1u << 26) | (splash_tex_at >> 3);
        w[4] = text_c;
    } else {
        w[0] = (4u << 29) | (2u << 24) | (1u << 23) | (1u << 1);
        w[1] = (7u << 29) | (1u << 26) | (1u << 23);
        w[2] = (4u << 29) | ((st == ST_ADD ? 1u : 5u) << 26) | (2u << 22) | (1u << 20);
    }
    put8(w);
}

/* a convex polygon of n corners (8 at most), cut at the reveal's edge, as one strip */
static void poly(const vx *p, int n)
{
    vx q[10];
    int m = 0;
    if (clip_right < 1e8f) {
        for (int i = 0; i < n; i++) {
            const vx *a = &p[i], *b = &p[(i + 1) % n];
            int ia = a->x <= clip_right, ib = b->x <= clip_right;
            if (ia)
                q[m++] = *a;
            if (ia != ib) {
                float t = (clip_right - a->x) / (b->x - a->x);
                q[m].x = clip_right, q[m].y = a->y + (b->y - a->y) * t, q[m].c = mix(a->c, b->c, t);
                m++;
            }
        }
        if (m < 3)
            return;
        p = q, n = m;
    }
    uint32_t any = 0;
    for (int i = 0; i < n; i++)
        any |= p[i].c >> 24;
    if (!any)
        return;
    /* the corners in the strip's order: 0, 1, n - 1, 2, n - 2, ... */
    for (int k = 0; k < n; k++) {
        const vx *v = &p[k == 0 ? 0 : k & 1 ? (k + 1) / 2 : n - k / 2];
        float x, y;
        place(v->x, v->y, &x, &y);
        uint32_t w[8] = { (7u << 29) | (k == n - 1 ? 1u << 28 : 0), f2u(x), f2u(y), f2u(DEPTH), 0, 0, v->c, 0 };
        put8(w);
    }
}

static void quad(float ax, float ay, uint32_t ac, float bx, float by, uint32_t bc, float cx, float cy, uint32_t cc,
                 float dx, float dy, uint32_t dc)
{
    const vx p[4] = { { ax, ay, ac }, { bx, by, bc }, { cx, cy, cc }, { dx, dy, dc } };
    poly(p, 4);
}

/* an upright box in one colour, its upper and lower edge soft (the plate, the bars, the fade) */
static void box(float x0, float y0, float x1, float y1, uint32_t c)
{
    const uint32_t z = c & 0xFFFFFFu;
    if (y1 - y0 <= 0.0f)
        return;
    if (y1 - y0 > 1.0f)
        quad(x0, y0 + 0.5f, c, x1, y0 + 0.5f, c, x1, y1 - 0.5f, c, x0, y1 - 0.5f, c);
    else                                        /* thinner than a pixel: its alpha by its height */
        c = mix(z, c, y1 - y0), y0 = (y0 + y1) / 2 - 0.5f, y1 = y0 + 1.0f;
    quad(x0, y0 - 0.5f, z, x1, y0 - 0.5f, z, x1, y0 + 0.5f, c, x0, y0 + 0.5f, c);
    quad(x0, y1 - 0.5f, c, x1, y1 - 0.5f, c, x1, y1 + 0.5f, z, x0, y1 + 0.5f, z);
}

/* a disc of radius r, soft at its rim */
static void disc(float x, float y, float r, uint32_t c)
{
    enum { N = 12 };
    const uint32_t z = c & 0xFFFFFFu;
    float ri = r - 0.5f, ro = r + 0.5f, px = 0, py = 0;
    if (ri < 0.1f)
        ri = 0.1f;
    for (int i = 0; i <= N; i++) {
        float a = 6.2831853f * (float)i / N, cx = cosf(a), cy = sinf(a);
        if (i) {
            const vx t[3] = { { x, y, c }, { x + px * ri, y + py * ri, c }, { x + cx * ri, y + cy * ri, c } };
            poly(t, 3);
            quad(x + px * ri, y + py * ri, c, x + cx * ri, y + cy * ri, c, x + cx * ro, y + cy * ro, z, x + px * ro, y + py * ro, z);
        }
        px = cx, py = cy;
    }
}

/* a line through n corners (each with its colour), hw half its width: mitred at the corners, its ends cut square
   and, with cap, drawn hw further; a pixel of soft edge along both sides */
#define STROKE_MAX 8
static void stroke(const vx *p, int n, float hw, int cap0, int cap1)
{
    float qx[STROKE_MAX], qy[STROKE_MAX], mx[STROKE_MAX], my[STROKE_MAX];
    if (n < 2 || n > STROKE_MAX)
        return;
    for (int i = 0; i < n; i++) {
        float ax = 0, ay = 0, bx = 0, by = 0;   /* the directions into and out of the corner */
        if (i > 0) {
            ax = p[i].x - p[i - 1].x, ay = p[i].y - p[i - 1].y;
            float l = sqrtf(ax * ax + ay * ay);
            if (l > 1e-6f)
                ax /= l, ay /= l;
        }
        if (i < n - 1) {
            bx = p[i + 1].x - p[i].x, by = p[i + 1].y - p[i].y;
            float l = sqrtf(bx * bx + by * by);
            if (l > 1e-6f)
                bx /= l, by /= l;
        }
        if (i == 0)
            ax = bx, ay = by;
        if (i == n - 1)
            bx = ax, by = ay;
        /* the mitre: the two sides' normals added, its length such that it reaches both sides' edges */
        float nx = ay + by, ny = -ax - bx, k = 1.0f + ax * bx + ay * by;
        if (k < 0.25f)
            k = 0.25f;
        mx[i] = nx / k, my[i] = ny / k;
        qx[i] = p[i].x, qy[i] = p[i].y;
        if (i == 0 && cap0)
            qx[i] -= bx * hw, qy[i] -= by * hw;
        if (i == n - 1 && cap1)
            qx[i] += ax * hw, qy[i] += ay * hw;
    }
    const float a = hw > 0.5f ? hw - 0.5f : 0.0f, b = a + 1.0f;
    for (int i = 0; i + 1 < n; i++) {
        const int j = i + 1;
        const uint32_t ci = p[i].c, cj = p[j].c, zi = ci & 0xFFFFFFu, zj = cj & 0xFFFFFFu;
        if (fabsf(qx[j] - qx[i]) + fabsf(qy[j] - qy[i]) < 1e-4f)
            continue;
        quad(qx[i] + mx[i] * a, qy[i] + my[i] * a, ci, qx[j] + mx[j] * a, qy[j] + my[j] * a, cj,
             qx[j] - mx[j] * a, qy[j] - my[j] * a, cj, qx[i] - mx[i] * a, qy[i] - my[i] * a, ci);
        quad(qx[i] + mx[i] * b, qy[i] + my[i] * b, zi, qx[j] + mx[j] * b, qy[j] + my[j] * b, zj,
             qx[j] + mx[j] * a, qy[j] + my[j] * a, cj, qx[i] + mx[i] * a, qy[i] + my[i] * a, ci);
        quad(qx[i] - mx[i] * a, qy[i] - my[i] * a, ci, qx[j] - mx[j] * a, qy[j] - my[j] * a, cj,
             qx[j] - mx[j] * b, qy[j] - my[j] * b, zj, qx[i] - mx[i] * b, qy[i] - my[i] * b, zi);
    }
}

/* ---- the scene ------------------------------------------------------------------------------------------------------- */

static float zoom = 1.0f;                       /* the plate's size against its rest (the lock's knock) */

static float sx(float u) { return view_w / 2 + (u - ART_SIZE / 2) * (PLATE_PX / ART_SIZE) * zoom; }
static float sy(float v) { return view_h / 2 + (v - ART_SIZE / 2) * (PLATE_PX / ART_SIZE) * zoom; }

/* a group of letters, moved dx units, at alpha, revealed up to `shown` of its width from the left */
static void letters(int g, float dx, float alpha, float shown)
{
    enum { NP = sizeof art_pt / sizeof art_pt[0] };
    static float in[NP][2], out[NP][2];
    if (alpha <= 0.0f || shown <= 0.0f)
        return;
    const uint32_t c = rgba(art_group[g].rgb, alpha), z = c & 0xFFFFFFu;
    clip_right = shown < 1.0f ? sx(art_group[g].x0 + (art_group[g].x1 - art_group[g].x0) * shown + dx) : 1e9f;
    state(ST_BLEND, 0);
    for (int l = art_group[g].first; l < art_group[g].first + art_group[g].n; l++) {
        for (int o = art_letter[l][0]; o < art_letter[l][0] + art_letter[l][1]; o++) {
            const int first = art_outline[o][0], n = art_outline[o][1];
            for (int i = 0; i < n; i++) {
                const float *p0 = art_pt[first + (i + n - 1) % n], *p1 = art_pt[first + i], *p2 = art_pt[first + (i + 1) % n];
                float ax = p1[0] - p0[0], ay = p1[1] - p0[1], bx = p2[0] - p1[0], by = p2[1] - p1[1];
                float la = sqrtf(ax * ax + ay * ay), lb = sqrtf(bx * bx + by * by);
                ax /= la, ay /= la, bx /= lb, by /= lb;
                /* away from the letter (it lies on the right of the way round): the mitre of the two sides */
                float k = 1.0f + ax * bx + ay * by;
                if (k < 0.3f)
                    k = 0.3f;
                const float mx = (ay + by) / k * 0.5f, my = (-ax - bx) / k * 0.5f;
                const float x = sx(p1[0] + dx), y = sy(p1[1]);
                in[first + i][0] = x - mx, in[first + i][1] = y - my;
                out[first + i][0] = x + mx, out[first + i][1] = y + my;
            }
            for (int i = 0; i < n; i++) {
                const int a = first + i, b = first + (i + 1) % n;
                quad(out[a][0], out[a][1], z, out[b][0], out[b][1], z, in[b][0], in[b][1], c, in[a][0], in[a][1], c);
            }
        }
        for (int t = art_letter[l][2]; t < art_letter[l][2] + art_letter[l][3]; t++) {
            const unsigned short *k = art_tri[t];
            const vx v[3] = { { in[k[0]][0], in[k[0]][1], c }, { in[k[1]][0], in[k[1]][1], c }, { in[k[2]][0], in[k[2]][1], c } };
            poly(v, 3);
        }
    }
    clip_right = 1e9f;
}

/* the mark's pens: where each one's corners are in art_pen_pt, and its length */
static int pen_first[4];
static float pen_len[4];
static float mark_cx, mark_cy;                  /* the mark's middle: the axis it turns about */

static void pens_init(void)
{
    float x0 = 1e9f, x1 = -1e9f, y0 = 1e9f, y1 = -1e9f;
    int at = 0;
    for (int p = 0; p < 4; p++) {
        pen_first[p] = at;
        pen_len[p] = 0;
        for (int i = 0; i < art_pen_n[p]; i++, at++) {
            const float *q = art_pen_pt[at];
            if (i)
                pen_len[p] += hypotf(q[0] - art_pen_pt[at - 1][0], q[1] - art_pen_pt[at - 1][1]);
            x0 = q[0] < x0 ? q[0] : x0, x1 = q[0] > x1 ? q[0] : x1;
            y0 = q[1] < y0 ? q[1] : y0, y1 = q[1] > y1 ? q[1] : y1;
        }
    }
    mark_cx = (x0 + x1) / 2, mark_cy = (y0 + y1) / 2;
}

/* a point of the mark, lifted z units off the plate and turned by the angle whose cosine and sine are given about
   the mark's upright axis, seen from EYE units in front of the plate: its place on the screen, its depth left */
#define EYE 950.0f
static float turn_c = 1.0f, turn_s = 0.0f;
static float mark_pt(float u, float v, float z, float *x, float *y)
{
    const float du = u - mark_cx, xr = du * turn_c + z * turn_s, zr = -du * turn_s + z * turn_c;
    const float f = EYE / (EYE - zr);
    *x = sx(mark_cx + xr * f), *y = sy(mark_cy + (v - mark_cy) * f);
    return zr;
}

/* the mark at time t: drawn by its pens, at rest, or turning */
static void mark(float t)
{
    const float hw = ART_STROKE * (PLATE_PX / ART_SIZE) * zoom / 2;
    const uint32_t yellow = 0xFF000000u | ART_YELLOW, white = 0xFFFFFFFFu, navy = 0xFF000000u | ART_NAVY;
    state(ST_BLEND, 0);
    if (t >= T_SPIN0 && t < T_LOCK) {
        /* a slab: the lines on its front and on its back, and a line through it at each corner of the outline
           (pen 0's seven corners and pen 1's second); what is behind the plate's plane darker with its depth
           (towards the plate's colour, not by alpha: where lines cross they would add up), the far face first */
        const float u = (t - T_SPIN0) / T_SPIN, lift = 36.0f * sat(u / 0.16f) * sat((1 - u) / 0.16f);
        const float ang = 6.2831853f * inout3(u);
        turn_c = cosf(ang), turn_s = sinf(ang);
        const float reach = (ART_SIZE * 0.27f) + lift;
        for (int pass = 0; pass < 3; pass++) {
            /* pass 0: the face turned away; 1: the lines through the slab; 2: the face turned to the viewer */
            const float side = pass == 1 ? 0 : (pass == 0) == (turn_c >= 0) ? -1.0f : 1.0f;
            for (int p = 0; p < 4; p++)
                for (int i = 0; i < art_pen_n[p]; i++) {
                    const float *a = art_pen_pt[pen_first[p] + i];
                    vx s[2];
                    float za, zb;
                    if (pass == 1) {
                        if (!(p == 0 || (p == 1 && i == 1)))
                            continue;
                        za = mark_pt(a[0], a[1], -lift, &s[0].x, &s[0].y);
                        zb = mark_pt(a[0], a[1], lift, &s[1].x, &s[1].y);
                    } else {
                        za = mark_pt(a[0], a[1], side * lift, &s[0].x, &s[0].y);
                        zb = za;
                        if (i + 1 < art_pen_n[p]) {
                            const float *b = art_pen_pt[pen_first[p] + i + 1];
                            zb = mark_pt(b[0], b[1], side * lift, &s[1].x, &s[1].y);
                        }
                    }
                    s[0].c = mix(navy, yellow, 0.42f + 0.58f * sat(1.0f + za / reach));
                    s[1].c = mix(navy, yellow, 0.42f + 0.58f * sat(1.0f + zb / reach));
                    if (pass == 1 || i + 1 < art_pen_n[p])
                        stroke(s, 2, hw, 0, 0);
                    if (pass != 1)
                        disc(s[0].x, s[0].y, hw, s[0].c);   /* a round joint: the corners' angles change as it turns */
                }
        }
        turn_c = 1.0f, turn_s = 0.0f;
        return;
    }
    /* flat: each pen's line as far as it has come, white where the lock's flash is on it */
    const float fl = t >= T_LOCK ? 1.0f - ph(t, T_LOCK, T_FLASH) : 0.0f;
    const uint32_t c = mix(yellow, white, fl * fl);
    const float w = hw * (1.0f + 0.45f * fl * fl);
    for (int p = 0; p < 4; p++) {
        const float u = ph(t, pen_t[p][0], pen_t[p][1] - pen_t[p][0]);
        const int whole = u >= 1.0f;
        float len = whole ? 1e9f : pen_len[p] * u;
        if (u <= 0.0f)
            continue;
        vx s[STROKE_MAX];
        int n = 0;
        float tipx = 0, tipy = 0;
        for (int i = 0; i < art_pen_n[p]; i++) {
            const float *q = art_pen_pt[pen_first[p] + i];
            float x = q[0], y = q[1];
            if (i) {
                const float *o = art_pen_pt[pen_first[p] + i - 1];
                const float seg = hypotf(q[0] - o[0], q[1] - o[1]);
                if (seg > len)
                    x = o[0] + (q[0] - o[0]) * len / seg, y = o[1] + (q[1] - o[1]) * len / seg;
                len -= seg;
            }
            s[n].x = sx(x), s[n].y = sy(y), s[n].c = c;
            tipx = s[n].x, tipy = s[n].y;
            n++;
            if (len < 0.0f)
                break;
        }
        /* the first two pens start at one corner, each drawn half a line's width back to square it; every other end
           lies on a line already there */
        stroke(s, n, w, p < 2, 0);
        if (!whole)
            disc(tipx, tipy, hw * 1.3f, white);     /* the pen's tip */
    }
}

/* the ring that runs out from the mark at the lock: light added, strongest at its middle radius */
static void ring(float t)
{
    enum { N = 48 };
    const float u = ph(t, T_LOCK, T_RING);
    if (t < T_LOCK || u >= 1.0f)
        return;
    const float r = (40.0f + 330.0f * out2(u)) * (PLATE_PX / ART_SIZE), wd = (26.0f - 14.0f * u) * (PLATE_PX / ART_SIZE);
    const uint32_t c = rgba(0xFFFFFFu, 0.55f * (1 - u) * (1 - u)), z = 0x00FFFFFFu;
    const float cx = sx(mark_cx), cy = sy(mark_cy);
    float px = 1, py = 0;
    state(ST_ADD, 0);
    for (int i = 1; i <= N; i++) {
        const float a = 6.2831853f * (float)i / N, qx = cosf(a), qy = sinf(a);
        quad(cx + px * (r - wd), cy + py * (r - wd), z, cx + qx * (r - wd), cy + qy * (r - wd), z,
             cx + qx * r, cy + qy * r, c, cx + px * r, cy + py * r, c);
        quad(cx + px * r, cy + py * r, c, cx + qx * r, cy + qy * r, c,
             cx + qx * (r + wd), cy + qy * (r + wd), z, cx + px * (r + wd), cy + py * (r + wd), z);
        px = qx, py = qy;
    }
}

/* ---- the lines in the margin ----------------------------------------------------------------------------------------- */

static char info[3][2][24];                     /* [line][name, value] */
static int info_n;

static uint32_t uv16(float u, float v)          /* a sprite corner's texture coordinates: each float's upper half */
{
    return (f2u(u) & 0xFFFF0000u) | (f2u(v) >> 16);
}

static float text_w(float px, const char *s)
{
    float w = 0;
    for (; *s; s++)
        if (*s >= 32 && *s <= 126)
            w += hud_glyph[*s - 32].adv;
    return w * px / HUD_FONT_SIZE;
}

/* s with its right end at x and its baseline at base, px pixels an em */
static void text(float x, float base, float px, const char *s, uint32_t c)
{
    const float k = px / HUD_FONT_SIZE, top = base - HUD_FONT_ASCENT * k;
    x -= text_w(px, s);
    state(ST_TEXT, c);
    for (; *s; s++) {
        if (*s < 32 || *s > 126)
            continue;
        const int g = *s - 32;
        if (hud_glyph[g].w && hud_glyph[g].h) {
            const float x0 = x + hud_glyph[g].xo * k, y0 = top + hud_glyph[g].yo * k;
            const float x1 = x0 + hud_glyph[g].w * k, y1 = y0 + hud_glyph[g].h * k;
            const float u0 = hud_glyph[g].x / (float)HUD_FONT_W, v0 = hud_glyph[g].y / (float)HUD_FONT_H;
            const float u1 = (hud_glyph[g].x + hud_glyph[g].w) / (float)HUD_FONT_W;
            const float v1 = (hud_glyph[g].y + hud_glyph[g].h) / (float)HUD_FONT_H;
            float ax, ay, bx, by, cx, cy, dx, dy;       /* the glyph's corners on the real screen */
            place(x0, y0, &ax, &ay), place(x1, y0, &bx, &by), place(x1, y1, &cx, &cy), place(x0, y1, &dx, &dy);
            const uint32_t w[16] = {
                (7u << 29) | (1u << 28),
                f2u(ax), f2u(ay), f2u(DEPTH), f2u(bx), f2u(by), f2u(DEPTH), f2u(cx), f2u(cy), f2u(DEPTH),
                f2u(dx), f2u(dy), 0, uv16(u0, v0), uv16(u1, v0), uv16(u1, v1),
            };
            put8(w);
            put8(w + 8);
        }
        x += hud_glyph[g].adv * k;
    }
}

/* name over value, right-aligned 26 pixels from the screen's edge, the last value's baseline level with the plate's
   lower edge: beside the plate there are 94 pixels, too few for name and value side by side. On a turned screen the
   room is under the plate: a line each, the values' right ends at the plate's right edge, the names before them */
static void margin(float t)
{
    const float gone = 1.0f - ph(t, T_INFO_OUT0, T_INFO_OUT);
    float widest = 0;
    for (int i = 0; i < info_n; i++)
        widest = text_w(13.0f, info[i][1]) > widest ? text_w(13.0f, info[i][1]) : widest;
    for (int i = 0; i < info_n; i++) {
        const float u = out3(ph(t, T_INFO0 + T_INFO_STEP * (float)i, T_INFO_IN)), a = u * gone;
        if (a <= 0.0f)
            continue;
        if (turn & 1) {
            const float x = view_w / 2 + PLATE_PX / 2 + 16.0f * (1 - u), base = view_h / 2 + PLATE_PX / 2 + 30.0f + 21.0f * (float)i;
            text(x - widest - 9.0f, base, 10.5f, info[i][0], rgba(ART_NAVY, 0.62f * a));
            text(x, base, 13.0f, info[i][1], rgba(ART_NAVY, a));
        } else {
            const float right = view_w - 26.0f, bottom = view_h / 2 + PLATE_PX / 2 - 2.0f;
            const float base = bottom - 34.0f * (float)(info_n - 1 - i), x = right + 16.0f * (1 - u);
            text(x, base - 15.0f, 10.5f, info[i][0], rgba(ART_NAVY, 0.62f * a));
            text(x, base, 13.0f, info[i][1], rgba(ART_NAVY, a));
        }
    }
}

/* the frame at time t, `dark` of it faded to black: its parameters in ta_w, ta_n words */
static void scene(float t, float dark)
{
    ta_n = 0, ta_st = ST_NONE, clip_right = 1e9f;
    const float half = ART_SIZE / 2 * out3(ph(t, T_OPEN0, T_OPEN)) * (1.0f - in3(ph(t, T_SHUT0, T_SHUT)));
    /* the lock's knock: the plate 2 % larger for a moment */
    zoom = 1.0f + (t >= T_LOCK ? 0.02f * expf(-(t - T_LOCK) / 0.07f) : 0.0f);
    state(ST_BLEND, 0);
    /* something in every frame's list, the white ones too: a corner pixel in the background's colour */
    box(0, 0, 2, 2, 0xFFFFFFFFu);
    if (half > 0.0f && t < T_END) {
        const float x0 = sx(0), x1 = sx(ART_SIZE), y0 = sy(ART_SIZE / 2 - half), y1 = sy(ART_SIZE / 2 + half);
        box(x0, y0, x1, y1, 0xFF000000u | ART_NAVY);
        mark(t);
        letters(ART_WORDMARK, 0, 1, out2(ph(t, T_WORD0, T_WORD)));
        letters(ART_SPEC, 0, 1, out2(ph(t, T_SPEC0, T_SPEC)));
        { const float u = 1 - ph(t, T_VR0, T_VR); letters(ART_VR, 0, 1, 1 - u * sqrtf(u)); }
        letters(ART_TWO, TWO_FROM * (1 - out3(ph(t, T_TWO0, T_TWO))), out2(ph(t, T_TWOA0, T_TWOA)), 1);
        ring(t);
        if (half < ART_SIZE / 2) {              /* what is on the plate ends where the plate does */
            state(ST_BLEND, 0);
            box(x0 - 2, sy(0) - 8, view_w, y0, 0xFFFFFFFFu);
            box(x0 - 2, y1, view_w, sy(ART_SIZE) + 8, 0xFFFFFFFFu);
        }
    }
    margin(t);
    if (dark > 0.0f) {
        state(ST_BLEND, 0);
        quad(0, 0, rgba(0, dark), view_w, 0, rgba(0, dark), view_w, view_h, rgba(0, dark), 0, view_h, rgba(0, dark));
    }
    const uint32_t end[8] = { 0 };
    put8(end);
}

/* what the chip is told for these frames, as a game's Kamui tells it: the registers that are read (offsets in the
   block at 0x5F8000), the background plane's polygon (15 words at 0x100 of the 32-bit path: white, far away) and the
   region array's first tile (6 words at 0x400) */
static const struct { uint16_t reg; uint32_t v; } splash_regs[] = {
    { 0x020, 0 },                               /* PARAM_BASE */
    { 0x02C, 0x000400 },                        /* REGION_BASE */
    { 0x074, 0 },                               /* FPU_SHAD_SCALE */
    { 0x078, 0x3F800000 },                      /* FPU_CULL_VAL */
    { 0x07C, 0x0027DF77 },                      /* FPU_PARAM_CFG */
    { 0x088, 0x38D1B717 },                      /* ISP_BACKGND_D: 0.0001 */
    { 0x08C, (1u << 24) | ((0x100u >> 2) << 3) },   /* ISP_BACKGND_T */
    { 0x098, 0x00402001 },                      /* ISP_FEED_CFG: the translucent list in the order sent */
    { 0x0B0, 0 },                               /* FOG_COL_RAM */
    { 0x0B4, 0 },                               /* FOG_COL_VERT */
    { 0x0B8, 0x0000FF07 },                      /* FOG_DENSITY */
    { 0x0E4, 0x00000020 },                      /* TEXT_CONTROL */
    { 0x108, 0 },                               /* PAL_RAM_CTRL */
    { 0x11C, 0x000000FF },                      /* PT_ALPHA_REF */
};
#define SPLASH_BG_AT 0x100u
#define SPLASH_REGION_AT 0x400u
static void splash_object_area(uint32_t bg[15], uint32_t region[6])
{
    const float far = 0.0001f, xy[3][2] = { { 0, 0 }, { 640, 0 }, { 0, 480 } };
    bg[0] = 7u << 29, bg[1] = 0, bg[2] = 0;
    for (int k = 0; k < 3; k++)
        bg[3 + 4 * k] = f2u(xy[k][0]), bg[4 + 4 * k] = f2u(xy[k][1]), bg[5 + 4 * k] = f2u(far), bg[6 + 4 * k] = 0xFFFFFFFFu;
    region[0] = 0x80000000u, region[1] = 0x00100000u, region[2] = 0x00104000u, region[3] = 0x00108000u;
    region[4] = 0x80000000u, region[5] = 0x0010C000u;
}

/* the font as the texture: white with the glyphs' alpha, ARGB4444, row after row */
static void splash_font(uint16_t *t)
{
    size_t o = 0;
    for (size_t i = 0; i + 1 < sizeof hud_font_rle && o < HUD_FONT_W * HUD_FONT_H; i += 2) {
        size_t n = hud_font_rle[i];
        if (o + n > HUD_FONT_W * HUD_FONT_H)
            n = HUD_FONT_W * HUD_FONT_H - o;
        for (size_t k = 0; k < n; k++)
            t[o + k] = (uint16_t)((hud_font_rle[i + 1] >> 4) << 12 | 0x0FFF);
        o += n;
    }
    for (; o < HUD_FONT_W * HUD_FONT_H; o++)
        t[o] = 0x0FFF;
}

/* the core's line: which of Pinedra's cores it is ("vr2", as the other cores' animations name theirs), then its
   own version where the core has one (level 2 on: `ver` its MAJOR, MINOR, PATCH), else its level (a core of
   level 1 writes the GL core's version the shared parts came from: ver 0 there) */
static void splash_info(unsigned level, const unsigned *ver, double mhz)
{
    info_n = 0;
    if (level) {
        snprintf(info[info_n][0], sizeof info[0][0], "core");
        if (ver)
            snprintf(info[info_n++][1], sizeof info[0][1], "vr2 %u.%u.%u", ver[0], ver[1], ver[2]);
        else
            snprintf(info[info_n++][1], sizeof info[0][1], "vr2 level %u", level);
    }
    if (mhz > 0) {
        snprintf(info[info_n][0], sizeof info[0][0], "clock");
        snprintf(info[info_n++][1], sizeof info[0][1], "%.0f MHz", mhz);
    }
    snprintf(info[info_n][0], sizeof info[0][0], "runtime");
    snprintf(info[info_n++][1], sizeof info[0][1], "%s", PND_RUNTIME_VERSION);
}

#ifndef PND_SPLASH_VIEW
/* ---- in the runtime -------------------------------------------------------------------------------------------------- */
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#include "dev.h"
#include "pnd_splash_snd.h"

#define PVR 0xA05F8000u
#define VRAM64 ((uint8_t *)(uintptr_t)0xA4000000u)
#define VRAM32 ((uint8_t *)(uintptr_t)0xA5000000u)
#define SPLASH_MARK "/tmp/pnd_vr2_splash"
#define SETTINGS "/media/fat/pinedra/settings/all.cfg"

int pnd_vr2_on(void);                           /* pnd_vr2.c */
void pnd_vr2_list_init(int slot);
void pnd_vr2_ta(const void *data, uint32_t bytes);
int pnd_vr2_render(int slot, int to_texture);
pnd_dev *pnd_vr2_dev(void);
void pnd_vr2_hold(int on);
void pnd_vr2_wait(void);
uint32_t pnd_vr2_fields(void);

/* a line "name=0" in Pinedra Collection's settings */
static int setting_off(const char *name)
{
    FILE *f = fopen(SETTINGS, "r");
    char line[96];
    const size_t n = strlen(name);
    int off = 0;
    while (f && fgets(line, sizeof line, f))
        if (!strncmp(line, name, n) && line[n] == '=')
            off = atoi(line + n + 1) == 0;
    if (f)
        fclose(f);
    return off;
}

/* PND_SPLASH=0: never; 1: at every start; otherwise at the first start after a core load, unless the settings say no */
static int wanted(void)
{
    const char *e = getenv("PND_SPLASH");
    if (getenv("PND_SPLASH_AT"))
        return 1;
    if (e && e[0] == '0')
        return 0;
    if (e && e[0] == '1')
        return 1;
    if (setting_off("splash"))
        return 0;
    struct stat st;
    if (stat("/tmp/CORENAME", &st) != 0)
        return 0;
    char now[48], seen[48] = "";
    snprintf(now, sizeof now, "%lld.%09ld", (long long)st.st_mtim.tv_sec, (long)st.st_mtim.tv_nsec);
    FILE *f = fopen(SPLASH_MARK, "r");
    if (f) {
        if (!fgets(seen, sizeof seen, f))
            seen[0] = 0;
        fclose(f);
    }
    if (!strcmp(now, seen))
        return 0;
    f = fopen(SPLASH_MARK, "w");
    if (f) {
        fputs(now, f);
        fclose(f);
    }
    return 1;
}

/* the sound: the recording's samples up to `upto` of the animation's (48 kHz), unpacked and written to the audio
   device, both channels alike, at `gain`; a gap of more than a quarter second (a frame that took long) is left out,
   not played late */
static int snd_fd = -1;
static uint32_t snd_at;                         /* the animation's sample written next */
static int snd_pred = SND_PRED, snd_index = SND_INDEX;

static int16_t snd_next(void)                   /* sample snd_at, which becomes the next */
{
    static const int16_t step[89] = {
        7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107,
        118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876,
        963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
        5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086,
        29794, 32767 };
    static const int8_t move[8] = { -1, -1, -1, -1, 2, 4, 6, 8 };
    const uint32_t k = snd_at++ - SND_FIRST;    /* (before the recording's first sample, and after its last: silence) */
    if (k >= SND_SAMPLES)
        return 0;
    const unsigned code = snd_data[k >> 1] >> (k & 1 ? 4 : 0) & 15;
    const int s = step[snd_index];
    int d = s >> 3;
    if (code & 4)
        d += s;
    if (code & 2)
        d += s >> 1;
    if (code & 1)
        d += s >> 2;
    snd_pred += code & 8 ? -d : d;
    snd_pred = snd_pred < -32768 ? -32768 : snd_pred > 32767 ? 32767 : snd_pred;
    snd_index += move[code & 7];
    snd_index = snd_index < 0 ? 0 : snd_index > 88 ? 88 : snd_index;
    return (int16_t)snd_pred;
}

static void snd_feed(uint32_t upto, float gain)
{
    int16_t out[512 * 2];
    if (snd_fd < 0)
        return;
    while (upto > snd_at + 12000)
        snd_next();
    while (snd_at < upto) {
        int n = 0;
        for (; n < 512 && snd_at < upto; n++)
            out[2 * n] = out[2 * n + 1] = (int16_t)((float)snd_next() * gain);
        const uint8_t *p = (const uint8_t *)out;
        for (size_t left = (size_t)n * 4; left;) {
            const ssize_t w = write(snd_fd, p, left);
            if (w < 0 && errno == EINTR)
                continue;
            if (w <= 0)
                return;
            p += w, left -= (size_t)w;
        }
    }
}

static void snd_open(void)
{
    const char *e = getenv("PND_SPLASH_SOUND"), *s = getenv("PND_SOUND");
    if ((e && e[0] == '0') || (s && s[0] == '0') || (!e && setting_off("splash_sound")))
        return;
    snd_fd = open("/dev/MrAudio", O_WRONLY | O_CLOEXEC);
    if (snd_fd < 0)
        return;
    /* a period of silence first: a core that has played nothing since it was loaded skips to the first write it sees */
    static const int16_t silence[512 * 2];
    if (write(snd_fd, silence, sizeof silence) < 0)
        close(snd_fd), snd_fd = -1;
}

static double now_s(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + (double)t.tv_nsec / 1e9;
}

/* the animation, if this start is to have it; 1 when it played */
int pnd_splash(void)
{
    if (!wanted() || !pnd_vr2_on())
        return 0;
    pnd_dev *dv = pnd_vr2_dev();
    if (!dv)
        return 0;
    if (getenv("PND_SPLASH_TURN"))
        pnd_splash_turn(atoi(getenv("PND_SPLASH_TURN")));
    volatile uint32_t *const reg = (volatile uint32_t *)(uintptr_t)PVR;
    volatile uint32_t *const ctrl = dev_ptr(dv, PND_CTRL);
    unsigned ver[3];
    const int own = dev_vr2_level(dv) >= 2 && dev_core_release(dv, ver);
    splash_info(dev_vr2_level(dv), own ? ver : 0, ctrl[0x8C / 4] == 0x4B4C4343u && (ctrl[0x88 / 4] & 0xFFFFFu)
                                                      ? (ctrl[0x88 / 4] & 0xFFFFFu) * 50.0 / 65536.0 : 0.0);
    pens_init();

    /* what is borrowed, kept: the registers, the object area's words in the 32-bit path and where pnd_vr2.c copies
       them in the texture memory (its first 4 KB), the font's place */
    static uint32_t keep_reg[sizeof splash_regs / sizeof splash_regs[0]], keep_bg[15], keep_region[6];
    static uint8_t keep_low[0x1000], keep_tex[SPLASH_TEX_BYTES];
    uint32_t bg[15], region[6];
    for (unsigned i = 0; i < sizeof splash_regs / sizeof splash_regs[0]; i++) {
        keep_reg[i] = reg[splash_regs[i].reg / 4];
        reg[splash_regs[i].reg / 4] = splash_regs[i].v;
    }
    memcpy(keep_bg, VRAM32 + SPLASH_BG_AT, sizeof keep_bg);
    memcpy(keep_region, VRAM32 + SPLASH_REGION_AT, sizeof keep_region);
    memcpy(keep_low, VRAM64, sizeof keep_low);
    memcpy(keep_tex, VRAM64 + SPLASH_TEX, sizeof keep_tex);
    splash_object_area(bg, region);
    memcpy(VRAM32 + SPLASH_BG_AT, bg, sizeof bg);
    memcpy(VRAM32 + SPLASH_REGION_AT, region, sizeof region);
    {
        static uint16_t font[HUD_FONT_W * HUD_FONT_H];
        splash_font(font);
        memcpy(VRAM64 + SPLASH_TEX, font, sizeof font);
    }

    const char *still = getenv("PND_SPLASH_AT");
    pnd_vr2_hold(1);
    if (!still)
        snd_open();
    uint32_t inpos = UINT32_MAX;
    dev_input_pressed(dv, &inpos);
    const double t0 = now_s();
    float skip_t = -1;
    unsigned frames = 0;
    for (;;) {
        float t = (float)(now_s() - t0);
        if (skip_t < 0 && dev_input_pressed(dv, &inpos))
            skip_t = t;
        float dark = ph(t, T_END, T_BLACK), quiet = 1.0f;
        if (skip_t >= 0) {
            const float u = ph(t, skip_t, SKIP_S);
            dark = dark > u ? dark : u;
            quiet = 1.0f - u;
        }
        int last = dark >= 1.0f;
        if (still)                              /* one moment, held */
            last = t >= 3.0f || skip_t >= 0, t = (float)atof(still), dark = ph(t, T_END, T_BLACK);
        scene(t, dark);
        const uint32_t field = pnd_vr2_fields();
        pnd_vr2_list_init((int)(frames & 1));
        pnd_vr2_ta(ta_w, ta_n * 4);
        pnd_vr2_render((int)(frames & 1), 0);
        frames++;
        snd_feed((uint32_t)((t + 0.1f) * 48000.0f), 0.8f * quiet);
        pnd_vr2_wait();                         /* the core has drawn it: the font and the registers may be read no longer */
        if (last)
            break;
        /* and the screen has taken a field since it was sent: a frame for each */
        for (const double w0 = now_s(); pnd_vr2_fields() == field && now_s() - w0 < 0.025;)
            usleep(300);
    }
    if (snd_fd >= 0)
        close(snd_fd), snd_fd = -1;
    pnd_vr2_hold(0);

    for (unsigned i = 0; i < sizeof splash_regs / sizeof splash_regs[0]; i++)
        reg[splash_regs[i].reg / 4] = keep_reg[i];
    memcpy(VRAM32 + SPLASH_BG_AT, keep_bg, sizeof keep_bg);
    memcpy(VRAM32 + SPLASH_REGION_AT, keep_region, sizeof keep_region);
    memcpy(VRAM64, keep_low, sizeof keep_low);
    memcpy(VRAM64 + SPLASH_TEX, keep_tex, sizeof keep_tex);
    if (getenv("PND_STATS"))
        fprintf(stderr, "pnd_splash: the start animation, %u frames in %.2f s%s%s\n", frames, now_s() - t0,
                skip_t >= 0 ? " (ended by a button)" : "", snd_at ? "" : ", no sound");
    return 1;
}
#endif
