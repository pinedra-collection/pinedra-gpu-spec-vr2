VERILATOR ?= verilator
run: obj_dir/Vtb_vr2_dec
	for s in 1 2; do python3 gen.py 20000 $$s >/dev/null && obj_dir/Vtb_vr2_dec | grep -E "PASS|FAIL|ERROR"; done
obj_dir/Vtb_vr2_dec: ../../rtl/texture/tex_decode.sv tb_vr2_dec.sv
	$(VERILATOR) --binary --timing -Wno-fatal -Wno-lint -Wno-style -DVR2 --top-module tb_vr2_dec -Mdir obj_dir ../../rtl/texture/tex_decode.sv tb_vr2_dec.sv
.PHONY: run
