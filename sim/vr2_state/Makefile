VERILATOR ?= verilator
SEEDS ?= 1 2 3
run: obj_dir/Vtb_vr2_state
	@for s in $(SEEDS); do python3 gen.py gen 3000 $$s && obj_dir/Vtb_vr2_state +verilator+seed+$$s >/dev/null && python3 gen.py check || exit 1; done
obj_dir/Vtb_vr2_state: ../../rtl/vr2/vr2_state.sv ../../rtl/vr2/vr2_level.svh tb_vr2_state.sv
	$(VERILATOR) --binary --timing -Wno-fatal -Wno-lint -Wno-style -I../../rtl/vr2 --top-module tb_vr2_state -Mdir obj_dir ../../rtl/vr2/vr2_state.sv tb_vr2_state.sv
.PHONY: run
