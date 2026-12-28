// vr2_scanout.sv - The VR2 core's analog video (doc/VR2_RTL.md R8): rtl/core/scanout.sv in the analog video clock's
// domain, so that the picture can be made narrower on a CRT by that clock (fpga/own/vid_width.sv,
// doc/FRAMEWORK_INTERFACE.md section 8.1) without losing a pixel. Everything scanout.sv's head says holds (the modes,
// the framebuffer's stepping, the refresh a program asks for, the position, the lines mixed against flicker), with
// these differences:
//
// Two clocks. `vclk` is the analog video clock (25 MHz x 100 / (100 - w) for a width of 100 - w percent, cfg_width = w,
// 0 to 20): the timing, the pixels and the outputs run on it, a pixel a clock at 31 kHz and every other clock at
// 15 kHz (the half pixel at a 15 kHz line's end one clock more). `clk` is the core's: the fetch, the line buffer's
// writes and the DDR port. Between them:
//   - the settings and the framebuffer (clk) go to vclk as one snapshot, taken there when a toggle has come through
//     and answered (the next one is sent only after the answer, so the words stand still while they are taken);
//   - at the end of a field's active lines (the take, vclk) the field's values go to clk with a toggle: what the fetch
//     needs (lines, interlace, the field, mixing, blank, the framebuffer of the snapshot) and whether the timing changed;
//   - at every other line's end the next line's number goes to clk with a toggle (a line is 30 us or more);
//   - the line buffer is a RAM written on clk and read on vclk.
//
// The width. The mode's line, as the refresh table makes it, L periods of vclk (a pixel's at 31 kHz, half of one at
// 15 kHz), becomes L' = round(L x S / 2^16) with S = round(2^16 x 100 / (100 - w)): the line keeps its time (within
// half a period) and its 640 pixels take that much less of it. A line sync's begin and end, x pixels from the line's
// start, become round((x S - 320 (S - 2^16)) / 2^16): each keeps its time from the middle of the active pixels, so the
// syncs keep their length and the picture its middle; the time the narrower picture leaves goes half to each porch.
// The position and the guards then as in scanout.sv, in the new pixels. At w = 0 everything is scanout.sv's timing.
// Every field's values in vclk: the mode, its entry, the width's scaling and the position in four registered steps
// from the snapshot (it changes rarely; a field begins as it stood a few clocks before its take).
//
// The outputs are in vclk: the framework samples them with the same clock, where vid_pe says so. vid_pe is the
// pixel clock a clock later: 1 in the clock after the outputs changed, so once a pixel at the same place in every
// pixel, the three clocks long one at a 15 kHz line's end too (core 0.3.0; doc/FRAMEWORK_INTERFACE.md section 28).
// Before, the framework took every other clock by a divider of its own, which a line of an odd number of clocks
// (a width that makes one, a program's refresh) met on the other clock in every second line: the lines left the
// analog path a clock longer and shorter in turn.
//
// The field sync's place in a line (core 0.3.0, as scanout.sv from the GL core's 1.6.5; section 30 there).
// Progressive, it begins and ends where a line begins (h 0). Interlaced, it begins and ends with a line sync's
// beginning in the field of the upper lines, and half a line before that place in the field of the lower lines:
// what tells the two fields apart to whatever takes the syncs as numbers (a receiver behind direct video), and
// the composite sync's edges then all lie on the half-line grid. Before, the interlaced field syncs began where
// a line begins, and half a line before that.
// underrun, shown_base, taken and retimed are in clk; with taken, taken_il (the mode is interlaced) and taken_odd (the
// field that begins is the one of the lower lines), for the field word a runtime that draws fields reads (SPEC_VR2
// §6.13, doc/CORE.md +0x2038).

module vr2_scanout (
    input  logic        clk,
    input  logic        rst,
    input  logic        vclk,
    input  logic        cfg_31k,
    input  logic        cfg_50hz,
    input  logic [1:0]  cfg_lines,
    input  logic [4:0]  cfg_hpos,
    input  logic [4:0]  cfg_vpos,
    input  logic [1:0]  cfg_blend,
    input  logic [79:0] cfg_scan,
    input  logic [4:0]  cfg_width,        // the picture 100 - w percent wide (0 .. 20, more: 20)
    input  logic [31:0] fb_base,
    input  logic [11:0] fb_w, fb_h,
    input  logic [13:0] fb_stride,
    output logic        m_rd,
    output logic [28:0] m_addr,
    output logic [7:0]  m_bcnt,
    input  logic        m_busy,
    input  logic [63:0] m_dout,
    input  logic        m_dout_ready,
    // in vclk
    output logic [7:0]  vid_r, vid_g, vid_b,
    output logic        vid_hs, vid_vs, vid_de,
    output logic        vid_f1,
    output logic        vid_15k,
    output logic        vid_pe,           // the outputs hold a new pixel: the framework's enable
    // in clk
    output logic        underrun,
    output logic [31:0] shown_base,
    output logic        taken,
    output logic        taken_il, taken_odd,
    output logic        retimed
);
    localparam logic [9:0] ACT_W = 10'd640;
    localparam logic [7:0] BURST = 8'd64;
    localparam int SW = 1 + 1 + 2 + 5 + 5 + 2 + 80 + 5 + 32 + 12 + 12 + 14;      // the snapshot
    localparam int DW = 10 + 10 + 1 + 1 + 2 + 1 + 1 + 32 + 12 + 12 + 14;        // a field's values

    // ================================================================== the reset in vclk
    logic [2:0] vr_s;
    always_ff @(posedge vclk or posedge rst)
        if (rst) vr_s <= 3'b111;
        else     vr_s <= {vr_s[1:0], 1'b0};
    wire vrst = vr_s[2];
    // the timing waits for the first snapshot and the mode's steps after it (tm_rst)
    logic       s_got;
    logic [3:0] s_wait;
    wire        tm_rst = vrst || s_wait != 4'd0 || !s_got;

    // ================================================================== the snapshot, clk to vclk
    wire  [SW-1:0] s_now = {cfg_31k, cfg_50hz, cfg_lines, cfg_hpos, cfg_vpos, cfg_blend, cfg_scan,
                            (cfg_width > 5'd20) ? 5'd20 : cfg_width, fb_base, fb_w, fb_h, fb_stride};
    logic [SW-1:0] s_out, s_in;
    logic          s_tog, s_busy, s_ack, s_first;
    logic [2:0]    s_ack_s;
    // the values differ from the snapshot sent: a clock behind them (timing, 2026-12-19: the comparison of all of them
    // led into the snapshot's enable). While a snapshot is on its way nothing is taken, so the flag is current again
    // long before the next one can go
    logic          s_diff;
    always_ff @(posedge clk) begin
        s_diff <= s_now != s_out;
        s_ack_s <= {s_ack_s[1:0], s_ack};
        if (s_busy && s_ack_s[2] == s_tog) s_busy <= 1'b0;
        else if (!s_busy && (s_first || s_diff)) begin
            s_out <= s_now; s_tog <= !s_tog; s_busy <= 1'b1; s_first <= 1'b0;
        end
        if (rst) begin s_busy <= 1'b0; s_first <= 1'b1; s_tog <= 1'b0; s_ack_s <= 3'd0; end
    end
    logic [2:0] s_tog_s;
    always_ff @(posedge vclk) begin
        s_tog_s <= {s_tog_s[1:0], s_tog};
        if (s_tog_s[2] != s_tog_s[1]) begin
            s_in <= s_out;                                           // stands still until answered
            if (!s_got) begin s_got <= 1'b1; s_wait <= 4'd8; end
        end else if (s_wait != 4'd0) s_wait <= s_wait - 4'd1;
        s_ack <= s_tog_s[2];
        if (vrst) begin s_tog_s <= 3'd0; s_ack <= 1'b0; s_got <= 1'b0; s_wait <= 4'd0; end
    end
    logic        i31, i50, ifbz;
    logic [1:0]  ilines, iblend;
    logic [4:0]  ihpos, ivpos, iwidth;
    logic [79:0] iscan;
    logic [31:0] ibase;
    logic [11:0] iw, ih;
    logic [13:0] istride;
    assign {i31, i50, ilines, ihpos, ivpos, iblend, iscan, iwidth, ibase, iw, ih, istride} = s_in;

    // ================================================================== the width's factor
    // S = round(2^16 x 100 / (100 - w)), C = 320 (S - 2^16)
    function automatic logic [16:0] sfac(input int w);
        return 17'((64'd6553600 + 64'((100 - w) / 2)) / 64'(100 - w));
    endfunction
    logic [16:0] stbl [21];
    genvar gi;
    generate for (gi = 0; gi < 21; gi = gi + 1) begin : g_s
        assign stbl[gi] = sfac(gi);
    end endgenerate

    // ================================================================== mode (vclk)
    // the field's values, taken at the end of its active lines (take)
    logic       m31, mil, blank;
    logic       mhalf;
    logic [1:0] mbl;
    logic [9:0] h_tot, hs_b, hs_e, hg_b, hg_w;
    logic [9:0] v_act, v_tot, vs_b, vs_e, vs_h1, vg_b, vg_t;

    // A: the mode and the entry
    logic       a31, a50, ail;
    logic [15:0] asc;
    logic [16:0] afac;
    wire        il_now = !i31 && (ilines == 2'd1 || (ilines != 2'd2 && ih > (i50 ? 12'd288 : 12'd240)));
    wire [2:0]  mi_now = i31 ? 3'd0 : i50 ? (il_now ? 3'd3 : 3'd4) : (il_now ? 3'd1 : 3'd2);
    always_ff @(posedge vclk) begin
        a31 <= i31; a50 <= i50; ail <= il_now;
        asc <= iscan[16 * mi_now +: 16];
        afac <= stbl[iwidth];
    end
    // B: the line, the field and the syncs as the entry makes them (scanout.sv's)
    logic [9:0] c_vact, c_htot, c_hsb, c_hse, c_vtot, c_vsb, c_vse;
    logic       c_half;
    logic signed [9:0] c_lp;
    logic signed [6:0] c_nd;
    logic signed [9:0] c_hsh, c_hfp;
    logic signed [6:0] c_vsh, c_vfp;
    always_comb begin
        c_vact = a31 ? 10'd480 : a50 ? 10'd288 : 10'd240;
        c_lp   = a31 ? {asc[8], asc[8:0]} : {{2{asc[8]}}, asc[8:1]};
        c_half = !a31 && asc[0];
        c_nd   = asc[15:9];
        c_hfp  = a31 ? -10'sd8 : a50 ? -10'sd18 : -10'sd16;
        c_vfp  = a31 ? -7'sd7 : 7'sd0;
        c_hsh  = (c_lp < c_hfp) ? c_hfp : c_lp;
        c_vsh  = (c_nd < c_vfp) ? c_vfp : c_nd;
        c_htot = (a31 ? 10'd794 : a50 ? (ail ? 10'd800 : 10'd801) : (ail ? 10'd794 : 10'd796)) + 10'(c_lp);
        c_hsb  = (a31 ? 10'd653 : a50 ? 10'd666 : 10'd664) + 10'(c_hsh);
        c_hse  = (a31 ? 10'd749 : a50 ? 10'd725 : 10'd722) + 10'(c_hsh);
        c_vtot = (a31 ? 10'd525 : a50 ? (ail ? 10'd313 : 10'd312) : (ail ? 10'd263 : 10'd262)) + 10'(c_nd);
        c_vsb  = (a31 ? 10'd490 : a50 ? 10'd290 : 10'd243) + 10'(c_vsh);
        c_vse  = (a31 ? 10'd492 : a50 ? 10'd293 : 10'd246) + 10'(c_vsh);
    end
    logic       b31, bil;
    logic [9:0] bvact, bvtot, bvsb, bvse;
    logic [10:0] bper;                                   // the line in periods of vclk
    logic [9:0] bhsb, bhse;
    logic [16:0] bfac;
    always_ff @(posedge vclk) begin
        b31 <= a31; bil <= ail; bvact <= c_vact; bvtot <= c_vtot; bvsb <= c_vsb; bvse <= c_vse;
        bper <= a31 ? {1'b0, c_htot} : {c_htot, c_half};
        bhsb <= c_hsb; bhse <= c_hse; bfac <= afac;
    end
    // B2: the width: the line and the line sync scaled
    logic        e31, eil;
    logic [9:0]  evact, evtot, evsb, evse;
    logic [10:0] eper;
    logic [9:0]  ehsb, ehse;
    always_ff @(posedge vclk) begin
        logic [27:0] p, qb, qe;
        logic [23:0] c;
        c  = 24'(320 * ({7'd0, bfac} - 24'd65536));
        p  = 28'(bper) * 28'(bfac) + 28'd32768;
        qb = 28'(bhsb) * 28'(bfac) - 28'(c) + 28'd32768;
        qe = 28'(bhse) * 28'(bfac) - 28'(c) + 28'd32768;
        eper <= p[26:16];
        ehsb <= qb[25:16];
        ehse <= qe[25:16];
        e31 <= b31; eil <= bil; evact <= bvact; evtot <= bvtot; evsb <= bvsb; evse <= bvse;
    end
    wire [9:0] e_htot = e31 ? eper[9:0] : eper[10:1];
    wire       e_half = !e31 && eper[0];

    // C: the position: the syncs moved and the guards
    wire signed [11:0] dx    = {{6{ihpos[4]}}, ihpos, 1'b0};
    wire signed [11:0] dy    = {{7{ivpos[4]}}, ivpos};
    wire signed [11:0] s_hsb = $signed({2'b00, ehsb}) - dx;
    wire signed [11:0] s_hse = $signed({2'b00, ehse}) - dx;
    wire signed [11:0] s_hge = s_hse + (e31 ? 12'sd16 : 12'sd24) - $signed({2'b00, e_htot});
    wire signed [11:0] s_vsb = $signed({2'b00, evsb}) - dy;
    wire signed [11:0] s_vse = $signed({2'b00, evse}) - dy;
    wire signed [11:0] s_vgt = (e31 ? 12'sd16 : 12'sd8)
                             - ($signed({2'b00, evtot}) - (eil ? 12'sd2 : 12'sd0) - s_vse);
    logic [9:0] p_hsb, p_hse, p_hgw, p_vsb, p_vse, p_vgt;
    logic       q31, qil, qhalf;
    logic [9:0] qvact, qhtot, qvtot;
    always_ff @(posedge vclk) begin
        p_hsb <= s_hsb[9:0];
        p_hse <= s_hse[9:0];
        p_hgw <= (s_hge > 12'sd0) ? s_hge[9:0] : 10'd0;
        p_vsb <= s_vsb[9:0];
        p_vse <= s_vse[9:0];
        p_vgt <= (s_vgt > 12'sd0) ? s_vgt[9:0] : 10'd0;
        q31 <= e31; qil <= eil; qhalf <= e_half; qvact <= evact; qhtot <= e_htot; qvtot <= evtot;
    end

    // ================================================================== timing (vclk)
    // a pixel clock (ce) every clock at 31 kHz, every other at 15 kHz, three at a 15 kHz line's end with the half
    logic [1:0] cnt;
    wire        ce = cnt == 2'd0;
    logic [9:0] h, v;
    logic       fld, nfld;
    wire        eol    = (h == h_tot - 10'd1);
    wire [9:0]  v_last = v_tot - 10'd1 - {9'd0, mil & fld};
    wire        take   = ce && eol && (v == v_act - 10'd1);
    wire [9:0]  nv     = (v == v_last) ? 10'd0 : v + 10'd1;
    // the field's values for clk, and the line events
    logic [DW-1:0] d_out;
    logic          d_tog, l_tog;
    logic [9:0]    l_nv;

    always_ff @(posedge vclk) begin
        cnt <= ce ? (m31 ? 2'd0 : (eol && mhalf) ? 2'd2 : 2'd1) : cnt - 2'd1;
        if (ce) begin
            if (!eol) h <= h + 10'd1;
            else begin
                h <= 10'd0;
                if (take) v <= qvact;
                else begin
                    v <= nv;
                    if (v == v_last) fld <= nfld;
                    l_nv <= nv; l_tog <= !l_tog;
                end
            end
            if (take) begin
                m31   <= q31;
                mil   <= qil;
                h_tot <= qhtot;
                hs_b  <= p_hsb;
                hs_e  <= p_hse;
                hg_b  <= p_hsb - 10'd2;
                hg_w  <= p_hgw;
                mhalf <= qhalf;
                v_act <= qvact;
                v_tot <= qvtot;
                vs_b  <= p_vsb;
                vs_e  <= p_vse;
                vs_h1 <= p_hsb - (qhtot >> 1);               // the field of the lower lines: half a line before the line sync
                vg_b  <= p_vsb - 10'd1;
                vg_t  <= p_vgt;
                nfld  <= qil && !fld;
                blank <= (iw == 12'd0) || (ih == 12'd0);
                mbl   <= (qil && iw <= 12'd1024 && iblend != 2'd3) ? iblend : 2'd0;
                d_out <= {qvact, qil ? {qvact[8:0], 1'b0} : qvact, qil, qil && !fld,
                          (qil && iw <= 12'd1024 && iblend != 2'd3) ? iblend : 2'd0,
                          (iw == 12'd0) || (ih == 12'd0),
                          qhtot != h_tot || qvtot != v_tot || qhalf != mhalf || q31 != m31 || qil != mil,
                          ibase, iw, ih, istride};
                d_tog <= !d_tog;
            end
        end
        if (tm_rst) begin
            m31 <= 1'b1; mil <= 1'b0; blank <= 1'b1; mbl <= 2'd0; mhalf <= 1'b0; cnt <= 2'd0;
            h_tot <= 10'd794; hs_b <= 10'd653; hs_e <= 10'd749;
            hg_b <= 10'd651; hg_w <= 10'd0;
            v_act <= 10'd480; v_tot <= 10'd525; vs_b <= 10'd490; vs_e <= 10'd492;
            vs_h1 <= 10'd256; vg_b <= 10'd489; vg_t <= 10'd0;
            h <= 10'd792; v <= 10'd479; fld <= 1'b0; nfld <= 1'b0;
        end
        if (vrst) begin d_tog <= 1'b0; l_tog <= 1'b0; end
    end

    // ================================================================== line buffer: written on clk, read on vclk
    (* ramstyle = "M10K" *) logic [47:0] lbuf [2048];     // two lines, two pixels {RGB1, RGB0} per entry
    logic        lb_we;
    logic [10:0] lb_wa, lb_ra;
    logic [47:0] lb_wd, lb_q;
    always_ff @(posedge clk) if (lb_we) lbuf[lb_wa] <= lb_wd;
    always_ff @(posedge vclk) if (ce) lb_q <= lbuf[lb_ra];      // on pixel clocks: the address of the one before

    // ================================================================== pixels (vclk)
    // A: counters -> syncs and the buffer's address; A2: the buffer reads (on the next pixel clock); B: the outputs
    logic [10:0] sx;
    logic [9:0]  hacc, rh;
    logic [1:0]  qh;
    logic        a_de, a_hs, a_vs, a_f1, a_sel, a2_de, a2_hs, a2_vs, a2_f1, a2_sel;
    wire  [10:0] hsum = {1'b0, hacc} + {1'b0, rh};
    wire         hcarry = (hsum >= 11'(ACT_W));
    // the field's horizontal stepping from clk (rh, qh: worked out there once per field, standing still from the take
    // on until the field's first line; taken at its first pixel clock after the snapshot's toggle)
    logic [11:0] st_in;
    logic        st_tog;
    logic [2:0]  st_s;
    always_ff @(posedge vclk) begin
        st_s <= {st_s[1:0], st_tog};
        if (st_s[2] != st_s[1]) {qh, rh} <= st_in;
        if (vrst) begin st_s <= 3'd0; qh <= 2'd0; rh <= 10'd0; end
    end

    // interlaced: where in its lines the field sync begins and ends (the line sync's beginning, or half a line
    // before it)
    wire  [9:0]  vs_h = fld ? vs_h1 : hs_b;

    always_ff @(posedge vclk) begin
        if (ce) begin
            a_de  <= (h < ACT_W) && (v < v_act) && (h < hg_b) && (h >= hg_w) && (v < vg_b) && (v >= vg_t);
            a_hs  <= (h >= hs_b) && (h < hs_e);
            a_vs  <= mil ? ((v == vs_b && h >= vs_h) || (v > vs_b && v < vs_e) || (v == vs_e && h < vs_h))
                         : (v >= vs_b && v < vs_e);
            a_f1  <= fld;
            a_sel <= sx[0];
            lb_ra <= {v[0], sx[10:1]};
            if (eol) begin sx <= 11'd0; hacc <= 10'd0; end
            else if (h < ACT_W) begin
                sx   <= sx + 11'(qh) + 11'(hcarry);
                hacc <= hcarry ? 10'(hsum - 11'(ACT_W)) : hsum[9:0];
            end
            a2_de <= a_de; a2_hs <= a_hs; a2_vs <= a_vs; a2_f1 <= a_f1; a2_sel <= a_sel;
            vid_de <= a2_de; vid_hs <= a2_hs; vid_vs <= a2_vs; vid_f1 <= a2_f1;
            {vid_r, vid_g, vid_b} <= (a2_de && !blank) ? (a2_sel ? lb_q[47:24] : lb_q[23:0]) : 24'd0;
        end
        vid_15k <= !m31;
        vid_pe  <= ce;
    end

    // ================================================================== the field and the lines in clk
    logic [2:0] d_s, l_s;
    logic [DW-1:0] d_in;
    logic       fmil, fnfld, fblank;
    logic [1:0] fmbl;
    logic [9:0] fv_act, fv_out;
    logic [31:0] l_base;
    logic [11:0] l_w, l_h;
    logic [13:0] l_stride;
    logic       d_new, l_new;
    // d_out: {v_act 10, v_out 10, interlaced, the field of the lower lines next, mixing 2, blank, retimed, base 32, w 12,
    // h 12, stride 14}
    wire        d_rt = d_out[70];
    always_ff @(posedge clk) begin
        d_s <= {d_s[1:0], d_tog};
        l_s <= {l_s[1:0], l_tog};
        d_new <= d_s[2] != d_s[1];
        l_new <= l_s[2] != l_s[1];
        taken <= 1'b0; retimed <= 1'b0;
        if (d_s[2] != d_s[1]) begin
            {fv_act, fv_out, fmil, fnfld, fmbl, fblank} <= d_out[95:71];
            {l_base, l_w, l_h, l_stride} <= d_out[69:0];
            taken <= 1'b1; retimed <= d_rt;
        end
        if (rst) begin
            fv_act <= 10'd480; fv_out <= 10'd480; fmil <= 1'b0; fnfld <= 1'b0; fmbl <= 2'd0; fblank <= 1'b1;
            taken <= 1'b0; retimed <= 1'b0; d_new <= 1'b0; l_new <= 1'b0; d_s <= 3'd0; l_s <= 3'd0;
        end
    end
    assign shown_base = l_base;
    assign taken_il = fmil;
    assign taken_odd = fnfld;
    // the line event's number, standing still a whole line after its toggle
    wire [9:0] e_nv = l_nv;

    // ================================================================== fetch (clk): scanout.sv's
    typedef enum logic [2:0] { F_IDLE, F_DIV, F_STEP, F_MUL, F_ADDR, F_REQ, F_DATA, F_ROW } fs_t;
    fs_t         fs;
    logic [10:0] frow;                       // the framebuffer's line to read (bob_row of the stepped one)
    // A field shown on a progressive screen (doc/VR2_RTL.md section 7, "Progressive screens"): the framebuffer's
    // address carries two flags in its lowest bits, [0] bob, [1] the newest field is the one of the odd lines. With
    // bob a line is read from the nearest line of that field at or above it (the odd field's first line for line 0):
    // each of the field's lines twice, the odd field a line lower than the even one.
    function automatic logic [10:0] bob_row(input logic [10:0] r, input logic [1:0] f);
        if (!f[0])                    bob_row = r;
        else if (!f[1])               bob_row = {r[10:1], 1'b0};
        else if (r[0])                bob_row = r;
        else if (r[10:1] == 10'd0)    bob_row = 11'd1;
        else                          bob_row = {r[10:1] - 10'd1, 1'b1};
    endfunction

    logic        f_new;
    logic [9:0]  want, fl;
    logic [11:0] hx, vx;
    logic [3:0]  q1;
    logic [1:0]  fqh;
    logic [4:0]  qs;
    logic [9:0]  rs, vacc;
    logic [10:0] sy;
    logic [24:0] off;
    logic [28:0] addr;
    logic [10:0] wleft;
    logic [9:0]  wptr;
    logic [7:0]  bleft;
    wire  [10:0] vsum   = {1'b0, vacc} + {1'b0, rs};
    wire         vcarry = (vsum >= {1'b0, fv_out});
    wire  [10:0] vx2    = {vx[9:0], 1'b0};
    wire  [11:0] nwords = (l_w + 12'd1) >> 1;
    logic        ph;
    logic [10:0] syb;
    logic [11:0] sy1_r;                      // sy1, registered in F_ROW for F_MUL (its inputs stay: two shorter paths)
    wire  [10:0] v1sum   = {1'b0, vacc} + {1'b0, vx[9:0]};
    wire         v1carry = (v1sum >= {1'b0, fv_out});
    wire  [11:0] sy1     = {1'b0, sy} + 12'(q1) + 12'(v1carry);
    logic        b_v1, b_v2;
    logic [10:0] b_a1, b_a2;
    logic [47:0] b_d1, b_d2;

    // the line to be mixed with the one under it (clk only)
    (* ramstyle = "M10K" *) logic [47:0] tbuf [512];
    logic        tb_we;
    logic [8:0]  tb_wa, tb_ra;
    logic [47:0] tb_wd, tb_q1, tb_q;
    always_ff @(posedge clk) begin
        if (tb_we) tbuf[tb_wa] <= tb_wd;
        tb_q1 <= tbuf[tb_ra];
        tb_q  <= tb_q1;
    end
    assign tb_ra = wptr[8:0];
    function automatic logic [7:0] mix(input logic [7:0] a, input logic [7:0] b, input logic even);
        logic [9:0] sum;
        sum = (even ? {1'b0, a, 1'b0} + {1'b0, b, 1'b0} : {1'b0, a, 1'b0} + {2'b00, a} + {2'b00, b}) + 10'd2;
        return sum[9:2];
    endfunction

    always_ff @(posedge clk) begin
        lb_we <= 1'b0;
        tb_we <= 1'b0;
        b_v1  <= 1'b0;
        underrun <= 1'b0;
        case (fs)
            F_IDLE:
                if (f_new) begin
                    f_new <= 1'b0; fl <= 10'd0; ph <= 1'b0;
                    hx <= l_w; vx <= l_h; fqh <= 2'd0; q1 <= 4'd0;
                    fs <= F_DIV;
                end else if (!fblank && fl <= want && fl < fv_act)
                    fs <= F_ROW;
            F_DIV: begin
                if (hx >= 12'(ACT_W)) begin hx <= hx - 12'(ACT_W); fqh <= fqh + 2'd1; end
                if (vx >= 12'(fv_out)) begin vx <= vx - 12'(fv_out); q1 <= q1 + 4'd1; end
                if (hx < 12'(ACT_W) && vx < 12'(fv_out)) fs <= F_STEP;
            end
            F_STEP: begin
                st_in <= {fqh, hx[9:0]}; st_tog <= !st_tog;              // the horizontal stepping to vclk
                if (!fmil) begin qs <= {1'b0, q1}; rs <= vx[9:0]; end
                else if (vx2 >= {1'b0, fv_out}) begin qs <= {q1, 1'b1}; rs <= 10'(vx2 - {1'b0, fv_out}); end
                else begin qs <= {q1, 1'b0}; rs <= vx2[9:0]; end
                if (fmil && fnfld) begin sy <= {7'd0, q1}; vacc <= vx[9:0]; end
                else begin sy <= 11'd0; vacc <= 10'd0; end
                fs <= F_IDLE;
            end
            F_ROW: begin
                frow <= bob_row(ph ? syb : sy, l_base[1:0]);
                sy1_r <= sy1;
                fs <= F_MUL;
            end
            F_MUL: begin
                off <= frow * l_stride;
                if (!ph) syb <= (sy1_r >= l_h) ? sy : sy1_r[10:0];
                fs <= F_ADDR;
            end
            F_ADDR: begin
                addr  <= l_base[31:3] + 29'(off[24:3]);
                wleft <= (nwords > 12'd1024) ? 11'd1024 : nwords[10:0];
                wptr  <= 10'd0;
                fs <= F_REQ;
            end
            F_REQ:
                if (!m_rd) begin
                    m_rd <= 1'b1; m_addr <= addr;
                    m_bcnt <= (wleft > 11'(BURST)) ? BURST : wleft[7:0];
                    bleft  <= (wleft > 11'(BURST)) ? BURST : wleft[7:0];
                end else if (!m_busy) begin
                    m_rd <= 1'b0;
                    fs <= F_DATA;
                end
            F_DATA:
                if (m_dout_ready) begin
                    if (fmbl == 2'd0) begin
                        lb_we <= 1'b1; lb_wa <= {fl[0], wptr}; lb_wd <= {m_dout[55:32], m_dout[23:0]};
                    end else if (!ph) begin
                        tb_we <= 1'b1; tb_wa <= wptr[8:0]; tb_wd <= {m_dout[55:32], m_dout[23:0]};
                    end else begin
                        b_v1 <= 1'b1; b_a1 <= {fl[0], wptr}; b_d1 <= {m_dout[55:32], m_dout[23:0]};
                    end
                    wptr  <= wptr + 10'd1;
                    bleft <= bleft - 8'd1;
                    if (bleft == 8'd1) begin
                        addr  <= addr + 29'(m_bcnt);
                        wleft <= wleft - 11'(m_bcnt);
                        if (f_new) fs <= F_IDLE;
                        else if (wleft == 11'(m_bcnt)) begin
                            if (fmbl != 2'd0 && !ph) begin
                                ph <= 1'b1;
                                fs <= F_ROW;
                            end else begin
                                ph   <= 1'b0;
                                fl   <= fl + 10'd1;
                                sy   <= sy + 11'(qs) + 11'(vcarry);
                                vacc <= vcarry ? 10'(vsum - {1'b0, fv_out}) : vsum[9:0];
                                fs <= F_IDLE;
                            end
                        end else fs <= F_REQ;
                    end
                end
            default: fs <= F_IDLE;
        endcase
        b_v2 <= b_v1; b_a2 <= b_a1; b_d2 <= b_d1;
        if (b_v2) begin
            lb_we <= 1'b1; lb_wa <= b_a2;
            for (int i = 0; i < 6; i++)
                lb_wd[8 * i +: 8] <= mix(tb_q[8 * i +: 8], b_d2[8 * i +: 8], fmbl[1]);
        end
        // the field's and the lines' events from vclk
        if (d_new) begin f_new <= 1'b1; want <= 10'd0; end
        else if (l_new && e_nv < fv_act) begin
            want <= e_nv + 10'd1;
            if (fl <= e_nv && !fblank) underrun <= 1'b1;
        end
        if (rst) begin
            fs <= F_IDLE; f_new <= 1'b0; want <= 10'd0; fl <= 10'd0; m_rd <= 1'b0; ph <= 1'b0;
            b_v1 <= 1'b0; b_v2 <= 1'b0;
            fqh <= 2'd0; sy <= 11'd0; vacc <= 10'd0; qs <= 5'd0; rs <= 10'd0; st_tog <= 1'b0;
        end
    end
endmodule
