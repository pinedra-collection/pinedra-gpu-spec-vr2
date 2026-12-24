// gpu_clk.sv - The VR2 core's clock set from the OSD (doc/FRAMEWORK_INTERFACE.md section 8.2)
//
// The core runs on a PLL of its own (ip/gpu_pll_u.v: fractional from 50 MHz, M 8, the VCO's post-divider 2, C0 4: 100
// MHz as compiled), reconfigured through the PLL Reconfig block the HDMI and video clocks use (pinedra_top.sv shares
// it). A code c of 0 to 3 gives the multiplier M.K = 96 / (12 - c): the clock 1,200 / (12 - c) MHz, 100, 109.1, 120 or
// 133.3 (the VCO 800 to 1,067 MHz; c = 4, 150 MHz, hung the core on the device: left out). Only M and K are written, as vid_width.sv does: the block's C counter
// numbers go through lookup cells the fitter fills for the one PLL it sees on the block, wrong for this one when three
// share it (a first form wrote C0 and left the clock at 100 MHz, 2026-12-08); M's and K's addresses are fixed. 100 MHz
// is the clock the core is analysed for; the others are not (doc/VR2_RTL.md section 9).
//
// A change is one sequence: hold (the wish to stop the core: its memory port's guard cuts it off, finishes what is
// under way and holds its reset), then, once `quiet` says the port has nothing under way, the clock stopped at its
// clock control block (ena low: its enable is taken on the clock's falling edge, so the clock stops without a
// glitch), the block requested, and M.K written (address 0, data 0: the block's way of working; address 4: M's high
// and low counts and the odd bit; address 7: K; address 2: the start), each write held until the block's wait signal is low, the
// block's wait after the start until the PLL has locked again; then the clock started again, and after 64 clocks of
// its the hold let go (the guard releases the core HOLD clocks later). After the block's reset the PLL may have its
// compiled settings again: the code is written once more (as vid_width.sv does).
//
// The PLL's reset (p_rst). Intel asks for it after every reconfiguration of a fractional PLL, to begin the locking
// anew (AN 661); without it the PLL now and then does not lock, the block's wait never falls, and the block stays ours for
// good: no HDMI mode, no core (the load that does not come up, doc/VR2_RTL.md section 16). So: ARST clocks behind the
// start the PLL is reset (the core's clock is stopped then anyway), and the sequence ends when the block's wait has
// been low for DWELL clocks running. And whenever the block makes us wait for TRY clocks while it is ours, the PLL is
// reset again (a reset takes 1,024 of the PLL's reference clocks; TRY is far more). A core that does not come to rest
// within TRY clocks (its clock may not run) is stopped all the same. The block's reset in the middle of a sequence
// leaves the core held and its clock as it is: the sequence begins again from there.
//
// All in mclk, the block's clock (the board's 50 MHz); c_code and quiet may come from any clock (c_code is taken once
// it has held for 16 clocks, quiet through two flip-flops).

module gpu_clk #(
    parameter int ARST  = 4096,                  // clocks from the start to the PLL's reset
    parameter int DWELL = 4096,                  // clocks the block's wait has to stay low
    parameter int TRY   = 1 << 20                // clocks of waiting before the PLL is reset again
) (
    input  logic        mclk,
    input  logic        mrst,                    // the block's reset
    input  logic [2:0]  c_code,                  // any clock: 0 .. 3 (more: 0)
    input  logic        quiet,                   // any clock: the core is cut off and its port has nothing under way
    output logic        hold,                    // the wish to stop the core
    output logic        ena,                     // its clock runs
    output logic        req,
    input  logic        gnt,
    output logic        m_write,
    output logic [5:0]  m_addr,
    output logic [31:0] m_data,
    input  logic        m_wait,
    output logic        p_rst,                   // the PLL's reset
    output logic [2:0]  c_now                    // the code the PLL has
`ifdef PND_DBG_START
    , output logic [3:0] dbg                    // a test build: the PLL was reset for want of its lock (stays), the
                                                 // sequence's state
`endif
);
    // the code asked for, once it has stood still
    logic [2:0] c_s1, c_s2, c_held;
    logic [3:0] c_age;
    always_ff @(posedge mclk) begin
        c_s1 <= c_code; c_s2 <= c_s1;
        if (c_s2 != c_held) begin
            if (c_age == 4'd15) begin c_held <= c_s2; c_age <= 4'd0; end
            else c_age <= c_age + 4'd1;
        end else c_age <= 4'd0;
    end
    wire [2:0] c_lim = (c_held > 3'd3) ? 3'd0 : c_held;
    logic [1:0] q_s;
    always_ff @(posedge mclk) q_s <= {q_s[0], quiet};

    // M.K for a code: 96 x 2^32 / (12 - c), [39:32] M, [31:0] K
    function automatic logic [39:0] mk(input int c);
        logic [63:0] x;
        x = (64'd96 << 32) / 64'(12 - c);
        // K is kept off 0 and out of the ends of its range, as MiSTer's main does for the HDMI PLL: the PLL's
        // fraction counts from 1 (0 is not among the values Intel's PLL takes: doc/VR2_RTL.md section 26), and AN 661
        // asks for 0.05 to 0.95. Below 0.05 the multiplier is M with K 1, above 0.95 it is M + 1 with K 1.
        if (x[31:0] < 32'h0CCCCCCD) x[31:0] = 32'd1;
        else if (x[31:0] > 32'hF3333333) begin x[39:32] = x[39:32] + 8'd1; x[31:0] = 32'd1; end
        return x[39:0];
    endfunction
    logic [39:0] tbl [4];
    genvar gi;                                   // (Quartus 17: not declared in the loop)
    generate for (gi = 0; gi < 4; gi = gi + 1) begin : g_t
        assign tbl[gi] = mk(gi);
    end endgenerate

    typedef enum logic [2:0] { G_IDLE, G_QUIET, G_STOP, G_REQ, G_WR, G_GAP, G_LOCK, G_RUN } gs_t;
    gs_t        gs;
    logic [1:0] k;                               // the write of the sequence: mode, M, K, start
    logic [5:0] gap;
    logic [2:0] c_go;                            // the code being written
    logic       stale;                           // the PLL's settings are not c_now's (after the block's reset)
    wire  [39:0] e = tbl[c_go[1:0]];
    wire  [7:0]  m = e[39:32];

    localparam int TB = $clog2(TRY + 1), DB = $clog2((ARST > DWELL ? ARST : DWELL) + 1);
    logic [TB-1:0] wn;                           // clocks waited
    logic [DB-1:0] dn;                           // clocks behind the start; clocks of the block's wait low
    logic          arst_q;                       // the reset behind the start has been given
    logic [5:0]    pr;                           // clocks of the PLL's reset left
`ifdef PND_DBG_START
    logic dbg_try = 1'b0;
    always_ff @(posedge mclk) if (gnt && m_wait && gs != G_QUIET && wn == TB'(TRY - 1)) dbg_try <= 1'b1;
    assign dbg = {dbg_try, gs};
`endif

    always_ff @(posedge mclk) begin
        if (pr != 6'd0) pr <= pr - 6'd1;
        p_rst <= pr != 6'd0;
        // the block ours and making us wait: after TRY clocks the PLL has not locked and is reset
        if (gnt && m_wait && gs != G_QUIET) begin
            wn <= wn + 1'b1;
            if (wn == TB'(TRY - 1)) begin pr <= 6'd63; wn <= '0; end
        end else if (gs != G_QUIET) wn <= '0;

        case (gs)
            G_IDLE: if (c_lim != c_now || stale) begin
                hold <= 1'b1; c_go <= c_lim; k <= 2'd0; wn <= '0;
                gs <= G_QUIET;
            end
            G_QUIET: begin                           // the core cut off, its port still (or its clock not running)
                wn <= wn + 1'b1;
                if (q_s[1] || wn == TB'(TRY - 1)) begin
                    ena <= 1'b0; gap <= 6'd0; wn <= '0;
                    gs <= G_STOP;
                end
            end
            G_STOP: begin                            // the enable taken (16 clocks: the core's clock falls 32 times at least)
                gap <= gap + 6'd1;
                if (gap == 6'd15) begin req <= 1'b1; gs <= G_REQ; end
            end
            G_REQ: if (gnt && !m_wait) gs <= G_WR;
            G_WR: begin
                m_write <= 1'b1;
                case (k)
                    2'd0: begin m_addr <= 6'd0; m_data <= 32'd0; end
                    // M as a high and a low count, the high one the longer when M is odd ([17] odd, [16] bypass)
                    2'd1: begin
                        m_addr <= 6'd4;
                        m_data <= {14'd0, m[0], 1'b0, 8'({1'b0, m[7:1]} + {7'd0, m[0]}), {1'b0, m[7:1]}};
                    end
                    2'd2: begin m_addr <= 6'd7; m_data <= e[31:0]; end
                    default: begin m_addr <= 6'd2; m_data <= 32'd0; end
                endcase
                if (m_write && !m_wait) begin            // taken
                    m_write <= 1'b0; gap <= 6'd0;
                    gs <= G_GAP;
                end
            end
            G_GAP: begin                                 // the block raises its wait signal behind a start
                gap <= gap + 6'd1;
                if (gap == 6'd7) begin
                    if (k == 2'd3) begin dn <= '0; arst_q <= 1'b0; gs <= G_LOCK; end
                    else begin k <= k + 2'd1; gs <= G_WR; end
                end
            end
            G_LOCK: begin
                if (!arst_q) begin                       // the PLL's reset behind the start
                    dn <= dn + 1'b1;
                    if (dn == DB'(ARST - 1)) begin pr <= 6'd63; arst_q <= 1'b1; dn <= '0; end
                end else if (m_wait || pr != 6'd0 || p_rst) dn <= '0;
                else begin                               // the PLL has locked again, and stays so
                    dn <= dn + 1'b1;
                    if (dn == DB'(DWELL - 1)) begin
                        req <= 1'b0; c_now <= c_go; stale <= 1'b0;
                        ena <= 1'b1; gap <= 6'd0;
                        gs <= G_RUN;
                    end
                end
            end
            default: begin                               // G_RUN: the clock runs again; then the core
                gap <= gap + 6'd1;
                if (gap == 6'd63) begin hold <= 1'b0; gs <= G_IDLE; end
            end
        endcase
        if (mrst) begin                                  // (hold and ena stay: a sequence cut short begins again held)
            gs <= G_IDLE; req <= 1'b0; m_write <= 1'b0; stale <= 1'b1; pr <= 6'd0; wn <= '0;
        end
    end

    initial begin
        gs = G_IDLE; req = 1'b0; m_write = 1'b0; stale = 1'b1; hold = 1'b0; ena = 1'b1; c_now = 3'd0;
        c_held = 3'd0; c_age = 4'd0; k = 2'd0; gap = 6'd0; c_go = 3'd0; m_addr = 6'd0; m_data = 32'd0; q_s = 2'b00;
        wn = '0; dn = '0; arst_q = 1'b0; pr = 6'd0; p_rst = 1'b0;
    end
endmodule
