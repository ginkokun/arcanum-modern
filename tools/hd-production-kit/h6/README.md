# H6 · private Windows CPU model check

[MRV-789 / plan](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/implementation-plan.md)
uses the existing [kit](../README.md) controller's path, link and file checks, **not**
its nearest-neighbour or CUDA arithmetic result. This is a separate, removable
H4 environment, not part of `kit.lock`. It exercises one model, not the catalogue.

## Inputs

* Windows x64, AC, normal account, trusted full CPython 3.12 x64 with venv and
  ensurepip already available (not the embedded kit Python), network to PyPI.
  Use a short existing private directory on a local NTFS volume, no links,
  other writers or sync. The child `arcanum-h6` must not exist.
* A reviewed H4 folder with `fixture.py`, `infer.py`, `models.py`; a local
  self-contained GameUp ONNX file and independent H5 SHA-256. No download of
  models, protected files or game data. Never copy weights into a checkout.
  On the trusted source, get the runner pin with
  `python -I -B tools/hd-production-kit/h6/h6.py fingerprint --runner tools/hamburg-infer`.
  Convey both lowercase pins separately; match exact file bytes including line
  endings. A local fingerprint alone does not establish trust. The pinned runner
  executes with user rights; this is not a sandbox.
* Use CPU on the RTX 3050 Laptop 4 GiB host: no driver changes, GPU claim or
  inference-speed projection. No system install, activation, administrator,
  network setting change, global pip or host PATH edit. This does **not** install
  H3, Spandrel, .NET or a CUDA toolkit.

## Two commands from a trusted source tree (PowerShell)

Set `H4_PIN` and `H5_PIN` in the operator environment from the trusted handoff.
Use a real H4 directory, even if it is in a separate checkout.

```powershell
python -I -B tools/hd-production-kit/h6/h6.py install --parent C:\Jobs --runner tools/hamburg-infer --runner-sha256 $env:H4_PIN --model E:\models\gameup.onnx --model-sha256 $env:H5_PIN
```

Record the `cleanup_ready.receipt_sha256` emitted on stdout outside the workspace.
Only exit 0 **and** `sequence_verified` count. Expect three ordered synthetic
frames, 2× RGBA PNGs with doubled alpha, the CPU provider, matching weight and
result hashes, no failed or pending groups. The private environment, local
model copy, temp data, inputs, outputs and logs stay under the child directory.
Preserve the redacted report before removal, not the private logs. No artwork
decision, production acceptance or CUDA validation follows.

```powershell
python -I -B tools/hd-production-kit/h6/h6.py uninstall --parent C:\Jobs --receipt-sha256 $env:H6_RECEIPT
```

Use the **recorded** receipt pin as `H6_RECEIPT`, never one recomputed from
disk. Require exit 0 and `uninstalled` with `paths_left: []`. Source tools,
original model and pre-existing Python are untouched. Do not write into the
sealed child, including by reusing its interpreter for unrelated jobs.

On exit 2 read `error` and the named private log. A failed provision or model
run also emits a cleanup pin when possible. Use the same removal command.
After interruption, a missing pin, unexpected files, changed checksums,
links or a locked file, stop and inspect locally: no force cleanup or adoption
of an existing child. The snapshot assumes one trusted operator and no
concurrent changes; it is not protection against a malicious local process.

## Regression tests

`python -I -B tools/hd-production-kit/h6/test_h6.py -v` requires Pillow.
The host-independent tests substitute provisioning and the runner. Windows CI
sets `H6_TEST_WHEELS=1` for one real install and uninstall with pinned wheels
and a synthetic runner double. It does not certify any trained model or laptop.
