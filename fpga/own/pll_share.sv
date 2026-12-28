// pll_share.sv - The second PLL Reconfig block's turns (doc/FRAMEWORK_INTERFACE.md section 8.1, doc/VR2_RTL.md
// section 26)
//
// The video clock's and the core clock's sequences (vid_width.sv, gpu_clk.sv) share one PLL Reconfig block. One
// sequence of writes at a time is its master's: own_v while vid_width's request stands, own_g while gpu_clk's does,
// vid_width first, each given when the block is nobody's and at rest (its wait low).
//
// The block as Intel made it holds its wait up for as long as the PLL it is wired to has no lock, at rest too
// (altera_pll_reconfig_core.v, slave_waitrequest), and while it is nobody's it is wired to the video PLL
// (pinedra_top.sv). The two sequences reset their PLL when the block makes them wait, but only once it is theirs.
// So a video PLL that stands without lock while the block is nobody's, after the FPGA's configuration or at any
// time later, would keep both from ever being given the block; gpu_clk has stopped the core's clock by then, and
// the core never starts. Hence the watchdog here: a request that has waited TRY clocks for a block that is
// nobody's with its wait up resets the video PLL (v_rst, 63 clocks), and again after TRY more.
//
// All in the block's clock (the board's 50 MHz).

module pll_share #(
    parameter int TRY = 1 << 20                  // clocks a request waits on the idle block before the PLL is reset
) (
    input  logic clk,
    input  logic rst,                            // the block's reset
    input  logic v_req,                          // vid_width asks
    input  logic g_req,                          // gpu_clk asks
    input  logic b_wait,                         // the block's wait
    output logic own_v,                          // the block is vid_width's
    output logic own_g,                          // the block is gpu_clk's
    output logic v_rst                           // the video PLL's reset
`ifdef PND_DBG_START
    , output logic dbg                           // a test build: the watchdog has reset the PLL (stays)
`endif
);
    localparam int TB = $clog2(TRY + 1);
    logic [TB-1:0] wn;                           // clocks a request has waited on the idle block
    logic [5:0]    pr;                           // clocks of the PLL's reset left
`ifdef PND_DBG_START
    logic dbg_q = 1'b0;
    always_ff @(posedge clk) if (pr != 6'd0) dbg_q <= 1'b1;
    assign dbg = dbg_q;
`endif

    always_ff @(posedge clk) begin
        // the block to vid_width or gpu_clk, to one at a time (vid_width first), when it is at rest
        if (!own_v && !own_g && v_req && !b_wait) own_v <= 1'b1;
        else if (own_v && !v_req) own_v <= 1'b0;
        if (!own_v && !own_g && !v_req && g_req && !b_wait) own_g <= 1'b1;
        else if (own_g && !g_req) own_g <= 1'b0;

        // nobody's, asked for, and its wait up: the video PLL has no lock
        if (pr != 6'd0) pr <= pr - 6'd1;
        v_rst <= pr != 6'd0;
        if (!own_v && !own_g && (v_req || g_req) && b_wait) begin
            wn <= wn + 1'b1;
            if (wn == TB'(TRY - 1)) begin pr <= 6'd63; wn <= '0; end
        end else wn <= '0;

        if (rst) begin own_v <= 1'b0; own_g <= 1'b0; wn <= '0; pr <= 6'd0; end
    end

    initial begin own_v = 1'b0; own_g = 1'b0; wn = '0; pr = 6'd0; v_rst = 1'b0; end
endmodule
