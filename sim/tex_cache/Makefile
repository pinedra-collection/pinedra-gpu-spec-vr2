VERILATOR ?= verilator
RTL = ../../rtl/core/sync_fifo.sv ../../rtl/texture/tex_cache.sv
N ?= 3000
SEED ?= 1
# the default is VR2's layouts (target vr2 below); run is the GL core's layouts, which this tree's cache no longer has
.DEFAULT_GOAL := vr2
run: obj_dir/Vtb_tex_cache
	python3 gen.py $(N) $(SEED)
	obj_dir/Vtb_tex_cache
obj_dir/Vtb_tex_cache: $(RTL) tb_tex_cache.sv
	$(VERILATOR) --binary --timing -O3 -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-BLKSEQ -Wno-INITIALDLY -Wno-VARHIDDEN --top-module tb_tex_cache -Mdir obj_dir $(RTL) tb_tex_cache.sv
# the same with sets by address (TC_PLAIN_SETS, as before core 1.4.1), for the case of four lines of one set
obj_plain/Vtb_tex_cache: $(RTL) tb_tex_cache.sv
	$(VERILATOR) --binary --timing -O3 -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-BLKSEQ -Wno-INITIALDLY -Wno-VARHIDDEN -DTC_PLAIN_SETS --top-module tb_tex_cache -Mdir obj_plain $(RTL) tb_tex_cache.sv
clean:
	rm -rf obj_dir obj_plain obj_dp vectors.txt
# the rare paths: textures competing for 16 sets at long DDR latency, a hit-only stream
# behind a stalled output (queue full), pairs with four lines of one set (sets by address), uneven latency
check: obj_dir/Vtb_tex_cache obj_plain/Vtb_tex_cache
	python3 gen.py $(N) 1 && obj_dir/Vtb_tex_cache | grep -E "pairs,|rare|PASS|FAIL|TEXCACHE"
	python3 gen.py $(N) 2 stress && obj_dir/Vtb_tex_cache +lat=60 | grep -E "pairs,|rare|PASS|FAIL|TEXCACHE"
	python3 gen.py $(N) 3 stress && obj_dir/Vtb_tex_cache +lat=120 +hold | grep -E "pairs,|rare|PASS|FAIL|TEXCACHE"
	python3 gen.py $(N) 4 hits && obj_dir/Vtb_tex_cache +hold | grep -E "pairs,|rare|PASS|FAIL|TEXCACHE"
	python3 gen.py $(N) 5 sets && obj_dir/Vtb_tex_cache +lat=40 +jit=40 | grep -E "pairs,|rare|PASS|FAIL|TEXCACHE"
	python3 gen.py $(N) 6 stress && obj_dir/Vtb_tex_cache +lat=20 +jit=200 +hold | grep -E "pairs,|rare|PASS|FAIL|TEXCACHE"
	python3 gen.py $(N) 7 rows && obj_dir/Vtb_tex_cache +lat=40 +jit=40 | grep -E "pairs,|rare|PASS|FAIL|TEXCACHE"
	python3 gen.py $(N) 8 rows && obj_dir/Vtb_tex_cache +lat=120 +hold | grep -E "pairs,|rare|PASS|FAIL|TEXCACHE"
	python3 gen.py $(N) 9 sets && obj_plain/Vtb_tex_cache +lat=40 +jit=40 | grep -E "pairs,|rare|PASS|FAIL|TEXCACHE"
	python3 gen.py $(N) 10 stress && obj_plain/Vtb_tex_cache +lat=60 | grep -E "pairs,|rare|PASS|FAIL|TEXCACHE"
# the cache read twice a clock (tex_cache_dp), in groups of two pairs: the same paths, and groups
# whose halves read one set (sets: taken as two)
obj_dp/Vtb_tex_cache_dp: $(RTL) tb_tex_cache_dp.sv
	$(VERILATOR) --binary --timing -O3 -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-BLKSEQ -Wno-INITIALDLY -Wno-VARHIDDEN --top-module tb_tex_cache_dp -Mdir obj_dp $(RTL) tb_tex_cache_dp.sv
DPG = grep -E "groups,|rare|PASS|FAIL|TEXCACHE|ERROR"
check_dp: obj_dp/Vtb_tex_cache_dp
	python3 gen_dp.py $(N) 1 && obj_dp/Vtb_tex_cache_dp | $(DPG)
	python3 gen_dp.py $(N) 2 stress && obj_dp/Vtb_tex_cache_dp +lat=60 | $(DPG)
	python3 gen_dp.py $(N) 3 stress && obj_dp/Vtb_tex_cache_dp +lat=120 +hold | $(DPG)
	python3 gen_dp.py $(N) 4 hits && obj_dp/Vtb_tex_cache_dp +hold | $(DPG)
	python3 gen_dp.py $(N) 5 sets && obj_dp/Vtb_tex_cache_dp +lat=40 +jit=40 | $(DPG)
	python3 gen_dp.py $(N) 6 stress && obj_dp/Vtb_tex_cache_dp +lat=20 +jit=200 +hold | $(DPG)
	python3 gen_dp.py $(N) 7 rows && obj_dp/Vtb_tex_cache_dp +lat=40 +jit=40 | $(DPG)
	python3 gen_dp.py $(N) 8 rows && obj_dp/Vtb_tex_cache_dp +lat=120 +hold | $(DPG)
	python3 gen_dp.py $(N) 9 sets && obj_dp/Vtb_tex_cache_dp +lat=120 +jit=80 +hold | $(DPG)
.PHONY: run check check_dp clean

# Pinedra GPU SPEC VR2's layouts (twiddled 16, 8, 4 bpp with mip levels; rows of 16 bpp and of YUV pairs, 8, 16, 64 texels)
obj_vr2/Vtb_tex_cache: $(RTL) tb_tex_cache.sv
	$(VERILATOR) --binary --timing -O3 -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-BLKSEQ -Wno-INITIALDLY -Wno-VARHIDDEN -DVR2 --top-module tb_tex_cache -Mdir obj_vr2 $(RTL) tb_tex_cache.sv
vr2: obj_vr2/Vtb_tex_cache
	python3 gen.py $(N) 11 vr2 && obj_vr2/Vtb_tex_cache | grep -E "pairs,|PASS|FAIL|ERROR|TEXCACHE"
	python3 gen.py $(N) 12 vr2 && obj_vr2/Vtb_tex_cache +lat=60 +jit=60 | grep -E "pairs,|PASS|FAIL|ERROR|TEXCACHE"
	python3 gen.py $(N) 13 vr2 && obj_vr2/Vtb_tex_cache +lat=120 +hold | grep -E "pairs,|PASS|FAIL|ERROR|TEXCACHE"
.PHONY: vr2
