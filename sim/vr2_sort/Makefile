VERILATOR ?= verilator
RTL = ../../rtl/core/sync_fifo.sv ../../rtl/vr2/vr2_sort_buf.sv
BIN = obj_dir/Vtb_vr2_sort_buf
SEEDS ?= 1 2 3 4 5 6

run: $(BIN)
	@for s in $(SEEDS); do python3 gen.py $$s 40 t$$s >/dev/null && $(BIN) +prefix=t$$s +seed=$$s | grep -E "PASS|FAIL|SORTBUF|job|expected"; done
	@for s in $(SEEDS); do python3 gen.py $$s 40 l$$s >/dev/null && $(BIN) +prefix=l$$s +seed=$$s +lag=300 | grep -E "PASS|FAIL|SORTBUF|job|expected"; done

$(BIN): $(RTL) tb_vr2_sort_buf.sv
	$(VERILATOR) --binary --timing -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-INITIALDLY -Wno-BLKSEQ -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND --top-module tb_vr2_sort_buf -Mdir obj_dir $(RTL) tb_vr2_sort_buf.sv

lint:
	$(VERILATOR) --lint-only -Wall -Wno-DECLFILENAME $(RTL) --top-module vr2_sort_buf

clean:
	rm -rf obj_dir t*.in t*.exp

.PHONY: run lint clean
