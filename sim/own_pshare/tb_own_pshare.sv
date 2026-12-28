// tb_own_pshare.sv - Bench of the second PLL Reconfig block's turns (doc/VR2_RTL.md section 26): fpga/own/pll_share.sv
// with the two sequences that share the block, vid_width.sv and gpu_clk.sv, wired as pinedra_top.sv wires them,
// against a stand-in of the block and of the two fractional PLLs. The block's wait is up while the PLL it is wired to
// has no lock, at rest too, as Intel's block's is; it is wired to the core's PLL while the block is gpu_clk's and to
// the video PLL otherwise. A PLL locks LK clocks after a start or after its reset, unless the bench has made it
// "stuck" (no lock until a reset) or "deaf" (it does not hear its next reset).
//
// Checked: after the block's reset both sequences end with the width and the clock asked for, the core's clock
// let through and the core let go, whatever the video PLL does: locked from the beginning; without lock from the
// beginning (the load that never came up); the same and deaf to the first reset; losing its lock while the block
// is nobody's, before a clock change and before a width change; and the core's PLL without lock from the
// beginning. pll_share resets the video PLL only when a request has waited TRY clocks on a block that is nobody's,
// never when the PLLs lock by themselves, and never while a sequence has the block. No K of 0 is written.
// With +nowd the watchdog's reset is cut off: the bench then expects the start to hang, as it did before.
`timescale 1ps/1ps
module tb_own_pshare;
    localparam int TRY = 3000, LK = 250;
    logic mclk = 0;
    always #10000 mclk = ~mclk;                       // 50 MHz: the block's

    int errors = 0;
    task automatic err(input string s);
        errors++;
        if (errors < 30) $display("ERROR %0t: %s", $time, s);
    endtask
    bit nowd;
    initial nowd = $test$plusargs("nowd");

    // ---------------------------------------------------------------- the three units and the top level's wiring
    logic        m2_reset = 1;
    logic [4:0]  w_code = 5'd0, w_now;
    logic [2:0]  c_code = 3'd3, c_now;
    logic        wc_req, wc_write, gc_req, gc_write, own_v, own_g, b_wait, v_arst, g_arst, s_vrst, hold, ena;
    logic [5:0]  wc_addr, gc_addr;
    logic [31:0] wc_data, gc_data;
    wire         b_write = own_g ? gc_write : own_v && wc_write;
    wire  [5:0]  b_addr  = own_g ? gc_addr  : wc_addr;
    wire  [31:0] b_data  = own_g ? gc_data  : wc_data;
    wire         v_prst  = v_arst | (s_vrst & ~nowd);
    pll_share #(.TRY(TRY)) u_s (.clk(mclk), .rst(m2_reset), .v_req(wc_req), .g_req(gc_req), .b_wait, .own_v, .own_g,
        .v_rst(s_vrst));
    vid_width #(.TRY(TRY)) u_w (.mclk, .mrst(m2_reset), .w_code, .req(wc_req), .gnt(own_v), .m_write(wc_write),
        .m_addr(wc_addr), .m_data(wc_data), .m_wait(b_wait), .p_rst(v_arst), .w_now);
    gpu_clk #(.ARST(200), .DWELL(200), .TRY(TRY)) u_g (.mclk, .mrst(m2_reset), .c_code, .quiet(1'b1), .hold, .ena,
        .req(gc_req), .gnt(own_g), .m_write(gc_write), .m_addr(gc_addr), .m_data(gc_data), .m_wait(b_wait),
        .p_rst(g_arst), .c_now);

    // ---------------------------------------------------------------- the block and the two PLLs
    logic        v_lock = 0, g_lock = 0, v_stuck = 0, g_stuck = 0, v_deaf = 0;
    int          v_lk = 0, g_lk = 0, busy = 0, init = 0;
    logic        tgt_g = 0;                           // the PLL of the start under way
    longint      v_mk = 64'd8 << 32, g_mk = 64'd8 << 32, m_next = 8, k_next = 1;
    logic [31:0] mode_w = '1;
    logic [2:0]  lk_s = 3'b000;                       // the lock the block sees, through its three flip-flops
    logic        v_prst_d = 0, g_arst_d = 0;
    int          n_starts = 0, n_srst = 0, n_vrst = 0, n_grst = 0;
    // what the bench asks of the PLLs (taken in the model's clock)
    logic        set_v_lock = 0, set_v_dead = 0, set_v_deaf = 0, set_g_lock = 0, set_g_dead = 0;
    assign b_wait = m2_reset | (init != 0) | (busy != 0) | !lk_s[2];
    always @(posedge mclk) begin
        lk_s <= m2_reset ? 3'b000 : {lk_s[1:0], own_g ? g_lock : v_lock};
        v_prst_d <= v_prst; g_arst_d <= g_arst;
        if (m2_reset) begin init <= 30; busy <= 0; mode_w <= '1; end
        else if (init != 0) init <= init - 1;
        else if (busy != 0) begin
            busy <= busy - 1;
            if (busy == 1) begin                      // the start's writes to the PLL are done: it locks anew
                if (tgt_g) begin g_mk <= (m_next << 32) | k_next; g_lk <= LK; end
                else       begin v_mk <= (m_next << 32) | k_next; v_lk <= LK; end
            end
        end else if (b_write && !b_wait) begin
            if (s_vrst) err("block: a write while pll_share resets the video PLL");
            case (b_addr)
                6'd0: mode_w <= b_data;
                6'd4: m_next <= longint'(b_data[15:8]) + longint'(b_data[7:0]);
                6'd7: begin
                    if (b_data == 32'd0) err("block: a K of 0 written");
                    k_next <= longint'(b_data);
                end
                6'd2: begin
                    if (mode_w != 32'd0) err("block: started without its way of working written first");
                    busy <= 20; tgt_g <= own_g; n_starts <= n_starts + 1;
                    if (own_g) g_lock <= 0; else v_lock <= 0;     // the PLL's lock falls with the start
                end
                default: err($sformatf("block: a write to address %0d", b_addr));
            endcase
        end
        // the video PLL
        if (v_lk != 0 && !v_prst) begin v_lk <= v_lk - 1; if (v_lk == 1 && !v_stuck) v_lock <= 1; end
        if (v_prst && !v_prst_d) begin
            n_vrst <= n_vrst + 1;
            if (v_deaf) v_deaf <= 0;
            else begin v_stuck <= 0; v_lock <= 0; v_lk <= LK; end
        end
        // the core's PLL
        if (g_lk != 0 && !g_arst) begin g_lk <= g_lk - 1; if (g_lk == 1 && !g_stuck) g_lock <= 1; end
        if (g_arst && !g_arst_d) begin n_grst <= n_grst + 1; g_stuck <= 0; g_lock <= 0; g_lk <= LK; end
        // the bench's wishes
        if (set_v_lock) begin v_lock <= 1; v_stuck <= 0; v_lk <= 0; end
        if (set_v_dead) begin v_lock <= 0; v_stuck <= 1; v_lk <= 0; end
        if (set_v_deaf) v_deaf <= 1;
        if (set_g_lock) begin g_lock <= 1; g_stuck <= 0; g_lk <= 0; end
        if (set_g_dead) begin g_lock <= 0; g_stuck <= 1; g_lk <= 0; end
    end

    // pll_share's reset: counted, never while a sequence has the block, and only after TRY clocks of a request
    // waiting on a block that is nobody's
    int   waited = 0;
    logic s_vrst_d = 0;
    always @(posedge mclk) begin
        s_vrst_d <= s_vrst;
        if (!own_v && !own_g && (wc_req || gc_req) && b_wait && !m2_reset) waited <= waited + 1;
        else if (!s_vrst) waited <= 0;
        if (s_vrst && !s_vrst_d) begin
            n_srst <= n_srst + 1;
            if (waited < TRY - 2) err($sformatf("pll_share: the video PLL reset after %0d clocks of waiting, not %0d", waited, TRY));
            waited <= 0;
        end
        if (s_vrst && (own_v || own_g)) err("pll_share: the video PLL reset while a sequence has the block");
    end

    // M.K as a unit may write it: K never 0 nor below 0.05 (K 1 then), never above 0.95 (the next M with K 1 then)
    function automatic longint legal(input longint x);
        if ((x & 64'hFFFFFFFF) < 64'h0CCCCCCD) return (x & ~64'hFFFFFFFF) | 64'd1;
        if ((x & 64'hFFFFFFFF) > 64'hF3333333) return ((x & ~64'hFFFFFFFF) + (64'd1 << 32)) | 64'd1;
        return x;
    endfunction

    // ---------------------------------------------------------------- the runs
    task automatic v_ok();   @(negedge mclk) set_v_lock = 1; @(negedge mclk) set_v_lock = 0; endtask
    task automatic v_dead(); @(negedge mclk) set_v_dead = 1; @(negedge mclk) set_v_dead = 0; endtask
    task automatic v_hard(); @(negedge mclk) set_v_deaf = 1; @(negedge mclk) set_v_deaf = 0; endtask
    task automatic g_ok();   @(negedge mclk) set_g_lock = 1; @(negedge mclk) set_g_lock = 0; endtask
    task automatic g_dead(); @(negedge mclk) set_g_dead = 1; @(negedge mclk) set_g_dead = 0; endtask
    // both sequences at rest: 1 when they came to it within the time
    task automatic rest(output bit ok);
        int n = 0;
        repeat (60) @(posedge mclk);                  // (a new width or code is taken after 16 clocks of standing still)
        while (!(u_w.ws == 3'd0 && !wc_req && u_g.gs == 3'd0 && !gc_req && !hold) && n < 40 * TRY) begin
            @(posedge mclk); n++;
        end
        ok = n < 40 * TRY;
        repeat (20) @(posedge mclk);
    endtask
    task automatic check(input string what);
        bit ok;
        rest(ok);
        if (!ok) begin err({what, ": the sequences did not come to rest"}); return; end
        if (w_now != w_code) err($sformatf("%s: w_now %0d, asked %0d", what, w_now, w_code));
        if (c_now != c_code) err($sformatf("%s: c_now %0d, asked %0d", what, c_now, c_code));
        if (v_mk != legal((longint'(800) << 32) / longint'(100 - int'(w_code)))) err($sformatf("%s: the video PLL's M.K %x", what, v_mk));
        if (g_mk != legal((longint'(96) << 32) / longint'(12 - int'(c_code)))) err($sformatf("%s: the core PLL's M.K %x", what, g_mk));
        if (!v_lock || !g_lock) err({what, ": at rest without both locks"});
        if (!ena || hold) err({what, ": the core's clock not let through, or the core still held"});
    endtask
    // the FPGA's configuration: the block's reset, the PLLs as the bench wants them
    task automatic boot(input bit vd, input bit gd);
        @(negedge mclk) m2_reset = 1;
        if (vd) v_dead(); else v_ok();
        if (gd) g_dead(); else g_ok();
        repeat (20) @(posedge mclk);
        @(negedge mclk) m2_reset = 0;
    endtask

    initial begin
        bit ok;
        int was;
        if (nowd) begin
            // the start as it was: the video PLL without lock behind configuration, nobody resets it
            boot(1, 0);
            rest(ok);
            if (ok) err("without the watchdog the start came to rest all the same");
            if (ena || !hold || !gc_req || !wc_req || own_v || own_g || u_g.gs != 3'd3)
                err("without the watchdog: not the state expected (both asking, nobody's, the core's clock stopped)");
            $display("tb_own_pshare +nowd: the start hangs with both sequences asking and the core's clock stopped, %0d errors", errors);
            if (errors == 0) $display("PASS"); else begin $display("FAIL"); $fatal(1); end
            $finish;
        end
        // 1. both PLLs locked behind configuration: no reset from pll_share, here and in the changes after it
        boot(0, 0); check("locked from the beginning");
        w_code = 5'd10; check("width 10");
        c_code = 3'd0;  check("code 0");
        w_code = 5'd11; c_code = 3'd2; check("width 11 and code 2 at once");
        w_code = 5'd0;  c_code = 3'd3; check("width 0 and code 3 at once");
        if (n_srst != 0) err($sformatf("pll_share reset the video PLL %0d times though it locked by itself", n_srst));
        // 2. the video PLL without lock behind configuration: the load that never came up
        boot(1, 0); check("the video PLL without lock from the beginning");
        if (n_srst != 1) err($sformatf("the video PLL without lock from the beginning: %0d resets from pll_share, not 1", n_srst));
        // 3. the same, and deaf to the first reset: again after TRY more
        was = n_srst;
        boot(1, 0); v_hard(); check("without lock and deaf to the first reset");
        if (n_srst != was + 2) err($sformatf("deaf to the first reset: %0d resets from pll_share, not 2", n_srst - was));
        // 4. the video PLL loses its lock while the block is nobody's, then a clock change
        was = n_srst;
        v_dead(); repeat (500) @(posedge mclk);
        c_code = 3'd1; check("the lock lost at rest, then a clock change");
        if (n_srst != was + 1) err($sformatf("lock lost, clock change: %0d resets from pll_share, not 1", n_srst - was));
        // 5. the same, then a width change
        was = n_srst;
        v_dead(); repeat (500) @(posedge mclk);
        w_code = 5'd20; check("the lock lost at rest, then a width change");
        if (n_srst != was + 1) err($sformatf("lock lost, width change: %0d resets from pll_share, not 1", n_srst - was));
        // 6. the core's PLL without lock behind configuration: gpu_clk's own watchdog, none of pll_share's
        was = n_srst;
        boot(0, 1); check("the core's PLL without lock from the beginning");
        if (n_srst != was) err("the core's PLL without lock: pll_share reset the video PLL");
        $display("tb_own_pshare: %0d starts, %0d resets of the video PLL (%0d of them pll_share's), %0d of the core's PLL, %0d errors",
                 n_starts, n_vrst, n_srst, n_grst, errors);
        // starts: two behind each of the four configurations, and eight changes
        if (errors == 0 && n_srst == 5 && n_starts == 16) $display("PASS");
        else begin $display("FAIL"); $fatal(1); end
        $finish;
    end
endmodule
