/* pnd_hud.c - Pinedra (2026-12-15): the runtime's statistics overlay, in the look of the GL driver's (driver/src/hud.c,
   its font: DejaVu Sans Bold, hud_font.h): the frame rate, the frame's time, the game thread's CPU time for it, the
   core's time for it (the VR2 core; none on x86), and a graph of the last frames' times. The PowerVR draws it: a
   translucent list of sprites added to each frame's lists at its STARTRENDER (pvr.c), after the game's own, nearer than
   anything of the game's (the translucent list is sorted by depth), the depth test off. The game's state is untouched.
   Off unless PND_HUD is odd (1: the statistics), or Pinedra Collection's Performance overlay is on
   (/media/fat/pinedra/settings/all.cfg: overlay=1 or 2), as the GL driver's; Alt + Print Screen turns it on and off, as
   the GL driver's (the core's input ring, read with a position of its own: the game still gets every key).
   The font's texture, 256 x 256 ARGB4444 (128 KB), goes into texture memory at GAME_HUD_TEX (game.h: a place this game
   leaves free) once, and only if that place is all zero; a checksum of it is checked every few seconds, and the overlay
   stops for good if anything else wrote there. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "port.h"
#include "game.h"
#include "hud_font.h"

#ifdef GAME_HUD_TEX
#define VRAM64 ((uint8_t *)(uintptr_t)0xA4000000u)
#define TEX_BYTES (HUD_FONT_W * HUD_FONT_H * 2)
#define SOLID 252                               /* the font texture's solid block: texels 252..255 both ways */
#define HIST 64                                 /* the graph's frames */
#define EVERY 15                                /* the figures change every so many frames */
#define WHITE 0xFFFFFFFFu
#define FAINT 0xB0FFFFFFu
#define YELLOW 0xFFFEF100u                      /* the brand's yellow (assets/branding/palette.json) */
#define PANEL 0xA00A0A0Au                       /* Collection's #0A0A0A at 63 % */

void pvr_ta_write32(const uint32_t *w);         /* pvr.c */
double pnd_vr2_core_ms(void) __attribute__((weak));   /* pnd_vr2.c: the core's time for its last frame, < 0 none */
int pnd_vr2_keys(uint32_t *pos, uint32_t *keys, int max) __attribute__((weak));   /* pnd_vr2.c: the key events */

static int mode = -1, broken, have_tex;
static uint32_t tex_sum;
static unsigned long n_frames;
static float hist[HIST], hist_cpu[HIST];      /* the last frames' times and the game thread's CPU times, ms */
static int hist_n, hist_at;
static double last_t, last_cpu, acc_ms, acc_cpu, acc_gpu;
static int acc_n, acc_gpu_n;
static float show_fps, show_ms, show_cpu, show_gpu = -1;

static int hud_mode(void)
{
    if (mode < 0) {
        const char *e = getenv("PND_HUD");
        int m = 0;
        if (e)
            m = atoi(e) & 1;
        else {
            FILE *f = fopen("/media/fat/pinedra/settings/all.cfg", "r");
            char line[96];
            while (f && fgets(line, sizeof line, f))
                if (!strncmp(line, "overlay=", 8))
                    m = atoi(line + 8) == 1 || atoi(line + 8) == 2;
            if (f)
                fclose(f);
        }
        mode = m;
    }
    return mode;
}

static uint32_t area_sum(void)
{
    const uint32_t *w = (const uint32_t *)(const void *)(VRAM64 + GAME_HUD_TEX);
    uint32_t s = 0;
    for (int i = 0; i < TEX_BYTES / 4; i++)
        s = s * 31 + w[i];
    return s;
}

/* the font's texture, of the glyph table's run-length pairs (as hud.c's font_texture), white with the glyphs' alpha */
static void upload(void)
{
    const uint32_t *w = (const uint32_t *)(const void *)(VRAM64 + GAME_HUD_TEX);
    for (int i = 0; i < TEX_BYTES / 4; i++)
        if (w[i]) {
            fprintf(stderr, "pnd_hud: texture memory at %06X is in use: no overlay\n", GAME_HUD_TEX);
            broken = 1;
            return;
        }
    uint8_t *px = malloc(HUD_FONT_W * HUD_FONT_H);
    if (!px) {
        broken = 1;
        return;
    }
    size_t o = 0;
    for (size_t i = 0; i + 1 < sizeof hud_font_rle && o < HUD_FONT_W * HUD_FONT_H; i += 2) {
        size_t n = hud_font_rle[i];
        if (o + n > HUD_FONT_W * HUD_FONT_H)
            n = HUD_FONT_W * HUD_FONT_H - o;
        memset(px + o, hud_font_rle[i + 1], n);
        o += n;
    }
    for (int y = SOLID; y < HUD_FONT_H; y++)
        memset(px + y * HUD_FONT_W + SOLID, 255, HUD_FONT_W - SOLID);
    uint16_t *t = (uint16_t *)(void *)(VRAM64 + GAME_HUD_TEX);
    for (int i = 0; i < HUD_FONT_W * HUD_FONT_H; i++)
        t[i] = (uint16_t)((px[i] >> 4) << 12 | 0x0FFF);
    free(px);
    tex_sum = area_sum();
    have_tex = 1;
    fprintf(stderr, "pnd_hud: the statistics overlay (its font at %06X in texture memory)\n", GAME_HUD_TEX);
}

static uint32_t f2u(float f)
{
    uint32_t u;
    memcpy(&u, &f, 4);
    return u;
}

static uint32_t uv16(float u, float v)          /* a sprite corner's texture coordinates: each float's upper half */
{
    return (f2u(u) & 0xFFFF0000u) | (f2u(v) >> 16);
}

/* a sprite's global parameter: translucent list, the depth test off, no depth write, blended by its alpha; textured
   (the font, bilinear, modulated with alpha) or a flat colour */
static void header(int textured, uint32_t argb)
{
    uint32_t w[8];
    w[0] = (5u << 29) | (2u << 24) | (1u << 23) | (textured ? (1u << 3) | 1u : 0);
    w[1] = (7u << 29) | (1u << 26) | (textured ? (1u << 25) | (1u << 22) : 0);
    w[2] = (4u << 29) | (5u << 26) | (2u << 22) | (1u << 20) | (textured ? (1u << 13) | (3u << 6) | (5u << 3) | 5u : 0);
    w[3] = textured ? (2u << 27) | (1u << 26) | (GAME_HUD_TEX >> 3) : 0;
    w[4] = argb;
    w[5] = w[6] = w[7] = 0;
    pvr_ta_write32(w);
}

/* a sprite from (x0, y0) to (x1, y1) on the 640 x 480 screen, its texture from (u0, v0) to (u1, v1), nearest of all */
static void sprite(float x0, float y0, float x1, float y1, float u0, float v0, float u1, float v1)
{
    const float z = 10000.0f;
    uint32_t w[16] = {
        (7u << 29) | (1u << 28),
        f2u(x0), f2u(y0), f2u(z), f2u(x1), f2u(y0), f2u(z), f2u(x1), f2u(y1), f2u(z),
        f2u(x0), f2u(y1), 0, uv16(u0, v0), uv16(u1, v0), uv16(u1, v1),
    };
    pvr_ta_write32(w);
    pvr_ta_write32(w + 8);
}

static void box(float x0, float y0, float x1, float y1)
{
    sprite(x0, y0, x1, y1, 0, 0, 0, 0);
}

/* text from the pen at its baseline, s the size against the font's 28 pixels an em; the pen after it */
static float text(float x, float base, float s, const char *t)
{
    const float y = base - HUD_FONT_ASCENT * s;
    for (; *t; t++) {
        int c = (unsigned char)*t;
        if (c < 32 || c > 126)
            continue;
        const int g = c - 32;
        if (hud_glyph[g].w && hud_glyph[g].h)
            sprite(x + hud_glyph[g].xo * s, y + hud_glyph[g].yo * s, x + (hud_glyph[g].xo + hud_glyph[g].w) * s,
                   y + (hud_glyph[g].yo + hud_glyph[g].h) * s, hud_glyph[g].x / (float)HUD_FONT_W,
                   hud_glyph[g].y / (float)HUD_FONT_H, (hud_glyph[g].x + hud_glyph[g].w) / (float)HUD_FONT_W,
                   (hud_glyph[g].y + hud_glyph[g].h) / (float)HUD_FONT_H);
        x += hud_glyph[g].adv * s;
    }
    return x;
}

static float width(float s, const char *t)
{
    float x = 0;
    for (; *t; t++)
        if (*t >= 32 && *t <= 126)
            x += hud_glyph[*t - 32].adv * s;
    return x;
}

/* the graph's range, as the GL driver's (hud.c): the 5th to the 95th percentile of the frames' times, at least GRAPH_MS
   from bottom to top around their middle, not under 0 */
#define GRAPH_MS 23.4f
static void graph_range(float *plo, float *phi)
{
    float v[HIST];
    int n = hist_n;
    for (int i = 0; i < n; i++)
        v[i] = hist[i];
    for (int i = 1; i < n; i++)                 /* insertion sort: 64 at most */
        for (int j = i; j > 0 && v[j] < v[j - 1]; j--) {
            float t = v[j];
            v[j] = v[j - 1], v[j - 1] = t;
        }
    float lo = v[n / 20], hi = v[n - 1 - n / 20];
    if (hi - lo < GRAPH_MS) {
        float mid = (lo + hi) / 2;
        lo = mid - GRAPH_MS / 2, hi = mid + GRAPH_MS / 2;
    }
    if (lo < 0)
        hi -= lo, lo = 0;
    *plo = lo, *phi = hi;
}

/* a line through the last frames' values (the oldest at the left), th thick, as spans from one value to the next */
static void graph_line(const float *v, float gx, float gw, float gy0, float gh, float lo, float hi, float th)
{
    const float bw = gw / HIST, scale = gh / (hi - lo);
    float prev = -1;
    for (int i = 0; i < hist_n; i++) {
        float y = gy0 + gh - (v[(hist_at - hist_n + i + HIST) % HIST] - lo) * scale;
        y = y < gy0 ? gy0 : y > gy0 + gh ? gy0 + gh : y;
        const float top = prev < 0 ? y : prev < y ? prev : y, bot = prev < 0 ? y : prev > y ? prev : y;
        const float bx = gx + (HIST - hist_n + i) * bw;
        box(bx, top - th / 2, bx + bw, bot + th / 2);
        prev = y;
    }
}

/* the panel at the screen's top right, 12 pixels in, as the GL driver's: the frame rate (two decimals) in white, the
   frame's time beside it, the game thread's CPU time and the core's under them, and the graph: the frames' times in
   yellow, the CPU's under them as a fainter white line, a faint line at the screen's frame (16.7 ms) */
static void draw(void)
{
    char a[32], b[48];
    const float w = 184, h = 70, x0 = 640 - 12 - w, y0 = 12;
    header(0, PANEL);
    box(x0, y0, x0 + w, y0 + h);
    header(1, WHITE);
    snprintf(a, sizeof a, "%.2f", show_fps);
    float x = text(x0 + 9, y0 + 26, 0.78f, a);
    snprintf(b, sizeof b, "%.1f ms", show_ms);
    text(x0 + w - 8 - width(0.46f, b), y0 + 26, 0.46f, b);
    header(1, FAINT);
    text(x + 3, y0 + 26, 0.42f, "fps");
    if (show_gpu >= 0)
        snprintf(b, sizeof b, "CPU %.1f   GPU %.1f ms", show_cpu, show_gpu);
    else
        snprintf(b, sizeof b, "CPU %.1f ms", show_cpu);
    text(x0 + 9, y0 + 43, 0.42f, b);
    if (hist_n < 2)
        goto end;
    float lo, hi;
    graph_range(&lo, &hi);
    const float gx = x0 + 9, gw = w - 17, gy0 = y0 + 48, gh = h - 52;
    const float frame_y = gy0 + gh - (16.667f - lo) * gh / (hi - lo);
    if (frame_y > gy0 && frame_y < gy0 + gh) {
        header(0, 0x50FFFFFFu);
        box(gx, frame_y - 0.5f, gx + gw, frame_y + 0.5f);
    }
    header(0, 0x70FFFFFFu);
    graph_line(hist_cpu, gx, gw, gy0, gh, lo, hi, 1.2f);
    header(0, YELLOW);
    graph_line(hist, gx, gw, gy0, gh, lo, hi, 1.6f);
end:
    {
        const uint32_t end[8] = { 0 };
        pvr_ta_write32(end);
    }
}

/* Alt + Print Screen (or the SysRq code a keyboard of its own sends for it, set 2's 0x84; Print Screen itself is E0 7C)
   turns the statistics on or off, as the GL driver's hud_keys: the key events since the last frame */
static uint32_t key_pos = UINT32_MAX;
static int alt_l, alt_r;
static void hud_keys(void)
{
    uint32_t k[64];
    int n = pnd_vr2_keys ? pnd_vr2_keys(&key_pos, k, 64) : 0;
    for (int i = 0; i < n; i++) {
        const unsigned code = k[i] & 0xFF, e0 = k[i] >> 8 & 1, down = k[i] >> 9 & 1;
        if (code == 0x11)
            *(e0 ? &alt_r : &alt_l) = (int)down;
        else if (down && (alt_l || alt_r) && ((e0 && code == 0x7C) || (!e0 && code == 0x84))) {
            mode = hud_mode() ? 0 : 1;
            hist_n = hist_at = 0, last_t = 0, acc_n = acc_gpu_n = 0, acc_ms = acc_cpu = acc_gpu = 0, show_ms = 0;
        }
    }
}

/* pvr.c, at each STARTRENDER of a frame to the screen, before its lists go to the renderer (the game thread) */
void pnd_hud_frame(void)
{
    hud_keys();
    if (broken || hud_mode() <= 0)
        return;
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    const double t = ts.tv_sec * 1e3 + ts.tv_nsec / 1e6;
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &ts);
    const double c = ts.tv_sec * 1e3 + ts.tv_nsec / 1e6;
    if (last_t > 0) {
        const double ms = t - last_t;
        hist[hist_at] = (float)ms;
        hist_cpu[hist_at] = (float)(c - last_cpu);
        hist_at = (hist_at + 1) % HIST;
        if (hist_n < HIST)
            hist_n++;
        acc_ms += ms, acc_cpu += c - last_cpu, acc_n++;
        const double g = pnd_vr2_core_ms ? pnd_vr2_core_ms() : -1;
        if (g >= 0)
            acc_gpu += g, acc_gpu_n++;
        if (acc_n >= EVERY) {
            show_ms = (float)(acc_ms / acc_n);
            show_fps = show_ms > 0 ? 1000.0f / show_ms : 0;
            show_cpu = (float)(acc_cpu / acc_n);
            show_gpu = acc_gpu_n ? (float)(acc_gpu / acc_gpu_n) : -1;
            acc_ms = acc_cpu = acc_gpu = 0, acc_n = acc_gpu_n = 0;
        }
    }
    last_t = t, last_cpu = c;
    if (!have_tex) {
        upload();
        if (broken)
            return;
    }
    if (++n_frames % 240 == 0 && area_sum() != tex_sum) {
        have_tex = 0;
        upload();                               /* cleared by the game (all zero): the font again; else the overlay stops */
        if (broken) {
            fprintf(stderr, "pnd_hud: something wrote over the overlay's font at %06X: the overlay stops\n", GAME_HUD_TEX);
            return;
        }
    }
    if (acc_n == 0 && show_ms == 0)
        return;                                 /* nothing measured yet */
    draw();
}
#else
void pnd_hud_frame(void) {}
#endif
