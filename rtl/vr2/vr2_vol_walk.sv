// vr2_vol_walk.sv - Pinedra GPU SPEC VR2: the opaque modifier volumes' depth-only walk (doc/SPEC_VR2.md §6.11;
// doc/VR2_RTL.md step 4, R6), two quads (4 x 2 pixels) a clock. The model: model/pinedra/vr2/render.py
// (_modifier_volumes, _parity).
//
// A volume triangle's record for a tile, as the renderer's record_prep gives it with the tile's first column as the
// first quad's (its edges at the top-left corner of the tile's pixel (0, qy0), its W plane at that pixel's center), and
// its box clipped to the tile: for each pixel the triangle covers (Pinedra's edges and top-left rule) whose 1/w (the W
// plane's wm x 2^(ew - 26)) is greater than the depth stored there (R5's 24-bit code: binary32 bits 30-7), the pixel's
// parity flips, or is set for an open volume's triangle (`set`). A volume acts at its end: "inside" (mode 1) sets the
// pixel's in-volume bit where the parity is set, "outside" (mode 2) clears it there; a volume no header closed (mode 0)
// does nothing.
//
// The ends are applied lazily: each pixel keeps {in, parity, tag}, the tag one of the tile's last eight volumes; a pixel
// still holding another volume's parity is resolved the next time a triangle hits it, and when it is read (`rd_*`). A
// tile's ninth volume reuses a tag: before its first block one sweep over the buffer resolves every pixel. The frame's
// volumes' modes are a table (`mt_*`, by the volume's number in the frame), written before the tiles' walks.
//
// The walk, one record at a time through the row stage and the issue (its constants in one set). Prep: the record's
// constants and its edges at the center of the tile's pixel (0, qy0), one edge a clock from the held load (ld_ready
// with the last), five clocks, once the issue has the record before it done. Row stage: four block rows tested a clock
// (each edge at the tile row's most inside pixel), empty ones skipped, and the row's eight block columns tested (each edge
// at the block's most inside pixel): the candidates, which are contiguous, to C. Issue: C's candidate blocks one a clock
// (the first from C's values, the next one block on). X: the block's pixels' edges and W, and their stored depths
// (the depth copy's RAM output) registered. Y: the depths as thresholds in the record's frame, the pixels' 1/w. Z: the
// block's word read (Z1, the RAM's output registered, and the pixels' 1/w against the thresholds), resolved, hit and
// written (Z2). A threshold's shift is a DSP block's product: Y makes the code's mantissa and the shift as a power of
// two (one bit set, or none), Z multiplies them (bits 42 to 16 of the product). No two blocks within two clocks share a word
// (a record's blocks are different words, and the next record's prep starts when the issue is done), so Z2's write lands
// before any later read of its word.
//
// The row and column tests only have to be conservative (a block with a covered pixel always passes): they take the
// values without their low TL bits (rounded down, each term) and pass a sum of -2 or more (the 2 is in the offsets).
//
// X and Y read the record's constants as they are: the next record's prep starts once the issue is done (the last block
// in X then), and writes the constants X and Y read (W's steps, ew) at the end of its second clock, the last block's
// clock in Y.
//
// Two tile buffers, a RAM each (128 words: a generation, then {in, parity, tag[2:0]} for each of a block's 8 pixels); a
// word whose generation is not its buffer's reads as no volume. `t_start` gives a buffer a new tile; `f_start` (a
// frame's start) clears both buffers' words (128 clocks).

module vr2_vol_walk #(
    parameter int NQ = 2                     // two quads a block (the only width built)
) (
    input  logic          clk,
    input  logic          rst,
    // the frame's volumes' modes (1 inside, 2 outside, 0 none), by {bank, number}: a bank a frame (the bin heap's half),
    // so the front end writes the next frame's while a frame is drawn with the other's (PV18)
    input  logic          mt_we,
    input  logic [10:0]   mt_addr,
    input  logic [1:0]    mt_mode,
    input  logic          mt_rbank,          // the bank of the frame being drawn
    input  logic          f_start,           // both buffers emptied (taken while idle)
    input  logic          t_start,           // a new tile in buffer t_buf (no record of that buffer in flight)
    input  logic          t_buf,
    // a volume triangle's record for a tile, held until ld_ready
    input  logic          ld_valid,
    output logic          ld_ready,
    input  logic          ld_buf,
    input  logic [4:0]    ld_qy0,            // the first quad row's pixel row, tile-relative (even)
    input  logic [5:0]    ld_x0, ld_y0, ld_x1, ld_y1,   // the box in the tile, [x0, x1) x [y0, y1)
    input  logic signed [47:0] ld_e [3],     // the edges at the top-left corner of the tile's pixel (0, qy0)
    input  logic signed [23:0] ld_dx [3],    // dEdx, dEdy per 1/256 px
    input  logic signed [23:0] ld_dy [3],
    input  logic [2:0]    ld_tl,
    input  logic [35:0]   ld_pw,             // the W plane at the center of the tile's pixel (0, qy0), mod 2^36: read two
                                             // clocks after ld_ready's (held that long; the edges as said above)
    input  logic signed [47:0] ld_c1, ld_c2, // its slopes per 1/16 px
    input  logic signed [7:0]  ld_ew,
    input  logic [9:0]    ld_vol,            // the volume's number in the frame
    input  logic          ld_set,            // an open volume's triangle: sets the parity
    // the stored depths of a block's pixels: the address taken at the clock edge, the codes in the next clock
    output logic          dz_rd,
    output logic          dz_buf,
    output logic [3:0]    dz_row,
    output logic [2:0]    dz_col,
    input  logic [23:0]   dz_q [8],          // pixel (i, j) of the block at 4 j + i
    // the in-volume bits of a block of a finished tile: the address taken at the edge, the bits three clocks later
    input  logic          rd_en,
    input  logic          rd_buf,
    input  logic [3:0]    rd_row,
    input  logic [2:0]    rd_col,
    output logic [7:0]    rd_in,
    output logic          busy_buf [2],      // the buffer's walk is not done (records, blocks, a sweep)
    output logic          idle
);
    localparam int NW = 128;                 // words a buffer
    localparam int PB = 5;                   // bits a pixel: {in, p, tag[2:0]}
    localparam int WW = 10 + PB * 8;         // a word: {gen, pixels}
    localparam int EB = 41;                  // edge values, signed: clamped to +-2^38 at the tile's corner
    localparam logic signed [47:0] LIM  = 48'sh0040_0000_0000;      // 2^38
    localparam logic signed [47:0] NLIM = 48'shFFC0_0000_0000;      // -2^38
    localparam int TL = 14;                  // low bits the conservative tests drop
    localparam int TB = EB - TL;             // their width

    // ================================================================== the record's constants
    logic signed [31:0] k_sx [3], k_sy [3];              // a pixel's step in x, in y (256 dEdx, 256 dEdy)
    logic signed [33:0] k_sx3 [3];                       // three steps in x
    logic signed [34:0] k_sy5 [3];                       // five in y
    logic signed [TB-1:0] k_gc [3], k_gc16 [3], k_fc [3]; // to a block's most inside pixel (column 0, column 4); to
                                                         // the tile row's (without the low TL bits)
    logic [35:0]   k_p1, k_p13, k_p2;                    // W: 16 C1, 48 C1, 16 C2 (mod 2^36)
    logic signed [9:0] k_k;                              // ew + 117
    logic [5:0]    k_x0, k_x1, k_y0, k_y1;
    logic [3:0]    k_r1;
    logic [2:0]    k_c0, k_c1;
    logic          k_buf, k_set;
    logic [2:0]    k_tag;

    // the tile's volumes per buffer: the current one, its tag, how many tags used; each tag's mode
    logic [9:0]    tv_vol [2];
    logic          tv_any [2];
    logic [2:0]    tv_tag [2];
    logic [3:0]    tv_used [2];
    logic [1:0]    tv_mode [2][8];
    logic [9:0]    gen [2];

    // the mode table, read with the prep's first clock; its writes come from the front end, a register on the way
    // (timing: from across the chip), long before a tile reads them
    (* ramstyle = "M10K" *) logic [1:0] mt [2048];
    logic [1:0]    mt_q, mt_mode_r;
    logic          mt_we_r;
    logic [10:0]   mt_addr_r;
    always_ff @(posedge clk) begin
        mt_we_r <= mt_we; mt_addr_r <= mt_addr; mt_mode_r <= mt_mode;
        if (mt_we_r) mt[mt_addr_r] <= mt_mode_r;
        mt_q <= mt[{mt_rbank, ld_vol}];
        if (rst) mt_we_r <= 1'b0;
    end

    logic          rs_v, c_v, x_v, y_v, z_v, z2_v, is_sw, pr_v;
    logic [6:0]    sw_a;                     // the sweep's word
    logic          sw_buf;

    // ================================================================== prep
    // clock 0: the tag and the record's constants, edge 0's A; clocks 1, 2: edges 1, 2's A (ld_ready in clock 2); B, C one
    // clock behind each other; the row stage starts after edge 2's C (clock 4)
    logic [2:0]    pr_n;
    logic          pr_sweep, pr_new;
    logic [1:0]    pr_mode;
    logic          pa_v, pb_v;
    logic [1:0]    pa_i, pb_i;
    logic signed [47:0] pa_e1;               // e - (not top-left)
    logic signed [32:0] pa_h;                // (sx + sy) / 2: from the corner to the center
    logic signed [36:0] pa_g3, pa_f31;       // 3 sx, 31 sx where x raises the edge, else 0
    logic signed [31:0] pa_syp;              // sy where y raises it, else 0
    logic signed [EB-1:0] pb_e0;
    logic signed [37:0] pb_gc, pb_fc;
    // the running values of the row stage
    logic signed [EB-1:0] r_e [3];           // the edges at the center of the tile's pixel (0, 2 r_r)
    logic [35:0]   r_p;                      // W there
    logic [4:0]    r_r;                      // (a four-row step may go past row 15)

    // the prep starts with a record once the row stage and the issue are done with the one before (C empty)
    wire  pr_go = !pr_v && ld_valid && !rs_v && !c_v && !is_sw;
    assign ld_ready = pr_v && pr_n == 3'd2;

    function automatic logic signed [EB-1:0] clamp(input logic signed [47:0] v);
        if (v > LIM) return EB'(LIM);
        if (v < NLIM) return EB'(NLIM);
        return EB'(v);
    endfunction

    always_ff @(posedge clk) begin
        // A: edges 0, 1, 2 from the load
        pa_v <= 1'b0;
        if (pr_go || (pr_v && pr_n <= 3'd2)) begin
            logic [1:0] i;
            logic signed [31:0] sx, sy;
            i = pr_go ? 2'd0 : pr_n[1:0];
            sx = 32'(ld_dx[i]) <<< 8;
            sy = 32'(ld_dy[i]) <<< 8;
            pa_v <= 1'b1; pa_i <= i;
            pa_e1 <= ld_e[i] - (ld_tl[i] ? 48'sd0 : 48'sd1);
            pa_h <= (33'(sx) + 33'(sy)) >>> 1;
            pa_g3 <= (sx > 32'sd0) ? 37'(sx) + (37'(sx) <<< 1) : 37'sd0;
            pa_f31 <= (sx > 32'sd0) ? (37'(sx) <<< 5) - 37'(sx) : 37'sd0;
            pa_syp <= (sy > 32'sd0) ? sy : 32'sd0;
            k_sx[i] <= sx;
            k_sy[i] <= sy;
            k_sx3[i] <= 34'(sx) + (34'(sx) <<< 1);
            k_sy5[i] <= 35'(sy) + (35'(sy) <<< 2);
        end
        // B
        pb_v <= pa_v; pb_i <= pa_i;
        pb_e0 <= clamp(pa_e1 + 48'(pa_h));
        pb_gc <= 38'(pa_g3) + 38'(pa_syp);
        pb_fc <= 38'(pa_f31) + 38'(pa_syp);
        // C: the edge's offsets
        if (pb_v) begin
            logic signed [37:0] g16;
            g16 = pb_gc + (38'(k_sx[pb_i]) <<< 4);
            // with 2, what three rounded-down terms lose at most (less than 3)
            k_gc[pb_i] <= TB'(pb_gc >>> TL) + TB'(2);
            k_gc16[pb_i] <= TB'(g16 >>> TL) + TB'(2);
            k_fc[pb_i] <= TB'(pb_fc >>> TL) + TB'(2);
        end

        // the prep's clocks; the record's constants with its first
        if (pr_go) begin
            logic newv;
            logic [2:0] t;
            pr_v <= 1'b1; pr_n <= 3'd1;
            k_buf <= ld_buf; k_set <= ld_set;
            k_x0 <= ld_x0; k_x1 <= ld_x1; k_y0 <= ld_y0; k_y1 <= ld_y1;
            k_r1 <= 4'((ld_y1 - 6'd1) >> 1);
            k_c0 <= ld_x0[4:2];
            k_c1 <= 3'((ld_x1 - 6'd1) >> 2);
            // the tile's volumes: a new number takes the next tag; the ninth reuses one after a sweep
            newv = !tv_any[ld_buf] || tv_vol[ld_buf] != ld_vol;
            t = newv ? (tv_any[ld_buf] ? tv_tag[ld_buf] + 3'd1 : 3'd0) : tv_tag[ld_buf];
            k_tag <= t;
            pr_new <= newv;
            pr_sweep <= newv && tv_used[ld_buf] == 4'd8;
            if (newv) begin
                tv_any[ld_buf] <= 1'b1; tv_vol[ld_buf] <= ld_vol; tv_tag[ld_buf] <= t;
                tv_used[ld_buf] <= (tv_used[ld_buf] == 4'd8) ? 4'd1 : tv_used[ld_buf] + 4'd1;
            end
        end else if (pr_v) begin
            pr_n <= pr_n + 3'd1;
            if (pr_n == 3'd1) begin
                pr_mode <= mt_q;                 // the table read with clock 0's ld_vol
                // what Y reads, once the record before's last block has left it
                k_p1  <= 36'(ld_c1 <<< 4);
                k_p13 <= 36'(ld_c1 <<< 5) + 36'(ld_c1 <<< 4);
                k_p2  <= 36'(ld_c2 <<< 4);
                k_k <= 10'(ld_ew) + 10'sd117;
            end
            if (pr_n == 3'd4) pr_v <= 1'b0;
        end
        // a buffer's new tile (no record of it in flight), a frame's start
        if (t_start) begin
            tv_any[t_buf] <= 1'b0; tv_used[t_buf] <= 4'd0; gen[t_buf] <= gen[t_buf] + 10'd1;
        end
        if (f_start) begin gen[0] <= 10'd0; gen[1] <= 10'd0; end
        if (rst) begin
            pr_v <= 1'b0; pa_v <= 1'b0; pb_v <= 1'b0; gen[0] <= 10'd0; gen[1] <= 10'd0;
            tv_any[0] <= 1'b0; tv_any[1] <= 1'b0; tv_used[0] <= 4'd0; tv_used[1] <= 4'd0;
        end
    end

    // ================================================================== row stage
    // f0, f4: each edge's row test for rows r and r + 4, registered; the tests of rows r + 1, r + 5 and r + 8, summed
    // from the row's values for the next clock, which keeps one pair or takes another
    logic          rs_sw, sw_wait;           // the record's sweep first; its words in flight
    logic          c_take;                   // C takes a row
    logic [2:0]    f0, f4;
    logic [2:0]    t1, t5, t8;
    logic [7:0]    cmask;
    function automatic logic rtest(input logic signed [EB-1:0] e, input logic signed [TB-1:0] fc,
                                   input logic signed [EB-1:0] off);
        return TB'(e >>> TL) + fc + TB'(off >>> TL) >= 0;
    endfunction
    always_comb begin
        for (int e = 0; e < 3; e++) begin
            t1[e] = rtest(r_e[e], k_fc[e], EB'(k_sy[e]) <<< 1);
            t5[e] = rtest(r_e[e], k_fc[e], EB'(k_sy5[e]) <<< 1);
            t8[e] = rtest(r_e[e], k_fc[e], EB'(k_sy[e]) <<< 4);
        end
        // the row's block columns: a block's most inside pixel
        for (int c = 0; c < 8; c++) begin
            cmask[c] = (3'(c) >= k_c0) && (3'(c) <= k_c1);
            for (int e = 0; e < 3; e++) begin
                logic signed [EB-1:0] off;
                case (c % 4)
                    0: off = '0;
                    1: off = EB'(k_sx[e]) <<< 2;
                    2: off = EB'(k_sx[e]) <<< 3;
                    default: off = EB'(k_sx3[e]) <<< 2;
                endcase
                if (TB'(r_e[e] >>> TL) + ((c < 4) ? k_gc[e] : k_gc16[e]) + TB'(off >>> TL) < 0) cmask[c] = 1'b0;
            end
        end
    end
    // row r passes: to C (or wait); it fails: done when a failing edge cannot rise further down (its rows that pass
    // are above) or r is past the box, four rows on when a failing edge fails at r + 4 too (each edge's test is
    // monotone in r), else one
    wire in_r  = r_r <= {1'b0, k_r1};
    wire p0    = in_r && (&f0);
    logic [2:0] cant, still4;
    always_comb
        for (int e = 0; e < 3; e++) begin
            cant[e]   = !f0[e] && k_sy[e] <= 32'sd0;
            still4[e] = !f0[e] && !f4[e];
        end
    wire fail_done = !in_r || (|cant);
    logic signed [EB-1:0] r_e1 [3], r_e4 [3];
    logic [35:0]   r_p1, r_p4;
    always_comb begin
        for (int e = 0; e < 3; e++) begin
            r_e1[e] = r_e[e] + (EB'(k_sy[e]) <<< 1);
            r_e4[e] = r_e[e] + (EB'(k_sy[e]) <<< 3);
        end
        r_p1 = r_p + (k_p2 << 1);
        r_p4 = r_p + (k_p2 << 3);
    end
    wire rs_walk = rs_v && !rs_sw;
    wire rs_out  = rs_walk && p0 && c_take;                  // row r_r to C
    wire rs_done = rs_walk && ((rs_out && r_r == {1'b0, k_r1}) || (!p0 && fail_done));

    // C: the row for the issue; whether it has one candidate block at most (the issue's row end from registers)
    logic [7:0]    c_m;
    logic [3:0]    c_n;                      // its candidates
    logic          c_le1;
    logic [3:0]    cm_n;
    always_comb begin
        cm_n = 4'd0;
        for (int c = 0; c < 8; c++) cm_n = cm_n + 4'(cmask[c]);
    end
    logic [3:0]    c_r;
    logic signed [EB-1:0] c_e [3];
    logic [35:0]   c_p;

    always_ff @(posedge clk) begin
        // the prep's start values
        // (W's with the prep's last clock, two after ld_ready: the renderer hands a record over while record_prep
        // still has its W plane, which it stores three clocks after the first edge; the row stage starts with the
        // next clock)
        if (pr_go) r_r <= {1'b0, ld_qy0[4:1]};
        if (pr_v && pr_n == 3'd4) r_p <= ld_pw;
        if (pb_v) begin
            r_e[pb_i] <= pb_e0;
            f0[pb_i] <= TB'(pb_e0 >>> TL) + TB'(pb_fc >>> TL) + TB'(2) >= 0;
            f4[pb_i] <= TB'(pb_e0 >>> TL) + TB'(pb_fc >>> TL) + TB'(2) + TB'((EB'(k_sy[pb_i]) <<< 3) >>> TL) >= 0;
        end
        // the record's start, after its prep
        if (pr_v && pr_n == 3'd4) begin
            rs_v <= 1'b1; rs_sw <= pr_sweep; sw_wait <= 1'b0;
            if (pr_new && !pr_sweep) tv_mode[k_buf][k_tag] <= pr_mode;
        end else if (rs_v && rs_sw) begin
            // the sweep: issued when the blocks before it are through; done when its words are
            if (is_sw && sw_a == 7'd127) sw_wait <= 1'b1;
            if (sw_wait && !is_sw && !x_v && !y_v && !z_v && !z2_v) begin
                rs_sw <= 1'b0;
                tv_mode[k_buf][k_tag] <= pr_mode;
            end
        end else if (rs_walk) begin
            if (rs_done) rs_v <= 1'b0;
            else if (p0 ? c_take : !(|still4)) begin             // one row on
                r_r <= r_r + 5'd1; r_e <= r_e1; r_p <= r_p1; f0 <= t1; f4 <= t5;
            end else if (!p0) begin                              // four on
                r_r <= r_r + 5'd4; r_e <= r_e4; r_p <= r_p4; f0 <= f4; f4 <= t8;
            end
        end
        // C
        if (c_take) begin
            c_v <= rs_out; c_m <= cmask; c_r <= r_r[3:0]; c_e <= r_e; c_p <= r_p;
            c_n <= cm_n; c_le1 <= cm_n <= 4'd1;
        end
        if (rst) begin rs_v <= 1'b0; c_v <= 1'b0; rs_sw <= 1'b0; end
    end

    // ================================================================== issue
    // C's candidate blocks one a clock (contiguous: the first from C's values, the next one block on); a row without one
    // takes a clock; a sweep's words one a clock
    logic [7:0]    is_m;                     // what is left of the row's candidates
    logic [3:0]    is_n;                     // how many
    logic          is_le1;                   // one at most
    logic          is_first;                 // the row in C is new
    wire  [7:0]    cur_m = is_first ? c_m : is_m;
    logic [2:0]    col;
    always_comb begin
        col = 3'd0;
        for (int c = 7; c >= 0; c--) if (cur_m[c]) col = 3'(c);
    end
    wire  blk_go  = !is_sw && c_v && cur_m != 8'd0;
    wire  row_end = !is_sw && c_v && (is_first ? c_le1 : is_le1);
    assign c_take = !c_v || row_end;
    wire  sw_go   = !is_sw && rs_v && rs_sw && !sw_wait && !c_v && !x_v && !y_v && !z_v && !z2_v;

    // X stage registers: the issued block
    logic          x_sw, x_buf, x_set;
    logic [2:0]    x_tag;
    logic [6:0]    x_a;
    logic signed [EB-1:0] x_e [3];           // the block's first pixel's edges
    logic [35:0]   x_p;                      // its W
    logic [3:0]    x_mx;                     // the box's columns and rows in the block
    logic [1:0]    x_my;

    always_ff @(posedge clk) begin
        x_v <= 1'b0; x_sw <= 1'b0;
        if (is_sw) begin
            x_v <= 1'b1; x_sw <= 1'b1; x_buf <= sw_buf; x_a <= sw_a;
            sw_a <= sw_a + 7'd1;
            if (sw_a == 7'd127) is_sw <= 1'b0;
        end else if (sw_go) begin
            is_sw <= 1'b1; sw_a <= 7'd0; sw_buf <= k_buf;
        end else if (c_v) begin
            if (blk_go) begin
                x_v <= 1'b1; x_buf <= k_buf; x_set <= k_set; x_tag <= k_tag;
                x_a <= {c_r, col};
                for (int e = 0; e < 3; e++) begin
                    if (is_first) begin
                        logic signed [EB-1:0] off;
                        case (col[1:0])
                            2'd0: off = '0;
                            2'd1: off = EB'(k_sx[e]) <<< 2;
                            2'd2: off = EB'(k_sx[e]) <<< 3;
                            default: off = EB'(k_sx3[e]) <<< 2;
                        endcase
                        x_e[e] <= c_e[e] + (col[2] ? EB'(k_sx[e]) <<< 4 : EB'(0)) + off;
                    end else
                        x_e[e] <= x_e[e] + (EB'(k_sx[e]) <<< 2);
                end
                if (is_first) begin
                    logic [35:0] poff;
                    case (col[1:0])
                        2'd0: poff = '0;
                        2'd1: poff = k_p1 << 2;
                        2'd2: poff = k_p1 << 3;
                        default: poff = k_p13 << 2;
                    endcase
                    x_p <= c_p + (col[2] ? k_p1 << 4 : 36'd0) + poff;
                end else
                    x_p <= x_p + (k_p1 << 2);
                for (int i = 0; i < 4; i++)
                    x_mx[i] <= ({1'b0, col, 2'(i)} >= k_x0) && ({1'b0, col, 2'(i)} < k_x1);
                for (int j = 0; j < 2; j++)
                    x_my[j] <= ({1'b0, c_r, 1'(j)} >= k_y0) && ({1'b0, c_r, 1'(j)} < k_y1);
            end
            is_first <= row_end;
            is_m <= cur_m & ~(8'd1 << col);
            is_n <= (is_first ? c_n : is_n) - 4'd1;
            is_le1 <= (is_first ? c_n : is_n) <= 4'd2;
        end
        if (rst) begin x_v <= 1'b0; is_sw <= 1'b0; is_first <= 1'b1; end
    end
    // the stored depths: the issued block's address, the codes during X
    assign dz_rd  = blk_go;
    assign dz_buf = k_buf;
    assign dz_row = c_r;
    assign dz_col = col;

    // ================================================================== X: the pixels' edges, the depths registered
    // a stored code as a threshold on the record's wm: wm > t <=> wm x 2^(ew - 26) > the code's value (z 0: t 0; a value
    // of 2^27 x 2^(ew - 26) or more: all ones, which no wm passes)

    logic          y_sw, y_buf, y_set;
    logic [2:0]    y_tag;
    logic [6:0]    y_a;
    logic [7:0]    y_cov;
    logic [23:0]   y_z [8];                  // the pixels' stored depth codes
    logic [35:0]   y_p [8];                  // the pixels' W, mod 2^36
    always_ff @(posedge clk) begin
        y_v <= x_v; y_sw <= x_sw; y_buf <= x_buf; y_set <= x_set; y_tag <= x_tag; y_a <= x_a;
        for (int j = 0; j < 2; j++)
            for (int i = 0; i < 4; i++) begin
                logic cov;
                cov = x_mx[i] && x_my[j] && !x_sw;
                for (int e = 0; e < 3; e++) begin
                    logic signed [EB-1:0] o;
                    case (i)
                        0: o = '0;
                        1: o = EB'(k_sx[e]);
                        2: o = EB'(k_sx[e]) <<< 1;
                        default: o = EB'(k_sx3[e]);
                    endcase
                    if (x_e[e] + o + (j ? EB'(k_sy[e]) : EB'(0)) < 0) cov = 1'b0;
                end
                y_cov[4 * j + i] <= cov;
                y_z[4 * j + i] <= dz_q[4 * j + i];
                begin
                    logic [35:0] po;
                    case (i)
                        0: po = '0;
                        1: po = k_p1;
                        2: po = k_p1 << 1;
                        default: po = k_p13;
                    endcase
                    y_p[4 * j + i] <= x_p + po + (j ? k_p2 : 36'd0);
                end
            end
        if (rst) y_v <= 1'b0;
    end

    // ================================================================== Y: the thresholds, the pixels' 1/w (wm = SATU_27(P >> 5))
    logic          z_sw, z_buf, z_set;
    logic [2:0]    z_tag;
    logic [6:0]    z_a;
    logic [7:0]    z_cov, z_ones;
    logic [16:0]   z_m [8];                  // the stored code's mantissa {1, [15:0]}
    logic [26:0]   z_oh [8];                 // 2^p, the threshold M x 2^(p - 16); 0: the threshold 0
    logic [26:0]   z_wm [8];
    always_ff @(posedge clk) begin
        z_v <= y_v; z_sw <= y_sw; z_buf <= y_buf; z_set <= y_set; z_tag <= y_tag; z_a <= y_a;
        for (int k = 0; k < 8; k++) begin
            logic [35:0] p;
            p = y_p[k];
            z_wm[k] <= p[35] ? 27'd0 : (p[34:32] != 3'd0) ? 27'h7FF_FFFF : p[31:5];
            // the threshold: 0 for a code of exponent 0; all ones when sh > 10; else {1, m, 10'd0} >> (10 - sh), which is
            // {1, m} x 2^(16 + sh) >> 16, 0 for sh < -16
            begin
                logic signed [10:0] sh;
                sh = $signed({3'b000, y_z[k][23:16]}) - 11'(k_k);
                z_m[k]    <= {1'b1, y_z[k][15:0]};
                z_ones[k] <= y_z[k][23:16] != 8'd0 && sh > 11'sd10;
                z_oh[k]   <= (y_z[k][23:16] == 8'd0 || sh > 11'sd10 || sh < -11'sd16) ? 27'd0
                                                                                      : 27'd1 << 5'(sh + 11'sd16);
            end
        end
        z_cov <= y_cov;
        if (rst) z_v <= 1'b0;
    end

    // ================================================================== the words: read in Y, written in Z
    (* ramstyle = "no_rw_check, M10K" *) logic [WW-1:0] mem0 [NW];
    (* ramstyle = "no_rw_check, M10K" *) logic [WW-1:0] mem1 [NW];
    logic [6:0]    ra [2], wa;
    logic [WW-1:0] q [2], wd, zd;
    logic          we [2];
    logic          fc;                       // the frame's clear
    logic [6:0]    fc_a;
    // read: the walk's buffer (Y's word) or the reader's; the reader never reads a buffer being walked
    always_comb begin
        for (int b = 0; b < 2; b++) begin
            ra[b] = (rd_en && rd_buf == 1'(b)) ? {rd_row, rd_col} : y_a;
            we[b] = fc || (z2_v && z2_buf == 1'(b));
        end
        wa = fc ? fc_a : z2_a;
        wd = fc ? {10'h3FF, (WW - 10)'(0)} : zd;
    end
    always_ff @(posedge clk) begin
        q[0] <= mem0[ra[0]];
        q[1] <= mem1[ra[1]];
        if (we[0]) mem0[wa] <= wd;
        if (we[1]) mem1[wa] <= wd;
    end

    // a pixel's in-volume bit after its pending parity's volume ends: inside sets it, outside clears it
    function automatic logic resolve(input logic in_, input logic [1:0] mode);
        return (mode == 2'd1) ? 1'b1 : (mode == 2'd2) ? 1'b0 : in_;
    endfunction

    // Z1: the word as stored, registered, and the thresholds' products (the DSP blocks' output registers); Z2: the
    // pixels' 1/w against them, the word resolved, hit and written
    logic          z2_sw, z2_buf, z2_set;
    logic [2:0]    z2_tag;
    logic [6:0]    z2_a;
    logic [7:0]    z2_hit, z2_cov, z2_ones;
    (* multstyle = "dsp" *) logic [43:0] z2_pr [8];
    logic [26:0]   z2_wm [8];
    logic [WW-1:0] z2_q;
    always_ff @(posedge clk) begin
        z2_v <= z_v && !fc; z2_sw <= z_sw; z2_buf <= z_buf; z2_set <= z_set; z2_tag <= z_tag; z2_a <= z_a;
        for (int k = 0; k < 8; k++) begin
            z2_pr[k] <= 44'(z_m[k]) * 44'(z_oh[k]);
            z2_wm[k] <= z_wm[k];
        end
        z2_cov <= z_cov; z2_ones <= z_ones;
        z2_q <= q[z_buf];
        if (rst) z2_v <= 1'b0;
    end
    always_comb
        for (int k = 0; k < 8; k++)
            z2_hit[k] = z2_cov[k] && z2_wm[k] > (z2_ones[k] ? 27'h7FF_FFFF : z2_pr[k][42:16]);
    always_comb begin
        logic [WW-1:0] w;
        w = z2_q;
        if (w[WW-1 -: 10] != gen[z2_buf]) w = '0;              // another tile's word: no volume
        zd = w;
        zd[WW-1 -: 10] = gen[z2_buf];
        for (int k = 0; k < 8; k++) begin
            logic in_, p_;
            logic [2:0] tg;
            {in_, p_, tg} = w[PB*k +: PB];
            // another volume's parity: its end, now (in a sweep: every pixel's)
            if (p_ && (z2_sw || (z2_hit[k] && tg != z2_tag))) begin
                in_ = resolve(in_, tv_mode[z2_buf][tg]); p_ = 1'b0;
            end
            if (z2_hit[k]) begin
                p_ = z2_set ? 1'b1 : !p_; tg = z2_tag;
            end
            zd[PB*k +: PB] = {in_, p_, tg};
        end
    end

    // ================================================================== frame start: both buffers' words cleared
    // (an all-ones generation is never a buffer's in a frame of fewer than 1,023 tiles a buffer)
    always_ff @(posedge clk) begin
        if (f_start && !fc) begin fc <= 1'b1; fc_a <= 7'd0; end
        else if (fc) begin
            fc_a <= fc_a + 7'd1;
            if (fc_a == 7'd127) fc <= 1'b0;
        end
        if (rst) begin fc <= 1'b1; fc_a <= 7'd0; end
    end

    // ================================================================== the reader
    logic rd_buf1, rd_buf2;
    logic [WW-1:0] rd_q;
    always_ff @(posedge clk) begin
        rd_buf1 <= rd_buf; rd_buf2 <= rd_buf1;
        rd_q <= q[rd_buf1];
        for (int k = 0; k < 8; k++) begin
            logic in_, p_;
            logic [2:0] tg;
            {in_, p_, tg} = rd_q[PB*k +: PB];
            if (rd_q[WW-1 -: 10] != gen[rd_buf2]) rd_in[k] <= 1'b0;
            else rd_in[k] <= p_ ? resolve(in_, tv_mode[rd_buf2][tg]) : in_;
        end
    end

    // ================================================================== state
    always_comb
        for (int b = 0; b < 2; b++)
            busy_buf[b] = ((pr_v || rs_v || c_v) && k_buf == 1'(b)) || (is_sw && sw_buf == 1'(b)) ||
                          (x_v && x_buf == 1'(b)) || (y_v && y_buf == 1'(b)) || (z_v && z_buf == 1'(b)) ||
                          (z2_v && z2_buf == 1'(b)) || fc;
    assign idle = !pr_v && !rs_v && !c_v && !is_sw && !x_v && !y_v && !z_v && !z2_v && !fc;
endmodule
