// vr2_tex_tap.sv - Pinedra GPU SPEC VR2: texel addresses and weights of one pixel at one level in the chip's layouts
// (doc/SPEC_VR2.md §5; model/pinedra/vr2/texture.py fetch_native, twiddled, _sample_level). As the GL core's tex_tap.sv
// (whose stages 1 to 4 it keeps: the level shift, the index and weights, the neighbours, the wrap), with the chip's
// layouts in place of Pinedra's blocks:
//
//   twiddled: t = (block << 2 lm) + interleave(j mod m, i mod m), m = 2^lm the shorter side of the level, block the
//             longer side's index over m, the interleave y0 x0 y1 x1 ... (bit b of j at 2b, of i at 2b + 1)
//   in rows:  t = j row + i (row: the texels a row, the width or TEXT_CONTROL's stride x 32); a YUV422 pair's t at its
//             first texel, i & ~1
//   bytes:    16 bpp and YUV pairs 2t, 8 bpp t, 4 bpp t / 2 (the nibble t & 1 beside)
//   address:  the level's byte address (in texture memory, or a VQ texture's virtual one: tex_unit) + the bytes
//
// Output, 7 clocks later: the four taps' line addresses and offsets (in rows the row's parity j & 1 in offset bit 0,
// as tex_cache's VR2 layouts take it), each tap's sub-texel bit (the 4-bit texel's nibble, the YUV pair's half i & 1),
// and the weights. Nearest filtering uses tap 0 only. Stages: 1 level shift, 2 index and weight, 3 neighbours and
// masks, 4 wrap, 5 twiddle and row products, 6 the texel's bytes, 7 the address.

module vr2_tex_tap (
    input  logic        clk,
    input  logic        valid_in,
    input  logic signed [47:0] u, v,
    input  logic [3:0]  level,
    input  logic        linear,
    input  logic [3:0]  log2w, log2h,
    input  logic [2:0]  cls,              // 0: 16 bpp twiddled, 1: 8 bpp, 2: 4 bpp, 3: 16 bpp in rows, 4: YUV pairs in rows
    input  logic [10:0] row,              // texels a row (in rows)
    input  logic [1:0]  wrap_s, wrap_t,
    input  logic [31:0] base,             // the level's byte address
    output logic        valid_out,
    output logic [25:0] line [4],         // taps 00, 10, 01, 11
    output logic [5:0]  offset [4],
    output logic        sub [4],
    output logic [7:0]  fu, fv
);
    typedef struct packed {
        logic       linear;
        logic [3:0] lw, lh;              // log2 of the level's size
        logic [2:0] cls;
        logic [10:0] row;
        logic [1:0] ws, wt;
        logic [31:0] base;
        logic [3:0] lm;                   // log2 of the shorter side (from stage 2 on)
        logic [9:0] msk;                  // its mask, 2^lm - 1
        logic       wlt;                  // the width the shorter
    } cfg_t;
    cfg_t c1, c2, c3, c4, c5, c6;
    logic v1_, v2_, v3_, v4_, v5_, v6_;
    logic signed [47:0] ul1, vl1;
    logic signed [32:0] i0_2, j0_2;
    logic [7:0]  fu2, fv2, fu3, fv3, fu4, fv4, fu5, fv5, fu6, fv6;
    logic signed [32:0] i0_3, i1_3, j0_3, j1_3;
    logic [11:0] mw3, mh3;               // W_l - 1, H_l - 1
    logic [11:0] iw4 [2], jw4 [2];       // wrapped indices
    logic [21:0] t5 [4];                 // twiddled: the texel index; rows: the row's start
    logic [11:0] i5 [4];
    logic        jp5 [4];
    logic [22:0] b6 [4];                 // the texel's bytes from the level's start
    logic        s6 [4], jp6 [4];

    function automatic logic [11:0] wrap(input logic [1:0] mode, input logic signed [32:0] i, input logic [11:0] mask);
        logic [11:0] j;
        logic [12:0] mask2;
        logic [12:0] k;
        case (mode)
            2'd0: return i[11:0] & mask;
            2'd1: return i[32] ? 12'd0 : (i[31:0] > 32'(mask)) ? mask : i[11:0];
            default: begin
                mask2 = {mask, 1'b1};                 // 2W - 1
                k = i[12:0] & mask2;
                j = (k > {1'b0, mask}) ? 12'(mask2 - k) : k[11:0];
                return j;
            end
        endcase
    endfunction

    // the interleave of the low lm bits of j (even bits) and i (odd bits)
    function automatic logic [19:0] interleave(input logic [9:0] i, input logic [9:0] j, input logic [3:0] lm);
        logic [19:0] r;
        r = '0;
        for (int b = 0; b < 10; b++)
            if (4'(b) < lm) begin r[2 * b] = j[b]; r[2 * b + 1] = i[b]; end
        return r;
    endfunction

    always_ff @(posedge clk) begin
        // 1: shift to the level
        ul1 <= u >>> level; vl1 <= v >>> level;
        c1.linear <= linear;
        c1.lw     <= (log2w > level) ? log2w - level : 4'd0;
        c1.lh     <= (log2h > level) ? log2h - level : 4'd0;
        c1.cls    <= cls;
        c1.row    <= row;
        c1.ws     <= wrap_s;
        c1.wt     <= wrap_t;
        c1.base   <= base;
        c1.lm     <= 4'd0; c1.msk <= 10'd0; c1.wlt <= 1'b0;
        v1_ <= valid_in;
        // 2: integer index and weight
        begin
            logic signed [48:0] ub, vb;
            ub = c1.linear ? (49'(ul1) - 49'sd32768) : 49'(ul1);
            vb = c1.linear ? (49'(vl1) - 49'sd32768) : 49'(vl1);
            i0_2 <= ub[48:16]; j0_2 <= vb[48:16];
            fu2 <= c1.linear ? ub[15:8] : 8'd0;
            fv2 <= c1.linear ? vb[15:8] : 8'd0;
        end
        c2 <= c1; v2_ <= v1_;
        c2.wlt <= c1.lw < c1.lh;
        c2.lm  <= (c1.lw < c1.lh) ? c1.lw : c1.lh;
        c2.msk <= 10'((11'd1 << ((c1.lw < c1.lh) ? c1.lw : c1.lh)) - 11'd1);
        // 3: neighbours and masks
        i0_3 <= i0_2; i1_3 <= i0_2 + 33'sd1; j0_3 <= j0_2; j1_3 <= j0_2 + 33'sd1;
        mw3 <= 12'((13'd1 << c2.lw) - 13'd1); mh3 <= 12'((13'd1 << c2.lh) - 13'd1);
        fu3 <= fu2; fv3 <= fv2; c3 <= c2; v3_ <= v2_;
        // 4: wrap
        iw4[0] <= wrap(c3.ws, i0_3, mw3); iw4[1] <= wrap(c3.ws, i1_3, mw3);
        jw4[0] <= wrap(c3.wt, j0_3, mh3); jw4[1] <= wrap(c3.wt, j1_3, mh3);
        fu4 <= fu3; fv4 <= fv3; c4 <= c3; v4_ <= v3_;
        // 5: the twiddled index, or the row's start (one product a row: taps 00 and 10 share j0, 01 and 11 j1). The
        // block part, the longer side's index over m times m squared, has nothing below bit 2 lm, where the interleave
        // is: an OR, not a sum
        for (int t = 0; t < 4; t++) begin
            logic [11:0] i, j;
            logic [9:0]  sel;
            i = iw4[t & 1]; j = jw4[t >> 1];
            sel = c4.wlt ? j[9:0] : i[9:0];
            if (c4.cls < 3'd3)
                t5[t] <= (22'(sel & ~c4.msk) << c4.lm) | 22'(interleave(i[9:0] & c4.msk, j[9:0] & c4.msk, 4'd10));
            else
                t5[t] <= 22'(j[9:0] * c4.row);
            i5[t] <= i;
            jp5[t] <= j[0];
        end
        fu5 <= fu4; fv5 <= fv4; c5 <= c4; v5_ <= v4_;
        // 6: the texel's bytes from the level's start, its sub-texel bit
        for (int t = 0; t < 4; t++) begin
            case (c5.cls)
                3'd0:    begin b6[t] <= 23'({t5[t], 1'b0}); s6[t] <= 1'b0; end
                3'd1:    begin b6[t] <= 23'(t5[t]); s6[t] <= 1'b0; end
                3'd2:    begin b6[t] <= 23'(t5[t] >> 1); s6[t] <= t5[t][0]; end
                3'd3:    begin b6[t] <= 23'({t5[t] + 22'(i5[t]), 1'b0}); s6[t] <= 1'b0; end
                default: begin b6[t] <= 23'({t5[t] + 22'({i5[t][11:1], 1'b0}), 1'b0}); s6[t] <= i5[t][0]; end
            endcase
            jp6[t] <= jp5[t];
        end
        fu6 <= fu5; fv6 <= fv5; c6 <= c5; v6_ <= v5_;
        // 7: the address
        for (int t = 0; t < 4; t++) begin
            logic [31:0] a;
            a = c6.base + 32'(b6[t]);
            line[t]   <= a[31:6];
            offset[t] <= {a[5:1], a[0] | (c6.cls >= 3'd3 && jp6[t])};
            sub[t]    <= s6[t];
        end
        fu <= fu6; fv <= fv6; valid_out <= v6_;
    end
endmodule
