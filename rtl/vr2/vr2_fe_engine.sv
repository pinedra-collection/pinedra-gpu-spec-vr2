// vr2_fe_engine.sv - Pinedra GPU SPEC VR2: the front end's arithmetic engine (doc/VR2_RTL.md §1 step 6, R3). It runs
// the microcode of tools/vr2/fe_ucode.py (rom: vr2_fe_rom.hex, vr2_fe_ops.svh) on the decoder's tokens
// (vr2_ta_decode.sv) and gives the triangles at setup's input, bit for bit as the model (render.py's fe_trace).
//
// Timing is the microcode's: every result is written a fixed number of clocks after its instruction issues, and each
// instruction carries the clocks it waits before it issues (fe_ucode.py schedule()), so there is no scoreboard:
//   T     issue: the read addresses go to the register file, sequencer instructions act, a branch redirects the fetch
//   T+1   the register file's read
//   T+2   the operands into their registers
//   T+3   the units start; compares set the flags and the sticky bits at the end of T+3; a division starts
//   T+10  the result is written (registers, the token's words, the output buffer)
// A taken branch, a call or a return: the next instruction issues at T+2 (the ROM's read). The divider's QR from T+31.
//
// Tokens: a header sets the state (culling, flat shading, table fog) and passes on; a TRI, MVT or SPR token is loaded
// into the token bank the running program does not use (its words into r0 up and into the output buffer's slots),
// and its program starts when the one before has ended. EMIT starts the copier, which puts the output buffer's slots
// into the output FIFO, a slot a clock.
//
// Output: 32-bit words, the first of a token flagged and tagged (1 HDR, 2 MVH, 6 DRAW, 7 VDRAW).

module vr2_fe_engine #(
    parameter ROM_FILE = "vr2_fe_rom.hex"
) (
    input  logic         clk,
    input  logic         rst,
    // the frame's constants
    input  logic [31:0]  tiny,               // FPU_CULL_VAL by Pinedra's rules
    input  logic [31:0]  dens,               // the fog density as binary32
    input  logic         tab_we,             // FOG_TABLE, two entries a write: 2k in [15:0], 2k + 1 in [31:16] (an entry:
    input  logic [5:0]   tab_addr,           // bits 15-8 its start, 7-0 its end)
    input  logic [31:0]  tab_data,
    // the decoder's tokens, a word a clock (valid/ready a word: valid, once raised, stays until the word is taken; the
    // token's tag with each word, in_k the word's index)
    input  logic         in_valid,
    output logic         in_ready,
    input  logic [2:0]   in_tag,
    input  logic [4:0]   in_k,
    input  logic [31:0]  in_word,
    // the triangles
    output logic         out_valid,
    input  logic         out_ready,
    output logic         out_first,
    output logic [2:0]   out_tag,
    output logic [31:0]  out_word,
    output logic         idle                // no token held, no program running, nothing to copy or to give out
);
    `include "vr2_fe_ops.svh"

    localparam logic [2:0] MD_D = 3'd0, MD_SI = 3'd1, MD_SJ = 3'd2, MD_DK = 3'd3, MD_OB = 3'd4, MD_OBO = 3'd5;
    localparam logic [31:0] GUARD = 32'h4580_0000, FAR = 32'h5F80_0000;

    // ------------------------------------------------------------------ microcode ROM, fetch
    (* ramstyle = "M10K" *) logic [71:0] rom [1024];
    initial $readmemh(ROM_FILE, rom);

    logic [10:0] fa;                         // the ROM's address register
    logic        fa_v;
    logic [71:0] ir;                         // the ROM's output register: the instruction at issue
    logic [10:0] ir_pc;
    logic        ir_v;
    logic [6:0]  age;                        // clocks the instruction has been at issue

    wire [4:0]  i_op   = ir[4:0];
    wire [8:0]  i_d    = ir[13:5];
    wire [8:0]  i_a    = ir[22:14];
    wire [8:0]  i_b    = ir[31:23];
    wire [2:0]  i_md   = ir[34:32];
    wire [1:0]  i_ma   = ir[36:35];
    wire [1:0]  i_mb   = ir[38:37];
    wire [9:0]  i_imm  = ir[48:39];
    wire [4:0]  i_cond = ir[53:49];
    wire [10:0] i_tgt  = ir[64:54];
    wire [6:0]  i_wait = ir[71:65];

    logic        running;
    logic        cur_bank;                   // the running program's token bank
    // sequencer state
    logic [3:0]  xi, xj, xk, xo, xn;
    logic        xs;                         // the buffers: 0 source at 128, 1 source at 256
    logic [10:0] stack [4];
    logic [1:0]  sp;
    logic        f_lt, f_eq, f_gt, s_s, s_p, s_u;
    logic [1:0]  st_cull;
    logic        st_flat, st_fog;

    // ------------------------------------------------------------------ issue
    function automatic logic [8:0] raddr(input logic [8:0] f, input logic [1:0] m, input logic s,
                                         input logic [3:0] i, input logic [3:0] j);
        case (m)
            2'd1: return {s ? 2'b10 : 2'b01, i[2:0], f[3:0]};      // the source buffer's vertex I
            2'd2: return {s ? 2'b10 : 2'b01, j[2:0], f[3:0]};      // its vertex J
            default: return f;
        endcase
    endfunction

    // the output slot a write to r0-r21 also lands in: r0 slot 0, r[1 + 7k + f] slot 1 + 8k + f (a table, no divider)
    function automatic logic [4:0] mirror(input logic [8:0] a);
        case (a[4:0])
            5'd0: return 5'd0;
            5'd1: return 5'd1;   5'd2: return 5'd2;   5'd3: return 5'd3;   5'd4: return 5'd4;
            5'd5: return 5'd5;   5'd6: return 5'd6;   5'd7: return 5'd7;
            5'd8: return 5'd9;   5'd9: return 5'd10;  5'd10: return 5'd11; 5'd11: return 5'd12;
            5'd12: return 5'd13; 5'd13: return 5'd14; 5'd14: return 5'd15;
            5'd15: return 5'd17; 5'd16: return 5'd18; 5'd17: return 5'd19; 5'd18: return 5'd20;
            5'd19: return 5'd21; 5'd20: return 5'd22; default: return 5'd23;
        endcase
    endfunction

    logic cond_true;
    always_comb begin
        case (i_cond)
            CC_AL:    cond_true = 1'b1;
            CC_EQ:    cond_true = f_eq;
            CC_NE:    cond_true = !f_eq;
            CC_LT:    cond_true = f_lt;
            CC_LE:    cond_true = f_lt || f_eq;
            CC_GT:    cond_true = f_gt;
            CC_GE:    cond_true = f_gt || f_eq;
            CC_CULL0: cond_true = st_cull == 2'd0;
            CC_CULL2: cond_true = st_cull == 2'd2;
            CC_CULL3: cond_true = st_cull == 2'd3;
            CC_FLAT:  cond_true = st_flat;
            CC_NFLAT: cond_true = !st_flat;
            CC_FOG:   cond_true = st_fog;
            CC_NFOG:  cond_true = !st_fog;
            CC_S:     cond_true = s_s;
            CC_P:     cond_true = s_p;
            default:  cond_true = s_u;       // CC_U
        endcase
    end

    wire issue = running && ir_v && age >= i_wait;
    wire taken = issue && ((i_op == OP_BR && cond_true) || i_op == OP_CALL || i_op == OP_RET);
    wire [10:0] redirect_to = (i_op == OP_RET) ? stack[sp - 2'd1] : i_tgt;
    logic start;                             // a program starts (the loader's side, below)
    logic [10:0] start_pc;

    // the ROM's read, alone in its block (address register fa, output register ir with its enable): an M10K
    wire advance = !start && !taken && !(issue && i_op == OP_END) && (issue || !ir_v);
    always_ff @(posedge clk) if (advance) ir <= rom[fa];

    always_ff @(posedge clk) begin
        if (start) begin
            fa <= start_pc; fa_v <= 1'b1; ir_v <= 1'b0;
        end else if (taken) begin
            fa <= redirect_to; fa_v <= 1'b1; ir_v <= 1'b0;
        end else if (issue && i_op == OP_END) begin
            fa_v <= 1'b0; ir_v <= 1'b0;
        end else if (advance) begin
            ir_pc <= fa; ir_v <= fa_v; fa <= fa + 11'd1; age <= 7'd0;
        end else
            age <= age + 7'd1;
        if (issue) begin
            case (i_op)
                OP_SETX: case (i_d[2:0]) 3'd0: xi <= i_imm[3:0]; 3'd1: xj <= i_imm[3:0]; 3'd2: xk <= i_imm[3:0];
                                         3'd3: xo <= i_imm[3:0]; default: xn <= i_imm[3:0]; endcase
                OP_INCX: case (i_d[2:0]) 3'd0: xi <= xi + 4'd1; 3'd1: xj <= xj + 4'd1; 3'd2: xk <= xk + 4'd1;
                                         3'd3: xo <= xo + 4'd1; default: xn <= xn + 4'd1; endcase
                OP_CPYJI:  xj <= xi;
                OP_NFROMK: xn <= xk;
                OP_JFROMN: xj <= xn - 4'd1;
                OP_SWAP:   xs <= !xs;
                OP_CALL:   begin stack[sp] <= ir_pc + 11'd1; sp <= sp + 2'd1; end
                OP_RET:    sp <= sp - 2'd1;
                default: ;
            endcase
        end
        if (start) begin
            xi <= '0; xj <= '0; xk <= '0; xo <= '0; xn <= '0; xs <= 1'b0; sp <= '0;
        end
        if (rst) begin
            fa_v <= 1'b0; ir_v <= 1'b0; age <= '0;
        end
    end

    // ------------------------------------------------------------------ the issued instruction down the pipeline
    // read addresses, the destination, what the result is
    typedef struct packed {
        logic       v;
        logic [4:0] op;
        logic [9:0] imm;
        logic [8:0] ra, rb;
        logic       wr_rf;                   // a register (r0-r21 or r64 up, direct or a buffer's vertex)
        logic [8:0] wa;
        logic       wr_ob;                   // the output buffer's slot
        logic [4:0] slot;
        logic [3:0] xa, xb;                  // ICMPN's operands
    } stage_t;
    stage_t s0;

    wire [8:0] ia = raddr(i_a, i_ma, xs, xi, xj);
    wire [8:0] ib = (i_op == OP_CULL) ? 9'd32 : raddr(i_b, i_mb, xs, xi, xj);
    wire [8:0] id = (i_md == MD_DK) ? {xs ? 2'b01 : 2'b10, xk[2:0], i_d[3:0]} : i_d;
    wire result_op = i_op == OP_FADD || i_op == OP_FSUB || i_op == OP_FMUL || i_op == OP_CVT || i_op == OP_FOG ||
                     i_op == OP_BYTEF || i_op == OP_CLAMP || i_op == OP_SHLOR || i_op == OP_MOV || i_op == OP_MOVI;

    always_ff @(posedge clk) begin
        s0.v      <= issue;
        s0.op     <= i_op;
        s0.imm    <= i_imm;
        s0.ra     <= ia;
        s0.rb     <= ib;
        s0.wr_rf  <= issue && result_op && (i_md == MD_D || i_md == MD_DK);
        s0.wa     <= id;
        s0.wr_ob  <= issue && result_op && (i_md == MD_OB || i_md == MD_OBO ||
                                            (i_md == MD_D && i_d < 9'd22));
        s0.slot   <= (i_md == MD_OB) ? i_d[4:0] : (i_md == MD_OBO) ? i_d[4:0] + {xo[1:0], 3'd0} : mirror(i_d);
        s0.xa     <= (i_a[2:0] == 3'd0) ? xi : (i_a[2:0] == 3'd1) ? xj : (i_a[2:0] == 3'd2) ? xk :
                     (i_a[2:0] == 3'd3) ? xo : xn;
        s0.xb     <= (i_mb == 2'd1) ? i_imm[3:0] : (i_b[2:0] == 3'd0) ? xi : (i_b[2:0] == 3'd1) ? xj :
                     (i_b[2:0] == 3'd2) ? xk : (i_b[2:0] == 3'd3) ? xo : xn;
        if (rst) s0.v <= 1'b0;
    end

    // ------------------------------------------------------------------ register file, token banks, output buffers
    // main registers (r64 up used), two copies for two read ports; written at the end of T+10
    (* ramstyle = "M10K" *) logic [31:0] rf_a [512];
    (* ramstyle = "M10K" *) logic [31:0] rf_b [512];
    // the token's words, two banks, each with a copy a read port
    (* ramstyle = "MLAB" *) logic [31:0] tk0a [32];
    (* ramstyle = "MLAB" *) logic [31:0] tk0b [32];
    (* ramstyle = "MLAB" *) logic [31:0] tk1a [32];
    (* ramstyle = "MLAB" *) logic [31:0] tk1b [32];
    // the output buffers, one a bank
    (* ramstyle = "MLAB" *) logic [31:0] ob0 [32];
    (* ramstyle = "MLAB" *) logic [31:0] ob1 [32];
    // the fog table
    (* ramstyle = "MLAB" *) logic [31:0] fogt [64];

    logic        wb_rf, wb_ob;
    logic [8:0]  wb_a;
    logic [4:0]  wb_slot;
    logic [31:0] wb_d;
    // the loader's writes (the other bank)
    logic        ld_we;
    logic        ld_bank;
    logic [4:0]  ld_a;
    logic [31:0] ld_d;
    logic        ld_ob;
    logic [4:0]  ld_slot;
    // the copier's reads
    logic        cp_bank;
    logic [4:0]  cp_a;

    logic [31:0] rf_qa, rf_qb, tk0_qa, tk0_qb, tk1_qa, tk1_qb, ob0_q, ob1_q;
    logic [8:0]  rd_a1, rd_b1;               // T+1: the read addresses
    always_ff @(posedge clk) begin
        if (wb_rf && wb_a >= 9'd64) begin rf_a[wb_a] <= wb_d; rf_b[wb_a] <= wb_d; end
        rf_qa <= rf_a[s0.ra];
        rf_qb <= rf_b[s0.rb];
        // token banks: the running program's writes, or the loader's
        if ((wb_rf && wb_a < 9'd32 && cur_bank == 1'b0) || (ld_we && ld_bank == 1'b0)) begin
            tk0a[(ld_we && ld_bank == 1'b0) ? ld_a : wb_a[4:0]] <= (ld_we && ld_bank == 1'b0) ? ld_d : wb_d;
            tk0b[(ld_we && ld_bank == 1'b0) ? ld_a : wb_a[4:0]] <= (ld_we && ld_bank == 1'b0) ? ld_d : wb_d;
        end
        if ((wb_rf && wb_a < 9'd32 && cur_bank == 1'b1) || (ld_we && ld_bank == 1'b1)) begin
            tk1a[(ld_we && ld_bank == 1'b1) ? ld_a : wb_a[4:0]] <= (ld_we && ld_bank == 1'b1) ? ld_d : wb_d;
            tk1b[(ld_we && ld_bank == 1'b1) ? ld_a : wb_a[4:0]] <= (ld_we && ld_bank == 1'b1) ? ld_d : wb_d;
        end
        tk0_qa <= tk0a[s0.ra[4:0]];
        tk0_qb <= tk0b[s0.rb[4:0]];
        tk1_qa <= tk1a[s0.ra[4:0]];
        tk1_qb <= tk1b[s0.rb[4:0]];
        // output buffers
        if ((wb_ob && cur_bank == 1'b0) || (ld_we && ld_ob && ld_bank == 1'b0))
            ob0[(ld_we && ld_ob && ld_bank == 1'b0) ? ld_slot : wb_slot] <= (ld_we && ld_ob && ld_bank == 1'b0) ? ld_d : wb_d;
        if ((wb_ob && cur_bank == 1'b1) || (ld_we && ld_ob && ld_bank == 1'b1))
            ob1[(ld_we && ld_ob && ld_bank == 1'b1) ? ld_slot : wb_slot] <= (ld_we && ld_ob && ld_bank == 1'b1) ? ld_d : wb_d;
        ob0_q <= ob0[cp_a];
        ob1_q <= ob1[cp_a];
        if (tab_we) fogt[tab_addr] <= tab_data;
        rd_a1 <= s0.ra;
        rd_b1 <= s0.rb;
    end

    // ------------------------------------------------------------------ T+1 -> T+2: operands
    stage_t s1, s2;
    logic [31:0] oa, ob;                     // T+2..: the operands
    logic [31:0] qr;                         // the divider's result
    function automatic logic [31:0] pick(input logic [8:0] a, input logic [31:0] rf, input logic [31:0] t0,
                                         input logic [31:0] t1, input logic bank, input logic [31:0] q,
                                         input logic [31:0] ti, input logic [31:0] de);
        if (a < 9'd32) return bank ? t1 : t0;
        case (a)
            9'd32: return ti;
            9'd33: return de;
            9'd34: return GUARD;
            9'd35: return GUARD | 32'h8000_0000;
            9'd36: return 32'd0;
            9'd37: return 32'd1;
            9'd63: return q;
            default: return rf;
        endcase
    endfunction
    always_ff @(posedge clk) begin
        s1 <= s0;
        s2 <= s1;
        oa <= pick(rd_a1, rf_qa, tk0_qa, tk1_qa, cur_bank, qr, tiny, dens);
        ob <= pick(rd_b1, rf_qb, tk0_qb, tk1_qb, cur_bank, qr, tiny, dens);
        if (rst) begin s1.v <= 1'b0; s2.v <= 1'b0; end
    end

    // ------------------------------------------------------------------ T+3: compares, flags, sticky bits
    function automatic logic [31:0] fkey(input logic [31:0] w);   // binary32's order as unsigned
        return w[31] ? ~w : (w | 32'h8000_0000);
    endfunction
    always_ff @(posedge clk) begin
        if (s2.v) begin
            case (s2.op)
                OP_FCMP: begin
                    f_lt <= fkey(oa) < fkey(ob); f_eq <= oa == ob; f_gt <= fkey(oa) > fkey(ob);
                end
                OP_FCMPA: begin
                    f_lt <= oa[30:0] < ob[30:0]; f_eq <= oa[30:0] == ob[30:0]; f_gt <= oa[30:0] > ob[30:0];
                end
                OP_ICMP: begin
                    f_lt <= oa < ob; f_eq <= oa == ob; f_gt <= oa > ob;
                end
                OP_ICMPN: begin
                    f_lt <= s2.xa < s2.xb; f_eq <= s2.xa == s2.xb; f_gt <= s2.xa > s2.xb;
                end
                OP_CULL: begin                // oa the doubled area, ob the threshold
                    f_lt <= 1'b0; f_gt <= 1'b0;
                    f_eq <= oa[30:0] == '0 ||
                            (st_cull != 2'd0 && fkey({1'b0, oa[30:0]}) < fkey(ob)) ||
                            (st_cull == 2'd2 && oa[31]) ||
                            (st_cull == 2'd3 && !oa[31]);
                end
                OP_GCHK: begin
                    if (oa[30:0] > GUARD[30:0] || ob[30:0] > GUARD[30:0]) s_s <= 1'b1;
                    if (oa[30:0] >= FAR[30:0] || ob[30:0] >= FAR[30:0]) s_u <= 1'b1;
                end
                OP_PCHK: if (oa[31] || oa[30:0] == '0) s_p <= 1'b1;
                OP_CLRS: begin s_s <= 1'b0; s_p <= 1'b0; s_u <= 1'b0; end
                default: ;
            endcase
        end
        if (start) begin
            f_lt <= 1'b0; f_eq <= 1'b0; f_gt <= 1'b0; s_s <= 1'b0; s_p <= 1'b0; s_u <= 1'b0;
        end
    end

    // ------------------------------------------------------------------ T+3 to T+10: the units
    // binary32 add (7 clocks) and multiply (5, then 2 more)
    logic [31:0] add_r, mul_r, mul_d1, mul_d2;
    f32_add u_add (.clk, .a(oa), .b(s2.op == OP_FSUB ? (ob ^ 32'h8000_0000) : ob), .r(add_r));
    f32_mul u_mul (.clk, .a(oa), .b(ob), .r(mul_r));
    always_ff @(posedge clk) begin mul_d1 <= mul_r; mul_d2 <= mul_d1; end

    // the divider: from T+3, its result held in QR
    logic        div_done;
    logic [31:0] div_r;
    f32_div u_div (.clk, .rst, .start(s2.v && s2.op == OP_FDIV), .a(oa), .b(ob), .done(div_done), .r(div_r));
    assign qr = div_r;

    // CVT: a x 2^imm rounded to an integer, ties to even, saturated to 32 bits (3 clocks)
    logic        cv_sat1, cv_neg1, cv_zero1;
    logic signed [9:0] cv_sh1;
    logic [23:0] cv_m1;
    logic [31:0] cv_int2;
    logic        cv_g2, cv_st2, cv_sat2, cv_neg2;
    logic [31:0] cv_r3;
    always_ff @(posedge clk) begin
        // 1: unpack; v = m x 2^sh
        cv_neg1  <= oa[31];
        cv_zero1 <= oa[30:23] == 8'd0;
        cv_m1    <= {1'b1, oa[22:0]};
        cv_sh1   <= $signed({2'b00, oa[30:23]}) - 10'sd150 + $signed({6'd0, s2.imm[3:0]});
        cv_sat1  <= $signed({2'b00, oa[30:23]}) - 10'sd150 + $signed({6'd0, s2.imm[3:0]}) >= 10'sd8;
        // 2: shift
        cv_neg2 <= cv_neg1;
        cv_sat2 <= cv_sat1 && !cv_zero1;
        if (cv_zero1 || cv_sh1 <= -10'sd26) begin
            cv_int2 <= '0; cv_g2 <= 1'b0; cv_st2 <= 1'b0;
        end else if (cv_sh1 >= 10'sd0) begin
            cv_int2 <= {8'd0, cv_m1} << cv_sh1[2:0]; cv_g2 <= 1'b0; cv_st2 <= 1'b0;
        end else begin
            logic [4:0] n;
            logic [49:0] w;
            n = 5'(-cv_sh1);
            w = {cv_m1, 26'd0} >> n;                 // the integer part in 49-26, the guard 25, below it the sticky
            cv_int2 <= {8'd0, w[49:26]};
            cv_g2   <= w[25];
            cv_st2  <= w[24:0] != '0;
        end
        // 3: round, sign, saturate
        begin
            logic [31:0] m;
            m = cv_int2 + {31'd0, cv_g2 & (cv_st2 | cv_int2[0])};
            cv_r3 <= cv_sat2 ? (cv_neg2 ? 32'h8000_0000 : 32'h7FFF_FFFF) : (cv_neg2 ? -m : m);
        end
    end

    // FOG: 255 - the table's amount at q (render.py fog_amount_pairs), 5 clocks
    logic [6:0]  fg_i1;
    logic [18:0] fg_r1, fg_r2;
    logic [15:0] fg_t3;
    logic signed [8:0]  fg_d4;
    logic [7:0]  fg_hi4, fg_hi5;
    logic [18:0] fg_rr4;
    logic signed [28:0] fg_p5;
    logic [7:0]  fg_out6;
    always_ff @(posedge clk) begin
        // 1: q clamped to [1, 256): the entry and the fraction
        begin
            logic [31:0] q;
            q = oa;
            if (q[31] || q < 32'h3F80_0000) q = 32'h3F80_0000;
            if (q >= 32'h4380_0000) q = 32'h437F_FFFF;
            fg_i1 <= {3'(q[30:23] - 8'd127), q[22:19]};   // 16 (e - 127) + bits 22-19, e - 127 in 0..7
            fg_r1 <= q[18:0];
        end
        // 2: the table's entry (fg_i1 its registered address) beside its fraction
        fg_t3 <= fg_i1[0] ? fogt[fg_i1[6:1]][31:16] : fogt[fg_i1[6:1]][15:0];
        fg_r2 <= fg_r1;
        // 3: hi, lo - hi, and the fraction of the same q
        fg_hi4 <= fg_t3[15:8];
        fg_d4  <= $signed({1'b0, fg_t3[7:0]}) - $signed({1'b0, fg_t3[15:8]});
        fg_rr4 <= fg_r2;
        // 5: (lo - hi) r, alone in its register
        fg_p5  <= fg_d4 * $signed({1'b0, fg_rr4});
        fg_hi5 <= fg_hi4;
        // 6: (hi 2^19 + (lo - hi) r + 2^18) >> 19, then 255 minus it
        begin
            logic signed [29:0] sum;
            sum = $signed({3'd0, fg_hi5, 19'd0}) + fg_p5 + 30'sd262144;
            fg_out6 <= 8'd255 - sum[26:19];
        end
    end

    // the small operations (1 clock): BYTEF, CLAMP, SHLOR, MOV, MOVI
    logic [31:0] sm_r1;
    always_ff @(posedge clk) begin
        case (s2.op)
            OP_BYTEF: begin
                logic [7:0] v;
                logic [2:0] lz;
                logic [22:0] fr;
                v = oa[{s2.imm[1:0], 3'd0} +: 8];
                lz = v[7] ? 3'd0 : v[6] ? 3'd1 : v[5] ? 3'd2 : v[4] ? 3'd3 : v[3] ? 3'd4 : v[2] ? 3'd5 : v[1] ? 3'd6 : 3'd7;
                fr = {v, 15'd0} << (lz + 3'd1);      // the leading one shifted out: the fraction
                sm_r1 <= (v == 8'd0) ? 32'd0 : {1'b0, 8'd134 - {5'd0, lz}, fr};
            end
            OP_CLAMP: sm_r1 <= oa[31] ? 32'd0 : (oa > 32'd255) ? 32'd255 : oa;
            OP_SHLOR: sm_r1 <= {oa[23:0], ob[7:0]};
            OP_MOV: begin
                logic [31:0] v;
                v = (s2.imm[1:0] == 2'd1) ? {oa[31:16], 16'd0} : (s2.imm[1:0] == 2'd2) ? {oa[15:0], 16'd0} : oa;
                if (s2.imm[1:0] != 2'd0 && (v[30:23] == 8'd0 || (v[30:23] == 8'hFF && v[22:0] != '0))) v = 32'd0;
                sm_r1 <= v;
            end
            default: sm_r1 <= {22'd0, s2.imm};                 // MOVI
        endcase
    end

    // delay lines to T+10 for what is ready earlier, and the op down the pipeline
    // index k: the clock T+k the value is in (s2 and the operands in T+3; sm_r1 in T+4, cv_r3 in T+6, fg_out6 in T+8)
    stage_t sx [4:10];
    logic [31:0] sm_d [5:10];
    logic [31:0] cv_d [7:10];
    logic [7:0]  fg_d [9:10];
    always_ff @(posedge clk) begin
        sx[4] <= s2;
        for (int k = 5; k <= 10; k++) sx[k] <= sx[k - 1];
        sm_d[5] <= sm_r1;
        for (int k = 6; k <= 10; k++) sm_d[k] <= sm_d[k - 1];
        cv_d[7] <= cv_r3;
        for (int k = 8; k <= 10; k++) cv_d[k] <= cv_d[k - 1];
        fg_d[9] <= fg_out6;
        fg_d[10] <= fg_d[9];
        if (rst) for (int k = 4; k <= 10; k++) sx[k].v <= 1'b0;
    end

    // writeback, in clock T+10
    always_comb begin
        stage_t w;
        w = sx[10];
        case (w.op)
            OP_FADD, OP_FSUB: wb_d = add_r;
            OP_FMUL:          wb_d = mul_d2;
            OP_CVT:           wb_d = cv_d[10];
            OP_FOG:           wb_d = {24'd0, fg_d[10]};
            default:          wb_d = sm_d[10];
        endcase
        wb_rf   = w.v && w.wr_rf;
        wb_ob   = w.v && w.wr_ob;
        wb_a    = w.wa;
        wb_slot = w.slot;
    end

    // ------------------------------------------------------------------ the output: copier and FIFO
    logic        cp_busy;
    logic [4:0]  cp_n;
    logic [2:0]  cp_tag;
    logic        cp_v1, cp_v2, cp_first1, cp_first2;
    logic [2:0]  cp_tag1, cp_tag2;
    logic        f_wr;
    logic [35:0] f_din;
    logic [9:0]  f_count;
    logic [35:0] f_dout;
    logic        hdr_push;
    logic [31:0] hdr_word;
    logic        hdr_first;

    always_ff @(posedge clk) begin
        // EMIT at T: the copier reads slot k in clock T+1+k
        if (issue && i_op == OP_EMIT) begin
            cp_busy <= 1'b1; cp_bank <= cur_bank; cp_a <= 5'd0;
            cp_n <= (i_imm[1:0] == 2'd1) ? 5'd25 : 5'd10;
            cp_tag <= (i_imm[1:0] == 2'd1) ? 3'd6 : 3'd7;
        end else if (cp_busy) begin
            cp_a <= cp_a + 5'd1;
            if (cp_a + 5'd1 == cp_n) cp_busy <= 1'b0;
        end
        cp_v1 <= cp_busy; cp_first1 <= cp_a == 5'd0; cp_tag1 <= cp_tag;
        cp_v2 <= cp_v1;   cp_first2 <= cp_first1;     cp_tag2 <= cp_tag1;
        if (rst) begin cp_busy <= 1'b0; cp_v1 <= 1'b0; cp_v2 <= 1'b0; end
    end
    logic cp_bank2, cp_bank1;
    always_ff @(posedge clk) begin cp_bank1 <= cp_bank; cp_bank2 <= cp_bank1; end
    assign f_wr  = cp_v1 || hdr_push;
    assign f_din = cp_v1 ? {cp_first1, cp_tag1, cp_bank1 ? ob1_q : ob0_q} : {hdr_first, in_tag, hdr_word};

    sync_fifo #(.W(36), .DEPTH(512)) u_out (
        .clk, .rst, .wr(f_wr), .din(f_din), .pop(out_valid && out_ready),
        .dout(f_dout), .dvalid(out_valid), .count(f_count)
    );
    assign out_first = f_dout[35];
    assign out_tag   = f_dout[34:32];
    assign out_word  = f_dout[31:0];

    // ------------------------------------------------------------------ the loader
    // a token's words: TRI 22, MVT 10, SPR 17; the floats among them read by Pinedra's rules
    logic        pend_v, pend_bank;
    logic        ld_target;                  // the bank the next token loads into
    logic [2:0]  pend_tag;
    logic        loading, hdr_busy;          // a program's token's words after its first; a header's
    function automatic logic is_float(input logic [2:0] tag, input logic [4:0] k);
        case (tag)
            3'd3: return (k >= 5'd1 && k <= 5'd5) || (k >= 5'd8 && k <= 5'd12) || (k >= 5'd15 && k <= 5'd19);
            3'd4: return k >= 5'd1 && k <= 5'd9;
            3'd5: return k >= 5'd1 && k <= 5'd11;
            default: return 1'b0;
        endcase
    endfunction
    function automatic logic [31:0] flush(input logic [31:0] w);
        return (w[30:23] == 8'd0 || (w[30:23] == 8'hFF && w[22:0] != '0)) ? 32'd0 : w;
    endfunction

    wire [4:0] tok_n = (in_tag == 3'd3) ? 5'd22 : (in_tag == 3'd4) ? 5'd10 : 5'd17;
    wire       tok_prog = in_tag == 3'd3 || in_tag == 3'd4 || in_tag == 3'd5;
    wire       free = !running && !pend_v;      // a program may start (a header or a constant token taken)
    // a program's token may load into ld_bank when none waits and the copier is not reading that bank
    wire       can_load = !pend_v && !(cp_busy && cp_bank == ld_target) && !(cp_v1 && cp_bank1 == ld_target) &&
                          !(running && cur_bank == ld_target);
    wire       out_room = f_count < 10'd200;

    // the word taken in one clock, read by Pinedra's rules in the next, written in the third (ld_*: the write)
    logic        lp_we, lp_bank, lp_fl, lp_ob;
    logic [4:0]  lp_a, lp_slot;
    logic [31:0] lp_d;
    wire         take   = in_valid && in_ready;
    wire         tk_ld  = take && tok_prog;
    wire         tk_end = tk_ld && in_k + 5'd1 == tok_n;   // a program's token's last word
    always_ff @(posedge clk) begin
        lp_we   <= tk_ld;
        lp_bank <= ld_target;
        lp_a    <= in_k;
        lp_d    <= in_word;
        lp_fl   <= is_float(in_tag, in_k);
        lp_ob   <= in_k < 5'd22;
        lp_slot <= mirror({4'd0, in_k});
        ld_we   <= lp_we;
        ld_bank <= lp_bank;
        ld_a    <= lp_a;
        ld_d    <= lp_fl ? flush(lp_d) : lp_d;
        ld_ob   <= lp_ob;
        ld_slot <= lp_slot;
        if (rst) begin lp_we <= 1'b0; ld_we <= 1'b0; end
    end
    // a program's token from word 0 once a bank is free; a header's (a polygon's or a modifier volume's) from word 0
    // when nothing runs or waits and the copier is done, its words out as they come; EOL and others at once
    always_comb begin
        in_ready = 1'b0;
        if (in_valid) begin
            if (tok_prog) in_ready = loading || (in_k == 5'd0 && can_load);
            else if (in_tag == 3'd1 || in_tag == 3'd2)
                in_ready = (in_k == 5'd0) ? (!hdr_busy && free && !cp_busy && !cp_v1 && f_count < 10'd500) : hdr_busy;
            else in_ready = 1'b1;
        end
        hdr_push  = take && (in_tag == 3'd1 || in_tag == 3'd2);
        hdr_word  = in_word;
        hdr_first = in_k == 5'd0;
    end

    assign idle = !running && !pend_v && !loading && !lp_we && !ld_we && !hdr_busy && !cp_busy && !cp_v1 && !out_valid &&
                  f_count == '0;
    assign start    = !running && pend_v && out_room;   // a copier still busy: the schedule keeps EMIT behind it
    assign start_pc = (pend_tag == 3'd3) ? PC_TRI_TOKEN : (pend_tag == 3'd4) ? PC_MVT_TOKEN : PC_SPR_TOKEN;

    always_ff @(posedge clk) begin
        // a program's token: a word a clock
        if (tk_end) begin
            loading <= 1'b0; pend_v <= 1'b1; pend_tag <= in_tag; pend_bank <= ld_target; ld_target <= !ld_target;
        end else if (tk_ld)
            loading <= 1'b1;
        // a header: its state from its words 1-3 as they come
        if (take && in_tag == 3'd1) begin
            hdr_busy <= in_k != 5'd4;
            if (in_k == 5'd1) st_flat <= !in_word[1];                                       // PCW bit 1 clear
            if (in_k == 5'd2) st_cull <= in_word[27 +: 2];                                   // ISP bits 28-27
            if (in_k == 5'd3) st_fog  <= in_word[22 +: 2] == 2'd0 || in_word[22 +: 2] == 2'd3;   // TSP bits 23-22
        end
        if (take && in_tag == 3'd2) begin             // a modifier volume's header: list, PCW, ISP, out as they come
            hdr_busy <= in_k != 5'd2;
            if (in_k == 5'd2) st_cull <= in_word[27 +: 2];
        end
        // a program starts on the waiting token's bank, and ends at END
        if (start) begin
            running <= 1'b1; cur_bank <= pend_bank; pend_v <= 1'b0;
        end else if (issue && i_op == OP_END)
            running <= 1'b0;
        if (rst) begin
            loading <= 1'b0; pend_v <= 1'b0; ld_target <= 1'b0; running <= 1'b0; hdr_busy <= 1'b0; cur_bank <= 1'b0;
            st_cull <= '0; st_flat <= 1'b0; st_fog <= 1'b0;
        end
    end

`ifdef VR2_TRACE
    always @(posedge clk) begin
        if (start) $display("T start pc %0d bank %0d tag %0d", start_pc, pend_bank, pend_tag);
        if (issue) $display("T issue %0d", ir_pc);
        if (wb_rf || wb_ob) $display("T wb a %0d slot %0d rf %0d ob %0d bank %0d d %08x", wb_a, wb_slot, wb_rf, wb_ob, cur_bank, wb_d);
        if (ld_we) $display("T ld bank %0d a %0d d %08x", ld_bank, ld_a, ld_d);
    end
`endif
endmodule
