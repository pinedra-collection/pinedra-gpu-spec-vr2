// tb_vr2_state.sv - vr2_state: headers from hdr.txt (gen.py) one by one with random gaps, the snapshot port busy at
// random. Prints per header its state (S idx textured use-alpha), per snapshot its address and 32 beats (W, B), and the
// level bases the renderer makes from it (L, vr2_level.svh). check.py compares with the model.
`timescale 1ns/1ps
module tb_vr2_state;
    logic clk = 0, rst = 1;
    always #5 clk = ~clk;
    logic        start = 0, hdr_v = 0, hdr_ready, cur_tex, cur_ua, m_we, m_busy = 0, idle;
    logic [31:0] bin_base, text_control, vram_at, fog_col;
    logic [7:0]  alpha_ref, m_bcnt, m_be;
    logic [2:0]  h_list;
    logic [31:0] h_pcw, h_isp, h_tsp, h_tcw;
    logic [15:0] cur_idx;
    logic [28:0] m_addr;
    logic [63:0] m_din;
    vr2_state dut (.*);
    `include "vr2_level.svh"
    int fo, fi, nb = 0;
    logic [63:0] snap [32];
    always @(posedge clk) begin
        m_busy <= ($urandom % 3) == 0;
        if (m_we && !m_busy) begin
            if (nb == 0) $fdisplay(fo, "W %08x", m_addr);
            snap[nb] = m_din;
            $fdisplay(fo, "B %016x", m_din);
            nb = nb + 1;
            if (nb == 32) begin
                nb = 0;
                for (int k = 0; k <= int'(snap[16][43:40]); k++)
                    $fdisplay(fo, "L %0d %08x", k, vr2_level(snap[16][31:0], snap[16][63:32], 4'(k), vram_at, 1'b0));
            end
        end
    end
    initial begin
        int r, l;
        string tag;
        fi = $fopen("hdr.txt", "r");
        fo = $fopen("out.txt", "w");
        r = $fscanf(fi, "%s %h %h %h %h %h", tag, vram_at, bin_base, text_control, alpha_ref, fog_col);
        repeat (3) @(posedge clk); #1 rst = 0;
        while ($fscanf(fi, "%s %d %h %h %h %h", tag, l, h_pcw, h_isp, h_tsp, h_tcw) == 6) begin
            h_list = 3'(l);
            repeat ($urandom % 4) @(posedge clk);
            #1 hdr_v = 1;
            do @(posedge clk); while (!hdr_ready);
            #1 hdr_v = 0;
            @(posedge clk); #1;
            $fdisplay(fo, "S %0d %0d %0d", cur_idx, cur_tex, cur_ua);
        end
        while (!idle) @(posedge clk);
        repeat (4) @(posedge clk);
        $fclose(fo);
        $finish;
    end
endmodule
