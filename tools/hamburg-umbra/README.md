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
python tools/hamburg-umbra/test_run.py -v  # Linux synthetic subprocess fixtures
```

The pinned project restores CPU LibTorch. Use CPU for image quality only;
these timings are not GPU throughput. CUDA requires a separate compatible,
verified TorchSharp/LibTorch runtime with torch_cuda.dll (Linux: libtorch_cuda.so)
beside the executable and a working driver. Missing CUDA fails; there is no
automatic retry, download, CPU substitution or driver change. The C# self-test
checks duplicate expansion and geometry without inference. Python tests use
a synthetic stand-in executable on Linux, not a model.

## Pin the verified runtime

The runtime must be in a dedicated directory, containing only the selected build's
apphost, assemblies, settings and native dependencies. On a trusted machine and
only after reviewing/validating the pinned build and its dependencies, make a
manifest outside the bundle. Keep its SHA-256 separately in the trusted local
setup receipt; do not make a new manifest from an unverified kit or accept a
checksum supplied alongside suspect files.

```bash
python tools/hamburg-umbra/runtime.py --runner "$RUNNER" --device cpu > "$WORK/umbra-runtime.json"
sha256sum "$WORK/umbra-runtime.json"
```

Record that value as RUNTIME_SHA and verify it independently on the execution host.
The manifest is exact: extra, missing, redirected and mismatched files are errors.
The runner hashes the entire bundle before inference and checks for changes
before each sequence and before publishing. The completion marker is only a
protocol signal, not provenance. Use a private, unchanged bundle on a trusted
host; this does not authenticate system libraries, an externally installed
.NET runtime, OS or GPU drivers. CUDA needs its own pinned CUDA build/manifest
in a separate runtime directory. A CPU manifest is not permission to load CUDA.

## Run locally

Supply H2 export folders at INPUT/group/export.json with their original RGBA
trees. The root must contain only group directories. Set MODELS to the local
folder containing uncompressed `basicvsrpp-reds4.safetensors` (vsr) and/or
`mosr-aomr-2x.safetensors` (mosr). Pin the **uncompressed** file SHA-256 from
the independently checked local inventory, not the gzip hash. Use a fresh
output per invocation. Models, frames, scratch and results stay local, out of Git.

```bash
python tools/hamburg-umbra/run.py --mode vsr --device cpu --models "$MODELS" --weight-sha256 "$VSR_SHA" --runner "$RUNNER" --runtime-manifest "$WORK/umbra-runtime.json" --runtime-sha256 "$RUNTIME_SHA" --input "$INPUT" --output "$WORK/vsr-run"
python tools/hamburg-umbra/run.py --mode mosr --device cpu --models "$MODELS" --weight-sha256 "$MOSR_SHA" --runner "$RUNNER" --runtime-manifest "$WORK/umbra-runtime.json" --runtime-sha256 "$RUNTIME_SHA" --input "$INPUT" --output "$WORK/mosr-run"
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
mode directories (not links) under the common comparison root for H7. H3 is a
fresh-run comparison adapter: it does not resume a group or a catalogue; the
receipts are compatible for inspection, not proof of P1 production resume.
A failure returns nonzero; do not score partial output. If VSR cannot run,
record that result for the planned fallback; absent MOSR blocks H11. Verify
both model runs on the target machine before counting H3 as demonstrated.


## P1 · resumable working files (MRV-737)

Use `resume.py` instead of `run.py` **from the first run**, with a dedicated
empty OUT for each recipe on one trusted host. For example:

```bash
python tools/hamburg-umbra/resume.py --mode mosr --device cpu --models "$MODELS" --weight-sha256 "$MOSR_SHA" --runner "$RUNNER" --runtime-manifest "$WORK/umbra-runtime.json" --runtime-sha256 "$RUNTIME_SHA" --input "$INPUT" --output "$WORK/mosr-job"
```

Repeat the same command after interruption. Keep INPUT, the independently
pinned runtime and weights unchanged. A different export or recipe needs a
fresh OUT. Never point it at a fresh-run H3 comparison result. `job.json`
binds the exports and recipe and is published atomically under a persistent
`job.lock` file. Do not move or delete the lock file. Each complete
group commits through an atomic `inventory.json` update. Restart rechecks
source hashes, the result hash, geometry, order and all 2× RGBA PNGs. Only
uncommitted or damaged groups run again. Inspect `completed[].reused`,
`pending` and `failed`; require exit 0, a JSON `completed` event and no pending
or failed groups. On error inspect the JSON failure before retrying.

Before each native worker starts, the job records `OUT/in-flight.json`. It only
clears that record after the worker finishes and the launcher has confirmed its
exit. If the launcher dies during native inference, the next run fails closed
on all platforms: the old worker might still be using the GPU or scratch. Do
not start another OUT to work around it. Leave scratch untouched and confirm the
old worker and its children are no longer running on the execution host. If
that cannot be proved, restart that host (not just the launcher or shell).
With no job running and shutdown verified, rename only `in-flight.json` out of
that name to preserve it for diagnosis. Run the same command. A missing PID by
itself is not proof; a launcher can die before recording a native PID.

Normal cleanup removes only scratch created by this invocation. Interrupted
scratch and quarantined groups (`.job-*`, `.inventory-*`, `.in-flight-*`,
`.stage-*`, `.rejected-*`) are outside the model folder; inspect before
removing them once the job and native worker have stopped. Keep job and inventory
together. This does not install a runtime, build a pack, or demonstrate
Windows/CUDA rehearsal.
