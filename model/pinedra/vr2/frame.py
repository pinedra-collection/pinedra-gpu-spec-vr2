"""What a port hands over a frame (doc/VR2_VARIANT.md, section 1): three lists of screen-space triangles,
each with an index into a table of PowerVR2 states, and the frame's background, fog and palette.

The codes are the PowerVR2's (the ISP's depth compare modes, the TSP's blend factors, shading modes, fog
modes, clamp and flip bits) as the ports' renderer holds them."""

from dataclasses import dataclass, field

OPAQUE, PUNCH, TRANS = range(3)

# depth compare (the ISP's, the same codes as Pinedra's compare, SPEC §9.10.4)
NEVER, LESS, EQUAL, LEQUAL, GREATER, NOTEQUAL, GEQUAL, ALWAYS = range(8)
# blend factors: OTHER is the destination's colour for the source factor and the source's for the destination's
ZERO, ONE, OTHER, INV_OTHER, SRC_ALPHA, INV_SRC_ALPHA, DST_ALPHA, INV_DST_ALPHA = range(8)
DECAL, MODULATE, DECAL_ALPHA, MODULATE_ALPHA = range(4)
FOG_TABLE, FOG_VERTEX, FOG_NONE, FOG_TABLE2 = range(4)
# uv_mode bits
CLAMP_V, CLAMP_U, FLIP_V, FLIP_U = 1, 2, 4, 8
# texel formats
ARGB1555, RGB565, ARGB4444, PAL4, PAL8 = 0, 1, 2, 5, 6


@dataclass(frozen=True)
class Vertex:
    x: float            # pixels
    y: float
    rhw: float          # 1/w: bigger is nearer
    u: float            # texture coordinates, 1.0 = the texture's width / height
    v: float
    base: int           # ARGB
    offset: int         # ARGB, its rgb added after texturing


@dataclass(frozen=True)
class State:
    depth: int          # compare mode (opaque list; punch-through and translucent compare GEQUAL)
    zwrite: int
    src: int
    dst: int
    shading: int
    use_alpha: int      # 0: the vertex colours' alpha taken as 255
    tex_alpha: int      # 0: the texels' alpha taken as 255
    bilinear: int
    offset: int
    flat: int           # the colours of the triangle's last vertex
    fog: int
    uv_mode: int
    mip_d: int
    cull: int           # 0 none, 1 tiny ones, 2 also counter-clockwise, 3 also clockwise
    tex: int            # index into Frame.textures, -1 none
    palette: int        # the palette entry a paletted texture's index 0 reads


@dataclass
class Texture:
    width: int
    height: int
    fmt: int
    levels: list        # bytes of each level, rows top to bottom; a byte a texel for PAL4 and PAL8, two otherwise


@dataclass
class Frame:
    lists: list         # [opaque, punch-through, translucent]: each a list of (state index, (Vertex, Vertex, Vertex))
    states: list
    textures: list
    background: tuple   # three Vertex: its plane's corners (top left, top right, bottom left)
    fog_table: tuple    # 128 values in steps of 1/255
    fog_color: int      # ARGB
    fog_density: float
    palette: tuple      # 1024 ARGB words
    width: int = 640
    height: int = 480
