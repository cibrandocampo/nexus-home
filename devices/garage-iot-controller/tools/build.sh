#!/bin/sh
# Runs the host tests, builds the firmware and leaves dist/garage-<version>.bin,
# the file to upload from the web page (Settings > Firmware update).
# Usage: tools/build.sh [version]   (default: FW_VERSION from firmware/config.h)
set -e
cd "$(dirname "$0")/.."
version=${1:-$(sed -n 's/^#define FW_VERSION "\(.*\)"/\1/p' firmware/config.h)}
[ -n "$version" ] || { echo "cannot read FW_VERSION from firmware/config.h" >&2; exit 1; }

test/run.sh
out=build/release  # inside the project (bind-mounted in the toolchain container)
rm -rf "$out"
flags=""
[ -n "$1" ] && flags="compiler.cpp.extra_flags=-DFW_VERSION=\"$version\""
arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi ${flags:+--build-property "$flags"} \
  --output-dir "$out" firmware >/dev/null

# RAM left between the core's fixed heap and the main stack. The stack grows into it (about 1.2 KB past its own 1 KB,
# measured: NOTES.md, "RAM"), and the next feature takes from it: fail while there is still room to react.
min_free=2048
bin=$(dirname "$(find /opt/arduino/data/packages/arduino/tools/arm-none-eabi-gcc -name arm-none-eabi-nm | head -n 1)")
heap_end=$("$bin/arm-none-eabi-size" -A -d "$out/firmware.ino.elf" | awk '$1 == ".heap" { print $2 + $3 }')
limit=$("$bin/arm-none-eabi-nm" "$out/firmware.ino.elf" | awk '$3 == "__StackLimit" { print $1 }')
[ -n "$heap_end" ] && [ -n "$limit" ] || { echo "cannot read the RAM layout of the build" >&2; exit 1; }
free=$((0x$limit - heap_end))
echo "free RAM: $free bytes (at least $min_free)"
[ "$free" -ge "$min_free" ] || { echo "too little free RAM: see NOTES.md, \"RAM\"" >&2; exit 1; }

mkdir -p dist
cp "$out/firmware.ino.bin" "dist/garage-$version.bin"
rm -rf "$out"
echo "dist/garage-$version.bin ($(wc -c < "dist/garage-$version.bin") bytes)"
