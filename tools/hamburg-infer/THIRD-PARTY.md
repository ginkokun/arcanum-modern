# H4 third-party interfaces

This tool calls installed libraries. This PR redistributes no third-party
source, wheels, model weights, outputs or game assets. The links describe
library licences, not permission to redistribute any model or generated art.

| Library | Use | Licence as published by the library |
|---|---|---|
| [Spandrel 0.4.2](https://github.com/chaiNNer-org/spandrel/releases/tag/v0.4.2) | Existing architecture and tensor loader reused, not reimplemented | [MIT](https://github.com/chaiNNer-org/spandrel/blob/v0.4.2/LICENSE) |
| [PyTorch](https://github.com/pytorch/pytorch) and [TorchVision](https://github.com/pytorch/vision) | Tensor inference / Spandrel dependency | BSD-style ([PyTorch](https://github.com/pytorch/pytorch/blob/v2.8.0/LICENSE), [TorchVision](https://github.com/pytorch/vision/blob/v0.23.0/LICENSE)) |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | Separate temporal execution without Torch | [MIT](https://github.com/microsoft/onnxruntime/blob/main/LICENSE) |
| [NumPy](https://github.com/numpy/numpy), [SciPy](https://github.com/scipy/scipy), [Pillow](https://github.com/python-pillow/Pillow) | Tensor packing, transparent RGB fill, PNG I/O | [BSD-3-Clause](https://github.com/numpy/numpy/blob/main/LICENSE.txt), [BSD-3-Clause](https://github.com/scipy/scipy/blob/main/LICENSE.txt), [HPND](https://github.com/python-pillow/Pillow/blob/main/LICENSE) |
| [ONNX](https://github.com/onnx/onnx) | Generate test-only model graph | [Apache-2.0](https://github.com/onnx/onnx/blob/main/LICENSE) |

The [model author's SCUNet reference](https://github.com/Kim2091/SCUNet/blob/main/test_onnx.py)
is used to inspect the GameUp tensor interface; no reference code is copied.
No model licence is implied by these notices. H5 supplies separate local
licence/provenance checks and expected hashes for owner-approved weights.
Any separately distributed kit needs its own complete dependency notices.
