// vr2_sort_buf.sv - Pinedra GPU SPEC VR2: one pixel lane's sort buffer for the translucent list (doc/SPEC_VR2.md §6.12,
// §A.7; doc/VR2_RTL.md step 3). The model: model/pinedra/vr2/render.py (the fragments' bisect.insort and the pop beyond
// four, the flush at the tile's end).
//
// Per pixel up to four fragments, {1/w (24 bits, R5), colour ARGB, blend factors (BLEND's src [3:0], dst [7:4])}, in order
// of (1/w, order sent): the smallest 1/w, the farthest, first; a fragment goes behind those of its own depth. A fifth one
// is inserted and the farthest of the five leaves at once as a blend job (it is blended under whatever comes later). A
// fragment with alpha 0 whose factors are SRC_ALPHA and ONE_MINUS_SRC_ALPHA or ONE changes nothing and is not held.
//
// Two tile buffers (`buf`), a RAM each: 2^PW pixels x 260 bits (four entries and their valid bits), 13 M10K at 512
// pixels. While one buffer takes the inserts of a tile, the other can be flushed (`fl_start`): its pixels walked in
// order once per layer, the most fragments any of its pixels holds (none: no walk): walk k sends each pixel's k-th
// held fragment (far first) as a blend job, so that a pixel's jobs come a walk apart and the lane never holds one behind
// the one before (one after the other, every job but a pixel's first waited for the lane's pipeline); the last walk
// leaves the pixels empty. A clock a pixel. An insert into the buffer being flushed is the caller's error (the next tile
// in that buffer waits for `fl_busy` to fall). After reset both buffers are cleared (2^PW clocks, `in_ready` low).
//
// Inserts, one a clock: I1 the pixel's address into the RAM, I2 its word out of the RAM, I3 the word in the data
// register and the insertion, I4 the new word and the job into the RAM's write port and the FIFO. A fragment for a pixel
// in I1 to I3 waits (`in_ready` low; I4's write lands before its read), as the lane's front does. Blend jobs leave
// through one FIFO, the inserts' before the flush's when both have one.
//
// The flush: F1 the address (fl_a) and walk (fl_p), F2 the word out of the RAM, F3 the word whose entry is being sent
// (fl_w). A pixel is read every clock; a word F3 cannot take (its entry still waiting: the inserts' job had the FIFO's
// port, or no room) is read again: the walk goes back to its pixel.

module vr2_sort_buf #(
    parameter int PW = 9                     // pixel address bits of a buffer
) (
    input  logic          clk,
    input  logic          rst,
    // fragments of the translucent list (after the depth test)
    input  logic          in_valid,
    output logic          in_ready,
    input  logic          in_buf,
    input  logic [PW-1:0] in_pix,
    input  logic [23:0]   in_z,
    input  logic [31:0]   in_col,
    input  logic [7:0]    in_f,
    // the tile's end: blend what the buffer holds
    input  logic          fl_start,          // taken when fl_busy is low
    input  logic          fl_buf,
    output logic          fl_busy,           // from fl_start until the last of its jobs has left
    // blend jobs
    output logic          out_valid,
    input  logic          out_ready,
    output logic          out_buf,
    output logic [PW-1:0] out_pix,
    output logic [31:0]   out_col,
    output logic [7:0]    out_f,
    output logic          idle               // no fragment in flight, no job waiting, no flush, not clearing
);
    localparam int N  = 1 << PW;
    localparam int EW = 64;                  // an entry: {f 8, col 32, z 24}
    localparam int WW = 4 * EW + 4;          // a pixel's word: {valid[3:0], e3, e2, e1, e0}
    localparam int JW = 1 + PW + 32 + 8;     // a job: {buf, pix, col, f}
    localparam int FD = 32;                  // job FIFO
    localparam int CW = $clog2(FD) + 1;

    // ------------------------------------------------------------------ the two RAMs
    // one read and one write port each; the inserts use one buffer's, the flush the other's
    (* ramstyle = "no_rw_check, M10K" *) logic [WW-1:0] mem0 [N];
    (* ramstyle = "no_rw_check, M10K" *) logic [WW-1:0] mem1 [N];
    logic [PW-1:0] ra [2], wa [2];
    logic [WW-1:0] wd [2], q [2];
    logic          we [2];
    always_ff @(posedge clk) begin
        q[0] <= mem0[ra[0]];
        q[1] <= mem1[ra[1]];
        if (we[0]) mem0[wa[0]] <= wd[0];
        if (we[1]) mem1[wa[1]] <= wd[1];
    end

    // ------------------------------------------------------------------ job FIFO
    logic          j_wr;
    logic [JW-1:0] j_din, j_dout;
    logic [CW-1:0] j_count;
    sync_fifo #(.W(JW), .DEPTH(FD)) u_jobs (.clk, .rst, .wr(j_wr), .din(j_din), .pop(out_valid && out_ready),
        .dout(j_dout), .dvalid(out_valid), .count(j_count));
    assign {out_buf, out_pix, out_col, out_f} = j_dout;
    // room for the jobs that may still come: four inserts in flight and the flush's one a clock, behind the count
    wire room = j_count <= CW'(FD - 8);

    // ------------------------------------------------------------------ clearing after reset
    logic          clr;
    logic [PW-1:0] clr_a;
    always_ff @(posedge clk) begin
        if (clr) begin
            clr_a <= clr_a + 1'b1;
            if (clr_a == PW'(N - 1)) clr <= 1'b0;
        end
        if (rst) begin clr <= 1'b1; clr_a <= '0; end
    end

    // ------------------------------------------------------------------ inserts
    logic          i1_v, i2_v, i3_v, i4_we, i4_job;
    logic          i1_b, i2_b, i3_b, i4_b;
    logic [PW-1:0] i1_p, i2_p, i3_p, i4_p;
    logic [EW-1:0] i1_e, i2_e, i3_e, i4_j;   // the fragment as an entry; I4: the job's entry
    logic [WW-1:0] i3_q, i4_w;
    logic [2:0]    i4_n;                     // the fragments the pixel holds after the insert
    logic [2:0]    mx [2];                   // per buffer, the most fragments a pixel holds (the flush's walks)

    function automatic logic clear0(input logic [EW-1:0] x);
        return x[59:56] == 4'd6 && (x[63:60] == 4'd7 || x[63:60] == 4'd1) && x[55:48] == 8'd0;
    endfunction

    // a fragment waits for a pixel whose new word is not yet written (I1 to I3: a read at the edge of a write gets
    // the old word)
    wire hazard = (i1_v && i1_b == in_buf && i1_p == in_pix) || (i2_v && i2_b == in_buf && i2_p == in_pix) ||
                  (i3_v && i3_b == in_buf && i3_p == in_pix);
    assign in_ready = !clr && room && !hazard;
    wire take = in_valid && in_ready;

    // I3: where the fragment goes among the held ones. Which of them are not farther than it is compared a stage
    // ahead, on the word as the RAM gives it (timing, 2026-12-19: the four comparisons, their sum and the entries'
    // selects were one path from the fragment's delay line, short in three builds of four)
    logic [EW-1:0] e [4];
    logic [3:0]    v, le;
    logic [2:0]    p;
    always_ff @(posedge clk)
        for (int k = 0; k < 4; k++) le[k] <= q[i2_b][4*EW + k] && (q[i2_b][EW*k +: 24] <= i2_e[23:0]);
    always_comb begin
        for (int k = 0; k < 4; k++) e[k] = i3_q[EW*k +: EW];
        v = i3_q[4*EW +: 4];
        p = 3'(le[0]) + 3'(le[1]) + 3'(le[2]) + 3'(le[3]);
    end

    always_ff @(posedge clk) begin
        i1_v <= take; i1_b <= in_buf; i1_p <= in_pix; i1_e <= {in_f, in_col, in_z};
        i2_v <= i1_v; i2_b <= i1_b; i2_p <= i1_p; i2_e <= i1_e;
        i3_v <= i2_v; i3_b <= i2_b; i3_p <= i2_p; i3_e <= i2_e; i3_q <= q[i2_b];
        i4_b <= i3_b; i4_p <= i3_p;
        i4_we <= 1'b0; i4_job <= 1'b0;
        if (i3_v && !clear0(i3_e)) begin
            i4_n <= (v == 4'b1111) ? 3'd4 : 3'(v[0]) + 3'(v[1]) + 3'(v[2]) + 3'd1;
            if (v != 4'b1111) begin
                i4_we <= 1'b1;
                for (int k = 0; k < 4; k++)
                    i4_w[EW*k +: EW] <= (3'(k) < p) ? e[k] : (3'(k) == p) ? i3_e : e[(k + 3) & 3];
                i4_w[4*EW +: 4] <= {v[2:0], 1'b1};
            end else if (p == 3'd0) begin
                i4_job <= 1'b1; i4_j <= i3_e;                       // the new one is the farthest of five
            end else begin
                i4_we <= 1'b1; i4_job <= 1'b1; i4_j <= e[0];
                for (int k = 0; k < 4; k++)
                    i4_w[EW*k +: EW] <= (3'(k) + 3'd1 < p) ? e[(k + 1) & 3] : (3'(k) + 3'd1 == p) ? i3_e : e[k];
                i4_w[4*EW +: 4] <= 4'b1111;
            end
        end
        if (rst) begin i1_v <= 1'b0; i2_v <= 1'b0; i3_v <= 1'b0; i4_we <= 1'b0; i4_job <= 1'b0; end
    end

    // ------------------------------------------------------------------ flush
    logic          fl_on, fl_b, fl_wait, fl_walk, f2_v, f3_v;
    logic [PW-1:0] fl_a, f2_a, f3_a;
    logic [1:0]    fl_p, f2_p, f3_p;         // the walk: which entry of each pixel it sends
    logic [WW-1:0] fl_w;
    wire  [3:0]    fv = fl_w[4*EW +: 4];
    wire  [2:0]    np = mx[fl_b];            // the walks (the inserts all in: fl_wait low)
    wire           f3_last = 3'(f3_p) + 3'd1 == np;
    // F3's entry goes out this clock (the inserts' job first)
    wire  em      = f3_v && fv[f3_p] && !i4_job && room;
    // F3 is done with its pixel at this clock's end: no entry for this walk, or it goes out now
    wire  f3_done = f3_v && (!fv[f3_p] || em);
    wire  f3_free = !f3_v || f3_done;
    wire  rewind  = f2_v && !f3_free;        // F2's word not taken: read its pixel again
    wire  issue   = fl_on && fl_walk && !fl_wait && !rewind && np != 3'd0;
    // the flush has ended when its last job has left the FIFO: none in it at all (its count), not just none at its
    // output. A job is in the FIFO's memory for a clock before it is at the output; with `out_valid` here the flush
    // was over in that clock when the FIFO had run empty before the last job, the renderer took the buffer as
    // blended, and when the lane then did not take the job at once the tile was written out without it: its last
    // pixel pair (the walk's last address) a layer short (found 2026-12-11, doc/VR2_RTL.md section 12).
    wire  fl_end  = !fl_wait && (!fl_walk || np == 3'd0) && !f2_v && !f3_v && j_count == '0 && !j_wr;

    always_ff @(posedge clk) begin
        if (fl_start && !fl_on) begin
            fl_on <= 1'b1; fl_b <= fl_buf; fl_walk <= 1'b1; fl_a <= '0; fl_p <= 2'd0; fl_wait <= 1'b1;
        end
        // the inserts' last writes into the buffer: none left in I1 to I4
        if (fl_wait && !((i1_v && i1_b == fl_b) || (i2_v && i2_b == fl_b) || (i3_v && i3_b == fl_b) ||
                         ((i4_we || i4_job) && i4_b == fl_b)))
            fl_wait <= 1'b0;
        f2_v <= issue; f2_a <= fl_a; f2_p <= fl_p;
        if (rewind) begin
            fl_a <= f2_a; fl_p <= f2_p; fl_walk <= 1'b1;
        end else if (issue) begin
            fl_a <= fl_a + 1'b1;
            if (fl_a == PW'(N - 1)) begin
                fl_p <= fl_p + 2'd1;
                if (3'(fl_p) + 3'd1 == np) fl_walk <= 1'b0;
            end
        end
        if (f3_free) begin
            f3_v <= f2_v; f3_a <= f2_a; f3_p <= f2_p; fl_w <= q[fl_b];
        end
        if (fl_on && fl_end && !(fl_start && !fl_on)) begin fl_on <= 1'b0; fl_walk <= 1'b0; end
        // the buffer's deepest pixel (its flush's walks), back to none when its flush ends
        for (int b = 0; b < 2; b++) begin
            if (i4_we && i4_b == 1'(b) && i4_n > mx[b]) mx[b] <= i4_n;
            if (fl_on && fl_b == 1'(b) && fl_end) mx[b] <= 3'd0;
        end
        if (rst) begin
            fl_on <= 1'b0; fl_walk <= 1'b0; f2_v <= 1'b0; f3_v <= 1'b0; fl_wait <= 1'b0; mx[0] <= 3'd0; mx[1] <= 3'd0;
        end
    end
    assign fl_busy = fl_on;

    // ------------------------------------------------------------------ the RAMs' ports and the FIFO's
    always_comb begin
        for (int b = 0; b < 2; b++) begin
            ra[b] = (fl_on && fl_b == 1'(b)) ? fl_a : i1_p;
            we[b] = 1'b0; wa[b] = i4_p; wd[b] = i4_w;
            if (clr) begin
                we[b] = 1'b1; wa[b] = clr_a; wd[b] = '0;
            end else if (fl_on && fl_b == 1'(b) && !fl_wait) begin
                we[b] = f3_done && f3_last; wa[b] = f3_a; wd[b] = '0;     // the last walk leaves the pixel empty
            end else if (i4_we && i4_b == 1'(b)) begin
                we[b] = 1'b1;
            end
        end
        j_wr  = i4_job || em;
        j_din = i4_job ? {i4_b, i4_p, i4_j[55:24], i4_j[63:56]}
                       : {fl_b, f3_a, fl_w[EW*f3_p + 24 +: 32], fl_w[EW*f3_p + 56 +: 8]};
    end

    assign idle = !clr && !i1_v && !i2_v && !i3_v && !i4_we && !i4_job && !fl_on && j_count == '0;

`ifdef VERILATOR
    always_ff @(posedge clk)
        if (take && fl_on && in_buf == fl_b) $display("SORTBUF: an insert into the buffer being flushed");
`endif
endmodule
