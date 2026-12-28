// core_top.sv - The Pinedra core as the MiSTer integration sees it
// (doc/CORE.md §5, §6): command processor, vertex fetch, triangle setup,
// binning and the tile renderer, sharing the framework's DDRAM port, and the
// scanout for the analog video port (§7), and the input bridge that hands
// keyboard, mouse and joystick to the programs on the ARM (§6).
//
// The host drives the core through the control block at CTRL (cmd_proc.sv):
// a command ring (SPEC §7) for hardware-binned frames, and the bring-up
// doorbell for frames it has binned itself.
//
// Safety: every DDR address is forced into the top 512 MB of the HPS SDRAM
// (bytes 0x2000_0000 .. 0x3FFF_FFFF, the region MiSTer leaves to the FPGA),
// so no command stream or descriptor, however corrupt, can write into
// Linux's memory.

module core_top #(
    parameter logic [31:0] CTRL = 32'h3100_0000,
    // the variant's level beside its tag "PVR2" (doc/SPEC_VR2.md §2, PV23): 1 = the parameters streamed, fields,
    // 16 MB of texture memory; 2 = the interface level's word at 0xC0, the analog picture's width from the OSD's
    // options, the core's own version at 0x58 (PV25). The shared parts are the GL core's identity level 20 (core
    // 1.6.0): the interface level every other program asks for (doc/CORE.md section 6, "Levels"), which the device
    // layer has as PND_VR2_SHARED (driver/src/dev.h). 3 = core 0.3.0, the shared parts at the GL core's identity
    // level 22 (its core 1.7.0): a program's own lines in the OSD (cmd_proc.sv, the framework's string), the 15 kHz
    // pixels taken where the scanout names them (vid_pe, the GL core's level 21), and without a level of their own
    // the interlaced modes' field sync at a line sync's beginning and the OSD on a turned screen
    parameter logic [31:0] VERSION = 32'd3,
    parameter logic [15:0] IFACE = 16'd22,
    // the core's version (SemVer, doc/DISTRIBUTION.md "Versions"), written after reset with the
    // identity into the control block's 0x58 (level 15 on): the V line of fpga/confstr/pinedra.txt
    // says the same, which fpga/mkconfstr.py checks at every compile. A new number is a new
    // design: it is set before a seed sweep, not after
    parameter logic [15:0] VER_MAJOR = 16'd0,
    parameter logic [15:0] VER_MINOR = 16'd3,
    parameter logic [15:0] VER_PATCH = 16'd0,     // 0.2.0: this core's own numbers from here (the builds of level 1 said
                                                  // 1.6.2, the GL core's the shared parts came from). MINOR is the level
                                                  // 0.2.1: the first line's count for main (fpga/own/vid_vmeter.sv)
                                                  // 0.2.3: the colour carrier alone for a board's own encoder
                                                  // 0.3.0: level 3 (VERSION above)
    parameter int POLL = 4096,
    parameter UCODE = "setup_ucode_vr2.hex",     // VR2's program set (rtl/setup/setup_ucode.py)
    parameter VR2_ROM = "../../rtl/vr2/vr2_fe_rom.hex"   // the VR2 front end's microcode (built with VR2)
) (
    input  logic        clk,
    input  logic        clk_2x,              // twice clk, from the same PLL, edge on edge (FRAMEWORK_INTERFACE.md 22);
                                             // used only when built with PND_TEX_DP (rtl/texture/tex_cache.sv)
    input  logic        rst,
    output logic        ddr_rd,
    output logic        ddr_we,
    output logic [28:0] ddr_addr,
    output logic [7:0]  ddr_burstcnt,
    output logic [63:0] ddr_din,
    output logic [7:0]  ddr_be,
    input  logic        ddr_busy,
    input  logic [63:0] ddr_dout,
    input  logic        ddr_dout_ready,
    output logic [31:0] fb_base,             // the framebuffer of the last finished frame
    output logic [11:0] fb_w, fb_h,
    output logic [13:0] fb_stride,
    output logic        rendering,
    input  logic        hdmi_vbl,            // the HDMI scaler's vertical blank (FB_VBL), any clock
    output logic        hdmi_wait,           // 1: do not end the frame's front porch yet (waiting for a frame)
    input  logic        hdmi_waits,          // constant: the output stage obeys hdmi_wait
    input  logic        vid_31k, vid_50hz,   // analog video mode (vr2_scanout.sv)
    input  logic [1:0]  vid_lines,
    input  logic        vsync_analog,        // the vertical sync follows the scanout, not HDMI (OSD)
    output logic [7:0]  vid_r, vid_g, vid_b,
    output logic        vid_hs, vid_vs, vid_de, vid_f1, vid_15k,
    output logic        vid_pe,              // the video outputs hold a new pixel (vr2_scanout.sv): the analog path's enable
    output logic        vid_retimed,         // pulse: the analog video's line or field length changed (a mode, a
                                             // program's refresh, CTRL + 0x70; core 1.4.0): the framework's "new
                                             // mode" (doc/FRAMEWORK_INTERFACE.md section 25), so that HDMI follows
    input  logic [10:0] ps2_key,             // hps_io's keyboard, mouse and joystick 0 (input_bridge.sv)
    input  logic [24:0] ps2_mouse,
    input  logic [15:0] ps2_mouse_ext,
    input  logic [31:0] joy,
    input  logic [15:0] joy_l, joy_r,
    input  logic [36:0] pad_ev,                  // MiSTer's pads 1 to 5 (identity level 20, core 1.6.0): the
                                                 // framework's events (input_bridge.sv)
    input  logic [63:0] status,              // hps_io's: the OSD's options (input_bridge.sv)
    // The OSD's lines hidden and options held by the ARM (identity level 16, core 1.2.0; CTRL +
    // 0x60 and 0x68, cmd_proc.sv; doc/FRAMEWORK_INTERFACE.md section 23): osd_hide is the mask
    // main asks for (0x2E). While an option bit the ARM holds differs from its value, the core
    // asks for its option word to be taken: opt_set high for one clock with opt_new, the option
    // word's bits 63:0 as they are with the held bits set (main then reads the word back, 0x29)
    output logic [15:0] osd_hide,
    // a program's own OSD lines (interface level 22), a character a clock for the framework's string (cmd_proc.sv,
    // CTRL + 0x3000 and 0x60 [23:16])
    output logic        str_we,
    output logic [9:0]  str_wa,
    output logic [7:0]  str_wd,
    output logic        opt_set,
    output logic [63:0] opt_new,
    // "Full screen" (option bit 7, the OSD's Video page; core 1.5.0): the framework reports no aspect
    // ratio for the picture while it is 1, so MiSTer's scaler fills the HDMI mode with it
    // (doc/FRAMEWORK_INTERFACE.md section 26); the analog scanout does not change
    output logic        pic_fill,
    output logic        alive,               // a program is there (cmd_proc.sv): no popup
    output logic        shown                // a frame has finished since reset: black before it
    ,
    // the analog picture's width (doc/VR2_RTL.md R8): to the framework's vid_width (100 - w percent); the analog video
    // clock's measure and the width its PLL has, for the status word +0x80 (cmd_proc.sv)
    output logic [4:0]  vid_width,
    input  logic [19:0] vclk_per,
    input  logic [4:0]  vclk_now,
    input  logic [2:0]  clk_code,            // the core's clock (FRAMEWORK_INTERFACE.md 8.2): 0 .. 4 for 100, 109.1, 120,
                                             // 133.3, 150 MHz (cmd_proc.sv: +0x80 [27:25])
    input  logic [19:0] clk_per,             // ... measured: its clocks in 2^16 of the board's 50 MHz (cmd_proc.sv, +0x88)
    // the analog video clock: the scanout's timing and outputs (vr2_scanout.sv; vid_* then of this clock)
    input  logic        clk_vid
);
    localparam int N = 9;                    // as below; 2 the VR2 parameter reader, 8 the VR2 frame loader
    logic [N-1:0] m_rd, m_we, m_busy, m_rdy;
    logic [28:0]  m_addr [N];
    logic [7:0]   m_bcnt [N], m_be [N];
    logic [63:0]  m_din [N];
    logic [28:0]  a_addr;

    // The read data leaves the f2sdram interface at one place on the die and fans out to readers
    // all over it: one register stage at the port (dq_data), then one copy per reader with its
    // ready, which the fitter places next to the reader (dont_merge: synthesis would fold
    // identical registers back into one). The renderer, which covers much of the die, takes
    // three: records and state snapshots (its record reader's), sequencer, tile load. The readers see a DDR two clocks
    // slower, nothing else changes.
    logic [63:0] dq_data;
    logic        dq_ready;
    logic [N-1:0] a_rdy;
    always_ff @(posedge clk) begin
        dq_data  <= ddr_dout;
        dq_ready <= ddr_dout_ready && !rst;
    end
    (* dont_merge *) logic [63:0] dq_ren, dq_rsq, dq_rld, dq_cp, dq_vtx, dq_tex, dq_scan;
    always_ff @(posedge clk) begin
        dq_ren <= dq_data; dq_rsq <= dq_data; dq_rld <= dq_data;
        dq_cp <= dq_data; dq_vtx <= dq_data; dq_tex <= dq_data; dq_scan <= dq_data;
        m_rdy <= a_rdy;
        if (rst) m_rdy <= '0;
    end

    logic [6:0] arb_dbg;                        // the arbiter's state (+0x2028 [35:29] on a VR2 core)
    logic [2:0] arb_port;                       // and its side of the port (+0x2028 [3:2] and [0])
    ddr_arb #(.N(N)) u_arb (.clk, .rst, .m_rd, .m_we, .m_addr, .m_bcnt, .m_din, .m_be, .m_busy,
        .m_dout_ready(a_rdy), .ddr_rd, .ddr_we, .ddr_addr(a_addr), .ddr_burstcnt, .ddr_din, .ddr_be,
        .ddr_busy, .ddr_dout_ready(dq_ready), .dbg(arb_dbg), .dbg_port(arb_port));
    assign ddr_addr = {3'b001, a_addr[25:0]};          // bytes 0x2000_0000 .. 0x3FFF_FFFF only

    // ---- tile renderer ----
    logic        r_start, r_busy, r_done, r_bad, r_offscreen;
    logic [31:0] r_desc;
    logic [31:0] r_fb_base;
    logic [11:0] r_fb_w, r_fb_h;
    logic [13:0] r_fb_stride;
    logic [31:0] st_tiles, st_recs, st_pix, st_cyc;
    // the VR2 front end's (below) for the renderer: texture memory's place, the palette from the frame loader
    logic [31:0] vram_at, vram_r, vbg_col, vbg_depth;   // the texture memory: the descriptor's, the renderer's (PV18)
    logic        v_big, v_big_r;                        // ... of 16 MB (PV22), likewise
    logic        bin_half, ld_b_start, ld_b_done;        // the frame being binned's heap half; the loader's second phase
    logic        ta_abort;                               // a session dropped: the parameter reader stops waiting
    logic [31:0] regs_b_at;
    logic        vpresort;
    logic [8:0]  vshad;
    logic [23:0] vshad_g;                   // the volumes' shading: the fog constant (SPEC_VR2 6.11)
    logic        vmt_we;                      // the volumes' modes (vr2_to_setup.sv) for the renderer's walk
    logic [9:0]  vmt_addr;
    logic [1:0]  vmt_mode;
    logic        vpal_we;
    logic [8:0]  vpal_addr;
    logic [63:0] vpal_data;
    logic [31:0] r_dbg;                         // the renderer's state (+0x2028)
    logic [63:0] r_dbg2;                        // its slots' and buffers' accounting (+0x2030)
    tile_renderer u_render (
        .clk, .clk_2x, .rst, .start(r_start), .desc_addr(r_desc), .busy(r_busy), .done(r_done),
        .ddr_rd(m_rd[0]), .ddr_we(m_we[0]), .ddr_addr(m_addr[0]), .ddr_burstcnt(m_bcnt[0]), .ddr_din(m_din[0]),
        .ddr_be(m_be[0]), .ddr_busy(m_busy[0]), .ddr_dout(dq_ren), .sq_dout(dq_rsq),
        .ld_dout(dq_rld), .ddr_dout_ready(m_rdy[0]),
        .tm_rd(m_rd[4]), .tm_addr(m_addr[4]), .tm_bcnt(m_bcnt[4]), .tm_busy(m_busy[4]), .tm_dout(dq_tex), .tm_dout_ready(m_rdy[4]),
        .rf_rd(m_rd[7]), .rf_addr(m_addr[7]), .rf_bcnt(m_bcnt[7]), .rf_busy(m_busy[7]), .rf_dout_ready(m_rdy[7]),
        .wo_we(m_we[6]), .wo_addr(m_addr[6]), .wo_bcnt(m_bcnt[6]), .wo_din(m_din[6]), .wo_be(m_be[6]), .wo_busy(m_busy[6]),
        .out_fb_base(r_fb_base), .out_fb_w(r_fb_w), .out_fb_h(r_fb_h), .out_fb_stride(r_fb_stride),
        .out_offscreen(r_offscreen), .bad_desc(r_bad),
        .stat_tiles(st_tiles), .stat_records(st_recs), .stat_pixels(st_pix), .stat_cycles(st_cyc)
        , .vram_at(vram_r), .vram_big(v_big_r), .bg_col(vbg_col), .bg_depth(vbg_depth), .presort(vpresort), .mt_we(vmt_we),
        .mt_addr({bin_half, vmt_addr}), .mt_rbank(!bin_half),
        .mt_mode(vmt_mode), .shad_scale(vshad), .shad_g(vshad_g), .pal_we(vpal_we), .pal_waddr(vpal_addr), .pal_wdata(vpal_data),
        .dbg(r_dbg), .dbg2(r_dbg2)
        );

    assign m_we[4] = 1'b0; assign m_din[4] = 64'd0; assign m_be[4] = 8'd0;
    assign m_rd[6] = 1'b0;
    assign m_we[7] = 1'b0; assign m_din[7] = 64'd0; assign m_be[7] = 8'd0;

    // HDMI (the scaler's FB_*) and the scanout show a frame once it is finished (doc/CORE.md §5).
    // The scaler takes FB_BASE in its vertical blank, so a finished frame's base waits while the
    // blank lasts: the scaler never samples a base that is changing, and hdmi_base is the one it
    // took. The scanout's (scan_base) it takes at the end of a field. A frame the renderer starts
    // must not draw into a framebuffer either output still shows, or will take in the coming blank
    // (fb_base): cmd_proc waits while fb_hold, unless every frame draws into the one framebuffer
    // shown. Blanks that stop for 84 ms (the scaler frozen, no HDMI) end the waiting for HDMI.
    // Every HDMI blank, or every field of the scanout when the OSD says so or HDMI has none,
    // hands the input bridge a count of refreshes (CTRL + 0x2008, the driver's vertical sync).
    // HDMI's blanks go on with the TV off, so only the OSD can pick the analog one. One count for
    // whichever screen is followed (core 1.4.0): until then each screen had its own, and when the
    // OSD's "VSync follows" changed, the word jumped to the other's, which the driver took for the
    // core loaded again and ended the program.
    // In order (in_order, CTRL + 0x30 [32], with the driver's vertical sync): a frame finished
    // before that screen has taken the one before waits for it (fb_seen), so every frame is shown;
    // one finished while another waits takes its place.
    // Waiting for a frame (variable refresh; CTRL + 0x50, cmd_proc.sv): where the output stage can
    // lengthen a frame's front porch line by line (our own framework, doc/FRAMEWORK_INTERFACE.md
    // section 17: it takes fb_base when the porch ends and raises its blank level then), hdmi_wait
    // holds the porch until a frame has been published since the last take (fresh) or wait_max
    // clocks have passed since it (the last frame is shown again). So a frame is on the screen as
    // soon as it is finished, and no sooner than the mode's own frame after the one before. Not
    // while the vertical sync follows the scanout, HDMI has no blanks, or nothing has been shown.
    logic [23:0] wait_max, take_age;
    logic        fresh;
    logic [2:0]  vbl_q;
    logic [22:0] vbl_age;
    logic        hdmi_live;
    logic [31:0] hdmi_base, scan_base, frame_fb;
    logic        d_pend, fb_hold;
    logic [31:0] d_base;
    logic [11:0] d_w, d_h;
    logic [13:0] d_stride;
    wire  [31:0] fb_next = d_pend ? d_base : fb_base;
    logic [15:0] disp_refr;                  // the followed screen's blanks or fields counted
    logic        scan_taken, disp_new, v_analog;
    logic        in_order, fb_seen;
    logic [4:0]  analog_h, analog_v;          // the analog picture's position (cmd_proc.sv, CTRL + 0x48)
    logic        analog_set;                  // CTRL + 0x48 has its tag: its position, mix and width, not the OSD's
    logic [4:0]  analog_w;                    // that word's width
    logic [4:0]  pos_h, pos_v;                // the position the scanout takes: 0x48's or the option word's
    logic [1:0]  pos_mix;
    logic [15:0] hold_v, hold_m;              // the option bits the ARM holds (cmd_proc.sv, CTRL + 0x68)
    logic [11:0] opt_gap;                     // after a request: this many clocks before the next
    logic [1:0]  analog_mix;                  // the interlaced modes' lines mixed (CTRL + 0x48 [17:16])
    logic [79:0] scan_cfg;                    // the refresh a program asks for (CTRL + 0x70, 0x78; vr2_scanout.sv)
    // the screen the vertical sync follows takes fb_base (as disp_new below)
    wire         seen = (vbl_q[1] && !vbl_q[2] && !v_analog) || (scan_taken && (v_analog || !hdmi_live));
    logic [50:0] disp_word;                  // {the base that screen takes, waiting on, the output waits, screen, count}
    wire  [1:0]  disp_wait = {wait_max != 24'd0, hdmi_waits};
    always_ff @(posedge clk) begin
        vbl_q <= {vbl_q[1:0], hdmi_vbl};
        v_analog <= vsync_analog;
        disp_new <= 1'b0;
        if (vbl_q[1] && !vbl_q[2]) begin
            vbl_age <= 23'd0; hdmi_live <= 1'b1; hdmi_base <= fb_base;
        end else if (vbl_age != '1)
            vbl_age <= vbl_age + 23'd1;
        else
            hdmi_live <= 1'b0;
        // the scanout's field where both come in one clock (as before: its word was written last)
        if ((vbl_q[1] && !vbl_q[2] && !v_analog) || (scan_taken && (v_analog || !hdmi_live))) begin
            disp_refr <= disp_refr + 16'd1;
            disp_new <= 1'b1;
            disp_word <= {fb_base, disp_wait, !(scan_taken && (v_analog || !hdmi_live)), disp_refr + 16'd1};
        end
        if (seen) fb_seen <= 1'b1;
        // an off-screen frame (a render target, or a frame that goes on: FRAME_END A bit 1) is not
        // shown: the screens keep the framebuffer they have
        if (r_done && !r_bad && !r_offscreen) shown <= 1'b1;
        if (r_done && !r_bad && !r_offscreen) begin
            // A field drawn into every other line of a framebuffer twice as high (SET_FB's address bit 0; its
            // rows 4096 bytes, its address a multiple of 8192, the odd lines' field 4096 above it: doc/VR2_RTL.md
            // section 7): the screens take the whole framebuffer, the two newest fields woven. With bit 1 (bob) its
            // address carries bit 0, and bit 1 for the odd lines' field: the screens then read each line from that
            // field's nearest line (vr2_scanout.sv, fpga/own/vid_fetch.sv bob_row).
            d_pend <= 1'b1; d_w <= r_fb_w;
            d_base <= r_fb_base[0] ? {r_fb_base[31:13], 11'd0, r_fb_base[12] & r_fb_base[1], r_fb_base[1]} : r_fb_base;
            d_h <= r_fb_base[0] ? {r_fb_h[10:0], 1'b0} : r_fb_h;
            d_stride <= r_fb_base[0] ? {1'b0, r_fb_stride[13:1]} : r_fb_stride;
        end else if (d_pend && !(vbl_q[1] && hdmi_live) && (fb_seen || !in_order)) begin
            d_pend <= 1'b0; fb_seen <= 1'b0;
            fb_base <= d_base; fb_w <= d_w; fb_h <= d_h; fb_stride <= d_stride;
            fresh <= 1'b1;
        end
        // the take (the blank level's rise, as above; no frame is published in that clock)
        if (vbl_q[1] && !vbl_q[2]) begin fresh <= 1'b0; take_age <= 24'd0; end
        else if (take_age != '1) take_age <= take_age + 24'd1;
        hdmi_wait <= wait_max != 24'd0 && hdmi_live && !v_analog && shown && !fresh && take_age < wait_max;
        fb_hold <= frame_fb != fb_next &&
                   (frame_fb == fb_base || frame_fb == scan_base || (hdmi_live && frame_fb == hdmi_base));
        if (rst) begin
            fb_base <= 32'h3000_0000; fb_w <= 12'd640; fb_h <= 12'd480; fb_stride <= 14'd2560;
            d_pend <= 1'b0; fb_seen <= 1'b1; vbl_age <= 23'd0; hdmi_live <= 1'b0; hdmi_base <= 32'h3000_0000;
            shown <= 1'b0;
            disp_refr <= 16'd0; disp_new <= 1'b0;
            fresh <= 1'b0; take_age <= 24'd0; hdmi_wait <= 1'b0;
        end
    end

    // ---- scanout and input bridge: one port, the scanout reads and the bridge writes ----
    // counters the command processor reports at CTRL + 0x40: clocks the DDR port made a request
    // wait (how busy the memory shared with the HDMI scaler and the ARM is), scanout underruns,
    // frames that waited for a framebuffer still on screen (fb_hold)
    logic        scan_underrun, fb_waited;
    logic [31:0] st_stall;
    logic [15:0] st_underrun, st_held;
    always_ff @(posedge clk) begin
        if (ddr_busy && (ddr_rd || ddr_we)) st_stall <= st_stall + 32'd1;
        if (scan_underrun && st_underrun != 16'hFFFF) st_underrun <= st_underrun + 16'd1;
        if (fb_waited && st_held != 16'hFFFF) st_held <= st_held + 16'd1;
        if (rst) begin st_stall <= 32'd0; st_underrun <= 16'd0; st_held <= 16'd0; end
    end
    logic        s_rd, i_we;
    logic [28:0] s_addr, i_addr;
    logic [7:0]  s_bcnt;
    logic [63:0] i_din;
    assign m_rd[5] = s_rd && !i_we;
    assign m_we[5] = i_we;
    assign m_addr[5] = i_we ? i_addr : s_addr;
    assign m_bcnt[5] = i_we ? 8'd1 : s_bcnt;
    assign m_din[5] = i_din; assign m_be[5] = 8'hFF;
    // Until the first frame (shown) the memory at fb_base holds what was there: after power-on
    // random bits, white on the screen. The scanout's colours are black until then, and so is
    // HDMI (fpga/Pinedra_MiSTer.sv: FB_FORCE_BLANK; main's OSD, its info box too, still shows).
    logic [7:0] sc_r, sc_g, sc_b;
    assign vid_r = shown ? sc_r : 8'd0;
    assign vid_g = shown ? sc_g : 8'd0;
    assign vid_b = shown ? sc_b : 8'd0;
    logic        scan_il, scan_odd;          // with scan_taken: interlaced, the lower lines' field begins
    // the VR2 core's scanout in the analog video clock (doc/VR2_RTL.md R8): the picture's width from +0x48 [24:20]
    vr2_scanout u_scan (
        .clk, .rst, .vclk(clk_vid), .cfg_31k(vid_31k), .cfg_50hz(vid_50hz), .cfg_lines(vid_lines),
        .cfg_hpos(pos_h), .cfg_vpos(pos_v), .cfg_blend(pos_mix), .cfg_scan(scan_cfg), .cfg_width(vid_width),
        .fb_base, .fb_w, .fb_h, .fb_stride,
        .m_rd(s_rd), .m_addr(s_addr), .m_bcnt(s_bcnt), .m_busy(m_busy[5] || i_we), .m_dout(dq_scan),
        .m_dout_ready(m_rdy[5]), .vid_r(sc_r), .vid_g(sc_g), .vid_b(sc_b), .vid_hs, .vid_vs, .vid_de, .vid_f1, .vid_15k, .vid_pe,
        .underrun(scan_underrun), .shown_base(scan_base), .taken(scan_taken), .retimed(vid_retimed),
        .taken_il(scan_il), .taken_odd(scan_odd));
    // the scanout's field for a runtime that draws fields (SPEC_VR2 §6.13): written at +0x2038 at every take
    logic        fld_new;
    logic [7:0]  scan_n;
    logic [41:0] fld_word;
    always_ff @(posedge clk) begin
        fld_new <= 1'b0;
        if (scan_taken) begin
            scan_n <= scan_n + 8'd1;
            fld_new <= 1'b1;
            fld_word <= {scan_base, scan_odd, scan_il, scan_n + 8'd1};
        end
        if (rst) begin scan_n <= 8'd0; fld_new <= 1'b0; end
    end
    logic [63:0] dbg_cp;                        // cmd_proc's live state, written at +0x2020
    logic [63:0] dbg_fe;                        // the renderer's and the front end's, at +0x2028 (doc/CORE.md)
    input_bridge #(.CTRL(CTRL)) u_input (
        .clk, .rst, .ps2_key, .ps2_mouse, .ps2_mouse_ext, .joy, .joy_l, .joy_r, .pad_ev,
        .disp_new, .disp_word, .status,
        .dbg_word({r_dbg2, dbg_fe, dbg_cp}), .fld_new, .fld_word,
        .m_we(i_we), .m_addr(i_addr), .m_din(i_din), .m_busy(m_busy[5]), .port_rd(s_rd));

    // ---- command processor ----
    logic        d_valid, d_ready, d_fmt;
    logic [31:0] d_vbase, d_count, d_ibase;
    logic [2:0]  x_flags, x_cull;
    logic        x_fmt;
    logic [15:0] x_sx0, x_sy0, x_sx1, x_sy1, x_state;
    logic [31:0] x_pof, x_pou;
    logic [11:0] x_fbw, x_fbh;
    logic        f_idle, s_idle, b_idle;
    logic [31:0] bin_base, table_base;
    logic [21:0] bin_lines;
    logic [6:0]  tiles_x, tiles_y;
    logic        clr_valid, clr_ready, fe_req, fe_done, b_overflow, b_ovf_clear, cp_busy;
    logic [11:0] clr_x0, clr_y0, clr_x1, clr_y1;
    logic [2:0]  clr_mask;
    logic [15:0] clr_state;
    cmd_proc #(.CTRL(CTRL), .VERSION(VERSION), .RELEASE({VER_MAJOR, VER_MINOR, VER_PATCH}), .IFACE(IFACE), .POLL(POLL)) u_cp (
        .clk, .rst, .m_rd(m_rd[1]), .m_we(m_we[1]), .m_addr(m_addr[1]), .m_bcnt(m_bcnt[1]), .m_din(m_din[1]),
        .m_be(m_be[1]), .m_busy(m_busy[1]), .m_dout(dq_cp), .m_dout_ready(m_rdy[1]),
        .r_start, .r_desc, .r_done, .r_bad, .r_cycles(st_cyc),
        .d_valid, .d_ready, .d_vbase, .d_count, .d_ibase, .d_fmt,
        .x_flags, .x_fmt, .x_sx0, .x_sy0, .x_sx1, .x_sy1, .x_cull, .x_pof, .x_pou, .x_fbw, .x_fbh, .x_state,
        .f_idle, .s_idle, .b_idle, .bin_base, .bin_lines, .tiles_x, .tiles_y,
        .clr_valid, .clr_ready, .clr_x0, .clr_y0, .clr_x1, .clr_y1, .clr_mask, .clr_state,
        .fe_req, .fe_done, .table_base, .b_overflow, .b_ovf_clear, .st_stall, .st_underrun, .st_held,
        .frame_fb, .fb_hold, .fb_waited, .in_order, .alive, .analog_h, .analog_v, .analog_mix, .analog_set, .wait_max,
        .osd_hide, .hold_v, .hold_m, .scan_cfg, .frame_busy(cp_busy), .str_we, .str_wa, .str_wd
        , .vr2_start, .vr2_desc, .analog_w(analog_w), .vclk_per, .vclk_now, .clk_code, .clk_per, .dbg_cp, .ld_b_start, .ld_b_done, .bin_half,
        .ta_abort
        );

    // The OSD's Video page (core 1.5.0, identity level 19; doc/CORE.md §7, "The OSD's Video page"): the
    // analog picture's position from option bits 12:8 (H, 2 pixels a step) and 17:13 (V, a line a
    // step), two's complement as CTRL + 0x48's, the flicker filter from bits 19:18 (3: off), whatever a
    // game's OSD set (MiSTer saves it under the game's name); while CTRL + 0x48 has its tag (the daemon's
    // for Pinedra Collection, the driver's pnd_gl_position) that word's three. Bit 7, Full screen, to
    // the framework as pic_fill. The scanout takes the position and the mix at a field's end. The picture's width
    // (the Video page's "CRT visible area", bits 24:20: 100 percent less the index, 0 to 20, more as 0) the same way
    // from level 2 on: the tagged word's while it has its tag, else the OSD's (a core of level 1 took the tagged
    // word's alone, and a runtime copied the OSD's into it: doc/VR2_RTL.md section 20).
    always_ff @(posedge clk) begin
        pos_h <= analog_set ? analog_h : status[12:8];
        pos_v <= analog_set ? analog_v : status[17:13];
        pos_mix <= analog_set ? analog_mix : (status[19:18] == 2'd3 ? 2'd0 : status[19:18]);
        vid_width <= analog_set ? analog_w : (status[24:20] > 5'd20 ? 5'd0 : status[24:20]);
        pic_fill <= status[7];
        if (rst) begin
            pos_h <= 5'd0; pos_v <= 5'd0; pos_mix <= 2'd0; vid_width <= 5'd0; pic_fill <= 1'b0;
        end
    end

    // Options the ARM holds (CTRL + 0x68): Pinedra Collection's analog video settings, the same for
    // every game of Pinedra's, while its lines are hidden (0x60). A held bit that differs from its
    // value (the option word main loaded with the game's settings file, a reset of the settings
    // in the OSD) is set back through the framework: one request, then 4,095 clocks (41 us) for
    // the word to come back changed before the next; main may write its own copy in between
    // (it reads the core's word only when it polls), and then the core asks again.
    wire opt_off = |((status[15:0] ^ hold_v) & hold_m);
    always_ff @(posedge clk) begin
        opt_set <= 1'b0;
        if (opt_gap != 12'd0)
            opt_gap <= opt_gap - 12'd1;
        else if (opt_off) begin
            opt_set <= 1'b1;
            opt_new <= {status[63:16], (status[15:0] & ~hold_m) | (hold_v & hold_m)};
            opt_gap <= 12'hFFF;
        end
        if (rst) begin
            opt_set <= 1'b0;
            opt_gap <= 12'd0;
            opt_new <= 64'd0;
        end
    end
    assign rendering = r_busy;

    logic        vw_valid, vw_ready;
    logic [31:0] vw_data;
    assign m_we[2] = 1'b0; assign m_din[2] = 64'd0; assign m_be[2] = 8'd0;
    // ---- Pinedra GPU SPEC VR2's front end (doc/VR2_RTL.md §1): the frame's parameters from memory, decoded, culled,
    // clipped, fogged, to setup as vertex format 0. GL's DRAW packets are taken and ignored (d_ready) ----
    logic        vr2_start, rd_busy, desc_v, desc_v_d, ld_done;
    logic [31:0] vr2_desc, regs_at;
    logic [15:0] vw_state;
    logic        vw_tex;
    logic        vw_vol;                      // a volume's triangle, {open, number}
    logic        vw_offs;
    logic [10:0] vw_vinfo;
    logic [7:0]  v_aref;
    logic [31:0] vbg_cols [3];
    logic [1:0]  v_field;                    // the frame's field word (SPEC_VR2 §6.13)
    assign vbg_col = vbg_cols[0];            // R4: the corners alike (every Crazy Taxi frame)
    logic [31:0] v_tctl, v_fogc;
    // master 8: the frame loader's reads before the frame's parameters, the state snapshots' writes after
    logic        ld_rd, sn_we;
    logic [28:0] ld_addr, sn_addr;
    logic [7:0]  ld_bcnt, sn_bcnt, sn_be;
    logic [63:0] sn_din;
    logic        b_valid, b_ready, t_valid, t_ready, e_valid, e_ready, e_first, dec_idle, eng_idle, ad_idle;
    logic [63:0] b_data;
    logic [2:0]  t_tag, e_tag;
    logic [4:0]  t_k;
    logic [31:0] t_word;
    logic [31:0] e_word, fe_tiny, fe_dens, tab_data;
    logic        tab_we;
    logic [5:0]  tab_addr;
    (* dont_merge *) logic [63:0] dq_ld8;
    always_ff @(posedge clk) begin dq_ld8 <= dq_data; desc_v_d <= desc_v; end
    assign m_rd[8] = ld_rd;
    assign m_we[8] = sn_we;
    assign m_addr[8] = sn_we ? sn_addr : ld_addr;
    assign m_bcnt[8] = sn_we ? sn_bcnt : ld_bcnt;
    assign m_din[8] = sn_din;
    assign m_be[8] = sn_be;
    assign d_ready = 1'b1;
    assign f_idle = !vr2_start && !rd_busy && dec_idle && eng_idle && ad_idle;
    vr2_ta_reader u_vrd (.clk, .rst, .start(vr2_start), .desc(vr2_desc), .go(ld_done), .abort(ta_abort), .busy(rd_busy), .desc_v,
        .regs_at, .vram_at, .regs_b_at, .field(v_field), .big(v_big), .m_rd(m_rd[2]), .m_addr(m_addr[2]), .m_bcnt(m_bcnt[2]), .m_busy(m_busy[2]),
        .m_dout(dq_vtx), .m_dout_ready(m_rdy[2]), .out_valid(b_valid), .out_ready(b_ready), .out_data(b_data));
    vr2_frame_loader u_vld (.clk, .rst, .start(desc_v && !desc_v_d), .clear(vr2_start), .regs_at, .vram_at, .big(v_big),
        .done(ld_done), .regs_b_at, .start_b(ld_b_start), .done_b(ld_b_done), .vram_r, .big_r(v_big_r),
        .m_rd(ld_rd), .m_addr(ld_addr), .m_bcnt(ld_bcnt), .m_busy(m_busy[8]), .m_dout(dq_ld8),
        .m_dout_ready(m_rdy[8]), .tiny(fe_tiny), .dens(fe_dens), .tab_we, .tab_addr, .tab_data,
        .pal_we(vpal_we), .pal_addr(vpal_addr), .pal_data(vpal_data), .bg_col(vbg_cols), .bg_depth(vbg_depth), .fog_col(v_fogc),
        .text_control(v_tctl), .alpha_ref(v_aref),
        .shad_scale(vshad), .shad_g(vshad_g), .presort(vpresort), .vol_shared());
    vr2_ta_decode u_vdec (.clk, .rst, .clear(vr2_start || (ta_abort && !rd_busy)), .in_valid(b_valid), .in_ready(b_ready),
        .in_data(b_data),
        .out_valid(t_valid), .out_ready(t_ready), .out_tag(t_tag), .out_k(t_k), .out_word(t_word),
        .idle(dec_idle));
    vr2_fe_engine #(.ROM_FILE(VR2_ROM)) u_veng (.clk, .rst, .tiny(fe_tiny), .dens(fe_dens), .tab_we, .tab_addr,
        .tab_data, .in_valid(t_valid), .in_ready(t_ready), .in_tag(t_tag), .in_k(t_k), .in_word(t_word),
        .out_valid(e_valid), .out_ready(e_ready), .out_first(e_first), .out_tag(e_tag), .out_word(e_word),
        .idle(eng_idle));
    vr2_to_setup u_vad (.clk, .rst, .start(vr2_start), .bin_base, .alpha_ref(v_aref), .text_control(v_tctl),
        .fog_col(v_fogc), .field(v_field),
        .in_valid(e_valid), .in_ready(e_ready), .in_first(e_first), .in_tag(e_tag), .in_word(e_word),
        .vw_valid, .vw_ready, .vw_data, .vw_state, .vw_tex, .vw_offs, .vw_vol, .vw_vinfo, .mt_we(vmt_we), .mt_addr(vmt_addr),
        .mt_mode(vmt_mode), .m_we(sn_we), .m_addr(sn_addr), .m_bcnt(sn_bcnt),
        .m_din(sn_din), .m_be(sn_be), .m_busy(m_busy[8]), .idle(ad_idle));

    // ---- triangle setup ----
    logic        rec_valid, rec_release, st_tri, st_disc;
    logic [1:0]  rec_slot;
    logic [7:0]  rd_addr;
    logic [63:0] rd_data;
    // a VR2 triangle's state and texturing come with its words (vr2_to_setup.sv), the rest is the frame's: the command
    // processor's context, registered here once more (timing: set by packets long before a frame's first triangle)
    wire [2:0]  s_flags = {1'b0, vw_offs, vw_tex};          // VR2: {0, the offset colour, stage 0}
    wire [15:0] s_state = vw_state;
    (* dont_merge *) logic        c_fmt;
    (* dont_merge *) logic [2:0]  c_cull;
    (* dont_merge *) logic [15:0] c_sx0, c_sy0, c_sx1, c_sy1;
    (* dont_merge *) logic [31:0] c_pof, c_pou;
    (* dont_merge *) logic [11:0] c_fbw, c_fbh;
    always_ff @(posedge clk) begin
        c_fmt <= x_fmt; c_cull <= x_cull; c_sx0 <= x_sx0; c_sy0 <= x_sy0; c_sx1 <= x_sx1; c_sy1 <= x_sy1;
        c_pof <= x_pof; c_pou <= x_pou; c_fbw <= x_fbw; c_fbh <= x_fbh;
    end
    setup_unit #(.UCODE(UCODE)) u_setup (
        .clk, .rst, .vw_valid, .vw_ready, .vw_data, .ctx_flags(s_flags), .ctx_fmt(c_fmt),
        .ctx_sx0(c_sx0), .ctx_sy0(c_sy0), .ctx_sx1(c_sx1), .ctx_sy1(c_sy1), .ctx_cull(c_cull),
        .ctx_pof(c_pof), .ctx_pou(c_pou), .ctx_fbw(c_fbw), .ctx_fbh(c_fbh), .ctx_state(s_state),
        .ctx_vol(vw_vol), .ctx_vinfo(vw_vinfo),
        .rec_valid, .rec_slot, .rec_release, .rd_addr, .rd_data, .idle(s_idle), .st_tri, .st_discard(st_disc));

    // ---- binner ----
    logic [31:0] b_records, b_refs;
    assign m_rd[3] = 1'b0;
    binner u_bin (
        .clk, .rst, .bin_base, .bin_lines, .tiles_x, .tiles_y,
        .rec_valid, .rec_slot, .rec_release, .rd_addr, .rd_data,
        .clr_valid, .clr_ready, .clr_x0, .clr_y0, .clr_x1, .clr_y1, .clr_mask, .clr_state,
        .fe_req, .fe_done, .table_base, .ovf_clear(b_ovf_clear),
        .m_we(m_we[3]), .m_addr(m_addr[3]), .m_bcnt(m_bcnt[3]), .m_din(m_din[3]), .m_be(m_be[3]), .m_busy(m_busy[3]),
        .idle(b_idle), .overflow(b_overflow), .st_records(b_records), .st_refs(b_refs), .st_skips());
    // +0x2028 (doc/CORE.md): [63:37] the renderer's sequencer (tile_renderer.sv dbg), [36] the frame loader done,
    // [35:29] the DDR arbiter (ddr_arb.sv dbg), then
    // the frame's waits and the front end's handshakes, and in [3:0] the memory port as the arbiter has it (busy,
    // the queue's head asking), the parameter reader asking, the arbiter's queue full
    always_ff @(posedge clk)
        dbg_fe <= {r_dbg[31:5], ld_done, arb_dbg, fb_hold, d_pend, r_busy, hdmi_live, d_valid, f_idle, s_idle, b_idle, fe_req,
                   fe_done, vr2_start, rd_busy, !dec_idle, !eng_idle, !ad_idle, b_valid, b_ready, t_valid, t_ready, e_valid,
                   e_ready, vw_valid, vw_ready, ld_rd, sn_we, arb_port[2], arb_port[1], m_rd[2], arb_port[0]};
endmodule
