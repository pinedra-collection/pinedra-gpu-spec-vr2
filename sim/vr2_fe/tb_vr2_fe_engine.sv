// tb_vr2_fe_engine.sv - the front end's arithmetic engine against the executor's output (tools/vr2/fe_ucode.py stream,
// itself checked against the model): the decoder's tokens in (PREFIX.tokens), the frame's constants (PREFIX.frame), the
// output words compared with PREFIX.out; the input's valid and the output's ready switched at random.
// +prefix=PATH +seed=N

module tb_vr2_fe_engine;
    logic clk = 1'b0, rst = 1'b1;
    always #5 clk = ~clk;

    logic [31:0]  tiny, dens;
    logic         tab_we = 1'b0;
    logic [5:0]   tab_addr;
    logic [31:0]  tab_data;
    logic         in_valid, in_ready, out_valid, out_ready, out_first;
    logic [2:0]   in_tag, out_tag;
    logic [4:0]   in_k;
    logic [31:0]  in_word;
    logic [31:0]  tw [32];                   // the token being sent
    int           tn = 0;
    logic [31:0]  out_word;

    logic idle;
    vr2_fe_engine #(.ROM_FILE("../../rtl/vr2/vr2_fe_rom.hex")) dut (.*);

    string prefix;
    int fd_tok, fd_out, fd_dump = 0, seed = 1, ntok = 0, nout = 0, nerr = 0, quiet = 0;
    int e_tag, e_n, e_k = 0;                 // the expected token being compared, its next word
    longint first_cycle = -1, last_cycle = 0, cycle = 0;
    logic tok_have = 1'b0, tok_done = 1'b0, go = 1'b0, rdy = 1'b0, adv = 1'b0;
    logic advw = 1'b0;
    always @(negedge clk) begin
        if (adv) begin adv = 1'b0; next_token(); end
        else if (advw) begin advw = 1'b0; in_k = in_k + 5'd1; in_word = tw[in_k]; end
    end

    task automatic next_token();
        int tag, n, r;
        logic [31:0] w;
        r = $fscanf(fd_tok, "%h %h", tag, n);
        if (r != 2) begin tok_done = 1'b1; tok_have = 1'b0; return; end
        in_tag = tag[2:0];
        for (int k = 0; k < n; k++) begin r = $fscanf(fd_tok, "%h", w); tw[k] = w; end
        tn = (n == 0) ? 1 : n;
        if (n == 0) tw[0] = 32'd0;
        in_k = 5'd0; in_word = tw[0];
        tok_have = 1'b1;
    endtask

    initial begin
        int fd, r;
        logic [31:0] w;
        if (!$value$plusargs("prefix=%s", prefix)) prefix = "t";
        if ($value$plusargs("seed=%d", seed)) r = $urandom(seed);
        fd = $fopen({prefix, ".frame"}, "r");
        if (fd == 0) begin $display("no %s.frame", prefix); $finish; end
        r = $fscanf(fd, "%h %h", tiny, dens);
        repeat (2) @(posedge clk);
        for (int k = 0; k < 64; k++) begin
            logic [31:0] w2;
            r = $fscanf(fd, "%h", w);
            r = $fscanf(fd, "%h", w2);
            tab_we <= 1'b1; tab_addr <= 6'(k); tab_data <= {w2[15:0], w[15:0]};
            @(posedge clk);
        end
        tab_we <= 1'b0;
        $fclose(fd);
        begin
            string dump;
            if ($value$plusargs("dump=%s", dump)) fd_dump = $fopen(dump, "w");
        end
        fd_tok = $fopen({prefix, ".tokens"}, "r");
        fd_out = $fopen({prefix, ".out"}, "r");
        if (fd_tok == 0 || fd_out == 0) begin $display("no %s.tokens or .out", prefix); $finish; end
        next_token();
        repeat (2) @(posedge clk);
        rst = 1'b0;
    end

    // valid/ready a word: valid, once raised, stays until the word is taken; a new token comes after a random gap
    logic held = 1'b0;
    always @(posedge clk) begin
        go  <= ($urandom % 5) != 0;
        rdy <= ($urandom % 4) != 0;
        cycle <= cycle + 1;
        if (in_valid && !in_ready) held <= 1'b1;
        else if (in_valid && in_ready) held <= 1'b0;
    end
    assign in_valid  = !rst && tok_have && (go || held);
    assign out_ready = rdy;

    always @(posedge clk) begin
        if (!rst && in_valid && in_ready) begin
            if (first_cycle < 0) first_cycle = cycle;
            if (int'(in_k) + 1 == tn) begin
                ntok = ntok + 1;
                adv = 1'b1;                  // the next token at the falling edge: no race with the engine's sampling
            end else
                advw = 1'b1;                 // the next word likewise
        end
        if (!rst && out_valid && out_ready && fd_dump != 0) $fwrite(fd_dump, "%0d %0d %08x\n", out_first, out_tag, out_word);
        if (!rst && out_valid && out_ready) begin
            int r;
            logic [31:0] w;
            quiet <= 0;
            last_cycle = cycle;
            if (e_k == 0) begin
                r = $fscanf(fd_out, "%h %h", e_tag, e_n);
                if (r != 2) begin
                    nerr = nerr + 1;
                    if (nerr <= 10) $display("output word %0d: the executor has no more", nout);
                    e_n = 1;
                end else if (!out_first || int'(out_tag) != e_tag) begin
                    nerr = nerr + 1;
                    if (nerr <= 10) $display("token %0d: first %0d tag %0d, the executor's tag %0d", nout, out_first, out_tag, e_tag);
                end
            end else if (out_first) begin
                nerr = nerr + 1;
                if (nerr <= 10) $display("token %0d word %0d: a new token's first word", nout, e_k);
            end
            r = $fscanf(fd_out, "%h", w);
            if (out_word !== w) begin
                nerr = nerr + 1;
                if (nerr <= 10) $display("token %0d (tag %0d) word %0d: %08x, the executor's %08x", nout, e_tag, e_k, out_word, w);
            end
            e_k = e_k + 1;
            if (e_k == e_n) begin e_k = 0; nout = nout + 1; end
        end else if (!rst && tok_done) begin
            quiet <= quiet + 1;
            if (quiet == 5000) begin
                int r;
                if (!idle) begin nerr = nerr + 1; $display("not idle at the end"); end
                r = $fscanf(fd_out, "%h %h", e_tag, e_n);
                if (r == 2) begin
                    nerr = nerr + 1;
                    $display("the executor has more after %0d tokens out (next tag %0d)", nout, e_tag);
                end
                if (fd_dump != 0) $fclose(fd_dump);
                $display("%s: %0d tokens in, %0d out, %0d clocks, %0d errors: %s", prefix, ntok, nout,
                         last_cycle - first_cycle, nerr, nerr == 0 ? "PASS" : "FAIL");
                $finish;
            end
        end
    end
endmodule
