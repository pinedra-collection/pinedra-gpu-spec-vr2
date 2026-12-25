VERILATOR ?= verilator
OWN   = ../../fpga/own
RTL   = $(OWN)/pll_share.sv $(OWN)/vid_width.sv $(OWN)/gpu_clk.sv
TB    = tb_own_pshare.sv
OBJ   = obj_dir
run: $(OBJ)/Vtb_own_pshare
	$(OBJ)/Vtb_own_pshare +verilator+rand+reset+2
	$(OBJ)/Vtb_own_pshare +verilator+rand+reset+2 +nowd
$(OBJ)/Vtb_own_pshare: $(RTL) $(TB)
	$(VERILATOR) --binary --timing -O3 -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-BLKSEQ -Wno-INITIALDLY --top-module tb_own_pshare -Mdir $(OBJ) $(RTL) $(TB)
clean:
	rm -rf $(OBJ)
.PHONY: run clean
