// tile_renderer.sv - Renders one binned frame from DDR (doc/CORE.md formats):
// the first end-to-end path of the core, untextured.
//
// The lanes hold two tiles (address bit 9 picks the buffer); tiles take
// the buffers in turn. For every tile of the frame descriptor's tile table
// that has records:
//   start  once the first record is in and the tile before the last one has
//          left the other buffer: the tile takes that buffer with a new
//          generation, so every entry reads as the start value until it is
//          written (tile_pixel_lane). A color clear of the whole tile with a
//          full color mask (SPEC §4.3) needs no load, and under the
//          descriptor's discard bit (SPEC §4.3, D18) no tile loads; such a
//          tile starts with the fresh tile (depth 0xFFFFFF, stencil 0, color
//          0) merged with that clear if it is one. Otherwise the pipeline
//          drains and the tile's framebuffer rows are loaded into the two
//          pixel lanes (every sample takes the pixel). While the tile still
//          holds its start value everywhere (no triangle and no sweep yet), a
//          clear of the whole tile is merged into that start value too: a
//          color clear followed by a depth clear sweeps nothing
//   walk   the tile's record list: the record reader (rec_fetch.sv, a DDR master
//          of its own) reads the lists and records ahead into a FIFO, and the
//          state snapshots of the records that change state into another; a
//          triangle record's words are streamed from it into record_prep, a
//          group of three words a clock, then the walker and the stepper are
//          loaded; a clear record drains the pipeline and runs a
//          read-modify-write sweep over the scissor rectangle through the
//          lanes' direct ports (unless it merges into the start value, as
//          above); a record with a different state snapshot takes it beside
//          its own groups and writes it into the next of the four state slots
//          once that slot (the oldest) is free
//   end    nothing waits: the next tile's records follow the last one, and
//          the pixels carry their buffer
//   resolve once a finished tile's last pixel is written and the write
//          engine is free, its entries are read between the lanes' pixels,
//          two samples averaged (or sample 0), into a FIFO that a write
//          engine of its own (a third DDR master) empties a row burst at a
//          time
// then the fence, after the last write-out. At a frame's start every entry
// of both buffers is marked unwritten (1,024 clocks beside the first
// tile's reads), so a frame takes up to 1,023 tiles per buffer.
//
// Pixel path per lane (lane = x parity): quad_planes -> persp_divide ->
// fog_alpha -> sync_fifo -> tile_pixel_lane. The pipeline between the stepper
// and the FIFO is not stallable; credits (pixels issued minus pixels taken
// from the FIFO) stall the walker and the stepper before the FIFO can fill.
// Texturing (rtl/texture/tex_unit.sv) sits between the dividers and
// fog_alpha; every quad row passes it (untextured rows take an empty pass),
// so pixels stay in submission order. Its cache fills use a second DDR port.
// The stepper emits every row once with both stages' s, t (the dividers carry
// four texture coordinates since 2026-11-18; a two-stage row was emitted twice
// before); a pixel takes one credit.
//
// Early depth rejection (SPEC §9.10.8, EZ): rtl/tile/depth_copy.sv mirrors the
// lanes' depth, each pixel's deepest sample, and the walker leaves a quad whose
// four pixels all fail the depth test against it with mask 0, as one outside
// an edge, before the stepper and the texture unit spend clocks on it. Only
// for LESS and LEQUAL with the stencil test off or keeping on both failures,
// and not for the rest of a tile once a record's depth function could raise
// the depth (the copy lags the pixels in flight; every write it misses must
// only lower it). A record does not start while a direct write (tile load,
// clear) is on its way into the copy.

module tile_renderer #(
    parameter bit EZ = 1'b1                 // early depth rejection
) (
    input  logic        clk,
    input  logic        clk_2x,             // twice clk, edge on edge (used with PND_TEX_DP: tex_cache.sv)
    input  logic        rst,
    input  logic        start,
    input  logic [31:0] desc_addr,          // byte address of the frame descriptor
    output logic        busy,
    output logic        done,               // one pulse after the fence

    output logic        ddr_rd,
    output logic        ddr_we,
    output logic [28:0] ddr_addr,           // 64-bit word address
    output logic [7:0]  ddr_burstcnt,
    output logic [63:0] ddr_din,
    output logic [7:0]  ddr_be,
    input  logic        ddr_busy,
    // the DDR read data, one copy per group of registers it is loaded into, each placed
    // next to its group (they cover the renderer; doc/TIMING.md §3.1)
    input  logic [63:0] ddr_dout,           // record words and state snapshots (the record reader's)
    input  logic [63:0] sq_dout,            // frame descriptor
    input  logic [63:0] ld_dout,            // tile load
    input  logic        ddr_dout_ready,

    // texture cache fills (a second master)
    output logic        tm_rd,
    output logic [28:0] tm_addr,
    output logic [7:0]  tm_bcnt,
    input  logic        tm_busy,
    input  logic [63:0] tm_dout,            // the DDR read data, a copy next to the cache
    input  logic        tm_dout_ready,

    // record reader (a fourth master): tile table, lists and records ahead of the sequencer
    output logic        rf_rd,
    output logic [28:0] rf_addr,
    output logic [7:0]  rf_bcnt,
    input  logic        rf_busy,
    input  logic        rf_dout_ready,      // its data is ddr_dout

    // tile write-out (a third master): the resolved rows, behind the next tile
    output logic        wo_we,
    output logic [28:0] wo_addr,
    output logic [7:0]  wo_bcnt,
    output logic [63:0] wo_din,
    output logic [7:0]  wo_be,
    input  logic        wo_busy,

    output logic [31:0] out_fb_base,        // framebuffer of the last accepted descriptor
    output logic [11:0] out_fb_w, out_fb_h,
    output logic [13:0] out_fb_stride,
    output logic        out_offscreen,      // the last accepted descriptor's frame is not shown
    output logic        bad_desc,           // the last start found no valid descriptor
    output logic [31:0] stat_tiles,
    output logic [31:0] stat_records,
    output logic [31:0] stat_pixels,
    output logic [31:0] stat_cycles
    ,
    // Pinedra GPU SPEC VR2: texture memory's place in DDR, the palette (the frame loader's, two ARGB8888 entries a write)
    input  logic [31:0] vram_at,
    input  logic        vram_big,           // ... of 16 MB (SPEC_VR2 PV22)
    input  logic [31:0] bg_col,             // the background's colour (ARGB, its corners alike: R4) and depth (binary32)
    input  logic [31:0] bg_depth,
    input  logic        presort,            // ISP_FEED_CFG bit 0: the translucent list drawn as sent (no sort buffer)
    input  logic        mt_we,              // the frame's modifier volumes' modes (vr2_to_setup.sv), for the walk
    input  logic [10:0] mt_addr,            // {bank, volume}
    input  logic        mt_rbank,           // the bank of the frame being drawn
    input  logic [1:0]  mt_mode,
    input  logic [8:0]  shad_scale,         // FPU_SHAD_SCALE: [8] intensity volumes, [7:0] the scale
    input  logic [23:0] shad_g,             // the shading's fog constant G (SPEC_VR2 6.11, PV20; vr2_frame_loader.sv)
    input  logic        pal_we,
    input  logic [8:0]  pal_waddr,
    input  logic [63:0] pal_wdata,
    output logic [31:0] dbg,                 // the sequencer's state and its waits, for the device (doc/CORE.md +0x2028)
    output logic [63:0] dbg2                 // the state slots' and tile buffers' accounting (doc/CORE.md +0x2030)
);
    // VR2 (SPEC_VR2 PV3): the offset colour's r, g, b in stage 1's places and one more
    localparam int NP = 11;                  // w, r, g, b, a, fog, s0, t0, or, og, ob
    localparam int NO = 11;
    localparam int CREDIT_LIMIT = 496;       // lane FIFO depth 512; covers the texture unit's latency
                                             // (240 of 256 until 0.10.1: BUDGET.md, "deeper buffers")
    localparam int TAGW = 74;                // m_c x 5 (only the fog's, [39:32], is used since D28), m_t x 4, texture stages
                                             // VR2: [7:0] the W exponent (the depth code), the stages' bit 1 the offset colour

    // ==================================================================
    // Frame descriptor and per-frame registers
    // ==================================================================
    logic [31:0] fb_base, fb_stride, table_base, state_base, fence_addr, fence_val;
    logic [11:0] fb_w, fb_h;
    logic [15:0] tiles_x, tiles_y;
    logic        msaa;

    // tile position
    logic [15:0] tx, ty;
    logic [31:0] tile_row_base;              // fb_base + tile_y0 * stride
    logic [31:0] row_addr;                   // byte address of the current row of the tile
    logic [11:0] q_a, q_b, q_c, q_d;         // record box clipped to the tile (first step of the quad range)
    // received record groups (three words, rec_fetch.sv), registered with their decoded position
    // (stage R0) before use (R1): group 0 words 0-2 (header), 1 the edges' values, 2 their slopes
    // (one item a clock: the group stays three clocks), 3 + p plane p
    logic        rg_v;
    logic [191:0] rg;
    logic [3:0]  rg_k;
    logic [1:0]  es;                         // group 2: the edge whose item goes out
    logic [3:0]  rg_pp;                      // stepper plane (texture planes mapped by the stages present)
    logic        rg_lastp;                   // the record's last plane
    // VR2's packed record (doc/CORE.md §3.4): a group of two class A planes in half words (C0, C1, C2 of the first in
    // the three words' low halves, of the second in their high halves), one item a clock: such a group stays two clocks
    logic        rg_pair;                    // the group holds class A planes as half words
    logic        rg_two;                     // ... two of them (the offset colour's b stands alone)
    logic [3:0]  rg_pb;                      // the second one's stepper plane
    // the plane's slopes again, for the 11 x 2 x 48 registers beside the stepper: their own copies,
    // one per group of planes (0-3, 4-7, 8-10), and their write enables decoded in R0
    // (VR2: whole words, for the class A planes' half words; each plane's slice of them is fixed)
    (* dont_merge *) logic [63:0] rg_p1 [3], rg_p2 [3];
    logic [NP:0] rgp_pc;
    logic [11:0] tile_x0, tile_y0;           // pixels
    logic [5:0]  rows, cols;                 // tile rows / columns inside the framebuffer (1..32)

    // ==================================================================
    // DDR command/receive helper
    // ==================================================================
    logic        rx_busy;                    // a read burst is outstanding (command or data)
    logic [7:0]  rx_left;                    // beats still to arrive
    logic [7:0]  rx_k;                       // beat index within the burst
    wire         rx_beat = ddr_dout_ready;
    wire         cmd_accept = (ddr_rd || ddr_we) && !ddr_busy;

    // ==================================================================
    // Submodules
    // ==================================================================
    // ---- record_prep ----
    logic        prep_start, item_valid, item_last, prep_done;
    logic        prep_e0;                    // the record's first edge's start value is in e_org
    logic [4:0]  item_idx;
    logic signed [47:0] item_c0, item_c1, item_c2;
    logic [11:0] r_bx0, r_by0, r_bx1, r_by1, r_qx0, r_qy0, r_qx1, r_qy1;
    logic signed [47:0] e_org [3];
    logic signed [64:0] z_p0;               // z at the first quad's pixel 0 center, + 128
    logic signed [64:0] p_p0 [NP];          // the planes there
    record_prep #(.NP(NP)) u_prep (
        .clk(clk), .rst(rst), .start(prep_start), .bx0(r_bx0), .by0(r_by0), .qx0(r_qx0), .qy0(r_qy0),
        .item_valid(item_valid), .item_idx(item_idx), .item_last(item_last), .item_c0(item_c0), .item_c1(item_c1), .item_c2(item_c2),
        .done(prep_done), .e0_valid(prep_e0), .e_org(e_org), .z_p0(z_p0), .p_p0(p_p0));

    // ---- record holding registers (until the walker/stepper load) ----
    logic signed [63:0] r_e [3];
    logic signed [23:0] r_dedx [3], r_dedy [3];
    logic [2:0]  r_tl;
    logic signed [47:0] r_pc1 [NP + 1], r_pc2 [NP + 1];   // slopes of z and the NP planes
    logic signed [7:0]  r_ew, r_ec [5], r_es [4];
    logic [1:0]  r_tex;                      // texture stages of the record
    logic [TAGW-1:0] r_tag;                  // persp constants m_c (r, g, b, a, fog), m_t (s0, t0, s1, t1), stages

    // ---- walker and stepper ----
    logic        stall, rec_load, w_ready, s_ready, w_idle, s_idle;
    logic [NP:0] q_anc;                      // the walker's quad is its record's rows' first column so far
    logic        q_valid, q_done;
    logic [NP:0] q_row0;
    logic [11:0] q_x, q_y;
    logic [15:0] q_mask;
    // early depth rejection: the record's test (from the latest snapshot at its load), its depth
    // bound's offset over the box, the depth copy
    logic        z_en, z_lt, q_zrej, zc_dpend;
    logic [1:0]  ez_inc;                     // per buffer: a record of its tile may raise the depth
    logic signed [64:0] z_kbox;
    // the walker's depth bound, summed and saturated here: 24 bits to the walker instead of two
    // 65-bit values (2026-11-17); z_p0 is record_prep's fourth item and z_kbox comes from words 2
    // and 11, both settled long before the record loads
    logic [23:0] z_bnd;
    always_ff @(posedge clk) begin
        logic signed [65:0] zs;
        zs = 66'(z_p0) + 66'(z_kbox);
        z_bnd <= zs[65] ? 24'd0 : (|zs[64:32]) ? 24'hFF_FFFF : zs[31:8];
    end
    logic [8:0]  zc_addr;
    logic [9:0]  zc_gen [4];
    logic [23:0] zc_z [4];
    logic [23:0] g_zd [2];
    logic        zw_v [2], zw_px [2];            // the lanes' bank writes
    logic [9:0]  zw_addr [2], zw_gen [2];
    logic [127:0] zw_zs [2];
    // min(0, 32 (ncol + 1) C1) + min(0, 32 (nrow + 1) C2) - 8 (C1 + C2) from the record registers,
    // in five stages: relative to z_p0, which is 8 (C1 + C2) + 128 from the quad's corner. They
    // are written at words 2 and 11 (z) of the 30 or more a record has, so the sum has settled
    // long before the record loads
    logic [4:0]  kb_n [2];
    logic signed [52:0] kb_a [2], kb_b [2], kb_w [2];
    logic signed [64:0] kb_m [2];
    always_ff @(posedge clk) begin
        kb_n[0] <= 5'((r_qx1 - r_qx0) >> 1) + 5'd1;
        kb_n[1] <= 5'((r_qy1 - r_qy0) >> 1) + 5'd1;
        for (int i = 0; i < 2; i++) begin
            logic signed [52:0] c;
            c = 53'(i == 0 ? r_pc1[0] : r_pc2[0]);
            kb_a[i] <= (kb_n[i][0] ? c : 53'sd0) + (kb_n[i][1] ? c <<< 1 : 53'sd0);
            kb_b[i] <= kb_n[i][4] ? c <<< 4 : (kb_n[i][2] ? c <<< 2 : 53'sd0) + (kb_n[i][3] ? c <<< 3 : 53'sd0);
            kb_w[i] <= kb_a[i] + kb_b[i];
            kb_m[i] <= (kb_w[i][52] ? 65'(kb_w[i]) <<< 5 : 65'sd0) - (65'(c) <<< 3);
        end
        z_kbox <= kb_m[0] + kb_m[1];
    end
    quad_coverage #(.NROW0(NP + 1)) u_walk (
        .clk(clk), .rst(rst), .load_ready(w_ready), .load(rec_load),
        .e_origin0(e_org[0]), .e_origin1(e_org[1]), .e_origin2(e_org[2]),
        .dedx0(r_dedx[0]), .dedx1(r_dedx[1]), .dedx2(r_dedx[2]),
        .dedy0(r_dedy[0]), .dedy1(r_dedy[1]), .dedy2(r_dedy[2]),
        .top_left(r_tl), .msaa(msaa), .qx0(r_qx0), .qy0(r_qy0), .qx1(r_qx1), .qy1(r_qy1),
        .bx0(r_bx0), .by0(r_by0), .bx1(r_bx1), .by1(r_by1),
        .stall(stall || (s_hold && q_valid)), .out_valid(q_valid), .out_qx(q_x), .out_qy(q_y), .out_mask(q_mask), .out_row0(q_row0), .done(q_done),
        .out_anc(q_anc),
        .idle(w_idle),
        .z_en(z_en), .z_lt(z_lt), .z_buf(cur_buf), .z_bnd(z_bnd), .g_cur(g_cur), .g_z(g_zd),
        .zc_addr(zc_addr), .zc_gen(zc_gen), .zc_z(zc_z), .out_zrej(q_zrej));

    logic signed [47:0] s_cp1 [NP], s_cp2 [NP];
    always_comb for (int p = 0; p < NP; p++) begin s_cp1[p] = r_pc1[p + 1]; s_cp2[p] = r_pc2[p + 1]; end
    logic        px_valid [2];
    logic [11:0] px_x [2], px_y [2];
    logic [3:0]  px_cov [2];
    logic [95:0] px_z [2];
    logic [27:0] px_p [2][NO];             // mantissas {sign, magnitude}
    logic [2:0]  px_slot [2];
    logic [TAGW-1:0] px_tag [2];
    logic        px_rowv, px_row, s_hold;
    // the record's slot is {buffer, state slot}: the stepper tracks both
    quad_planes #(.NP(NP), .TAGW(TAGW)) u_step (
        .clk(clk), .rst(rst), .stall(stall), .load_ready(s_ready), .load(rec_load),
        .z_p0(z_p0), .cz1(r_pc1[0]), .cz2(r_pc2[0]), .p_p0(p_p0), .cp1(s_cp1), .cp2(s_cp2),
        .msaa(msaa), .slot({cur_buf, cur_slot}), .tag(r_tag), .hold(s_hold),
        .q_valid(q_valid), .q_x(q_x), .q_y(q_y), .q_mask(q_mask), .q_row0(q_row0), .q_done(q_done),
        .q_anc(q_anc),
        .px_valid(px_valid), .px_x(px_x), .px_y(px_y), .px_cov(px_cov), .px_z(px_z), .px_p(px_p),
        .px_slot(px_slot), .px_tag(px_tag), .px_rowv(px_rowv), .px_row(px_row),
        .idle(s_idle), .slot_use(step_slots));

    // ---- state: the latest snapshot and four state slots ----
    // A record's pixels carry the slot of its state; the slot tables (fog/alpha, the lanes,
    // the texture unit) hold four states, taken in turn, so a state change waits only until the
    // oldest slot's last pixel has left, not for the whole pipeline. regs and tdesc are the latest snapshot,
    // the one the sequencer works with (clears, scissor).
    logic [31:0] regs [32];
    logic [31:0] tdesc [2][8];               // texture descriptors (snapshot words 16..23, SPEC §8.1)
    logic        st_wr;
    logic [1:0]  cur_slot;                   // slot of the records loaded now
    logic [1:0]  nsl;                        // slot a snapshot is being written to
    logic [7:0]  step_slots;                 // {buffer, slot} pairs the stepper still holds
    logic [9:0]  scnt [2][4];                // per lane, slot: pixels issued and not yet retired
    logic [3:0]  slot_free;                  // no record and no pixel of the slot left
    // the texture unit's configuration per {slot, stage}, and its level-base write port
    logic [3:0]  ts_log2w [8], ts_log2h [8], ts_maxlvl [8];
    logic [3:0]  ts_fmt [8];
    logic [2:0]  ts_minf [8];
    logic [1:0]  ts_wraps [8], ts_wrapt [8];
    logic        ts_magf [8];
    logic signed [15:0] ts_bias [8];
    logic [21:0] ts_env_rgb [8], ts_env_a [8];
    logic [31:0] ts_envc [8];
    logic        lb_we;
    logic [3:0]  lb_level;
    logic [31:0] lb_data [2];                // a level's byte address (texture memory's, or a VQ texture's virtual one)
    logic [2:0]  ts_cls [8];                 // the layout (vr2_tex_tap.sv)
    logic [10:0] ts_row [8];                 // texels a row
    logic [9:0]  ts_pal [8];                 // the palette base
    logic [28:0] ts_cb [4];                  // the VQ codebook (word address), per slot
    // texture configuration derived from the latest snapshot
    logic [3:0]  lv_k;                       // level whose base is written next
    logic [3:0]  lv_last;                    // the last level either stage uses
    logic [25:0] lacc [2], linc [2];         // base and size of level lv_k - 1
    logic [3:0]  tc_log2w [2], tc_log2h [2], tc_maxlvl [2];
    logic [3:0]  tc_fmt [2];
    logic [2:0]  tc_minf [2];
    logic [1:0]  tc_wraps [2], tc_wrapt [2];
    logic        tc_magf [2];
    logic signed [15:0] tc_bias [2];
    logic [21:0] tc_env_rgb [2], tc_env_a [2];
    logic [31:0] tc_envc [2];
    logic        tex_inval, tex_idle, tex_qfull;
    logic [31:0] tex_misses;
    genvar sg;
    generate for (sg = 0; sg < 2; sg++) begin : g_tcfg
        assign tc_log2w[sg] = tdesc[sg][1][3:0];
        assign tc_log2h[sg] = tdesc[sg][1][7:4];
        assign tc_maxlvl[sg] = tdesc[sg][1][11:8];
        assign tc_fmt[sg] = tdesc[sg][1][15:12];
        assign tc_wraps[sg] = tdesc[sg][1][17:16];
        assign tc_wrapt[sg] = tdesc[sg][1][19:18];
        assign tc_minf[sg] = tdesc[sg][1][22:20];
        assign tc_magf[sg] = tdesc[sg][1][23];
        assign tc_bias[sg] = tdesc[sg][3][15:0];
        assign tc_envc[sg] = regs[19 + 4*sg];
        texenv_cfg u_ecfg (.clk(clk), .mode(regs[16 + 4*sg][2:0]), .cls(tdesc[sg][1][26:24]),
            .comb_rgb(regs[17 + 4*sg][21:0]), .comb_a(regs[18 + 4*sg][21:0]),
            .cfg_rgb(tc_env_rgb[sg]), .cfg_a(tc_env_a[sg]));
    end endgenerate

    // ---- pixel path: a divider per lane, the texture unit across both, fog/alpha and FIFO per lane ----
    localparam int PL = 17;                  // persp_divide latency (valid_in to valid_out)
    localparam int MW = 108;                 // metadata per pixel: {slot, z, {buffer, tile address}}
    logic [9:0]  cnt [2];                    // credits in use
    logic        lane_busy [2], lane_ready [2];
    localparam int FW = 152;                // (VR2: the fog's share of each pixel's colour on top)
    logic [FW-1:0] fifo_dout [2];
    logic        fifo_dvalid [2], fifo_pop [2], fifo_wr [2];
    logic [FW-1:0] fifo_din [2];
    logic [9:0]  fifo_count [2];
    // direct-port drive
    logic        dir_mode;
    logic        dir_we [2];
    logic [9:0]  dir_raddr, dir_waddr;
    logic [127:0] dir_color [2], dir_zs [2];
    logic [127:0] dir_color_q [2], dir_zs_q [2];
    // the two tile buffers
    logic        cur_buf;                    // buffer of the tile being walked
    logic [9:0]  g_cur [2];                  // generation of each buffer's tile
    logic [31:0] g_color [2], g_zs [2];      // each buffer's start value
    logic [9:0]  bcnt [2][2];                // per lane, buffer: pixels issued and not yet written
    logic [1:0]  buf_done;                   // no record and no pixel of the buffer left
    // the resolve: reads of buffer rq between the lanes' pixels
    logic        rq;                         // the buffer whose tile resolves next (tiles resolve in order)
    logic        rs_rd;                      // entries of the tile are still to be read
    logic        rs_take;                    // a read of both lanes this clock (decided a clock before):
                                             // when something waits for the resolve (rs_urg), when neither
                                             // lane has a pixel, or else unless the lanes are behind (32
                                             // pixels in a FIFO) or the sequencer waits for their last
                                             // pixels of a state slot
    logic        rs_urg;
    logic [5:0]  rs_row, rs_i;
    logic        lane_hold [2], lane_hold_next [2], lane_front [2];
    wire         rs_go = rs_take && !lane_hold[0] && !lane_hold[1] && !lane_hold_next[0] && !lane_hold_next[1];
    wire  [9:0]  rs_addr = {rq, rs_row[4:0], rs_i[3:0]};
    // every entry of both buffers marked unwritten at a frame's start
    logic        inv_run;
    logic        empty;                      // the tile has no records: its start, then its end
    logic        lvq_v, lv1_v;               // a level base: asked for, its offset (vr2_level_a), then written
    logic [3:0]  lvq_k, lv1_k;
    logic [28:0] lv1_a;
    logic [9:0]  inv_a;

    // quad rows beside the dividers (helper rows too: the texture LOD needs them), one a row
    logic [3:0]  rvd [PL];                   // {row valid, row, texture stages}
    always_ff @(posedge clk) begin
        rvd[0] <= {px_rowv && !stall, px_row, px_tag[0][TAGW-1 -: 2]};
        for (int i = 1; i < PL; i++) rvd[i] <= rvd[i - 1];
        if (rst) for (int i = 0; i < PL; i++) rvd[i][3] <= 1'b0;
    end
    logic signed [31:0] d_s16 [2][4];        // s0, t0, s1, t1
    logic [7:0]  d_c8 [2][5];
    logic [MW-1:0] d_meta [2];
    logic [3:0]  d_cov [2];
    logic        t_v [2];
    logic [31:0] t_color [2];
    logic [7:0]  t_fog [2];
    logic [MW-1:0] t_meta [2];
    logic [3:0]  t_cov [2];

    // Pinedra GPU SPEC VR2: the translucent list through a sort buffer per lane (rtl/vr2/vr2_sort_buf.sv, SPEC_VR2
    // §6.12): per lane and buffer whether its fragments have all been inserted, the flush, the blend jobs in the lane
    logic        sb_quiet [2][2];            // [lane][buffer]: none in the lane's queue, the last landed
    logic        sb_jobs0 [2][2];            // no blend job taken and not yet written
    logic        sb_flbusy [2];
    logic        fl_go, fl_b;
    logic [1:0]  fl_need, fl_wait;           // a tile ended in the buffer: to flush; flushing
    logic [2:0]  fl_age;
    // the opaque modifier volumes (rtl/vr2/vr2_vol_walk.sv, SPEC_VR2 §6.11): a tile's volume records walked once its
    // opaque and punch-through pixels are in (their depths in the depth copy), then a shading pass: a job per pixel in
    // a volume to its lane, which scales the pixel where its surface's Shadow bit (stencil bit 0) is set
    logic        vw_ld_valid, vw_ld_ready, vw_fstart, vw_tstart, vw_tbuf, vw_idle;
    logic        vw_busy [2];
    logic        vw_dz_rd, vw_dz_buf, vw_dz_buf1;
    logic [3:0]  vw_dz_row;
    logic [2:0]  vw_dz_col;
    logic [9:0]  vw_rbg [8];
    logic [23:0] vw_rbz [8], vw_dzq [8];
    logic        vw_rd_en;
    logic [3:0]  vw_rd_row;
    logic [2:0]  vw_rd_col;
    logic [7:0]  vw_rd_in;
    logic [9:0]  r_vnum;                     // a volume record's volume, open bit
    logic        r_vset;
    logic [1:0]  vol_used;                   // the tile in the buffer had volume records: its shading is due
    wire         sh_due = vol_used[cur_buf];
    logic [2:0]  vz_age;                     // clocks since the current buffer's pixels were all in
    logic        sh_run, sh_issue_done;
    logic [7:0]  sh_blk;                     // the pass's block: {row, column}
    logic [6:0]  sh_p [1:4];                 // the blocks whose bits are on their way
    logic [3:0]  sh_pv;
    logic        sh_q_wr [2], sh_q_v [2], sh_q_pop [2];
    logic [3:0]  slot_sort;                  // per state slot: its fragments go to the sort buffer (the lanes' st_sort)
    logic        dbg_soh [2], dbg_jbv [2];   // +0x2030: a lane's sort queue holding it, a blend job waiting for it
    logic [11:0] sh_q_din [2], sh_q_dout [2];
    logic [4:0]  sh_q_count [2];
    logic [3:0]  sh_m [2];                   // the head entry's pixels still to send
    logic        sh_take [2], sh_jw [2];
    logic [9:0]  sh_cnt [2];                 // shading jobs taken by a lane, not yet written
    genvar l;
    generate
        for (l = 0; l < 2; l++) begin : lane
            wire issue = px_valid[l] && !stall;
            // VR2: a pixel whose 1/w is not above 0 is not drawn (PV: its coverage is cleared below; its row still goes
            // through the dividers and the texture unit, for the row's LOD). The texture unit passes no pixel without
            // coverage on, so it never reaches the lane's FIFO: it takes no credit and is not counted for its slot and
            // its buffer. Until 2026-12-11 it was counted, and nothing gave the counts back: the slot was never free
            // again and the renderer waited for it for ever at a later change of state (S_SNAP_SLOT, everything idle:
            // the hang of 2026-12-07, frame 5432 of a Crazy Taxi drive, one such pixel in the frame)
            wire wpos = !px_p[l][0][27] && px_p[l][0][26:0] != 27'd0;
            wire issue_c = issue && wpos && px_cov[l] != 4'd0;
            // the divider takes the texture coordinates and the fog (class C); the colors r, g, b, a
            // (class A, D28) come from the stepper as they are and wait beside it with the metadata
            logic [27:0] pt [4], pf [1];
            logic signed [7:0]  dt [4], df [1];
            logic signed [31:0] s16 [4];
            logic [7:0]  f8 [1];
            logic        pv;
            always_comb begin
                for (int i = 0; i < 4; i++) begin pt[i] = px_p[l][6 + i]; dt[i] = px_tag[l][40 + 8*i +: 8]; end
                pf[0] = px_p[l][5]; df[0] = px_tag[l][32 +: 8];          // the fog's m_c
            end
            // Pinedra GPU SPEC VR2: stage 1 samples no texture, its coordinates are not divided (the colours and the
            // offset colour are screen-linear: PV3)
            logic [27:0] pt2 [2];
            logic signed [7:0]  dt2 [2];
            logic signed [31:0] s162 [2];
            always_comb for (int i = 0; i < 2; i++) begin pt2[i] = pt[i]; dt2[i] = dt[i]; end
            persp_divide #(.NT(2), .NC(1)) u_persp (
                .clk(clk), .valid_in(issue), .p_w(px_p[l][0]), .p_t(pt2), .p_c(pf), .d_t(dt2), .d_c(df),
                .valid_out(pv), .s16(s162), .c8(f8));
            // metadata beside the divider: {colors, coverage, slot, z, tile address}
            // VR2: the depth is the W plane's, as R5's code (a register stage for it, the delay one shorter); a pixel
            // whose 1/w is not above 0 is not drawn (its coverage cleared: its row still goes to the texture LOD). The
            // offset colour's r, g, b (class A, from the stepper as bytes) wait beside the colours; they go on in
            // stage 1's s field to the combiner's stage 1 (tex_unit.sv)
            logic [MW+59:0] md_in, md_out, md_r;
            assign md_in = {px_p[l][10][7:0], px_p[l][9][7:0], px_p[l][8][7:0],
                            px_p[l][4][7:0], px_p[l][3][7:0], px_p[l][2][7:0], px_p[l][1][7:0],
                            wpos ? px_cov[l] : 4'd0, px_slot[l][1:0], 72'd0, wcode(px_p[l][0], px_tag[l][7:0]),
                            px_slot[l][2], px_y[l][4:0], px_x[l][4:1]};
            always_ff @(posedge clk) md_r <= md_in;
            delay_ram #(.W(MW + 60), .D(PL - 1)) u_md (.clk(clk), .din(md_r), .dout(md_out));
            always_comb begin
                s16[0] = s162[0]; s16[1] = s162[1]; s16[3] = 32'sd0;
                s16[2] = {8'd0, md_out[MW + 36 +: 24]};                // the offset colour {0, b, g, r}
                d_s16[l] = s16;
                for (int i = 0; i < 4; i++) d_c8[l][i] = md_out[MW + 4 + 8*i +: 8];
                d_c8[l][4] = f8[0];
                d_meta[l] = md_out[MW-1:0];
                d_cov[l]  = md_out[MW +: 4];
            end
            // fog and alpha test after the texture unit
            logic        fv;
            logic [31:0] fcol;
            logic [6:0]  fshare;
            fog_alpha u_fog (
                .clk(clk), .st_wr(st_wr), .st_slot(nsl), .st_fog(regs[13]), .st_fog_color(regs[14]),
                .st_alpha_test(regs[8]),
                .in_valid(t_v[l]), .in_color(t_color[l]), .in_fog(t_fog[l]), .in_slot(t_meta[l][MW-1 -: 2]),
                .out_share(fshare),
                .out_valid(fv), .out_color(fcol));
            logic [MW+3:0] mf [3];
            logic [2:0] pvd;
            always_ff @(posedge clk) begin
                mf[0] <= {t_cov[l], t_meta[l]}; mf[1] <= mf[0]; mf[2] <= mf[1];
                pvd <= rst ? 3'd0 : {pvd[1:0], t_v[l]};
            end
            assign fifo_wr[l]  = pvd[2];
            // {kill, address, color, z, coverage, slot}
            assign fifo_din[l] = {fshare, !fv, mf[2][9:0], fcol, mf[2][105:10], mf[2][MW +: 4], mf[2][MW-1 -: 2]};
            sync_fifo #(.W(FW), .DEPTH(512)) u_fifo (
                .clk(clk), .rst(rst), .wr(fifo_wr[l]), .din(fifo_din[l]), .pop(fifo_pop[l]),
                .dout(fifo_dout[l]), .dvalid(fifo_dvalid[l]), .count(fifo_count[l]));
            wire kill = fifo_dout[l][144];
            // the sort buffer: the lane's translucent fragments through a queue into it, its blend jobs back into the
            // lane before the pixels
            logic        so_v, so_hold, sbq_v, sbq_pop, sb_in_ready, jb_v, jb_take, jb_buf, jw_v, jw_buf;
            logic [9:0]  so_addr;
            logic [23:0] so_z;
            logic [31:0] so_col, jb_col;
            logic [7:0]  so_f, jb_f;
            logic [8:0]  jb_pix;
            logic [73:0] sbq_d;
            logic [4:0]  sbq_n;
            logic [4:0]  fq [2];
            logic [2:0]  age [2];
            logic [6:0]  jc [2];
            sync_fifo #(.W(74), .DEPTH(16)) u_sbq (.clk(clk), .rst(rst), .wr(so_v), .din({so_addr, so_z, so_col, so_f}),
                .pop(sbq_pop), .dout(sbq_d), .dvalid(sbq_v), .count(sbq_n));
            assign sbq_pop = sbq_v && sb_in_ready;
            always_ff @(posedge clk) so_hold <= sbq_n >= 5'd7;
            vr2_sort_buf #(.PW(9)) u_sort (.clk(clk), .rst(rst), .in_valid(sbq_v), .in_ready(sb_in_ready),
                .in_buf(sbq_d[73]), .in_pix(sbq_d[72:64]), .in_z(sbq_d[63:40]), .in_col(sbq_d[39:8]),
                .in_f(sbq_d[7:0]), .fl_start(fl_go), .fl_buf(fl_b), .fl_busy(sb_flbusy[l]), .out_valid(jb_v),
                .out_ready(jb_take), .out_buf(jb_buf), .out_pix(jb_pix), .out_col(jb_col), .out_f(jb_f), .idle());
            // A pixel before a blend job (2026-12-11, doc/VR2_RTL.md section 12): the jobs are the flush of the tile
            // before, in the other buffer, and went first; the new tile's opaque pixels waited behind them, and its
            // modifier volumes behind those (the volumes need every opaque pixel's depth: a tile's wait was 1,000 to
            // 1,900 clocks for a few dozen pixels). A pixel that is not for the sort buffer and not for the job's
            // buffer now goes first, with no shading job waiting; the flush goes on in the lane's free clocks, most
            // of them while the volumes are walked. Another buffer's memory, so nothing a pixel or a job reads or
            // writes changes; a fragment for the sort buffer waits as before (the sort buffer is flushing).
`ifdef VR2_JOBS_FIRST                           // (the bench, for comparison: as before)
            wire px_over = 1'b0;
`else
            wire px_over = jb_v && fifo_dvalid[l] && !kill && fifo_dout[l][143] != jb_buf &&
                           !slot_sort[fifo_dout[l][1:0]] && !sh_q_v[l];
`endif
            wire jb_sel = jb_v && !px_over;
            assign jb_take = jb_sel && lane_ready[l];
            assign dbg_soh[l] = so_hold;
            assign dbg_jbv[l] = jb_v;
            // the volumes' shading jobs, after the sort buffer's and before the pixels: the head entry's pixels one
            // at a time (its mask's lowest bit first)
            logic [3:0] sh_mask, sh_low;
            logic [9:0] sh_addr;
            assign sh_mask = sh_m[l];
            assign sh_low  = sh_mask & (~sh_mask + 4'd1);
            assign sh_addr = {sh_q_dout[l][11], sh_q_dout[l][10:7], sh_low[2] | sh_low[3], sh_q_dout[l][6:4],
                              sh_low[1] | sh_low[3]};       // {buffer, row {brow, j}, pair {bcol, i[1]}}
            wire shv = sh_q_v[l] && !jb_v;
            assign sh_take[l] = shv && lane_ready[l];
            assign fifo_pop[l] = fifo_dvalid[l] && (kill || (lane_ready[l] && (px_over || (!jb_v && !sh_q_v[l]))));
            // per buffer: its fragments in the queue, clocks since its last went into the sort buffer (its insert takes
            // four), its blend jobs in the lane
            always_ff @(posedge clk) begin
                for (int b = 0; b < 2; b++) begin
                    fq[b] <= fq[b] + ((so_v && so_addr[9] == b[0]) ? 5'd1 : 5'd0)
                                   - ((sbq_pop && sbq_d[73] == b[0]) ? 5'd1 : 5'd0);
                    if (sbq_pop && sbq_d[73] == b[0]) age[b] <= 3'd0;
                    else if (age[b] != 3'd7) age[b] <= age[b] + 3'd1;
                    jc[b] <= jc[b] + ((jb_take && jb_buf == b[0]) ? 7'd1 : 7'd0)
                                   - ((jw_v && !sh_jw[l] && jw_buf == b[0]) ? 7'd1 : 7'd0);
                    sb_quiet[l][b] <= fq[b] == 5'd0 && age[b] >= 3'd6 && !(so_v && so_addr[9] == b[0]);
                    sb_jobs0[l][b] <= jc[b] == 7'd0 && !(jb_take && jb_buf == b[0]);
                end
                if (rst) begin
                    fq[0] <= '0; fq[1] <= '0; age[0] <= 3'd7; age[1] <= 3'd7; jc[0] <= '0; jc[1] <= '0;
                end
            end
            // the shading pass's entries for this lane: {buffer, block row, block column, the pixels' mask}
            sync_fifo #(.W(12), .DEPTH(16)) u_shq (.clk(clk), .rst(rst), .wr(sh_q_wr[l]), .din(sh_q_din[l]),
                .pop(sh_q_pop[l]), .dout(sh_q_dout[l]), .dvalid(sh_q_v[l]), .count(sh_q_count[l]));
            logic       sh_loaded;
            logic [3:0] sh_mrem;
            assign sh_m[l] = sh_loaded ? sh_mrem : sh_q_dout[l][3:0];
            assign sh_q_pop[l] = sh_take[l] && ((sh_m[l] & ~sh_low) == 4'd0);
            always_ff @(posedge clk) begin
                if (sh_take[l]) begin
                    if ((sh_m[l] & ~sh_low) == 4'd0) sh_loaded <= 1'b0;
                    else begin sh_loaded <= 1'b1; sh_mrem <= sh_m[l] & ~sh_low; end
                end
                sh_cnt[l] <= sh_cnt[l] + (sh_take[l] ? 10'd1 : 10'd0) - ((jw_v && sh_jw[l]) ? 10'd1 : 10'd0);
                if (rst) begin sh_loaded <= 1'b0; sh_cnt[l] <= 10'd0; end
            end
            tile_pixel_lane u_lane (
                .clk(clk), .rst(rst),
                .st_wr(st_wr), .st_slot(nsl), .st_depth(regs[3]), .st_stencil_func(regs[6]), .st_stencil_op(regs[7]),
                .st_blend(regs[9]), .st_blend_color(regs[10]), .st_logic(regs[11]), .st_color_mask(regs[12][3:0]),
                .st_multisample(regs[15]), .st_msaa(msaa),
                .op_valid(jb_v || sh_q_v[l] || (fifo_dvalid[l] && !kill)), .op_ready(lane_ready[l]),
                .op_addr(jb_sel ? {jb_buf, jb_pix} : sh_q_v[l] ? sh_addr : fifo_dout[l][143:134]),
                .op_color(jb_sel ? jb_col : fifo_dout[l][133:102]), .op_z(fifo_dout[l][101:6]),
                .op_cov((jb_sel || sh_q_v[l]) ? 4'b0001 : fifo_dout[l][5:2]), .op_slot(fifo_dout[l][1:0]),
                .busy(lane_busy[l]),
                .st_sort(regs[2][8] && !presort), .op_job(jb_sel || sh_q_v[l]), .op_f(jb_f), .op_shade(shv),
                .sh_k(shad_scale[7:0]), .sh_g(shad_g), .op_fogs(fifo_dout[l][151:145]), .jw_sh(sh_jw[l]), .so_hold, .so_v,
                .so_addr, .so_z,
                .so_col, .so_f, .jw_v, .jw_buf,
                .ret_v(ret_v), .ret_slot(ret_slot), .wb_v(wb_v), .wb_buf(wb_buf),
                .g_cur(g_cur), .g_color(g_color), .g_zs(g_zs),
                .rs_rd(rs_take), .rs_addr(rs_addr), .hold(lane_hold[l]), .hold_next(lane_hold_next[l]),
                .front_v(lane_front[l]),
                .direct(dir_mode || inv_run), .dir_we(dir_we[l] || inv_run), .dir_inval(inv_run), .dir_addr(dir_raddr),
                .dir_waddr(inv_run ? inv_a : dir_waddr),
                .dir_color(dir_color[l]), .dir_zs(dir_zs[l]), .dir_color_q(dir_color_q[l]), .dir_zs_q(dir_zs_q[l]),
                .zw_v(zw_v[l]), .zw_px(zw_px[l]), .zw_addr(zw_addr[l]), .zw_zs(zw_zs[l]), .zw_gen(zw_gen[l]));
            always_ff @(posedge clk) begin
                if (rst) cnt[l] <= 10'd0;
                else     cnt[l] <= cnt[l] + (issue_c ? 10'd1 : 10'd0) - (fifo_pop[l] ? 10'd1 : 10'd0);
            end
            // per slot: counted like the credits, given back when the lane has read the slot's
            // state for the last time (or at the pop for a pixel the alpha test killed)
            logic       ret_v;
            logic [1:0] ret_slot;
            always_ff @(posedge clk) begin
                for (int sl = 0; sl < 4; sl++) begin
                    if (rst) scnt[l][sl] <= 10'd0;
                    else scnt[l][sl] <= scnt[l][sl] + ((issue_c && px_slot[l][1:0] == sl[1:0]) ? 10'd1 : 10'd0)
                                      - ((fifo_pop[l] && kill && fifo_dout[l][1:0] == sl[1:0]) ? 10'd1 : 10'd0)
                                      - ((ret_v && ret_slot == sl[1:0]) ? 10'd1 : 10'd0);
                end
            end
            // per buffer: given back when the lane writes the pixel (or at the pop for a killed one)
            logic       wb_v, wb_buf;
            always_ff @(posedge clk) begin
                for (int b = 0; b < 2; b++) begin
                    if (rst) bcnt[l][b] <= 10'd0;
                    else bcnt[l][b] <= bcnt[l][b] + ((issue_c && px_slot[l][2] == b[0]) ? 10'd1 : 10'd0)
                                     - ((fifo_pop[l] && kill && fifo_dout[l][143] == b[0]) ? 10'd1 : 10'd0)
                                     - ((wb_v && wb_buf == b[0]) ? 10'd1 : 10'd0);
                end
            end
        end
    endgenerate

    // ---- early depth rejection: the depth copy, and the record's test ----
    depth_copy u_zcopy (
        .clk(clk), .rst(rst), .msaa(msaa), .zw_v(zw_v), .zw_px(zw_px), .zw_addr(zw_addr), .zw_zs(zw_zs),
        .zw_gen(zw_gen), .dpend(zc_dpend), .ra(zc_addr), .rd_gen(zc_gen), .rd_z(zc_z)
        , .rb({vw_dz_buf, vw_dz_row, vw_dz_col}), .rb_gen(vw_rbg), .rb_z(vw_rbz)
        );
    // the depth copy's block for the walk: an entry of another tile reads as the tile's start depth
    always_ff @(posedge clk) vw_dz_buf1 <= vw_dz_buf;
    always_comb for (int k = 0; k < 8; k++)
        vw_dzq[k] = (vw_rbg[k] == g_cur[vw_dz_buf1]) ? vw_rbz[k] : g_zs[vw_dz_buf1][23:0];
    vr2_vol_walk u_vwalk (.clk(clk), .rst(rst), .mt_we(mt_we), .mt_addr(mt_addr), .mt_mode(mt_mode), .mt_rbank(mt_rbank),
        .f_start(vw_fstart), .t_start(vw_tstart), .t_buf(vw_tbuf),
        .ld_valid(vw_ld_valid), .ld_ready(vw_ld_ready), .ld_buf(cur_buf), .ld_qy0(5'(r_qy0 - tile_y0)),
        .ld_x0(6'(q_a - tile_x0)), .ld_y0(6'(q_b - tile_y0)), .ld_x1(6'(q_c - tile_x0)), .ld_y1(6'(q_d - tile_y0)),
        .ld_e(e_org), .ld_dx(r_dedx), .ld_dy(r_dedy), .ld_tl(r_tl), .ld_pw(p_p0[0][35:0]), .ld_c1(r_pc1[1]),
        .ld_c2(r_pc2[1]), .ld_ew(r_ew), .ld_vol(r_vnum), .ld_set(r_vset),
        .dz_rd(vw_dz_rd), .dz_buf(vw_dz_buf), .dz_row(vw_dz_row), .dz_col(vw_dz_col), .dz_q(vw_dzq),
        .rd_en(vw_rd_en), .rd_buf(cur_buf), .rd_row(vw_rd_row), .rd_col(vw_rd_col), .rd_in(vw_rd_in),
        .busy_buf(vw_busy), .idle(vw_idle));
    // the shading pass over the tile's 128 blocks (sh_run, from S_SHADE): a block's in-volume bits three clocks after
    // its read, each lane's four pixels of it into the lane's queue (a block a clock while the queues have room)
    always_ff @(posedge clk) begin
        logic room;
        room = (sh_q_count[0] <= 5'd9) && (sh_q_count[1] <= 5'd9);   // four blocks may be on their way
        vw_rd_en <= 1'b0;
        sh_q_wr[0] <= 1'b0; sh_q_wr[1] <= 1'b0;
        sh_pv <= {sh_pv[2:0], 1'b0};
        sh_p[2] <= sh_p[1]; sh_p[3] <= sh_p[2]; sh_p[4] <= sh_p[3];
        if (!sh_run) begin
            sh_blk <= 8'd0; sh_issue_done <= 1'b0;
        end else if (!sh_issue_done && room) begin
            vw_rd_en <= 1'b1; vw_rd_row <= sh_blk[6:3]; vw_rd_col <= sh_blk[2:0];
            sh_p[1] <= sh_blk[6:0]; sh_pv[0] <= 1'b1;
            sh_blk <= sh_blk + 8'd1;
            if (sh_blk == 8'd127) sh_issue_done <= 1'b1;
        end
        // the bits of the block whose read went out four clocks ago (the walk's reader: three after it takes the
        // address): lane l's pixels i = l, l + 2 of rows j = 0, 1
        if (sh_pv[3]) begin
            for (int ln = 0; ln < 2; ln++) begin
                logic [3:0] m;
                m = {vw_rd_in[6 + ln], vw_rd_in[4 + ln], vw_rd_in[2 + ln], vw_rd_in[ln]};
                sh_q_din[ln] <= {cur_buf, sh_p[4][6:3], sh_p[4][2:0], m};
                sh_q_wr[ln] <= m != 4'd0;
            end
        end
        if (rst) begin sh_pv <= 4'd0; vw_rd_en <= 1'b0; end
    end
    // the latest snapshot is the loading record's state; stencil must keep on a failed stencil or
    // depth test, since a pixel failing the depth test may fail the stencil test first
    // VR2: no early rejection (the walker's depth would be setup's Z plane, 0 here: the depth is the W plane's); the
    // depth copy's read port is the volume walk's
    assign z_en = 1'b0;
    assign z_lt = (regs[3][3:1] == 3'd1);
    always_comb for (int b = 0; b < 2; b++) g_zd[b] = g_zs[b][23:0];

    tex_unit #(.QD(256), .MW(MW)) u_tex (
        .clk(clk), .clk_2x(clk_2x), .rst(rst),
        .c_log2w(ts_log2w), .c_log2h(ts_log2h), .c_maxlvl(ts_maxlvl), .c_fmt(ts_fmt), .c_wraps(ts_wraps),
        .c_wrapt(ts_wrapt), .c_minf(ts_minf), .c_magf(ts_magf), .c_bias(ts_bias),
        .c_env_rgb(ts_env_rgb), .c_env_a(ts_env_a), .c_envc(ts_envc),
        .lb_we(lb_we), .lb_slot(nsl), .lb_level(lb_level), .lb_data(lb_data), .inval(tex_inval),
        .c_cls(ts_cls), .c_row(ts_row), .c_pal(ts_pal), .vram_word(29'(vram_at >> 3)), .vram_big(vram_big), .cb_word(ts_cb),
        .pal_we, .pal_waddr, .pal_wdata,
        .in_v(rvd[PL - 1][3]), .in_row(rvd[PL - 1][2]), .in_ten(rvd[PL - 1][1:0]),
        .in_cov(d_cov), .in_st(d_s16),
        .in_c8(d_c8), .in_meta(d_meta),
        .out_v(t_v), .out_color(t_color), .out_fog(t_fog), .out_meta(t_meta), .out_cov(t_cov),
        .m_rd(tm_rd), .m_addr(tm_addr), .m_bcnt(tm_bcnt), .m_busy(tm_busy), .m_dout(tm_dout),
        .m_dout_ready(tm_dout_ready), .idle(tex_idle), .qfull(tex_qfull), .st_misses(tex_misses));

    // registered (it enables every walker and stepper register): decided a clock early, so two
    // below the limit (a lane issues at most one pixel per clock)
    always_ff @(posedge clk)
        stall <= rst || (cnt[0] >= 10'(CREDIT_LIMIT - 2)) || (cnt[1] >= 10'(CREDIT_LIMIT - 2)) || tex_qfull;
    wire drained = w_idle && s_idle && (cnt[0] == 10'd0) && (cnt[1] == 10'd0) && !lane_busy[0] && !lane_busy[1];
    // a slot is free when the stepper holds none of its records or pixels and none is left behind it;
    // nothing new can take the slot before the sequencer reloads it, so a late "busy" only waits longer.
    // A buffer is done likewise; its tile has ended, but the stepper reports a record loaded just before
    // that end a few clocks late (the resolve waits rs_age clocks after the end)
    always_ff @(posedge clk) begin
        for (int sl = 0; sl < 4; sl++)
            slot_free[sl] <= !step_slots[sl] && !step_slots[sl + 4] && (scnt[0][sl] == 10'd0) && (scnt[1][sl] == 10'd0);
        for (int b = 0; b < 2; b++)
            buf_done[b] <= (step_slots[4*b +: 4] == 4'd0) && (bcnt[0][b] == 10'd0) && (bcnt[1][b] == 10'd0);
    end

    // +0x2030: what a slot or buffer waits for (a count that never comes back leaves the sequencer waiting)
    always_ff @(posedge clk) begin
        logic [1:0] nx;
        nx = cur_slot + 2'd1;
        dbg2 <= {step_slots, slot_free, cur_slot, nsl,
                 scnt[1][3] != 10'd0, scnt[1][2] != 10'd0, scnt[1][1] != 10'd0, scnt[1][0] != 10'd0,
                 scnt[0][3] != 10'd0, scnt[0][2] != 10'd0, scnt[0][1] != 10'd0, scnt[0][0] != 10'd0,
                 bcnt[1][1] != 10'd0, bcnt[1][0] != 10'd0, bcnt[0][1] != 10'd0, bcnt[0][0] != 10'd0,
                 cnt[1] != 10'd0, cnt[0] != 10'd0, fifo_dvalid[1], fifo_dvalid[0],
                 scnt[1][nx], scnt[0][nx], cur_buf,
                 // [10:0] (2026-12-11, for a frame that does not end with its lanes full): the stepper stalled, the
                 // resolve holding the lanes' read port, a direct write, and per lane (1, 0): ready for an operation,
                 // held by its sort queue, a blend job waiting, a shading job waiting
                 stall, rs_take, dir_mode, lane_ready[1], lane_ready[0], dbg_soh[1], dbg_soh[0], dbg_jbv[1], dbg_jbv[0],
                 sh_q_v[1], sh_q_v[0]};
    end

    // ==================================================================
    // Sequencer
    // ==================================================================
    typedef enum logic [5:0] {
        S_IDLE, S_DESC, S_TILE, S_LOAD, S_ENTRY, S_REC, S_REC_END, S_SNAP, S_SNAP_SLOT,
        S_SNAP_WR, S_LVL, S_REC_LOAD, S_LDEC, S_LDRAIN, S_CLEAR_DEC, S_CLEAR_FOLD, S_CLEAR_DRAIN, S_CLEAR_SET,
        S_CLEAR, S_TEND,
        S_FENCE, S_DONE, S_SHADE
    } state_t;
    state_t      sh_ret;                     // where the sequencer goes on after the volumes' shading
    state_t state;
    assign dbg = {6'(state), w_idle, s_idle, tex_idle, vw_idle, fl_need, fl_wait, buf_done, res_pend, rs_run,
                  sb_flbusy[0], sb_flbusy[1], lane_busy[0], lane_busy[1], sh_run, rf_cv, rf_dv, 5'd0};
    // the sequencer uses the direct ports or is about to (the resolve does not start)
    wire dir_req = dir_mode || (state == S_LDRAIN) || (state == S_LOAD) || (state == S_CLEAR_DRAIN) ||
                   (state == S_CLEAR_SET) || (state == S_CLEAR);

    logic        pristine;                   // every entry of the tile reads as its buffer's start value
    logic        cl_fold;                    // the clear covers the tile and merges into the start value
    // the record reader: commands (tile, record, tile end, frame end) and record words
    logic        rf_start, rf_cv, rf_cpop, rf_dv, rf_dpop;
    logic [1:0]  rf_kind;
    logic [6:0]  rf_tx, rf_ty;
    logic [3:0]  rf_lines;
    logic [191:0] rf_d;
    logic [7:0]  r_left;                     // groups of the record still to take
    // the record's state snapshot (read ahead by the record reader): needed, its groups taken
    logic        r_snap, sf_v, sf_pop;
    logic [3:0]  sn_g;
    logic [191:0] sf_d;
    rec_fetch u_rf (.clk(clk), .rst(rst), .start(rf_start), .table_base(table_base), .tiles_x(tiles_x),
        .tiles_y(tiles_y), .state_base(state_base), .m_rd(rf_rd), .m_addr(rf_addr), .m_bcnt(rf_bcnt), .m_busy(rf_busy),
        .m_dout(ddr_dout), .m_dout_ready(rf_dout_ready), .c_v(rf_cv), .c_pop(rf_cpop), .c_kind(rf_kind), .c_tx(rf_tx),
        .c_ty(rf_ty), .c_lines(rf_lines), .d_v(rf_dv), .d_pop(rf_dpop), .d_out(rf_d), .s_v(sf_v), .s_pop(sf_pop),
        .s_out(sf_d));
    assign sf_pop = r_snap && (sn_g != 4'd8) && (state == S_REC || state == S_REC_END || state == S_SNAP);
    wire sf_take = sf_pop && sf_v;
    assign rf_dpop = (state == S_REC) && (r_left != 8'd0) && !(rg_v && rg_k == 4'd2 && es != 2'd2) &&
                     !(rg_v && rg_pair && rg_two && es == 2'd0);
    assign rf_cpop = rf_cv && (((state == S_TILE) && (rf_kind == 2'd3 || 16'(rf_ty) == ty)) || (state == S_ENTRY));
    wire rf_take = rf_dpop && rf_dv;
    // record header
    logic [3:0]  r_kind;
    logic [2:0]  r_cmask;                    // clear buffer mask
    logic [15:0] r_state;
    logic        state_valid;
    logic [15:0] cur_state;
    logic [3:0]  g_k;                        // groups taken of the record
    // load / resolve / clear counters
    logic [5:0]  row;
    logic        issued;                     // command of the current step issued
    // resolved tile: a FIFO in RAM between the resolve and the write engine (a whole tile fits)
    logic        rb_wr, rb_v, rb_pop;
    logic [63:0] rb_din, rb_dout;
    logic [9:0]  rb_count;
    sync_fifo #(.W(64), .DEPTH(512)) u_rb (.clk(clk), .rst(rst), .wr(rb_wr), .din(rb_din), .pop(rb_pop),
        .dout(rb_dout), .dvalid(rb_v), .count(rb_count));
    assign rb_pop = wo_we && !wo_busy;
    assign wo_din = rb_dout;
    logic [63:0] res_q;                      // the averaged pixel pair
    logic        loaded;                     // the tile has content in the lanes (loaded or started)
    logic        discard;                    // descriptor: the frame's tiles start with color 0, no load
    logic        offscreen;                  // descriptor: the frame is not shown (SPEC §4.3, FRAME_END A bit 1)
    // per buffer: a finished tile waiting for its resolve
    logic [1:0]  res_pend;
    logic [31:0] res_base [2];               // byte address of its first row
    logic [5:0]  res_rows [2], res_cols [2];
    // the resolve
    logic        rs_run;                     // reading the tile of buffer rq
    logic [5:0]  rs_rows, rs_nb;             // its rows, pixel pairs per row
    logic [2:0]  rs_p;                       // a read's data: in the banks, out of the lanes, averaged
    logic [1:0]  rs_age;                     // clocks until a just finished tile's buffer state holds
    logic        wo_go, wo_run;              // write engine: start (with the tile's rows), running
    // clear sweep
    logic [11:0] cx0, cy0, cx1, cy1;         // tile-local rectangle, exclusive ends
    logic [5:0]  cl_y;
    logic [4:0]  cl_i, cl_i0, cl_i1;
    logic        cl_issue_done;
    logic [9:0]  cl_a1, cl_a2, cl_a3;
    logic [1:0]  cl_v1, cl_v2, cl_v3;        // per lane: pixel inside the rectangle
    logic [3:0]  cl_wait;

    // size of level k in lines (SPEC §8.1, §8.2): blocks per row times block rows, from the
    // descriptor's word 1 (log2 width, height, format)
    function automatic logic [25:0] lvl_size(input logic [31:0] d1, input logic [3:0] k);
        logic [3:0] lw, lh, bw, bh, ew, eh;
        logic [2:0] f;
        f = d1[14:12];
        lw = d1[3:0]; lh = d1[7:4];
        bw = (f == 3'd0) ? 4'd2 : 4'd3;                                   // log2 block width
        bh = (f == 3'd4 || f == 3'd5 || f == 3'd7) ? 4'd3 : 4'd2;          // log2 block height
        ew = (lw > k + bw) ? lw - k - bw : 4'd0;                           // log2 blocks per row
        eh = (lh > k + bh) ? lh - k - bh : 4'd0;
        // the shift amount is sized by itself: a 4-bit sum wraps at 16 (a level of 2^16 blocks,
        // 1024 x 1024 RGBA8888) and put every later level inside level 0
        return 26'd1 << (5'(ew) + 5'(eh));
    endfunction

    `include "vr2_level.svh"
    // SPEC_VR2 §6.7 (R5, PV17): a pixel's depth for the tile buffer from its W mantissa ({sign, 27-bit magnitude}, as
    // the stepper gives it to the divider) and the record's exponent: value m 2^(ew - 26) as binary32's exponent and
    // first 16 fraction bits, rounded down; 0 below 2^-126, {254, 0xFFFF} from 2^128 on
    function automatic logic [23:0] wcode(input logic [27:0] pw, input logic [7:0] ew);
        logic [4:0]  p;
        logic signed [9:0] e;
        logic [26:0] n;
        p = 5'd0;
        for (int b = 0; b < 27; b++) if (pw[b]) p = 5'(b);
        n = pw[26:0] << (5'd26 - p);                           // the leading one at bit 26
        e = $signed({5'd0, p}) + $signed({{2{ew[7]}}, ew}) + 10'sd101;
        if (e <= 10'sd0) return 24'd0;
        if (e >= 10'sd255) return 24'hFE_FFFF;
        return {e[7:0], n[25:10]};
    endfunction
    // the background's depth in that form (binary32 bits 30-7; negative or below 2^-126: 0)
    wire [23:0] bg_code = (bg_depth[31] || bg_depth[30:23] == 8'd0) ? 24'd0 : bg_depth[30:7];

    function automatic logic [31:0] fb_to_rgba(input logic [31:0] w);   // 0xAARRGGBB -> {a, b, g, r}
        return {w[31:24], w[7:0], w[15:8], w[23:16]};
    endfunction

    function automatic logic [31:0] resolve(input logic [127:0] s, input logic ms);   // -> 0xAARRGGBB
        logic [9:0] acc [4];
        logic [7:0] ch [4];
        for (int c = 0; c < 4; c++) begin
            acc[c] = 10'(s[8*c +: 8]) + 10'(s[32 + 8*c +: 8]) + 10'd1;       // two samples (SPEC §9.12, D29)
            ch[c]  = ms ? acc[c][8:1] : s[8*c +: 8];
        end
        return {ch[3], ch[0], ch[1], ch[2]};
    endfunction

    // stencil / depth / color merge for a clear (model clear_tile)
    function automatic logic [255:0] clear_merge(input logic [127:0] oc, input logic [127:0] oz,
                                                 input logic [2:0] m, input logic [31:0] cc, input logic [3:0] cmask,
                                                 input logic dwr, input logic [23:0] cd, input logic [7:0] cs,
                                                 input logic [7:0] swm);
        logic [127:0] nc, nz;
        nc = oc; nz = oz;
        for (int k = 0; k < 4; k++) begin
            if (m[0]) for (int c = 0; c < 4; c++) if (cmask[c]) nc[32*k + 8*c +: 8] = cc[8*c +: 8];
            if (m[1] && dwr) nz[32*k +: 24] = cd;
            if (m[2]) nz[32*k + 24 +: 8] = (oz[32*k + 24 +: 8] & ~swm) | (cs & swm);
        end
        return {nz, nc};
    endfunction

    assign busy = (state != S_IDLE);
    assign out_fb_base = fb_base;
    assign out_fb_w = fb_w;
    assign out_fb_h = fb_h;
    assign out_fb_stride = fb_stride[13:0];
    assign out_offscreen = offscreen;

    always_ff @(posedge clk) begin
        done <= 1'b0; prep_start <= 1'b0; rf_start <= 1'b0; item_valid <= 1'b0; item_last <= 1'b0; rec_load <= 1'b0; st_wr <= 1'b0;
        rb_wr <= 1'b0; wo_go <= 1'b0; lb_we <= 1'b0;
        tex_inval <= 1'b0;
        dir_we[0] <= 1'b0; dir_we[1] <= 1'b0;
        if (state != S_IDLE) stat_cycles <= stat_cycles + 32'd1;
        stat_pixels <= stat_pixels + 32'(fifo_pop[0] && !fifo_dout[0][144]) + 32'(fifo_pop[1] && !fifo_dout[1][144]);

        // ---- a state snapshot's groups (words 3 sn_g .. 3 sn_g + 2), into the sequencer's copy: from
        // the record's first group on, nothing reads that copy before the record ends ----
        if (sf_take) begin
            for (int i = 0; i < 3; i++) begin
                logic [4:0] j;
                j = 5'(3 * sn_g) + 5'(i);
                if (j < 5'd16) begin
                    regs[{j[3:0], 1'b0}] <= sf_d[64*i +: 32];
                    regs[{j[3:0], 1'b1}] <= sf_d[64*i + 32 +: 32];
                end else begin
                    tdesc[j[2]][{j[1:0], 1'b0}] <= sf_d[64*i +: 32];
                    tdesc[j[2]][{j[1:0], 1'b1}] <= sf_d[64*i + 32 +: 32];
                end
            end
            sn_g <= sn_g + 4'd1;
        end
        // ---- generic: drop the command once accepted; count beats ----
        if (cmd_accept && ddr_rd) ddr_rd <= 1'b0;
        if (rx_beat) begin
            rx_left <= rx_left - 8'd1;
            rx_k <= rx_k + 8'd1;
            if (rx_left == 8'd1) rx_busy <= 1'b0;
        end

        // ---- frame start: every entry unwritten ----
        if (inv_run) begin
            inv_a <= inv_a + 10'd1;
            if (inv_a == 10'h3FF) inv_run <= 1'b0;
        end

        // ---- the sort buffers' flush of a finished tile's buffer: once its fragments are all inserted (none in the
        // stepper or lanes, none in the queues, the last landed), both lanes' at once; the resolve waits for its jobs ----
        fl_go <= 1'b0;
        vw_fstart <= 1'b0; vw_tstart <= 1'b0;
        if (!buf_done[cur_buf]) vz_age <= 3'd0;
        else if (vz_age != 3'd7) vz_age <= vz_age + 3'd1;
        if (fl_age != 3'd0) fl_age <= fl_age - 3'd1;
        for (int b = 0; b < 2; b++)
            if (fl_wait[b] && fl_age == 3'd0 && !fl_go && !sb_flbusy[0] && !sb_flbusy[1]) fl_wait[b] <= 1'b0;
        // (rs_age: the stepper reports a record loaded just before a tile's end a few clocks late, as for the resolve)
        if (!fl_go && fl_wait == 2'b00 && fl_age == 3'd0 && !sb_flbusy[0] && !sb_flbusy[1] && rs_age == 2'd0) begin
            logic fb;                          // the buffer to flush: the one whose tile ended first (rq's turn)
            fb = fl_need[rq] ? rq : !rq;
            if (fl_need[fb] && buf_done[fb] && sb_quiet[0][fb] && sb_quiet[1][fb]) begin
                fl_go <= 1'b1; fl_b <= fb; fl_need[fb] <= 1'b0; fl_wait[fb] <= 1'b1; fl_age <= 3'd4;
            end
        end
        if (rst) begin
            fl_need <= 2'b00; fl_wait <= 2'b00; fl_go <= 1'b0; fl_age <= 3'd0;
            vw_ld_valid <= 1'b0; vol_used <= 2'b00; sh_run <= 1'b0; vz_age <= 3'd0;
        end
        // the level bases in two steps (timing): the offset from the descriptor, then the address
        lv1_v <= lvq_v; lv1_k <= lvq_k; lvq_v <= 1'b0;
        lv1_a <= vr2_level_a(tdesc[0][0], tdesc[0][1], lvq_k, vram_big);
        if (lv1_v) begin
            lb_we <= 1'b1; lb_level <= lv1_k;
            lb_data[0] <= vr2_level_b(lv1_a, vram_at, vram_big); lb_data[1] <= 32'd0;
        end
        if (rst) begin lvq_v <= 1'b0; lv1_v <= 1'b0; end
        // ---- the resolve, beside the sequencer: once a finished tile's last pixel is written and
        // the write engine is free, rows x pixel pairs of its buffer are read between pixels ----
        if (rs_age != 2'd0) rs_age <= rs_age - 2'd1;
        // the resolve yields the lanes' read port to pixels where a lost lane clock costs: the
        // lanes behind, or a state slot draining (TIMING.md §3.8)
        rs_urg <= (state == S_LDEC) || (state == S_LDRAIN) || (state == S_CLEAR_DRAIN) || (state == S_FENCE);
        begin
            logic nrd;
            nrd = rs_rd;
            if (!rs_run) begin
                if (res_pend[rq] && buf_done[rq] && rs_age == 2'd0 && !wo_run && !wo_go && !dir_req && !inv_run &&
                    !fl_need[rq] && !fl_wait[rq] && sb_jobs0[0][rq] && sb_jobs0[1][rq]) begin
                    rs_run <= 1'b1; nrd = 1'b1; rs_row <= 6'd0; rs_i <= 6'd0;
                    rs_rows <= res_rows[rq]; rs_nb <= (res_cols[rq] + 6'd1) >> 1;
                    wo_go <= 1'b1;
                end
            end else if (rs_go) begin
                if (rs_i + 6'd1 == rs_nb) begin
                    rs_i <= 6'd0;
                    if (rs_row + 6'd1 == rs_rows) nrd = 1'b0;
                    else rs_row <= rs_row + 6'd1;
                end else rs_i <= rs_i + 6'd1;
            end
            rs_rd <= nrd;
            rs_take <= nrd && (rs_urg || (!lane_front[0] && !fifo_dvalid[0] && !lane_front[1] && !fifo_dvalid[1]) ||
                               (state != S_SNAP_SLOT && fifo_count[0] < 10'd32 && fifo_count[1] < 10'd32));
        end
        if (rs_run) begin
            if (!rs_rd && rs_p == 3'd0) begin
                rs_run <= 1'b0;
                res_pend[rq] <= 1'b0;
                rq <= !rq;
            end
        end
        rs_p <= {rs_p[1:0], rs_go};
        if (rs_p[1]) res_q <= {resolve(dir_color_q[1], msaa), resolve(dir_color_q[0], msaa)};
        if (rs_p[2]) begin rb_wr <= 1'b1; rb_din <= res_q; end

        case (state)
        // ----------------------------------------------------------
        S_IDLE: if (start) begin
            stat_cycles <= 32'd0;
            vw_fstart <= 1'b1; vol_used <= 2'b00;
            tex_inval <= 1'b1;
            inv_run <= 1'b1; inv_a <= 10'd0; g_cur[0] <= 10'd0; g_cur[1] <= 10'd0;
            ddr_rd <= 1'b1; ddr_addr <= desc_addr[31:3]; ddr_burstcnt <= 8'd8;
            rx_left <= 8'd8; rx_k <= 8'd0; rx_busy <= 1'b1;
            state_valid <= 1'b0;
            state <= S_DESC;
        end
        S_DESC: begin
            if (rx_beat && rx_k[2:0] == 3'd0) bad_desc <= (sq_dout[31:0] != 32'h4652_4D50);
            // the framebuffer parameters are taken only from a descriptor with the magic word
            if (rx_beat && rx_k[2:0] != 3'd0 && !bad_desc) case (rx_k[2:0])
                3'd1: begin fb_base <= sq_dout[31:0]; fb_w <= sq_dout[43:32]; fb_h <= sq_dout[59:48]; end
                3'd2: begin fb_stride <= sq_dout[31:0]; msaa <= 1'b0; discard <= sq_dout[33]; offscreen <= sq_dout[34]; end   // VR2: one sample a pixel
                3'd3: begin table_base <= sq_dout[31:0]; tiles_x <= sq_dout[47:32]; tiles_y <= sq_dout[63:48]; end
                3'd4: state_base <= sq_dout[31:0];
                3'd5: begin fence_addr <= sq_dout[31:0]; fence_val <= sq_dout[63:32]; end
                default: ;
            endcase
            if (!rx_busy) begin
                ty <= 16'd0; tile_row_base <= fb_base;
                rf_start <= !bad_desc;
                state <= bad_desc ? S_DONE : S_TILE;
            end
        end
        // ----------------------------------------------------------
        // ---- the next tile with records, from the record reader (its row base one tile row a clock) ----
        S_TILE: if (rf_cv) begin
            if (rf_kind == 2'd3) state <= S_FENCE;
            else if (16'(rf_ty) != ty) begin
                ty <= ty + 16'd1;
                tile_row_base <= tile_row_base + (fb_stride <<< 5);
            end else begin
                logic [11:0] cw, ch;
                cw = fb_w - {rf_tx[6:0], 5'd0}; ch = fb_h - {rf_ty[6:0], 5'd0};
                tx <= 16'(rf_tx);
                tile_x0 <= {rf_tx, 5'd0}; tile_y0 <= {rf_ty, 5'd0};
                cols <= (cw > 12'd32) ? 6'd32 : 6'(cw);
                rows <= (ch > 12'd32) ? 6'd32 : 6'(ch);
                issued <= 1'b0; loaded <= 1'b0;
                empty <= 1'b0;
                stat_tiles <= stat_tiles + 32'd1;
                state <= S_ENTRY;
            end
        end
        // ---- load the tile: one read burst per row, two pixels per beat ----
        S_LOAD: begin
            if (!issued) begin
                if (row == rows) begin
                    dir_mode <= 1'b0; loaded <= 1'b1;
                    state <= (r_kind == 4'd1) ? S_CLEAR_DRAIN : S_REC_LOAD;
                end else begin
                    ddr_rd <= 1'b1; ddr_addr <= row_addr[31:3]; ddr_burstcnt <= 8'((cols + 6'd1) >> 1);
                    rx_left <= 8'((cols + 6'd1) >> 1); rx_k <= 8'd0; rx_busy <= 1'b1;
                    issued <= 1'b1;
                end
            end else begin
                if (rx_beat) begin
                    for (int i = 0; i < 2; i++) begin
                        logic [31:0] c;
                        c = fb_to_rgba(ld_dout[32*i +: 32]);
                        dir_we[i]    <= 1'b1;
                        dir_color[i] <= {c, c, c, c};
                        dir_zs[i]    <= {4{8'd0, 24'hFF_FFFF}};
                    end
                    dir_waddr <= {cur_buf, row[4:0], rx_k[3:0]};
                end
                if (!rx_busy && !rx_beat) begin
                    row <= row + 6'd1; issued <= 1'b0;
                    row_addr <= row_addr + fb_stride;
                end
            end
        end
        // ---- the tile's next record, or its end ----
        S_ENTRY: if (rf_cv) begin
            if (rf_kind == 2'd2) state <= S_TEND;
            else begin
                r_left <= 8'd1;                // the header's group; it tells the rest
                r_snap <= 1'b0; sn_g <= 4'd0;
                stat_records <= stat_records + 32'd1;
                state <= S_REC;
            end
        end
        // ---- receive a record, a group of three words a clock; stream its items into record_prep ----
        S_REC: begin
            if (rg_v) begin
                logic [63:0] w0, w1, w2, w;
                w0 = rg[63:0]; w1 = rg[127:64]; w2 = rg[191:128];
                w = rg[64*es +: 64];
                case (rg_k)
                    4'd0: begin
                        r_kind <= w0[3:0]; r_cmask <= w0[10:8]; r_tl <= w0[12:10]; r_tex <= w0[9:8];
                        r_vnum <= {w0[63:56], w0[15:14]}; r_vset <= w0[13];
                        r_state <= w0[31:16]; r_bx0 <= w0[43:32]; r_by0 <= w0[55:44];
                        // a new state: its snapshot comes from the record reader, which read it
                        // ahead for the same records (the index differs from the record's before)
                        r_snap <= !state_valid || cur_state != w0[31:16];
                        r_bx1 <= w1[11:0]; r_by1 <= w1[23:12];
                        r_ew <= w1[31:24];
                        r_ec[0] <= w1[39:32]; r_ec[1] <= w1[47:40]; r_ec[2] <= w1[55:48]; r_ec[3] <= w1[63:56];
                        // the box clipped to this tile (one compare and select each)
                        q_a <= (w0[43:32] > tile_x0) ? w0[43:32] : tile_x0;
                        q_b <= (w0[55:44] > tile_y0) ? w0[55:44] : tile_y0;
                        q_c <= (w1[11:0] < tile_x0 + 12'd32) ? w1[11:0] : tile_x0 + 12'd32;
                        q_d <= (w1[23:12] < tile_y0 + 12'd32) ? w1[23:12] : tile_y0 + 12'd32;
                        r_ec[4] <= w2[7:0];
                        r_es[0] <= w2[15:8]; r_es[1] <= w2[23:16]; r_es[2] <= w2[31:24]; r_es[3] <= w2[39:32];
                    end
                    4'd1: begin
                        r_e[0] <= w0; r_e[1] <= w1; r_e[2] <= w2;
                        if (r_kind == 4'd0) prep_start <= 1'b1;
                        // first and last quads of the clipped box
                        r_qx0 <= {q_a[11:1], 1'b0}; r_qy0 <= {q_b[11:1], 1'b0};
                        // a modifier volume's triangle: prepared from the tile's first column (the volume walk's frame)
                        if (r_kind == 4'd2) begin prep_start <= 1'b1; r_qx0 <= tile_x0; end
                        r_qx1 <= {q_c[11:1] - (q_c[0] ? 11'd0 : 11'd1), 1'b0};
                        r_qy1 <= {q_d[11:1] - (q_d[0] ? 11'd0 : 11'd1), 1'b0};
                    end
                    4'd2: begin
                        r_dedx[es] <= w[23:0];
                        r_dedy[es] <= w[55:32];
                        item_valid <= 1'b1; item_idx <= 5'(es);
                        item_c0 <= 48'(r_e[es]);
                        item_c1 <= 48'($signed(w[31:0]));
                        item_c2 <= 48'($signed(w[63:32]));
                    end
                    default: begin
                        // plane rg_k - 3 as the stepper's plane rg_pp (decoded in R0); its slopes
                        // are written below
                        item_valid <= 1'b1;
                        if (!rg_pair) begin
                            item_idx <= 5'd3 + 5'(rg_pp); item_last <= rg_lastp;
                            item_c0 <= w0[47:0]; item_c1 <= w1[47:0]; item_c2 <= w2[47:0];
                        end else if (es == 2'd0) begin      // a pair's first plane: the words' low halves
                            item_idx <= 5'd3 + 5'(rg_pp); item_last <= rg_lastp && !rg_two;
                            item_c0 <= 48'($signed(w0[31:0])); item_c1 <= 48'($signed(w1[31:0]));
                            item_c2 <= 48'($signed(w2[31:0]));
                        end else begin                      // its second: their high halves
                            item_idx <= 5'd3 + 5'(rg_pb); item_last <= rg_lastp;
                            item_c0 <= 48'($signed(w0[63:32])); item_c1 <= 48'($signed(w1[63:32]));
                            item_c2 <= 48'($signed(w2[63:32]));
                        end
                    end
                endcase
            end
            // the header's group gives the record's length: a clear is that group alone, a
            // triangle 10 groups, 2 more per textured stage
            // VR2's packed record: 6 more groups, 2 more with texture coordinates, 2 more with the offset colour; a
            // modifier volume's triangle (kind 2) 3 more: its edges and the W plane
            if (rf_take) r_left <= (g_k == 4'd0) ? ((rf_d[3:0] == 4'd1) ? 8'd0 : (rf_d[3:0] == 4'd2) ? 8'd3 :
                                                    8'd6 + (rf_d[8] ? 8'd2 : 8'd0) + (rf_d[9] ? 8'd2 : 8'd0))
                                                 : r_left - 8'd1;
            if (r_left == 8'd0 && !rg_v) state <= S_REC_END;
        end
        S_REC_END: begin
            // persp constants: m_c = 61 - E_c + E_w, m_t = 68 - E_s + E_w; the record's texture stages
            for (int i = 0; i < 5; i++) r_tag[8*i +: 8] <= 8'(8'sd61 - r_ec[i] + r_ew);
            for (int i = 0; i < 4; i++) r_tag[40 + 8*i +: 8] <= 8'(8'sd68 - r_es[i] + r_ew);
            r_tag[TAGW-1 -: 2] <= (r_kind == 4'd0) ? r_tex : 2'b00;
            r_tag[7:0] <= r_ew;                // VR2: the W exponent for the depth code (r's m_c is unused, D28)
            if (r_snap) state <= S_SNAP;
            else if (!loaded) state <= S_LDEC;
            else if (r_kind == 4'd1) state <= S_CLEAR_DEC;
            else state <= S_REC_LOAD;
        end
        // ---- state snapshot: into regs and tdesc as its groups come (nothing in flight reads
        // them), then into the other slot's tables once that slot's last pixel has left ----
        S_SNAP: if (sn_g == 4'd8) state <= S_SNAP_SLOT;
        S_SNAP_SLOT: begin
            // the levels the texture unit can read: up to max_level of either stage (tex_lod
            // clamps), at most the 12 the bases are kept for
            logic [3:0] ml;
            ml = (tc_maxlvl[0] > tc_maxlvl[1]) ? tc_maxlvl[0] : tc_maxlvl[1];
            lv_last <= (ml > 4'd11) ? 4'd11 : ml;
            if (slot_free[cur_slot + 2'd1]) begin
                nsl <= cur_slot + 2'd1;
                state <= S_SNAP_WR;
            end
        end
        S_SNAP_WR: begin
            st_wr <= 1'b1;                     // fog/alpha and lane state into slot nsl
            slot_sort[nsl] <= regs[2][8] && !presort;
            cur_state <= r_state; state_valid <= 1'b1;
            lvq_v <= 1'b1; lvq_k <= 4'd0;      // the level's address two clocks on (lv1, then lb_we)
            lv_k <= 4'd1;
            state <= S_LVL;
        end
        // ---- texture level bases: level k+1 starts after level k (SPEC §8.1, §8.2); one level a
        // clock, the size of the next level beside the sum ----
        S_LVL: begin
            if (lv_k <= lv_last) begin
                lvq_v <= 1'b1; lvq_k <= lv_k;
                lv_k <= lv_k + 4'd1;
            end else begin
                // the slot's texture configuration; from now on records use the new slot
                for (int st = 0; st < 2; st++) begin
                    ts_log2w[{nsl, st[0]}] <= tc_log2w[st]; ts_log2h[{nsl, st[0]}] <= tc_log2h[st];
                    ts_maxlvl[{nsl, st[0]}] <= tc_maxlvl[st]; ts_fmt[{nsl, st[0]}] <= tc_fmt[st];
                    ts_wraps[{nsl, st[0]}] <= tc_wraps[st]; ts_wrapt[{nsl, st[0]}] <= tc_wrapt[st];
                    ts_minf[{nsl, st[0]}] <= tc_minf[st]; ts_magf[{nsl, st[0]}] <= tc_magf[st];
                    ts_bias[{nsl, st[0]}] <= tc_bias[st];
                    ts_env_rgb[{nsl, st[0]}] <= tc_env_rgb[st]; ts_env_a[{nsl, st[0]}] <= tc_env_a[st];
                    ts_envc[{nsl, st[0]}] <= tc_envc[st];
                    ts_cls[{nsl, st[0]}] <= st ? 3'd0 : tdesc[0][1][30:28];
                    ts_row[{nsl, st[0]}] <= st ? 11'd0 : tdesc[0][2][10:0];
                    ts_pal[{nsl, st[0]}] <= st ? 10'd0 : tdesc[0][2][25:16];
                end
                ts_cb[nsl] <= 29'(vram_at >> 3) + {8'd0, tdesc[0][0][20] & vram_big, tdesc[0][0][19:0]};
                cur_slot <= nsl;
                state <= !loaded ? S_LDEC : (r_kind == 4'd1) ? S_CLEAR_DEC : S_REC_LOAD;
            end
        end
        // ---- triangle: wait for record_prep and a free walker/stepper ----
        S_REC_LOAD: begin
            // a modifier volume's triangle (kind 2): to the walk once the tile's pixels are all in (the depth copy
            // three clocks behind the lanes' writes); a record after the tile's volumes: their shading first
            if (r_kind == 4'd2) begin
                // (from its first edge's start value on: the volume walk takes an edge a clock, as record_prep stores
                // them, and the W plane's four clocks after its first, which record_prep has stored by then: its
                // item left at least two clocks before this state. Until 2026-12-08 the hand-over began with
                // record_prep's end, six clocks later a triangle)
                if (prep_e0 && !vw_ld_valid && vz_age >= 3'd5) vw_ld_valid <= 1'b1;
                if (vw_ld_valid && vw_ld_ready) begin
                    vw_ld_valid <= 1'b0; vol_used[cur_buf] <= 1'b1;
                    state <= S_ENTRY;
                end
            end else if (vol_used[cur_buf]) begin
                sh_ret <= S_REC_LOAD;
                state <= S_SHADE;
            end else
            if (prep_done_seen && w_ready && s_ready && !zc_dpend) begin
                rec_load <= 1'b1; pristine <= 1'b0;
                // a depth function that can raise the depth: no early rejection in the tile from now on
                if (regs[3][0] && regs[3][4] && regs[3][3:1] >= 3'd4) ez_inc[cur_buf] <= 1'b1;
                state <= S_ENTRY;
            end
        end
        // ---- the tile's first record: the tile takes the other buffer once the tile before the
        // last one has left it; load the tile unless it is a full color clear; under DISCARD never:
        // any clear of the whole tile is merged into the start value ----
        S_LDEC: if (!res_pend[!cur_buf] && !inv_run) begin
            logic [11:0] sx0, sy0, sx1, sy1;
            logic        whole, fill;
            logic [255:0] sv;
            sx0 = regs[0][11:0]; sy0 = regs[0][27:16]; sx1 = regs[1][11:0]; sy1 = regs[1][27:16];
            if (regs[1][15:12] != 4'd0) sx1 = 12'hFFF;       // scissor max beyond 4095: unlimited
            if (regs[1][31:28] != 4'd0) sy1 = 12'hFFF;
            whole = (r_kind == 4'd1) && sx0 <= tile_x0 && sy0 <= tile_y0 &&
                    sx1 >= tile_x0 + 12'(cols) && sy1 >= tile_y0 + 12'(rows);
            fill = discard || (whole && r_cmask[0] && regs[12][3:0] == 4'hF);
            // every sample alike; the area outside the framebuffer that the scissor may leave out
            // is never written out
            sv = clear_merge(128'd0, {4{8'd0, 24'hFF_FFFF}}, whole ? r_cmask : 3'b000, regs[24],
                             regs[12][3:0], regs[3][4], regs[25][23:0], regs[26][7:0], regs[6][31:24]);
            // VR2: every tile starts from the background (R4), never from the framebuffer
            sv[31:0] = fb_to_rgba(bg_col); sv[128 +: 32] = {8'd0, bg_code};
            fill = 1'b1;
            cur_buf <= !cur_buf;
            vw_tstart <= 1'b1; vw_tbuf <= !cur_buf;   // the walk's new tile in the buffer
            g_cur[!cur_buf] <= g_cur[!cur_buf] + 10'd1;
            ez_inc[!cur_buf] <= 1'b0;
            g_color[!cur_buf] <= sv[31:0]; g_zs[!cur_buf] <= sv[128 +: 32];
            pristine <= fill;
            if (fill) begin
                loaded <= 1'b1;
                if (whole) state <= S_ENTRY;
                else if (empty) state <= S_TEND;
                else state <= (r_kind == 4'd1) ? S_CLEAR_DRAIN : S_REC_LOAD;
            end else begin
                row <= 6'd0; issued <= 1'b0;
                row_addr <= tile_row_base + {18'd0, tile_x0, 2'b00};
                state <= S_LDRAIN;
            end
        end
        // ---- a load writes through the direct ports: the pipeline drains, the resolve stops ----
        S_LDRAIN: if (drained && !rs_run) begin
            dir_mode <= 1'b1;
            state <= S_LOAD;
        end
        // ---- clear: merged into the start value while the tile holds nothing else and the
        // clear covers it (decided a clock ahead), otherwise drain, then read-modify-write
        // over the rectangle ----
        S_CLEAR_DEC: begin
            logic [11:0] sx0, sy0, sx1, sy1;
            sx0 = regs[0][11:0]; sy0 = regs[0][27:16]; sx1 = regs[1][11:0]; sy1 = regs[1][27:16];
            if (regs[1][15:12] != 4'd0) sx1 = 12'hFFF;       // scissor max beyond 4095: unlimited
            if (regs[1][31:28] != 4'd0) sy1 = 12'hFFF;
            cl_fold <= pristine && sx0 <= tile_x0 && sy0 <= tile_y0 &&
                       sx1 >= tile_x0 + 12'(cols) && sy1 >= tile_y0 + 12'(rows);
            state <= S_CLEAR_FOLD;
        end
        S_CLEAR_FOLD: begin
            if (cl_fold) begin
                logic [255:0] sv;
                sv = clear_merge({4{g_color[cur_buf]}}, {4{g_zs[cur_buf]}}, r_cmask, regs[24], regs[12][3:0],
                                 regs[3][4], regs[25][23:0], regs[26][7:0], regs[6][31:24]);
                g_color[cur_buf] <= sv[31:0]; g_zs[cur_buf] <= sv[128 +: 32];
                state <= S_ENTRY;
            end else state <= S_CLEAR_DRAIN;
        end
        S_CLEAR_DRAIN: if (drained && !rs_run) begin
            logic [11:0] sx0, sy0, sx1, sy1, a, b, c, d;
            sx0 = regs[0][11:0]; sy0 = regs[0][27:16]; sx1 = regs[1][11:0]; sy1 = regs[1][27:16];
            if (regs[1][15:12] != 4'd0) sx1 = 12'hFFF;       // scissor max beyond 4095: unlimited
            if (regs[1][31:28] != 4'd0) sy1 = 12'hFFF;
            a = (sx0 > tile_x0) ? sx0 - tile_x0 : 12'd0;
            b = (sy0 > tile_y0) ? sy0 - tile_y0 : 12'd0;
            c = (sx1 < tile_x0 + 12'd32) ? ((sx1 > tile_x0) ? sx1 - tile_x0 : 12'd0) : 12'd32;
            d = (sy1 < tile_y0 + 12'd32) ? ((sy1 > tile_y0) ? sy1 - tile_y0 : 12'd0) : 12'd32;
            cx0 <= a; cy0 <= b; cx1 <= c; cy1 <= d;
            state <= S_CLEAR_SET;
        end
        S_CLEAR_SET: begin
            pristine <= 1'b0;
            cl_y <= 6'(cy0); cl_i <= cx0[5:1]; cl_i0 <= cx0[5:1]; cl_i1 <= 5'((cx1 - 12'd1) >> 1);
            cl_issue_done <= (cx0 >= cx1) || (cy0 >= cy1);
            cl_v1 <= 2'b00; cl_v2 <= 2'b00; cl_v3 <= 2'b00; cl_wait <= 4'd0;
            dir_mode <= 1'b1;
            state <= S_CLEAR;
        end
        S_CLEAR: begin
            // stage 0: read address; stage 2: merge and write
            if (!cl_issue_done) begin
                logic [11:0] x0, x1;
                dir_raddr <= {cur_buf, cl_y[4:0], cl_i[3:0]};
                x0 = {6'd0, cl_i, 1'b0}; x1 = x0 + 12'd1;
                cl_a1 <= {cur_buf, cl_y[4:0], cl_i[3:0]};
                cl_v1 <= {(x1 >= cx0) && (x1 < cx1), (x0 >= cx0) && (x0 < cx1)};
                if (cl_i == cl_i1) begin
                    cl_i <= cl_i0;
                    if (cl_y + 6'd1 >= 6'(cy1)) cl_issue_done <= 1'b1;
                    else cl_y <= cl_y + 6'd1;
                end else begin
                    cl_i <= cl_i + 5'd1;
                end
            end else begin
                cl_v1 <= 2'b00;
                cl_wait <= cl_wait + 4'd1;
            end
            cl_a2 <= cl_a1; cl_v2 <= cl_v1;
            cl_a3 <= cl_a2; cl_v3 <= cl_v2;
            // dir_raddr is registered, the RAM registers it again, and the lane's data
            // register follows: the data for cl_a3's address is in dir_*_q now
            dir_waddr <= cl_a3;
            for (int i = 0; i < 2; i++) begin
                logic [255:0] m;
                m = clear_merge(dir_color_q[i], dir_zs_q[i], r_cmask, regs[24], regs[12][3:0], regs[3][4],
                                regs[25][23:0], regs[26][7:0], regs[6][31:24]);
                dir_we[i] <= cl_v3[i];
                dir_color[i] <= m[127:0];
                dir_zs[i] <= m[255:128];
            end
            if (cl_issue_done && cl_wait == 4'd6) begin
                dir_mode <= 1'b0;
                state <= S_ENTRY;
            end
        end
        // ---- tile end: the tile waits in its buffer for the resolve; the next tile goes on ----
        S_TEND: if (sh_due) begin
            sh_ret <= S_TEND;
            state <= S_SHADE;
        end else begin
            if (loaded) begin
                res_pend[cur_buf] <= 1'b1;
                fl_need[cur_buf] <= 1'b1;
                res_base[cur_buf] <= tile_row_base + {18'd0, tile_x0, 2'b00};
                res_rows[cur_buf] <= rows; res_cols[cur_buf] <= cols;
                rs_age <= 2'd3;
            end
            state <= S_TILE;
            // VR2: a tile with no records (the record reader gives every tile) still shows the background
            if (!loaded) begin
                empty <= 1'b1;
                state <= S_LDEC;
            end
        end
        // ---- the tile's modifier volumes walked: in intensity mode (FPU_SHAD_SCALE bit 8) the shading pass, its jobs
        // written before the sequencer goes on (with the record after the volumes, or the tile's end) ----
        S_SHADE: begin
            if (!sh_run && !vw_ld_valid && !vw_busy[cur_buf]) begin
                if (shad_scale[8]) sh_run <= 1'b1;
                else begin vol_used[cur_buf] <= 1'b0; state <= sh_ret; end
            end
            // (the queues' counts, not their outputs: an entry is in a queue's memory for a clock before it is at
            // the output, vr2_sort_buf.sv's fl_end)
            if (sh_run && sh_issue_done && sh_pv == 4'd0 && sh_q_count[0] == 5'd0 && sh_q_count[1] == 5'd0 &&
                !sh_q_wr[0] && !sh_q_wr[1] &&
                sh_cnt[0] == 10'd0 && sh_cnt[1] == 10'd0 && !sh_take[0] && !sh_take[1]) begin
                sh_run <= 1'b0; vol_used[cur_buf] <= 1'b0; state <= sh_ret;
            end
        end
        S_FENCE: if (res_pend == 2'b00 && !rs_run && !wo_run && !wo_go) begin   // after the last write-out
            if (fence_addr == 32'd0) begin
                state <= S_DONE;
            end else begin
                ddr_we <= 1'b1; ddr_addr <= fence_addr[31:3]; ddr_burstcnt <= 8'd1;
                ddr_din <= {fence_val, fence_val}; ddr_be <= fence_addr[2] ? 8'hF0 : 8'h0F;
                if (ddr_we && !ddr_busy) begin
                    ddr_we <= 1'b0;
                    state <= S_DONE;
                end
            end
        end
        S_DONE: begin
            done <= 1'b1;
            state <= S_IDLE;
        end
        default: state <= S_IDLE;
        endcase
        if (rst) begin
            state <= S_IDLE; done <= 1'b0; ddr_rd <= 1'b0; ddr_we <= 1'b0; rx_left <= 8'd0; rx_busy <= 1'b0; r_snap <= 1'b0;
            prep_start <= 1'b0; item_valid <= 1'b0; item_last <= 1'b0; rec_load <= 1'b0; st_wr <= 1'b0; dir_mode <= 1'b0;
            rb_wr <= 1'b0; wo_go <= 1'b0; loaded <= 1'b0;
            ez_inc <= 2'b00;
            cur_buf <= 1'b1; rq <= 1'b0; res_pend <= 2'b00; rs_run <= 1'b0; rs_rd <= 1'b0; rs_take <= 1'b0; rs_p <= 3'd0; rs_age <= 2'd0;
            inv_run <= 1'b0; g_cur[0] <= 10'd0; g_cur[1] <= 10'd0;
            lb_we <= 1'b0; cur_slot <= 2'd0; nsl <= 2'd0;
            tex_inval <= 1'b0;
            dir_we[0] <= 1'b0; dir_we[1] <= 1'b0; state_valid <= 1'b0; bad_desc <= 1'b0;
            fb_base <= 32'h3000_0000; fb_w <= 12'd640; fb_h <= 12'd480; fb_stride <= 32'd2560;
            stat_tiles <= 32'd0; stat_records <= 32'd0; stat_pixels <= 32'd0; stat_cycles <= 32'd0;
        end
    end

    // R0: register each received record group with its position; the sequencer uses it in R1
    always_ff @(posedge clk) begin
        logic [3:0] p, mp;
        // planes: z, w, r, g, b, a, fog, then s, t of each textured stage; the stepper
        // keeps stage 0 in planes 7, 8 and stage 1 in 9, 10
        // VR2's packed record: after the edges' groups W (plane 1), the colours r g (2, 3) and b a (4, 5), with the
        // offset colour its r g (9, 10) and its b (11), then fog (6), then s and t (7, 8); no Z plane
        logic [3:0] kk, pb;
        logic       pair, two;
        p = g_k - 4'd3;
        kk = (r_tex[1] || p < 4'd3) ? p : p + 4'd2;
        pair = 1'b0; two = 1'b0; pb = 4'd0;
        case (kk)
            4'd0:    mp = 4'd1;
            4'd1:    begin mp = 4'd2;  pb = 4'd3;  pair = 1'b1; two = 1'b1; end
            4'd2:    begin mp = 4'd4;  pb = 4'd5;  pair = 1'b1; two = 1'b1; end
            4'd3:    begin mp = 4'd9;  pb = 4'd10; pair = 1'b1; two = 1'b1; end
            4'd4:    begin mp = 4'd11; pair = 1'b1; end
            4'd5:    mp = 4'd6;
            4'd6:    mp = 4'd7;
            default: mp = 4'd8;
        endcase
        rgp_pc <= '0;
        if (rf_take) begin
            rg_v <= 1'b1; rg <= rf_d; rg_k <= g_k; es <= 2'd0;
            rg_pp <= mp;
            rg_lastp <= (r_left == 8'd1);
            for (int c = 0; c < 3; c++) begin rg_p1[c] <= rf_d[127:64]; rg_p2[c] <= rf_d[191:128]; end
            rg_pair <= (g_k >= 4'd3) && pair; rg_two <= two; rg_pb <= pb;
            for (int q = 0; q <= NP; q++) rgp_pc[q] <= (g_k >= 4'd3) && (mp == 4'(q) || (two && pb == 4'(q)));
            g_k <= g_k + 4'd1;
        end else if (rg_v && rg_k == 4'd2 && es != 2'd2) begin
            es <= es + 2'd1;
        end else if (rg_v && rg_pair && rg_two && es == 2'd0) begin
            es <= 2'd1;
        end else begin
            rg_v <= 1'b0;
        end
        if (state == S_ENTRY) g_k <= 4'd0;
        if (rst) begin
            rg_v <= 1'b0; rgp_pc <= '0;
        end
    end

    // R1 of the plane slopes (the sequencer's S_REC takes the rest of the group)
    // VR2: as below, each plane from its group's copy, its slice fixed by the plane: a pair's first plane the words'
    // low halves, its second their high halves, the others 48 bits. (The first compile of the packed record wrote
    // them from `rg` and one copy: 1.4 ns short of the clock; with a stage more from a copy of `rg`, 0.9 ns short on
    // both stages, and the stepper's next-to-current slopes 1.25 ns, placed 32 columns apart.)
    always_ff @(posedge clk)
        for (int q = 0; q <= NP; q++) if (rgp_pc[q]) begin
            if (q == 2 || q == 4 || q == 9 || q == 11) begin
                r_pc1[q] <= 48'($signed(rg_p1[q / 4][31:0])); r_pc2[q] <= 48'($signed(rg_p2[q / 4][31:0]));
            end else if (q == 3 || q == 5 || q == 10) begin
                r_pc1[q] <= 48'($signed(rg_p1[q / 4][63:32])); r_pc2[q] <= 48'($signed(rg_p2[q / 4][63:32]));
            end else begin
                r_pc1[q] <= rg_p1[q / 4][47:0]; r_pc2[q] <= rg_p2[q / 4][47:0];
            end
        end

    // ==================================================================
    // Write engine: the resolved FIFO to the framebuffer, one burst per row,
    // each burst once its whole row is in the FIFO
    // ==================================================================
    logic [31:0] wo_row;                     // byte address of the next row
    logic [5:0]  wo_rows, wo_nb, wo_beat;    // rows left, beats per row, beat of the burst
    logic        wo_odd;                     // odd width: the last beat of a row writes one pixel
    always_ff @(posedge clk) begin
        if (!wo_run) begin
            if (wo_go) begin
                wo_run  <= 1'b1;
                wo_row  <= res_base[rq];
                wo_rows <= res_rows[rq]; wo_nb <= (res_cols[rq] + 6'd1) >> 1; wo_odd <= res_cols[rq][0];
            end
        end else if (!wo_we) begin
            if (wo_rows == 6'd0) wo_run <= 1'b0;
            else if (rb_count >= 10'(wo_nb)) begin
                wo_we <= 1'b1; wo_addr <= wo_row[31:3]; wo_bcnt <= 8'(wo_nb); wo_beat <= 6'd0;
                wo_be <= (wo_odd && wo_nb == 6'd1) ? 8'h0F : 8'hFF;
            end
        end else if (!wo_busy) begin
            if (wo_beat + 6'd1 == wo_nb) begin
                wo_we <= 1'b0;
                wo_rows <= wo_rows - 6'd1;
                wo_row <= wo_row + fb_stride;
            end else begin
                wo_beat <= wo_beat + 6'd1;
                wo_be <= (wo_odd && wo_beat + 6'd2 == wo_nb) ? 8'h0F : 8'hFF;
            end
        end
        if (rst) begin
            wo_run <= 1'b0; wo_we <= 1'b0;
        end
    end

    // record_prep completion for the current record (prep_done is a pulse)
    logic prep_done_seen;
    always_ff @(posedge clk) begin
        if (rst || prep_start) prep_done_seen <= 1'b0;
        else if (prep_done) prep_done_seen <= 1'b1;
    end
endmodule
