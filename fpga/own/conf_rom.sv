// conf_rom.sv - The configuration string's memory
// (doc/FRAMEWORK_INTERFACE.md section 7)
//
// 1024 bytes: the core's name and its OSD lines, ended by a zero byte, which main reads a
// character at a time (ctl_core.sv, command 0x14) and interprets by itself. The content is
// fpga/cfgstr.mif, made by fpga/mkconfstr.py from fpga/confstr/*.txt. It has to stay a memory
// block with that file as its content: fpga/build.sh makes every game's core from one compile
// by putting another string into it (quartus_cdb --update_mif).
//
// The data follows the address by two clocks (the block's address register, its data
// register).
//
// A game's own OSD lines (interface level 22, doc/CORE.md section 6): the block has a
// write port, one character a clock, which the core uses to put a program's lines over the string
// from character 96 on (cmd_proc.sv).
// The characters before stay as compiled: the port takes no address below 96.
//
// In this core the write port has a clock of its own, `wclk`: the core runs on its own clock
// (doc/FRAMEWORK_INTERFACE.md section 8.2) and the string is read in the framework's. The block's
// two ports carry the crossing, with no logic between the clocks. A character read in the moment
// it is written is undefined, as with one clock: main reads the string again whenever it builds
// the menu.

module conf_rom #(
    parameter HEX = "cfgstr.hex"                     // simulation: the same bytes for $readmemh
) (
    input  logic       clk,
    input  logic [9:0] addr,
    output logic [7:0] q,
    input  logic       wclk,                         // the write port's clock (the core's)
    input  logic       we,                           // a character of a program's lines
    input  logic [9:0] wa,
    input  logic [7:0] wd
);
    wire wen = we && wa >= 10'd96;                   // the first 96 characters are the core's alone
`ifdef VERILATOR
    logic [7:0] mem [0:1023];
    logic [7:0] m;
    initial $readmemh(HEX, mem);
    always_ff @(posedge clk) begin
        m <= mem[addr];
        q <= m;
    end
    always_ff @(posedge wclk) if (wen) mem[wa] <= wd;
`else
    altsyncram #(
        .operation_mode("DUAL_PORT"),
        .width_a(8), .widthad_a(10), .numwords_a(1024),
        .width_b(8), .widthad_b(10), .numwords_b(1024),
        .init_file("cfgstr.mif"),
        .address_reg_b("CLOCK1"), .outdata_reg_b("CLOCK1"),
        .address_aclr_b("NONE"), .outdata_aclr_b("NONE"),
        .read_during_write_mode_mixed_ports("DONT_CARE"),
        .clock_enable_input_a("BYPASS"), .clock_enable_input_b("BYPASS"), .clock_enable_output_b("BYPASS"),
        .ram_block_type("M10K"),
        .intended_device_family("Cyclone V"),
        .lpm_type("altsyncram"),
        .lpm_hint("ENABLE_RUNTIME_MOD=NO")
    ) u_mem (
        .clock0(wclk), .clock1(clk),
        .wren_a(wen), .address_a(wa), .data_a(wd),
        .address_b(addr), .q_b(q)
    );
`endif
endmodule
