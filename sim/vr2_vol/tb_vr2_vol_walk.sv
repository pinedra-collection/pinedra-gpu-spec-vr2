// tb_vr2_vol_walk.sv - the volume walk against gen.py's reference (the model's rule): per tile its stored depths and its
// volume triangles' records from PREFIX.in, the in-volume bits of every pixel compared with PREFIX.exp. Tiles take the
// buffers in turn; a finished tile is read while the next one walks. Gaps between records at random (a record, once
// offered, is held until taken). +prefix=PATH +seed=N +gap=N
module tb_vr2_vol_walk;
    localparam int NQ = 2, BW = 4, NC = 8, CB = 3, NPX = 8;
    logic clk = 1'b0, rst = 1'b1;
    always #5 clk = ~clk;

    logic          mt_we = 1'b0, f_start = 1'b0, t_start = 1'b0, t_buf = 1'b0;
    logic [10:0]   mt_addr = '0;
    logic          mt_rbank = 1'b0;
    logic [1:0]    mt_mode = '0;
    logic          ld_valid = 1'b0, ld_ready, ld_buf = 1'b0, ld_set = 1'b0;
    logic [4:0]    ld_qy0 = '0;
    logic [5:0]    ld_x0 = '0, ld_y0 = '0, ld_x1 = '0, ld_y1 = '0;
    logic signed [47:0] ld_e [3];
    logic signed [23:0] ld_dx [3], ld_dy [3];
    logic [2:0]    ld_tl = '0;
    logic [35:0]   ld_pw = '0;
    logic signed [47:0] ld_c1 = '0, ld_c2 = '0;
    logic signed [7:0]  ld_ew = '0;
    logic [9:0]    ld_vol = '0;
    logic          dz_rd, dz_buf;
    logic [3:0]    dz_row;
    logic [CB-1:0] dz_col;
    logic [23:0]   dz_q [NPX];
    logic          rd_en = 1'b0, rd_buf = 1'b0;
    logic [3:0]    rd_row = '0;
    logic [CB-1:0] rd_col = '0;
    logic [NPX-1:0] rd_in;
    logic          busy_buf [2];
    logic          idle;
    vr2_vol_walk #(.NQ(NQ)) dut (.*);
`ifdef DBG
    always @(posedge clk)
        if (dut.x_v && !dut.x_sw && dut.x_buf == 1'b1 && cycle < 600)
            $display("BLK a=%0d e=%0d %0d %0d", dut.x_a, dut.x_e[0], dut.x_e[1], dut.x_e[2]);
`endif

    // the stored depths of the tile in each buffer
    logic [23:0] dmem [2][1024];
    always @(posedge clk)
        if (dz_rd)
            for (int j = 0; j < 2; j++)
                for (int i = 0; i < BW; i++)
                    dz_q[j * BW + i] <= dmem[dz_buf][(2 * dz_row + j) * 32 + int'(dz_col) * BW + i];

    string prefix, exp_l [$];
    int nerr = 0, ntiles = 0, nrec = 0, seed = 1, gap = 3;
    longint cycle = 0, c0 = 0;
    always @(posedge clk) cycle <= cycle + 1;

    // read the finished tile in buffer b and compare with its line of PREFIX.exp
    task automatic check_tile(input int b, input int t);
        string e;
        int bad;
        string g;
        e = exp_l[t];
        g = e;
        @(negedge clk);
        while (busy_buf[b]) @(negedge clk);
        bad = 0;
        // the address at a falling edge, taken at the next rising one; the bits three rising edges later
        for (int w = 0; w < 16 * NC + 2; w++) begin
            if (w < 16 * NC) begin
                rd_en = 1'b1; rd_buf = b[0]; rd_row = 4'(w / NC); rd_col = CB'(w % NC);
            end else rd_en = 1'b0;
            @(negedge clk);
            if (w >= 2) begin
                int ww, r, c;
                ww = w - 2; r = ww / NC; c = ww % NC;
                for (int j = 0; j < 2; j++)
                    for (int i = 0; i < BW; i++) begin
                        int k;
                        k = (2 * r + j) * 32 + c * BW + i;
                        g.putc(k, rd_in[j * BW + i] ? "1" : "0");
                        if (rd_in[j * BW + i] !== (e[k] == "1")) begin
                            bad++;
                            if (nerr + bad <= 10) $display("tile %0d pixel (%0d, %0d): %0d, expected %s", t, k % 32, k / 32,
                                                           rd_in[j * BW + i], e.substr(k, k));
                        end
                    end
            end
        end
        rd_en = 1'b0;
        if (bad != 0 && nerr == 0)
            for (int y = 0; y < 32; y++) $display("%s   %s", g.substr(32 * y, 32 * y + 31), e.substr(32 * y, 32 * y + 31));
        nerr += bad;
    endtask

    initial begin
        int fin, fe, r, t;
        string kind, line;
        logic [63:0] a [24];
        if (!$value$plusargs("prefix=%s", prefix)) prefix = "t";
        if ($value$plusargs("seed=%d", seed)) r = $urandom(seed);
        r = $value$plusargs("gap=%d", gap);
        fe = $fopen({prefix, ".exp"}, "r");
        while ($fgets(line, fe)) exp_l.push_back(line);
        $fclose(fe);
        repeat (3) @(posedge clk);
        #1 rst = 1'b0;
        @(negedge clk);
        while (!idle) @(negedge clk);              // the clear after reset
        c0 = cycle;
        fin = $fopen({prefix, ".in"}, "r");
        t = -1;
        while ($fscanf(fin, "%s", kind) == 1) begin
            if (kind == "M") begin
                r = $fscanf(fin, "%h %h", a[0], a[1]);
                @(negedge clk); mt_we = 1'b1; mt_addr = 11'(a[0]); mt_mode = 2'(a[1]);
                @(negedge clk); mt_we = 1'b0;
            end else if (kind == "T") begin
                r = $fscanf(fin, "%h %h %h", a[0], a[1], a[2]);
                t++;
                // the tile two before in this buffer was read already (below); its walk is done
                @(negedge clk);
                while (busy_buf[a[0]]) @(negedge clk);
                t_start = 1'b1; t_buf = a[0][0];
                @(negedge clk); t_start = 1'b0;
                r = $fscanf(fin, "%s", kind);       // D
                for (int k = 0; k < 1024; k++) begin r = $fscanf(fin, "%h", a[0]); dmem[t & 1][k] = 24'(a[0]); end
            end else if (kind == "R") begin
                for (int k = 0; k < 22; k++) r = $fscanf(fin, "%h", a[k]);
                nrec++;
                @(negedge clk);
                while (gap != 0 && ($urandom % gap) == 0) @(negedge clk);
                ld_valid = 1'b1; ld_buf = a[0][0]; ld_qy0 = 5'(a[1]);
                ld_x0 = 6'(a[2]); ld_y0 = 6'(a[3]); ld_x1 = 6'(a[4]); ld_y1 = 6'(a[5]);
                for (int e = 0; e < 3; e++) begin ld_e[e] = a[6 + e][47:0]; ld_dx[e] = a[9 + e][23:0]; ld_dy[e] = a[12 + e][23:0]; end
                ld_tl = 3'(a[15]); ld_pw = a[16][35:0]; ld_c1 = a[17][47:0]; ld_c2 = a[18][47:0]; ld_ew = a[19][7:0];
                ld_vol = 10'(a[20]); ld_set = a[21][0];
                #1;
                while (!ld_ready) begin @(negedge clk); #1; end
                @(posedge clk); #1 ld_valid = 1'b0;
                // the walk reads the W plane two clocks after ld_ready's (vr2_vol_walk.sv, since 2026-12-08: the renderer
                // hands a record over while record_prep still has its W plane): the record's values stay that long
                repeat (2) @(posedge clk);
            end else if (kind == "E") begin
                // the tile before this one (other buffer) is done walking or nearly: read it now, beside this one's walk
                if (t >= 1) check_tile((t - 1) & 1, t - 1);
                ntiles++;
            end
        end
        $fclose(fin);
        if (t >= 0) check_tile(t & 1, t);
        @(negedge clk);
        while (!idle) @(negedge clk);
        $display("%s: %0d tiles, %0d records, %0d clocks, %0d errors: %s", prefix, ntiles, nrec, cycle - c0, nerr,
                 nerr == 0 ? "PASS" : "FAIL");
        $finish;
    end
endmodule
