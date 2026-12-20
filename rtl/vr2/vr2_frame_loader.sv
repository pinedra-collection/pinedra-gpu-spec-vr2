// vr2_frame_loader.sv - Pinedra GPU SPEC VR2: what a frame takes from the chip's registers and its object area (doc/SPEC_VR2.md
// §2, §4, §6.2, §6.8, §6.11; doc/VR2_RTL.md §1 step 2), in two phases (PV18). `start` (the packet taken, before the
// parameters): the front end's registers from the block at regs_at, the fog table; then `done`. `start_b` (the frame
// about to be drawn, the frame before it drawn): the drawing's registers from the render's block (regs_b_at, or
// regs_at when 0), the palette, the background polygon and the region array's first tile; then `done_b`. The second
// phase's outputs and the texture memory's address it latches (vram_r) are the renderer's, which it does not change
// while a frame is drawn. The model: model/pinedra/vr2/ta.py
// (parse's frame fields, background(), volumes_shared(), palette_words()) and render.py (the culling threshold, the fog
// density as binary32).
//
// From the register block: its first 0x140 bytes (the registers the spec uses), the fog table (0x200, 128 words) for the
// arithmetic engine, the palette (0x1000, 1,024 words) widened to ARGB8888 by PAL_RAM_CTRL's format for the texture
// unit. From the texture memory through the chip's 32-bit path (offset a at (a & 3) | ((a & 0x3FFFFC) << 1) | 4 when
// a & 0x400000, in the 64-bit view): the background polygon's control word and its three corners' colours, and the
// region array's first tile's words 2 and 4 (the opaque volumes shared with the translucent list when equal).
//
// A DDR master as Pinedra's others: m_rd with the address and burst count held until not m_busy, the beats in order.

module vr2_frame_loader (
    input  logic        clk,
    input  logic        rst,
    input  logic        start,
    input  logic        clear,               // the frame's start (VR2_TA_FRAME): done falls, before the descriptor's read
    input  logic [31:0] regs_at,             // the register block (64-aligned)
    input  logic [31:0] vram_at,             // the texture memory's 64-bit view (64-aligned)
    input  logic        big,                 // ... of 16 MB (the descriptor's field word, bit 3: SPEC_VR2 PV22)
    input  logic [31:0] regs_b_at,           // the render's register block, or 0
    output logic        done,                // from the end of the first phase to the next start
    input  logic        start_b,             // the second phase
    output logic        done_b,              // from its end to the next start_b
    output logic [31:0] vram_r,              // the texture memory's address for the renderer, from the second phase
    output logic        big_r,               // ... and its size, with it
    // DDR master, reads only
    output logic        m_rd,
    output logic [28:0] m_addr,
    output logic [7:0]  m_bcnt,
    input  logic        m_busy,
    input  logic [63:0] m_dout,
    input  logic        m_dout_ready,
    // the arithmetic engine's constants and fog table (two entries a write: 2k in [15:0], 2k + 1 in [31:16])
    output logic [31:0] tiny,
    output logic [31:0] dens,
    output logic        tab_we,
    output logic [5:0]  tab_addr,
    output logic [31:0] tab_data,
    // the palette, ARGB8888, two entries a write (2k in [31:0])
    output logic        pal_we,
    output logic [8:0]  pal_addr,
    output logic [63:0] pal_data,
    // for the renderer
    output logic [31:0] bg_col [3],          // the background's corners' colours
    output logic [31:0] bg_depth,            // ISP_BACKGND_D
    output logic [31:0] fog_col,             // FOG_COL_RAM
    output logic [31:0] text_control,        // TEXT_CONTROL
    output logic [7:0]  alpha_ref,           // PT_ALPHA_REF bits 7-0
    output logic [8:0]  shad_scale,          // FPU_SHAD_SCALE bits 8-0
    // SPEC_VR2 section 6.11 (PV20): a volume's shading leaves the fog's share of a pixel alone: its constant a channel,
    // G = (fog colour (256 - k) + 128) >> 8 with k the scale, r in the low byte. The fog colour is the frame's (the
    // front end's block's, taken when the drawing's block is read: the next frame's may come while this one is drawn)
    output logic [23:0] shad_g,
    output logic        presort,             // ISP_FEED_CFG bit 0
    output logic        vol_shared
);
    typedef enum logic [3:0] {S_IDLE, S_REGS, S_FOG, S_PAL, S_BG_ISP, S_BG_COL, S_REG2, S_REG4, S_DONE, S_DONE_B} state_t;
    state_t st;
    logic [23:0] g_fog;                      // the frame's fog colour for G
    logic [8:0]  g_k;                        // 256 - k
    (* multstyle = "dsp" *) logic [17:0] g_p [3];
    always_ff @(posedge clk) begin
        g_k <= 9'd256 - {1'b0, shad_scale[7:0]};
        g_p[0] <= {1'b0, g_fog[23:16]} * g_k;                // r
        g_p[1] <= {1'b0, g_fog[15:8]} * g_k;                 // g
        g_p[2] <= {1'b0, g_fog[7:0]} * g_k;                  // b
        for (int c = 0; c < 3; c++) shad_g[8*c +: 8] <= 8'((g_p[c] + 18'd128) >> 8);
    end
    logic        ph_b;                       // the second phase runs
    logic [31:0] rb_at;                      // its register block

    // block reads: bursts of 8 beats, the next asked for when the one before was taken
    logic [28:0] b_next;
    logic [9:0]  b_ask, b_got;               // beats still to ask for; received
    wire         asked = m_rd && !m_busy;

    logic [31:0] r_param_base, r_region_base, r_cull, r_bgt, r_fog_density, r_pal_ctrl;
    logic [31:0] dens_c;                     // the density converted, a clock behind its register (timing)
    logic [1:0]  pal_fmt;
    logic [31:0] isp, reg2;
    logic [1:0]  ck;                         // the background corner read
    logic        b_wait, b_hi;               // a single word asked for; its half of the beat
    logic [23:0] r_stride, r_c0;             // a vertex's bytes (3 + skip words); the first corner's colour's offset
    logic [23:0] w_addr;                     // a 32-bit path word's address (in the texture memory: its bit 23 counts
                                             // in 16 MB only)

    // a word of the 32-bit path: its beat in the 64-bit view, and which half of the beat (the address's bit 22 chooses
    // the bank; in 16 MB each half of the memory is interleaved by itself: the address's bit 23 stays)
    function automatic logic [31:0] off64(input logic [23:0] a, input logic b);
        return {8'd0, b & a[23], a[21:2], 3'd0} | (a[22] ? 32'd4 : 32'd0);
    endfunction
    wire [31:0] w_byte = vram_r + off64(w_addr, big_r);

    // an entry of the palette as ARGB8888
    function automatic logic [31:0] pal(input logic [31:0] e, input logic [1:0] fmt);
        logic [7:0] a, r, g, b;
        logic [15:0] p;
        p = e[15:0];
        case (fmt)
            2'd0: begin a = p[15] ? 8'd255 : 8'd0; r = {p[14:10], p[14:12]}; g = {p[9:5], p[9:7]}; b = {p[4:0], p[4:2]}; end
            2'd1: begin a = 8'd255; r = {p[15:11], p[15:13]}; g = {p[10:5], p[10:9]}; b = {p[4:0], p[4:2]}; end
            2'd2: begin a = {p[15:12], p[15:12]}; r = {p[11:8], p[11:8]}; g = {p[7:4], p[7:4]}; b = {p[3:0], p[3:0]}; end
            default: return e;
        endcase
        return {a, r, g, b};
    endfunction

    // FOG_DENSITY (bits 15-8 a mantissa over 128, 7-0 a signed exponent) as binary32, by Pinedra's rules (no rounding:
    // 8 bits; below the smallest normal +0, above the largest +inf)
    function automatic logic [31:0] density(input logic [31:0] w);
        logic [7:0] m;
        logic [2:0] lead;
        logic signed [10:0] e;
        logic [22:0] frac;
        m = w[15:8];
        if (m == 8'd0) return 32'd0;
        lead = m[7] ? 3'd7 : m[6] ? 3'd6 : m[5] ? 3'd5 : m[4] ? 3'd4 : m[3] ? 3'd3 : m[2] ? 3'd2 : m[1] ? 3'd1 : 3'd0;
        e = $signed({8'd0, lead}) + $signed({{3{w[7]}}, w[7:0]}) + 11'sd120;
        frac = 23'({m, 23'd0} >> lead);                   // the bits below the leading one, at the top
        if (e <= 11'sd0) return 32'd0;
        if (e >= 11'sd255) return 32'h7F80_0000;
        return {1'b0, e[7:0], frac};
    endfunction
    always_ff @(posedge clk) dens_c <= density(r_fog_density);

    // Pinedra's rules on a binary32 word: subnormals and NaN as +0, -0 as +0
    function automatic logic [31:0] flush(input logic [31:0] w);
        return (w[30:23] == 8'd0 || (w[30:23] == 8'hFF && w[22:0] != '0)) ? 32'd0 : w;
    endfunction


    always_ff @(posedge clk) begin
        tab_we <= 1'b0;
        pal_we <= 1'b0;
        if (asked) m_rd <= 1'b0;
        // from the registers read, while the palette comes: the background polygon's vertex size (3 + skip words) and
        // its first corner's colour, past the 3 control words and the tag offset's vertices, after x, y, z
        if (st == S_PAL) begin
            r_stride <= 24'({3'd3 + {1'b0, r_bgt[26:24]}, 2'd0});
            r_c0     <= 24'd24 + 24'(r_bgt[2:0]) * 24'({3'd3 + {1'b0, r_bgt[26:24]}, 2'd0});
        end
        // the block reads' requests
        if ((st == S_REGS || st == S_FOG || st == S_PAL) && b_ask != '0 && (!m_rd || asked)) begin
            m_rd <= 1'b1; m_addr <= b_next; m_bcnt <= 8'd8;
            b_next <= b_next + 29'd8; b_ask <= b_ask - 10'd8;
        end
        case (st)
            S_IDLE: if (start) begin
                done <= 1'b0; ph_b <= 1'b0; st <= S_REGS; b_next <= regs_at[31:3]; b_ask <= 10'd40; b_got <= '0;
            end else if (start_b) begin
                logic [31:0] rb;
                rb = (regs_b_at != 32'd0) ? regs_b_at : regs_at;
                done_b <= 1'b0; ph_b <= 1'b1; rb_at <= rb; vram_r <= vram_at; big_r <= big;
                g_fog <= fog_col[23:0];
                st <= S_REGS; b_next <= rb[31:3]; b_ask <= 10'd40; b_got <= '0;
            end
            S_REGS: if (m_dout_ready) begin
                // the front end's registers in the first phase, the drawing's in the second
                if (!ph_b) case (b_got)
                    10'd15: r_cull        <= m_dout[31:0];
                    10'd22: fog_col       <= m_dout[31:0];
                    10'd23: r_fog_density <= m_dout[31:0];
                    10'd28: text_control  <= m_dout[63:32];
                    10'd35: alpha_ref     <= m_dout[39:32];
                    default: ;
                endcase
                else case (b_got)
                    10'd4:  r_param_base  <= m_dout[31:0];
                    10'd5:  r_region_base <= m_dout[63:32];
                    10'd14: shad_scale    <= m_dout[40:32];
                    10'd17: begin bg_depth <= m_dout[31:0]; r_bgt <= m_dout[63:32]; end
                    10'd19: presort       <= m_dout[0];
                    10'd33: pal_fmt       <= m_dout[1:0];
                    default: ;
                endcase
                b_got <= b_got + 10'd1;
                if (b_got == 10'd39) begin
                    if (!ph_b) begin st <= S_FOG; b_next <= regs_at[31:3] + 29'h40; b_ask <= 10'd64; end
                    else begin st <= S_PAL; b_next <= rb_at[31:3] + 29'h200; b_ask <= 10'd512; end
                    b_got <= '0;
                end
            end
            S_FOG: if (m_dout_ready) begin
                tab_we <= 1'b1; tab_addr <= b_got[5:0]; tab_data <= {m_dout[47:32], m_dout[15:0]};
                b_got <= b_got + 10'd1;
                if (b_got == 10'd63) st <= S_DONE;
            end
            S_PAL: if (m_dout_ready) begin
                pal_we <= 1'b1; pal_addr <= b_got[8:0];
                pal_data <= {pal(m_dout[63:32], pal_fmt), pal(m_dout[31:0], pal_fmt)};
                b_got <= b_got + 10'd1;
                if (b_got == 10'd511) begin
                    st <= S_BG_ISP;
                    // the background polygon: (PARAM_BASE & 0xF00000) + the tag address x 4
                    w_addr <= 24'((r_param_base & 32'hF0_0000) + {9'd0, r_bgt[23:3], 2'd0});
                end
            end
            // single words of the 32-bit path
            S_BG_ISP, S_BG_COL, S_REG2, S_REG4: begin
                if (!m_rd && !b_wait) begin
                    m_rd <= 1'b1; m_addr <= w_byte[31:3]; m_bcnt <= 8'd1; b_wait <= 1'b1; b_hi <= w_byte[2];
                end
                if (m_dout_ready && b_wait) begin
                    logic [31:0] w;
                    w = b_hi ? m_dout[63:32] : m_dout[31:0];
                    b_wait <= 1'b0;
                    case (st)
                        S_BG_ISP: begin
                            isp <= w;
                            // the first corner: 3 control words, then the tag offset's vertices; its colour after x, y, z
                            // and, when textured, the texture coordinates (one word with 16-bit ones, else two)
                            w_addr <= w_addr + r_c0 + (w[25] ? (w[22] ? 24'd4 : 24'd8) : 24'd0);
                            ck <= 2'd0;
                            st <= S_BG_COL;
                        end
                        S_BG_COL: begin
                            bg_col[ck] <= w;
                            w_addr <= w_addr + r_stride;
                            ck <= ck + 2'd1;
                            if (ck == 2'd2) begin st <= S_REG2; w_addr <= 24'(r_region_base + 32'd8); end
                        end
                        S_REG2: begin reg2 <= w; st <= S_REG4; w_addr <= 24'(r_region_base + 32'd16); end
                        default: begin                                          // S_REG4
                            vol_shared <= w == reg2;
                            st <= S_DONE_B;
                        end
                    endcase
                end
            end
            S_DONE: begin tiny <= flush(r_cull); dens <= dens_c; done <= 1'b1; st <= S_IDLE; end
            S_DONE_B: begin done_b <= 1'b1; st <= S_IDLE; end
            default: st <= S_IDLE;
        endcase
        if (start && st != S_IDLE) begin done <= 1'b0; end
        // the parameter reader waits for done after the descriptor: without this it saw the frame before's (start
        // comes a clock after the descriptor) and read the parameters while the registers loaded, the setup feeder's
        // snapshot writes beside the loader's reads on the same DDR master (a device's hang, the tables changing
        // under the engine)
        if (clear) done <= 1'b0;
        if (rst) begin
            st <= S_IDLE; m_rd <= 1'b0; done <= 1'b0; done_b <= 1'b0; tab_we <= 1'b0; pal_we <= 1'b0; b_wait <= 1'b0;
        end
    end
endmodule
