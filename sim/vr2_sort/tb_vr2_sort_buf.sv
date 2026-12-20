// tb_vr2_sort_buf.sv - the sort buffer against gen.py's reference (the model's rule): fragments and tile ends from
// PREFIX.in, each pixel's blend jobs in the order of PREFIX.exp. Gaps in the input, the output's ready, at random; a tile's
// fragments wait while its buffer is still being flushed. +prefix=PATH +seed=N
module tb_vr2_sort_buf;
    logic clk = 1'b0, rst = 1'b1;
    always #5 clk = ~clk;
    localparam int PW = 9;

    logic          in_valid = 1'b0, in_ready, in_buf = 1'b0, fl_start = 1'b0, fl_buf = 1'b0, fl_busy;
    logic [PW-1:0] in_pix = '0;
    logic [23:0]   in_z = '0;
    logic [31:0]   in_col = '0;
    logic [7:0]    in_f = '0;
    logic          out_valid, out_ready = 1'b0, out_buf, idle;
    logic [PW-1:0] out_pix;
    logic [31:0]   out_col;
    logic [7:0]    out_f;
    vr2_sort_buf #(.PW(PW)) dut (.*);

    logic [39:0] exq [int][$];
    string prefix;
    int nerr = 0, njobs = 0, nexp = 0, nfrag = 0, seed = 1, gap = 5, busy = 3;   // +gap=N: one clock in N without input (0: none); +busy=N: ready low one in N
    // +lag=N: a tile's flush starts after up to N of the next tile's fragments (as the renderer's can: it waits for the
    // tile's fragments to be in), at once before a fragment for its own buffer or the next tile's end
    int lag = 0, lag_n = 0;
    logic pend = 1'b0, pend_b = 1'b0;
    longint cycle = 0, c0 = 0;
    logic fl_cur = 1'b0;

    always @(posedge clk) cycle <= cycle + 1;
    always @(negedge clk) out_ready = busy == 0 || ($urandom % busy) != 0;

    always @(posedge clk) if (!rst && out_valid && out_ready) begin
        int k;
        logic [39:0] w;
        k = {out_buf, out_pix};
        njobs = njobs + 1;
        if (!exq.exists(k) || exq[k].size() == 0) begin
            nerr = nerr + 1;
            if (nerr <= 10) $display("job buf %0d pixel %0d %08x %02x: none expected", out_buf, out_pix, out_col, out_f);
        end else begin
            w = exq[k].pop_front();
            if (w !== {out_col, out_f}) begin
                nerr = nerr + 1;
                if (nerr <= 10) $display("job buf %0d pixel %0d: %08x %02x, expected %08x %02x", out_buf, out_pix,
                                         out_col, out_f, w[39:8], w[7:0]);
            end
        end
    end

    // A flush is over (fl_busy low) only with every job of its buffer gone: none of that buffer may stand at the
    // output from the clock fl_busy falls until a fragment goes into the buffer again. (2026-12-11: fl_busy fell with
    // the walk's last job still in the job FIFO's memory, a clock before it was at the output; the renderer wrote
    // the tile out without it. doc/VR2_RTL.md section 12.)
    logic       fb_q = 1'b0, fl_chk = 1'b0;  // fl_chk: the buffer of the flush that runs (fl_cur is the next one's
                                             // from the half clock after fl_busy falls)
    logic [1:0] ended = 2'b00;
    always @(posedge clk) if (!rst) begin
        fb_q <= fl_busy;
        if (fl_start && !fl_busy) fl_chk <= fl_buf;
        if (fb_q && !fl_busy) ended[fl_chk] <= 1'b1;
        if (in_valid && in_ready) ended[in_buf] <= 1'b0;
        if (out_valid && (ended[out_buf] || (fb_q && !fl_busy && fl_chk == out_buf)) && !(in_valid && in_ready && in_buf == out_buf)) begin
            nerr = nerr + 1;
            if (nerr <= 10) $display("job buf %0d pixel %0d at the output after its flush's end", out_buf, out_pix);
        end
    end

    task automatic start_flush();
        @(negedge clk);
        in_valid = 1'b0;
        while (fl_busy) @(negedge clk);
        fl_start = 1'b1; fl_buf = pend_b; fl_cur = pend_b;
        @(posedge clk); #1 fl_start = 1'b0;
        pend = 1'b0;
    endtask

    initial begin
        int fd, r;
        string kind;
        logic [31:0] b, pix, z, col, f;
        if (!$value$plusargs("prefix=%s", prefix)) prefix = "t";
        if ($value$plusargs("seed=%d", seed)) r = $urandom(seed);
        r = $value$plusargs("gap=%d", gap);
        r = $value$plusargs("busy=%d", busy);
        r = $value$plusargs("lag=%d", lag);
        fd = $fopen({prefix, ".exp"}, "r");
        while ($fscanf(fd, "%h %h %h %h", b, pix, col, f) == 4) begin
            exq[{b[0], pix[PW-1:0]}].push_back({col, f[7:0]});
            nexp = nexp + 1;
        end
        $fclose(fd);
        repeat (3) @(posedge clk);
        #1 rst = 1'b0;
        c0 = cycle;
        fd = $fopen({prefix, ".in"}, "r");
        while ($fscanf(fd, "%s", kind) == 1) begin
            if (kind == "F") begin
                r = $fscanf(fd, "%h %h %h %h %h", b, pix, z, col, f);
                nfrag = nfrag + 1;
                if (pend && (lag_n == 0 || b[0] == pend_b)) start_flush();
                if (pend) lag_n = lag_n - 1;
                forever begin
                    @(negedge clk);
                    if ((fl_busy && fl_cur == b[0]) || (gap != 0 && ($urandom % gap) == 0)) begin in_valid = 1'b0; continue; end
                    in_valid = 1'b1; in_buf = b[0]; in_pix = pix[PW-1:0]; in_z = z[23:0]; in_col = col; in_f = f[7:0];
                    #1;
                    if (in_ready) begin @(posedge clk); #1 in_valid = 1'b0; break; end
                end
            end else begin
                r = $fscanf(fd, "%h", b);
                if (pend) start_flush();
                pend = 1'b1; pend_b = b[0];
                lag_n = (lag == 0) ? 0 : int'($urandom % (lag + 1));
                if (lag_n == 0) start_flush();
            end
        end
        if (pend) start_flush();
        $fclose(fd);
        @(negedge clk);
        while (!idle) @(negedge clk);
        repeat (20) @(negedge clk);
        begin
            int left;
            left = 0;
            foreach (exq[k]) left = left + exq[k].size();
            if (left != 0) begin nerr = nerr + 1; $display("%0d expected jobs never came", left); end
        end
        $display("%s: %0d fragments, %0d jobs of %0d, %0d clocks, %0d errors: %s", prefix, nfrag, njobs, nexp,
                 cycle - c0, nerr, nerr == 0 ? "PASS" : "FAIL");
        $finish;
    end
endmodule
