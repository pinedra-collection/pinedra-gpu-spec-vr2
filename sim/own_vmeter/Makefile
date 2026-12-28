VERILATOR ?= verilator
OWN   = ../../fpga/own
RTL   = $(OWN)/vid_vmeter.sv
TB    = tb_own_vmeter.sv
OBJ   = obj_dir
SEEDS ?= 1 2 3 4
run: $(OBJ)/Vtb_own_vmeter
	@for s in $(SEEDS); do \
		echo "seed $$s"; \
		$(OBJ)/Vtb_own_vmeter +verilator+seed+$$s +verilator+rand+reset+2 || exit 1; \
	done
$(OBJ)/Vtb_own_vmeter: $(RTL) $(TB)
	$(VERILATOR) --binary --timing -O3 -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-BLKSEQ -Wno-INITIALDLY --top-module tb_own_vmeter -Mdir $(OBJ) $(RTL) $(TB)
clean:
	rm -rf $(OBJ)
.PHONY: run clean
