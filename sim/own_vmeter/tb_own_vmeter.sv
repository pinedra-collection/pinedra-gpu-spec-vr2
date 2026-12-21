// tb_own_vmeter.sv - Bench of the VR2 core's video counted in its own clock (doc/FRAMEWORK_INTERFACE.md section 8.1):
// fpga/own/vid_vmeter.sv against a made-up video of known numbers, as the scanout gives it (registered line sync,
// field sync, data enable and field).
//
// Checked for each video: de1 is the first active line's data enable in video clocks, to the clock (main's video
// clock and, without the frame count, its colour carrier are computed from it: a count of 1,281 for 1,280 clocks
// is 0.08 percent and a TV without colour); bp1 the clocks from the line sync's end to the first active pixel; frame
// the clocks from one field sync to the next, both fields' when the field alternates; the three change only with
// the toggle and the toggle changes once a field.
`timescale 1ps/1ps
module tb_own_vmeter;
    logic vclk = 0;
    always #20000 vclk = ~vclk;                       // 25 MHz; the unit counts clocks, any clock would do

    int errors = 0;
    task automatic err(input string s);
        errors++;
        if (errors < 30) $display("ERROR %0t: %s", $time, s);
    endtask

    // ---------------------------------------------------------------- the video
    int L = 100, HSW = 8, B = 12, N = 64, LINES = 20, FIRST = 5, ACTIVE = 10;
    bit inter = 0;
    int x = 0, y = 0;
    bit fld = 0;
    logic hs = 0, vs = 0, de = 0, f1 = 0;
    always @(posedge vclk) begin
        if (x >= L - 1) begin
            x <= 0;
            if (y >= LINES + ((inter && fld) ? 1 : 0) - 1) begin
                y <= 0;
                fld <= inter ? !fld : 1'b0;
            end else y <= y + 1;
        end else x <= x + 1;
        hs <= x < HSW;
        vs <= y < 3;
        de <= y >= FIRST && y < FIRST + ACTIVE && x >= HSW + B && x < HSW + B + N;
        f1 <= fld;
    end

    logic        tog;
    logic [15:0] de1;
    logic [13:0] bp1;
    logic [23:0] frame;
    vid_vmeter dut (.vclk(vclk), .hs(hs), .vs(vs), .de(de), .f1(f1), .tog(tog), .de1(de1), .bp1(bp1), .frame(frame));

    // the counts stand still between two toggles
    logic        tog_q = 0, watch = 0;
    logic [15:0] de1_q = 0;
    logic [13:0] bp1_q = 0;
    logic [23:0] frame_q = 0;
    int          togs = 0;
    always @(posedge vclk) begin
        tog_q <= tog; de1_q <= de1; bp1_q <= bp1; frame_q <= frame;
        if (tog != tog_q) togs <= togs + 1;
        if (watch && tog == tog_q && (de1 != de1_q || bp1 != bp1_q || frame != frame_q))
            err("a count changed without the toggle");
    end

    task automatic video(input string name, input int l, input int hsw, input int b, input int n, input int lines,
                         input int first, input int active, input bit il);
        int want, t0;
        watch = 0;
        @(negedge vclk);
        L = l; HSW = hsw; B = b; N = n; LINES = lines; FIRST = first; ACTIVE = active; inter = il;
        x = 0; y = 0; fld = 0;
        repeat (5) @(posedge vs);                     // whole fields of this video behind the unit's numbers
        repeat (3) @(posedge vclk);
        want = il ? (2 * lines + 1) * l : lines * l;
        if (int'(de1) != n) err($sformatf("%s: de1 %0d, the data enable lasts %0d clocks", name, de1, n));
        if (int'(bp1) != b) err($sformatf("%s: bp1 %0d, the first pixel is %0d clocks after the sync", name, bp1, b));
        if (int'(frame) != want) err($sformatf("%s: frame %0d, a frame has %0d clocks", name, frame, want));
        watch = 1;
        t0 = togs;
        repeat (4) @(posedge vs);
        repeat (3) @(posedge vclk);
        if (togs - t0 != 4) err($sformatf("%s: %0d toggles in four fields", name, togs - t0));
        if (int'(de1) != n || int'(bp1) != b || int'(frame) != want) err($sformatf("%s: the numbers did not stay", name));
        $display("%-28s de1 %0d  bp1 %0d  frame %0d", name, de1, bp1, frame);
    endtask

    initial begin
        video("a small one",               100,   8,  12,   64,  20,  5,  10, 0);
        video("a pixel's line",             50,   4,   3,    1,  12,  4,   2, 0);
        video("the sync's end, a pixel on", 60,   6,   1,   40,  12,  3,   6, 0);
        video("480p",                      794,  95,  48,  640, 525, 35, 480, 0);
        video("240p at 15 kHz",           1588, 118, 114, 1280, 263, 18, 240, 0);
        video("480i at 15 kHz",           1588, 118, 114, 1280, 262, 18, 240, 1);
        video("a small one, interlaced",   100,   8,  12,   64,  20,  5,  10, 1);
        if (errors == 0) $display("PASS");
        else $display("FAIL: %0d errors", errors);
        $finish;
    end
    final if (errors != 0) $fatal(1, "errors");
endmodule
