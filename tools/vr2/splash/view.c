/* view.c - the start animation's frames on a desk: pnd_splash.c's scene (tools/vr2/port_kit/port/runtime) with a
   plain drawing of its own parameters, to look at the motion without a MiSTer, and the same frames as files the
   model and the core's bench draw (tools/vr2/tadump.py's format).

       view OUT [--fps N] [--at T,T,...] [--dump] [--level N] [--core A.B.C] [--mhz F] [--turn 90|180|270]

   OUT/fNNNN.ppm: every frame at N a second (60), or the frames at the times given; with --dump OUT/tadump_K.bin
   beside each (K the frame's number, or its time in milliseconds with --at): parameters, registers, 8 MB of texture
   memory with the font, the background plane and the region array's first tile. view.sh builds and runs it and makes
   a film of the pictures with the recording.

   The drawing here is not the core's: pixel centres on a grid of 1/256 pixel, colours in floats, no depth. It shows shapes, motion and timing; what the core draws is the model's picture of the dump
   (view.sh --model), to the bit. */
#define PND_SPLASH_VIEW
#include "pnd_splash.c"

#define W 640
#define H 480
static float fb[H][W][3];
static uint16_t font_px[HUD_FONT_W * HUD_FONT_H];

static void blend(int x, int y, float r, float g, float b, float a, int add)
{
    float *p = fb[y][x];
    if (add)
        p[0] += r * a, p[1] += g * a, p[2] += b * a;
    else
        p[0] += (r - p[0]) * a, p[1] += (g - p[1]) * a, p[2] += (b - p[2]) * a;
    for (int k = 0; k < 3; k++)
        p[k] = p[k] > 1 ? 1 : p[k];
}

typedef struct { float x, y, u, v; float c[4]; } rv;    /* c: a, r, g, b */

/* corners on a grid of 1/256 pixel, so that two triangles with a common side give every pixel centre on it to one
   of them: the upper or left one's */
static int64_t edge(const int64_t a[2], const int64_t b[2], int64_t x, int64_t y)
{
    return (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]);
}

static int owns(const int64_t a[2], const int64_t b[2])    /* a pixel centre exactly on the side from a to b is the triangle's */
{
    return b[1] < a[1] || (b[1] == a[1] && b[0] > a[0]);
}

static void tri(const rv *a, const rv *b, const rv *c, int add, int textured)
{
    int64_t p[3][2] = { { llroundf(a->x * 256), llroundf(a->y * 256) }, { llroundf(b->x * 256), llroundf(b->y * 256) },
                        { llroundf(c->x * 256), llroundf(c->y * 256) } };
    int64_t area = edge(p[0], p[1], p[2][0], p[2][1]);
    if (area == 0)
        return;
    if (area < 0) {
        const rv *t = b;
        b = c, c = t, area = -area;
        int64_t q0 = p[1][0], q1 = p[1][1];
        p[1][0] = p[2][0], p[1][1] = p[2][1], p[2][0] = q0, p[2][1] = q1;
    }
    float x0 = fminf(a->x, fminf(b->x, c->x)), x1 = fmaxf(a->x, fmaxf(b->x, c->x));
    float y0 = fminf(a->y, fminf(b->y, c->y)), y1 = fmaxf(a->y, fmaxf(b->y, c->y));
    int ix0 = (int)floorf(x0), ix1 = (int)ceilf(x1) + 1, iy0 = (int)floorf(y0), iy1 = (int)ceilf(y1) + 1;
    ix0 = ix0 < 0 ? 0 : ix0, iy0 = iy0 < 0 ? 0 : iy0, ix1 = ix1 > W ? W : ix1, iy1 = iy1 > H ? H : iy1;
    const int o0 = owns(p[1], p[2]), o1 = owns(p[2], p[0]), o2 = owns(p[0], p[1]);
    for (int y = iy0; y < iy1; y++)
        for (int x = ix0; x < ix1; x++) {
            const int64_t px = x * 256 + 128, py = y * 256 + 128;
            const int64_t w0 = edge(p[1], p[2], px, py), w1 = edge(p[2], p[0], px, py), w2 = edge(p[0], p[1], px, py);
            if (w0 < 0 || w1 < 0 || w2 < 0 || (w0 == 0 && !o0) || (w1 == 0 && !o1) || (w2 == 0 && !o2))
                continue;
            const float l0 = (float)w0 / (float)area, l1 = (float)w1 / (float)area, l2 = (float)w2 / (float)area;
            float col[4];
            for (int k = 0; k < 4; k++)
                col[k] = a->c[k] * l0 + b->c[k] * l1 + c->c[k] * l2;
            if (textured) {                     /* the font's alpha, between its texels */
                float u = (a->u * l0 + b->u * l1 + c->u * l2) * HUD_FONT_W - 0.5f;
                float v = (a->v * l0 + b->v * l1 + c->v * l2) * HUD_FONT_H - 0.5f;
                int iu = (int)floorf(u), iv = (int)floorf(v);
                float fu = u - iu, fv = v - iv, al = 0;
                for (int k = 0; k < 4; k++) {
                    int tu = iu + (k & 1), tv = iv + (k >> 1);
                    tu = tu < 0 ? 0 : tu > HUD_FONT_W - 1 ? HUD_FONT_W - 1 : tu;
                    tv = tv < 0 ? 0 : tv > HUD_FONT_H - 1 ? HUD_FONT_H - 1 : tv;
                    al += (font_px[tv * HUD_FONT_W + tu] >> 12) / 15.0f * (k & 1 ? fu : 1 - fu) * (k >> 1 ? fv : 1 - fv);
                }
                col[0] *= al;
            }
            blend(x, y, col[1], col[2], col[3], col[0], add);
        }
}

static void colour(uint32_t argb, float c[4])
{
    c[0] = (argb >> 24) / 255.0f, c[1] = (argb >> 16 & 255) / 255.0f, c[2] = (argb >> 8 & 255) / 255.0f, c[3] = (argb & 255) / 255.0f;
}

static float u2f(uint32_t u)
{
    float f;
    memcpy(&f, &u, 4);
    return f;
}

/* the parameters scene() wrote, drawn: polygon headers, their strips, the font's sprites */
static void draw(void)
{
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++)
            fb[y][x][0] = fb[y][x][1] = fb[y][x][2] = 1.0f;
    int add = 0, sprite = 0, have = 0;
    float sc[4] = { 0 };
    rv s[2];
    for (uint32_t i = 0; i + 8 <= ta_n; i += 8) {
        const uint32_t *w = ta_w + i;
        const unsigned kind = w[0] >> 29;
        if (kind == 4 || kind == 5) {
            sprite = kind == 5;
            add = (w[2] >> 26 & 7) == 1;
            colour(w[4], sc);
            have = 0;
        } else if (kind == 7 && sprite) {
            rv q[4];
            const uint32_t *v = w;
            const float xy[4][2] = { { u2f(v[1]), u2f(v[2]) }, { u2f(v[4]), u2f(v[5]) }, { u2f(v[7]), u2f(v[8]) }, { u2f(v[10]), u2f(v[11]) } };
            const uint32_t uv[3] = { v[13], v[14], v[15] };
            for (int k = 0; k < 4; k++) {
                q[k].x = xy[k][0], q[k].y = xy[k][1];
                memcpy(q[k].c, sc, sizeof sc);
            }
            for (int k = 0; k < 3; k++)
                q[k].u = u2f(uv[k] & 0xFFFF0000u), q[k].v = u2f(uv[k] << 16);
            q[3].u = q[0].u, q[3].v = q[2].v;
            tri(&q[0], &q[1], &q[2], add, 1);
            tri(&q[0], &q[2], &q[3], add, 1);
            i += 8;
        } else if (kind == 7) {
            rv n = { u2f(w[1]), u2f(w[2]), 0, 0, { 0 } };
            colour(w[6], n.c);
            if (have >= 2)
                tri(&s[0], &s[1], &n, add, 0);
            s[0] = s[1], s[1] = n;
            have = w[0] >> 28 & 1 ? 0 : have + 1;
        }
    }
}

static void put32(uint8_t *vram, uint32_t a, const uint32_t *w, int n)     /* words through the 32-bit path */
{
    for (int k = 0; k < n; k++, a += 4)
        memcpy(vram + ((a & 3) | ((a & 0x3FFFFCu) << 1) | (a & 0x400000u ? 4 : 0)), &w[k], 4);
}

static void dump(const char *dir, unsigned number)
{
    static uint8_t regs[0x2000], vram[0x800000];
    uint32_t bg[15], region[6];
    memset(regs, 0, sizeof regs);
    for (unsigned i = 0; i < sizeof splash_regs / sizeof splash_regs[0]; i++)
        memcpy(regs + splash_regs[i].reg, &splash_regs[i].v, 4);
    memset(vram, 0, sizeof vram);
    splash_object_area(bg, region);
    put32(vram, SPLASH_BG_AT, bg, 15);
    put32(vram, SPLASH_REGION_AT, region, 6);
    memcpy(vram + SPLASH_TEX, font_px, sizeof font_px);
    char name[600];
    snprintf(name, sizeof name, "%s/tadump_%u.bin", dir, number);
    FILE *f = fopen(name, "wb");
    if (!f)
        return;
    const uint32_t hdr[8] = { 0x44525650, 1, number, ta_n * 4, sizeof regs, sizeof vram, 0, 0 };
    fwrite(hdr, 4, 8, f);
    fwrite(ta_w, 4, ta_n, f);
    fwrite(regs, 1, sizeof regs, f);
    fwrite(vram, 1, sizeof vram, f);
    fclose(f);
}

int main(int argc, char **argv)
{
    const char *out = argc > 1 ? argv[1] : ".", *at = 0;
    int fps = 60, dumps = 0;
    unsigned level = 1;
    unsigned ver[3] = { 0, 0, 0 };
    int have_ver = 0;
    double mhz = 133.3;
    for (int i = 2; i < argc; i++) {
        if (!strcmp(argv[i], "--fps") && i + 1 < argc)
            fps = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--at") && i + 1 < argc)
            at = argv[++i];
        else if (!strcmp(argv[i], "--dump"))
            dumps = 1;
        else if (!strcmp(argv[i], "--level") && i + 1 < argc)
            level = (unsigned)atoi(argv[++i]);
        else if (!strcmp(argv[i], "--mhz") && i + 1 < argc)
            mhz = atof(argv[++i]);
        else if (!strcmp(argv[i], "--core") && i + 1 < argc)
            have_ver = sscanf(argv[++i], "%u.%u.%u", &ver[0], &ver[1], &ver[2]) == 3;
        else if (!strcmp(argv[i], "--turn") && i + 1 < argc)
            pnd_splash_turn(atoi(argv[++i]));
    }
    splash_info(level, have_ver ? ver : 0, mhz);
    pens_init();
    splash_font(font_px);
    unsigned n = 0, most = 0;
    for (;; n++) {
        float t;
        if (at) {
            if (!*at)
                break;
            t = (float)atof(at);
            at = strchr(at, ',') ? strchr(at, ',') + 1 : "";
        } else {
            t = (float)n / (float)fps;
            if (t >= T_END + T_BLACK + 0.001f)
                break;
        }
        scene(t, ph(t, T_END, T_BLACK));
        most = ta_n > most ? ta_n : most;
        draw();
        const unsigned number = at ? (unsigned)(t * 1000.0f + 0.5f) : n;
        char name[600];
        snprintf(name, sizeof name, "%s/f%04u.ppm", out, number);
        FILE *f = fopen(name, "wb");
        if (!f) {
            perror(name);
            return 1;
        }
        fprintf(f, "P6\n%d %d\n255\n", W, H);
        for (int y = 0; y < H; y++)
            for (int x = 0; x < W; x++)
                for (int k = 0; k < 3; k++)
                    fputc((int)(fb[y][x][k] * 255.0f + 0.5f), f);
        fclose(f);
        if (dumps)
            dump(out, number);
    }
    fprintf(stderr, "%u frames, at most %u parameters (%u KB) a frame\n", n, most / 8, most * 4 / 1024);
    return 0;
}
