# HD offline kit: 2× control

One private operator, one fresh directory per job. This is the deterministic CPU
**nearest** pilot, not neural processing, an installer, or the Unix ART Editor.
It calls [arc-hd](../arc-hd/README.md) to plan, build and re-render for verification.
No weights or CUDA runtime are shipped. Preflight queries the existing NVIDIA driver
API and device 0 memory on Windows; a missing driver is reported, not installed.
Detection is not a GPU execution test. No network access is required at runtime.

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
OS build, free bytes, driver API/device memory and redacted result. Windows Server
2022 CI tests the launcher only. Neither CI nor CPU smoke accepts CUDA or Deck.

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
identities, disk budget and (preflight only) driver status. `building` lists all
pending groups. `built` counts reused groups, `verified` is the builder check,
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
