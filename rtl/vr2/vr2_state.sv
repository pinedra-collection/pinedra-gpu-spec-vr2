// vr2_state.sv - Pinedra GPU SPEC VR2: a polygon header's control words as a Pinedra state snapshot (doc/VR2_RTL.md
// §1 item 7 and step 6d, R2; doc/CORE.md §4; model/pinedra/vr2/render.py raster(), texture.py native_desc()).
//
// A header (list, PCW, ISP/TSP, TSP, TCW) that differs from the one before in what the drawing reads gets a snapshot of
// its own, 32 beats into the frame's state table (bin_base + 256 bytes an index; the index the triangles carry has
// their list's class in bits 13:12 for the binner). The indices count down from 4,095
// (the command processor's count up from 0 in the same table: they meet only past 4,096 snapshots a frame); at 2,048
// the last is used again (a frame of more state changes draws some with the wrong state: none known).
//
// What the snapshot holds (registers as SPEC §7.3, the texture descriptor in VR2's own layout):
//   FOG         [0] the table's fog, [1] table 2's; FOG_COLOR FOG_COL_RAM
//   STENCIL     opaque and punch-through: bit 0 written with the polygon's Shadow bit where it is drawn
//   CULL        bit 8: the translucent list (its fragments through the sort buffer; culling is the front end's)
//   DEPTH       opaque: ISP's compare mode (the same codes as Pinedra's), write unless ISP bit 26; punch-through:
//               greater or equal, written; translucent: greater or equal, not written. Depths compare as 1/w codes
//   ALPHA_TEST  punch-through: alpha >= PT_ALPHA_REF; translucent with SRC_ALPHA and INV_SRC_ALPHA or ONE: alpha > 0
//               (a fragment that changes nothing stays out of the sort buffer, as the model's)
//   BLEND       opaque: off; else the TSP's factors as Pinedra's (render.py's SRC_FACTOR, DST_FACTOR)
//   TEXENV0     textured: the combiner (mode 5) with the shading mode's settings (render.py's SHADING); the texel's
//               alpha ignored (TSP bit 19) takes the constant's, 255, in its place
//   TEXENV1     the offset colour (PCW bit 2): mode 5, ADD(previous, the offset colour) / REPLACE(previous)
//   descriptor  word 0 the TCW; word 1 {VQ, layout class, 0, mag filter, min filter, wrap t, wrap s, format, last
//               level, log2 h, log2 w}; word 2 {palette base [25:16], texels a row [10:0]}; word 3 the D adjust as
//               the level bias (S8.8). The renderer makes the level bases from the TCW (the chip's mip offsets)
// The rest as the registers' reset values; the offset colour's stage is not set yet (step 6f).

module vr2_state (
    input  logic        clk,
    input  logic        rst,
    input  logic        start,               // a frame's front end starts: indices from 4,095 again
    input  logic [31:0] bin_base,
    input  logic [7:0]  alpha_ref,           // PT_ALPHA_REF
    input  logic [31:0] text_control,        // TEXT_CONTROL (the stride of textures in rows)
    input  logic [31:0] fog_col,             // FOG_COL_RAM (0x00RRGGBB)
    // a header's words, all there
    input  logic        hdr_v,
    output logic        hdr_ready,
    input  logic [2:0]  h_list,
    input  logic [31:0] h_pcw, h_isp, h_tsp, h_tcw,
    // the state the triangles after it take
    output logic [15:0] cur_idx,
    output logic        cur_tex,             // textured
    output logic        cur_ua,              // the vertex colours' alpha used (TSP bit 20); else 255
    // the snapshot's writes
    output logic        m_we,
    output logic [28:0] m_addr,
    output logic [7:0]  m_bcnt,
    output logic [63:0] m_din,
    output logic [7:0]  m_be,
    input  logic        m_busy,
    output logic        idle
);
    localparam logic [2:0] L_OPAQUE = 3'd0, L_TRANS = 3'd2, L_PUNCH = 3'd4;

    // ---- what the drawing reads of a header (the key against the one before)
    function automatic logic [78:0] key_of(input logic [2:0] l, input logic [31:0] pcw, isp, tsp, tcw);
        return {l, pcw[7:2], isp[31:26], tsp[31:0], pcw[3] ? tcw[31:0] : 32'd0};
    endfunction
    logic [78:0] last_key;
    logic        have_last;

    // ---- the snapshot's variable words
    logic [31:0] r_depth, r_atest, r_blend, r_env, r_crgb, r_ca, r_envc, r_cull, r_fog, r_env1, r_c1, r_c1a, r_sfn, r_sop;
    logic [31:0] t0, t1, t2, t3;
    logic [15:0] idx_next;

    function automatic logic [3:0] src_factor(input logic [2:0] f);
        case (f)
            3'd0: return 4'd0;  3'd1: return 4'd1;  3'd2: return 4'd4;  3'd3: return 4'd5;
            3'd4: return 4'd6;  3'd5: return 4'd7;  3'd6: return 4'd8;  default: return 4'd9;
        endcase
    endfunction
    function automatic logic [3:0] dst_factor(input logic [2:0] f);
        case (f)
            3'd0: return 4'd0;  3'd1: return 4'd1;  3'd2: return 4'd2;  3'd3: return 4'd3;
            3'd4: return 4'd6;  3'd5: return 4'd7;  3'd6: return 4'd8;  default: return 4'd9;
        endcase
    endfunction
    // the D adjust (TSP bits 11-8) as an S8.8 level bias: round(log2(d / 4) 256), 0 for 0 (texture.py)
    function automatic logic [15:0] d_bias(input logic [3:0] d);
        case (d)
            4'd1: return 16'hFE00;   4'd2: return 16'hFF00;   4'd3: return 16'hFF96;   4'd5: return 16'd82;
            4'd6: return 16'd150;   4'd7: return 16'd207;   4'd8: return 16'd256;   4'd9: return 16'd300;
            4'd10: return 16'd338;  4'd11: return 16'd374;  4'd12: return 16'd406;  4'd13: return 16'd435;
            4'd14: return 16'd463;  4'd15: return 16'd488;  default: return 16'd0;
        endcase
    endfunction

    // ---- the writer: 32 beats, the next one's word registered while the port holds this one
    logic        busy;
    logic [4:0]  b;
    function automatic logic [63:0] beat(input logic [4:0] k);
        case (k)
            5'd0:  return {32'hFFFF_FFFF, 32'd0};                 // SCISSOR_MAX, SCISSOR_MIN: everything
            5'd1:  return {r_depth, r_cull};                      // DEPTH, CULL (VR2: [8] the translucent list)
            5'd3:  return {r_sop, r_sfn};                         // STENCIL_OP, STENCIL_FUNC (the shadow bit)
            5'd4:  return {r_blend, r_atest};                     // BLEND, ALPHA_TEST
            5'd5:  return {32'h0000_0006, 32'd0};                 // LOGIC_OP (off), BLEND_COLOR
            5'd6:  return {r_fog, 32'h0000_000F};                 // FOG, COLOR_MASK
            5'd7:  return {32'd0, 8'd0, fog_col[7:0], fog_col[15:8], fog_col[23:16]};   // MULTISAMPLE, FOG_COLOR
            5'd8:  return {r_crgb, r_env};                        // TEXENV0_COMBINE_RGB, TEXENV0
            5'd9:  return {r_envc, r_ca};                         // TEXENV0_COLOR, TEXENV0_COMBINE_A
            5'd10: return {r_c1, r_env1};                         // TEXENV1_COMBINE_RGB, TEXENV1 (the offset colour)
            5'd11: return {32'd0, r_c1a};                         // TEXENV1_COLOR, TEXENV1_COMBINE_A
            5'd12: return {32'h00FF_FFFF, 32'd0};                 // CLEAR_DEPTH, CLEAR_COLOR
            5'd13: return {32'd1, 32'd0};                         // FB_CONFIG, CLEAR_STENCIL
            5'd16: return {t1, t0};                               // stage 0's descriptor
            5'd17: return {t3, t2};
            default: return 64'd0;
        endcase
    endfunction

    assign hdr_ready = !busy;
    assign m_bcnt = 8'd32;
    assign m_be = 8'hFF;
    assign idle = !busy;

    always_ff @(posedge clk) begin
        if (hdr_v && hdr_ready) begin
            logic [78:0] k;
            logic        tex, mip, vq, scan, lin, tril;
            logic [2:0]  fmt, cls;
            logic [3:0]  lw, lh, ml;
            logic [10:0] row;
            logic [9:0]  pb;
            logic [2:0]  minf;
            logic [1:0]  ws, wt;
            logic [31:0] crgb, ca;
            k = key_of(h_list, h_pcw, h_isp, h_tsp, h_tcw);
            tex = h_pcw[3];
            cur_tex <= tex;
            cur_ua <= h_tsp[20];
            if (!have_last || k != last_key) begin
                last_key <= k; have_last <= 1'b1;
                // with the list's class in bits 13:12, which the binner keeps the tile lists by (binner.sv: 0 opaque,
                // 1 punch-through, 3 translucent); the snapshot's place is bits 11:0
                cur_idx <= {2'd0, (h_list == L_PUNCH) ? 2'd1 : (h_list == L_TRANS) ? 2'd3 : 2'd0, idx_next[11:0]};
                if (idx_next != 16'd2048) idx_next <= idx_next - 16'd1;
                // the translucent list's fragments go to the sort buffer (the renderer, unless ISP_FEED_CFG presorts)
                r_cull <= {23'd0, h_list == L_TRANS, 8'd0};
                // the opaque and punch-through surface keeps its polygon's Shadow bit (PCW bit 7) in the stencil's
                // bit 0 where it is drawn (the modifier volumes shade only such pixels: render.py shadowable)
                if (h_list == L_TRANS) begin r_sfn <= 32'hFFFF_0000; r_sop <= 32'd0; end
                else begin
                    // (not under table 2 fog, whose pixels are the fog colour alone: SPEC_VR2 6.11, PV20)
                    r_sfn <= {8'h01, 8'hFF, 7'd0, h_pcw[7] && h_tsp[23:22] != 2'd3, 4'd0, 3'd7, 1'b1};    // wmask, cmask, ref, ALWAYS, on
                    r_sop <= {23'd0, 3'd2, 3'd0, 3'd0};                          // pass: REPLACE; else KEEP
                end
                // fog at the vertices (SPEC_VR2 §6.8, PV4): TSP bits 23-22, 0 the table (the colour towards FOG_COL_RAM
                // by the corners' fog values), 3 table 2 (the fog colour, alpha 255 - f); vertex fog and none: off
                r_fog <= {30'd0, h_tsp[23:22] == 2'd3, h_tsp[23:22] == 2'd0};
                // depth, alpha test, blending by the list
                case (h_list)
                    L_OPAQUE: begin r_depth <= {27'd0, !h_isp[26], h_isp[31:29], 1'b1}; r_atest <= 32'd0; r_blend <= 32'd0; end
                    L_PUNCH:  begin
                        r_depth <= {27'd0, 1'b1, 3'd6, 1'b1};
                        r_atest <= {16'd0, alpha_ref, 4'd0, 3'd6, 1'b1};
                        r_blend <= {23'd0, dst_factor(h_tsp[28:26]), src_factor(h_tsp[31:29]), 1'b1};
                    end
                    default:  begin
                        r_depth <= {27'd0, 1'b0, 3'd6, 1'b1};
                        r_atest <= (h_tsp[31:29] == 3'd4 && (h_tsp[28:26] == 3'd5 || h_tsp[28:26] == 3'd1))
                                   ? {28'd0, 3'd4, 1'b1} : 32'd0;
                        r_blend <= {23'd0, dst_factor(h_tsp[28:26]), src_factor(h_tsp[31:29]), 1'b1};
                    end
                endcase
                // the shading mode's combiner settings (SHADING), the texel's alpha by the constant's when ignored
                case (h_tsp[7:6])
                    2'd0: begin crgb = 32'h0000_0000; ca = h_tsp[19] ? 32'h0000_0100 : 32'h0000_0000; end   // DECAL
                    2'd1: begin crgb = 32'h0000_0801; ca = h_tsp[19] ? 32'h0000_0100 : 32'h0000_0000; end   // MODULATE
                    2'd2: begin crgb = h_tsp[19] ? 32'h0020_1804 : 32'h0020_0804; ca = 32'h0000_0200; end  // DECAL_ALPHA
                    default: begin crgb = 32'h0000_0801; ca = h_tsp[19] ? 32'h0000_0901 : 32'h0000_0801; end // MODULATE_ALPHA
                endcase
                r_env <= tex ? 32'd5 : 32'd0;
                // the offset colour (PCW bit 2): stage 1, ADD(previous, offset) / REPLACE(previous) (render.py
                // OFFSET_STAGE; the offset colour comes in stage 1's texel's place)
                r_env1 <= h_pcw[2] ? 32'd5 : 32'd0;
                r_c1 <= 32'h0000_0302; r_c1a <= 32'h0000_0300;
                r_crgb <= crgb; r_ca <= ca; r_envc <= 32'hFF00_0000;
                // the texture (texture.py native_desc)
                fmt  = h_tcw[29:27];
                vq   = h_tcw[30];
                mip  = h_tcw[31];
                scan = fmt < 3'd5 && !vq && h_tcw[26];
                lw   = 4'd3 + {1'b0, h_tsp[5:3]};
                lh   = 4'd3 + {1'b0, h_tsp[2:0]};
                row  = (scan && h_tcw[25]) ? {1'b0, text_control[4:0], 5'd0} : 11'd1 << lw;
                pb   = (fmt == 3'd5) ? {h_tcw[26:21], 4'd0} : (fmt == 3'd6) ? {h_tcw[26:25], 8'd0} : 10'd0;
                cls  = scan ? ((fmt == 3'd3) ? 3'd4 : 3'd3) : vq ? 3'd0 : (fmt == 3'd5) ? 3'd2 : (fmt == 3'd6) ? 3'd1 : 3'd0;
                ml   = (mip && !scan && lw == lh) ? lw : 4'd0;
                lin  = h_tsp[14:13] != 2'd0;
                tril = h_tsp[14];
                minf = (ml == 4'd0) ? {2'd0, lin} : tril ? (lin ? 3'd5 : 3'd4) : (lin ? 3'd3 : 3'd2);
                ws   = h_tsp[16] ? 2'd1 : h_tsp[18] ? 2'd2 : 2'd0;
                wt   = h_tsp[15] ? 2'd1 : h_tsp[17] ? 2'd2 : 2'd0;
                t0 <= h_tcw;
                t1 <= {vq, cls, 4'd0, lin, minf, wt, ws, 1'b0, fmt, ml, lh, lw};
                t2 <= {6'd0, pb, 5'd0, row};
                t3 <= {16'd0, d_bias(h_tsp[11:8])};
                busy <= 1'b1;
            end
        end
        // the snapshot's beats (the first one's word set the clock after the header's)
        if (busy && !m_we) begin
            m_we <= 1'b1;
            m_addr <= 29'((bin_base >> 3) + {12'd0, cur_idx[11:0], 5'd0});
            m_din <= beat(5'd0);
            b <= 5'd1;
        end else if (m_we && !m_busy) begin
            m_din <= beat(b);
            b <= b + 5'd1;
            if (b == 5'd0) begin m_we <= 1'b0; busy <= 1'b0; end      // the 32nd beat taken
        end
        if (rst || start) begin
            have_last <= 1'b0; idx_next <= 16'd4095; busy <= 1'b0; m_we <= 1'b0; cur_idx <= 16'd4095;
            cur_tex <= 1'b0; cur_ua <= 1'b1;
        end
    end
endmodule
