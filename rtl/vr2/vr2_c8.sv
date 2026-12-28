// vr2_c8.sv - One colour channel to 0-255 (doc/SPEC_VR2.md §3, PV14): v = a x b exactly (b = 1.0 for a float colour,
// the intensity for an intensity colour), then 0 unless v > 0, 255 from 1 on, else trunc(v x 255 + 0.5), all exact.
// The model: model/pinedra/vr2/ta.py c8().
//
// v = P x 2^-s with P = ma x mb (48 bits) and s = 300 - ea' - eb' (ea' the biased exponent, 1 for a denormal). For
// 1 <= s <= 56 the result is min(255, (255 P + 2^(s-1)) >> s), which is 255 for v >= 1 as well; s <= 0 means v >= 1,
// s >= 57 gives 0 (255 P + 2^(s-1) < 2^57). A pass-through byte (a packed colour) travels beside.
//
// Fully pipelined, one channel a clock, latency 8; the product lands in a register (TIMING.md rule 4).

module vr2_c8 (
    input  logic        clk,
    input  logic        in_valid,
    input  logic [31:0] a,
    input  logic [31:0] b,
    input  logic        pass_en,
    input  logic [7:0]  pass_byte,
    output logic        out_valid,
    output logic [7:0]  c
);
    // S1: inputs
    logic [31:0] a1, b1;
    logic        v1, p1;
    logic [7:0]  pb1;
    // S2: unpacked
    logic [23:0] ma2, mb2;
    logic [5:0]  s2;
    logic        z2, f2, v2, p2;            // z: result 0, f: result 255
    logic [7:0]  pb2;
    // S3: product
    logic [47:0] pr3;
    logic [5:0]  s3;
    logic        z3, f3, v3, p3;
    logic [7:0]  pb3;
    // S4: 255 P and the rounding half
    logic [55:0] p255_4;
    logic [56:0] half4;
    logic [5:0]  s4;
    logic        z4, f4, v4, p4;
    logic [7:0]  pb4;
    // S5: q
    logic [56:0] q5;
    logic [5:0]  s5;
    logic        z5, f5, v5, p5;
    logic [7:0]  pb5;
    // S6: shifted by s[5:3] x 8
    logic [56:0] r6;
    logic [2:0]  s6;
    logic        z6, f6, v6, p6;
    logic [7:0]  pb6;
    // S7: shifted by s[2:0]
    logic [56:0] r7;
    logic        z7, f7, v7, p7;
    logic [7:0]  pb7;

    // S2's unpacking
    wire [7:0] ea = a1[30:23], eb = b1[30:23];
    wire a_nan  = (ea == 8'hFF) && (a1[22:0] != '0);
    wire b_nan  = (eb == 8'hFF) && (b1[22:0] != '0);
    wire a_inf  = (ea == 8'hFF) && (a1[22:0] == '0);
    wire b_inf  = (eb == 8'hFF) && (b1[22:0] == '0);
    wire a_zero = (ea == 8'h00) && (a1[22:0] == '0);
    wire b_zero = (eb == 8'h00) && (b1[22:0] == '0);
    wire nan    = a_nan || b_nan || (a_inf && b_zero) || (a_zero && b_inf);
    wire neg    = a1[31] ^ b1[31];
    wire inf    = a_inf || b_inf;
    wire [8:0] e_sum = {1'b0, (ea == 8'h00) ? 8'd1 : ea} + {1'b0, (eb == 8'h00) ? 8'd1 : eb};
    wire signed [9:0] s_full = 10'sd300 - $signed({1'b0, e_sum});
    wire s_low  = s_full <= 10'sd0;          // v >= 1
    wire s_high = s_full >= 10'sd57;         // v below the last half step: 0

    always_ff @(posedge clk) begin
        // S1
        a1 <= a; b1 <= b; v1 <= in_valid; p1 <= pass_en; pb1 <= pass_byte;
        // S2
        ma2 <= {ea != 8'h00, a1[22:0]};
        mb2 <= {eb != 8'h00, b1[22:0]};
        s2  <= s_full[5:0];
        z2  <= nan || a_zero || b_zero || neg || (!inf && s_high);
        f2  <= !nan && !neg && (inf || s_low);
        v2 <= v1; p2 <= p1; pb2 <= pb1;
        // S3
        pr3 <= ma2 * mb2;
        s3 <= s2; z3 <= z2; f3 <= f2; v3 <= v2; p3 <= p2; pb3 <= pb2;
        // S4
        p255_4 <= {pr3, 8'd0} - {8'd0, pr3};
        half4  <= 57'd1 << (s3 - 6'd1);
        s4 <= s3; z4 <= z3; f4 <= f3; v4 <= v3; p4 <= p3; pb4 <= pb3;
        // S5
        q5 <= {1'b0, p255_4} + half4;
        s5 <= s4; z5 <= z4; f5 <= f4; v5 <= v4; p5 <= p4; pb5 <= pb4;
        // S6
        r6 <= q5 >> {s5[5:3], 3'd0};
        s6 <= s5[2:0]; z6 <= z5; f6 <= f5; v6 <= v5; p6 <= p5; pb6 <= pb5;
        // S7
        r7 <= r6 >> s6;
        z7 <= z6; f7 <= f6; v7 <= v6; p7 <= p6; pb7 <= pb6;
        // S8: the result
        out_valid <= v7;
        c <= p7 ? pb7 : z7 ? 8'd0 : (f7 || (r7[56:8] != '0)) ? 8'd255 : r7[7:0];
    end
endmodule
