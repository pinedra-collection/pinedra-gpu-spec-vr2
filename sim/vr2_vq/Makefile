VERILATOR ?= verilator
run: obj_dir/Vtb_vr2_vq
	obj_dir/Vtb_vr2_vq +seed=1 +virt=70 | grep -E "PASS|FAIL|ERROR"
	obj_dir/Vtb_vr2_vq +seed=2 +virt=100 | grep -E "PASS|FAIL|ERROR"
	obj_dir/Vtb_vr2_vq +seed=3 +virt=30 | grep -E "PASS|FAIL|ERROR"
	obj_dir/Vtb_vr2_vq +seed=4 +virt=0 | grep -E "PASS|FAIL|ERROR"
obj_dir/Vtb_vr2_vq: ../../rtl/core/sync_fifo.sv ../../rtl/vr2/vr2_vq_fill.sv tb_vr2_vq.sv
	$(VERILATOR) --binary --timing -Wno-fatal -Wno-lint -Wno-style --top-module tb_vr2_vq -Mdir obj_dir ../../rtl/core/sync_fifo.sv ../../rtl/vr2/vr2_vq_fill.sv tb_vr2_vq.sv
.PHONY: run
