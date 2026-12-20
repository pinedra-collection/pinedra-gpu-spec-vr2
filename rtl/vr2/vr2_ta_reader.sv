// vr2_ta_reader.sv - Pinedra GPU SPEC VR2: a frame's tile accelerator parameters from memory (doc/SPEC_VR2.md §2,
// doc/VR2_RTL.md §1 step 3). `start` with a VR2_TA_FRAME's descriptor address: the descriptor (32 bytes: the
// parameters' address and length, the register block's and the texture memory's addresses, the fill word's and the
// render's register block's, the field word) in one burst, then the parameters in bursts of up to BURST beats that never cross a
// BURST-beat boundary, issued while the beat FIFO has room for every beat asked for; the beats leave the FIFO for the
// decoder (vr2_ta_decode.sv).
//
// Streamed (a fill word, PV18): the parameters' end is the fill word's count (bits 30-0, bytes), read again (one beat,
// every POLL clocks, none of the parameters' beats in flight) whenever the reader has asked for all below it; bit 31
// says the count is final. `abort` (a session dropped in the middle of a streamed frame: its program gone) takes the
// count as final, so the reader drains and goes idle.
//
// A DDR master as Pinedra's others (ddr_arb.sv): m_rd with the address and burst count held until not m_busy; the read
// beats come back in order with m_dout_ready.

module vr2_ta_reader #(
    parameter int BURST = 32,                // beats, a power of two
    parameter int FIFO  = 128,               // beats
    parameter int POLL  = 64                 // clocks between two reads of the fill word
) (
    input  logic        clk,
    input  logic        rst,
    input  logic        start,
    input  logic [31:0] desc,                // the descriptor's address (64-aligned)
    input  logic        go,                  // after the descriptor: the frame loader is done, the parameters may come
    input  logic        abort,               // a streamed frame's fill word will not be final (the command processor's drop)
    output logic        busy,                // from start until the last beat has left
    output logic        desc_v,              // the descriptor's fields below hold (from its read to the next start)
    output logic [31:0] regs_at,
    output logic [31:0] vram_at,
    output logic [31:0] regs_b_at,           // the render's register block (0: the one at regs_at)
    output logic [1:0]  field,               // the field word (SPEC_VR2 §6.13): [0] a field, [1] its odd lines
    output logic        big,                 // ... its bit 3: the texture memory is 16 MB (PV22)
    // DDR master, reads only
    output logic        m_rd,
    output logic [28:0] m_addr,
    output logic [7:0]  m_bcnt,
    input  logic        m_busy,
    input  logic [63:0] m_dout,
    input  logic        m_dout_ready,
    // the beats, the first parameter word in [31:0]
    output logic        out_valid,
    input  logic        out_ready,
    output logic [63:0] out_data
);
    localparam int BW = $clog2(BURST);
    localparam int FW = $clog2(FIFO);
    typedef enum logic [2:0] {S_IDLE, S_DESC, S_DESC_WAIT, S_GO, S_TA, S_DRAIN, S_POLL, S_POLL_WAIT} state_t;
    state_t st;

    logic [28:0] next;                       // the next beat to ask for
    logic [26:0] left;                       // beats still to ask for
    logic [FW:0] inflight;                   // asked for, not yet in the FIFO
    logic [1:0]  dk;                         // descriptor beats received
    logic [31:0] ta_at, ta_len, fill_at;
    logic        fill_done;                  // the parameters' end is known (no fill word, or its count final)
    logic [7:0]  pdly;                       // clocks to the fill word's next read
    logic        fill_hi;                    // the fill word's half of its beat

    logic        f_wr;
    logic [FW:0] f_count;
    // a beat is registered here before the FIFO (timing: the port's data register can be placed far from the RAM);
    // it counts as in flight until it is written
    (* dont_merge *) logic [63:0] f_din;
    sync_fifo #(.W(64), .DEPTH(FIFO)) u_beats (
        .clk, .rst, .wr(f_wr), .din(f_din), .pop(out_valid && out_ready),
        .dout(out_data), .dvalid(out_valid), .count(f_count)
    );
    always_ff @(posedge clk) begin
        f_wr <= m_dout_ready && (st == S_TA || st == S_DRAIN);
        f_din <= m_dout;
        if (rst) f_wr <= 1'b0;
    end

    // the next burst: up to the BURST boundary and what is left
    wire [BW:0]  to_edge = (BW + 1)'(BURST) - {1'b0, next[BW-1:0]};
    wire [BW:0]  n_burst = ({{(27 - BW - 1){1'b0}}, to_edge} > left) ? left[BW:0] : to_edge;
    wire         room    = {1'b0, f_count} + {1'b0, inflight} + {{FW - BW{1'b0}}, n_burst} <= (FW + 2)'(FIFO);
    wire         got     = f_wr;             // a beat into the FIFO
    wire         asked   = m_rd && !m_busy;

    assign busy = st != S_IDLE;

    always_ff @(posedge clk) begin
        if (asked) m_rd <= 1'b0;
        case (st)
            S_IDLE: if (start) begin
                st <= S_DESC; desc_v <= 1'b0; dk <= 2'd0;
            end
            S_DESC: if (!m_rd) begin
                m_rd <= 1'b1; m_addr <= desc[31:3]; m_bcnt <= 8'd4; st <= S_DESC_WAIT;
            end
            S_DESC_WAIT: if (m_dout_ready) begin
                case (dk)
                    2'd0: begin ta_at <= m_dout[31:0]; ta_len <= m_dout[63:32]; end
                    2'd1: begin regs_at <= m_dout[31:0]; vram_at <= m_dout[63:32]; end
                    2'd2: begin fill_at <= m_dout[31:0]; regs_b_at <= m_dout[63:32]; end
                    default: begin field <= m_dout[1:0]; big <= m_dout[3]; end
                endcase
                dk <= dk + 2'd1;
                if (dk == 2'd3) begin
                    desc_v <= 1'b1;
                    next <= ta_at[31:3];
                    fill_done <= fill_at == 32'd0;
                    left <= (fill_at != 32'd0) ? 27'd0 : 27'(ta_len[31:3]);
                    pdly <= 8'd0;
                    st <= S_GO;
                end
            end
            S_GO: if (go) st <= (left == '0 && (fill_done || abort)) ? S_DRAIN : S_TA;
            S_TA: if (!m_rd || asked) begin
                if (left == '0 && (fill_done || abort)) st <= S_DRAIN;
                else if (left == '0) begin
                    // streamed, all asked for below the count: the fill word again once the beats asked for are in
                    if (pdly != 8'd0) pdly <= pdly - 8'd1;
                    else if (inflight == '0 && !f_wr && !(m_rd && !asked)) begin
                        m_rd <= 1'b1; m_addr <= fill_at[31:3]; m_bcnt <= 8'd1; fill_hi <= fill_at[2];
                        st <= S_POLL;
                    end
                end
                else if (room && !(m_rd && !asked)) begin
                    m_rd <= 1'b1; m_addr <= next; m_bcnt <= 8'(n_burst);
                    next <= next + 29'(n_burst);
                    left <= left - 27'(n_burst);
                end
            end
            S_POLL: if (asked) st <= S_POLL_WAIT;
            S_POLL_WAIT: if (m_dout_ready) begin
                logic [31:0] w;
                logic [29:0] d;
                w = fill_hi ? m_dout[63:32] : m_dout[31:0];
                // what the count adds beyond the beats asked for so far (none for a count below them: a fill word
                // never goes back, and a wrong one must not send the reader through memory); final with bit 31
                d = ({1'b0, ta_at[31:3]} + {2'd0, w[30:3]}) - {1'b0, next};
                left <= d[29] ? '0 : 27'(d);
                fill_done <= w[31];
                pdly <= 8'(POLL - 1);
                st <= S_TA;
            end
            S_DRAIN: if (inflight == '0 && !f_wr && !out_valid && f_count == '0 && !m_rd) st <= S_IDLE;
            default: st <= S_IDLE;
        endcase
        inflight <= inflight + ((st == S_TA && (!m_rd || asked) && left != '0 && room) ? (FW + 1)'(n_burst) : '0)
                    - (got ? (FW + 1)'(1) : '0);
        if (rst) begin
            st <= S_IDLE; m_rd <= 1'b0; inflight <= '0; desc_v <= 1'b0;
        end
    end
endmodule
