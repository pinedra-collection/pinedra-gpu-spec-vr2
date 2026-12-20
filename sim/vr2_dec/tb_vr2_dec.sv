// tb_vr2_dec.sv - tex_decode's VR2 formats against gen.py's vectors (the model's px16, yuv, argb, palette indexing);
// the palette written first through the frame loader's port, then a texel a clock, the results 3 clocks later.
`timescale 1ns/1ps
module tb_vr2_dec;
    logic clk = 0;
    always #5 clk = ~clk;
    logic [3:0] fmt = 0; logic [31:0] word = 0; logic [1:0] bo = 0; logic sub = 0; logic [9:0] pb = 0;
    logic pal_we = 0; logic [8:0] pal_waddr = 0; logic [63:0] pal_wdata = 0; logic [31:0] rgba;
    tex_decode dut (.clk, .fmt, .word, .byte_ofs(bo), .sub, .palbase(pb), .pal_we, .pal_waddr, .pal_wdata, .rgba);
    logic [31:0] q [$];
    logic [3:0] vq = 0;
    int errors = 0, n = 0;
    always @(posedge clk) begin
        vq <= {vq[2:0], 1'b0};
    end
    initial begin
        int fd, r, f, b, s, p;
        logic [31:0] w, e, pal [1024];
        fd = $fopen("vectors.txt", "r");
        for (int k = 0; k < 1024; k++) r = $fscanf(fd, "%h", pal[k]);
        for (int k = 0; k < 512; k++) begin
            @(negedge clk); pal_we = 1; pal_waddr = 9'(k); pal_wdata = {pal[2 * k + 1], pal[2 * k]};
        end
        @(negedge clk); pal_we = 0;
        while ($fscanf(fd, "%d %h %d %d %d %h", f, w, b, s, p, e) == 6) begin
            fmt = 4'(f); word = w; bo = 2'(b); sub = s[0]; pb = 10'(p);
            @(posedge clk); #1;
            q.push_back(e);
            @(posedge clk); @(posedge clk); #2;      // three stages: the result after the third edge
            if (rgba !== q[0]) begin
                if (errors < 10) $display("ERROR %0d fmt %0d word %08x sub %0d: %08x, expected %08x", n, f, w, s, rgba, q[0]);
                errors++;
            end
            void'(q.pop_front());
            n++;
            @(negedge clk);
        end
        $display("%0d texels, %0d errors: %s", n, errors, errors == 0 ? "PASS" : "FAIL");
        $finish;
    end
endmodule
