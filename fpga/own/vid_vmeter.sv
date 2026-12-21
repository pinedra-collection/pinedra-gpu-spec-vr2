// vid_vmeter.sv - The VR2 core's video counted in its own clock, for vid_meter.sv (doc/FRAMEWORK_INTERFACE.md section
// 3.1 and 8.1; doc/VR2_RTL.md R8)
//
// In the VR2 build the core's video is of the analog video clock, which the picture's width sets (25 to 31.25 MHz), not
// a quarter of the core's clock: what vid_meter gives main in video clocks is counted here, in that clock, from the
// core's signals as they are:
//   de1    the field's first active line's data enable, in video clocks (W14, W15; and the pixels of vid_meter's key)
//   bp1    video clocks from the line sync's end before that line to its first active pixel (W17)
//   frame  video clocks from one field sync's start to the next, the sum of the last two fields when interlaced (the
//          field sync then in both fields of the lower lines and of the upper ones; W19, W20 for main's colour
//          encoder's carrier, 24 bits)
// All three change together at a field sync's start, with `tog`, and stand still a whole field: vid_meter takes them
// in its clock once the toggle has come through.

module vid_vmeter (
    input  logic        vclk,
    input  logic        hs, vs, de, f1,
    output logic        tog,
    output logic [15:0] de1,
    output logic [13:0] bp1,
    output logic [23:0] frame
);
    logic        hs_q, vs_q, de_q, seen, in1;
    logic [15:0] tde;
    logic [13:0] tbp, bp_k;
    logic [23:0] tf, fl_a;
    logic        f_a, f_b;
    always_ff @(posedge vclk) begin
        hs_q <= hs; vs_q <= vs; de_q <= de;
        if (!hs && hs_q) tbp <= 14'd1;
        else if (tbp != 14'h3FFF) tbp <= tbp + 14'd1;
        if (de && !de_q && !seen) begin
            in1 <= 1'b1; tde <= 16'd1; bp_k <= tbp;
        end else if (in1 && de && tde != 16'hFFFF) tde <= tde + 16'd1;   // (not in the clock after its last)
        if (!de && de_q && in1) begin in1 <= 1'b0; seen <= 1'b1; end
        tf <= (tf != 24'hFF_FFFF) ? tf + 24'd1 : tf;
        if (vs && !vs_q) begin
            // the field that ends: its first line's numbers, and the frame
            de1 <= tde; bp1 <= bp_k;
            frame <= (f1 != f_a) ? 24'(tf + fl_a) : tf;     // the fields alternate: interlaced
            fl_a <= tf; tf <= 24'd1;
            f_a <= f1; f_b <= f_a;
            seen <= 1'b0; in1 <= 1'b0;
            tog <= !tog;
        end
    end
    initial begin
        tog = 1'b0; seen = 1'b0; in1 = 1'b0; tf = 24'd0; fl_a = 24'd0; f_a = 1'b0; f_b = 1'b0;
        de1 = 16'd0; bp1 = 14'd0; frame = 24'd0; tde = 16'd0; tbp = 14'd0; bp_k = 14'd0;
    end
endmodule
