# H4 · Offline frame comparison (MRV-787)

[Plan](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/implementation-plan.md#hamburg-preparation--due-2026-12-17).
Working files only. This never builds, installs, activates or publishes a pack.
Use separate folders on the owner's drive, not an installation, checkout or cloud folder.
Do not commit inputs, weights, output, receipts or logs.

## Input and commands

Use Python 3.12 with NumPy, Pillow and SciPy. Use H6's locked environment for the
target machine; the CI requirements are a CPU test environment, not the Windows kit.
The spatial path additionally requires **spandrel==0.4.2**, a matched Torch /
torchvision pair with restricted tensor loading (tested dependency target: Torch
2.8.0, torchvision 0.23.0), einops and safetensors. The separate temporal path uses
onnxruntime (CPU) **or** onnxruntime-gpu (CUDA), not both. The CLI installs nothing. H6's CPU-ONNX kit lock
is intentionally narrower; it does not install Spandrel, Torch or CUDA ORT.
Provide the separately verified runtime for any other candidate path.

Give INPUT one direct subfolder per complete [H2 export](https://github.com/ginkokun/arcanum-modern/pull/50)
with a unique portable name. Each contains export.json (arc-hd-export-1),
rgba/pP/rD/NNNN.png, and the original index tree. Only RGBA and geometry are used.
Keep the H2 originals for offsets, timing, indices and verification. Group = one
whole exported ART, including every rotation and palette. Run separate class queues
in the planned order; groups are processed in name order. Use a fresh OUT per
command/recipe, or repeat the **same command** to resume.

```sh
cd tools/hamburg-infer
python fixture.py INPUT
python infer.py nearest INPUT CONTROL
python infer.py spandrel INPUT SPATIAL --weights DRIVE/weights.json --device cpu
python infer.py onnx INPUT TEMPORAL --weights DRIVE/weights.json --device cpu
```

The first command is for synthetic checks only; omit it for existing exports.
Use `--model realesrgan`, `--model lollypop` or `--model aomr` with spandrel
to run one candidate rather than all three. For a CUDA attempt use a fresh OUT
and `--device cuda --cuda-tag TESTHOST_GPU_SETUP`; use a unique non-private tag
for this machine, GPU and driver/runtime setup. A different tag cannot reuse
results in the same OUT. A failed run does not retry on CPU. CPU results are for
quality only. Do not extrapolate speed or change drivers.

GameUp on CUDA uses one fixed-shape ONNX session per canvas size (dims
`batch_size`=1, `height`, `width` overridden; the previous session is released
first). A dynamic-shape session leaves shape nodes (`Gather`, `Unsqueeze`) on CPU,
which the forbidden CPU fallback rejects. A 64×64 probe session is built before the
first group. Tested drivers: 529.04 failed every CUDA allocation with
`cudaErrorDevicesUnavailable`; 621.47 works on an RTX 3050 Laptop (ORT 1.26.0).
The minimum working driver is not established.

Supply a trusted local H5 mapping. Example **shape**, not filenames or trusted
hashes: replace each placeholder with an independently checked lowercase SHA-256.
Only entries for the selected models are required. Paths resolve inside the JSON's
directory. Supply only trusted, self-contained files; a digest alone is not trust.

```json
{
  "realesrgan": {"path": "RealESRGAN_x2plus.pth", "sha256": "<64 hex>"},
  "lollypop": {"path": "4x-Lollypop.pth", "sha256": "<64 hex>"},
  "aomr": {"path": "2x-AoMR-mosr.safetensors", "sha256": "<64 hex>"},
  "gameup": {"path": "2x-GameUpV2-TSCUNet.onnx", "sha256": "<64 hex>"}
}
```

## Interpretation

- Control: plain pixel doubling. Candidates: nearest-visible RGB fill beneath
  transparency, independent palettes, nearest alpha, transparent output cleared.
  No tiling, interpolation of time, reordering or deduplication.
- Spandrel RGB float32 inference at native scale; reduce Lollypop 4× to 2× by
  averaging 2×2 RGB samples before quantization. The AoMR diagnostic here does
  **not** substitute for the required H3 Umbra MOSR path.
- [GameUp](https://github.com/Kim2091/SCUNet/blob/main/test_onnx.py):
  five RGB frames flattened into N×15×H×W; repeat endpoints separately per
  palette and rotation. Align using H2 anchors, extend the union to 64-pixel
  multiples, crop the predicted centre to exactly double its own footprint.
  Accept float32/float16 input as declared by the graph. The recorded precision
  is the input type, not a claim about every internal kernel.
  For CUDA the runner specializes the session per aligned canvas size, drops
  the previous session before building its replacement, and disallows CPU
  graph placement and Python fallback. The prior 611-frame run was on a
  standalone workaround, not this revision. The synthetic lifecycle test
  uses CPU ORT; this integrated CLI still needs a Windows CUDA rerun.
- Consume only completed entries from OUT/inventory.json. Each identifies
  OUT/model/group/result.json by SHA-256. Its frames list preserves per-sequence
  order under rgba/pP/rD/NNNN.png, and records dimensions, input/output SHA-256,
  PNG bytes and seconds. The group records source, H2 receipt, runner and weight
  hashes, settings, runtime and requested device. CUDA adds the supplied host/GPU
  tag; ONNX records the active provider and its reported options. Reused timings
  describe the original run on that setup, never a fresh benchmark. Preserve provenance outside
  the blind page. For H7, stage only fully verified candidate subfolders
  of each OUT beneath one comparison root, matching the same H2 inputs.
- JSON Lines on stdout: completed (including reuse and mean seconds per frame),
  failed, model_failed, summary, interrupted or invalid. Times include processing
  and PNG writes, not model load or group verification; reused timings are the
  originals. Exit 0 all complete, 1 failures (inspect errors), 2 invalid job,
  130 interrupted. Never interpret a CPU test as CUDA or artistic acceptance.
- A single writer locks the job. The result receipt commits last after checking
  count, order, dimensions and hashes. Inventory snapshots at start, every 100
  groups and on normal exit or Ctrl-C. After a hard kill, resume first: snapshots
  can lag, incomplete groups may contain partial files. Revalidation skips intact
  groups and recomputes missing/damaged groups in full, including a missing or
  malformed result receipt. OUT and its existing ancestors cannot be symlinks
  or reparse points (including Windows junctions). The job pins each H2 export
  receipt hash, even if an output receipt is missing. Changed recipe/source
  on a completed group requires fresh OUT. Never consume a failed group.
- Synthetic regression: in a Python 3.12 venv install the CPU-only
  Torch pair and `-r test-requirements.txt` as in the
  [workflow](../../.github/workflows/hamburg-infer.yml), then run
  `python -B test_infer.py -v`. The ONNX CPU
  test builds a weightless centre-frame graph. The spatial
  test creates zero-residual synthetic Compact tensors
  for the three scale slots and runs the actual Spandrel CLI. Model-specific behaviour,
  device memory and sustained throughput require local rehearsal.
