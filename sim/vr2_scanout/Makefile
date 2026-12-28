VERILATOR ?= verilator
RTL  = ../../rtl/vr2/vr2_scanout.sv
TB   = tb_vr2_scanout.sv
OBJ  = obj_dir
run: $(OBJ)/Vtb_vr2_scanout
	python3 run.py
$(OBJ)/Vtb_vr2_scanout: $(RTL) $(TB)
	$(VERILATOR) --binary --timing -O3 -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-SYNCASYNCNET --top-module tb_vr2_scanout -Mdir $(OBJ) $(RTL) $(TB)
clean:
	rm -rf $(OBJ) dump_*.txt
.PHONY: run clean
