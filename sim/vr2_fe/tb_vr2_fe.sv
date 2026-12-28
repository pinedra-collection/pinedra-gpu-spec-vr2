// tb_vr2_fe.sv - the VR2 front end from memory to setup's input: a DDR model holding a frame's descriptor and its
// parameters (PREFIX.beats), vr2_ta_reader, vr2_ta_decode, vr2_fe_engine, vr2_to_setup; the engine's words compared with
// the executor's (PREFIX.out, itself the model's), the frame's constants from PREFIX.frame, setup's vertex words with
// the executor's triangles as format 0. The DDR model takes reads while not busy (busy at random), answers them in order
// after a random wait with random gaps; setup's ready is switched at random. The units' idle outputs: never all idle
// from the start to the last word, all idle at the end. +prefix=PATH +seed=N

module tb_vr2_fe;
    logic clk = 1'b0, rst = 1'b1;
    always #5 clk = ~clk;

    localparam logic [31:0] DESC = 32'h0000_1000, TA = 32'h0100_0000, REGS = 32'h0000_4000, VRAM = 32'h0080_0000;

    // the frame loader's outputs
    logic [31:0] tiny, dens, bg_col [3], bg_depth, fog_col, text_control;
    logic        tab_we, pal_we, presort, vol_shared, ld_done;
    logic [5:0]  tab_addr;
    logic [31:0] tab_data;
    logic [8:0]  pal_addr;
    logic [63:0] pal_data;
    logic [7:0]  alpha_ref;
    logic [8:0]  shad_scale;
    logic        desc_v_d = 1'b0;
    // reader
    logic        start = 1'b0, busy, desc_v;
    logic [31:0] regs_at, vram_at;
    // two masters (0 the reader, 1 the loader) through Pinedra's arbiter
    logic [1:0]  a_rd, a_busy, a_rdy;
    logic [28:0] a_addr [2];
    logic [7:0]  a_bcnt [2];
    logic [63:0] a_din [2];
    logic [7:0]  a_be [2];
    logic        ddr_rd, ddr_we, ddr_busy, ddr_rdy;
    logic [28:0] ddr_addr;
    logic [7:0]  ddr_bcnt, ddr_be;
    logic [63:0] ddr_din, ddr_dout;
    logic        m_rd, m_busy, m_dout_ready;
    logic [28:0] m_addr;
    logic [7:0]  m_bcnt;
    logic [63:0] m_dout;
    logic        b_valid, b_ready;
    logic [63:0] b_data;
    // decoder -> engine
    logic         t_valid, t_ready;
    logic [2:0]   t_tag;
    logic [4:0]   t_k;
    logic [31:0]  t_word;
    // engine out
    logic         out_valid, out_ready, out_first;
    logic [2:0]   out_tag;
    logic [31:0]  out_word;

    logic [31:0]  regs_b_at, vram_r;
    logic         big, big_r;
    logic         ld_start_b = 1'b0, ld_done_b;
    vr2_ta_reader rd (.clk, .rst, .start, .desc(DESC), .go(ld_done), .abort(1'b0), .busy, .desc_v, .regs_at, .vram_at, .regs_b_at,
                      .big,
                      .m_rd(a_rd[0]), .m_addr(a_addr[0]), .m_bcnt(a_bcnt[0]), .m_busy(a_busy[0]), .m_dout(ddr_dout),
                      .m_dout_ready(a_rdy[0]),
                      .out_valid(b_valid), .out_ready(b_ready), .out_data(b_data));
    logic         rdy = 1'b0;               // setup's ready
    logic         dec_idle, eng_idle, ad_idle, vw_valid;
    logic [31:0]  vw_data;
    vr2_ta_decode dec (.clk, .rst, .clear(start), .in_valid(b_valid), .in_ready(b_ready), .in_data(b_data),
                       .out_valid(t_valid), .out_ready(t_ready), .out_tag(t_tag), .out_k(t_k), .out_word(t_word),
                       .idle(dec_idle));
    always @(posedge clk) desc_v_d <= desc_v;
    // master 1: the loader's reads, then the state snapshots' writes (as core_top's master 8)
    logic        ld_rd, sn_we;
    logic [28:0] ld_addr, sn_addr;
    logic [7:0]  ld_bcnt, sn_bcnt, sn_be;
    logic [63:0] sn_din;
    logic [15:0] vw_state;
    logic        vw_tex, vw_vol, mt_we, vw_offs;
    logic [10:0] vw_vinfo;
    logic [9:0]  mt_addr;
    logic [1:0]  mt_mode;
    vr2_frame_loader ld (.clk, .rst, .start(desc_v && !desc_v_d), .clear(start), .regs_at, .vram_at, .big, .done(ld_done),
                         .regs_b_at, .start_b(ld_start_b), .done_b(ld_done_b), .vram_r, .big_r,
                         .m_rd(ld_rd), .m_addr(ld_addr), .m_bcnt(ld_bcnt), .m_busy(a_busy[1]), .m_dout(ddr_dout),
                         .m_dout_ready(a_rdy[1]), .tiny, .dens, .tab_we, .tab_addr, .tab_data, .pal_we, .pal_addr,
                         .pal_data, .bg_col, .bg_depth, .fog_col, .text_control, .alpha_ref, .shad_scale, .presort,
                         .vol_shared);
    logic [1:0] a_we;
    assign a_we = {sn_we, 1'b0};
    assign a_rd[1] = ld_rd;
    assign a_addr[1] = sn_we ? sn_addr : ld_addr;
    assign a_bcnt[1] = sn_we ? sn_bcnt : ld_bcnt;
    always_comb begin a_din[0] = '0; a_din[1] = sn_din; a_be[0] = '0; a_be[1] = sn_be; end
    ddr_arb #(.N(2)) arb (.clk, .rst, .m_rd(a_rd), .m_we(a_we), .m_addr(a_addr), .m_bcnt(a_bcnt), .m_din(a_din),
                          .m_be(a_be), .m_busy(a_busy), .m_dout_ready(a_rdy), .ddr_rd, .ddr_we, .ddr_addr,
                          .ddr_burstcnt(ddr_bcnt), .ddr_din, .ddr_be, .ddr_busy, .ddr_dout_ready(ddr_rdy));
    // what the loader wrote, for the check at the end
    logic [31:0] tab_seen [64];
    logic [63:0] pal_seen [512];
    always @(posedge clk) begin
        if (tab_we) tab_seen[tab_addr] <= tab_data;
        if (pal_we) pal_seen[pal_addr] <= pal_data;
    end
    vr2_fe_engine #(.ROM_FILE("../../rtl/vr2/vr2_fe_rom.hex")) eng (
        .clk, .rst, .tiny, .dens, .tab_we, .tab_addr, .tab_data,
        .in_valid(t_valid), .in_ready(t_ready), .in_tag(t_tag), .in_k(t_k), .in_word(t_word),
        .out_valid, .out_ready, .out_first, .out_tag, .out_word, .idle(eng_idle));
    localparam logic [31:0] BIN = 32'h2400_0000;
    vr2_to_setup ad (.clk, .rst, .start, .bin_base(BIN), .alpha_ref, .text_control, .fog_col, .in_valid(out_valid),
        .in_ready(out_ready), .in_first(out_first), .in_tag(out_tag), .in_word(out_word), .vw_valid, .vw_ready(rdy),
        .vw_data, .vw_state, .vw_tex, .vw_offs, .vw_vol, .vw_vinfo, .mt_we, .mt_addr, .mt_mode, .m_we(sn_we), .m_addr(sn_addr), .m_bcnt(sn_bcnt), .m_din(sn_din), .m_be(sn_be),
        .m_busy(a_busy[1]), .idle(ad_idle));
    wire fe_idle = !busy && !start && dec_idle && eng_idle && ad_idle;

    // ------------------------------------------------------------------ memory
    logic [63:0] mem [logic [28:0]];
    int nb = 0;
    // read requests in order, answered beat by beat
    logic [28:0] rq_addr [$];
    logic [7:0]  rq_cnt [$];
    int wait_n = 0, beat_k = 0, wbeat = 0, nwr = 0;
    logic        mbusy = 1'b0;
    assign ddr_busy = mbusy;

    always @(posedge clk) begin
        mbusy <= ($urandom % 4) == 0;
        ddr_rdy <= 1'b0;
        if (ddr_rd && !ddr_busy) begin rq_addr.push_back(ddr_addr); rq_cnt.push_back(ddr_bcnt); end
        if (ddr_we && !ddr_busy) begin
            // a snapshot's beat: into the state table, never over the frame's data
            if (ddr_addr < BIN[31:3] || ddr_addr >= BIN[31:3] + 29'h20000) begin
                nerr = nerr + 1;
                if (nerr <= 10) $display("a write at %07x, outside the state table", ddr_addr);
            end
            mem[ddr_addr + 29'(wbeat)] = ddr_din;
            nwr = nwr + 1;
            wbeat <= (wbeat + 1 == int'(ddr_bcnt)) ? 0 : wbeat + 1;
        end
        if (rq_addr.size() != 0) begin
            if (wait_n > 0) wait_n <= wait_n - 1;
            else if (($urandom % 5) != 0) begin
                logic [28:0] a;
                a = rq_addr[0] + 29'(beat_k);
                ddr_dout <= mem.exists(a) ? mem[a] : 64'd0;
                ddr_rdy <= 1'b1;
                if (beat_k + 1 == int'(rq_cnt[0])) begin
                    beat_k <= 0; void'(rq_addr.pop_front()); void'(rq_cnt.pop_front()); wait_n <= $urandom % 12;
                end else
                    beat_k <= beat_k + 1;
            end
        end
    end

    // ------------------------------------------------------------------ setup and checking
    string prefix;
    int fd_out, seed = 1, nout = 0, nerr = 0, idle = 0, e_tag, e_n, e_k = 0, nvw = 0;
    logic [31:0] corner [8];
    logic [61:0] vq [$];                     // setup's words to come, {offset, volume, {open, number}, textured,
                                             // state, word}
    logic [11:0] mq [$];                     // the volumes' mode writes to come, {number, mode}
    logic [31:0] mvw [3];                    // the executor's volume header
    logic [9:0]  v_num = 10'd0;
    logic [2:0]  v_mode = 3'd0;
    logic        v_open = 1'b0, v_have = 1'b0;
    logic [31:0] vc [3];
    int          nmt = 0;
    logic [31:0] hw [5];                     // the executor's header before them
    logic [78:0] h_key;
    logic        h_have = 1'b0;
    logic [15:0] h_idx = 16'd4095, h_next = 16'd4095;
    logic seen_busy = 1'b0, went_idle = 1'b0;
    longint cycle = 0, first_cycle = -1, last_cycle = 0;

    initial begin
        int fd, r;
        logic [31:0] w;
        logic [63:0] bt;
        if (!$value$plusargs("prefix=%s", prefix)) prefix = "t";
        if ($value$plusargs("seed=%d", seed)) r = $urandom(seed);
        fd = $fopen({prefix, ".beats"}, "r");
        if (fd == 0) begin $display("no %s.beats", prefix); $finish; end
        r = $fscanf(fd, "%d", nb);
        for (int k = 0; k < nb; k++) begin r = $fscanf(fd, "%h", bt); mem[TA[31:3] + 29'(k)] = bt; end
        $fclose(fd);
        mem[DESC[31:3]]     = {32'(nb * 8), TA};    // the parameters' address and length
        mem[DESC[31:3] + 1] = {VRAM, REGS};         // the register block, the texture memory
        mem[DESC[31:3] + 2] = 64'd0;
        mem[DESC[31:3] + 3] = 64'd0;
        fd = $fopen({prefix, ".mem"}, "r");
        if (fd == 0) begin $display("no %s.mem", prefix); $finish; end
        while (!$feof(fd)) begin
            string kind;
            logic [31:0] off;
            r = $fscanf(fd, "%s %h %h", kind, off, bt);
            if (r == 3) mem[((kind == "R") ? REGS[31:3] : VRAM[31:3]) + off[31:3]] = bt;
        end
        $fclose(fd);
        fd_out = $fopen({prefix, ".out"}, "r");
        repeat (2) @(posedge clk);
        rst = 1'b0;
        @(posedge clk);
        start <= 1'b1;
        first_cycle = cycle;
        @(posedge clk);
        start <= 1'b0;
    end

    // the loader's outputs against the model's (PREFIX.fl)
    task automatic check_loader();
        int fd, r, bad;
        logic [31:0] e [1100];
        logic [31:0] got [1100];
        fd = $fopen({prefix, ".fl"}, "r");
        for (int k = 0; k < 1100; k++) r = $fscanf(fd, "%h", e[k]);
        $fclose(fd);
        got[0] = tiny; got[1] = dens;
        for (int k = 0; k < 64; k++) got[2 + k] = tab_seen[k];
        for (int k = 0; k < 512; k++) begin got[66 + 2 * k] = pal_seen[k][31:0]; got[67 + 2 * k] = pal_seen[k][63:32]; end
        for (int k = 0; k < 3; k++) got[1090 + k] = bg_col[k];
        got[1093] = bg_depth; got[1094] = fog_col; got[1095] = text_control; got[1096] = {24'd0, alpha_ref};
        got[1097] = {23'd0, shad_scale}; got[1098] = {31'd0, presort}; got[1099] = {31'd0, vol_shared};
        bad = 0;
        for (int k = 0; k < 1100; k++)
            if (got[k] !== e[k]) begin
                bad = bad + 1;
                if (bad <= 6) $display("loader word %0d: %08x, the model's %08x", k, got[k], e[k]);
            end
        if (bad != 0) begin nerr = nerr + bad; $display("loader: %0d words differ", bad); end
    endtask

    always @(posedge clk) begin
        rdy <= ($urandom % 4) != 0;
        cycle <= cycle + 1;
    end
    // setup's words: the executor's triangles as vertex format 0 (x, y, {fog, z 0}, 1/w, colour ABGR, s, t, 0)
    always @(posedge clk) begin
        if (busy) seen_busy <= 1'b1;
        if (seen_busy && fe_idle) went_idle <= 1'b1;
        if (went_idle && (out_valid || vw_valid)) begin
            nerr = nerr + 1;
            if (nerr <= 10) $display("a word after the front end said it was idle");
        end
        if (!rst && vw_valid && rdy) begin
            if (vq.size() == 0) begin
                nerr = nerr + 1;
                if (nerr <= 10) $display("setup word %0d: %08x, none expected", nvw, vw_data);
            end else begin
                logic [61:0] w;
                w = vq.pop_front();
                if ({vw_offs, vw_vol, vw_vinfo, vw_tex, vw_state, vw_data} !== w) begin
                    nerr = nerr + 1;
                    if (nerr <= 10) $display("setup word %0d: %0d %0d %03x %0d %0d %08x, expected %0d %0d %03x %0d %0d %08x",
                                             nvw, vw_offs, vw_vol, vw_vinfo, vw_tex, vw_state, vw_data,
                                             w[61], w[60], w[59:49], w[48], w[47:32], w[31:0]);
                end
            end
            nvw = nvw + 1;
        end
    end

    always @(posedge clk) if (!rst && mt_we) begin
        if (mq.size() == 0) begin nerr = nerr + 1; if (nerr <= 10) $display("a volume mode write not expected"); end
        else begin
            logic [11:0] m;
            m = mq.pop_front();
            if ({mt_addr, mt_mode} !== m) begin
                nerr = nerr + 1;
                if (nerr <= 10) $display("volume mode write %0d: %0d %0d, expected %0d %0d", nmt, mt_addr, mt_mode, m[11:2], m[1:0]);
            end
        end
        nmt = nmt + 1;
    end
    always @(posedge clk) begin
        if (!rst && out_valid && out_ready) begin
            int r;
            logic [31:0] w;
            idle <= 0;
            last_cycle = cycle;
            if (e_k == 0) begin
                r = $fscanf(fd_out, "%h %h", e_tag, e_n);
                if (r != 2) begin
                    nerr = nerr + 1;
                    if (nerr <= 10) $display("output word: the executor has no more (token %0d)", nout);
                    e_n = 1;
                end else if (!out_first || int'(out_tag) != e_tag) begin
                    nerr = nerr + 1;
                    if (nerr <= 10) $display("token %0d: first %0d tag %0d, the executor's tag %0d", nout, out_first, out_tag, e_tag);
                end
            end
            r = $fscanf(fd_out, "%h", w);
            // a header: the state its triangles take (vr2_state.sv: a new snapshot index when what the drawing reads
            // changes, counting down from 4,095)
            if (e_tag == 1 && e_k <= 4) begin
                hw[e_k] = w;
                if (e_k == 4) begin
                    logic [78:0] k;
                    k = {hw[0][2:0], hw[1][7:2], hw[2][31:26], hw[3], hw[1][3] ? hw[4] : 32'd0};
                    if (!h_have || k != h_key) begin
                        h_idx = h_next;
                        if (h_next != 16'd2048) h_next = h_next - 16'd1;
                    end
                    h_key = k; h_have = 1'b1;
                end
            end
            // a volume header of the opaque list: the volumes' numbering (vr2_to_setup.sv), its mode write
            if (e_tag == 2 && e_k <= 2) begin
                mvw[e_k] = w;
                if (e_k == 2 && mvw[0][2:0] == 3'd1) begin
                    if (v_have && (v_mode == 3'd1 || v_mode == 3'd2)) v_num = v_num + 10'd1;
                    v_mode = mvw[2][31:29]; v_open = !mvw[1][6] && mvw[2][31:29] != 3'd0; v_have = 1'b1;
                    mq.push_back({v_num, (v_mode == 3'd1) ? 2'd1 : (v_mode == 3'd2) ? 2'd2 : 2'd0});
                end
            end
            // a volume triangle: per corner x, y, {0, 0}, 1/w, 0, 0, 0, 0 with the volume's {open, number}
            if (e_tag == 7 && e_k >= 1 && e_k <= 9) begin
                vc[(e_k - 1) % 3] = w;
                if (e_k % 3 == 0) begin
                    logic [29:0] sv;
                    sv = {1'b0, 1'b1, v_open, v_num, 1'b0, h_idx};
                    vq.push_back({sv, vc[0]}); vq.push_back({sv, vc[1]}); vq.push_back({sv, 32'd0});
                    vq.push_back({sv, vc[2]}); vq.push_back({sv, 32'd0}); vq.push_back({sv, 32'd0});
                    vq.push_back({sv, 32'd0}); vq.push_back({sv, 32'd0});
                end
            end
            if (e_tag == 6 && e_k >= 1 && e_k <= 24) begin
                corner[(e_k - 1) % 8] = w;
                if (e_k % 8 == 0) begin
                    logic [29:0] sd;
                    sd = {hw[1][2], 12'd0, hw[1][3], h_idx};
                    vq.push_back({sd, corner[0]}); vq.push_back({sd, corner[1]});
                    vq.push_back({sd, corner[7][7:0], 24'd0});
                    vq.push_back({sd, corner[2]});
                    vq.push_back({sd, hw[3][20] ? corner[5][31:24] : 8'hFF, corner[5][7:0], corner[5][15:8], corner[5][23:16]});
                    vq.push_back({sd, corner[3]}); vq.push_back({sd, corner[4]});
                    vq.push_back({sd, 8'd0, corner[6][7:0], corner[6][15:8], corner[6][23:16]});   // the offset 0 b g r
                end
            end
            if (out_word !== w) begin
                nerr = nerr + 1;
                if (nerr <= 10) $display("token %0d (tag %0d) word %0d: %08x, the executor's %08x", nout, e_tag, e_k, out_word, w);
            end
            e_k = e_k + 1;
            if (e_k == e_n) begin e_k = 0; nout = nout + 1; end
        end else if (!rst && !busy && !start && cycle > first_cycle + 10) begin
            idle <= idle + 1;
            ld_start_b <= idle == 100;          // the loader's second phase (PV18): the drawing's registers, palette, background
            if (idle == 5000) begin
                int r;
                if (!ld_done_b) begin nerr = nerr + 1; $display("the loader's second phase did not end"); end
                r = $fscanf(fd_out, "%h %h", e_tag, e_n);
                if (r == 2) begin nerr = nerr + 1; $display("the executor has more after %0d tokens", nout); end
                check_loader();
                if (vq.size() != 0) begin nerr = nerr + 1; $display("%0d setup words never came", vq.size()); end
                if (!fe_idle) begin nerr = nerr + 1; $display("not idle at the end"); end
                if (nwr % 32 != 0) begin nerr = nerr + 1; $display("%0d snapshot beats, not whole snapshots", nwr); end
                if (mq.size() != 0) begin nerr = nerr + 1; $display("%0d volume mode writes missing", mq.size()); end
                $display("%s: %0d beats from memory, %0d tokens out, %0d setup words, %0d snapshots, %0d clocks, %0d errors: %s",
                         prefix, nb, nout, nvw, nwr / 32, last_cycle - first_cycle, nerr, nerr == 0 ? "PASS" : "FAIL");
                $finish;
            end
        end
    end
endmodule
