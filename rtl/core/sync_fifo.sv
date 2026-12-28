// sync_fifo.sv - Single-clock FIFO with a registered memory read and a
// first-word-fall-through output register (TIMING.md rules 6, 7: the memory
// read is synchronous, the output is a register).
//
// `dout` is valid while `dvalid`; it is consumed by `pop` in that cycle.
// `count` is the number of entries held, including the one in `dout`.
//
// There is no full flag: a user keeps `count` at DEPTH or below by its own counting, with what it has decided to
// write and `count` does not show yet (a write shows a clock after `wr`, two after a registered decision, later
// still out of a read pipeline). A write with the memory full takes the place of the oldest entry not yet read;
// in simulation it stops the run (doc/VR2_RTL.md section 31).

module sync_fifo #(
    parameter int W = 32,
    parameter int DEPTH = 64,               // power of two
    parameter RAMSTYLE = "M10K"
) (
    input  logic         clk,
    input  logic         rst,
    input  logic         wr,
    input  logic [W-1:0] din,
    input  logic         pop,
    output logic [W-1:0] dout,
    output logic         dvalid,
    output logic [$clog2(DEPTH):0] count
);
    localparam int A = $clog2(DEPTH);
    (* ramstyle = RAMSTYLE *) logic [W-1:0] mem [DEPTH];
    logic [A-1:0] wp, rp;
    logic [A:0]   nmem;                     // entries in memory, not yet read out

    wire rd = (nmem != '0) && (!dvalid || pop);

`ifdef VERILATOR
    always_ff @(posedge clk)
        if (!rst && wr && nmem == (A+1)'(DEPTH)) begin
            $display("ERROR: %m: a write with the FIFO full (%0d entries)", DEPTH); $fatal;
        end
`endif

    always_ff @(posedge clk) begin
        if (wr) mem[wp] <= din;
        if (rd) dout <= mem[rp];
        if (rst) begin
            wp <= '0; rp <= '0; nmem <= '0; dvalid <= 1'b0; count <= '0;
        end else begin
            if (wr) wp <= wp + 1'b1;
            if (rd) rp <= rp + 1'b1;
            nmem   <= nmem + (wr ? 1'b1 : 1'b0) - (rd ? 1'b1 : 1'b0);
            dvalid <= rd ? 1'b1 : (pop ? 1'b0 : dvalid);
            count  <= count + (wr ? 1'b1 : 1'b0) - ((pop && dvalid) ? 1'b1 : 1'b0);
        end
    end
endmodule
