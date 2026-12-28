// tb_vr2_ana: the analog path behind the VR2 core's scanout, as fpga/own/pinedra_top.sv wires it (rtl/vr2/vr2_scanout.sv,
// then fpga/own/osd_layer.sv with nothing shown, dv_out.sv, analog_out.sv with the two syncs and with composite sync,
// vid_vmeter.sv and vid_meter.sv), for what core 0.3.0 changed in the scanout (doc/FRAMEWORK_INTERFACE.md sections
// 28 and 30):
//   - the pins' line sync: every line as long as the scanout made it, the lines with the half pixel too (the
//     framework takes a pixel where vid_pe says so);
//   - composite sync, interlaced: every leading edge where a line sync begins, and one a frame half a line before one
//     (the field sync of the lower lines' field);
//   - direct video's data enable: the pixels of the picture it leaves out, a field (none at 60 Hz, the picture's last
//     line at 50 Hz), and the same lines in every field;
//   - W18 of main's command 0x23 (vid_meter.sv): one number after every field.
// The numbers go to run.py, which knows the mode's timing (sim/vr2_scanout/run.py's reference).
`timescale 1ns/1ps
module tb_vr2_ana;
    logic clk = 0, rst = 1, vclk = 0;
    always #5 clk = ~clk;
    real vhalf = 20.0;
    always #(vhalf) vclk = ~vclk;
    logic [4:0]  cfg_width;
    logic        cfg_31k, cfg_50hz;
    logic [1:0]  cfg_lines;
    logic [4:0]  cfg_hpos = 5'd0, cfg_vpos = 5'd0;
    logic [1:0]  cfg_blend = 2'd0;
    logic [79:0] cfg_scan;
    logic [31:0] fb_base = 32'h3000_0000;
    logic [11:0] fb_w = 12'd640, fb_h = 12'd480;
    logic [13:0] fb_stride = 14'd2560;
    logic        m_rd, m_busy = 1'b1, m_dout_ready = 1'b0;
    logic [28:0] m_addr;
    logic [7:0]  m_bcnt;
    logic [63:0] m_dout = 64'd0;
    logic [7:0]  vid_r, vid_g, vid_b;
    logic        vid_hs, vid_vs, vid_de, vid_f1, vid_15k, vid_pe, underrun;
    logic [31:0] shown_base;
    logic        taken, retimed, taken_il, taken_odd;
    vr2_scanout dut (.*);

    function automatic logic [31:0] hsh(input logic [31:0] a);
        logic [31:0] x;
        x = a * 32'h9E37_79B1; x = x ^ (x >> 16);
        x = x * 32'h85EB_CA6B; x = x ^ (x >> 13);
        return x | 32'h0101_0101;                     // no colour 0: a pixel of the picture is never black
    endfunction
    typedef struct { logic [28:0] a; int n; longint t; } rq_t;
    rq_t rq [$];
    longint cyc = 0;
    int nbeat = 0, underruns = 0;
    always_ff @(posedge clk) begin
        cyc <= cyc + 1;
        m_busy <= ($urandom_range(99) < 25);
        if (m_rd && !m_busy) rq.push_back('{m_addr, int'(m_bcnt), cyc + 14});
        m_dout_ready <= 1'b0;
        if (rq.size() > 0 && rq[0].t <= cyc && $urandom_range(3) != 0) begin
            logic [31:0] ba;
            ba = {rq[0].a, 3'b000} + 32'(8 * nbeat);
            m_dout <= {hsh(ba + 32'd4), hsh(ba)};
            m_dout_ready <= 1'b1;
            if (nbeat + 1 == rq[0].n) begin nbeat = 0; void'(rq.pop_front()); end
            else nbeat = nbeat + 1;
        end
        if (underrun) underruns <= underruns + 1;
    end

    // ---- the framework's analog path
    wire         ce_vid = vid_pe;
    logic [23:0] a_rgb, d_rgb, p_rgb, c_rgb;
    logic        a_hs, a_vs, a_de, d_hs, d_vs, d_de, p_hs, p_vs, p_de, p_cs, c_hs, c_vs, c_de, c_cs;
    osd_layer u_osd (.clk, .rst, .stb(1'b0), .word(16'd0), .sel(1'b0), .menu_open(),
        .vclk, .ce(ce_vid), .i_rgb({vid_r, vid_g, vid_b}), .i_hs(vid_hs), .i_vs(vid_vs), .i_de(vid_de),
        .i_rgbx(24'd0), .o_rgbx(), .o_rgb(a_rgb), .o_hs(a_hs), .o_vs(a_vs), .o_de(a_de));
    dv_out u_dv (.clk(vclk), .ce(ce_vid), .rgb(a_rgb), .hs(a_hs), .vs(a_vs), .de(a_de), .csync(1'b0), .enc(1'b0),
        .o_rgb(d_rgb), .o_hs(d_hs), .o_vs(d_vs), .o_de(d_de));
    analog_out u_ana (.clk(vclk), .sel_h(1'b0), .a_rgb, .a_hs, .a_vs, .a_de, .h_rgb(24'd0), .h_hs(1'b0), .h_vs(1'b0),
        .h_de(1'b0), .csync(1'b0), .ypbpr(1'b0), .pol_h(1'b0), .pol_v(1'b0), .sub(1'b0), .car(1'b0),
        .vga_rgb(p_rgb), .vga_hs(p_hs), .vga_vs(p_vs), .vga_de(p_de), .vga_cs(p_cs));
    analog_out u_anc (.clk(vclk), .sel_h(1'b0), .a_rgb, .a_hs, .a_vs, .a_de, .h_rgb(24'd0), .h_hs(1'b0), .h_vs(1'b0),
        .h_de(1'b0), .csync(1'b1), .ypbpr(1'b0), .pol_h(1'b0), .pol_v(1'b0), .sub(1'b0), .car(1'b0),
        .vga_rgb(c_rgb), .vga_hs(c_hs), .vga_vs(c_vs), .vga_de(c_de), .vga_cs(c_cs));
    logic         vx_tog;
    logic [15:0]  vx_de1;
    logic [13:0]  vx_bp1;
    logic [23:0]  vx_frame;
    logic [319:0] vmeas;
    vid_vmeter u_vmeter (.vclk, .hs(vid_hs), .vs(vid_vs), .de(vid_de), .f1(vid_f1), .tog(vx_tog),
        .de1(vx_de1), .bp1(vx_bp1), .frame(vx_frame));
    vid_meter u_meter (.clk, .rst, .hs_a(vid_hs), .vs_a(vid_vs), .de_a(vid_de), .f1_a(vid_f1), .v15k_a(vid_15k),
        .vx_tog, .vx_de1, .vx_bp1, .vx_frame,
        .hdmi_vs(1'b0), .fb_w, .fb_h, .retimed, .fill(1'b0), .hold(1'b0), .vmeas);

    // ---- what is measured, in video clocks, once the mode has settled (from the field sync number `skip` on)
    int     skip = 4, fields = 6, vsyncs = 0;
    longint vcyc = 0;
    logic   vs_q = 1'b0;
    wire    on = vsyncs > skip && vsyncs <= skip + fields;
    always_ff @(posedge vclk) begin
        vcyc <= vcyc + 1;
        vs_q <= vid_vs;
        if (vid_vs && !vs_q) vsyncs <= vsyncs + 1;
    end
    // the pins' line sync (low during a pulse): its leading edges
    logic   ph_q = 1'b1;
    longint ph_t = -1, pmin = 1 << 30, pmax = 0;
    // composite sync on the horizontal pin (low during sync): the leading edges' distances, counted by length
    logic   ch_q = 1'b1;
    longint ch_t = -1;
    int     cdist [longint];
    always_ff @(posedge vclk) begin
        ph_q <= p_hs; ch_q <= c_hs;
        if (on) begin
            if (!p_hs && ph_q) begin
                if (ph_t >= 0) begin
                    if (vcyc - ph_t < pmin) pmin <= vcyc - ph_t;
                    if (vcyc - ph_t > pmax) pmax <= vcyc - ph_t;
                end
                ph_t <= vcyc;
            end
            if (!c_hs && ch_q) begin
                if (ch_t >= 0) cdist[vcyc - ch_t] = (cdist.exists(vcyc - ch_t) ? cdist[vcyc - ch_t] : 0) + 1;
                ch_t <= vcyc;
            end
        end
    end
    // direct video: the picture's pixels its data enable leaves out (a pixel leaves dv_out one pixel after it
    // came), a field; and the lines that have its data enable, a field
    logic   ade_q = 1'b0, dhs_q = 1'b0, dvs_q = 1'b0, line_de = 1'b0;
    int     miss = 0, dlines = 0, mmin = 1 << 30, mmax = -1, lmin = 1 << 30, lmax = -1, dfields = 0;
    always_ff @(posedge vclk) if (ce_vid) begin
        ade_q <= a_de;
        dhs_q <= d_hs; dvs_q <= d_vs;
        if (ade_q && !d_de) miss <= miss + 1;
        if (d_de) line_de <= 1'b1;
        if (d_hs && !dhs_q) begin
            if (line_de) dlines <= dlines + 1;
            line_de <= 1'b0;
        end
        if (d_vs && !dvs_q) begin
            if (on) begin
                dfields <= dfields + 1;
                if (miss < mmin) mmin <= miss;
                if (miss > mmax) mmax <= miss;
                if (dlines < lmin) lmin <= dlines;
                if (dlines > lmax) lmax <= dlines;
            end
            miss <= (ade_q && !d_de) ? 1 : 0; dlines <= 0;
        end
    end
    // W18 after every field: the values seen, and the meter's interlace bit
    int     w18min = 1 << 30, w18max = -1;
    logic   vsc_q = 1'b0, vsc = 1'b0, vsc1 = 1'b0;
    always_ff @(posedge clk) begin
        vsc1 <= vid_vs; vsc <= vsc1; vsc_q <= vsc;
        if (vsyncs > skip + 2 && vsc && !vsc_q) begin         // read as a field sync begins: the field before's words
            if (int'(vmeas[287:272]) < w18min) w18min <= int'(vmeas[287:272]);
            if (int'(vmeas[287:272]) > w18max) w18max <= int'(vmeas[287:272]);
        end
    end

    initial begin
        int v31, v50, vl, vwd, sc [5];
        if (!$value$plusargs("m31=%d", v31)) v31 = 1;
        if (!$value$plusargs("pal=%d", v50)) v50 = 0;
        if (!$value$plusargs("lines=%d", vl)) vl = 0;
        if (!$value$plusargs("width=%d", vwd)) vwd = 0;
        void'($value$plusargs("fields=%d", fields));
        cfg_width = vwd[4:0];
        vhalf = 20.0 * (100 - vwd) / 100.0;
        cfg_31k = v31[0]; cfg_50hz = v50[0]; cfg_lines = vl[1:0];
        for (int i = 0; i < 5; i++) sc[i] = 0;
        void'($value$plusargs("scan0=%h", sc[0])); void'($value$plusargs("scan1=%h", sc[1]));
        void'($value$plusargs("scan2=%h", sc[2])); void'($value$plusargs("scan3=%h", sc[3]));
        void'($value$plusargs("scan4=%h", sc[4]));
        cfg_scan = {sc[4][15:0], sc[3][15:0], sc[2][15:0], sc[1][15:0], sc[0][15:0]};
        repeat (8) @(posedge clk);
        rst = 0;
        wait (vsyncs > skip + fields);
        repeat (200) @(posedge clk);
        $display("underruns %0d", underruns);
        $display("pins_line %0d %0d", pmin, pmax);
        foreach (cdist[d]) $display("csync_dist %0d %0d", d, cdist[d]);
        $display("dv_missing %0d %0d", mmin, mmax);
        $display("dv_lines %0d %0d", lmin, lmax);
        $display("dv_fields %0d", dfields);
        $display("w18 %0d %0d", w18min, w18max);
        $display("interlaced %0d", vmeas[8]);
        $finish;
    end
    initial begin #2s; $display("timeout"); $finish; end
endmodule
