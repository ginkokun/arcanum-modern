# Build WorldEd and ScrEditor

Run these commands from the repository root with a current stable Rust
toolchain, Cargo and Python 3. On Windows, install the Visual Studio C++
build tools with a Windows SDK and use the MSVC Rust toolchain. On macOS,
install the Xcode command line tools. On Ubuntu, install `build-essential`,
`pkg-config`, `libxkbcommon-dev`, `libxkbcommon-x11-0` and `libwayland-dev`.

```sh
cargo build --locked --release -p worlded-renaissance-v2 -p screditor-renaissance
cargo test --locked --release -p worlded-renaissance-v2 -p screditor-renaissance
```

Keep the two programs together in `target/release/`. Launch
`worlded-renaissance-v2` or `screditor-renaissance` with `--game GAME_DIR`.
Append `.exe` on Windows. The editors read resources from your installation.
See [WorldEd](../tools/worlded-renaissance-v2/README.md) for loading the original
editor resources and [ScrEditor](../tools/screditor-renaissance/README.md)
for compiling scripts and dialogues.

## Package the Windows x64 editors

Use PowerShell on Windows with the x64 MSVC target installed. Build the
executables with a statically linked C runtime. The packaging test starts
both programs from an extracted copy and compiles the examples.

```powershell
$env:CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS = '-C target-feature=+crt-static'
cargo build --locked --release --target x86_64-pc-windows-msvc -p worlded-renaissance-v2 -p screditor-renaissance
python -X utf8 tests/test_worlded_windows_package.py
python -X utf8 tools/package-worlded-windows.py --smoke-test
```

`dist/worlded-renaissance-win.zip` contains the two programs, the HTML guide,
Markdown manuals for users and agents, script examples, the housing catalog,
mod packaging tools and licenses. No Qt SDK or engine build is required.
[ART Editor](art-editor.md) ships in `worlded-renaissance-art-editor-win.zip`.

## Legacy Qt tools

These instructions apply only to `worlded-explorer`, `script-editor` and their
companion utilities for older projects.

Run these commands from the `arcanum-modern-source` repository root. WorldED
has its own CMake project in `tools/worlded`; you do not need to prepare or
compile the Renaissance engine to build the editor.

You need CMake 3.21 or newer, a C++17 compiler, zlib and Python 3 for the tests.
The graphical editor and housing exporter also need Qt 6.4 or newer with
Widgets and Concurrent. GUI tests use Qt Test, supplied with the Qt base package.
Original Arcanum files are needed to use the editor, but not for the synthetic
format and GUI tests below.

### Windows with Visual Studio

Install Git, CMake, Python 3 and Visual Studio Build Tools with **Desktop
development with C++** and a Windows SDK. Install a 64-bit MSVC Qt kit. Keep the
compiler, Qt and zlib on the same architecture; do not mix MinGW Qt with MSVC.

The commands below use Visual Studio 2019, Qt 6.5.3 `msvc2019_64` and zlib 1.3.2.
This combination has been built and tested on Windows. If you use another kit,
change the Qt path and CMake generator to match it. Run the commands in PowerShell.
They assume `cmake`, `ctest`, `git` and `python` are on PATH.

First build a static zlib. Its library will be linked into the editor, so there
is no separate zlib DLL to distribute:

```powershell
$qt = 'C:/Qt/6.5.3/msvc2019_64'
$zlibInstall = Join-Path $PWD 'build/worlded-zlib-install'
git clone --depth 1 --branch v1.3.2 https://github.com/madler/zlib.git build/worlded-zlib-src
cmake -S build/worlded-zlib-src -B build/worlded-zlib `
  -G 'Visual Studio 16 2019' -A x64 `
  -DZLIB_BUILD_SHARED=OFF -DZLIB_BUILD_TESTING=OFF `
  "-DCMAKE_INSTALL_PREFIX=$zlibInstall"
cmake --build build/worlded-zlib --config Release --parallel
cmake --install build/worlded-zlib --config Release
```

Configure and build WorldED:

```powershell
cmake -S tools/worlded -B build/worlded-windows `
  -G 'Visual Studio 16 2019' -A x64 `
  -DWORLDED_BUILD_GUI=ON `
  "-DCMAKE_PREFIX_PATH=$qt" `
  "-DZLIB_INCLUDE_DIR=$zlibInstall/include" `
  "-DZLIB_LIBRARY=$zlibInstall/lib/zs.lib"
cmake --build build/worlded-windows --config Release --parallel
$env:PATH = "$qt/bin;$env:PATH"
$env:PYTHONUTF8 = '1'
ctest --test-dir build/worlded-windows -C Release --output-on-failure
& ./build/worlded-windows/Release/worlded-explorer.exe --game 'D:/Games/Arcanum'
```

zlib 1.3.2 installs the Release static library as `zs.lib` with this configuration.
If you use another zlib package, set `ZLIB_LIBRARY` to its actual library path.
If CMake selects the wrong Python, add `-DPython3_EXECUTABLE=C:/path/to/python.exe`
to the configure command.

Visual Studio places the programs under `build/worlded-windows/Release/`:
`worlded-explorer.exe`, `worlded.exe`, `worlded-house-export.exe` and
`script-editor.exe`, plus `art-editor.exe`. See [Script editing](script-editor.md)
and [ART editing](art-editor.md) for standalone use.
`worlded-gui-check.exe` is the test program. CTest runs the format tests, GUI
tests and housing export tests. Keep the Qt DLL directory on PATH while running
these executables from the build tree.

### Linux

On Ubuntu 24.04, install the distribution's compiler and Qt development packages:

```sh
sudo apt update
sudo apt install build-essential cmake ninja-build qt6-base-dev zlib1g-dev python3
cmake -S tools/worlded -B build/worlded-linux -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DWORLDED_BUILD_GUI=ON
cmake --build build/worlded-linux --parallel
ctest --test-dir build/worlded-linux --output-on-failure
build/worlded-linux/worlded-explorer --game /path/to/Arcanum
```

Check the Qt version on older distributions. Ubuntu 22.04 supplies Qt 6.2, which
is below WorldED's minimum. Install a newer Qt SDK and pass its kit directory
when configuring:

```sh
cmake -S tools/worlded -B build/worlded-linux -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DWORLDED_BUILD_GUI=ON \
  -DCMAKE_PREFIX_PATH="$HOME/Qt/6.8.3/gcc_64"
```

Qt 6.8.3 with GCC on Ubuntu 22.04 is another tested configuration. Install the
SDK's runtime dependencies as well, including the matching ICU libraries when
using a downloaded Qt build. Use a fresh build directory when switching Qt kits
or compilers. An error naming a missing `libicu*.so` is a Qt runtime dependency
problem; it is not fixed by rebuilding WorldED.

Ninja puts the five editor programs directly in `build/worlded-linux/`. To install
them elsewhere:

```sh
cmake --install build/worlded-linux --prefix "$HOME/.local"
```

This installs the executables, not a bundled Qt runtime. The destination machine
must have compatible Qt and zlib libraries. The automated GUI test uses an
offscreen platform; the interactive editor needs a graphical desktop.

### CLI without Qt

If you only need resource inspection, omit the GUI and exporter:

```sh
cmake -S tools/worlded -B build/worlded-cli -DCMAKE_BUILD_TYPE=Release \
  -DWORLDED_BUILD_GUI=OFF
cmake --build build/worlded-cli --config Release
ctest --test-dir build/worlded-cli -C Release --output-on-failure
```

zlib and a C++17 compiler are still required. Set `BUILD_TESTING=OFF` if you
intentionally want a build without Python or tests.

### Native object and inventory helper

The object library on a fresh installation and tests containing NPCs with
generated inventories require `worlded-native-inventory` beside
`worlded-explorer`. The original DAT archives do not contain the built-in
prototype files: the helper generates them from the engine definitions and
installed resource tables in a disposable directory. Existing mod prototypes
take precedence. No game files or saves are written by library generation.
Build the helper against the
Renaissance engine, using the same compiler and architecture as that engine.
The Qt editor build alone does not produce it.

You can also configure the editor with
`-DWORLDED_NATIVE_HELPER=/absolute/path/to/worlded-native-inventory` to copy
the helper beside the editor on build and include it in `cmake --install`.

After configuring the engine as described in the [development guide](development.md):

```sh
cmake --build build/engine --config Release --target worlded-native-inventory
```

Replace `build/engine` with your engine build directory. Visual Studio writes
`Release/worlded-native-inventory.exe`; Ninja writes `worlded-native-inventory`
directly in the build directory. Copy it beside the editor. On Windows, also
copy the FFmpeg DLLs emitted beside the helper (`avformat-*.dll`,
`avcodec-*.dll`, `avutil-*.dll`). Keep them beside the helper when moving a legacy installation.

The native scene regression still uses the Linux Ninja helper script:

```sh
python3 tools/worlded/build_engine_check.py --build-dir build --scene
```

It produces `build/worlded/check-worlded-scene`.

The scene regression accepts a test copy prepared by WorldED:

```sh
build/worlded/check-worlded-scene /path/to/copy/game Slot0001 1200 1150
```

It requires the copy's `.worlded-playtest` marker and writes test save `Slot0098`.
It checks object population and static object order, positions and art across
save/load and sector eviction. Run it only on a disposable copy. Synthetic
CTest results do not replace checking doors, party movement, rendering and
script behavior in the actual game.
