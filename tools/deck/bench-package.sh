#!/usr/bin/env bash
# Test only. Run at the checkout root in the Deck SDK or Deck CI.
set -euo pipefail

build=build/linux-x64-bench
out=dist/bench/$(git rev-parse HEAD)
args=(-DCMAKE_BUILD_TYPE=RelWithDebInfo -DSDL_WAYLAND=OFF -DSDL_OPENGL=OFF
      -DARC_BENCH:BOOL=ON -DARC_HD_SLICE:BOOL=ON -DCMAKE_C_FLAGS=-ftls-model=initial-exec)
cache=${ARCANUM_DEPENDENCY_CACHE:-/tmp/arcanum-ce-build/_deps}
for dep in fpattern sdl3 sdl3_mixer zlib libpng; do
    if [[ -d "$cache/$dep-src" ]]; then
        args+=("-DFETCHCONTENT_SOURCE_DIR_${dep^^}=$cache/$dep-src")
    fi
done
cmake -S source -B "$build" "${args[@]}"
grep -Fx 'ARC_BENCH:BOOL=ON' "$build/CMakeCache.txt"
grep -Fx 'ARC_HD_SLICE:BOOL=ON' "$build/CMakeCache.txt"
python3 tools/check-sdl-runtime.py "$build"
cmake --build "$build" --parallel "${ARCANUM_BUILD_JOBS:-4}"

mkdir -p "$out"
stage=$(mktemp -d "$out/.stage.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
runtime=ArcanumModern-linux-x64.zip
sources=ArcanumModern-dependency-sources-linux-x64.zip
python3 tools/package-linux.py --exe "$build/arcanum-ce" --build-dir "$build" --output "$stage/$runtime"
python3 tests/test_linux_package.py "$stage/$runtime"
python3 tests/test_dependency_source_packages.py "$stage/$runtime" "$stage/$sources"
RENAISSANCE_LAUNCHER_PACKAGE="$PWD/$stage/$runtime" build/launcher/launcher-tests-linux
python3 tests/test_launcher_ui.py "$build/renaissance-launcher-ui"

unzip -q "$stage/$runtime" -d "$stage/payload"
digest=$(sha256sum "$build/arcanum-ce" | cut -d' ' -f1)
echo "$digest  $stage/payload/arcanum-modern" | sha256sum --check
echo "HD + Bench engine SHA-256: $digest"
(
    cd "$stage/payload"
    ldd ./arcanum-modern | tee dependencies.txt
    if grep -q 'not found' dependencies.txt; then exit 1; fi
    ./arcanum-modern --check-movies
)
mv -T "$stage/$sources" "$out/$sources"
mv -T "$stage/$runtime" "$out/$runtime"
sha256sum "$out/$runtime"
