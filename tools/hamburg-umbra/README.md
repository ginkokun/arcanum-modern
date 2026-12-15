# H3 · Umbra sequence adapter (MRV-786)

Offline model stage, not a game component, pack or quality verdict. Stock Gallean
Packer operates on Disciples packs. This runner calls the public Umbra models
directly instead; [dependencies and notices](THIRD-PARTY.md).

## Build

In a fresh private workspace outside any game install, use .NET SDK 11.0.100,
Python 3.12 and Pillow 13.0.0. From the engine checkout in Bash (including Git
Bash on Windows x64), with WORK set to a fresh absolute directory:

```bash
set -eu
SRC="$WORK/Gallean"
git clone --no-checkout --depth 1 --filter=blob:none --branch v0.20.4 https://github.com/GalleanDev/Gallean.git "$SRC"
test "$(git -C "$SRC" rev-parse HEAD)" = 230e97970caef0ae50ee9d366e1fc4aba1b3ce1e
git -C "$SRC" sparse-checkout set --no-cone '/tools/Umbra/' '/src/Gallean.Common/' '/Directory.*' '/Version.props' '/global.json' '/LICENSE'
git -C "$SRC" checkout
dotnet build tools/hamburg-umbra/UmbraFrames.csproj -c Release -p:GalleanRoot="$SRC" --artifacts-path "$WORK/build"
RUNNER="$WORK/build/bin/UmbraFrames/release/UmbraFrames"
# On Windows use the .exe path, including the suffix for Python.
if test -f "$RUNNER.exe"; then RUNNER="$RUNNER.exe"; fi
"$RUNNER" self-test
python tools/hamburg-umbra/test_run.py -v
```

The pinned project restores CPU LibTorch. Use CPU for image quality only;
these timings are not GPU throughput. CUDA requires a separate compatible,
verified TorchSharp/LibTorch runtime with torch_cuda.dll (Linux: libtorch_cuda.so)
beside the executable and a working driver. Missing CUDA fails; there is no
automatic retry, download, CPU substitution or driver change. The C# self-test
checks duplicate expansion and geometry without inference. Python tests use
a synthetic stand-in executable on Linux, not a model.

## Run locally

Supply H2 export folders at INPUT/group/export.json with their original RGBA
trees. The root must contain only group directories. Set MODELS to the local
folder containing uncompressed `basicvsrpp-reds4.safetensors` (vsr) and/or
`mosr-aomr-2x.safetensors` (mosr). Pin the **uncompressed** file SHA-256 from
the independently checked local inventory, not the gzip hash. Use a fresh
output per invocation. Models, frames, scratch and results stay local, out of Git.

```bash
python tools/hamburg-umbra/run.py --mode vsr --device cpu --models "$MODELS" --weight-sha256 "$VSR_SHA" --runner "$RUNNER" --input "$INPUT" --output "$WORK/vsr-run"
python tools/hamburg-umbra/run.py --mode mosr --device cpu --models "$MODELS" --weight-sha256 "$MOSR_SHA" --runner "$RUNNER" --input "$INPUT" --output "$WORK/mosr-run"
```

Each palette/rotation is one sequence, in stored frame order. Sprite top-left
is the negative logical anchor on the shared VSR canvas. Logical anchors and
movement offsets remain unchanged; timing and action metadata remain in the
hash-bound H2 receipt. Umbra deduplicates identical input keys; keys include
placement, and returned sprites are looked up for every original ordinal.
VSR uses Umbra's own three-frame windows over unique frames, spread RGB and
antialiased alpha, then a 2×2 average of all four planes from native 4× to
2× ([CutFrame](https://github.com/GalleanDev/Gallean/blob/230e97970caef0ae50ee9d366e1fc4aba1b3ce1e/tools/Umbra/Upscale/VsrUpscaler.cs#L86-L110)).
MOSR uses [native 2× with restored alpha](https://github.com/GalleanDev/Gallean/blob/230e97970caef0ae50ee9d366e1fc4aba1b3ce1e/tools/Umbra/Upscale/MosrUpscaler.cs#L100-L123).
No second resize, tiling, recolouring or generative refinement.

Success requires exit 0 and inventory.json. JSON lines report seconds per
sequence including model startup and I/O; frame times are amortized. Check
OUT/mode/group/result.json against H2 and retain the receipts. Copy verified
mode directories (not links) under the common comparison root for H7.
A failure returns nonzero; do not score partial output. If VSR cannot run,
record that result for the planned fallback; absent MOSR blocks H11. Verify
both model runs on the target machine before counting H3 as demonstrated.
