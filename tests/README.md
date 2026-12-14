# CTest inventory

From the repository root on Linux, use CMake 3.20+, C/C++ compilers, Python 3,
Bash and Node. Listing the inventory does not configure or install the game.

```sh
cmake -S tests -B build/ctest
python3 tests/check_ctest_registry.py build/ctest
ctest --test-dir build/ctest --output-on-failure --no-tests=error -R '^tests/test_ctest_registry[.]py$'
cmake --build build/ctest
ctest --test-dir build/ctest -N
```

Deck CI runs the first three commands. The checker compares top-level
`tests/test_*` files with enabled entries in CTest's JSON listing. Exit 0 means
the inventory matches, 1 means missing/stale entries or an empty source set,
2 means CTest could not be queried. For a new file, register its exact
repository-relative path in [CMakeLists.txt](CMakeLists.txt). The regression
test adds an unregistered file in a temporary project and requires exit 1.

Run `ctest --test-dir build/ctest --output-on-failure` for the whole suite, or
append `-L '^standalone$'` for scripts without prebuilt inputs. Registration is
not a passing result. Missing prerequisites fail the corresponding tests.
Use an ordinary source checkout including repository-owned fixtures, not a
player installation. The existing per-platform CI jobs remain independent.

| Label | Inputs (override paths at configure time with `-DNAME=/absolute/path`) |
| --- | --- |
| engine | `ENGINE_DIR` (build/linux-x64): check-gamepad, check-save-directory, check-name-input, check-classic-ref and renaissance-launcher-ui |
| hd | `HD_DIR` (build/hd, ARC_HD_SLICE=ON): check-classic-ref, check-hd-source, check-hd-manifest, check-hd-provenance, check-hd-group; `PLAN_DIR` (build/source-plan): WorldED arc-hd target including arc-hd.py. The synthetic visual-panel check builds its probes. |
| bench | `BENCH_DIR` (build/bench, ARC_BENCH=ON): check-classic-ref and check-bench-trace |
| worlded | `WORLDED_DIR` (build/worlded): WorldED with GUI and BUILD_TESTING enabled. Use its build directory containing the CLI and Qt test executables and arc-hd.py (HD case on Unix). |
| package | `LINUX_ZIP` (dist/ArcanumModern-linux-x64.zip) with `LAUNCHER_TESTS` (build/launcher/launcher-tests-linux) and matching `LINUX_SOURCES_ZIP` (dist/ArcanumModern-dependency-sources-linux-x64.zip); `WINDOWS_ZIP` (dist/ArcanumModern-windows-x64.zip): portable package without game data, not the installer |
| go | Local Go 1.24+; optional real installation and download inputs unset |

`ctest --test-dir build/ctest -V -R '^linux_launcher_archive$'` runs both Go
archive checks against the existing trusted Linux ZIP, not a local launcher.
Missing inputs, skipped checks and stale runners missing either test fail.
The ordinary `go` label still runs without an archive.

Use the [Deck CI](../.github/workflows/deck-ci.yml) build recipes with separate
output directories for the three engine configurations. The Windows installer
test (`test-windows-setup.ps1`) is intentionally release-runner-only, never an
installation step in this suite.
