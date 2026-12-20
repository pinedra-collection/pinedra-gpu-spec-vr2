// vr2_to_setup.sv - Pinedra GPU SPEC VR2: the arithmetic engine's triangles (DRAW tokens, vr2_fe_engine.sv) as the
// vertex words setup takes (doc/SPEC.md §6.1, format 0: x, y, z [23:0] with fog [31:24], 1/w, the colour as r [7:0]
// g b a [31:24], s, t, and under VR2 the offset colour as {0, b, g, r}). A DRAW's corner: x, y (S14.8), 1/w, u, v,
// base and offset colour (ARGB), 255 - fog. Its depth comes from the W plane (SPEC_VR2 §6.7), so z is 0 here. The
// triangle's flags go with its words: textured, the offset colour (the header's PCW bit 2).
//
// A field (SPEC_VR2 §6.13, PV19; `field` from the frame's descriptor): every corner's y, a volume's too, leaves as
// floor(y / 2) + 64 (the even lines) or - 64 (the odd lines).
//
// Modifier volumes (SPEC_VR2 §6.11; render.py _modifier_volumes): the opaque list's volume headers (MVH: list, PCW, ISP)
// number the volumes: a volume is the triangles from one header to the next with an instruction (ISP bits 31-29: 1
// inside, 2 outside), which is its last; a header's triangles are "open" (they set the parity) when it has an
// instruction but is not its volume's last (PCW bit 6 clear). Each header writes its volume's mode for the volume walk
// (`mt_*`: 1, 2, or 0 while no instruction ended it). A volume triangle (VDRAW: list, then x, y, 1/w a corner) goes to
// setup as a triangle whose words carry {open, number} and the volume flag (setup's record kind 2).
//
// Headers (HDR: list, PCW, ISP/TSP, TSP, TCW) go to the state translator (vr2_state.sv), which gives the triangles after
// them their state snapshot's index; each vertex word carries it, and whether the triangle is textured, beside it
// (setup takes a triangle's context with its first word). A header whose TSP clears "use alpha" (bit 20) makes its
// triangles' colours opaque (alpha 255), as the model's base colour.

module vr2_to_setup (
    input  logic        clk,
    input  logic        rst,
    input  logic        start,               // the frame's front end starts
    input  logic [31:0] bin_base,
    input  logic [7:0]  alpha_ref,
    input  logic [31:0] text_control,
    input  logic [31:0] fog_col,
    input  logic [1:0]  field,               // [0] the frame is drawn as a field, [1] its odd lines
    input  logic        in_valid,
    output logic        in_ready,
    input  logic        in_first,
    input  logic [2:0]  in_tag,
    input  logic [31:0] in_word,
    output logic        vw_valid,
    input  logic        vw_ready,
    output logic [31:0] vw_data,
    output logic [15:0] vw_state,            // the word's triangle's state snapshot
    output logic        vw_tex,              // and whether it is textured,
    output logic        vw_offs,             // has the offset colour
    output logic        vw_vol,              // a modifier volume's triangle, {open, the volume's number}
    output logic [10:0] vw_vinfo,
    // the frame's volumes' modes, for the volume walk
    output logic        mt_we,
    output logic [9:0]  mt_addr,
    output logic [1:0]  mt_mode,
    // the state snapshots' writes
    output logic        m_we,
    output logic [28:0] m_addr,
    output logic [7:0]  m_bcnt,
    output logic [63:0] m_din,
    output logic [7:0]  m_be,
    input  logic        m_busy,
    output logic        idle
);
    logic [2:0]  tag;
    logic [4:0]  k;                          // the token's word
    logic [31:0] cb [8];                     // a corner's words
    logic [31:0] hw [5];                     // a header's words
    logic [31:0] mw [3];                     // a volume header's words
    logic        mvh_v;
    logic [9:0]  vnum;                       // the current volume's number
    logic [2:0]  g_mode;                     // the last volume header's instruction
    logic        g_open, g_have;
    logic [1:0]  vf;                         // a volume corner's word
    logic        ev;                         // the corner being written is a volume's
    logic [3:0]  e;                          // the corner's setup words still to write (8 .. 1), 0 none
    logic        f_wr;
    logic [61:0] f_din, f_dout;
    logic [5:0]  f_count;
    logic        f_v;
    logic        hdr_v, hdr_ready, st_idle, cur_tex, cur_ua, cur_offs;
    logic [15:0] cur_idx;

    sync_fifo #(.W(62), .DEPTH(32)) u_vw (.clk, .rst, .wr(f_wr), .din(f_din), .pop(vw_valid && vw_ready),
        .dout(f_dout), .dvalid(f_v), .count(f_count));
    assign vw_valid = f_v;
    assign vw_data  = f_dout[31:0];
    assign vw_state = f_dout[47:32];
    assign vw_tex   = f_dout[48];
    assign vw_vol   = f_dout[60];
    assign vw_vinfo = f_dout[59:49];
    assign vw_offs  = f_dout[61];

    vr2_state u_state (.clk, .rst, .start, .bin_base, .alpha_ref, .text_control, .fog_col, .hdr_v, .hdr_ready,
        .h_list(hw[0][2:0]), .h_pcw(hw[1]), .h_isp(hw[2]), .h_tsp(hw[3]), .h_tcw(hw[4]), .cur_idx, .cur_tex, .cur_ua,
        .m_we, .m_addr, .m_bcnt, .m_din, .m_be, .m_busy, .idle(st_idle));

    // a field's y: half the frame's (rounded down), a quarter of a line (64) up or down
    wire [31:0] y_half = {cb[1][31], cb[1][31:1]};
    wire [31:0] y_fld = {y_half[31:6] + (field[1] ? 26'h3FFFFFF : 26'd1), y_half[5:0]};
    wire [31:0] y_out = field[0] ? y_fld : cb[1];
    wire [2:0] t_now = (in_valid && in_first) ? in_tag : tag;
    wire [4:0] k_now = (in_valid && in_first) ? 5'd0 : k;
    // a header's last word waits for the translator (the snapshot before it still being written); corners for their
    // words to be written
    assign in_ready = e == 4'd0 && !hdr_v && !mvh_v && !(t_now == 3'd1 && k_now == 5'd4 && !hdr_ready);
    wire take = in_valid && in_ready;

    always_ff @(posedge clk) begin
        f_wr <= 1'b0;
        hdr_v <= 1'b0;
        mvh_v <= 1'b0;
        mt_we <= 1'b0;
        // a volume header of the opaque list: the volume before it ended if its last header had an instruction
        if (mvh_v && mw[0][2:0] == 3'd1) begin
            logic [9:0] n;
            n = (g_have && (g_mode == 3'd1 || g_mode == 3'd2)) ? vnum + 10'd1 : vnum;
            vnum <= n;
            g_mode <= mw[2][31:29];
            g_open <= !mw[1][6] && mw[2][31:29] != 3'd0;
            g_have <= 1'b1;
            mt_we <= 1'b1; mt_addr <= n;
            mt_mode <= (mw[2][31:29] == 3'd1) ? 2'd1 : (mw[2][31:29] == 3'd2) ? 2'd2 : 2'd0;
        end
        if (take) begin
            tag <= t_now;
            k <= k_now + 5'd1;
            if (t_now == 3'd6 && k_now != 5'd0) begin
                cb[3'(k_now - 5'd1)] <= in_word;
                if (k_now[2:0] == 3'd0) e <= 4'd8;              // the corner's eighth word (its fog)
            end
            if (t_now == 3'd1 && k_now <= 5'd4) begin
                hw[3'(k_now)] <= in_word;
                if (k_now == 5'd1) cur_offs <= in_word[2];        // PCW bit 2: the offset colour
                if (k_now == 5'd4) hdr_v <= 1'b1;
            end
            if (t_now == 3'd2 && k_now <= 5'd2) begin
                mw[2'(k_now)] <= in_word;
                if (k_now == 5'd2) mvh_v <= 1'b1;
            end
            // a volume triangle's corner: x, y, 1/w into the corner's words
            if (t_now == 3'd7) begin
                if (k_now == 5'd0) vf <= 2'd0;
                else begin
                    cb[3'(vf)] <= in_word;
                    vf <= (vf == 2'd2) ? 2'd0 : vf + 2'd1;
                    if (vf == 2'd2) begin e <= 4'd8; ev <= 1'b1; end
                end
            end
            if (t_now == 3'd6 && k_now[2:0] == 3'd0 && k_now != 5'd0) ev <= 1'b0;
        end else if (e != 4'd0 && f_count < 6'd30) begin
            f_wr <= 1'b1;
            f_din[61:32] <= {!ev && cur_offs, ev, ev ? {g_open, vnum} : 11'd0, ev ? 1'b0 : cur_tex, cur_idx};
            case (e)
                4'd8: f_din[31:0] <= cb[0];                                                   // x
                4'd7: f_din[31:0] <= y_out;                                                   // y
                4'd6: f_din[31:0] <= ev ? 32'd0 : {cb[7][7:0], 24'd0};                        // fog, z
                4'd5: f_din[31:0] <= cb[2];                                                   // 1/w
                4'd4: f_din[31:0] <= ev ? 32'd0 : {cur_ua ? cb[5][31:24] : 8'hFF, cb[5][7:0], cb[5][15:8],
                                                   cb[5][23:16]};                             // a b g r
                4'd3: f_din[31:0] <= ev ? 32'd0 : cb[3];                                      // s
                4'd2: f_din[31:0] <= ev ? 32'd0 : cb[4];                                      // t
                default: f_din[31:0] <= ev ? 32'd0 : {8'd0, cb[6][7:0], cb[6][15:8], cb[6][23:16]};   // offset 0 b g r
            endcase
            e <= e - 4'd1;
        end
        if (rst || start) begin vnum <= 10'd0; g_have <= 1'b0; g_mode <= 3'd0; g_open <= 1'b0; end
        if (rst) begin k <= '0; e <= '0; f_wr <= 1'b0; tag <= '0; hdr_v <= 1'b0; mvh_v <= 1'b0; ev <= 1'b0; end
    end
    assign idle = e == 4'd0 && !f_v && !f_wr && f_count == '0 && !hdr_v && !mvh_v && st_idle;
endmodule
