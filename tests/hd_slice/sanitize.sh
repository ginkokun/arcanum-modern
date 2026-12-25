#!/usr/bin/env bash
# Linux/GCC. Isolated from the ordinary build, packaging and any game install.
set -euo pipefail
cd "$(dirname "$0")/../.."
out="$PWD/build/hd-sanitize"
flags="-g1 -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=all"
export CC=gcc CXX=g++
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-2}"
args=(-G Ninja "-DCMAKE_C_FLAGS=$flags" -DCMAKE_EXE_LINKER_FLAGS=-no-pie)
cmake -S source -B "$out/hd" "${args[@]}" -DARC_HD_SLICE=ON \
    -DCMAKE_PROJECT_arcanum_INCLUDE="$PWD/tests/hd_slice/sanitize.cmake"
cmake -S tools/worlded -B "$out/plan" "${args[@]}" "-DCMAKE_CXX_FLAGS=$flags" -DBUILD_TESTING=OFF
# Link ASan and the C++ runtime before ctypes loads the sanitized reader.
mkdir -p "$out/bin"
gcc $flags -no-pie $(python3-config --includes) tests/hd_slice/sanitize_python.c \
    -o "$out/bin/python3" -Wl,--no-as-needed -lstdc++ $(python3-config --embed --ldflags)
"$out/bin/python3" -I -B -c 'import ctypes, sys; assert sys.flags.isolated and not sys.getallocatedblocks()'
cmake -S tests -B "$out/tests" -DHD_DIR="$out/hd" -DPLAN_DIR="$out/plan" \
    -DPython3_EXECUTABLE="$out/bin/python3"
cmake --build "$out/hd" --target check-hd-manifest check-hd-set check-hd-read check-hd-provenance check-hd-group \
    check-hd-source check-classic-ref panel-stock-probe panel-theme-probe check-ui-icon-cache
cmake --build "$out/plan" --target arc-hd

# Fixtures capture child stderr and deliberately exercise failure paths.
# Report sanitizer logs even for an expected nonzero child exit.
reports=$(mktemp -d "$out/reports.XXXXXXXX")
export ASAN_OPTIONS="halt_on_error=1:log_path=$reports/asan"
export UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1:log_path=$reports/ubsan"
status=0
ctest --test-dir "$out/tests" -L '^hd$' \
        --no-tests=error --output-on-failure || status=$?
for log in "$reports"/*; do
    [[ -f "$log" ]] || continue
    cat "$log" >&2
    status=1
done
exit "$status"
