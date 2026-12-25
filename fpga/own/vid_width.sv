// vid_width.sv - The VR2 core's analog video clock set for the picture's width (doc/VR2_RTL.md R8, option C)
//
// The analog video clock comes from a PLL of its own (ip/vid_pll_u.v: fractional, from 50 MHz, 25 MHz to begin with),
// reconfigured through the HDMI pixel clock's PLL Reconfig block, which the top level shares between the two PLLs
// (pinedra_top.sv). A width of 100 - w percent (w = 0 .. 20) is the clock 25 MHz x 100 / (100 - w): a line's 640 pixels
// take that much less of it. The PLL's counters stay as the generator set them (N bypassed, the VCO's post-divider 2,
// C0 16) but for the multiplier: M.K = 8 x 100 / (100 - w), 8.0 to 10.0 (the VCO 800 to 1,000 MHz).
//
// A width is written as one sequence while the block is ours (req, then gnt until req falls): the block's way of working
// (address 0, data 0: it holds its wait signal up while it works), M (address 4: [7:0] its low count, [15:8] its high
// count, [17] odd), K (address 7), and the start (address 2); each write is held until the block's wait signal is low,
// and the block raises it behind a start until the PLL has locked again. A width that changes, and the block's reset
// (after which the PLL may have its compiled settings again), bring a new sequence. w_now: the width the PLL has.
//
// The PLL's reset (p_rst): whenever the block makes us wait for TRY clocks while it is ours, the PLL has not locked
// and is reset, and again after TRY more (gpu_clk.sv says why; here not behind every start, because the video clock
// is not stopped meanwhile and a reset would cut into it for nothing when the PLL locks by itself, as it mostly does).
//
// All in mclk, the block's clock (the board's 50 MHz); w_code may come from any clock (it stands still for
// thousands of clocks when it changes: it is taken once it has held for 16).

module vid_width #(
    parameter int TRY = 1 << 20                  // clocks of waiting before the PLL is reset
) (
    input  logic        mclk,
    input  logic        mrst,                    // the block's reset
    input  logic [4:0]  w_code,                  // any clock: 100 - w percent, 0 .. 20 (more: 20)
    output logic        req,
    input  logic        gnt,
    output logic        m_write,
    output logic [5:0]  m_addr,
    output logic [31:0] m_data,
    input  logic        m_wait,
    output logic        p_rst,                   // the PLL's reset
    output logic [4:0]  w_now
`ifdef PND_DBG_START
    , output logic [3:0] dbg                    // a test build: the PLL was reset for want of its lock (stays), the
                                                 // sequence's state
`endif
);
    // M.K for a width: 800 x 2^32 / (100 - w), [39:32] M, [31:0] K
    function automatic logic [39:0] mk(input int w);
        logic [63:0] x;
        x = (64'd800 << 32) / 64'(100 - w);
        // K is kept off 0 and out of the ends of its range, as MiSTer's main does for the HDMI PLL: the PLL's
        // fraction counts from 1 (0 is not among the values Intel's PLL takes: doc/VR2_RTL.md section 26), and AN 661
        // asks for 0.05 to 0.95. Below 0.05 the multiplier is M with K 1, above 0.95 it is M + 1 with K 1.
        if (x[31:0] < 32'h0CCCCCCD) x[31:0] = 32'd1;
        else if (x[31:0] > 32'hF3333333) begin x[39:32] = x[39:32] + 8'd1; x[31:0] = 32'd1; end
        return x[39:0];
    endfunction
    logic [39:0] tbl [21];
    genvar gi;                                   // (Quartus 17: not declared in the loop)
    generate for (gi = 0; gi < 21; gi = gi + 1) begin : g_t
        assign tbl[gi] = mk(gi);
    end endgenerate

    // the width asked for, once it has stood still
    logic [4:0] w_s1, w_s2, w_held;
    logic [3:0] w_age;
    always_ff @(posedge mclk) begin
        w_s1 <= w_code; w_s2 <= w_s1;
        if (w_s2 != w_held) begin
            if (w_age == 4'd15) begin w_held <= w_s2; w_age <= 4'd0; end
            else w_age <= w_age + 4'd1;
        end else w_age <= 4'd0;
    end

    typedef enum logic [2:0] { W_IDLE, W_REQ, W_WR, W_GAP, W_LOCK } ws_t;
    ws_t        ws;
    logic [1:0] k;                               // the write of the sequence: mode, M, K, start
    logic [3:0] gap;
    logic [4:0] w_go;                            // the width being written
    logic       stale;                           // the PLL's settings are not w_now's (after the block's reset)
    wire  [4:0] w_lim = (w_held > 5'd20) ? 5'd20 : w_held;
    wire  [39:0] e = tbl[w_go];
    wire  [7:0] m = e[39:32];

    localparam int TB = $clog2(TRY + 1);
    logic [TB-1:0] wn;                           // clocks waited
    logic [5:0]    pr;                           // clocks of the PLL's reset left
`ifdef PND_DBG_START
    logic dbg_try = 1'b0;
    always_ff @(posedge mclk) if (gnt && m_wait && wn == TB'(TRY - 1)) dbg_try <= 1'b1;
    assign dbg = {dbg_try, ws};
`endif

    always_ff @(posedge mclk) begin
        if (pr != 6'd0) pr <= pr - 6'd1;
        p_rst <= pr != 6'd0;
        // the block ours and making us wait: after TRY clocks the PLL has not locked and is reset
        if (gnt && m_wait) begin
            wn <= wn + 1'b1;
            if (wn == TB'(TRY - 1)) begin pr <= 6'd63; wn <= '0; end
        end else wn <= '0;

        case (ws)
            W_IDLE: if (w_lim != w_now || stale) begin
                req <= 1'b1; w_go <= w_lim; k <= 2'd0;
                ws <= W_REQ;
            end
            W_REQ: if (gnt && !m_wait) ws <= W_WR;
            W_WR: begin
                m_write <= 1'b1;
                case (k)
                    2'd0: begin m_addr <= 6'd0; m_data <= 32'd0; end
                    // M as a high and a low count, the high one the longer when M is odd
                    2'd1: begin
                        m_addr <= 6'd4;
                        m_data <= {14'd0, m[0], 1'b0, 8'({1'b0, m[7:1]} + {7'd0, m[0]}), {1'b0, m[7:1]}};
                    end
                    2'd2: begin m_addr <= 6'd7; m_data <= e[31:0]; end
                    default: begin m_addr <= 6'd2; m_data <= 32'd0; end
                endcase
                if (m_write && !m_wait) begin            // taken
                    m_write <= 1'b0; gap <= 4'd0;
                    ws <= W_GAP;
                end
            end
            W_GAP: begin                                 // the block raises its wait signal behind a start
                gap <= gap + 4'd1;
                if (gap == 4'd7) begin
                    if (k == 2'd3) ws <= W_LOCK;
                    else begin k <= k + 2'd1; ws <= W_WR; end
                end
            end
            default: if (!m_wait) begin                  // W_LOCK: the PLL has locked again
                req <= 1'b0; w_now <= w_go; stale <= 1'b0;
                ws <= W_IDLE;
            end
        endcase
        if (mrst) begin
            ws <= W_IDLE; req <= 1'b0; m_write <= 1'b0; stale <= 1'b1; pr <= 6'd0; wn <= '0;
        end
    end

    initial begin
        ws = W_IDLE; req = 1'b0; m_write = 1'b0; stale = 1'b1; w_now = 5'd0; w_held = 5'd0; w_age = 4'd0;
        k = 2'd0; gap = 4'd0; w_go = 5'd0; m_addr = 6'd0; m_data = 32'd0; wn = '0; pr = 6'd0; p_rst = 1'b0;
    end
endmodule
