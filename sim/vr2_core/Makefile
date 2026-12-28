# The whole Pinedra GPU SPEC VR2 core (doc/VR2_RTL.md step 7) in tb_core_ring.sv, against the model's
# pictures (gen.py: the options of what the core draws so far).
#   make syn                 every synthetic frame (tools/vr2/synth_frames.py: no title's data), whole; four as fields
#   make run FRAME=syn_tex   one of them (synth_frames.py --list), or a frame saved from a title: FRAME=4500 with
#                            DUMPS=the folder of its tadump_4500.bin
#   make known               the frames the core does not draw as the model does (doc/VR2_RTL.md section 17): each FAILs
VERILATOR ?= verilator
R = ../../rtl
RTL = $(R)/setup/setup_ucode_pkg.sv $(R)/setup/f32_mul.sv $(R)/setup/f32_add.sv $(R)/setup/setup_rf_port.sv \
      $(R)/setup/setup_fp.sv $(R)/setup/setup_int.sv $(R)/setup/setup_unit.sv \
      $(R)/core/sync_fifo.sv $(R)/core/delay_ram.sv $(R)/core/ddr_arb.sv $(R)/core/input_bridge.sv $(R)/core/cmd_proc.sv $(R)/core/binner.sv \
      $(R)/raster/record_prep.sv $(R)/raster/quad_coverage.sv $(R)/raster/quad_planes.sv \
      $(R)/interp/recip_table.sv $(R)/interp/recip27.sv $(R)/interp/persp_divide.sv \
      $(R)/shade/fog_alpha.sv $(R)/tile/tile_pixel_lane.sv $(R)/tile/depth_copy.sv $(R)/core/tile_renderer.sv $(R)/core/rec_fetch.sv $(R)/core/core_top.sv \
      $(R)/texture/lerp8.sv $(R)/texture/lerp8x2.sv $(R)/texture/bilinear.sv $(R)/texture/tex_lod.sv \
      $(R)/texture/tex_decode.sv $(R)/texture/tex_cache.sv $(R)/shade/texenv.sv $(R)/texture/tex_unit.sv \
      $(R)/vr2/vr2_skid.sv $(R)/vr2/vr2_c8.sv $(R)/vr2/vr2_ta_decode.sv $(R)/vr2/f32_div.sv $(R)/vr2/vr2_fe_engine.sv \
      $(R)/vr2/vr2_ta_reader.sv $(R)/vr2/vr2_frame_loader.sv $(R)/vr2/vr2_state.sv $(R)/vr2/vr2_to_setup.sv \
      $(R)/vr2/vr2_tex_tap.sv $(R)/vr2/vr2_vq_fill.sv $(R)/vr2/vr2_sort_buf.sv $(R)/vr2/vr2_vol_walk.sv $(R)/vr2/vr2_scanout.sv
TB  = tb_core_ring.sv
OBJ = obj_dir
FRAME ?= 4500
DUMPS ?= dumps
SYNTH = ../../tools/vr2/synth_frames.py
SYN = flat tex mip blend order fog fog2 vol clip load deep big odd
FIELDS = tex:0 mip:1 vol:0 load:1
run: $(OBJ)/Vtb_core_ring setup_ucode_vr2.hex
	$(if $(filter syn_% known_%,$(FRAME)),python3 $(SYNTH) syn $(FRAME) > /dev/null)
	python3 gen.py $(if $(filter syn_% known_%,$(FRAME)),syn,$(DUMPS))/tadump_$(FRAME).bin
	$(OBJ)/Vtb_core_ring +dumpheap | grep -vE "^(take|profile)"
# one line a frame: its name, the words that differ, PASS or FAIL
one = python3 gen.py syn/tadump_$(1).bin > /dev/null && \
      $(OBJ)/Vtb_core_ring | grep -E "differ|PASS|FAIL" | tr '\n' ' ' | sed "s/^/$(1)$(2): /"; echo
syn: $(OBJ)/Vtb_core_ring setup_ucode_vr2.hex
	python3 $(SYNTH) syn > /dev/null
	@$(foreach f,$(SYN),$(call one,syn_$(f),);)
	@$(foreach f,$(FIELDS),PND_VR2_FIELD=$(lastword $(subst :, ,$(f))) $(call one,syn_$(firstword $(subst :, ,$(f))), field $(lastword $(subst :, ,$(f))));)
known: $(OBJ)/Vtb_core_ring setup_ucode_vr2.hex
	python3 $(SYNTH) syn --known > /dev/null
	@$(foreach f,plane textures,$(call one,known_$(f),);)
setup_ucode_vr2.hex: $(R)/setup/setup_ucode_vr2.hex
	cp $< $@
$(OBJ)/Vtb_core_ring: $(RTL) $(TB)
	$(VERILATOR) --binary --timing -O3 -DVR2 $(DEFS) -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-VARHIDDEN -Wno-UNUSEDPARAM -Wno-MULTITOP -Wno-BLKSEQ -Wno-INITIALDLY -Wno-TIMESCALEMOD -Wno-PINCONNECTEMPTY -I$(R)/vr2 --top-module tb_core_ring -Mdir $(OBJ) $(RTL) $(TB) 2>&1 | grep -E "%Error" | head -20
clean:
	rm -rf $(OBJ) syn mem*.txt expect*.txt info*.txt ring*.txt dump*.txt setup_ucode.hex setup_ucode_vr2.hex vr2_fe_rom.hex
.PHONY: run syn known clean
