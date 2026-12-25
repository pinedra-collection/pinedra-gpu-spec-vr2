// tb_own_vwidth.sv - Bench of the analog video clock's width sequence (doc/FRAMEWORK_INTERFACE.md section 8.1):
// fpga/own/vid_width.sv against a stand-in of the PLL Reconfig block and a fractional PLL whose multiplier M.K it
// sets. The block's wait is up while the PLL has no lock, as Intel's block's is; the PLL locks by itself after a start
// three times of four, otherwise only after its reset, and one reset in eight it does not hear.
//
// Checked: every width of the bench's choices ends with the PLL at M.K = 800 / (100 - w) and w_now at the width,
// K never 0 and never outside 0.05 to 0.95 but as 1 (widths 0 and 20: M whole; width 11: 8.989 written as 9);
// the block's first write of a sequence is its way of working; a width over 20 counts as 20; the block's reset
// brings the width again; the PLL is reset only when it has stood without lock for TRY clocks with the block the
// sequence's, never before the block's writes to it are done, and never when it locks by itself.
`timescale 1ps/1ps
module tb_own_vwidth;
    logic mclk = 0;
    always #10000 mclk = ~mclk;                       // 50 MHz: the block's

    int errors = 0;
    task automatic err(input string s);
        errors++;
        if (errors < 30) $display("ERROR %0t: %s", $time, s);
    endtask

    // ---------------------------------------------------------------- the PLL Reconfig block and the PLL
    logic        m_reset = 1, m_write, m_wait;
    logic [5:0]  m_addr;
    logic [31:0] m_data;
    int          n_starts = 0, n_stuck = 0, n_deaf = 0, n_prst = 0, n_early = 0;
    int          wr_left = 0, lk_left = 0;
    logic        stuck = 0, deaf = 0, locked = 0, unlocked = 0;
    longint      mk = 64'd8 << 32, m_next = 8, k_next = 0;
    logic [31:0] mode_w = '1;
    logic        p_rst, p_rst_d = 0;
    always @(posedge mclk) begin
        p_rst_d <= p_rst;
        if (m_reset) wr_left <= 0;
        else if (wr_left != 0) begin
            wr_left <= wr_left - 1;
            if (wr_left == 1) begin mk <= (m_next << 32) | k_next; lk_left <= 250; end
        end else if (m_write && !m_wait) begin
            case (m_addr)
                6'd0: mode_w <= m_data;
                6'd4: begin
                    if (m_data[16]) err("block: M bypassed");
                    if (m_data[15:8] != m_data[7:0] + {7'd0, m_data[17]}) err("block: M's high and low counts not its halves");
                    m_next <= longint'(m_data[15:8]) + longint'(m_data[7:0]);
                end
                6'd7: k_next <= longint'(m_data);
                6'd2: begin
                    if (mode_w != 32'd0) err("block: started without its way of working written first");
                    wr_left <= 20; unlocked <= 1; n_starts <= n_starts + 1;
                    if ($urandom_range(0, 3) == 0) begin stuck <= 1; n_stuck <= n_stuck + 1; end
                    if ($urandom_range(0, 7) == 0) begin deaf <= 1; n_deaf <= n_deaf + 1; end
                end
                default: err($sformatf("block: a write to address %0d", m_addr));
            endcase
        end
        if (lk_left != 0 && !p_rst) begin
            lk_left <= lk_left - 1;
            if (lk_left == 1 && !stuck) unlocked <= 0;
        end
        if (p_rst && !p_rst_d) begin
            n_prst <= n_prst + 1;
            if (wr_left != 0) err("the PLL's reset before the block's writes to it were done");
            if (!stuck) begin n_early <= n_early + 1; err("the PLL reset though it locks by itself"); end
            if (deaf) deaf <= 0;
            else begin stuck <= 0; unlocked <= 1; lk_left <= 100; end
        end
        locked <= !unlocked;
    end
    assign m_wait = wr_left != 0 || m_reset || !locked;

    // ---------------------------------------------------------------- the sequence
    logic [4:0] w_code = 0, w_now;
    logic       req;
    vid_width #(.TRY(1024)) dut (.mclk, .mrst(m_reset), .w_code, .req, .gnt(req), .m_write, .m_addr, .m_data, .m_wait,
                                 .p_rst, .w_now);

    task automatic wait_idle();
        int n = 0;
        repeat (40) @(posedge mclk);                 // (a new width is taken after 16 clocks of standing still)
        while (!(dut.ws == 3'd0 && !req) && n < 200000) begin @(posedge mclk); n++; end
        if (n >= 200000) err("the sequence did not end");
        repeat (20) @(posedge mclk);
    endtask
    // M.K as the unit may write it: K never 0 nor below 0.05 (K 1 then), never above 0.95 (the next M with K 1 then)
    function automatic longint legal(input longint x);
        if ((x & 64'hFFFFFFFF) < 64'h0CCCCCCD) return (x & ~64'hFFFFFFFF) | 64'd1;
        if ((x & 64'hFFFFFFFF) > 64'hF3333333) return ((x & ~64'hFFFFFFFF) + (64'd1 << 32)) | 64'd1;
        return x;
    endfunction
    task automatic check(input int w);
        if (mk != legal((longint'(800) << 32) / longint'(100 - w))) err($sformatf("width %0d: M.K %x", w, mk));
        if (mk[31:0] == 32'd0) err($sformatf("width %0d: K is 0", w));
        if (w_now != 5'(w)) err($sformatf("width %0d: w_now %0d", w, w_now));
        if (!locked) err($sformatf("width %0d: the sequence ended without the PLL's lock", w));
    endtask

    int widths [13] = '{10, 20, 5, 0, 13, 13, 1, 19, 7, 20, 3, 11, 0};   // (0 and 20: K would be 0; 11: 0.989)
    initial begin
        repeat (20) @(posedge mclk);
        m_reset = 0;
        wait_idle(); check(0);                       // the sequence after the block's reset
        foreach (widths[i]) begin
            w_code = 5'(widths[i]);
            wait_idle(); check(widths[i]);
        end
        w_code = 5'd27; wait_idle(); check(20);      // more than 20: 20
        w_code = 5'd8;  wait_idle(); check(8);
        m_reset = 1; repeat (10) @(posedge mclk); m_reset = 0;
        wait_idle(); check(8);
        $display("tb_own_vwidth: %0d starts (%0d without lock, %0d resets not heard), %0d resets of the PLL, %0d errors",
                 n_starts, n_stuck, n_deaf, n_prst, errors);
        // starts: the block's reset, the twelve widths that change (13 twice), 20 for 27, 8, the block's reset
        if (errors == 0 && n_starts == 16 && n_prst >= n_stuck) $display("PASS");
        else begin $display("FAIL"); $fatal(1); end
        $finish;
    end
endmodule
