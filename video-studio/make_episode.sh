#!/usr/bin/env bash
# Build an episode end to end: frames -> timeline -> sound mix -> mastered MP4.
# usage: ./make_episode.sh episodes/02-shadow-horde      (HQ=1 for 1440p60 with motion blur)
set -euo pipefail
EP=${1:?episode folder}
HERE=$(cd "$(dirname "$0")" && pwd)
BUILD="$HERE/build/$(basename "$EP")"
export NODE_PATH=${NODE_PATH:-$(npm root -g)}
mkdir -p "$BUILD"
node "$HERE/engine/export_events.js" "$EP/scene.html" "$BUILD/events.json"
python3 -I "$EP/mix.py" "$BUILD/events.json" "$BUILD/mix.wav"
NAME=$(basename "$EP")
if [ "${HQ:-0}" = "1" ]; then
  # 1440x2560, 120fps blended to 60fps (motion blur), hit-stop on heavy hits
  POSTFX=$(cat "$EP/postfx.txt" 2>/dev/null || true) node "$HERE/engine/render_hq.js" "$EP/scene.html" "$BUILD/video_hq.mp4"
  VIDEO="$BUILD/video_hq.mp4"; NAME="$NAME-hq"; VOPTS=(-c:v copy)
else
  rm -rf "$BUILD/frames"
  node "$HERE/engine/render.js" "$EP/scene.html" "$BUILD/frames" 30
  VIDEO="$BUILD/frames/f_%04d.jpg"; VOPTS=(-c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p)
fi
INPUT=(-i "$VIDEO"); [ "${HQ:-0}" = "1" ] || INPUT=(-framerate 30 -i "$VIDEO")
ffmpeg -nostdin -v error -y "${INPUT[@]}" -i "$BUILD/mix.wav" -map 0:v -map 1:a "${VOPTS[@]}" \
  -af "loudnorm=I=-14:TP=-1.0:LRA=11,aresample=48000" -c:a aac -b:a 320k -shortest -movflags +faststart \
  "$BUILD/$NAME.mp4"
echo "done -> $BUILD/$NAME.mp4"
