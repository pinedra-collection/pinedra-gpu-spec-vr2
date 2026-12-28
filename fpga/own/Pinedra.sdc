# Pinedra.sdc - Timing constraints of Pinedra's core in our own framework
# (doc/TIMING.md; doc/FRAMEWORK_INTERFACE.md section 13.6; fpga/own/README.md)

# the board's three 50 MHz clocks
create_clock -name clk1_50 -period 20.000 [get_ports clk1_50]
create_clock -name clk2_50 -period 20.000 [get_ports clk2_50]
create_clock -name clk3_50 -period 20.000 [get_ports clk3_50]

# the PLLs' clocks: the core's 100 MHz, 25 MHz and 200 MHz (u_pll), the HDMI pixel clock as
# the PLL makes it before main has set a mode, 148.5 MHz (u_hpll), the audio clock (u_apll).
# The HPS's user clock and the routed SPI's clock are made in ip/intel.sdc.
derive_pll_clocks
derive_clock_uncertainty

# Main sets the pixel clock for its mode, up to what the transmitter takes (165 MHz): the
# pixel clock's paths are asked for that much.
set_clock_uncertainty -setup -add -to [get_clocks {u_hpll|*}] 0.650

# Each of these is on its own: what crosses between them goes through flip-flops in a row, or
# is a value that stands still while it is taken (doc in each block's head). The core's three
# clocks are one group, every path between them timed by their edges (u_pll|* takes the 200 MHz
# as it takes the others: doc/FRAMEWORK_INTERFACE.md section 22); so are the two clocks of the
# pins' registers, which are one of the others each (the clock multiplexers pass them on).
set_clock_groups -asynchronous \
    -group [get_clocks {u_pll|*}] \
    -group [get_clocks {u_hpll|*}] \
    -group [get_clocks {u_apll|*}] \
    -group [get_clocks {clk1_50}] \
    -group [get_clocks {clk2_50}] \
    -group [get_clocks {clk3_50}] \
    -group [get_clocks {*|fpga_interfaces|clocks_resets|h2f_user0_clk}] \
    -group [get_clocks {*|fpga_interfaces|peripheral_spim0|sclk_out}] \
    -group [get_clocks {*|fpga_interfaces|peripheral_i2c2|out_clk}]

# Main's word (the HPS's general-purpose output) is clocked by nothing the FPGA sees: its
# bits may arrive apart by less than a clock (main_link.sv), so their way to the first
# flip-flops is kept short and even.
set_net_delay -max 4.000 -from [get_pins -compatibility_mode {*|fpga_interfaces|h2f_gp|gp_out[*]}] -to [get_registers {*main_link:u_link|o1[*]}]

# Main's settings into the core's video clock (25 MHz: the analog overlay's video side, the
# colour encoder, the analog pins' stage): the control block's registers (ctl_system.sv), the
# top level's settings made from them (yc_on, ypbpr_a, sub_on, dv) and the analog overlay's copies of
# main's commands (osd_layer.sv's c_*, taken into v_* at a frame's start after its toggle `upd`
# has come through `u`) are taken on that clock while they stand still, so neither setup nor
# hold is a question there. The two clocks are of one PLL and timed together, and at 41,000
# ALMs the fitter left the hold of one or another of these paths at -0.4 to -0.6 ns (the
# encoder's yc_inc into inc_r, the overlay's c_h into v_h: seeds 4 and 8 of the merged tree,
# 2026-11-24), where routing was too tight to delay them. The core's own video into that clock
# stays timed.
set_false_path -from [get_registers {*ctl_system:u_sys|* yc_on ypbpr_a sub_on dv *osd_layer:u_osd_a|c_* *osd_layer:u_osd_a|upd}] -to [get_clocks {u_pll|*general?1?.gpll*}]

# The VR2 core's analog video clock (u_vpll, doc/VR2_RTL.md R8; only in the VR2 build): a PLL of its own, set by
# vid_width.sv from 25 MHz (the picture's full width) to 31.25 MHz (80 %): on its own against every other clock, and
# its paths asked for the fastest (8 ns of the 40 taken off). Main's settings into it as into the core's 25 MHz above.
if {[get_collection_size [get_clocks -nowarn {u_vpll|*}]] > 0} {
    set_clock_groups -asynchronous -group [get_clocks {u_vpll|*}] \
        -group [remove_from_collection [all_clocks] [get_clocks {u_vpll|*}]]
    set_clock_uncertainty -setup -add -to [get_clocks {u_vpll|*}] 8.000
    set_false_path -from [get_registers {*ctl_system:u_sys|* yc_on ypbpr_a sub_on dv *osd_layer:u_osd_a|c_* *osd_layer:u_osd_a|upd}] -to [get_clocks {u_vpll|*}]
}
# The VR2 core's own clock (u_gpll, through the clock control block u_gsel; FRAMEWORK_INTERFACE.md section 8.2): timed at
# its 100 MHz as compiled (the faster settings gpu_clk.sv makes are not), on its own against every other clock. What
# crosses goes through xmail.sv's mailboxes, the memory port's stage and the resets' flip-flops.
if {[get_collection_size [get_clocks -nowarn {u_gpll|*}]] > 0} {
    set_clock_groups -asynchronous -group [get_clocks {u_gpll|*}] \
        -group [remove_from_collection [all_clocks] [get_clocks {u_gpll|*}]]
    # The memory port's own paths are timed at the fastest setting's period (133.3 MHz, 7.5 ns), not at the 100 MHz
    # of the compile: the port's busy into the arbiter's queue and the port's stage, the commands and the write data
    # into the port, the read data out of it. A busy that comes late leaves the arbiter's queue in a state it does not
    # leave again, and the core hangs (doc/VR2_RTL.md section 11: at 100 MHz the fitter had no reason to keep these
    # paths short, and at 133 MHz they missed by up to 1.2 ns in every compile looked at).
    set_max_delay -from [get_keepers {*fpga_interfaces|f2sdram~FF_*}] -to [get_clocks {u_gpll|*}] 7.500
    set_max_delay -from [get_clocks {u_gpll|*}] -to [get_keepers {*fpga_interfaces|f2sdram~FF_*}] 7.500
}
