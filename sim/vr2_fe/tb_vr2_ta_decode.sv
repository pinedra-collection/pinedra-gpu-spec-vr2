// tb_vr2_ta_decode.sv - vr2_ta_decode against the model's tokens (tools/vr2/fe_trace.py), the input's valid and the
// output's ready switched at random so every handshake is exercised. +beats=FILE +tokens=FILE +seed=N

module tb_vr2_ta_decode;
    logic clk = 1'b0, rst = 1'b1;
    always #5 clk = ~clk;

    logic         in_valid, in_ready, out_valid, out_ready;
    logic [63:0]  in_data;
    logic [2:0]   out_tag;
    logic [4:0]   out_k;
    logic [31:0]  out_word;
    int           etag = 0, en = 0;              // the model's token being compared
    logic [31:0]  ew [32];

    logic idle;
    logic clear = 1'b0;
    vr2_ta_decode dut (.*);

    logic [63:0] beats [];
    int nb = 0, bi = 0, fd_tok, ntok = 0, nerr = 0, quiet = 0, seed = 1;
    string fb, ft;
    logic go = 1'b0, rdy = 1'b0;

    initial begin
        int fd, r;
        if (!$value$plusargs("beats=%s", fb)) fb = "t.beats";
        if (!$value$plusargs("tokens=%s", ft)) ft = "t.tokens";
        if ($value$plusargs("seed=%d", seed)) r = $urandom(seed);
        fd = $fopen(fb, "r");
        if (fd == 0) begin $display("no %s", fb); $finish; end
        r = $fscanf(fd, "%d", nb);
        beats = new[nb];
        for (int k = 0; k < nb; k++) r = $fscanf(fd, "%h", beats[k]);
        $fclose(fd);
        fd_tok = $fopen(ft, "r");
        if (fd_tok == 0) begin $display("no %s", ft); $finish; end
        repeat (4) @(posedge clk);
        rst = 1'b0;
    end

    always @(posedge clk) begin
        go  <= ($urandom % 4) != 0;
        rdy <= ($urandom % 3) != 0;
    end
    assign in_valid  = !rst && go && bi < nb;
    assign in_data   = (bi < nb) ? beats[bi] : 64'd0;
    assign out_ready = rdy;

    always @(posedge clk) begin
        if (!rst && in_valid && in_ready) bi <= bi + 1;
        if (!rst && out_valid && out_ready) begin
            int r, n;
            quiet <= 0;
            if (out_k == 5'd0) begin
                r = $fscanf(fd_tok, "%h %h", etag, en);
                if (r != 2) begin
                    nerr = nerr + 1;
                    if (nerr <= 10) $display("token %0d: tag %0d, the model has no more", ntok, out_tag);
                    etag = int'(out_tag); en = 0;
                end else if (etag != int'(out_tag)) begin
                    nerr = nerr + 1;
                    if (nerr <= 10) $display("token %0d: tag %0d, the model's %0d", ntok, out_tag, etag);
                end
                for (int k = 0; k < en; k++) r = $fscanf(fd_tok, "%h", ew[k]);
            end
            // the token's words (EOL: one word, the model's none)
            if (int'(out_k) < en && out_word !== ew[out_k]) begin
                nerr = nerr + 1;
                if (nerr <= 10) $display("token %0d (tag %0d) word %0d: %08x, the model's %08x", ntok, etag, out_k, out_word,
                                         ew[out_k]);
            end
            n = (etag == 0) ? 1 : en;
            if (int'(out_k) + 1 == n) ntok = ntok + 1;
            else if (int'(out_k) + 1 > n) begin
                nerr = nerr + 1;
                if (nerr <= 10) $display("token %0d (tag %0d): word %0d, the model's has %0d", ntok, etag, out_k, n);
            end
        end else if (!rst && bi >= nb) begin
            quiet <= quiet + 1;
            if (quiet == 2000) begin
                int etag, en, r;
                if (!idle) begin nerr = nerr + 1; $display("not idle at the end"); end
                r = $fscanf(fd_tok, "%h %h", etag, en);
                if (r == 2) begin
                    nerr = nerr + 1;
                    $display("the model has more tokens after %0d (next tag %0d)", ntok, etag);
                end
                $display("%s: %0d beats, %0d tokens, %0d errors: %s", fb, nb, ntok, nerr, nerr == 0 ? "PASS" : "FAIL");
                $finish;
            end
        end
    end
endmodule
