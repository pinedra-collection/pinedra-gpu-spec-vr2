VERILATOR ?= verilator
RTL = ../../rtl/core/sync_fifo.sv ../../rtl/core/binner.sv
BIN = obj_dir/Vtb_binner

# the binner alone: a frame's records in, the heap read back as the record reader reads it, with the memory port
# silent from every clock of the frame's end (doc/VR2_RTL.md section 31)
run: $(BIN)
	@$(BIN) | grep -E "PASS|FAIL|ERROR|^frame"

$(BIN): $(RTL) tb_binner.sv
	$(VERILATOR) --binary --timing -O3 -Wno-fatal -Wno-lint -Wno-style --top-module tb_binner -Mdir obj_dir $(RTL) tb_binner.sv

clean:
	rm -rf obj_dir

.PHONY: run clean
