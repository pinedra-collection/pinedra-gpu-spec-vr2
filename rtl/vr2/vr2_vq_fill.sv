// vr2_vq_fill.sv - Pinedra GPU SPEC VR2: VQ textures expanded in the texture cache's fill path (doc/VR2_RTL.md step 6c;
// doc/SPEC_VR2.md §5; model/pinedra/vr2/texture.py fetch_native).
//
// The texture unit sees a VQ texture as a plain twiddled 16-bit texture in a virtual window: an index byte (a 2 x 2
// block) stands for its codebook entry's eight bytes, so a level's virtual byte address is {1, 5 bits of the codebook's
// address, eight times its index data's byte offset in texture memory}. The cache asks for lines as for any texture;
// this unit passes real lines to memory as they are (one burst of 8 beats) and answers a virtual line with the eight
// codebook entries its eight index bytes name: the index word (one beat at texture memory + the line's 20 low bits, in
// words; 21 with `big`, a texture memory of 16 MB: vr2_level.svh), then an entry (one beat) at the codebook of the line's state slot + each index. The beats go back to the
// cache in the order of its reads, eight a line.
//
// Commands go out in two streams: the index reads of the virtual lines in the queue, ahead (their words wait in IXD
// places), and each line's data reads in the queue's order (a real line's burst, a virtual line's eight entries once its
// index word is in), so the beats a line returns come back in the order the cache needs. A tag a command says where its
// beats go.

module vr2_vq_fill #(
    parameter int RQD = 16,                  // the cache's reads waiting (its NO)
    parameter int IXD = 4                    // index words read ahead
) (
    input  logic        clk,
    input  logic        rst,
    input  logic [28:0] vram_word,           // texture memory's word address
    input  logic        big,                 // ... of 16 MB (SPEC_VR2 PV22)
    input  logic [28:0] cb_word [4],         // each state slot's codebook (word address)
    // the cache's fill port
    input  logic        c_rd,
    input  logic [28:0] c_addr,              // {line, 3'b0}; line bit 25 set: virtual
    input  logic [7:0]  c_bcnt,              // 8
    input  logic [1:0]  c_slot,
    output logic        c_busy,
    output logic [63:0] c_dout,
    output logic        c_dout_ready,
    // memory
    output logic        m_rd,
    output logic [28:0] m_addr,
    output logic [7:0]  m_bcnt,
    input  logic        m_busy,
    input  logic [63:0] m_dout,
    input  logic        m_dout_ready
);
    localparam int RB = $clog2(RQD);
    localparam int IB = $clog2(IXD);

    // ---- the cache's reads, in order: {virtual, word address (real) or index word (virtual), slot}
    logic          rq_virt [RQD];
    logic [28:0]   rq_a [RQD];
    logic [1:0]    rq_s [RQD];
    logic [RB:0]   rq_head, rq_tail, rq_ix;  // oldest; next free; next whose index is not read yet
    wire  [RB:0]   rq_n = rq_tail - rq_head;
    assign c_busy = rq_n >= (RB + 1)'(RQD - 1);
    wire           c_take = c_rd && !c_busy;

    // ---- index words: read ahead, in the order of the virtual lines
    logic [63:0]   ix_d [IXD];
    logic [IB:0]   ix_head, ix_tail;         // words in
    logic [IB+1:0] ix_out;                   // index reads out, their words not yet in
    wire  [IB+1:0] ix_room = (IB + 2)'(IXD) - (IB + 2)'(ix_tail - ix_head) - ix_out;

    // ---- the tag of each command out: index (1 beat) or data (a real line's 8, or a virtual line's entry 1)
    logic          tg_wr, tg_v, tg_pop;
    logic [1:0]    tg_din, tg_dout;          // {index, burst of 8}
    logic [4:0]    tg_count;
    sync_fifo #(.W(2), .DEPTH(16)) u_tag (.clk, .rst, .wr(tg_wr), .din(tg_din), .pop(tg_pop), .dout(tg_dout),
                                          .dvalid(tg_v), .count(tg_count));
    logic [2:0]    rb_k;                     // beats of the current burst returned

    // ---- the data stream: the head line's commands
    logic [3:0]    dk;                       // a virtual line's entries issued
    wire           h_v    = rq_n != '0;
    wire  [RB-1:0] hi     = rq_head[RB-1:0];
    wire           h_virt = rq_virt[hi];
    wire           h_ixin = ix_tail != ix_head;
    wire  [63:0]   h_ix   = ix_d[ix_head[IB-1:0]];
    // the next command: the head's data if it can go, else an index read ahead
    wire           can_dt = h_v && (!h_virt || h_ixin);
    wire           ix_pend = rq_ix != rq_tail;
    wire           can_ix = ix_pend && ix_room != '0 && rq_virt[rq_ix[RB-1:0]];
    wire           tg_room = tg_count < 5'd14;
    // the command placed this clock (its tag written with it, before any of its beats can come back)
    wire           place    = (!m_rd || !m_busy) && tg_room && (can_dt || can_ix);
    wire           place_dt = place && can_dt;
    assign tg_wr  = place;
    assign tg_din = place_dt ? {1'b0, !h_virt} : 2'b10;

    always_ff @(posedge clk) begin
        logic ix_go, ix_back;
        ix_go = 1'b0;
        ix_back = m_dout_ready && tg_v && tg_dout[1];
        if (m_rd && !m_busy) m_rd <= 1'b0;
        // the cache's reads
        if (c_take) begin
            logic [RB-1:0] ti;
            ti = rq_tail[RB-1:0];
            rq_virt[ti] <= c_addr[28];
            rq_a[ti] <= c_addr[28] ? vram_word + 29'({big & c_addr[23], c_addr[22:3]}) : c_addr;
            rq_s[ti] <= c_slot;
            rq_tail <= rq_tail + 1'b1;
        end
        // a real line has no index to read ahead: the index pointer passes it
        if (ix_pend && !rq_virt[rq_ix[RB-1:0]]) rq_ix <= rq_ix + 1'b1;
        // commands
        if (place) begin
            if (place_dt) begin
                m_rd <= 1'b1;
                if (!h_virt) begin
                    m_addr <= rq_a[hi]; m_bcnt <= 8'd8;
                    rq_head <= rq_head + 1'b1;
                end else begin
                    m_addr <= cb_word[rq_s[hi]] + 29'(h_ix[8 * dk[2:0] +: 8]); m_bcnt <= 8'd1;
                    dk <= dk + 4'd1;
                    if (dk == 4'd7) begin
                        dk <= 4'd0;
                        rq_head <= rq_head + 1'b1;
                        ix_head <= ix_head + 1'b1;
                    end
                end
            end else begin
                m_rd <= 1'b1; m_addr <= rq_a[rq_ix[RB-1:0]]; m_bcnt <= 8'd1;
                rq_ix <= rq_ix + 1'b1;
                ix_go = 1'b1;
            end
        end
        ix_out <= ix_out + (ix_go ? 1'b1 : 1'b0) - (ix_back ? 1'b1 : 1'b0);
        // the beats back
        if (ix_back) begin
            ix_d[ix_tail[IB-1:0]] <= m_dout;
            ix_tail <= ix_tail + 1'b1;
        end
        if (m_dout_ready && tg_v && tg_dout[0]) rb_k <= rb_k + 3'd1;
        if (rst) begin
            rq_head <= '0; rq_tail <= '0; rq_ix <= '0; ix_head <= '0; ix_tail <= '0; dk <= '0; m_rd <= 1'b0;
            rb_k <= '0; ix_out <= '0;
        end
    end
    assign tg_pop = m_dout_ready && tg_v && (!tg_dout[0] || rb_k == 3'd7);
    assign c_dout = m_dout;
    assign c_dout_ready = m_dout_ready && tg_v && !tg_dout[1];
endmodule
