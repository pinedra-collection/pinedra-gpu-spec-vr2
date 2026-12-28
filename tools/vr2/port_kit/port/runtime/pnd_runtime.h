/* pnd_runtime.h - Pinedra: the runtime's side of a SPEC VR2 core as a whole (the port kit of the Pinedra GPU SPEC VR2
   repository, tools/vr2/port_kit): its version, which the start animation shows beside the core's, and the animation's
   call. The version counts with the kit's files: a port that takes a newer copy of them shows the newer number. */
#ifndef PND_RUNTIME_H
#define PND_RUNTIME_H

#define PND_RUNTIME_VERSION "0.1.6"

/* pnd_splash.c: the start animation, if this start is to have one (PND_SPLASH, PND_SPLASH_SOUND); 1 when it played.
   Called once, with the machine's memory mapped and before the game's code runs. */
int pnd_splash(void);
/* ... for a title whose picture is drawn turned (a monitor that stands turned), said before pnd_splash(): 90 a quarter
   clockwise (the picture's top at the screen's right edge), 270 the other way, 180 upside down, 0 upright.
   PND_SPLASH_TURN=degrees wins over it. */
void pnd_splash_turn(int degrees);

/* pnd_osd.c: a game's own lines in MiSTer's OSD (core 0.3.0, doc/PORTING.md chapter 11). An option's choice now,
   counted from 0, and whether an action was chosen since the call before; -1 where no such line was put (an older
   core, a start without the lines). */
int pnd_osd_value(const char *name);
int pnd_osd_pressed(const char *name);

#endif
