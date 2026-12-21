/* Pinedra's local stand-in for the SDL 3 calls Crazy Taxi's port runtime makes (platform.c, sound.c), for a headless
   32-bit ARM build without SDL: threads, mutexes and clocks; the gamepad and keyboard from the Pinedra core's input
   ring, the sound to MiSTer's audio device; no window (sdl_shim.c) */
#ifndef PND_SDL_SHIM_H
#define PND_SDL_SHIM_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
typedef uint8_t Uint8; typedef uint16_t Uint16; typedef int16_t Sint16; typedef uint32_t Uint32; typedef uint64_t Uint64;
typedef struct SDL_Window SDL_Window;
typedef struct SDL_GLContextState *SDL_GLContext;
typedef struct SDL_Gamepad SDL_Gamepad;
typedef struct SDL_AudioStream SDL_AudioStream;
typedef struct SDL_Mutex SDL_Mutex;
typedef struct SDL_Thread SDL_Thread;
typedef Uint32 SDL_JoystickID, SDL_PropertiesID, SDL_AudioDeviceID;
#define SDLCALL
enum { SDL_EVENT_QUIT = 0x100, SDL_EVENT_KEY_DOWN = 0x300 };
enum { SDL_SCANCODE_A = 4, SDL_SCANCODE_C = 6, SDL_SCANCODE_S = 22, SDL_SCANCODE_V = 25, SDL_SCANCODE_X = 27, SDL_SCANCODE_Z = 29,
       SDL_SCANCODE_RETURN = 40, SDL_SCANCODE_F12 = 69, SDL_SCANCODE_RIGHT = 79, SDL_SCANCODE_LEFT = 80, SDL_SCANCODE_DOWN = 81,
       SDL_SCANCODE_UP = 82,
       SDL_SCANCODE_5 = 34, SDL_SCANCODE_9 = 38, SDL_SCANCODE_F2 = 59 };   /* (a NAOMI cabinet's coin, service, test: platform.c) */
typedef struct { Uint32 type; Uint32 reserved; Uint64 timestamp; Uint32 windowID, which, scancode; } SDL_KeyboardEvent;
typedef union { Uint32 type; SDL_KeyboardEvent key; Uint8 padding[128]; } SDL_Event;
#define SDL_INIT_AUDIO 0x10u
#define SDL_INIT_VIDEO 0x20u
#define SDL_INIT_GAMEPAD 0x2000u
typedef enum { SDL_GL_DEPTH_SIZE = 6, SDL_GL_CONTEXT_MAJOR_VERSION = 17, SDL_GL_CONTEXT_MINOR_VERSION, SDL_GL_CONTEXT_PROFILE_MASK = 21 } SDL_GLAttr;
#define SDL_GL_CONTEXT_PROFILE_CORE 1
#define SDL_WINDOW_OPENGL 0x2ull
#define SDL_WINDOW_RESIZABLE 0x20ull
typedef Uint32 SDL_AudioFormat;
#define SDL_AUDIO_S16 0x8010u
typedef struct { SDL_AudioFormat format; int channels; int freq; } SDL_AudioSpec;
#define SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK ((SDL_AudioDeviceID)0xFFFFFFFFu)
typedef enum { SDL_GAMEPAD_BUTTON_SOUTH, SDL_GAMEPAD_BUTTON_EAST, SDL_GAMEPAD_BUTTON_WEST, SDL_GAMEPAD_BUTTON_NORTH,
               SDL_GAMEPAD_BUTTON_BACK, SDL_GAMEPAD_BUTTON_GUIDE, SDL_GAMEPAD_BUTTON_START, SDL_GAMEPAD_BUTTON_LEFT_STICK,
               SDL_GAMEPAD_BUTTON_RIGHT_STICK, SDL_GAMEPAD_BUTTON_LEFT_SHOULDER, SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER,
               SDL_GAMEPAD_BUTTON_DPAD_UP, SDL_GAMEPAD_BUTTON_DPAD_DOWN, SDL_GAMEPAD_BUTTON_DPAD_LEFT,
               SDL_GAMEPAD_BUTTON_DPAD_RIGHT } SDL_GamepadButton;
typedef enum { SDL_GAMEPAD_AXIS_LEFTX, SDL_GAMEPAD_AXIS_LEFTY, SDL_GAMEPAD_AXIS_RIGHTX, SDL_GAMEPAD_AXIS_RIGHTY,
               SDL_GAMEPAD_AXIS_LEFT_TRIGGER, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER } SDL_GamepadAxis;
#define SDL_PROP_GAMEPAD_CAP_RUMBLE_BOOLEAN "SDL.joystick.cap.rumble"
typedef int (*SDL_ThreadFunction)(void *data);
bool SDL_Init(Uint32 flags);
const char *SDL_GetError(void);
bool SDL_GL_SetAttribute(SDL_GLAttr attr, int value);
SDL_Window *SDL_CreateWindow(const char *title, int w, int h, Uint64 flags);
SDL_GLContext SDL_GL_CreateContext(SDL_Window *window);
bool SDL_GL_SetSwapInterval(int interval);
bool SDL_GL_SwapWindow(SDL_Window *window);
bool SDL_GetWindowSizeInPixels(SDL_Window *window, int *w, int *h);
SDL_AudioStream *SDL_OpenAudioDeviceStream(SDL_AudioDeviceID devid, const SDL_AudioSpec *spec, void *callback, void *userdata);
bool SDL_ResumeAudioStreamDevice(SDL_AudioStream *stream);
bool SDL_PutAudioStreamData(SDL_AudioStream *stream, const void *buf, int len);
Uint64 SDL_GetTicksNS(void);
void SDL_DelayNS(Uint64 ns);
bool SDL_PollEvent(SDL_Event *event);
const bool *SDL_GetKeyboardState(int *numkeys);
SDL_JoystickID *SDL_GetGamepads(int *count);
SDL_Gamepad *SDL_OpenGamepad(SDL_JoystickID id);
void SDL_free(void *mem);
bool SDL_GetGamepadButton(SDL_Gamepad *gamepad, SDL_GamepadButton button);
Sint16 SDL_GetGamepadAxis(SDL_Gamepad *gamepad, SDL_GamepadAxis axis);
SDL_PropertiesID SDL_GetGamepadProperties(SDL_Gamepad *gamepad);
bool SDL_GetBooleanProperty(SDL_PropertiesID props, const char *name, bool default_value);
bool SDL_RumbleGamepad(SDL_Gamepad *gamepad, Uint16 low, Uint16 high, Uint32 ms);
SDL_Mutex *SDL_CreateMutex(void);
void SDL_LockMutex(SDL_Mutex *mutex);
void SDL_UnlockMutex(SDL_Mutex *mutex);
SDL_Thread *SDL_CreateThreadRuntime(SDL_ThreadFunction fn, const char *name, void *data, void *begin, void *end);
#define SDL_CreateThread(fn, name, data) SDL_CreateThreadRuntime((fn), (name), (data), 0, 0)
#endif
