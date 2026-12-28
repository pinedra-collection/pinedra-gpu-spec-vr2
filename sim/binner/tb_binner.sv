// tb_binner.sv - the binner alone: a frame's records into lists, the lists read back as the record reader reads
// them, with a memory port that takes nothing for a while at every clock of the frame's end.
//
// What it is for (doc/VR2_RTL.md section 31): the binner's writes wait in two queues, and nothing but the binner's
// own counting keeps a queue from being written while it is full. At a frame's end it counted wrong: a table burst
// was started on the queue's count with two beats of the burst before still on their way to it, and with two list
// links waiting in front and the port silent for two bursts, 66 beats went into 65 places. The oldest one, a link,
// came out as a tile table word. So: every clock of the frame's end as the start of a silence, several lengths, and
// after each the whole heap checked (the records, every tile's list in class order, nothing else in a chunk).
//
//   +seed=N      the random runs' seed
//   +runs=N      random runs (the port busy at random, silences at random)
//   +nosweep     without the directed runs

module tb_binner;
    logic clk = 0, rst = 1;
    always #5 clk = ~clk;

    localparam logic [31:0] BASE = 32'h3480_0000;
    localparam logic [21:0] LINES = 22'd131072;         // a half of 8 MB
    localparam int TX = 20, TY = 15, NT = TX * TY;

    // ------------------------------------------------------------------ the frame's records
    typedef struct {
        logic [63:0] w [40];
        int nwords, lines, groups, cls;
        int x0, y0, x1, y1;
        logic [31:0] addr;
    } rec_t;
    rec_t recs [$];

    function automatic void add_rec(input int kind, input int cls, input bit tex, input bit offs,
                                    input int x0, input int y0, input int x1, input int y1);
        rec_t r;
        r.nwords = (kind == 2) ? 12 : 21 + (tex ? 6 : 0) + (offs ? 6 : 0);
        r.groups = (kind == 2) ? 4 : 7 + (tex ? 2 : 0) + (offs ? 2 : 0);
        r.lines = (r.nwords + 7) / 8;
        r.cls = (kind == 2) ? 2 : cls;
        r.x0 = x0; r.y0 = y0; r.x1 = x1; r.y1 = y1;
        for (int i = 0; i < 40; i++) r.w[i] = {16'hC0DE, 16'(recs.size()), 24'd0, 8'(i)} ^ 64'h0123_4567_89AB_CDEF;
        r.w[0] = {8'd0, 12'(y0), 12'(x0), 2'd0, 2'(cls), 12'(recs.size()), 6'd0, offs, tex, 4'(r.lines), 4'(kind)};
        r.w[1] = {40'd0, 12'(y1), 12'(x1)};
        // a triangle that reaches every tile of its box: the three edges far inside, no slopes
        for (int i = 3; i < 6; i++) r.w[i] = 64'h0000_0100_0000_0000;
        for (int i = 6; i < 9; i++) r.w[i] = 64'd0;
        recs.push_back(r);
    endfunction

    // links: the last tile with three classes (two links, the frame's last), a tile with a full chunk, more elsewhere
    function automatic void frame_links();
        recs.delete();
        add_rec(0, 0, 1, 0, 0, 0, 640, 480);                    // every tile, class 0
        for (int i = 0; i < 20; i++) add_rec(0, 0, 0, 0, 160 + i, 32, 192, 64);   // tile 25: more than a chunk
        add_rec(0, 3, 1, 1, 64, 64, 320, 200);                  // translucent over some tiles
        add_rec(2, 0, 0, 0, 600, 440, 640, 480);                // a volume's triangle over the last tile
        for (int i = 0; i < 17; i++) add_rec(2, 0, 0, 0, 500, 420, 640, 480);     // ... and a full chunk of them
        add_rec(0, 1, 1, 0, 0, 448, 64, 480);                   // punch-through, the last row's first tiles
        add_rec(0, 3, 0, 1, 610, 450, 640, 480);                // translucent, the last tile alone
        add_rec(0, 3, 1, 0, 0, 0, 640, 480);                    // translucent, every tile
    endfunction
    // one class: no links (the lists as the GL core has them)
    function automatic void frame_plain();
        recs.delete();
        add_rec(0, 0, 1, 0, 0, 0, 640, 480);
        for (int i = 0; i < 18; i++) add_rec(0, 0, 0, 0, 600, 440 + i, 640, 480);
        add_rec(0, 0, 1, 1, 0, 0, 640, 480);
    endfunction

    // ------------------------------------------------------------------ the binner and its neighbours
    logic        rec_valid, rec_release, fe_req = 0, fe_done, m_we, m_busy = 0, idle, overflow;
    logic [1:0]  rec_slot;
    logic [7:0]  rd_addr, a1, a2, m_bcnt, m_be;
    logic [63:0] rd_data, m_din;
    logic [28:0] m_addr;
    logic [31:0] table_base;
    int          ri = 0;                        // the record the setup unit holds

    binner dut (.clk, .rst, .bin_base(BASE), .bin_lines(LINES), .tiles_x(7'(TX)), .tiles_y(7'(TY)),
        .rec_valid, .rec_slot, .rec_release, .rd_addr, .rd_data,
        .clr_valid(1'b0), .clr_ready(), .clr_x0('0), .clr_y0('0), .clr_x1('0), .clr_y1('0), .clr_mask('0), .clr_state('0),
        .fe_req, .fe_done, .table_base, .ovf_clear(1'b0),
        .m_we, .m_addr, .m_bcnt, .m_din, .m_be, .m_busy,
        .idle, .overflow, .st_records(), .st_refs(), .st_skips());

    // the setup unit's side: a record's words three clocks after their address, the next record after a release
    assign rec_valid = !rst && ri < recs.size();
    assign rec_slot = 2'(ri);
    always_ff @(posedge clk) begin
        a1 <= rd_addr; a2 <= a1;
        rd_data <= (ri < recs.size() && a2[5:0] < 6'd40) ? recs[ri].w[a2[5:0]] : 64'hDEAD_DEAD_DEAD_DEAD;
        if (rec_release) ri <= ri + 1;
        if (rst) ri <= 0;
    end

    // the memory port: a write burst's beats as they are taken
    logic [63:0] mem [logic [28:0]];
    logic        wib = 0;
    logic [28:0] wa;
    logic [7:0]  wl;
    longint      cyc = 0;
    longint      quiet_from = -1, quiet_len = 0;        // the port takes nothing in [from, from + len), counted from
    longint      t_fe = 0;                              // ... the clock the frame's end is asked for
    bit          fe_seen = 0;
    int          busy_pct = 0, quiet_ppm = 0, quiet_max = 0;
    longint      rnd_until = 0;
    int          n_err = 0, n_shown = 0;
    wire         quiet = fe_seen && quiet_from >= 0 && cyc + 1 >= t_fe + quiet_from && cyc + 1 < t_fe + quiet_from + quiet_len;
    always_ff @(posedge clk) begin
        cyc <= cyc + 1;
        if (quiet_ppm != 0 && int'($urandom % 1000000) < quiet_ppm) rnd_until <= cyc + 1 + longint'($urandom % quiet_max);
        m_busy <= (int'($urandom % 100) < busy_pct) || (quiet_ppm != 0 && cyc + 1 < rnd_until) || quiet;
        if (m_we && !m_busy && !rst) begin
            logic [28:0] a; logic [63:0] n;
            a = wib ? wa : m_addr;
            n = mem.exists(a) ? mem[a] : 64'd0;
            for (int b = 0; b < 8; b++) if (m_be[b]) n[8*b +: 8] = m_din[8*b +: 8];
            mem[a] = n;
            if (!wib) begin
                if (m_bcnt == 8'd0) begin n_err++; $display("ERROR: a write of no beats"); end
                wa <= m_addr + 29'd1; wl <= m_bcnt - 8'd1; wib <= (m_bcnt != 8'd1);
            end else begin wa <= wa + 29'd1; wl <= wl - 8'd1; if (wl == 8'd1) wib <= 0; end
        end
        if (rst) wib <= 0;
    end

    // ------------------------------------------------------------------ the heap, read as the record reader reads it
    function automatic logic [63:0] rd64(input logic [28:0] a);
        return mem.exists(a) ? mem[a] : 64'd0;
    endfunction
    function automatic logic [31:0] rd32(input logic [31:0] byte_addr);
        logic [63:0] w = rd64(byte_addr[31:3]);
        return byte_addr[2] ? w[63:32] : w[31:0];
    endfunction

    int owner [logic [31:0]];
    function automatic int check(input string what);
        int errs = 0, top;
        // the records: placed from the half's end down, their words and the padding
        top = int'(LINES);
        foreach (recs[i]) begin
            top -= recs[i].lines;
            recs[i].addr = BASE + (32'(top) << 6);
            for (int w = 0; w < recs[i].lines * 8; w++) begin
                logic [63:0] want = (w < recs[i].nwords) ? recs[i].w[w] : 64'd0;
                if (rd64(29'(recs[i].addr >> 3) + 29'(w)) !== want) begin
                    if (errs < 2 && n_shown < 16) $display("ERROR: %s: record %0d word %0d is %016x, not %016x", what, i, w,
                                           rd64(29'(recs[i].addr >> 3) + 29'(w)), want);
                    errs++;
                end
            end
        end
        // every tile's list: the records of its box by class, each class in the order sent, in chunks of its own
        // (two tiles with the same records have the same list in different chunks)
        owner.delete();
        for (int t = 0; t < NT; t++) begin
            logic [31:0] want [$];
            logic [31:0] c, e;
            int k, n, guard;
            want.delete();
            for (int cl = 0; cl < 4; cl++)
                foreach (recs[i])
                    if (recs[i].cls == cl && (recs[i].x0 >> 5) <= t % TX && ((recs[i].x1 - 1) >> 5) >= t % TX &&
                        (recs[i].y0 >> 5) <= t / TX && ((recs[i].y1 - 1) >> 5) >= t / TX)
                        want.push_back(recs[i].addr | 32'(recs[i].groups));
            c = rd32(table_base + 32'(t * 4));
            n = 0; k = 0; guard = 0;
            if (c == 32'd0 && want.size() != 0) begin
                if (errs < 2 && n_shown < 16) $display("ERROR: %s: tile %0d has no list, %0d records are its", what, t, want.size());
                errs++;
            end
            while (c != 32'd0 && guard < 100000) begin
                guard++;
                if (k == 0) begin
                    if (owner.exists(c) && owner[c] != t) begin
                        if (errs < 2 && n_shown < 16) $display("ERROR: %s: tile %0d's list goes through chunk %08x, which is tile %0d's", what, t, c, owner[c]);
                        errs++;
                    end
                    owner[c] = t;
                end
                e = rd32(c + 32'(k * 4));
                if (k == 15) begin c = e; k = 0; end
                else if (e == 32'd0) k = 15;                 // the chunk's first empty entry: on to its entry 15
                else begin
                    if (n >= want.size() || e !== want[n]) begin
                        if (errs < 2 && n_shown < 16) $display("ERROR: %s: tile %0d entry %0d (chunk %08x entry %0d) is %08x, not %08x", what, t, n,
                                               c, k, e, (n < want.size()) ? want[n] : 32'd0);
                        errs++;
                        if (errs > 50) return errs;
                    end
                    n++; k++;
                end
            end
            if (n != want.size()) begin
                if (errs < 2 && n_shown < 16) $display("ERROR: %s: tile %0d lists %0d records, not %0d", what, t, n, want.size());
                errs++;
            end
        end
        if (errs != 0) n_shown += (errs < 2) ? errs : 2;
        return errs;
    endfunction

    // ------------------------------------------------------------------ a frame
    longint t_done;
    task automatic frame(input string what, output int errs);
        rst = 1; mem.delete(); fe_req = 0; fe_seen = 0;
        repeat (4) @(posedge clk);
        rst = 0;
        // (the tile state cleared, the records taken, the queues empty: the frame's end is asked for as the command
        // processor asks, with the binner idle)
        do @(posedge clk); while (!(idle && ri == recs.size()));
        repeat (3) @(posedge clk);
        fe_req = 1; t_fe = cyc; fe_seen = 1; @(posedge clk); fe_req = 0;
        do @(posedge clk); while (!fe_done);
        t_done = cyc;
        repeat (4) @(posedge clk);
        errs = check(what);
        if (overflow) begin errs++; $display("ERROR: %s: the heap's overflow flag", what); end
    endtask

    initial begin
        int errs, total = 0, nrun = 0, nbad = 0, fbad, seed = 1, runs = 40;
        longint len_fe;
        string what;
        void'($value$plusargs("seed=%d", seed));
        void'($value$plusargs("runs=%d", runs));
        void'($urandom(seed));
        for (int f = 0; f < 2; f++) begin
            if (f == 0) frame_links(); else frame_plain();
            fbad = 0;
            // the port always free: how long the frame's end takes
            quiet_from = -1; busy_pct = 0; quiet_ppm = 0;
            frame($sformatf("frame %0d, the port free", f), errs);
            total += errs; nrun++;
            len_fe = t_done - t_fe;
            $display("frame %0d: %0d records, the frame's end takes %0d clocks", f, recs.size(), len_fe);
            // the port silent from each clock of the frame's last 700 on (the last tiles' links, the table), and
            // for a few clocks after it
            if (!$test$plusargs("nosweep"))
                for (int li = 0; li < 4; li++) begin
                    int len;
                    len = (li == 0) ? 70 : (li == 1) ? 140 : (li == 2) ? 300 : 900;
                    for (longint off = (len_fe > 700) ? len_fe - 700 : 1; off < len_fe + 8; off++) begin
                        quiet_from = off; quiet_len = len;
                        what = $sformatf("frame %0d, the port silent for %0d clocks from clock %0d of the frame's end", f, len, off);
                        frame(what, errs);
                        if (errs != 0) begin fbad++; if (fbad <= 12) $display("FAILED: %s", what); end
                        total += errs; nrun++;
                    end
                end
            // the port busy at random, silences at random
            quiet_from = -1;
            for (int r = 0; r < runs; r++) begin
                busy_pct = int'($urandom % 70);
                quiet_ppm = 2000 + int'($urandom % 20000); quiet_max = 50 + int'($urandom % 600);
                what = $sformatf("frame %0d, random run %0d (busy %0d %%, silences of up to %0d clocks, %0d in a million clocks)",
                                 f, r, busy_pct, quiet_max, quiet_ppm);
                frame(what, errs);
                if (errs != 0) begin fbad++; if (fbad <= 12) $display("FAILED: %s", what); end
                total += errs; nrun++;
            end
            busy_pct = 0; quiet_ppm = 0;
            if (fbad != 0) $display("frame %0d: %0d runs with a wrong heap", f, fbad);
            nbad += fbad;
        end
        total += n_err;
        if (total == 0) $display("PASS: %0d frames binned, every list and record as sent", nrun);
        else $display("FAIL: %0d of %0d frames binned wrong (%0d errors)", nbad, nrun, total);
        $finish;
    end

    initial begin #20000000000; $display("FAIL: timeout"); $finish; end
endmodule
