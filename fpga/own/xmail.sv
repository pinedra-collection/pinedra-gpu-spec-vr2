// xmail.sv - A bundle of slow signals from one clock to another (doc/FRAMEWORK_INTERFACE.md section 8.2: the VR2 core
// on a clock of its own)
//
// Every 16 clocks of its own the source copies the bundle into a register and turns a flag over; the destination
// takes the copy in the clock after it has seen the flag turn (two flip-flops). The copy stands still for 16 source
// clocks, and the destination needs at most four of its own to take it: right for clocks within four times of each
// other. Every bit of a copy comes from the same source clock: a word and a flag beside it arrive together. A level
// arrives 16 to 20 source clocks and three destination clocks late at the most; a pulse has to be a flag turned over
// at the source (two turns within 16 clocks are not seen), an event word with its own flag (hps_io's keys) arrives as
// long as it stands until its next event.

module xmail #(
    parameter int W = 8
) (
    input  logic         sclk,
    input  logic [W-1:0] din,
    input  logic         dclk,
    output logic [W-1:0] dout
);
    logic [3:0]   n = 4'd0;
    logic         t = 1'b0;
    logic [W-1:0] copy = '0;
    always_ff @(posedge sclk) begin
        n <= n + 4'd1;
        if (n == 4'd0) begin copy <= din; t <= !t; end
    end
    logic [2:0] ts = 3'd0;
    initial dout = '0;                           // (until the first copy: 0, as the chip's flip-flops start)
    always_ff @(posedge dclk) begin
        ts <= {ts[1:0], t};
        if (ts[2] != ts[1]) dout <= copy;
    end
endmodule
