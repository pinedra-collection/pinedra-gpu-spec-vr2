// vr2_level.svh - Pinedra GPU SPEC VR2: a texture level's byte address (included by tile_renderer.sv and sim/vr2_state)
// The byte address of level k of the texture of VR2 descriptor words d0 (the TCW) and d1 (texture.py native_desc): the
// smaller levels first, 16 bits a texel at 3 + the sum of the smaller squares, 8 bits that many bytes, 4 bits half; a VQ
// texture's index data after its 2,048-byte codebook, the level of side s at 1 + the sum of (smaller sides / 2) squared
// (the 1 x 1 level at 0), as the virtual window's address {1, codebook address bits 15-11, eight times the index data's
// offset} (vr2_vq_fill.sv). Offsets wrap in the texture memory: 8 MB, or with `big` 16 MB (SPEC_VR2 §2, PV22: the
// TCW's address bit 20 counts, the offset has a bit more and the virtual window one codebook bit less, bits 14-11).
// In two steps for timing (the renderer registers between them): vr2_level_a gives {VQ, codebook bits, the offset in
// texture memory}, vr2_level_b the address from it.
function automatic logic [28:0] vr2_level_a(input logic [31:0] d0, input logic [31:0] d1, input logic [3:0] k,
                                            input logic big);
    logic [3:0]  lg;
    logic [22:0] off, sq;
    logic [23:0] base, sum;
    logic        mip, vq, scan;
    logic [2:0]  fmt;
    mip = d0[31]; vq = d0[30]; fmt = d0[29:27];
    scan = d1[30:28] >= 3'd3;
    lg = d1[3:0] - k;                                       // log2 of the level's side
    base = {d0[20] & big, d0[19:0], 3'b000};
    if (vq) begin
        sq = (lg == 4'd0) ? 23'd0 : 23'h155555 & ((23'd1 << (5'(lg) * 5'd2 - 5'd2)) - 23'd1);
        off = 23'd2048 + ((mip && lg != 4'd0) ? 23'd1 + sq : 23'd0);
    end else begin
        sq = 23'h155555 & ((23'd1 << (5'(lg) * 5'd2)) - 23'd1);
        off = 23'd3 + sq;                                  // texels before the level
        off = (fmt == 3'd5) ? (off >> 1) : (fmt == 3'd6) ? off : (off << 1);
        if (!(mip && !scan)) off = 23'd0;
    end
    sum = base + {1'b0, off};
    return {vq, big ? {d0[11:8], sum[23]} : d0[12:8], sum[22:0]};
endfunction
function automatic logic [31:0] vr2_level_b(input logic [28:0] a, input logic [31:0] vb, input logic big);
    return a[28] ? {1'b1, a[27:0], 3'b000} : vb + {8'd0, big & a[23], a[22:0]};
endfunction
function automatic logic [31:0] vr2_level(input logic [31:0] d0, input logic [31:0] d1, input logic [3:0] k,
                                          input logic [31:0] vb, input logic big);
    return vr2_level_b(vr2_level_a(d0, d1, k, big), vb, big);
endfunction
