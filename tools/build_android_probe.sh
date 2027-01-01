#!/usr/bin/env bash
# Build an x86_64 Android command-line fixture without connecting to a device.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# != 1 || ! -f "$1/lib/libpython3.15.so" ]]; then
    echo "Pass an absolute path to the unpacked Android CPython 3.15 prefix." >&2
    exit 2
fi
prefix=$(cd "$1" && pwd)
export PYO3_CROSS=1 PYO3_CROSS_PYTHON_VERSION=3.15 PYO3_CROSS_LIB_DIR="$prefix/lib"
export CARGO_TARGET_X86_64_LINUX_ANDROID_LINKER=x86_64-linux-android24-clang
mkdir -p build
out=$(mktemp -d "$PWD/build/android-probe-XXXXXXXX")
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$PWD/target}/android-probe"
cargo build --locked --offline --release --target x86_64-linux-android -p hug-python
mkdir -p "$out/lib"
cp -R "$prefix/lib/python3.15" "$prefix/lib/libpython3.15.so" \
    "$prefix"/lib/lib*_python.so "$out/lib/"
package="$out/lib/python3.15/site-packages/hug"
mkdir -p "$package"
cp -R python/_hug_dev/. "$package/"
cp "$CARGO_TARGET_DIR/x86_64-linux-android/release/lib_native.so" "$package/_native.so"
cp flutter/runtime.py "$out/renderer.py"
cp examples/workshop/journal/file.py "$out/workshop.py"
cp flutter/android_probe.py "$out/exercise.py"
"$CARGO_TARGET_X86_64_LINUX_ANDROID_LINKER" -I"$prefix/include/python3.15" \
    -O2 -L"$prefix/lib" -o "$out/probe" -x c - -lpython3.15 <<'C'
#include <Python.h>
int main(int argc, char **argv) {
    return Py_BytesMain(argc, argv);
}
C
tar --exclude='__pycache__' -czf "$out.tgz" -C "$out" .
echo "$out.tgz"
