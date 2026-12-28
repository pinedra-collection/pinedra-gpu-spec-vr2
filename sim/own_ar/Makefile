VERILATOR ?= verilator
OWN   = ../../fpga/own
ROOT  = ../..
OBJ   = obj_dir
WARN  = -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-BLKSEQ -Wno-INITIALDLY \
        -Wno-UNUSEDPARAM -Wno-SYNCASYNCNET -Wno-PINCONNECTEMPTY -Wno-MULTIDRIVEN -Wno-TIMESCALEMOD
# the HDMI picture's stages
RTL   = $(OWN)/vid_geom.sv $(OWN)/vid_fetch.sv $(OWN)/vid_scale.sv $(OWN)/dc_ram.sv
# vid_geom.sv without section 20's rule: the file as it is, vid_ratio's height made the
# framebuffer's own, its modules renamed `_was`: for a framebuffer no more than twice as wide as
# tall the pins must be its, clock for clock. (Until 2026-11-24 the file of commit 89175a2, as it
# stood before the rule; section 24 has changed what vid_geom.sv hands on for a filtered picture
# since, and the comparison is of the rule alone.)
WAS    = $(OBJ)/was
run: vid
# the stages: three outputs side by side (tb_own_ar.sv)
vid: $(OBJ)/Vtb_own_ar
	./$(OBJ)/Vtb_own_ar +verilator+seed+1 +verilator+rand+reset+2 $(ARGS)
$(WAS)/vid_geom_was.sv: $(OWN)/vid_geom.sv
	mkdir -p $(WAS)
	sed -e 's/^module vid_geom /module vid_geom_was /' -e 's/^module vid_ratio /module vid_ratio_was /' \
	    -e 's/vid_ratio u_ratio/vid_ratio_was u_ratio/' \
	    -e 's/^    assign ay = .*;/    assign ay = h;/' $(OWN)/vid_geom.sv > $(WAS)/vid_geom_was.sv
	grep -q '^module vid_geom_was ' $(WAS)/vid_geom_was.sv && grep -q '^module vid_ratio_was ' $(WAS)/vid_geom_was.sv
	grep -q 'vid_ratio_was u_ratio' $(WAS)/vid_geom_was.sv && grep -q '^    assign ay = h;' $(WAS)/vid_geom_was.sv
$(OBJ)/Vtb_own_ar: $(RTL) tb_own_ar.sv $(WAS)/vid_geom_was.sv
	$(VERILATOR) --binary --timing -O3 -Wall -Wno-fatal $(WARN) --top-module tb_own_ar -Mdir $(OBJ) $(RTL) $(WAS)/vid_geom_was.sv tb_own_ar.sv
lint:
	$(VERILATOR) --lint-only -Wall -Wno-DECLFILENAME --top-module vid_ratio $(OWN)/vid_geom.sv
	$(VERILATOR) --lint-only -Wall -Wno-DECLFILENAME --top-module vid_geom $(OWN)/vid_geom.sv
clean:
	rm -rf $(OBJ)
.PHONY: run vid lint clean
