#!/bin/sh
# The start animation on a desk (view.c): its frames as pictures, a film of them, and chosen frames drawn by the model.
#   view.sh OUT                    OUT/splash.mp4 (60 frames a second; with VOICE=the recording's .wav, its sound)
#   view.sh OUT --model T,T,...    the frames at those times as the model draws their dumps: OUT/model_<ms>.png
# The dumps (OUT/tadump_<ms>.bin) also go through the core's bench: make -C sim/vr2_core run FRAME=<ms> DUMPS=OUT
set -e
here=$(cd "$(dirname "$0")" && pwd)
out=${1:?OUT}
mkdir -p "$out"
cc -O2 -Wall -Wextra -Wno-unused-function -I "$here/../port_kit/port/runtime" -o "$out/view" "$here/view.c" -lm
if [ "$2" = --model ]; then
    "$out/view" "$out" --at "$3" --dump
    for f in "$out"/tadump_*.bin; do
        python3 "$here/model_frame.py" "$f" "${f%.bin}.png"
    done
    exit 0
fi
"$out/view" "$out"
if [ -n "$VOICE" ]; then
    ffmpeg -v error -y -framerate 60 -i "$out/f%04d.ppm" -i "$VOICE" -c:v libx264 -pix_fmt yuv420p -crf 14 -c:a aac -b:a 160k "$out/splash.mp4"
else
    ffmpeg -v error -y -framerate 60 -i "$out/f%04d.ppm" -c:v libx264 -pix_fmt yuv420p -crf 14 "$out/splash.mp4"
fi
rm -f "$out"/f????.ppm
echo "$out/splash.mp4"
