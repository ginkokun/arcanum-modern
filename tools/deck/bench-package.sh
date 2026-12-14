#!/usr/bin/env bash
# Test only. Run at the checkout root in the Deck SDK or Deck CI.
set -euo pipefail

profile=bench
route=OFF
case "${1:-bench}" in
    route) profile=route; route=ON ;;
    bench) ;;
    *) echo "Expected bench or route profile" >&2; exit 1 ;;
esac
build=build/linux-x64-$profile
out=dist/$profile/$(git rev-parse HEAD)
args=(-DCMAKE_BUILD_TYPE=RelWithDebInfo -DSDL_WAYLAND=OFF -DSDL_OPENGL=OFF
      -DARC_HD_AMBIENT_POC:BOOL=OFF -DARC_HD_ROUTE:BOOL="$route" -DARC_BENCH:BOOL=ON -DARC_HD_SLICE:BOOL=ON -DCMAKE_C_FLAGS=-ftls-model=initial-exec)
# Keep the portable package import allowlist, including no direct loader import.
png=$(cc -print-file-name=libpng.a)
zlib=$(cc -print-file-name=libz.a)
if [[ ! -f "$png" || ! -f "$zlib" ]]; then
    echo "Missing libpng.a or libz.a; rebuild the Deck SDK" >&2
    exit 1
fi
args+=("-DPNG_LIBRARY_RELEASE:FILEPATH=$png" "-DZLIB_LIBRARY_RELEASE:FILEPATH=$zlib")
cache=${ARCANUM_DEPENDENCY_CACHE:-/tmp/arcanum-ce-build/_deps}
for dep in fpattern sdl3 sdl3_mixer zlib; do
    if [[ -d "$cache/$dep-src" ]]; then
        args+=("-DFETCHCONTENT_SOURCE_DIR_${dep^^}=$cache/$dep-src")
    fi
done
cmake -S source -B "$build" "${args[@]}"
grep -Fx 'ARC_HD_AMBIENT_POC:BOOL=OFF' "$build/CMakeCache.txt"
grep -Fx "ARC_HD_ROUTE:BOOL=$route" "$build/CMakeCache.txt"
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
