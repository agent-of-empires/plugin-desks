#!/bin/sh
# Validate aoe-plugin.toml with the host's aoe-plugin-api crate.
# Usage: tools/validate_manifest.sh /path/to/agent-of-empires-checkout
# Builds a throwaway cargo project under $TMPDIR (needs cargo and crates.io access).
set -eu
AOE_SRC=${1:?usage: $0 /path/to/agent-of-empires}
HERE=$(cd "$(dirname "$0")/.." && pwd)
WORK=$(mktemp -d "${TMPDIR:-/tmp}/review-desk-validate.XXXXXX")
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/src"
cp "$HERE/tools/validate_manifest/src/main.rs" "$WORK/src/main.rs"
cat > "$WORK/Cargo.toml" <<TOML
[package]
name = "validate_manifest"
version = "0.0.0"
edition = "2021"
publish = false
[dependencies]
aoe-plugin-api = { path = "$AOE_SRC/aoe-plugin-api" }
TOML
CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$WORK/target}" cargo run -q --manifest-path "$WORK/Cargo.toml" -- "$HERE/aoe-plugin.toml"
