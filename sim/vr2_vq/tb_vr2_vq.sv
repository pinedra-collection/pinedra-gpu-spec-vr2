// tb_vr2_vq.sv - vr2_vq_fill: a requester like the texture cache (up to 16 reads out, 8 beats each, in order) asks for
// real lines and VQ lines of four slots, each slot's codebook elsewhere; memory answers in order after a random wait,
// busy at random. Every beat back is checked: a real line's words, a VQ line's eight entries, entry k the codebook's at
// the line's index byte k. +seed=N +n=LINES +virt=PERCENT
`timescale 1ns/1ps
module tb_vr2_vq;
    logic clk = 0, rst = 1;
    always #5 clk = ~clk;
    localparam logic [28:0] VRAM = 29'h0600_0000;           // texture memory (word address)
    logic [28:0] cb_word [4];
    logic        c_rd = 0, c_busy, c_dout_ready, m_rd, m_busy = 0, m_dout_ready = 0;
    logic [28:0] c_addr = 0, m_addr;
    logic [7:0]  c_bcnt = 8, m_bcnt;
    logic [1:0]  c_slot = 0;
    logic [63:0] c_dout, m_dout = 0;
    vr2_vq_fill dut (.clk, .rst, .vram_word(VRAM), .big(1'b0), .cb_word, .c_rd, .c_addr, .c_bcnt, .c_slot, .c_busy, .c_dout,
                     .c_dout_ready, .m_rd, .m_addr, .m_bcnt, .m_busy, .m_dout, .m_dout_ready);
    function automatic logic [63:0] mem(input logic [28:0] a);
        return {a, 3'd5, a ^ 29'h15555555, 3'd3};             // a word from its address
    endfunction
    // memory: in order, after a random wait
    typedef struct { logic [28:0] a; int n; } rd_t;
    rd_t rq [$];
    int wt = 0, bk = 0;
    always @(posedge clk) begin
        m_busy <= ($urandom % 4) == 0;
        m_dout_ready <= 1'b0;
        if (m_rd && !m_busy) rq.push_back('{m_addr, int'(m_bcnt)});
        if (rq.size() != 0) begin
            if (wt > 0) wt <= wt - 1;
            else if (($urandom % 5) != 0) begin
                m_dout <= mem(rq[0].a + 29'(bk)); m_dout_ready <= 1'b1;
                if (bk + 1 == rq[0].n) begin bk <= 0; void'(rq.pop_front()); wt <= $urandom % 30; end
                else bk <= bk + 1;
            end
        end
    end
`ifdef DBG
    always @(posedge clk) if (cyc < 400) begin
        if (m_rd && !m_busy) $display("%0d CMD %07x n %0d tagdin %b", cyc, m_addr, m_bcnt, dut.tg_din);
        if (m_dout_ready) $display("%0d BEAT %016x tag %b v %0d -> cache %0d", cyc, m_dout, dut.tg_dout, dut.tg_v, c_dout_ready);
        if (c_rd && !c_busy) $display("%0d REQ %07x slot %0d", cyc, c_addr, c_slot);
    end
`endif
    // the requester and the checker
    logic [63:0] exp_q [$];
    int out_n = 0, nerr = 0, lines = 0, n = 2000, virt = 70, seed = 1;
    longint cyc = 0;
    always @(posedge clk) cyc <= cyc + 1;
    always @(posedge clk) if (c_dout_ready) begin
        if (exp_q.size() == 0) begin nerr++; if (nerr < 10) $display("ERROR: a beat not asked for"); end
        else begin
            logic [63:0] e;
            e = exp_q.pop_front();
            if (c_dout !== e) begin nerr++; if (nerr < 10) $display("ERROR: beat %0d %016x, expected %016x", out_n, c_dout, e); end
        end
        out_n++;
    end
    initial begin
        int r;
        if ($value$plusargs("seed=%d", seed)) r = $urandom(seed);
        r = $value$plusargs("n=%d", n);
        r = $value$plusargs("virt=%d", virt);
        for (int s = 0; s < 4; s++) cb_word[s] = VRAM + 29'h1000 * s + 29'h37;
        repeat (3) @(posedge clk); #1 rst = 0;
        for (int l = 0; l < n; l++) begin
            logic [28:0] a;
            logic [1:0] s;
            s = 2'($urandom % 4);
            if (($urandom % 100) < virt) begin
                logic [19:0] vl;
                logic [63:0] ix;
                vl = 20'($urandom % 4096);
                a = {1'b1, 5'($urandom), vl, 3'd0};
                ix = mem(VRAM + 29'(vl));
                for (int k = 0; k < 8; k++) exp_q.push_back(mem(cb_word[s] + 29'(ix[8 * k +: 8])));
            end else begin
                a = {29'($urandom % 65536) + 29'h0800_0000} & ~29'd7;
                for (int k = 0; k < 8; k++) exp_q.push_back(mem(a + 29'(k)));
            end
            c_rd = 1; c_addr = a; c_slot = s;
            do @(posedge clk); while (c_busy);
            #1 c_rd = 0;
            if (($urandom % 3) == 0) repeat ($urandom % 4) @(posedge clk);
            #1;
            lines++;
        end
        while (exp_q.size() != 0 && cyc < 2000000) @(posedge clk);
        $display("%0d lines (%0d %% VQ), %0d beats, %0d clocks, %0d errors: %s", lines, virt, out_n, cyc, nerr,
                 (nerr == 0 && exp_q.size() == 0) ? "PASS" : "FAIL");
        $finish;
    end
endmodule
