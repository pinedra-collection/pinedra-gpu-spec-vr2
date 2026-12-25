// tex_decode.sv - Texel format expansion to RGBA8 (SPEC §8.3)
//
// One texel per clock and instance. The input is the 32-bit word the texel
// lies in and the texel's position in it (byte offset within the word: 0 or
// 2 for 16 bpp, 0..3 for 8 bpp); the output is RGBA8 packed as the vertex
// color word (r in [7:0]). P8 looks the index up in a 256-entry palette
// (RGBA8888 words, written by the texture unit when a stage is bound).
// Three stages: select and expand (palette address), palette data register
// (TIMING.md rule 6), result.
//
//   0 RGBA8888 as is            4 L8     r = g = b = l, a = 255
//   1 RGB565   5/6 -> 8 bits    5 A8     r = g = b = 0
//   2 RGBA5551 a = 0 or 255     6 LA88   r = g = b = l
//   3 RGBA4444 v * 17           7 P8     palette[index]
//   8 ARGB8888 a framebuffer's word 0xAARRGGBB (stored in rows, SPEC §8.2)

// Pinedra GPU SPEC VR2 (doc/SPEC_VR2.md §5; model/pinedra/vr2/texture.py fetch_native, px16, yuv): the TCW's formats
//   0 ARGB1555  1 RGB565  2 ARGB4444 (5 and 6 bits widened by repetition, 4 bits x 17)
//   3 YUV422    the pair's 32-bit word (texel 0 in [15:0]), the half `sub`: y its high byte, u texel 0's low byte, v
//               texel 1's; r = y + 1.375 (v - 128), g = y - 0.34375 (u - 128) - 0.6875 (v - 128), b = y + 1.71875
//               (u - 128), each truncated and clamped (exact in 32nds)
//   4 bump map  grey (128, 128, 128, 255)
//   5, 6        4-bit (the nibble `sub`) and 8-bit palette indices: entry (palbase + index) mod 1024 of the palette,
//               ARGB8888, written two entries a write (2k in [31:0]) by the frame loader
// VQ textures come as their 16-bit format (the fill path expands them). Three stages as below.
module tex_decode (
    input  logic        clk,
    input  logic [3:0]  fmt,
    input  logic [31:0] word,
    input  logic [1:0]  byte_ofs,
    input  logic        sub,
    input  logic [9:0]  palbase,
    input  logic        pal_we,
    input  logic [8:0]  pal_waddr,
    input  logic [63:0] pal_wdata,
    output logic [31:0] rgba
);
    (* ramstyle = "M10K" *) logic [63:0] pal [512];
    logic [63:0] pq;
    logic [31:0] pq2, e2;
    logic        is_p, is_p2, ph;
    logic [31:0] e1;
    logic        yuv1;
    logic signed [14:0] yr1, yg1, yb1;       // 32 r, 32 g, 32 b
    function automatic logic [7:0] x5(input logic [4:0] v); return {v, v[4:2]}; endfunction
    function automatic logic [7:0] x6(input logic [5:0] v); return {v, v[5:4]}; endfunction
    function automatic logic [7:0] x4(input logic [3:0] v); return {v, v}; endfunction
    function automatic logic [7:0] cl(input logic signed [14:0] v32);
        return v32[14] ? 8'd0 : (v32[13:5] > 9'd255) ? 8'd255 : v32[12:5];
    endfunction
    always_ff @(posedge clk) begin
        logic [15:0] h;
        logic [7:0]  b, ix;
        logic [9:0]  pa;
        if (pal_we) pal[pal_waddr] <= pal_wdata;
        h  = byte_ofs[1] ? word[31:16] : word[15:0];
        b  = word[8 * byte_ofs +: 8];
        ix = (fmt[2:0] == 3'd5) ? {4'd0, sub ? b[7:4] : b[3:0]} : b;
        pa = palbase + {2'd0, ix};
        pq <= pal[pa[9:1]]; ph <= pa[0];
        is_p <= fmt[2:0] == 3'd5 || fmt[2:0] == 3'd6;
        yuv1 <= fmt[2:0] == 3'd3;
        case (fmt[2:0])
            3'd0: e1 <= {h[15] ? 8'hFF : 8'h00, x5(h[4:0]), x5(h[9:5]), x5(h[14:10])};
            3'd1: e1 <= {8'hFF, x5(h[4:0]), x6(h[10:5]), x5(h[15:11])};
            3'd2: e1 <= {x4(h[15:12]), x4(h[3:0]), x4(h[7:4]), x4(h[11:8])};
            default: e1 <= {8'hFF, 8'd128, 8'd128, 8'd128};          // the bump map, and the rest
        endcase
        begin
            logic signed [14:0] y32, u, v;
            y32 = 15'({sub ? word[31:24] : word[15:8], 5'd0});
            u = 15'($signed({1'b0, word[7:0]})) - 15'sd128;
            v = 15'($signed({1'b0, word[23:16]})) - 15'sd128;
            yr1 <= y32 + (v <<< 5) + (v <<< 3) + (v <<< 2);                       // + 44 v
            yg1 <= y32 - ((u <<< 3) + (u <<< 1) + u) - ((v <<< 4) + (v <<< 2) + (v <<< 1));   // - 11 u - 22 v
            yb1 <= y32 + (u <<< 5) + (u <<< 4) + (u <<< 2) + (u <<< 1) + u;      // + 55 u
        end
        pq2 <= ph ? {pq[63:56], pq[39:32], pq[47:40], pq[55:48]} : {pq[31:24], pq[7:0], pq[15:8], pq[23:16]};
        e2 <= yuv1 ? {8'hFF, cl(yb1), cl(yg1), cl(yr1)} : e1;
        is_p2 <= is_p;
        rgba <= is_p2 ? pq2 : e2;
    end
endmodule
