#!/bin/sh
# Fetch upstream RTKLIB at the pinned commit, apply the QNX patches, cross-build
# for QNX 8.0 and stage everything the target needs in stage/rtklib/.
#   . ~/qnx800/qnxsdp-env.sh && sh scripts/build-qnx.sh [x86_64|aarch64le]
# NATIVE=1 builds for the host instead (used to regenerate expected/ and for CI).
set -e
ARCH=${1:-x86_64}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/UPSTREAM"
url=${UPSTREAM_URL:-$url}
SRC="$ROOT/rtklib-src"
if [ "${NATIVE:-0}" = 1 ]; then TC=""; OUT=native; else
  : "${QNX_TARGET:?source qnxsdp-env.sh first (or NATIVE=1)}"
  TC="-DCMAKE_TOOLCHAIN_FILE=$ROOT/qnx/qnx-$ARCH.cmake"; OUT=$ARCH; fi
GEN=""; command -v ninja >/dev/null 2>&1 && GEN="-G Ninja"

if [ ! -d "$SRC/.git" ]; then
  git clone --quiet "$url" "$SRC"
  git -C "$SRC" checkout --quiet "$commit"
  for p in "$ROOT"/patches/*.patch; do echo "applying $(basename "$p")"; git -C "$SRC" apply "$p"; done
fi

cmake -S "$SRC" -B "$SRC/build-$OUT" $GEN $TC -DCMAKE_BUILD_TYPE=Release
cmake --build "$SRC/build-$OUT" -j 4
cmake -S "$ROOT/bench" -B "$ROOT/build-bench-$OUT" $GEN $TC -DRTKLIB_DIR="$SRC" -DCMAKE_BUILD_TYPE=Release
cmake --build "$ROOT/build-bench-$OUT"

ST="$ROOT/stage/rtklib-$OUT"
rm -rf "$ST"; mkdir -p "$ST/bin" "$ST/lib" "$ST/test/utest"
for b in rnx2rtkp convbin pos2kml rtkrcv str2str; do cp "$SRC/bin/$b" "$ST/bin/"; done
cp "$ROOT/build-bench-$OUT/rtkbench" "$ROOT/build-bench-$OUT/cpu_load" "$ST/bin/"
cp "$SRC/lib/librtklib.so" "$ST/lib/"
cp "$SRC"/test/utest/t_* "$ST/test/utest/" 2>/dev/null || true
rm -f "$ST"/test/utest/t_*.c
cp "$SRC"/test/utest/*.out "$ST/test/utest/" 2>/dev/null || true
cp -r "$SRC/test/data" "$ST/test/"
cp -r "$ROOT/expected" "$ROOT/scripts/run_tests_qnx.sh" "$ROOT/scripts/bench_qnx.sh" "$ST/"
echo "staged: $ST   (copy it to the target, then: cd rtklib-$OUT && sh run_tests_qnx.sh)"
