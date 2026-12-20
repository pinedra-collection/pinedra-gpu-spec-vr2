// f32_div.sv - binary32 divide by Pinedra's rules (SPEC §2, model/pinedra/f32.py div): round to nearest even, inputs
// subnormal as zero, results below the smallest normal +0, NaN results +0; x / 0 is an infinity signed as x and 0,
// 0 / 0 is 0. As rtl/setup/f32_mul.sv, the quotient is rounded at 24 bits and then flushed when its exponent is 0 or
// less.
//
// Iterative: `start` takes a and b; 28 clocks later `done` pulses with `r` (and `r` holds until the next start). One
// quotient bit a clock (restoring), 25 bits: 24 and the guard; the remainder is the sticky bit.

module f32_div (
    input  logic        clk,
    input  logic        rst,
    input  logic        start,
    input  logic [31:0] a,
    input  logic [31:0] b,
    output logic        done,
    output logic [31:0] r
);
    logic        busy;
    logic [4:0]  n;                 // quotient bits still to make
    logic [24:0] rem;
    logic [23:0] mb;
    logic [24:0] q;
    logic [9:0]  e;                 // the quotient's biased exponent, signed
    logic        sgn, sp_zero, sp_inf, fin;

    wire [7:0] ea = a[30:23], eb = b[30:23];
    wire a_zero = ea == 8'd0, b_zero = eb == 8'd0;
    wire a_inf = ea == 8'hFF && a[22:0] == '0, b_inf = eb == 8'hFF && b[22:0] == '0;
    wire a_nan = ea == 8'hFF && a[22:0] != '0, b_nan = eb == 8'hFF && b[22:0] != '0;
    wire [23:0] ma0 = {1'b1, a[22:0]}, mb0 = {1'b1, b[22:0]};

    always_ff @(posedge clk) begin
        done <= 1'b0;
        fin  <= 1'b0;
        if (start) begin
            busy <= 1'b1;
            n    <= 5'd25;
            sgn  <= a[31] ^ b[31];
            // specials: a NaN, 0 / 0, inf / inf -> 0; x / 0 and inf / x -> inf; 0 / x and x / inf -> 0
            sp_zero <= a_nan || b_nan || (a_zero && b_zero) || (a_inf && b_inf) || (!b_zero && a_zero) ||
                       (b_inf && !a_inf);
            sp_inf  <= !a_nan && !b_nan && ((b_zero && !a_zero) || (a_inf && !b_inf));
            mb <= mb0;
            if (ma0 < mb0) begin
                rem <= {ma0, 1'b0};
                e   <= {2'b00, ea} - {2'b00, eb} + 10'd126;
            end else begin
                rem <= {1'b0, ma0};
                e   <= {2'b00, ea} - {2'b00, eb} + 10'd127;
            end
            q <= '0;
        end else if (busy) begin
            if (n != 5'd0) begin
                if (rem >= {1'b0, mb}) begin
                    q   <= {q[23:0], 1'b1};
                    rem <= {rem - {1'b0, mb}, 1'b0};
                end else begin
                    q   <= {q[23:0], 1'b0};
                    rem <= {rem[23:0], 1'b0};
                end
                n <= n - 5'd1;
            end else begin
                busy <= 1'b0;
                fin  <= 1'b1;
            end
        end
        // round to nearest even (q: 24 bits and the guard, rem the sticky) and pack
        if (fin) begin
            logic [24:0] m;
            logic [9:0]  ex;
            m  = {1'b0, q[24:1]} + {24'd0, q[0] & ((rem != '0) | q[1])};
            ex = e;
            if (m[24]) begin ex = ex + 10'd1; m = {1'b0, m[24:1]}; end
            if (sp_zero)                     r <= 32'd0;
            else if (sp_inf)                 r <= {sgn, 8'hFF, 23'd0};
            else if ($signed(ex) >= 10'sd255) r <= {sgn, 8'hFF, 23'd0};
            else if ($signed(ex) <= 10'sd0)  r <= 32'd0;
            else                             r <= {sgn, ex[7:0], m[22:0]};
            done <= 1'b1;
        end
        if (rst) begin
            busy <= 1'b0; done <= 1'b0; fin <= 1'b0;
        end
    end
endmodule
