#!/bin/sh
# After an e2e run: copy each test's video next to the screenshots, named after the test.
set -eu
ART=$(cd "$(dirname "$0")/../.." && pwd)/e2e-artifacts
mkdir -p "$ART/videos"
for v in "$ART"/results/*/video.webm; do
  [ -f "$v" ] || continue
  cp "$v" "$ART/videos/$(basename "$(dirname "$v")").webm"
done
ls "$ART/videos" 2>/dev/null | sed "s|^|$ART/videos/|"
