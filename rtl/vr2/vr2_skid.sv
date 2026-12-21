// vr2_skid.sv - Two-entry skid buffer (doc/TIMING.md rule 8): in_ready is a register, so a stall never runs back
// through more than this stage. The output register and one spare.

module vr2_skid #(
    parameter int W = 32
) (
    input  logic         clk,
    input  logic         rst,
    input  logic         in_valid,
    output logic         in_ready,
    input  logic [W-1:0] in_data,
    output logic         out_valid,
    input  logic         out_ready,
    output logic [W-1:0] out_data
);
    logic [W-1:0] spare;
    logic         spare_v;

    assign in_ready = !spare_v;
    wire take = in_valid && !spare_v;

    always_ff @(posedge clk) begin
        if (!out_valid || out_ready) begin
            if (spare_v) begin
                out_data  <= spare;
                out_valid <= 1'b1;
                spare_v   <= 1'b0;
            end else begin
                out_data  <= in_data;
                out_valid <= take;
            end
        end else if (take) begin
            spare   <= in_data;
            spare_v <= 1'b1;
        end
        if (rst) begin
            out_valid <= 1'b0;
            spare_v   <= 1'b0;
        end
    end
endmodule
