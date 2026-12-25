// vr2_ta_decode.sv - Pinedra GPU SPEC VR2: the tile accelerator's parameters as tokens (doc/SPEC_VR2.md §3,
// doc/VR2_RTL.md §1 steps 3 to 5). The model: model/pinedra/vr2/ta.py parse() and its trace, token for token.
//
// Tokens, a word a clock (out_tag with each word, out_k the word's index; word 0 the list):
//   0 EOL  end of list (one word)
//   1 HDR  polygon or sprite header: list, PCW, ISP/TSP, TSP, TCW
//   2 MVH  modifier volume header: list, PCW, ISP
//   3 TRI  a strip's triangle: list, then per corner x, y, 1/w, u, v, base colour, offset colour (21 words)
//   4 MVT  a modifier volume's triangle: list, the nine corner words
//   5 SPR  a sprite's corners as sent: list, words 1-11, the three uv words (0 untextured), base, offset
//
// Three parts:
//   - the framer takes 64-bit beats, sizes each parameter from its PCW and the list context, and holds it whole;
//   - the decoder latches headers (face colours, the sprite's colours) and issues a vertex's eight colour channels to
//     two vr2_c8 lanes over four clocks (base and offset, a r g b), its other words beside them in a FIFO;
//   - the strip stage makes a triangle a vertex from the third of a strip on, every second one swapped.
// A token other than a vertex's waits until no vertex is in the lanes or the strip stage, so the order is the model's.
// The token's words are picked from the registers that hold it (the strip's vertices, the parameter's words), which keep
// it until its last word is taken.
// `clear` starts the parse anew, as the chip's TA_LIST_INIT and the model's parse of each frame: no list open, no
// parameter begun, no strip. A frame's start gives it (the frame before has drained: FRAME_END waits for the front end),
// and a dropped session once the parameter reader has stopped (a streamed frame cut where its program was killed, maybe
// between the halves of a 64-byte parameter). A parameter already held whole still goes out.

module vr2_ta_decode #(
    parameter int VQ = 4                     // vertices the lanes and the vertex FIFO may hold
) (
    input  logic         clk,
    input  logic         rst,
    input  logic         clear,              // the parse starts anew (no list, no parameter begun, no strip)
    input  logic         in_valid,
    output logic         in_ready,
    input  logic [63:0]  in_data,            // two parameter words, the first in [31:0]
    output logic         out_valid,
    input  logic         out_ready,          // the word is taken
    output logic [2:0]   out_tag,
    output logic [4:0]   out_k,
    output logic [31:0]  out_word,
    output logic         idle                // nothing held: no parameter, no vertex in the lanes, no token out
);
    localparam logic [2:0] C_SKIP = 3'd0, C_EOL = 3'd1, C_HDR = 3'd2, C_MVH = 3'd3, C_VTX = 3'd4,
                           C_SPRV = 3'd5, C_MVV = 3'd6;
    localparam logic [2:0] T_EOL = 3'd0, T_HDR = 3'd1, T_MVH = 3'd2, T_TRI = 3'd3, T_MVT = 3'd4, T_SPR = 3'd5;
    localparam logic [31:0] ONE = 32'h3F80_0000;

    function automatic logic [3:0] vkind(input logic [31:0] pcw);
        logic [1:0] col;
        logic tex, vol, u16;
        col = pcw[5:4]; tex = pcw[3]; vol = pcw[6]; u16 = pcw[0];
        if (!vol) begin
            if (!tex) return (col == 2'd0) ? 4'd0 : (col == 2'd1) ? 4'd1 : 4'd2;
            if (col == 2'd0) return u16 ? 4'd4 : 4'd3;
            if (col == 2'd1) return u16 ? 4'd6 : 4'd5;
            return u16 ? 4'd8 : 4'd7;
        end
        if (!tex) return (col == 2'd0) ? 4'd9 : 4'd10;
        if (col == 2'd0) return u16 ? 4'd12 : 4'd11;
        return u16 ? 4'd14 : 4'd13;
    endfunction

    function automatic logic big_vertex(input logic [3:0] k);
        return k == 4'd5 || k == 4'd6 || k == 4'd11 || k == 4'd12 || k == 4'd13 || k == 4'd14;
    endfunction

    // ---------------------------------------------------------------- framer
    logic        lst_ok;
    logic [2:0]  lst;
    logic [1:0]  cur;                        // 0 none, 1 modifier volume, 2 sprite, 3 polygon
    logic [3:0]  cur_kind;

    logic [31:0] fw [16];
    logic [2:0]  fbeat;
    logic        fbig, fdone;
    logic [2:0]  fclass, flst;
    logic [3:0]  fkind;

    // the first beat's PCW against the context
    wire [31:0] pcw0 = in_data[31:0];
    wire [2:0]  pt0  = pcw0[31:29];
    wire [2:0]  hl0  = lst_ok ? lst : pcw0[26:24];
    wire [3:0]  vk0  = vkind(pcw0);
    logic [2:0] n_class, n_lst;
    logic       n_big;
    always_comb begin
        n_class = C_SKIP; n_big = 1'b0; n_lst = lst;
        case (pt0)
            3'd0: n_class = C_EOL;
            3'd4, 3'd5: begin
                n_lst = hl0;
                if (hl0 == 3'd1 || hl0 == 3'd3) n_class = C_MVH;
                else begin
                    n_class = C_HDR;
                    n_big = (pt0 == 3'd4) && (pcw0[5:4] == 2'd2) && (pcw0[6] || pcw0[2]);
                end
            end
            3'd7: case (cur)
                2'd1: begin n_class = C_MVV; n_big = 1'b1; end
                2'd2: begin n_class = C_SPRV; n_big = 1'b1; end
                2'd3: begin n_class = C_VTX; n_big = big_vertex(cur_kind); end
                default: n_class = C_SKIP;
            endcase
            default: n_class = C_SKIP;
        endcase
    end

    assign in_ready = !fdone;
    wire beat = in_valid && !fdone;
    wire last = (fbeat == 3'd3 && !fbig) || fbeat == 3'd7;

    // ---------------------------------------------------------------- decoder state
    logic        dbusy;
    logic [31:0] dw [16];
    logic [2:0]  dclass, dlst;
    logic [3:0]  dkind;
    logic [1:0]  dj;                         // a vertex's channel pair being issued
    wire         dtake = fdone && !dbusy;

    always_ff @(posedge clk) begin
        if (beat) begin
            fw[{fbeat, 1'b0}] <= in_data[31:0];
            fw[{fbeat, 1'b1}] <= in_data[63:32];
            if (fbeat == 3'd0) begin
                fclass <= n_class; fbig <= n_big; flst <= n_lst; fkind <= cur_kind;
                case (pt0)
                    3'd0: begin lst_ok <= 1'b0; cur <= 2'd0; end
                    3'd4, 3'd5: begin
                        lst_ok <= 1'b1; lst <= hl0;
                        if (hl0 == 3'd1 || hl0 == 3'd3) cur <= 2'd1;
                        else begin cur <= (pt0 == 3'd5) ? 2'd2 : 2'd3; cur_kind <= vk0; end
                    end
                    default: ;
                endcase
            end
            fbeat <= last ? 3'd0 : fbeat + 3'd1;
            if (last) fdone <= 1'b1;
        end
        if (dtake) fdone <= 1'b0;
        if (clear) begin
            fbeat <= 3'd0; lst_ok <= 1'b0; cur <= 2'd0;
        end
        if (rst) begin
            fbeat <= 3'd0; fdone <= 1'b0; lst_ok <= 1'b0; cur <= 2'd0;
        end
    end

    // ---------------------------------------------------------------- header state, vertex issue
    logic [31:0] face [4], face_ofs [4];
    logic        h_ofs, h_tex;
    logic [31:0] spr_base, spr_ofs;

    // lanes: 0 the base colour, 1 the offset colour; channel dj: 0 a, 1 r, 2 g, 3 b
    logic        l_valid;
    logic [31:0] l_a [2], l_b [2];
    logic        l_pass [2];
    logic [7:0]  l_byte [2];
    logic        lo_valid [2];
    logic [7:0]  lo_c [2];

    // the vertex FIFO's room: vertices issued and not yet taken by the strip stage
    logic [$clog2(VQ+1)-1:0] reserved;
    logic                    strip_pop;
    wire  room      = int'(reserved) < VQ;
    wire  vtx_start = dbusy && dclass == C_VTX && dj == 2'd0 && room;
    wire  vtx_issue = dbusy && dclass == C_VTX && (dj != 2'd0 || room);

    // a byte of a packed ARGB word: channel j (0 a)
    function automatic logic [7:0] chan(input logic [31:0] w, input logic [1:0] j);
        return w[8 * (3 - j) +: 8];
    endfunction

    // the channel operands for kind k, channel j
    always_comb begin
        logic [31:0] ib, io;                 // the intensities
        l_a[0] = '0; l_b[0] = ONE; l_pass[0] = 1'b1; l_byte[0] = 8'd0;
        l_a[1] = '0; l_b[1] = ONE; l_pass[1] = 1'b1; l_byte[1] = 8'd0;
        ib = (dkind == 4'd10) ? dw[4] : dw[6];
        io = dw[7];
        case (dkind)
            4'd0, 4'd3, 4'd4, 4'd11, 4'd12: l_byte[0] = chan(dw[6], dj);
            4'd9:                           l_byte[0] = chan(dw[4], dj);
            4'd1: begin l_pass[0] = 1'b0; l_a[0] = dw[4 + dj]; end
            4'd5, 4'd6: begin l_pass[0] = 1'b0; l_a[0] = dw[8 + dj]; end
            4'd2, 4'd7, 4'd8, 4'd10, 4'd13, 4'd14: begin
                l_pass[0] = 1'b0; l_a[0] = face[dj]; l_b[0] = (dj == 2'd0) ? ONE : ib;
            end
            default: ;
        endcase
        case (dkind)
            4'd3, 4'd4, 4'd11, 4'd12: l_byte[1] = chan(dw[7], dj);
            4'd5, 4'd6: begin l_pass[1] = 1'b0; l_a[1] = dw[12 + dj]; end
            4'd7, 4'd8, 4'd13, 4'd14: begin
                l_pass[1] = 1'b0; l_a[1] = face_ofs[dj]; l_b[1] = (dj == 2'd0) ? ONE : io;
            end
            default: ;
        endcase
    end
    assign l_valid = vtx_issue;

    vr2_c8 lane0 (.clk, .in_valid(l_valid), .a(l_a[0]), .b(l_b[0]), .pass_en(l_pass[0]), .pass_byte(l_byte[0]),
                  .out_valid(lo_valid[0]), .c(lo_c[0]));
    vr2_c8 lane1 (.clk, .in_valid(l_valid), .a(l_a[1]), .b(l_b[1]), .pass_en(l_pass[1]), .pass_byte(l_byte[1]),
                  .out_valid(lo_valid[1]), .c(lo_c[1]));

    // the vertex's other words, pushed at its first channel pair: x, y, 1/w, u, v, the end of strip, the offset's
    // switch, the list
    localparam int MW = 5 * 32 + 1 + 1 + 3;
    logic [MW-1:0] meta_in;
    always_comb begin
        logic [31:0] u, v;
        case (dkind)
            4'd3, 4'd5, 4'd7, 4'd11, 4'd13: begin u = dw[4]; v = dw[5]; end
            4'd4, 4'd6, 4'd8, 4'd12, 4'd14: begin u = {dw[4][31:16], 16'd0}; v = {dw[4][15:0], 16'd0}; end
            default: begin u = '0; v = '0; end
        endcase
        meta_in = {dlst, h_ofs, dw[0][28], v, u, dw[3], dw[2], dw[1]};
    end

    logic [MW-1:0] meta_q [VQ];
    logic [$clog2(VQ)-1:0] meta_wp, meta_rp;

    // collecting a vertex's channels as they come out of the lanes
    logic [1:0]  cj;
    logic [31:0] cbase, cofs;
    logic        v_push;
    logic [MW-1:0] v_meta;
    logic [31:0] v_base, v_ofs;

    // vertex FIFO: base, offset and the meta words
    localparam int VW = MW + 64;
    logic [VW-1:0] vq [VQ];
    logic [$clog2(VQ)-1:0] vq_wp, vq_rp;
    logic [$clog2(VQ+1)-1:0] vq_n;

    always_ff @(posedge clk) begin
        v_push <= 1'b0;
        if (lo_valid[0]) begin
            cbase <= {cbase[23:0], lo_c[0]};
            cofs  <= {cofs[23:0], lo_c[1]};
            cj    <= cj + 2'd1;
            if (cj == 2'd3) begin
                v_push <= 1'b1;
                v_base <= {cbase[23:0], lo_c[0]};
                v_ofs  <= {cofs[23:0], lo_c[1]};
                v_meta <= meta_q[meta_rp];
                meta_rp <= meta_rp + 1'b1;
            end
        end
        if (vtx_start) begin
            meta_q[meta_wp] <= meta_in;
            meta_wp <= meta_wp + 1'b1;
        end
        if (v_push) begin
            vq[vq_wp] <= {v_meta, v_meta[MW-4] ? v_ofs : 32'd0, v_base};
            vq_wp <= vq_wp + 1'b1;
        end
        vq_n <= vq_n + (v_push ? 1'b1 : 1'b0) - (strip_pop ? 1'b1 : 1'b0);
        reserved <= reserved + (vtx_start ? 1'b1 : 1'b0) - (strip_pop ? 1'b1 : 1'b0);
        if (strip_pop) vq_rp <= vq_rp + 1'b1;
        if (rst) begin
            cj <= 2'd0; meta_wp <= '0; meta_rp <= '0; vq_wp <= '0; vq_rp <= '0; vq_n <= '0; reserved <= '0;
            v_push <= 1'b0;
        end
    end

    // ---------------------------------------------------------------- strip stage
    logic [VW-1:0] sp0, sp1;
    logic [1:0]    scount;
    logic          sk;
    logic          strip_reset;
    wire  [VW-1:0] vh = vq[vq_rp];

    // a corner's seven words from a FIFO entry: x, y, 1/w, u, v, base, offset
    function automatic logic [223:0] corner(input logic [VW-1:0] e);
        return {e[63:32], e[31:0], e[64 + 159:64 + 128], e[64 + 127:64 + 96], e[64 + 95:64 + 64], e[64 + 63:64 + 32],
                e[64 + 31:64]};
    endfunction

    // the output's input: a triangle from the strip stage, or the decoder's token
    logic         o_valid, o_ready;
    logic [2:0]   o_tag;
    logic [703:0] o_data;
    logic         s_tri, d_tok;
    logic [2:0]   d_tag;
    logic [703:0] d_data;

    wire  vq_some = vq_n != '0;
    assign s_tri = vq_some && scount == 2'd2;
    assign strip_pop = vq_some && (scount != 2'd2 || o_ready);

    always_comb begin
        o_valid = s_tri || d_tok;
        o_tag   = s_tri ? T_TRI : d_tag;
        o_data  = d_data;
        if (s_tri)
            o_data = {corner(vh), sk ? corner(sp0) : corner(sp1), sk ? corner(sp1) : corner(sp0),
                      29'd0, vh[VW-1:VW-3]};
    end

    always_ff @(posedge clk) begin
        if (strip_pop) begin
            if (scount != 2'd2) begin
                if (scount == 2'd0) sk <= 1'b0;
                if (scount == 2'd0) sp0 <= vh; else sp1 <= vh;
                scount <= scount + 2'd1;
            end else begin
                sk  <= !sk;
                sp0 <= sp1;
                sp1 <= vh;
            end
            if (vh[VW-5]) scount <= 2'd0;       // the end of strip
        end
        if (strip_reset || clear) scount <= 2'd0;
        if (rst) scount <= 2'd0;
    end

    // ---------------------------------------------------------------- the decoder's tokens and its sequence
    wire drained = reserved == '0;
    assign d_tok = dbusy && dclass != C_VTX && dclass != C_SKIP && drained;
    always_comb begin
        d_tag = T_EOL;
        d_data = '0;
        d_data[31:0] = {29'd0, dlst};
        case (dclass)
            C_EOL: d_tag = T_EOL;
            C_HDR: begin d_tag = T_HDR; d_data[159:32] = {dw[3], dw[2], dw[1], dw[0]}; end
            C_MVH: begin d_tag = T_MVH; d_data[95:32] = {dw[1], dw[0]}; end
            C_MVV: begin
                d_tag = T_MVT;
                for (int k = 0; k < 9; k++) d_data[32 * (k + 1) +: 32] = dw[k + 1];
            end
            default: begin                   // C_SPRV
                d_tag = T_SPR;
                for (int k = 0; k < 11; k++) d_data[32 * (k + 1) +: 32] = dw[k + 1];
                for (int k = 0; k < 3; k++) d_data[32 * (k + 12) +: 32] = h_tex ? dw[k + 13] : 32'd0;
                d_data[32 * 15 +: 32] = spr_base;
                d_data[32 * 16 +: 32] = h_ofs ? spr_ofs : 32'd0;
            end
        endcase
    end

    always_ff @(posedge clk) begin
        strip_reset <= 1'b0;
        if (dtake) begin
            dbusy <= fclass != C_SKIP;
            for (int k = 0; k < 16; k++) dw[k] <= fw[k];
            dclass <= fclass; dlst <= flst; dkind <= fkind; dj <= 2'd0;
        end
        if (vtx_issue) begin
            dj <= dj + 2'd1;
            if (dj == 2'd3) dbusy <= 1'b0;
        end
        if (d_tok && o_ready && !s_tri) begin
            dbusy <= 1'b0;
            if (dclass == C_EOL || dclass == C_HDR || dclass == C_MVH) strip_reset <= 1'b1;
            if (dclass == C_HDR) begin
                h_ofs <= dw[0][2];
                h_tex <= dw[0][3];
                if (dw[0][31:29] == 3'd5) begin
                    spr_base <= dw[4];
                    spr_ofs  <= dw[5];
                end else if (dw[0][5:4] == 2'd2) begin
                    if (!dw[0][6] && !dw[0][2]) for (int k = 0; k < 4; k++) face[k] <= dw[4 + k];
                    else begin
                        for (int k = 0; k < 4; k++) face[k] <= dw[8 + k];
                        if (!dw[0][6]) for (int k = 0; k < 4; k++) face_ofs[k] <= dw[12 + k];
                    end
                end
            end
        end
        if (rst) begin
            dbusy <= 1'b0; strip_reset <= 1'b0; h_ofs <= 1'b0; h_tex <= 1'b0; spr_base <= '0; spr_ofs <= '0;
            for (int k = 0; k < 4; k++) begin face[k] <= '0; face_ofs[k] <= '0; end
        end
    end

    // the token a word a clock
    function automatic logic [4:0] tok_words(input logic [2:0] t);
        case (t)
            T_HDR: return 5'd5;
            T_MVH: return 5'd3;
            T_TRI: return 5'd22;
            T_MVT: return 5'd10;
            T_SPR: return 5'd17;
            default: return 5'd1;
        endcase
    endfunction
    // (into a two-entry skid: the output registered, and the engine's ready runs back no further)
    logic [4:0] wk;
    logic       w_ready;
    wire  w_last = wk == tok_words(o_tag) - 5'd1;
    assign o_ready   = w_ready && w_last;                  // the token, with its last word
    always_ff @(posedge clk) begin
        if (o_valid && w_ready) wk <= w_last ? 5'd0 : wk + 5'd1;
        if (rst) wk <= 5'd0;
    end
    vr2_skid #(.W(3 + 5 + 32)) out_skid (
        .clk, .rst,
        .in_valid(o_valid), .in_ready(w_ready), .in_data({o_tag, wk, o_data[32 * wk +: 32]}),
        .out_valid, .out_ready, .out_data({out_tag, out_k, out_word})
    );

    assign idle = !fdone && fbeat == 3'd0 && !dbusy && reserved == '0 && !o_valid && wk == 5'd0 && !out_valid;
    
endmodule
