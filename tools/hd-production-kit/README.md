# HD offline kit: 2× control

One private operator, one fresh directory per job. This is the deterministic CPU
**nearest** pilot, not neural processing, an installer, or the Unix ART Editor.
It calls [arc-hd](../arc-hd/README.md) to plan, build and re-render for verification.
No weights or CUDA runtime are shipped. CPU commands and the staged smoke do not
query or load the NVIDIA driver. Preflight reports `cuda.status=skipped` with
`reason=cpu-only`, not a device result. No network access is required at runtime.

## Assemble once (trusted Windows build host only)

Use VS 2022 x64 C++ tools, CMake 3.21+, Python 3.10+ and PowerShell 7.
Stage [CPython 3.12.10 embedded x64](https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip)
and [zlib 1.3.1](https://zlib.net/fossils/zlib-1.3.1.tar.gz) locally; the script
checks both SHA-256 pins before extraction, builds with static zlib and MSVC runtime,
copies the embedded interpreter and license notices and runs a synthetic smoke.

```powershell
./tools/hd-production-kit/build-windows.ps1 -PythonZip C:\hd\python.zip -ZlibSource C:\hd\zlib.tar.gz -Scratch C:\hd\stage
```

Record the source commit and `lock_sha256` separately. Transfer only the private
`stage\kit` folder, unchanged. No player data or source paths belong in the bundle.
Integrity checks catch drift, not untrusted code: authenticate the transfer and verify
the lock and every listed file **before** running anything. Keep the bundle read-only.

## Laptop smoke (Windows 11 x64, RTX 3050 4 GiB profile)

No admin rights, global Python, SDK, driver update, game or network needed.
Use a short local ASCII path, writeable private temp directory and AC power.
From the kit directory with the trusted pin in `$env:HD_LOCK`:

```powershell
if ((Get-FileHash kit.lock).Hash -ne $env:HD_LOCK) { throw 'Wrong lock' }
(Get-Content kit.lock -Raw | ConvertFrom-Json).files.psobject.Properties | ForEach-Object {
    if ((Get-FileHash -LiteralPath $_.Name).Hash -ne $_.Value) { throw 'Damaged kit' }
}
./runtime/python.exe -I -B smoke.py --lock-sha256 $env:HD_LOCK
if ($LASTEXITCODE) { throw 'Stop: kit smoke failed' }
```

Require exit 0 and `smoke_pass` (34 images). This invokes the packaged launcher:
two static neighbours, one action (8 rotations × 2 frames × 2 palettes), simulated
first-group checkpoint interruption, damaged cache recovery, verified export,
refusal of a redirected or foreign job, dry run and cleanup. Capture the pin,
OS build, free bytes and redacted result. Windows Server
2022 CI tests the launcher only. Neither CI nor CPU smoke accepts CUDA or Deck.

## Optional CUDA execution check (not inference)

Use the authenticated kit above on Windows x64, with a pre-existing, trusted
NVIDIA driver (CUDA Driver API ≥11.8; first visible device compute capability ≥8.0).
This command needs **no source tree, game, model, toolkit or separate runtime**.
The kit lock covers the original PTX and its runner. Separately approve the
installed System32 `nvcuda.dll` SHA-256 using trusted host inventory and supply it
as `HD_DRIVER`. Check with `Get-FileHash "$([Environment]::SystemDirectory)\nvcuda.dll"`
from 64-bit PowerShell; a measured hash alone does not establish trust. The pin
guards that entry DLL, not the entire OS driver or JIT chain. Stop on mismatch;
do not change the driver. Without independent trust, skip this command; the CPU
path remains available.

```powershell
./hd-kit.cmd cuda-smoke --lock-sha256 $env:HD_LOCK --driver-sha256 $env:HD_DRIVER
if ($LASTEXITCODE) { throw 'No CUDA acceptance; inspect the error event' }
```

[Driver API](https://docs.nvidia.com/cuda/archive/11.8.0/cuda-driver-api/group__CUDA__EXEC.html)
launches one 256-thread block. Lane i replaces 13i+1 with 3x+7 in a 1 KiB buffer.
The runner synchronizes and compares every word before accepting. Require exit 0,
`event=ok`, `stage=verified`, `synchronized=true` and `verified_words=256`.
Record the device, driver API, total and free bytes, kernel and result hashes.
The 128 MiB post-context free-space floor is a guard, not a peak estimate: driver
context and JIT allocations are extra. JIT caching is disabled in this process.
Allow one minute at the agent boundary, then stop on timeout. A missing result,
`error` or nonzero exit is **not** a GPU pass. Never mix this test with CPU output,
a model-quality decision, throughput or physical Deck acceptance.

`python3 -I -B tools/hd-production-kit/test_cuda.py` checks CPU isolation, rejected
pins and the GPU protocol with doubles only. The staged smoke never invokes
`cuda-smoke`, even with a deliberately invalid pin.
The separate command above is required on each target GPU.

## Private local run

Use an isolated, legally owned, read-only source tree, never the main installation
or saves. Use short disjoint local paths with existing parents, no links, junctions,
network volumes or concurrent writers. Keep SPEC outside the source. It is the
builder's JSON array of 1–8 ordered families, for example
`[["strip",[["art/a.art","<sha256>@data/art/a.art"]]]]`. Use independent target
witnesses, not scanner guesses. Include complete actions and left-to-right strips,
module Arcanum. Limits: 64 members per family, 4096 images and 64 MiB total.
Use the same files and lock for all commands. Stop on nonzero.

```powershell
$job = @('--input','C:\hd\source','--spec','C:\hd\groups.json','--work','C:\hd\job','--lock-sha256',$env:HD_LOCK,'--owned-local')
function Run-Kit { & ./hd-kit.cmd @args; if ($LASTEXITCODE) { throw 'See error event' } }
Run-Kit preflight @job
Run-Kit build @job
# After interruption, instead of build: Run-Kit resume @job
Run-Kit verify @job
Run-Kit export @job --out C:\hd\verified
Run-Kit verify @job --out C:\hd\verified
Run-Kit cleanup @job --out C:\hd\verified
# Only after checking the dry run and backup:
Run-Kit cleanup @job --out C:\hd\verified --apply
```

Stdout JSON Lines: `planned` includes group IDs/counts, recipe and dependency
identities, disk budget and (preflight only) the explicit CUDA skip. `building` lists
all pending groups. `built` counts reused groups, `verified` is the builder check,
`export_verified` includes inventory SHA. Require final `ok`; `error` exits 2.
On interruption keep the whole batch pending. Resume rechecks witnesses and
reuses only hash-matching complete groups, then verifies all pixels. For changed
inputs or missing job identity start fresh. Never activate a partial result.

Export is all-or-nothing per batch: use a fresh destination; an interrupted copy
without a verified `inventory.json` is not accepted. The inventory includes completed
group IDs and file hashes. The transferable private cache contains the stock
receipt, manifest and straight RGBA8 PNGs with explicit sRGB. Recheck with
`verify --out` and the same kit, SPEC and witnesses; an absent work directory is
allowed. This check pins the exact kit; a different platform cannot reuse its lock.
For stock Linux target verification, use the matching Git revision and run
`python3 build/source-plan/arc-hd.py verify EXPORT/cache ROOT Arcanum nearest SPEC --owned-local`
against independent target witnesses. Require the exported version on stdout.
Windows native source identity uses LF regardless of CRLF checkout. Use the original
builder for pre-change versions (its script hash is part of the identity). No `active` pointer is created. Cleanup requires the exact job,
verified independent export and no extra entries. It never removes the export.

## Developer check (Linux)

```sh
cmake -S tools/worlded -B build/source-plan
cmake --build build/source-plan --target arc-hd
python3 tools/hd-production-kit/assemble.py build/source-plan /tmp/hd-test-kit
# Use the assembly lock_sha256 as HD_LOCK. Add --probe /absolute/path/to/check-hd-group for TIG.
python3 -I -B /tmp/hd-test-kit/smoke.py --lock-sha256 "$HD_LOCK" --stock-builder build/source-plan/arc-hd.py
```

PR CI compares the Windows version and SHA-256 of the entire cache file map
with stock-verified Linux output without publishing any files.
The optional Linux probe checks real TIG static rendering and action group
decode/fallback, not just manifest indexing. Only 2× sRGB is targeted.
No claims about gameplay, animation quality, physical display or throughput.
Before a larger GPU pilot, separately qualify a permitted pinned recipe, interrupt
a real run and resume it, check power/temperatures and storage, time representative
sequences by actual frame and palette counts, and record failed/pending batches.
An ART path count is not a timing estimate. Keep all packs and caches private.
