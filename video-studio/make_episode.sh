#!/usr/bin/env bash
# Build an episode end to end: frames -> timeline -> sound mix -> mastered MP4.
# usage: ./make_episode.sh episodes/02-shadow-horde
set -euo pipefail
EP=${1:?episode folder}
HERE=$(cd "$(dirname "$0")" && pwd)
BUILD="$HERE/build/$(basename "$EP")"
export NODE_PATH=${NODE_PATH:-$(npm root -g)}
rm -rf "$BUILD/frames"; mkdir -p "$BUILD"
node "$HERE/engine/render.js" "$EP/scene.html" "$BUILD/frames" 30
node "$HERE/engine/export_events.js" "$EP/scene.html" "$BUILD/events.json"
python3 -I "$EP/mix.py" "$BUILD/events.json" "$BUILD/mix.wav"
ffmpeg -nostdin -v error -y -framerate 30 -i "$BUILD/frames/f_%04d.jpg" -i "$BUILD/mix.wav" \
  -map 0:v -map 1:a -c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p \
  -af "loudnorm=I=-14:TP=-1.0:LRA=11,aresample=44100" -c:a aac -b:a 256k -shortest -movflags +faststart \
  "$BUILD/$(basename "$EP").mp4"
echo "done -> $BUILD/$(basename "$EP").mp4"
