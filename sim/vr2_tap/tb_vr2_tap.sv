// tb_vr2_tap.sv - vr2_tex_tap against gen.py's vectors (the model's indices, weights, wrap and VR2 addressing), one a
// clock, the results matched in order.
`timescale 1ns/1ps
module tb_vr2_tap;
    logic clk = 0;
    always #5 clk = ~clk;
    logic v_in = 0, v_out, linear = 0;
    logic signed [47:0] u = 0, v = 0;
    logic [3:0] level = 0, lw = 0, lh = 0;
    logic [2:0] cls = 0;
    logic [10:0] row = 0;
    logic [1:0] ws = 0, wt = 0;
    logic [31:0] base = 0;
    logic [25:0] line [4]; logic [5:0] off [4]; logic sub [4]; logic [7:0] fu, fv;
    vr2_tex_tap dut (.clk, .valid_in(v_in), .u, .v, .level, .linear, .log2w(lw), .log2h(lh), .cls, .row,
                     .wrap_s(ws), .wrap_t(wt), .base, .valid_out(v_out), .line, .offset(off), .sub, .fu, .fv);
    typedef struct { logic [25:0] ln [4]; logic [5:0] of [4]; logic sb [4]; logic [7:0] fu, fv; } e_t;
    e_t q [$];
    int errors = 0, n = 0;
    always @(posedge clk) if (v_out) begin
        e_t e;
        e = q.pop_front();
        for (int t = 0; t < 4; t++)
            if (line[t] !== e.ln[t] || off[t] !== e.of[t] || sub[t] !== e.sb[t]) begin
                if (errors < 10) $display("ERROR %0d tap %0d: %07x %02x %0d, expected %07x %02x %0d", n, t, line[t], off[t],
                                          sub[t], e.ln[t], e.of[t], e.sb[t]);
                errors++;
            end
        if (fu !== e.fu || fv !== e.fv) begin
            if (errors < 10) $display("ERROR %0d: weights %02x %02x, expected %02x %02x", n, fu, fv, e.fu, e.fv);
            errors++;
        end
        n++;
    end
    initial begin
        int fd, r, a [12];
        logic [47:0] uu, vv;
        logic [31:0] bb;
        fd = $fopen("vectors.txt", "r");
        @(negedge clk);
        while ($fscanf(fd, "%d %d %d %d %d %d %d %d %h %h %h", a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7], bb, uu, vv)
               == 11) begin
            e_t e;
            cls = 3'(a[0]); lw = 4'(a[1]); lh = 4'(a[2]); row = 11'(a[3]); level = 4'(a[4]); linear = a[5][0];
            ws = 2'(a[6]); wt = 2'(a[7]); base = bb; u = uu; v = vv;
            for (int t = 0; t < 4; t++) begin
                logic [27:0] l; logic [7:0] o; int s;
                r = $fscanf(fd, "%h %h %d", l, o, s);
                e.ln[t] = 26'(l); e.of[t] = 6'(o); e.sb[t] = s[0];
            end
            r = $fscanf(fd, "%h %h", e.fu, e.fv);
            q.push_back(e);
            v_in = 1;
            @(negedge clk);
        end
        v_in = 0;
        repeat (12) @(negedge clk);
        $display("%0d vectors, %0d errors: %s", n, errors, (errors == 0 && q.size() == 0) ? "PASS" : "FAIL");
        $finish;
    end
endmodule
