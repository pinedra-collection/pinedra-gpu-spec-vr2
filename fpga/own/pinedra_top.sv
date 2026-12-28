// pinedra_top.sv - The DE10-Nano's FPGA: Pinedra's core in our own framework
// (doc/FRAMEWORK_INTERFACE.md; fpga/own/README.md)
//
// The clocks, the HPS, the word bus to MiSTer's main program, the core, HDMI with the scaler
// and its overlay, the analog output with its overlay and its colour encoder for composite and
// S-Video screens, direct video, sound, and the board.
//
// Clocks:
//   clk        100 MHz, the core's (PLL from CLK2): the word bus, both command parts, the core,
//              the frame's values (vid_geom), the measurements
//   clk_vid    25 MHz from the same PLL: the analog path (a pixel every clock, every second
//              one at 15 kHz), the colour encoder
//   clk_2x     200 MHz from the same PLL, a rising edge on each of clk's: the core's alone
//              (its clk_2x, section 22); nothing of the framework's runs on it
//   clk_core   VR2 builds: the core's own (section 8.2), from a PLL of its own (gpu_pll_u), 100 MHz
//              or what the OSD's "GPU clock" sets (gpu_clk.sv), through a clock control block that
//              stops it while that PLL is reprogrammed: the core, its memory port and the port's
//              stage (mem_guard.sv); the core's signals to and from the framework through xmail.sv
//   clk_hdmi   the HDMI pixel clock (the reconfigurable PLL from CLK1): the scaler, its overlay
//   clk_user   the HPS's 100 MHz: the framebuffer's reader on memory port 0
//   clk_aud    24.576 MHz (PLL from CLK3): sound, on memory port 2
//   clk1_50    the PLL Reconfig block; clk2_50: buttons, the expander, the reset button
//   clk_hout   the HDMI pins' clock: clk_hdmi, or clk_vid for direct video
//   clk_vga    the analog pixel clock for boards that want one: clk_vid, or clk_hdmi when the
//              analog pins show the HDMI path's picture
//
// Resets: the reset wish (the first 20 ms, the HPS in reset, main's request, the reset
// button) goes to the three memory ports' stages (mem_guard.sv), which end what is under way
// and then hold their users in reset: the core, the framebuffer's reader, the sound.
// Main's request stands from the moment the FPGA is loaded, and again whenever the HPS has
// been in reset, until main has started and released it (main_link.sv).
// The link to main and the command parts keep what main has set through all of that; they
// wait only for the core's PLL.

module pinedra_top #(
    parameter logic [5:0] FB_FORMAT = 6'h16,         // the core's framebuffer for main (section 2.5): 32 bits, blue lowest
    parameter int         START     = 2_000_000      // clocks of the HPS's the reset wish lasts after the FPGA is loaded
) (
    input  logic        clk1_50, clk2_50, clk3_50,

    output logic        hdmi_clk, hdmi_de, hdmi_hs, hdmi_vs,
    output logic [23:0] hdmi_d,
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic        hdmi_int,
    /* verilator lint_on UNUSEDSIGNAL */
    inout  wire         hdmi_scl, hdmi_sda,
    output logic        hdmi_i2s, hdmi_lrclk, hdmi_bclk, hdmi_mclk,

    output wire  [5:0]  vga_r, vga_g, vga_b,
    output wire         vga_hs, vga_vs,
    input  logic        io_en_n,                     // an I/O board is there (low)

    output wire         aud_l, aud_r, aud_spdif,

    output wire         led_user, led_disk, led_power,       // the I/O board's
    input  logic        btn_user_n, btn_osd_n, btn_reset_n,

    output wire  [3:0]  sd2_dat,                     // the second SD card's pins
    output wire         sd2_cmd, sd2_clk,

    output wire         alt_cs, alt_clk, alt_mosi,   // the "alternative" SD pins
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic        alt_miso,
    /* verilator lint_on UNUSEDSIGNAL */
    inout  wire         alt_cd_spdif,                // card detect, or S/PDIF with an expander
    output wire         io_scl,                      // the expander's I2C
    inout  wire         io_sda,

    output wire  [6:0]  user_io,
    output wire         adc_convst, adc_sck, adc_sdi,
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic        adc_sdo,
    input  logic [1:0]  sw_lo,                       // switches 0 and 1
    /* verilator lint_on UNUSEDSIGNAL */

    input  logic [1:0]  key_n,
    input  logic [3:2]  sw,
    output logic [7:0]  led,

    output logic [12:0] sdram_a,
    output logic [1:0]  sdram_ba,
    output wire  [15:0] sdram_dq,
    output logic        sdram_dqml, sdram_dqmh, sdram_clk, sdram_cke, sdram_we_n, sdram_cas_n, sdram_cs_n, sdram_ras_n
);
    // ================================================================ clocks
    logic clk, clk_vid, clk_2x, pll_ok;
    // the VR2 core's analog video clock comes from a PLL of its own (u_vpll below; doc/VR2_RTL.md R8)
    /* verilator lint_off PINCONNECTEMPTY */
    core_pll_u u_pll (.refclk(clk2_50), .rst(1'b0), .outclk_0(clk), .outclk_1(), .outclk_2(clk_2x),
        .locked(pll_ok));
    /* verilator lint_on PINCONNECTEMPTY */

    logic        clk_hdmi, hdmi_ok, m_write, m_wait, m_reset;
    logic [5:0]  m_addr;
    logic [31:0] m_data;
    logic [63:0] to_pll, from_pll;
    // ---- The HDMI PLL has a PLL Reconfig block of its own (u_pcfg), as in the GL core: main sets its output counter
    // C with every mode, and the block's C counter numbers go through lookup cells the fitter fills for one PLL. While
    // three PLLs shared one block the HDMI PLL kept its compiled C, 3, and every mode whose pixel clock is not 133 to
    // 200 MHz went out at C / 3 of its rate (doc/VR2_RTL.md section 21).
    // ---- The VR2 core's analog video clock (doc/VR2_RTL.md R8, option C): a second reconfigurable PLL, u_vpll,
    // programmed by vid_width, and the core's own clock's (u_gpll, gpu_clk). These two share a second block (u_pcfg2):
    // they write M and K only, whose addresses are fixed. One sequence of writes at a time is its master's (own_v:
    // vid_width's, own_g: gpu_clk's). Both PLLs see the block's bus but for its read, write and phase strobes, which
    // go to the PLL of the sequence only, except while the block initialises the PLLs' configuration port after its
    // reset (mdio_dis, bit 29, set): then to both, so that both are initialised alike. Read data and the lock come from
    // the sequence's PLL (the video PLL's while the block is nobody's: pll_share.sv has what follows from that). The
    // second block is reset once, after configuration (m2_reset, below): vid_mode's watchdog resets the HDMI PLL's
    // block alone now.
    logic [63:0] to_vpll, from_vpll, to_pll2, from_pll2;
    logic        m2_reset;
    logic        vid_ok, own_v;
    // the core's own clock (section 8.2): its PLL (u_gpll) is the block's third, programmed by gpu_clk (own_g)
    logic [63:0] to_gpll, from_gpll;
    logic        own_g, gc_req, gc_write, gpu_hold, gpu_ena, gpu_ok, g_quiet, clk_g, clk_core;
    logic [5:0]  gc_addr;
    logic [31:0] gc_data;
    logic [2:0]  gc_now, gc_code;
    logic        b_write, b_wait;                // the block's port
    logic [5:0]  b_addr;
    logic [31:0] b_data;
    logic        wc_req, wc_write;                 // vid_width's
    logic        g_arst, v_arst;                   // the core's and the video PLL's reset (gpu_clk.sv, vid_width.sv)
    logic        s_vrst;                           // the video PLL's reset from the idle block's watchdog (pll_share.sv)
    logic [5:0]  wc_addr;
    logic [31:0] wc_data;
    logic [4:0]  wc_width, wc_now;
    hdmi_pll_u u_hpll (.refclk(clk1_50), .rst(m_reset), .outclk_0(clk_hdmi), .locked(hdmi_ok),
        .reconfig_to_pll(to_pll), .reconfig_from_pll(from_pll));
    // from the core PLL's 50 MHz (CLK2): beside it, as the core PLL's 25 MHz was, so that its clock and the HDMI
    // PLL's reach one clock multiplexer (u_hsel, direct video; from CLK1 beside the HDMI PLL the fitter found none)
    vid_pll_u u_vpll (.refclk(clk2_50), .rst(v_arst | s_vrst), .outclk_0(clk_vid), .locked(vid_ok),
        .reconfig_to_pll(to_vpll), .reconfig_from_pll(from_vpll));
    // the HDMI PLL's block: vid_mode's alone, which lets through only the registers main writes (doc/
    // FRAMEWORK_INTERFACE.md section 8): what the others need in the block is left out of the build
    pll_cfg u_pcfg (.mgmt_clk_clk(clk1_50), .mgmt_reset_reset(m_reset),
        .mgmt_avalon_slave_waitrequest(m_wait), .mgmt_avalon_slave_read(1'b0), .mgmt_avalon_slave_write(m_write),
        .mgmt_avalon_slave_readdata(), .mgmt_avalon_slave_address(m_addr), .mgmt_avalon_slave_writedata(m_data),
        .reconfig_from_pll_reconfig_from_pll(from_pll), .reconfig_to_pll_reconfig_to_pll(to_pll));
    // the video PLL's and the core PLL's block. vid_width and gpu_clk write its registers 0, 2, 4 and 7 only (the way
    // of working, the start, M, K): the address is put together from its bits 2 and 1 so that no other can come, and
    // the block's counters, phase shift, bandwidth and charge pump are left out of the build (a block is 1,000 ALMs
    // whole, and the device was 99 % full with one)
    wire [5:0] b2_addr = {3'b000, b_addr[2], b_addr[1], b_addr[2] & b_addr[1]};
    pll_cfg u_pcfg2 (.mgmt_clk_clk(clk1_50), .mgmt_reset_reset(m2_reset),
        .mgmt_avalon_slave_waitrequest(b_wait), .mgmt_avalon_slave_read(1'b0), .mgmt_avalon_slave_write(b_write),
        .mgmt_avalon_slave_readdata(), .mgmt_avalon_slave_address(b2_addr), .mgmt_avalon_slave_writedata(b_data),
        .reconfig_from_pll_reconfig_from_pll(from_pll2), .reconfig_to_pll_reconfig_to_pll(to_pll2));
    always_comb begin
        to_vpll = to_pll2;
        to_gpll = to_pll2;
        if (!to_pll2[29]) begin
            if (!own_v) begin to_vpll[3:2] = 2'b00; to_vpll[30] = 1'b0; end
            if (!own_g) begin to_gpll[3:2] = 2'b00; to_gpll[30] = 1'b0; end
        end
        from_pll2 = own_g ? from_gpll : from_vpll;
        b_write   = own_g ? gc_write : own_v && wc_write;
        b_addr    = own_g ? gc_addr  : wc_addr;
        b_data    = own_g ? gc_data  : wc_data;
    end
    // the block to vid_width or gpu_clk, to one at a time, and the video PLL reset when it stands without lock while
    // the block is nobody's (pll_share.sv: no sequence could be given the block then, and the core would never start)
    pll_share u_share (.clk(clk1_50), .rst(m2_reset), .v_req(wc_req), .g_req(gc_req), .b_wait, .own_v, .own_g,
`ifdef PND_DBG_START
        .dbg(dbg_sh),
`endif
        .v_rst(s_vrst));
    vid_width u_width (.mclk(clk1_50), .mrst(m2_reset), .w_code(wc_width), .req(wc_req), .gnt(own_v),
`ifdef PND_DBG_START
        .dbg(dbg_ws),
`endif
        .m_write(wc_write), .m_addr(wc_addr), .m_data(wc_data), .m_wait(b_wait), .p_rst(v_arst), .w_now(wc_now));

    // the core's own clock (section 8.2): its PLL (fractional, 100 MHz as compiled), the clock control block that stops
    // it while the PLL is reprogrammed (its enable is taken on the falling edge), the sequence that sets its multiplier
    // from the OSD's O[67:66] (gpu_clk.sv)
    /* verilator lint_off PINCONNECTEMPTY */
    // (from CLK3: CLK2's pin reaches two PLL places, the core PLL's and the video PLL's, which hold them)
    gpu_pll_u u_gpll (.refclk(clk3_50), .rst(g_arst), .outclk_0(clk_g), .locked(gpu_ok),
        .reconfig_to_pll(to_gpll), .reconfig_from_pll(from_gpll));
    /* verilator lint_on PINCONNECTEMPTY */
    clk_sel_u u_gsel (.inclk0x(1'b0), .inclk1x(1'b0), .inclk2x(clk_g), .inclk3x(1'b0),
        .clkselect(2'd2), .ena(gpu_ena), .outclk(clk_core));
    gpu_clk u_gclk (.mclk(clk1_50), .mrst(m2_reset), .c_code(gc_code), .quiet(g_quiet), .hold(gpu_hold), .ena(gpu_ena),
`ifdef PND_DBG_START
        .dbg(dbg_gs),
`endif
        .req(gc_req), .gnt(own_g), .m_write(gc_write), .m_addr(gc_addr), .m_data(gc_data), .m_wait(b_wait),
        .p_rst(g_arst), .c_now(gc_now));
    // the core's clock measured against the board's 50 MHz: clocks of clk_core from one turn of cm_t to the next, every
    // 2^16 clocks of CLK1 (1.31 ms: 131,072 at 100 MHz, 196,608 at 150), for the core's status (cmd_proc.sv, +0x88)
    logic [15:0] cm_n;
    logic        cm_t;
    always_ff @(posedge clk1_50) begin cm_n <= cm_n + 16'd1; if (cm_n == 16'hFFFF) cm_t <= !cm_t; end
    logic [2:0]  cm_s;
    logic [19:0] cm_cnt, cm_per;
    always_ff @(posedge clk_core) begin
        cm_s <= {cm_s[1:0], cm_t};
        cm_cnt <= cm_cnt + 20'd1;
        if (cm_s[2] != cm_s[1]) begin cm_per <= cm_cnt; cm_cnt <= 20'd0; end
    end

    // the analog video clock measured against the core's: clocks of `clk` from one toggle of t to the next, every
    // 2^16 video clocks (0x40000 at 25 MHz, 0x33333 at 31.25), for the core's status (cmd_proc.sv, +0x80)
    logic [15:0] vc_n;
    logic        vc_t;
    always_ff @(posedge clk_vid) begin vc_n <= vc_n + 16'd1; if (vc_n == 16'hFFFF) vc_t <= !vc_t; end
    logic [2:0]  vc_s;
    logic [19:0] vc_cnt, vc_per;
    always_ff @(posedge clk) begin
        vc_s <= {vc_s[1:0], vc_t};
        vc_cnt <= vc_cnt + 20'd1;
        if (vc_s[2] != vc_s[1]) begin vc_per <= vc_cnt; vc_cnt <= 20'd0; end
    end

    logic clk_aud, aud_ok;
    audio_pll_u u_apll (.refclk(clk3_50), .rst(1'b0), .outclk_0(clk_aud), .locked(aud_ok));

    logic clk_user;

    // the core's PLL not locked: the link and the command parts wait
    logic [2:0] rst_s;
    always_ff @(posedge clk or negedge pll_ok)
        if (!pll_ok) rst_s <= 3'b111;
        else         rst_s <= {rst_s[1:0], 1'b0};
    wire rst = rst_s[2];

    logic [3:0] mr = 4'd0;                           // the first clocks of CLK1
    always_ff @(posedge clk1_50) if (mr != 4'd15) mr <= mr + 4'd1;
    wire mrst = mr != 4'd15;
    // the second PLL Reconfig block's reset (the video PLL's and the core PLL's): once, after configuration, 255 clocks
    // as vid_mode holds the HDMI PLL's block at its start
    logic [7:0] m2_n;
    initial begin m2_n = 8'd255; m2_reset = 1'b1; end
    always_ff @(posedge clk1_50) begin
        if (m2_n != 8'd0) m2_n <= m2_n - 8'd1;
        m2_reset <= m2_n != 8'd0;
        if (mrst) begin m2_n <= 8'd255; m2_reset <= 1'b1; end
    end

    // ================================================================ the HPS
    logic        h2f_rst_n, cold_rst_n;
    logic [31:0] gp_in, gp_out;
    logic        p0_rd, p0_busy, p0_dout_ready;
    logic [27:0] p0_addr;
    logic [7:0]  p0_bcnt;
    logic [127:0] p0_dout;
    logic        p1_rd, p1_we, p1_busy, p1_dout_ready;
    logic [28:0] p1_addr;
    logic [7:0]  p1_bcnt, p1_be;
    logic [63:0] p1_din, p1_dout;
    logic        p2_rd, p2_busy, p2_dout_ready;
    logic [28:0] p2_addr;
    logic [63:0] p2_dout;
    logic        spi_clk, spi_mosi, spi_ss_n, spi_miso;
    logic        i2c_scl_low, i2c_sda_low;
    logic        h_vs, vid_vs;

    assign hdmi_scl = i2c_scl_low ? 1'b0 : 1'bz;
    assign hdmi_sda = i2c_sda_low ? 1'b0 : 1'bz;

    hps_ports u_hps (
        .user_clk(clk_user), .h2f_rst_n, .cold_rst_n, .gp_in, .gp_out,
        .m0_clk(clk_user), .m0_rd(p0_rd), .m0_addr(p0_addr), .m0_bcnt(p0_bcnt), .m0_busy(p0_busy),
        .m0_dout(p0_dout), .m0_dout_ready(p0_dout_ready),
        .m1_clk(clk_core),
        .m1_rd(p1_rd), .m1_we(p1_we), .m1_addr(p1_addr), .m1_bcnt(p1_bcnt), .m1_din(p1_din),
        .m1_be(p1_be), .m1_busy(p1_busy), .m1_dout(p1_dout), .m1_dout_ready(p1_dout_ready),
        .m2_clk(clk_aud), .m2_rd(p2_rd), .m2_addr(p2_addr), .m2_busy(p2_busy), .m2_dout(p2_dout),
        .m2_dout_ready(p2_dout_ready),
        .irq({vid_vs, h_vs}),
        .spi_clk, .spi_mosi, .spi_ss_n, .spi_miso,
        .i2c_scl_low, .i2c_sda_low, .i2c_scl(hdmi_scl), .i2c_sda(hdmi_sda));

    // ================================================================ resets
    // the first 20 ms of the HPS's clock
    logic [20:0] start_n = 21'd0;
    logic        starting = 1'b1;
    always_ff @(posedge clk_user) begin
        if (start_n != 21'(START)) start_n <= start_n + 21'd1;
        starting <= start_n != 21'(START);
    end

    logic rst_req, btn_core_rst;
    wire  wish = starting | ~h2f_rst_n | rst_req | btn_core_rst;     // (of four clocks: taken in below)
    logic [2:0] stop0_s, stop1_s, stop2_s, arst_s;
    always_ff @(posedge clk_user) stop0_s <= {stop0_s[1:0], wish};
    // (the core's own clock, section 8.2; and the wish of a clock change)
    always_ff @(posedge clk_core) stop1_s <= {stop1_s[1:0], wish | gpu_hold};
    always_ff @(posedge clk_aud)  stop2_s <= {stop2_s[1:0], wish};
    always_ff @(posedge clk_aud)  arst_s  <= {arst_s[1:0], ~aud_ok};

    // ================================================================ the word bus and the commands
    logic        stb, sel_file, sel_ctl, sel_osd_hdmi, sel_osd_analog, ctl_stb, ctl_end, hold, led_req;
    logic [15:0] word, ctl_cmd, ans_sys, ans_core;
    logic [10:0] ctl_idx;
    logic        btn_osd, btn_user, io_dig;
    logic [2:0]  bo_s, bu_s, bd_s, hr_s;
    always_ff @(posedge clk) begin
        bo_s <= {bo_s[1:0], btn_osd};
        bu_s <= {bu_s[1:0], btn_user};
        bd_s <= {bd_s[1:0], io_dig};
        hr_s <= {hr_s[1:0], ~h2f_rst_n};
    end
    /* verilator lint_off PINCONNECTEMPTY */
`ifdef PND_DBG_START
    // A test build (a core that does not come up after a load: doc/VR2_RTL.md sections 12 and 16): who has the PLL
    // Reconfig block and what the PLLs say, where the ARM can read it with the core dead (the status word to main,
    // bits 27:21, 0 in every other build; bit 20 stays 0: main reads it as the HDMI transmitter's interrupt line).
    // Sixteen pages of three wires, [27:24] the page, taken into the link's clock as they are; made at the module's
    // end, where all its wires are declared. Read on the device with a loop over the FPGA manager's input word.
    logic [7:0] dbg_start_s [2];
    logic [3:0] dbg_gs, dbg_ws;                      // gpu_clk's and vid_width's states, [3] their PLL reset for want of lock
    logic [10:0] dbg_vm;                             // vid_mode's
    logic        dbg_sh;                             // pll_share's: its watchdog has reset the video PLL (stays)
`endif
    main_link u_link (.clk, .rst, .gp_out, .gp_in, .stb, .word, .sel_file(), .sel_ctl,
`ifdef PND_DBG_START
        .dbg_start(dbg_start_s[1]),
`endif
        .sel_osd_hdmi, .sel_osd_analog, .ctl_stb, .ctl_cmd, .ctl_idx, .ctl_end, .ans_sys, .ans_core, .hold,
        .btn_osd(bo_s[2]), .btn_user(bu_s[2]), .sw_dio(bd_s[2]), .hps_rst(hr_s[2]), .rst_req, .led_req);

    logic [15:0] cfg;
    logic        cfg_set;
    logic [11:0] vm_w, vm_hfp, vm_hs, vm_hbp, vm_h, vm_vfp, vm_vs, vm_vbp;
    logic        vm_rep, vm_hpol, vm_vpol, vm_start, vm_done, pll_wr;
    logic [5:0]  pll_addr;
    logic [31:0] pll_data;
    logic [7:0]  led_take, led_state;
    logic [4:0]  volume;
    logic [11:0] set_w, set_h;
    logic        free_scale;
    logic [2:0]  filter;
    logic        t_we, m_we, mk_on, mk_turn, mk_dbl;
    logic [8:0]  t_wa;
    logic [9:0]  t_wd;
    logic [7:0]  m_wa;
    logic [10:0] m_wd;
    logic [3:0]  mk_rows, mk_cols;
    logic [31:0] fb_base;
    logic [11:0] fb_w, fb_h;
    logic [13:0] fb_stride;
    logic [2:0]  yc_p0;
    logic [39:0] yc_inc;
    logic [16:0] yc_bst;
    logic        yc_sub;
    // What main is told of the picture (section 2.5): the framebuffer's size, and the picture's
    // ratio, which is the size's own (square pixels) or, for a framebuffer more than twice as
    // wide as tall, its width to twice its height: half the lines, each standing for two
    // (section 20). The rule is vid_ratio's (vid_geom.sv), which fits the picture by it as well.
    // While the core says `pic_fill` ("Full screen", section 26) there is no ratio: P0 and P1
    // are 0 (the "size in pixels" bit stays 0), the size and the rest as ever, and the checksum
    // follows them. The picture then fills the area (vid_geom.sv, `fill`), and a change of the
    // level either way is a new mode for main (vid_meter.sv, `fill`): both take the copy q_fill.
    // Two registers on the way: the core's size and level as they come (q_*), then the size and
    // the ratio made of them together (i_*). So main reads a ratio and a size of one clock, the
    // comparison lies between registers that are here, and the core's own are only copied.
    logic [11:0] q_w, q_h, i_w, i_h, i_ax, i_ay, c_ay;
    logic        pic_fill, q_fill;                   // the core: no ratio for the picture (section 26)
    vid_ratio u_ratio (.w(q_w), .h(q_h), .ay(c_ay));
    always_ff @(posedge clk) begin
        q_w    <= fb_w;
        q_h    <= fb_h;
        q_fill <= pic_fill;
        i_w    <= q_w;
        i_h    <= q_h;
        i_ax   <= q_fill ? 12'd0 : q_w;
        i_ay   <= q_fill ? 12'd0 : c_ay;
    end
    ctl_system u_sys (.clk, .rst, .ctl_stb, .ctl_cmd, .ctl_idx, .ctl_word(word), .ctl_end, .ans(ans_sys), .hold,
        .cfg, .cfg_set, .vm_w, .vm_hfp, .vm_hs, .vm_hbp, .vm_h, .vm_vfp, .vm_vs, .vm_vbp, .vm_rep, .vm_vrr(),
        .vm_hpol, .vm_vpol, .vm_lowlat(), .vm_start, .vm_done, .pll_wr, .pll_addr, .pll_data,
        .led_take, .led_state, .volume, .set_w, .set_h, .free_scale, .filter,
        .t_we, .t_wa, .t_wd, .mk_on, .mk_turn, .mk_dbl, .mk_rows, .mk_cols, .m_we, .m_wa, .m_wd,
        .lfb_en(), .lfb_flt(), .lfb_fmt(), .lfb_base(), .lfb_w(), .lfb_h(), .lfb_l(), .lfb_r(), .lfb_t(), .lfb_b(),
        .lfb_stride(), .lfb_busy(), .yc_p0, .yc_inc, .yc_bst, .yc_sub,
        .fb_en(1'b1), .fb_fmt(FB_FORMAT), .fb_w(i_w), .fb_h(i_h), .fb_base, .fb_stride,
        .ar_x(i_ax), .ar_y(i_ay), .ar_px(1'b0),      // a ratio (or none), not a size in pixels
        .core_vs(vid_vs), .hdmi_vs(h_vs));

    logic [10:0]  key;
    logic [24:0]  mouse;
    logic [15:0]  mouse_ext, stick_l, stick_r;
    logic [31:0]  pad;
    logic [36:0]  pad_ev;
    /* verilator lint_off UNUSEDSIGNAL */
    logic [127:0] opt;
    /* verilator lint_on UNUSEDSIGNAL */
    logic [319:0] vmeas;                             // W19, W20: the video clocks of a frame (section 8.1)
    // The core's say in the menu (section 23): the lines it hides, for main's 0x2E, and its
    // requests for the option word's bits 63:0 (bits 127:64 stay main's). Copied into registers
    // of their own at the core's edge, the request and its word in the same clock, before the
    // command part takes them.
    logic [15:0] c_hide, k_hide;
    // a program's OSD lines, a character a clock in the core's clock (cmd_proc.sv): straight to the string's
    // memory, whose write port has that clock (conf_rom.sv)
    logic        x_swe;
    logic [9:0]  x_swa;
    logic [7:0]  x_swd;
    logic        c_oset, k_oset;
    logic [63:0] c_onew, k_onew;
    always_ff @(posedge clk) begin
        k_hide <= c_hide;
        k_oset <= c_oset;
        k_onew <= c_onew;
    end
    // main's linear framebuffer is not shown (section 9.2): the core part says so. Nor is there
    // an audio filter: with 0 for it main sends none, offers no menu entry for it and puts the
    // core's volume into the one it sends (section 15, 7). The scaler takes main's filter tables
    // (0x2B: 0x42) and there is a shadow mask on HDMI (0x3E: 1), section 24.
    ctl_core #(.ANS_SCALER(8'h42), .ANS_LFB(1'b0), .ANS_AFILTER(1'b0), .ANS_MASK(1'b1)) u_ctl (.clk, .rst, .ctl_stb, .ctl_cmd, .ctl_idx, .ctl_word(word), .ctl_end,
        .ans(ans_core), .key, .mouse, .mouse_ext, .pad, .stick_l, .stick_r, .pad_ev, .opt,
        .opt_set(k_oset), .opt_new(k_onew),
        .osd_hide(k_hide), .vmeas, .str_clk(clk_core), .str_we(x_swe), .str_wa(x_swa), .str_wd(x_swd));
    /* verilator lint_on PINCONNECTEMPTY */

    // ================================================================ the core
    logic        c_rd, c_we, c_busy, c_dout_ready, g1_rst;
    logic [28:0] c_addr;
    logic [7:0]  c_bcnt, c_be;
    logic [63:0] c_din, c_dout;
    // the core's own clock (section 8.2): the port's stage in it, its reset while that clock's PLL has not locked
    logic [2:0] grst_s;
    always_ff @(posedge clk_core or negedge gpu_ok)
        if (!gpu_ok) grst_s <= 3'b111;
        else         grst_s <= {grst_s[1:0], 1'b0};
    mem_guard #(.AW(29), .DW(64)) u_g1 (.clk(clk_core), .rst(grst_s[2]), .stop(stop1_s[2]), .u_rst(g1_rst),
        .quiet(g_quiet),
        .u_rd(c_rd), .u_we(c_we), .u_addr(c_addr), .u_bcnt(c_bcnt), .u_din(c_din), .u_be(c_be),
        .u_busy(c_busy), .u_dout(c_dout), .u_dout_ready(c_dout_ready),
        .p_rd(p1_rd), .p_we(p1_we), .p_addr(p1_addr), .p_bcnt(p1_bcnt), .p_din(p1_din), .p_be(p1_be),
        .p_busy(p1_busy), .p_dout(p1_dout), .p_dout_ready(p1_dout_ready));

    logic [2:0] crst_s;
    always_ff @(posedge clk_core) crst_s <= {crst_s[1:0], g1_rst | grst_s[2]};
    wire core_rst = crst_s[2];

    logic        rendering, vbl, shown, c_wait;
    logic [7:0]  vid_r, vid_g, vid_b;
    logic        vid_hs, vid_de, vid_f1, vid_15k, vid_pe;
    logic        vid_retimed;                        // the core's video timing changed (section 25)
    // The scanout's settings from the options, in flip-flops of their own at the core's edge
    // (they change with a menu choice; the scanout does sums with them). The scan rate "Auto"
    // follows MiSTer.ini's forced scan doubler; the others say it themselves.
    logic        vid_31k, vid_50hz, vsync_analog;
    logic [1:0]  vid_lines;
    always_ff @(posedge clk) begin
        vid_31k      <= opt[2:1] == 2'd1 || (opt[2:1] != 2'd2 && cfg[4]);
        vid_50hz     <= opt[5];
        vid_lines    <= opt[4:3];
        vsync_analog <= opt[6];
    end
    /* verilator lint_off PINCONNECTEMPTY */
    // ---- the core on its own clock (section 8.2): what goes to it and what comes from it through a mailbox each
    // (xmail.sv), its opt_set and vid_retimed pulses as flags turned over in its clock; vbl and vid_width are taken in
    // any clock by those who take them, the video is the analog video clock's (vr2_scanout.sv)
    logic        x_31k, x_50hz, x_vsa, x_rendering, x_wait, x_oset, x_fill, x_shown, x_ret, x_oset_t, x_ret_t;
    logic [1:0]  x_lines;
    logic [10:0] x_key;
    logic [24:0] x_mouse;
    logic [15:0] x_mouse_ext, x_stick_l, x_stick_r, x_hide, f_hide;
    logic [31:0] x_pad, x_fb_base;
    logic [36:0] x_pad_ev;
    logic [63:0] x_opt, x_onew, x_onew_h, f_onew;
    logic [19:0] x_vc_per;
    logic [4:0]  x_wc_now;
    logic [2:0]  x_gc_now, gc_now_s1, gc_now_s2;
    logic [11:0] x_fb_w, x_fb_h;
    logic [13:0] x_fb_stride;
    logic        f_oset_t, f_ret_t, f_oset_d, f_ret_d;
    always_ff @(posedge clk) begin gc_now_s1 <= gc_now; gc_now_s2 <= gc_now_s1; end
    xmail #(.W(250)) u_to_core (.sclk(clk), .dclk(clk_core),
        .din({vid_31k, vid_50hz, vid_lines, vsync_analog, key, mouse, mouse_ext, pad, stick_l, stick_r, pad_ev, opt[63:0],
              vc_per, wc_now, gc_now_s2}),
        .dout({x_31k, x_50hz, x_lines, x_vsa, x_key, x_mouse, x_mouse_ext, x_pad, x_stick_l, x_stick_r, x_pad_ev, x_opt,
               x_vc_per, x_wc_now, x_gc_now}));
    always_ff @(posedge clk_core) begin
        if (x_oset) begin x_oset_t <= !x_oset_t; x_onew_h <= x_onew; end
        if (x_ret) x_ret_t <= !x_ret_t;
    end
    xmail #(.W(156)) u_from_core (.sclk(clk_core), .dclk(clk),
        .din({x_fb_base, x_fb_w, x_fb_h, x_fb_stride, x_rendering, x_wait, x_hide, x_oset_t, x_onew_h, x_fill, x_shown,
              x_ret_t}),
        .dout({fb_base, fb_w, fb_h, fb_stride, rendering, c_wait, f_hide, f_oset_t, f_onew, pic_fill, shown, f_ret_t}));
    always_ff @(posedge clk) begin f_oset_d <= f_oset_t; f_ret_d <= f_ret_t; end
    // the core's requests and its mask as before, a pulse a flag's turn; mask bit 5 set: the OSD's VR2 lines are shown
    // (fpga/confstr/pinedra.txt, h5)
    assign c_hide = f_hide | 16'h0020;
    assign c_oset = f_oset_t != f_oset_d;
    assign c_onew = f_onew;
    assign vid_retimed = f_ret_t != f_ret_d;
    // (level 2 on: bits 67:66, the list from 133 MHz down, so that a core without saved options starts at 133 MHz;
    // bits 65:64, the list from 100 MHz up that the builds of level 1 read, are left alone: an options file saved for
    // one of those says nothing here)
    assign gc_code = {1'b0, ~opt[67:66]};
    initial begin x_oset_t = 1'b0; x_ret_t = 1'b0; f_oset_d = 1'b0; f_ret_d = 1'b0; end
    core_top u_core (.clk(clk_core), .clk_2x(clk_core), .rst(core_rst),
        .ddr_rd(c_rd), .ddr_we(c_we), .ddr_addr(c_addr), .ddr_burstcnt(c_bcnt), .ddr_din(c_din), .ddr_be(c_be),
        .ddr_busy(c_busy), .ddr_dout(c_dout), .ddr_dout_ready(c_dout_ready),
        .fb_base(x_fb_base), .fb_w(x_fb_w), .fb_h(x_fb_h), .fb_stride(x_fb_stride), .rendering(x_rendering),
        .hdmi_vbl(vbl), .hdmi_wait(x_wait), .hdmi_waits(1'b1),
        .vid_31k(x_31k), .vid_50hz(x_50hz), .vid_lines(x_lines), .vsync_analog(x_vsa),
        .vid_r, .vid_g, .vid_b, .vid_hs, .vid_vs, .vid_de, .vid_f1, .vid_15k, .vid_pe, .vid_retimed(x_ret),
        .str_we(x_swe), .str_wa(x_swa), .str_wd(x_swd),
        .ps2_key(x_key), .ps2_mouse(x_mouse), .ps2_mouse_ext(x_mouse_ext), .joy(x_pad), .joy_l(x_stick_l),
        .joy_r(x_stick_r), .pad_ev(x_pad_ev),
        .status(x_opt), .osd_hide(x_hide), .opt_set(x_oset), .opt_new(x_onew), .pic_fill(x_fill), .alive(),
        .shown(x_shown), .vid_width(wc_width), .vclk_per(x_vc_per), .vclk_now(x_wc_now), .clk_code(x_gc_now), .clk_per(cm_per),
        .clk_vid);
    /* verilator lint_on PINCONNECTEMPTY */

    // the VR2 core's video is of the analog video clock (section 8.1): counted in it as well (vid_vmeter.sv)
    logic        vx_tog;
    logic [15:0] vx_de1;
    logic [13:0] vx_bp1;
    logic [23:0] vx_frame;
    vid_vmeter u_vmeter (.vclk(clk_vid), .hs(vid_hs), .vs(vid_vs), .de(vid_de), .f1(vid_f1), .tog(vx_tog),
        .de1(vx_de1), .bp1(vx_bp1), .frame(vx_frame));
    vid_meter u_meter (.clk, .rst, .hs_a(vid_hs), .vs_a(vid_vs), .de_a(vid_de), .f1_a(vid_f1), .v15k_a(vid_15k),
        .vx_tog, .vx_de1, .vx_bp1, .vx_frame,
        .hdmi_vs(h_vs), .fb_w, .fb_h, .retimed(vid_retimed), .fill(q_fill), .hold(sel_ctl), .vmeas);

    // ================================================================ HDMI
    logic        run, t_hpol, t_vpol, t_rep;
    logic [12:0] t_hact, t_hfp, t_hs, t_hbp;
    logic [11:0] t_vact, t_vfp, t_vs, t_vbp, m_w;
    vid_mode u_mode (.clk, .rst, .vm_start, .vm_done, .cfg_set, .pll_wr, .pll_addr, .pll_data,
        .vm_w, .vm_hfp, .vm_hs, .vm_hbp, .vm_h, .vm_vfp, .vm_vs, .vm_vbp, .vm_rep, .vm_hpol, .vm_vpol,
        .hdmi_vs(h_vs), .pll_locked(hdmi_ok), .run,
        .t_hact, .t_hfp, .t_hs, .t_hbp, .t_vact, .t_vfp, .t_vs, .t_vbp, .t_hpol, .t_vpol, .t_rep, .m_w,
`ifdef PND_DBG_START
        .dbg(dbg_vm),
`endif
        .mclk(clk1_50), .mrst, .m_write, .m_addr, .m_data, .m_wait, .m_reset);

    logic [31:0] f_base;
    logic [13:0] f_stride;
    logic [11:0] f_w, f_h, g_y0, g_ph;
    logic [12:0] g_x0, g_pw;
    logic [1:0]  g_hmode, g_vmode;
    logic [25:0] g_hstep, g_vstep;
    /* verilator lint_off PINCONNECTEMPTY */
    vid_geom u_geom (.clk, .rst, .vbl, .fb_base, .fb_w, .fb_h, .fb_stride, .m_w, .m_h(t_vact), .m_rep(t_rep),
        .set_w, .set_h, .free_scale, .fill(q_fill), .flt(filter != 3'd0),
        .f_base, .f_stride, .f_w, .f_h, .g_x0, .g_pw, .g_y0, .g_ph, .g_hmode, .g_vmode, .g_hstep, .g_vstep, .ok());
    /* verilator lint_on PINCONNECTEMPTY */

    // the framebuffer's reader, on the HPS's clock
    logic        v_rd, v_busy, v_dout_ready, g0_rst, fl, wt;
    logic [27:0] v_addr;
    logic [7:0]  v_bcnt;
    logic [127:0] v_dout;
    logic [10:0] want;
    logic [4:0]  lb_we;
    logic [8:0]  lb_wa;
    logic [95:0] lb_wd;
    logic [9:0]  lb_off;
    /* verilator lint_off PINCONNECTEMPTY */
    mem_guard #(.AW(28), .DW(128)) u_g0 (.clk(clk_user), .rst(1'b0), .stop(stop0_s[2]), .u_rst(g0_rst), .quiet(),
        .u_rd(v_rd), .u_we(1'b0), .u_addr(v_addr), .u_bcnt(v_bcnt), .u_din(128'd0), .u_be(16'd0),
        .u_busy(v_busy), .u_dout(v_dout), .u_dout_ready(v_dout_ready),
        .p_rd(p0_rd), .p_we(), .p_addr(p0_addr), .p_bcnt(p0_bcnt), .p_din(), .p_be(),
        .p_busy(p0_busy), .p_dout(p0_dout), .p_dout_ready(p0_dout_ready));
    /* verilator lint_on PINCONNECTEMPTY */
    vid_fetch u_fetch (.clk(clk_user), .rst(g0_rst), .f_base, .f_stride, .f_w, .f_h, .fl, .want, .wt,
        .m_rd(v_rd), .m_addr(v_addr), .m_bcnt(v_bcnt), .m_busy(v_busy), .m_dout(v_dout), .m_dout_ready(v_dout_ready),
        .lb_we, .lb_wa, .lb_wd, .lb_off);

    // the pixel clock's side stops while the mode is changed
    logic [2:0] prst_s;
    always_ff @(posedge clk_hdmi or negedge run)
        if (!run) prst_s <= 3'b111;
        else      prst_s <= {prst_s[1:0], 1'b0};
    wire prst = prst_s[2];

    // The core's wish to wait for a frame (section 17) counts unless the pins show direct video
    // (`dv` below: the picture there is the core's own, and HDMI's frames stay the mode's).
    // Main's linear framebuffer, the other case the section names, is not shown here at all.
    logic fwait;
    always_ff @(posedge clk) fwait <= c_wait & ~(cfg[10] & ~cfg[12]);

    logic [23:0] s_rgb, s_rgb_m, h_rgb, k_rgb, hk_rgb;
    logic        s_hs, s_vs, s_de, h_hs, h_de, s_de_e, s_vs_e;
    vid_scale u_scale (.clk(clk_hdmi), .rst(prst), .t_hact, .t_hfp, .t_hs, .t_hbp, .t_vact, .t_vfp, .t_vs, .t_vbp,
        .f_w, .g_x0, .g_pw, .g_y0, .g_ph, .g_hmode, .g_vmode,
        .g_hstep, .g_vstep, .black(~shown), .fwait, .fl, .want, .wt,
        .wclk(clk_user), .lb_we, .lb_wa, .lb_wd, .lb_off, .tclk(clk), .t_we, .t_wa, .t_wd,
        .rgb(s_rgb), .rgb_m(s_rgb_m), .hs(s_hs), .vs(s_vs), .de(s_de), .de_e(s_de_e), .vs_e(s_vs_e), .vbl);
    // The shadow mask (section 24.5): the scaler's picture masked, three pixels later, into the
    // HDMI overlay beside the picture itself. The HDMI pins take the overlay over the masked one
    // (hk_rgb), the analog pins with the HDMI path's picture the overlay over the other (h_rgb):
    // the mask is HDMI's only, and the menu is never masked.
    vid_mask u_mask (.clk, .m_we, .m_wa, .m_wd, .mk_on, .mk_turn, .mk_dbl, .mk_rows, .mk_cols,
        .vclk(clk_hdmi), .i_rgb(s_rgb_m), .i_de_e(s_de_e), .i_vs_e(s_vs_e), .o_rgb(k_rgb));
    /* verilator lint_off PINCONNECTEMPTY */
    osd_layer u_osd_h (.clk, .rst, .stb, .word, .sel(sel_osd_hdmi), .menu_open(),
        .vclk(clk_hdmi), .ce(1'b1), .i_rgb(s_rgb), .i_hs(s_hs), .i_vs(s_vs), .i_de(s_de),
        .i_rgbx(k_rgb), .o_rgbx(hk_rgb),
        .o_rgb(h_rgb), .o_hs(h_hs), .o_vs(h_vs), .o_de(h_de));

    // ================================================================ the analog path and direct video
    // The pixel enable is the scanout's (vid_pe, core 0.3.0; section 28): 1 once a pixel, in the clock after the
    // video outputs changed, and always at 31 kHz. A divider here took every other clock at 15 kHz before, which
    // a line of an odd number of clocks met on the other clock in every second line.
    wire         ce_vid = vid_pe;

    logic [23:0] a_rgb, d_rgb, vga_rgb;
    logic        a_hs, a_vs, a_de, d_hs, d_vs, d_de, vga_hs_o, vga_vs_o, vga_de, vga_cs;
    osd_layer u_osd_a (.clk, .rst, .stb, .word, .sel(sel_osd_analog), .menu_open(),
        .vclk(clk_vid), .ce(ce_vid), .i_rgb({vid_r, vid_g, vid_b}), .i_hs(vid_hs), .i_vs(vid_vs), .i_de(vid_de),
        .i_rgbx(24'd0), .o_rgbx(),
        .o_rgb(a_rgb), .o_hs(a_hs), .o_vs(a_vs), .o_de(a_de));
    /* verilator lint_on PINCONNECTEMPTY */

    // main's configuration: direct video; the HDMI path's picture on the analog pins. And its
    // command 0x41 (section 19): the colour encoder for composite and S-Video screens, on only
    // while the analog pins show the core's own video (the HDMI path's picture is no TV
    // signal). The encoder's values go to the pins as they are: YPbPr gives way to it.
    // A board with an encoder of its own gets the carrier alone, on the vertical sync pin that
    // composite sync leaves free (section 19.9): with composite sync and the core's own 15 kHz
    // R, G, B only.
    logic dv, vga_h, yc_on, ypbpr_a, sub_on;
    always_ff @(posedge clk) begin
        dv      <= cfg[10] & ~cfg[12];
        vga_h   <= cfg[2] | cfg[12];
        yc_on   <= yc_p0[0] & ~(cfg[2] | cfg[12]);
        sub_on  <= yc_sub & ~yc_p0[0] & cfg[3] & ~(cfg[2] | cfg[4] | cfg[5] | cfg[12]);
        ypbpr_a <= cfg[5] & ~(yc_p0[0] & ~(cfg[2] | cfg[12]));
    end

    // The encoder stands between the overlay and the path's two outputs, so that direct video
    // carries what the analog pins carry. Off, it hands the overlay's video on as it comes; on,
    // the syncs wait the six clocks the colours take (yc_enc.sv).
    logic [23:0] y_rgb;
    logic        y_hs, y_vs, y_de, y_enc, y_car;
    yc_enc u_yc (.clk(clk_vid), .on(yc_on), .cvbs(yc_p0[1]), .pal(yc_p0[2]), .inc(yc_inc), .burst(yc_bst),
        .i_rgb(a_rgb), .i_hs(a_hs), .i_vs(a_vs), .i_de(a_de),
        .o_rgb(y_rgb), .o_hs(y_hs), .o_vs(y_vs), .o_de(y_de), .o_enc(y_enc), .o_car(y_car));
    dv_out u_dv (.clk(clk_vid), .ce(ce_vid), .rgb(y_rgb), .hs(y_hs), .vs(y_vs), .de(y_de), .csync(cfg[3]),
        .enc(y_enc), .o_rgb(d_rgb), .o_hs(d_hs), .o_vs(d_vs), .o_de(d_de));
    // The HDMI pins' clock: the pixel clock, or the core's video clock for direct video. Both
    // PLLs reach one clock multiplexer of the chip only (the fitter said so), and this is it.
    // (Its inputs 2 and 3 are the ones that take a PLL's clock.)
    logic clk_hout;
    clk_sel_u u_hsel (.inclk0x(1'b0), .inclk1x(1'b0), .inclk2x(clk_hdmi), .inclk3x(clk_vid),
        .clkselect({1'b1, dv}), .ena(1'b1), .outclk(clk_hout));

    // the HDMI pins: their registers, and the clock turned round so that the transmitter takes
    // the data in the middle of a pixel. The pins are at one edge of the chip and the picture
    // is made wherever there is room: two registers on the way (one still on the pixel clock,
    // one on the pins' clock, where the choice for direct video is made).
    logic [26:0] hp1, hp2;
    always_ff @(posedge clk_hdmi) hp1 <= {h_de, h_hs, h_vs, hk_rgb};
    always_ff @(posedge clk_hout) begin
        hp2 <= dv ? {d_de, d_hs, d_vs, d_rgb} : hp1;
        {hdmi_de, hdmi_hs, hdmi_vs, hdmi_d} <= hp2;
    end
    clk_pin u_hck (.clk(clk_hout), .run(1'b1), .oe(1'b1), .pin(hdmi_clk));

    // The analog pins: a stage for each picture on its own clock, and the choice between the
    // two behind them (it changes only with main's configuration). So the pins have no
    // registers of their own; their bits may differ by a nanosecond or two.
    logic [23:0] va_rgb, vh_rgb;
    logic        va_hs, va_vs, va_de, va_cs, vh_hs, vh_vs, vh_de, vh_cs;
    analog_out u_ana_a (.clk(clk_vid), .sel_h(1'b0), .a_rgb(y_rgb), .a_hs(y_hs), .a_vs(y_vs), .a_de(y_de),
        .h_rgb(24'd0), .h_hs(1'b0), .h_vs(1'b0), .h_de(1'b0),
        .csync(cfg[3]), .ypbpr(ypbpr_a), .pol_h(1'b0), .pol_v(1'b0), .sub(sub_on), .car(y_car),
        .vga_rgb(va_rgb), .vga_hs(va_hs), .vga_vs(va_vs), .vga_de(va_de), .vga_cs(va_cs));
    analog_out u_ana_h (.clk(clk_hdmi), .sel_h(1'b1), .a_rgb(24'd0), .a_hs(1'b0), .a_vs(1'b0), .a_de(1'b0),
        .h_rgb, .h_hs, .h_vs, .h_de,
        .csync(cfg[3]), .ypbpr(cfg[5]), .pol_h(t_hpol), .pol_v(t_vpol), .sub(1'b0), .car(1'b0),
        .vga_rgb(vh_rgb), .vga_hs(vh_hs), .vga_vs(vh_vs), .vga_de(vh_de), .vga_cs(vh_cs));
    assign vga_rgb  = vga_h ? vh_rgb : va_rgb;
    assign vga_hs_o = vga_h ? vh_hs  : va_hs;
    assign vga_vs_o = vga_h ? vh_vs  : va_vs;
    assign vga_de   = vga_h ? vh_de  : va_de;
    assign vga_cs   = vga_h ? vh_cs  : va_cs;
    // the analog pixel clock, for the boards whose converter wants one
    wire clk_vga = vga_h ? clk_hdmi : clk_vid;

    // ================================================================ sound
    logic        s_rd, s_busy, s_dout_ready, g2_rst, tick;
    logic [28:0] s_addr;
    logic [63:0] s_dout;
    logic [15:0] snd_l, snd_r;
    logic        i2s_bclk, i2s_lrclk, i2s_data, spdif, dac_l, dac_r;
    /* verilator lint_off PINCONNECTEMPTY */
    mem_guard #(.AW(29), .DW(64)) u_g2 (.clk(clk_aud), .rst(arst_s[2]), .stop(stop2_s[2]), .u_rst(g2_rst), .quiet(),
        .u_rd(s_rd), .u_we(1'b0), .u_addr(s_addr), .u_bcnt(8'd1), .u_din(64'd0), .u_be(8'd0),
        .u_busy(s_busy), .u_dout(s_dout), .u_dout_ready(s_dout_ready),
        .p_rd(p2_rd), .p_we(), .p_addr(p2_addr), .p_bcnt(), .p_din(), .p_be(),
        .p_busy(p2_busy), .p_dout(p2_dout), .p_dout_ready(p2_dout_ready));
    /* verilator lint_on PINCONNECTEMPTY */
    snd_ring u_snd (.clk(clk_aud), .rst(g2_rst), .spi_clk, .spi_ss_n, .spi_mosi, .spi_miso,
        .m_rd(s_rd), .m_addr(s_addr), .m_busy(s_busy), .m_dout(s_dout), .m_dout_ready(s_dout_ready),
        .volume, .tick, .out_l(snd_l), .out_r(snd_r));
    snd_out u_sout (.clk(clk_aud), .rate96(cfg[6]), .in_l(snd_l), .in_r(snd_r), .tick,
        .i2s_bclk, .i2s_lrclk, .i2s_data, .spdif, .dac_l, .dac_r);

    assign hdmi_mclk  = clk_aud;
    assign hdmi_bclk  = i2s_bclk;
    assign hdmi_lrclk = i2s_lrclk;
    assign hdmi_i2s   = i2s_data;

    // ================================================================ the board
    logic mcp, sd_none, io_scl_low, io_sda_low;
    wire  led_u = rendering;
    wire  led_d = rendering | led_req;
    board_io u_board (.clk(clk2_50), .key_n, .sw, .pin_user_n(btn_user_n), .pin_osd_n(btn_osd_n),
        .pin_reset_n(btn_reset_n), .io_en_n, .sd_cd(alt_cd_spdif),
        .scl_low(io_scl_low), .sda_low(io_sda_low), .sda_in(io_sda),
        .led_power(1'b1), .led_disk(led_d), .led_user(led_u),
        .btn_osd, .btn_user, .mcp, .io_dig, .sd_none, .core_rst(btn_core_rst), .hps_cold_n(cold_rst_n));
    assign io_scl = io_scl_low ? 1'b0 : 1'bz;
    assign io_sda = io_sda_low ? 1'b0 : 1'bz;

    // the DE10-Nano's LEDs: user, disk, power, "the HDMI clock is locked"; main may take any over
    wire [7:0] led_own = {1'b0, hdmi_ok, 1'b0, 1'b1, 1'b0, led_d, 1'b0, led_u};
    always_ff @(posedge clk) led <= (led_take & led_state) | (~led_take & led_own);

    // the I/O board's pins are released with "digital I/O" and without a board
    wire io_off = io_dig | (~mcp & io_en_n);
    wire sog    = cfg[9];
    wire i2s_a  = sw_lo[0] | mcp;                    // the analog audio pins carry I2S

    assign vga_r  = io_off ? 6'bz : vga_rgb[23:18];
    assign vga_g  = io_off ? 6'bz : vga_rgb[15:10];
    assign vga_b  = io_off ? 6'bz : vga_rgb[7:2];
    assign vga_hs = io_off ? 1'bz : vga_hs_o;
    assign vga_vs = io_off ? 1'bz : vga_vs_o;

    // the colours' two low bits, for boards with 8-bit converters, where no second SD card is
    wire lowbits = ~io_off & (sd_none | mcp);
    assign sd2_clk = lowbits ? vga_rgb[9]  : 1'bz;
    assign sd2_cmd = lowbits ? vga_rgb[8]  : 1'bz;
    assign sd2_dat = lowbits ? {vga_rgb[17:16], vga_rgb[1:0]} : 4'bz;

    // the three sound pins from registers on the audio clock, placed in the pins' I/O cells (Pinedra.qsf,
    // FAST_OUTPUT_REGISTER), as MiSTer's framework since 2026-10-16: through logic only, a placement of the
    // core made the analog jack crackle there, and the I2S an expander board's DAC takes is on these pins
    logic aud_l_q, aud_r_q, aud_spdif_q;
    always_ff @(posedge clk_aud) begin
        aud_l_q     <= i2s_a ? i2s_bclk  : dac_l;
        aud_r_q     <= i2s_a ? i2s_data  : dac_r;
        aud_spdif_q <= i2s_a ? i2s_lrclk : spdif;
    end
    assign aud_l     = io_off ? 1'bz : aud_l_q;
    assign aud_r     = io_off ? 1'bz : aud_r_q;
    assign aud_spdif = io_off ? 1'bz : aud_spdif_q;
    // with an expander the card detect pin is S/PDIF: pulled low for a 0
    assign alt_cd_spdif = (mcp & ~spdif) ? 1'b0 : 1'bz;

    // LEDs: lit by pulling low. With an expander the LEDs are its own, and the pins carry the
    // analog picture's data enable, the sync for sync on green (low during the sync and high
    // between; low throughout when sync on green is off) and the analog pixel clock.
    assign led_power = io_off ? 1'bz : mcp ? vga_de : 1'b0;
    assign led_disk  = io_off ? 1'bz : mcp ? (sog & ~vga_cs) : (led_d ? 1'b0 : 1'bz);
    clk_pin u_vck (.clk(clk_vga), .run(mcp), .oe(~io_off & (mcp | led_u)), .pin(led_user));
    // the older boards make sync on green from this pin: high between the syncs, released
    // during them, never low
    assign alt_cs   = (~mcp & ~io_off & sog & ~vga_cs) ? 1'b1 : 1'bz;
    assign alt_clk  = 1'bz;
    assign alt_mosi = 1'bz;

    // switch 1: I2S on the user port
    assign user_io[2] = sw_lo[1] ? i2s_data  : 1'bz;
    assign user_io[4] = sw_lo[1] ? i2s_bclk  : 1'bz;
    assign user_io[5] = sw_lo[1] ? i2s_lrclk : 1'bz;
    assign {user_io[6], user_io[3], user_io[1:0]} = 4'bz;

    // not used by Pinedra
    assign {adc_convst, adc_sck, adc_sdi} = 3'bz;
    assign sdram_dq = 16'bz;
    assign sdram_a = 13'd0;
    assign sdram_ba = 2'd0;
    assign {sdram_clk, sdram_cke} = 2'b00;
    assign {sdram_cs_n, sdram_ras_n, sdram_cas_n, sdram_we_n, sdram_dqml, sdram_dqmh} = 6'b111111;
`ifdef PND_DBG_START
    // The test build's wires (above, at the link), sixteen pages of three, a page for 2^21 clocks (21 ms); the status
    // word's bit 20 stays 0 (main reads it as the HDMI transmitter's interrupt line). This set is for a core that
    // never writes its tag (doc/VR2_RTL.md section 26): the PLLs and their block, the core's stop, its clocks, its port.
    // tools/vr2/vr2state.py reads it on the MiSTer.
    //    0 {the second block's wait, gpu_clk's turn, vid_width's turn}
    //    1 {the core asked a write (stays), the second block's reset, vid_mode writing}
    //    2 {gpu_clk asking, vid_width asking, the HDMI block's reset}
    //    3 {the core's PLL locked, the HDMI PLL locked, the video PLL locked}
    //    4 {HDMI running, the core held for a clock change, the core's clock let through}
    //    5 gpu_clk's state
    //    6 {the first 20 ms, the HPS holds its reset, main asks a reset}
    //    7 {the reset button, the stop as the core's guard takes it, the guard's reset of the core}
    //    8 {the core's reset, the core PLL's reset stage, the core's port at rest}
    //    9 {a mode asked of vid_mode, CLK1 alive (toggles every 0.34 s), the idle block's watchdog fired (stays)}
    //   10 {the core's clock alive (toggles every 3,000,000 clocks), the video clock alive (every 1,000,000), the
    //       audio PLL locked}
    //   11 {the port busy, a write reached the port (stays), a write taken by the port (stays)}
    //   12 {the lock the second block sees, its phase_done, mdio_dis}
    //   13 the clock code the PLL has           14 the clock code asked for
    //   15 {the core's PLL reset for want of its lock (stays), the video PLL the same, vid_width not idle}
    logic [24:0] dbg_hn = 25'd0;
    always_ff @(posedge clk1_50) dbg_hn <= dbg_hn + 25'd1;
    logic [22:0] dbg_cn = 23'd0;
    logic        dbg_ct = 1'b0, dbg_cwe = 1'b0, dbg_pwe = 1'b0, dbg_ptk = 1'b0;
    always_ff @(posedge clk_core) begin
        if (dbg_cn == 23'd2999999) begin dbg_cn <= 23'd0; dbg_ct <= !dbg_ct; end
        else dbg_cn <= dbg_cn + 23'd1;
        if (c_we) dbg_cwe <= 1'b1;
        if (p1_we) dbg_pwe <= 1'b1;
        if (p1_we && !p1_busy) dbg_ptk <= 1'b1;
    end
    logic [19:0] dbg_vn = 20'd0;
    logic        dbg_vt = 1'b0;
    always_ff @(posedge clk_vid) begin
        if (dbg_vn == 20'd999999) begin dbg_vn <= 20'd0; dbg_vt <= !dbg_vt; end
        else dbg_vn <= dbg_vn + 20'd1;
    end
    logic [24:0] dbg_n = 25'd0;
    logic [2:0]  dbg_w;
    always_comb
        case (dbg_n[24:21])
            4'd0:    dbg_w = {b_wait, own_g, own_v};
            4'd1:    dbg_w = {dbg_cwe, m2_reset, m_write};
            4'd2:    dbg_w = {gc_req, wc_req, m_reset};
            4'd3:    dbg_w = {gpu_ok, hdmi_ok, vid_ok};
            4'd4:    dbg_w = {run, gpu_hold, gpu_ena};
            4'd5:    dbg_w = dbg_gs[2:0];
            4'd6:    dbg_w = {starting, ~h2f_rst_n, rst_req};
            4'd7:    dbg_w = {btn_core_rst, stop1_s[2], g1_rst};
            4'd8:    dbg_w = {core_rst, grst_s[2], g_quiet};
            4'd9:    dbg_w = {dbg_vm[0], dbg_hn[24], dbg_sh};
            4'd10:   dbg_w = {dbg_ct, dbg_vt, aud_ok};
            4'd11:   dbg_w = {p1_busy, dbg_pwe, dbg_ptk};
            4'd12:   dbg_w = {from_pll2[16], from_pll2[17], to_pll2[29]};
            4'd13:   dbg_w = gc_now;
            4'd14:   dbg_w = gc_code;
            default: dbg_w = {dbg_gs[3], dbg_ws[3], dbg_ws[0]};
        endcase
    always_ff @(posedge clk) begin
        dbg_n   <= dbg_n + 25'd1;
        dbg_start_s[0] <= {dbg_n[24:21], dbg_w, 1'b0};
        dbg_start_s[1] <= dbg_start_s[0];
    end
`endif
endmodule

// A clock on a pin, turned round: the pin rises in the middle of the clock's period, so that
// whoever takes data with it finds the data steady. Through the pin's own double-rate cell.
// Without `run` the pin is low instead (an LED lit).
module clk_pin (
    input  logic clk,
    input  logic run,
    input  logic oe,
    output wire  pin
);
`ifdef VERILATOR
    assign pin = oe ? (run & ~clk) : 1'bz;
`else
    altddio_out #(.width(1), .oe_reg("UNREGISTERED"), .power_up_high("OFF"), .extend_oe_disable("OFF"),
                  .intended_device_family("Cyclone V"), .invert_output("OFF"), .lpm_type("altddio_out"))
        u_ddr (.datain_h(1'b0), .datain_l(run), .outclock(clk), .oe(oe), .dataout(pin),
               .aclr(1'b0), .aset(1'b0), .outclocken(1'b1), .sclr(1'b0), .sset(1'b0), .oe_out());
`endif
endmodule
