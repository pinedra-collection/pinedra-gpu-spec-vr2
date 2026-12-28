VERILATOR ?= verilator
RTL = ../../rtl/vr2/vr2_vol_walk.sv
NQ ?= 2
BIN = obj_dir_$(NQ)/Vtb_vr2_vol_walk
SEEDS ?= 1 2 3 4

run: $(BIN)
	@for s in $(SEEDS); do python3 gen.py $$s 30 t$$s >/dev/null && $(BIN) +prefix=t$$s +seed=$$s | grep -E "PASS|FAIL|pixel"; done

$(BIN): $(RTL) tb_vr2_vol_walk.sv
	$(VERILATOR) --binary --timing -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-INITIALDLY -Wno-BLKSEQ -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-SYMRSVDWORD --top-module tb_vr2_vol_walk -Mdir obj_dir_$(NQ) $(RTL) tb_vr2_vol_walk.sv

clean:
	rm -rf obj_dir_* t*.in t*.exp

.PHONY: run clean
