VERILATOR ?= verilator
OWN   = ../../fpga/own
RTL   = $(OWN)/gpu_clk.sv $(OWN)/mem_guard.sv $(OWN)/xmail.sv
TB    = tb_own_gclk.sv
OBJ   = obj_dir
SEEDS ?= 1 2 3 4
run: $(OBJ)/Vtb_own_gclk
	@for s in $(SEEDS); do \
		echo "seed $$s"; \
		$(OBJ)/Vtb_own_gclk +verilator+seed+$$s +verilator+rand+reset+2 || exit 1; \
	done
$(OBJ)/Vtb_own_gclk: $(RTL) $(TB)
	$(VERILATOR) --binary --timing -O3 -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-BLKSEQ -Wno-INITIALDLY -Wno-MULTIDRIVEN -Wno-SYNCASYNCNET --top-module tb_own_gclk -Mdir $(OBJ) $(RTL) $(TB)
clean:
	rm -rf $(OBJ)
.PHONY: run clean
