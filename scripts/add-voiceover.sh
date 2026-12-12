#!/usr/bin/env bash
# Adds a recorded voice-over to the demo video. Usage: scripts/add-voiceover.sh voice.(m4a|mp3|wav) [in.mp4] [out.mp4]
# Record while reading docs/narration.md, one paragraph per slide, matching the (m:ss) start times.
# The video is 372 s; a longer recording is trimmed, a shorter one leaves the end silent.
set -euo pipefail
voice="${1:?usage: add-voiceover.sh voice-file [in.mp4] [out.mp4]}"
in="${2:-docs/demo.mp4}"; out="${3:-docs/demo-voiceover.mp4}"
tmp="$(mktemp --suffix=.mp4)"
ffmpeg -y -loglevel error -i "$in" -i "$voice" -map 0:v -map 1:a -c:v copy -c:a aac -b:a 128k -af apad -shortest -movflags +faststart "$tmp"
mv "$tmp" "$out"
echo "wrote $out"
