#!/usr/bin/env python3
"""port_check.py - the original beside the C, in a decomp's native port (doc/DECOMP.md, section 6.3).

Run in the root of a decomp made with dc-decomp-kickoff that has its port (port/runtime, tools/10-port); pnd_check.c
lies beside this file and says what the check does. This puts it in:

    port/runtime/pnd_check.c         the check itself (copied)
    tools/10-port/native_build.py    gen.c gets two more tables beside the dispatch table: what each entry is (the
                                     game's C, no C, the runtime's, a stub) and what its C returns
    port/runtime/sh4.c               a call the interpreter makes to a function with host code asks pnd_check_decide:
                                     the host's function as before, the original interpreted, or a check (a fork: the
                                     child calls the C, the parent interprets the original and compares). FSCA, FIPR,
                                     FTRV, FSRRA and FMAC through sa_numeric, as the C's are: the interpreter had them
                                     in double precision, a last bit off the console's
    tools/10-port/native_build.py    sa_numeric built with SA_NUMERIC_CONSOLE. The port links its default build, which
                                     is not the console's bits (against the decomp's simulator's model, tools/sim/
                                     sh4fpu.py, on random values: FIPR 285 of 300 equal, FTRV 111 of 200, FSRRA 136 of
                                     300, FSCA rounded to nearest instead of toward zero); the console build is that
                                     model bit for bit (300 of 300, 200 of 200, 300 of 300, 300 of 300). With it a
                                     difference between the original and the C is the C's
    port/runtime/hw.c                a check's child takes no interrupts
    port/runtime/runner.c            with PORT_CHECK set the game's main is interpreted; the report at the end

Then build as the port's README says and run with PORT_CHECK=N (pnd_check.c's header has the other variables). Without
PORT_CHECK the port runs as before.
"""
import pathlib
import shutil
import sys

here = pathlib.Path(__file__).resolve().parent
if not pathlib.Path("port/runtime/sh4.c").exists():
    sys.exit("port_check.py: run it in a decomp's root (no port/runtime/sh4.c here)")
if pathlib.Path("port/runtime/pnd_check.c").exists() and "--again" not in sys.argv:
    sys.exit("port_check.py: port/runtime/pnd_check.c is there already (--again copies it anew and patches nothing)")
shutil.copy(here / "pnd_check.c", "port/runtime/pnd_check.c")
if "--again" in sys.argv:
    print("port_check.py: pnd_check.c copied")
    sys.exit(0)


def patch(path, pairs):
    p = pathlib.Path(path)
    s = p.read_text()
    for old, new in pairs:
        if s.count(old) != 1:
            sys.exit("port_check.py: %s: expected once, found %d times:\n%s" % (path, s.count(old), old[:200]))
        s = s.replace(old, new)
    p.write_text(s)


# --- the build: what each table entry is and what it returns ---
patch("tools/10-port/native_build.py", [
    ("""        f.write('};\\nconst unsigned port_table_size = %d;\\n' % len(table))
""", """        f.write('};\\nconst unsigned port_table_size = %d;\\n' % len(table))
        # Pinedra (local, port_check.py): what each entry is (0 the game's C, 1 no C: interpreted, 2 the runtime's,
        # 3 a stub) and what its C returns (pnd_return_kinds)
        rk = pnd_return_kinds()
        f.write('const unsigned char port_table_kind[] = {%s};\\n' % ', '.join(
            str(2 if n in runtime_defined else 1 if n in interp_fns else 3 if n in stub_fns else 0) for _, n in table))
        f.write('const unsigned char port_table_ret[] = {%s};\\n' % ', '.join(str(rk.get(n, 0x83)) for _, n in table))
"""),
    ("""def game_sources(only):
""", """def pnd_return_kinds():
    \"\"\"Pinedra (local, port_check.py): what each function's C returns, from its definition's first line: 0 nothing, 1 a
    word (an integer of 32 bits, a pointer), 2 a float, 4 a byte, 5 two bytes; a type this does not know is left out
    (3, not compared). 0x80 is added where the interpreter cannot hand the C its arguments (sh4.c's host call passes
    four words in registers, four from the stack and eight floats): a struct by value, a type not known, more than
    eight words or eight floats. Such a function is never checked and always interpreted\"\"\"
    out = {}
    d = os.environ['PORT_SRC']
    head = re.compile(r'^(?:static\\s+|extern\\s+)?((?:(?:unsigned|signed|const|volatile|struct|enum)\\s+)*\\w+)((?:\\s*\\*)*)\\s*'
                      r'(\\w+)\\s*\\(([^;{}]*)\\)\\s*\\{', re.M)
    word = {'int', 'long', 'unsigned', 'signed', 'unsigned int', 'signed int', 'unsigned long', 'signed long', 'Sint32',
            'Uint32', 'Int', 'Bool', 'Sint', 'Uint', 'size_t', 'u32', 's32'}
    byte = {'char', 'unsigned char', 'signed char', 'Sint8', 'Uint8', 'u8', 's8'}
    half = {'short', 'unsigned short', 'signed short', 'Sint16', 'Uint16', 'u16', 's16'}
    for fn in sorted(os.listdir(d)):
        if not fn.endswith('.c'):
            continue
        for m in head.finditer(open(os.path.join(d, fn), errors='replace').read()):
            t, stars, name = ' '.join(m.group(1).replace('const ', '').replace('volatile ', '').split()), m.group(2), m.group(3)
            if name in out:
                continue
            if stars.strip():
                k = 1
            elif t == 'void':
                k = 0
            elif t in ('float', 'double', 'Float', 'Float32'):
                k = 2
            elif t in word or t.startswith('enum '):
                k = 1
            elif t in byte:
                k = 4
            elif t in half:
                k = 5
            else:
                k = 3
            words = floats = odd = 0
            for a in m.group(4).split(','):
                a = ' '.join(a.replace('const ', '').replace('volatile ', '').split())
                if a in ('', 'void'):
                    continue
                if '*' in a or '(' in a or '[' in a:
                    words += 1
                    continue
                ty = ' '.join(a.split()[:-1]) if len(a.split()) > 1 else a       # without the parameter's name
                if ty in ('float', 'double', 'Float', 'Float32'):
                    floats += 1
                elif ty in word or ty in byte or ty in half or ty.startswith('enum '):
                    words += 1
                else:
                    odd += 1
            out[name] = k | (0x80 if odd or words > 8 or floats > 8 else 0)
    return out


def game_sources(only):
"""),
])

# --- the float library's console build ---
patch("tools/10-port/native_build.py", [
    ("""HOST_FLAGS = ['-std=gnu11', '-O2', '-g', '-Wall', '-fno-pie', '-fno-pic', '-I' + os.path.join(ROOT, 'port', 'runtime'),
""", """HOST_FLAGS = ['-std=gnu11', '-O2', '-g', '-Wall', '-fno-pie', '-fno-pic', '-I' + os.path.join(ROOT, 'port', 'runtime'),
              '-DSA_NUMERIC_CONSOLE',      # Pinedra (local, port_check.py): sa_numeric's console build, the SH-4's own bits
"""),
])

# --- the interpreter: the console's float approximations, what it touches, the three ways of a call ---
patch("port/runtime/sh4.c", [
    ("""        if (k == 7) { float x = FR(n); SETF(n, x > 0 ? 1.0 / (double)sqrtf(x) : 1e300); return; }
        if (k == 0xf && (n & 1) == 0) {
            double a = 2.0 * 3.14159265358979323846 * (double)(c.fpul & 0xFFFF) / 65536.0;
            SETF(n, sin(a)); SETF(n + 1, cos(a)); return;
        }
        if (k == 0xe) {
            int vn = (n >> 2) * 4, vm = (n & 3) * 4, i; double s = 0;
            for (i = 0; i < 4; i++) s += (double)FR(vm + i) * (double)FR(vn + i);
            SETF(vn + 3, s); return;
        }
        if (k == 0xf && (n & 3) == 1) {
            int vn = (n >> 2) * 4, i, j; double v[4];
            for (i = 0; i < 4; i++) v[i] = FR(vn + i);
            for (i = 0; i < 4; i++) { double s = 0; for (j = 0; j < 4; j++) s += (double)bf(c.xf[i + 4 * j]) * v[j]; SETF(vn + i, s); }
            return;
        }
""", """        /* Pinedra (local, port_check.py): FSRRA, FSCA, FIPR and FTRV with the console's bits, through sa_numeric as the
           C's are (shim.c); they were double precision here. FIPR FVm,FVn is sa_fipr(FVn, FVm) */
        if (k == 7) { c.fr[n] = fb(sa_fsrra(FR(n))); return; }
        if (k == 0xf && (n & 1) == 0) { float sc[2]; sa_fsca(c.fpul, sc); c.fr[n] = fb(sc[0]); c.fr[n + 1] = fb(sc[1]); return; }
        if (k == 0xe) {
            int vn = (n >> 2) * 4, vm = (n & 3) * 4; float a[4], b[4];
            memcpy(a, &c.fr[vn], sizeof a); memcpy(b, &c.fr[vm], sizeof b);
            c.fr[vn + 3] = fb(sa_fipr(a, b)); return;
        }
        if (k == 0xf && (n & 3) == 1) {
            int vn = (n >> 2) * 4; float m[16], v[4], o[4];
            memcpy(m, c.xf, sizeof m); memcpy(v, &c.fr[vn], sizeof v);
            sa_ftrv(m, v, o);
            memcpy(&c.fr[vn], o, sizeof o); return;
        }
"""),
    ("""        if (lo4 == 0xe) { SETF(n, (double)FR(0) * (double)b + (double)a); return; }
""", """        if (lo4 == 0xe) { c.fr[n] = fb(sa_fmac(FR(0), b, a)); return; }   /* Pinedra (local, port_check.py): the console's FMAC */
"""),
    ("""#include "interp.h"
""", """#include "interp.h"
#include "play_math.h"                           /* Pinedra (local, port_check.py): sa_numeric */
"""),
    ("""static inline u32 rd(u32 a, int sz)
{
""", """extern unsigned long pnd_check_touch;            /* Pinedra (local, port_check.py): accesses outside RAM and the stack (pnd_check.c) */
static inline void touch(u32 a) { u32 p = a & 0x1FFFFFFFu; if (!((p >= 0x0C000000u && p < 0x0D000000u) || (a >= 0x20000000u && a < 0x20800000u))) pnd_check_touch++; }
static inline u32 rd(u32 a, int sz)
{
    touch(a);
"""),
    ("""static inline void wr(u32 a, int sz, u32 v)
{
""", """static inline void wr(u32 a, int sz, u32 v)
{
    touch(a);
"""),
    # the registers that act: the build's list for the C (native_build.py) has one address more than the interpreter's,
    # the sound driver's ready word, whose reads hw.c paces so that nlsndInit's wait lasts as on the console.
    # Interpreted, nlsndInit read the bare memory 4 million times, gave up and the game stopped in its error loop
    ("""    return (p >= 0x005F6800u && p < 0x005F9000u) || (p >= 0x00710000u && p < 0x00710010u);
""", """    return (p >= 0x005F6800u && p < 0x005F9000u) || (p >= 0x00710000u && p < 0x00710010u) || p == 0x0080005Cu;   /* Pinedra (local, port_check.py): the last one, as the build's list has it */
"""),
    # the port's own memory: a runtime function hands the game a pointer into it (the pad's state from pdGetPeripheral),
    # and with the game's code interpreted it is the interpreter that reads there. Unmapped addresses read as zeros
    # before: the game never saw a button
    ("""    const void *p = GA(a); if (!p) p = page0;
""", """    const void *p = GA(a); if (!p && HOSTMEM(a)) p = (const void *)(uintptr_t)a; if (!p) p = page0;   /* Pinedra (local, port_check.py) */
"""),
    ("""    void *p = GA(a); if (!p) p = page0;
""", """    void *p = GA(a); if (!p && HOSTMEM(a)) p = (void *)(uintptr_t)a; if (!p) p = page0;   /* Pinedra (local, port_check.py) */
"""),
    ("""static unsigned char page0[16];                 /* guest address 0 (the boot ROM): reads 0, writes land here */
""", """static unsigned char page0[16];                 /* guest address 0 (the boot ROM): reads 0, writes land here */
/* Pinedra (local, port_check.py): the port's own program and data (linked at 0x60000000, native_build.py): what a runtime
   function hands back a pointer to, and the address of a C function that C code stored in the game's memory */
extern char _end[];
#define HOSTMEM(a) ((a) >= 0x60000000u && (a) < (u32)(uintptr_t)_end)
"""),
    ("""/* a taken branch; kind: 0 branch, 1 call (jsr/bsr), 2 jump (jmp/braf), 3 return */
static void go(u32 target, int kind)
{
""", """/* Pinedra (local, port_check.py): the original beside the C (pnd_check.c) */
int pnd_check_decide(u32 target, u32 from);
int pnd_check_fork(u32 target);
void pnd_check_child_done(u32 r0, u32 fr0, const float *xf) __attribute__((noreturn));
void pnd_check_compare(int handle, u32 r0, u32 fr0, const float *xf, u32 sp);
void pnd_check_abandon(int handle);
static void check_call(u32 target, const void *fn, int flags);

/* a taken branch; kind: 0 branch, 1 call (jsr/bsr), 2 jump (jmp/braf), 3 return */
static void go(u32 target, int kind)
{
"""),
    ("""        if (fn && !(flags & 1)) { host_call(fn, flags); c.pc = c.pr; return; }
""", """        if (fn && !(flags & 1)) {
            int how = pnd_check_decide(target, c.pc);        /* Pinedra (local, port_check.py): 0 the host's, 1 interpreted, 2 checked */
            if (how == 2) { check_call(target, fn, flags); c.pc = c.pr; return; }
            if (how == 0) { host_call(fn, flags); c.pc = c.pr; return; }
        }
        /* Pinedra (local, port_check.py): a call through a pointer that C code stored: the C function's own address */
        if (!fn && HOSTMEM(target)) { pnd_check_touch++; host_call((const void *)(uintptr_t)target, 0); c.pc = c.pr; return; }
"""),
    ("""/* Runs the guest function at addr with the SH-4 calling convention: r4-r7 and fr4-fr11 for the first arguments, the rest on the stack.
""", """/* Pinedra (local, port_check.py): one call both ways. The child (a fork with its own copy of RAM) calls the C and leaves
   what it did; this process interprets the original from here, as a nested run that ends when the function returns, and
   compares (pnd_check.c). The game goes on from the original's state. */
extern struct pnd_check_regs { u32 r[16], fr[16], xf[16], pr, fpscr, fpul, mach, macl, gbr; } pnd_check_regs;
static void check_call(u32 target, const void *fn, int flags)
{
    memcpy(pnd_check_regs.r, c.r, sizeof c.r); memcpy(pnd_check_regs.fr, c.fr, sizeof c.fr); memcpy(pnd_check_regs.xf, c.xf, sizeof c.xf);
    pnd_check_regs.pr = c.pr; pnd_check_regs.fpscr = get_fpscr(); pnd_check_regs.fpul = c.fpul;
    pnd_check_regs.mach = c.mach; pnd_check_regs.macl = c.macl; pnd_check_regs.gbr = c.gbr;
    int h = pnd_check_fork(target);
    if (h == 0) {
        host_call(fn, flags);
        pnd_check_child_done(c.r[0], c.fr[0], (const float *)c.xf);
    }
    u32 back = c.pr, sp = c.r[15];
    unsigned long left = 20000000ul, held = 2000000ul;  /* instructions of its own: before the check is given up (a function
                                                        that never returns: the main loop), and before interrupts are let
                                                        in (until then they wait, so that a short function is compared
                                                        whenever it is called; one that waits for an interrupt gets it) */
    c.pr = SENTINEL; c.pc = target;
    depth++;
    while (c.pc != SENTINEL) {
        if ((++safe_n & 255) == 0) {
            if (held < 256) interp_safe_point(); else held -= 256;
            if (h > 0 && (left -= 256) < 256) { pnd_check_abandon(h); h = -1; }
        }
        step(0);
    }
    depth--;
    c.pr = back;
    if (h > 0) pnd_check_compare(h, c.r[0], c.fr[0], (const float *)c.xf, sp);
}

/* Runs the guest function at addr with the SH-4 calling convention: r4-r7 and fr4-fr11 for the first arguments, the rest on the stack.
"""),
])

# --- a check's child takes no interrupts ---
patch("port/runtime/hw.c", [
    ("""void hw_deliver(void)
{
    if (in_interrupt || port_host_depth)
        return;
""", """extern int pnd_check_child;                  /* Pinedra (local, port_check.py): a check's child (pnd_check.c) */
void hw_deliver(void)
{
    if (in_interrupt || port_host_depth || pnd_check_child)
        return;
"""),
])

# --- the runner: main interpreted, the report ---
patch("port/runtime/runner.c", [
    ("""    call_console(GAME_MAIN, 0);                   /* what the start code calls: main, or the game's own main loop */
""", """    pnd_check_init();                             /* Pinedra (local, port_check.py): PORT_CHECK (pnd_check.c) */
    if (pnd_check_on)                             /* the game's main as the original's bytes: every call below it is seen */
        interp_call(GAME_MAIN, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0);
    else
    call_console(GAME_MAIN, 0);                   /* what the start code calls: main, or the game's own main loop */
"""),
    ("""static void game_main(void)
{
""", """extern int pnd_check_on;                          /* Pinedra (local, port_check.py) */
void pnd_check_init(void);
void pnd_check_report(void);

static void game_main(void)
{
"""),
    ("""static void report_unimplemented(void)
{
""", """void pnd_check_report(void);
static void report_unimplemented(void)
{
    pnd_check_report();                           /* Pinedra (local, port_check.py) */
"""),
])
print("port_check.py: pnd_check.c copied; native_build.py, sh4.c, hw.c and runner.c patched")
