VERILATOR ?= verilator
N ?= 20000
run: obj_dir/Vtb_vr2_tap
	for s in 1 2 3; do python3 gen.py $(N) $$s >/dev/null && obj_dir/Vtb_vr2_tap | grep -E "PASS|FAIL|ERROR"; done
obj_dir/Vtb_vr2_tap: ../../rtl/vr2/vr2_tex_tap.sv tb_vr2_tap.sv
	$(VERILATOR) --binary --timing -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-BLKSEQ -Wno-INITIALDLY --top-module tb_vr2_tap -Mdir obj_dir ../../rtl/vr2/vr2_tex_tap.sv tb_vr2_tap.sv
clean:
	rm -rf obj_dir vectors.txt
.PHONY: run clean
