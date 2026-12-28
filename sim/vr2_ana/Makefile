VERILATOR ?= verilator
OWN  = ../../fpga/own
RTL  = ../../rtl/vr2/vr2_scanout.sv $(OWN)/osd_layer.sv $(OWN)/dc_ram.sv $(OWN)/dv_out.sv $(OWN)/sync_comp.sv \
       $(OWN)/analog_out.sv $(OWN)/vid_vmeter.sv $(OWN)/vid_meter.sv
TB   = tb_vr2_ana.sv
OBJ  = obj_dir
run: $(OBJ)/Vtb_vr2_ana
	python3 run.py
$(OBJ)/Vtb_vr2_ana: $(RTL) $(TB)
	$(VERILATOR) --binary --timing -O3 -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-SYNCASYNCNET -Wno-PINCONNECTEMPTY -Wno-BLKSEQ -Wno-UNUSEDPARAM --top-module tb_vr2_ana -Mdir $(OBJ) $(RTL) $(TB)
clean:
	rm -rf $(OBJ)
.PHONY: run clean
