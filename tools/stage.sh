#!/bin/sh
# For a local install from this checkout: copy only the files the installed plugin needs into
# dist/ and install from there (aoe plugin install ./dist). The checkout itself is not
# installable while page-src/node_modules exists, since npm puts symlinks there and aoe refuses
# them. A release installs from the git tree, which has no node_modules.
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
rm -rf "$HERE/dist"
mkdir -p "$HERE/dist/page" "$HERE/dist/scripts"
cp "$HERE/aoe-plugin.toml" "$HERE/README.md" "$HERE/LICENSE" "$HERE/dist/"
cp "$HERE/page/desk.html" "$HERE/dist/page/"
cp "$HERE/scripts/write_worker_launcher.py" "$HERE/dist/scripts/"
# the desk and the core it is declared on: each desk's dist/ carries its own copy of desk_core
cp -R "$HERE/build_desk" "$HERE/desk_core" "$HERE/dist/"
find "$HERE/dist" -name __pycache__ -type d -prune -exec rm -rf {} +
