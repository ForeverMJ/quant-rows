#!/bin/sh
# Build a test-only upstream oracle and compare the public CLI on a real tensor.
set -eu
if [ "$#" -ne 2 ]; then echo "usage: $0 PINNED_GGML_CHECKOUT MODEL.gguf" >&2; exit 2; fi
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
ggml=$(CDPATH='' cd -- "$1" && pwd)
model=$(realpath "$2")
pin=4b326040f9303c302abf1ab9703261be2286b167
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
git -C "$ggml" archive --output="$tmp/source.tar" "$pin"
mkdir "$tmp/src"
tar xf "$tmp/source.tar" -C "$tmp/src"
cmake -S "$tmp/src" -B "$tmp/build" -DGGML_BUILD_TESTS=OFF -DGGML_BUILD_EXAMPLES=OFF -DGGML_NATIVE=OFF -DGGML_CCACHE=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build "$tmp/build" --target ggml-base -j 4
cc -std=c11 -I"$tmp/src/include" "$root/scripts/gguf_reference.c" -L"$tmp/build/src" -Wl,-rpath,"$tmp/build/src" -lggml-base -o "$tmp/oracle"
cd "$root"
cargo build --locked --release --target-dir "$tmp/rust"
python3 scripts/test_gguf.py "$tmp/rust/release/quant-rows" "$tmp/oracle" "$model"
