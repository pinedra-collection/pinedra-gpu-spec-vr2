VERILATOR ?= verilator
RTL    = ../../rtl/vr2/vr2_skid.sv ../../rtl/vr2/vr2_c8.sv ../../rtl/vr2/vr2_ta_decode.sv
TB     = tb_vr2_ta_decode.sv
OBJ    = obj_dir
BIN    = $(OBJ)/Vtb_vr2_ta_decode
TRACE  = python3 ../../tools/vr2/fe_trace.py
# saved frames of Crazy Taxi (the original game in Flycast), outside the repository
FRAMES ?= frames

run: random frames

$(BIN): $(RTL) $(TB)
	$(VERILATOR) --binary --timing -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-INITIALDLY -Wno-BLKSEQ -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND --top-module tb_vr2_ta_decode -Mdir $(OBJ) $(RTL) $(TB)

random: $(BIN)
	for s in 1 2 3 4; do $(TRACE) random 20000 $$s t_rand$$s && $(BIN) +beats=t_rand$$s.beats +tokens=t_rand$$s.tokens +seed=$$s | grep -E "PASS|FAIL|token|model"; done

frames: $(BIN)
	@if [ -d $(FRAMES) ]; then for f in $(FRAMES)/*.bin; do n=t_$$(basename $$f .bin); $(TRACE) frame $$f $$n >/dev/null && $(BIN) +beats=$$n.beats +tokens=$$n.tokens | grep -E "PASS|FAIL|token|model"; done; else echo "no frames in $(FRAMES)"; fi

lint:
	$(VERILATOR) --lint-only -Wall -Wno-DECLFILENAME $(RTL) --top-module vr2_ta_decode

clean:
	rm -rf $(OBJ) t_*.beats t_*.tokens

.PHONY: run random frames lint clean

# the arithmetic engine (rtl/vr2/vr2_fe_engine.sv) against the executor's stream (tools/vr2/fe_ucode.py)
ERTL = ../../rtl/setup/f32_add.sv ../../rtl/setup/f32_mul.sv ../../rtl/vr2/f32_div.sv ../../rtl/core/sync_fifo.sv ../../rtl/vr2/vr2_fe_engine.sv
EBIN = $(OBJ)_e/Vtb_vr2_fe_engine
UCODE = python3 ../../tools/vr2/fe_ucode.py

../../rtl/vr2/vr2_fe_rom.hex: ../../tools/vr2/fe_ucode.py
	$(UCODE) rom ../../rtl/vr2/vr2_fe_rom.hex

$(EBIN): $(ERTL) tb_vr2_fe_engine.sv ../../rtl/vr2/vr2_fe_rom.hex
	$(VERILATOR) --binary --timing -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-INITIALDLY -Wno-BLKSEQ -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -I../../rtl/vr2 --top-module tb_vr2_fe_engine -Mdir $(OBJ)_e $(ERTL) tb_vr2_fe_engine.sv

engine: $(EBIN)
	@for p in $(PREFIXES); do $(UCODE) stream $$p >/dev/null && $(EBIN) +prefix=$$p | grep -E "PASS|FAIL|token|executor"; done

PREFIXES ?= $(basename $(wildcard t_tadump_*.draw)) t_rand1 t_rand2 t_rand3 t_rand4
.PHONY: engine

# the whole front end so far: memory -> reader -> decoder -> engine
FRTL = ../../rtl/vr2/vr2_state.sv ../../rtl/core/sync_fifo.sv ../../rtl/core/ddr_arb.sv ../../rtl/vr2/vr2_frame_loader.sv ../../rtl/vr2/vr2_ta_reader.sv ../../rtl/vr2/vr2_skid.sv ../../rtl/vr2/vr2_c8.sv ../../rtl/vr2/vr2_ta_decode.sv ../../rtl/setup/f32_add.sv ../../rtl/setup/f32_mul.sv ../../rtl/vr2/f32_div.sv ../../rtl/vr2/vr2_fe_engine.sv ../../rtl/vr2/vr2_to_setup.sv
FBIN = $(OBJ)_f/Vtb_vr2_fe

$(FBIN): $(FRTL) tb_vr2_fe.sv ../../rtl/vr2/vr2_fe_rom.hex
	$(VERILATOR) --binary --timing -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-INITIALDLY -Wno-BLKSEQ -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -I../../rtl/vr2 --top-module tb_vr2_fe -Mdir $(OBJ)_f $(FRTL) tb_vr2_fe.sv

fe: $(FBIN)
	@for p in $(PREFIXES); do $(UCODE) stream $$p >/dev/null && $(FBIN) +prefix=$$p | grep -E "PASS|FAIL|token|executor"; done
.PHONY: fe
