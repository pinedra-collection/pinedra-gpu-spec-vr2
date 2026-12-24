/* machine.h: the machine a port is built for, in numbers. tools/10-port/native_build.py passes the values of port/port.conf
   (RAM_SIZE = ... becomes -DPORT_RAM_SIZE=...u, MACHINE = naomi becomes -DPORT_NAOMI=1); what it does not pass is the
   Dreamcast's, the machine this runtime was written for. Everything that depends on a size takes it from here.

   PORT_RAM_SIZE      system RAM at 0x0C000000 (a power of two): 16 MB, a NAOMI 32 MB
   PORT_VRAM_SIZE     texture memory, each path's window: 8 MB, a NAOMI 16 MB
   PORT_ARAM_SIZE     sound RAM at 0x00800000: 2 MB, a NAOMI 8 MB
   PORT_IMAGE_BASE    where the program's image is loaded (the cached mirror, 0x8C......)
   PORT_ENTRY         a program that is run from its own entry point in the interpreter (a NAOMI game: the ROM header's
                      entry); 0 for a port whose start code the runner stands in for (runner.c game_main)
   PORT_VBR           the vector base the machine's system software leaves (a NAOMI BIOS: 0x0C000000, its own vectors)
   PORT_INTERP_STACK  the stack of a call into the interpreter made from host code with no interpreted caller */
#ifndef PORT_MACHINE_H
#define PORT_MACHINE_H

#ifndef PORT_RAM_SIZE
#define PORT_RAM_SIZE 0x01000000u
#endif
#ifndef PORT_VRAM_SIZE
#define PORT_VRAM_SIZE 0x00800000u
#endif
#ifndef PORT_ARAM_SIZE
#define PORT_ARAM_SIZE 0x00200000u
#endif
#ifndef PORT_IMAGE_BASE
#define PORT_IMAGE_BASE 0x8C010000u
#endif
#ifndef PORT_ENTRY
#define PORT_ENTRY 0u
#endif
#ifndef PORT_VBR
#define PORT_VBR 0x8C000000u
#endif
#ifndef PORT_INTERP_STACK
#define PORT_INTERP_STACK 0x0CFEFF00u
#endif

#define PORT_RAM 0x0C000000u
#define PORT_RAM_MASK (PORT_RAM_SIZE - 1u)
#define PORT_VRAM_MASK (PORT_VRAM_SIZE - 1u)
#define PORT_ARAM_MASK (PORT_ARAM_SIZE - 1u)

/* a RAM address of any mirror as the cached mirror's (where the dispatch table's keys and the host's pointers are) */
#define PORT_CANON(a) (0x8C000000u | ((a) & PORT_RAM_MASK))

/* a 32-bit path offset of texture memory as the 64-bit path's: the two 4 MB banks interleave every 32 bits. A NAOMI's
   16 MB is two such 8 MB halves: bit 23 passes through and the bank bit stays 22 (as Flycast's pvr_map32 has it) */
#define PORT_VRAM_MAP32(a) (((a) & 3u) | (((a) & 0x3FFFFCu) << 1) | (((a) & 0x400000u) ? 4u : 0u) | ((a) & (PORT_VRAM_MASK & ~0x7FFFFFu)))

#endif
