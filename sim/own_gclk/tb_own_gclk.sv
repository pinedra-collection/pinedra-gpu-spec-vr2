// tb_own_gclk.sv - Bench of the VR2 core's own clock (doc/FRAMEWORK_INTERFACE.md section 8.2): fpga/own/gpu_clk.sv
// against a stand-in of the PLL Reconfig block and a fractional PLL whose multiplier M.K it sets (the clock 50 MHz x M.K /
// 4; its output glitches and it loses lock while it is reprogrammed), behind the clock control block's gate (its enable taken on the falling edge); the core's memory
// port stage (mem_guard.sv) on that clock with a user that bursts at random; the two mailboxes (xmail.sv) between that
// clock and the framework's 100 MHz.
//
// Checked: every code from the bench's choices ends with the PLL at M.K = 96 / (12 - code) and gpu_clk's c_now at the
// code, the clock's period then 10 ns x (12 - code) / 12; the gated clock has no edge while the PLL is reprogrammed and no pulse
// shorter than its half period; the clock is stopped only while the port has nothing under way (no write burst, no
// read beat owed) and the user is held; the guard's own checks of the port (as tb_own_guard.sv's: no beat of the user
// while it is cut off); every mailbox word arrives whole (its two halves each other's complement) and never older than
// one before it; every turn of a flag at the core's side (one every 1,000 clocks or so) is counted at the framework's.
//
// The PLL's reset (2026-12-19, the load that does not come up): the stand-in PLL locks by itself after a start only
// three times of four; otherwise it stays without lock until its reset, and one reset in eight it does not hear. The
// block's wait is up while the PLL has no lock, as Intel's block's is. Checked besides: the reset comes only after the
// block's writes to the PLL are done; every sequence ends all the same; the block's reset in the middle of a sequence
// leaves the clock stopped until the sequence that follows has ended; a core that does not report rest is stopped
// after TRY clocks.
`timescale 1ps/1ps
module tb_own_gclk;
    // ---------------------------------------------------------------- clocks
    logic mclk = 0, clk = 0;
    always #10000 mclk = ~mclk;                       // 50 MHz: the block's
    always #5000  clk = ~clk;                         // 100 MHz: the framework's

    int errors = 0;
    task automatic err(input string s);
        errors++;
        if (errors < 30) $display("ERROR %0t: %s", $time, s);
    endtask

    // ---------------------------------------------------------------- the PLL Reconfig block and the PLL
    logic        m_reset = 1, m_write, m_wait;
    logic [5:0]  m_addr;
    logic [31:0] m_data;
    int          n_starts = 0, n_stuck = 0, n_deaf = 0, n_prst = 0;
    int          wr_left = 0;                         // clocks of the block's writes to the PLL left
    int          lk_left = 0;                         // clocks until the PLL locks
    logic        stuck = 0, deaf = 0;                 // the PLL does not lock by itself; it does not hear the next reset
    longint      mk = 64'd8 << 32, m_next = 8, k_next = 0;   // M.K (32 fraction bits), what the next start takes
    logic        reprog = 0;                          // the PLL is being reprogrammed or reset: glitches, no lock
    logic [31:0] mode_w = '1;
    logic        p_rst, p_rst_d = 0;
    logic        locked = 0;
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
                    wr_left <= 20; reprog <= 1; n_starts <= n_starts + 1;
                    if ($urandom_range(0, 3) == 0) begin stuck <= 1; n_stuck <= n_stuck + 1; end
                    if ($urandom_range(0, 7) == 0) begin deaf <= 1; n_deaf <= n_deaf + 1; end
                end
                default: err($sformatf("block: a write to address %0d", m_addr));
            endcase
        end
        // the PLL: locks lk_left clocks after the writes unless it is stuck; its reset begins the locking anew
        if (lk_left != 0 && !p_rst) begin
            lk_left <= lk_left - 1;
            if (lk_left == 1 && !stuck) reprog <= 0;
        end
        if (p_rst && !p_rst_d) begin
            n_prst <= n_prst + 1;
            if (wr_left != 0) err("the PLL's reset before the block's writes to it were done");
            if (deaf) deaf <= 0;
            else begin stuck <= 0; reprog <= 1; lk_left <= 100; end
        end
    end
    // (Intel's block: its wait is up while the PLL has no lock)
    assign m_wait = wr_left != 0 || m_reset || !locked;

    logic clk_g = 0;
    always begin
        if (reprog) begin
            #($urandom_range(200, 3000)) clk_g = ~clk_g;  // glitches
        end else begin
            #((longint'(40000) << 32) / mk) clk_g = ~clk_g;   // half of 4 / (50 MHz x M.K)
        end
    end
    always @(posedge mclk) locked <= !reprog;

    // the clock control block's gate: its enable taken on the falling edge
    logic ena, en_q = 1;
    always @(negedge clk_g) en_q <= ena;
    wire clk_core = clk_g & en_q;

    // ---------------------------------------------------------------- the sequencer
    logic [2:0] c_code = 0, c_now;
    logic       quiet, hold, req;
    logic       no_quiet = 0;                         // the bench: the core's rest is not reported
    gpu_clk #(.ARST(64), .DWELL(64), .TRY(4096)) dut (.mclk, .mrst(m_reset), .c_code, .quiet(quiet & ~no_quiet),
                 .hold, .ena, .req, .gnt(req), .m_write, .m_addr, .m_data, .m_wait, .p_rst, .c_now);

    // ---------------------------------------------------------------- the port's stage and its user, in clk_core
    localparam int AW = 29, DW = 64;
    logic [2:0] grst_s, stop_s, crst_s;
    always_ff @(posedge clk_core or negedge locked)
        if (!locked) grst_s <= 3'b111; else grst_s <= {grst_s[1:0], 1'b0};
    always_ff @(posedge clk_core) stop_s <= {stop_s[1:0], hold};
    logic          u_rst, u_rd = 0, u_we = 0, u_busy, u_dout_ready;
    logic [AW-1:0] u_addr = 0;
    logic [7:0]    u_bcnt = 0, u_be = 0;
    logic [DW-1:0] u_din = 0, u_dout;
    logic          p_rd, p_we, p_busy, p_dout_ready;
    logic [AW-1:0] p_addr;
    logic [7:0]    p_bcnt, p_be;
    logic [DW-1:0] p_din, p_dout;
    mem_guard #(.AW(AW), .DW(DW)) u_g1 (.clk(clk_core), .rst(grst_s[2]), .stop(stop_s[2]), .u_rst, .quiet,
        .u_rd, .u_we, .u_addr, .u_bcnt, .u_din, .u_be, .u_busy, .u_dout, .u_dout_ready,
        .p_rd, .p_we, .p_addr, .p_bcnt, .p_din, .p_be, .p_busy, .p_dout, .p_dout_ready);
    always_ff @(posedge clk_core) crst_s <= {crst_s[1:0], u_rst | grst_s[2]};
    wire user_rst = crst_s[2];

    // the user: bursts of 1 to 32 beats, a write or a read, at random; nothing while reset (a write burst it is in
    // when its reset comes is left as it is: the stage finishes it)
    int w_left = 0;
    always @(posedge clk_core) begin
        if (user_rst) begin
            u_rd <= 0; u_we <= 0; w_left <= 0;
        end else if (u_rd) begin
            if (!u_busy) u_rd <= 0;
        end else if (u_we) begin
            if (!u_busy) begin
                if (w_left == 1) u_we <= 0;
                w_left <= w_left - 1;
            end
        end else if ($urandom_range(0, 3) == 0) begin
            logic [7:0] n;
            n = 8'($urandom_range(1, 32));
            u_addr <= AW'($urandom);
            u_bcnt <= n;
            u_be <= 8'hFF;
            if ($urandom_range(0, 1) == 0) u_rd <= 1;
            else begin u_we <= 1; w_left <= int'(n); end
        end
    end

    // the port: busy at random, read beats some clocks later
    logic busy_r = 1;
    always @(negedge clk_core) busy_r = $urandom_range(0, 99) < 30;
    assign p_busy = busy_r;
    int            pw_left = 0;
    logic [AW-1:0] rq [$];
    int            rq_t [$];
    int            now = 0;
    logic          pd_valid = 0;
    assign p_dout_ready = pd_valid;
    assign p_dout = 64'd0;
    always @(posedge clk_core) begin
        now <= now + 1;
        if (p_we && !p_busy) begin
            if (pw_left == 0) pw_left <= int'(p_bcnt) - 1;
            else pw_left <= pw_left - 1;
        end
        if (p_rd && !p_busy) begin
            if (pw_left != 0) err("port: a read inside a write burst");
            for (int i = 0; i < int'(p_bcnt); i++) begin rq.push_back(p_addr); rq_t.push_back(now + $urandom_range(3, 14)); end
        end
        pd_valid <= 0;
        if (rq.size() != 0 && rq_t[0] <= now) begin pd_valid <= 1; void'(rq.pop_front()); void'(rq_t.pop_front()); end
        if (u_rst && (p_rd || (p_we && p_be != 0))) err("port: the user's beat while it is cut off");
    end

    // ---------------------------------------------------------------- what must hold at the clock
    longint t_rise = 0, t_fall = 0, n_runt = 0, n_dead = 0;
    always @(posedge clk_core) begin
        if (reprog) begin n_dead++; err("the core's clock rose while its PLL was reprogrammed"); end
        if (!u_rst) ;
        t_rise = $time;
    end
    always @(negedge clk_core) begin
        if (!reprog && t_rise != 0 && ($time - t_rise) < longint'(5000 * 8 / 12) - 10) begin
            n_runt++; err($sformatf("a pulse of %0d ps on the core's clock", $time - t_rise));
        end
        t_fall = $time;
    end
    // the clock stopped: the port quiet then, the user held
    logic ena_q = 1;
    always @(posedge mclk) begin
        ena_q <= ena;
        if (ena_q && !ena) begin
            if (pw_left != 0 || rq.size() != 0) err("the core's clock stopped with its port busy");
            if (!u_rst) err("the core's clock stopped with its user not held");
        end
    end

    // ---------------------------------------------------------------- the mailboxes
    logic [31:0] f_src = 0, f_dst, c_src = 0, c_dst;
    logic        c_flag = 0, f_flag_d = 0;
    logic [15:0] fv = 0, cv = 0;
    always @(posedge clk) begin fv <= fv + 1; f_src <= {~(fv + 16'd1), fv + 16'd1}; end
    int c_wait_n = 0;
    longint n_turns_c = 0, n_turns_f = 0, n_f = 0, n_c = 0;
    always @(posedge clk_core) begin
        cv <= cv + 1; c_src <= {~(cv + 16'd1), cv + 16'd1};
        c_wait_n <= c_wait_n + 1;
        if (c_wait_n == 1000) begin c_wait_n <= $urandom_range(0, 200); c_flag <= !c_flag; n_turns_c++; end
    end
    xmail #(.W(32)) u_to_core (.sclk(clk), .din(f_src), .dclk(clk_core), .dout(f_dst));
    logic [32:0] c_out;
    xmail #(.W(33)) u_from_core (.sclk(clk_core), .din({c_flag, c_src}), .dclk(clk), .dout(c_out));
    logic [15:0] f_last = 0, c_last = 0;
    always @(posedge clk_core) if (f_dst != 32'd0) begin
        if (f_dst[31:16] != ~f_dst[15:0]) err($sformatf("framework -> core: a torn word %08x", f_dst));
        if (f_dst[15:0] != f_last) begin
            if (16'(f_dst[15:0] - f_last) > 16'd32768) err("framework -> core: an older word after a newer one");
            n_f++;
        end
        f_last <= f_dst[15:0];
    end
    always @(posedge clk) if (c_out[31:0] != 32'd0) begin
        if (c_out[31:16] != ~c_out[15:0]) err($sformatf("core -> framework: a torn word %08x", c_out[31:0]));
        if (c_out[15:0] != c_last) begin
            if (16'(c_out[15:0] - c_last) > 16'd32768) err("core -> framework: an older word after a newer one");
            n_c++;
        end
        c_last <= c_out[15:0];
        f_flag_d <= c_out[32];
        if (c_out[32] != f_flag_d) n_turns_f++;
    end

    // ---------------------------------------------------------------- the run
    // M.K as the unit may write it: K never 0 nor below 0.05 (K 1 then), never above 0.95 (the next M with K 1 then)
    function automatic longint legal(input longint x);
        if ((x & 64'hFFFFFFFF) < 64'h0CCCCCCD) return (x & ~64'hFFFFFFFF) | 64'd1;
        if ((x & 64'hFFFFFFFF) > 64'hF3333333) return ((x & ~64'hFFFFFFFF) + (64'd1 << 32)) | 64'd1;
        return x;
    endfunction
    task automatic period_check(input int code);
        longint a, b;
        @(posedge clk_core); a = $time;
        repeat (100) @(posedge clk_core); b = $time;
        if ((b - a) / 100 < longint'(2 * (5000 * (12 - code) / 12)) - 2 || (b - a) / 100 > longint'(2 * (5000 * (12 - code) / 12)) + 2)
            err($sformatf("code %0d: a period of %0d ps, not %0d", code, (b - a) / 100, 2 * (5000 * (12 - code) / 12)));
        if (mk != legal((longint'(96) << 32) / longint'(12 - code))) err($sformatf("code %0d: M.K %x", code, mk));
        if (mk[31:0] == 32'd0) err($sformatf("code %0d: K is 0", code));
        if (c_now != 3'(code)) err($sformatf("code %0d: c_now %0d", code, c_now));
    endtask
    task automatic wait_idle();
        int n = 0;
        repeat (40) @(posedge mclk);                 // (a new code is taken after 16 clocks of standing still)
        while (!(dut.gs == 3'd0 && !hold && !u_rst) && n < 200000) begin @(posedge mclk); n++; end
        if (n >= 200000) err("the sequence did not end");
        repeat (2000) @(posedge mclk);              // the user at work again
    endtask

    int codes [10] = '{3, 1, 2, 0, 3, 3, 1, 2, 3, 0};
    initial begin
        repeat (20) @(posedge mclk);
        m_reset = 0;
        wait_idle();                                 // the sequence after the block's reset (code 0)
        period_check(0);
        foreach (codes[i]) begin
            c_code = 3'(codes[i]);
            wait_idle();
            period_check(codes[i]);
        end
        // invalid codes (7, and 4: 150 MHz, left out) count as 0; the block's reset in the middle of nothing: the code
        // written again
        c_code = 3'd7; wait_idle(); period_check(0);
        c_code = 3'd4; wait_idle(); period_check(0);
        c_code = 3'd2; wait_idle(); period_check(2);
        m_reset = 1; repeat (10) @(posedge mclk); m_reset = 0;
        wait_idle(); period_check(2);
        // the block's reset in the middle of a sequence, while the PLL is without lock: the clock stays stopped (the
        // checks at the clock) and the sequence that follows ends with the code
        repeat (6) begin
            c_code = (c_code == 3'd2) ? 3'd3 : 3'd2;
            while (dut.gs != 3'd6) @(posedge mclk);   // G_LOCK (by number: Verilator 5.032 faults on the name here)
            repeat ($urandom_range(1, 120)) @(posedge mclk);
            m_reset = 1; repeat (10) @(posedge mclk); m_reset = 0;
            wait_idle(); period_check(int'(c_code));
        end
        // a core that does not report rest: stopped after TRY clocks all the same
        no_quiet = 1;
        c_code = 3'd1; wait_idle(); period_check(1);
        no_quiet = 0;
        c_code = 3'd0; wait_idle(); period_check(0);
        repeat (20000) @(posedge clk);
        if (n_turns_f != n_turns_c) err($sformatf("flags turned at the core %0d, counted at the framework %0d", n_turns_c, n_turns_f));
        $display("tb_own_gclk: %0d starts (%0d without lock, %0d resets not heard), %0d resets of the PLL, %0d words to the core, %0d from it, %0d flag turns, %0d errors",
                 n_starts, n_stuck, n_deaf, n_prst, n_f, n_c, n_turns_f, errors);
        // starts: the block's reset, the nine codes that change (one is the same twice), 2 after 7 and 4, the block's
        // reset; six sequences cut short and the six that follow; two more codes
        if (errors == 0 && n_starts == 26 && n_prst >= n_starts - 6 && n_f > 1000 && n_c > 1000 && n_turns_f > 20) $display("PASS");
        else begin $display("FAIL"); $fatal(1); end
        $finish;
    end
endmodule
