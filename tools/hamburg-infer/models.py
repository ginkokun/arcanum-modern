"""Local-only candidate adapters. No model downloads, loader fallback or device retry."""
import hashlib
import io
from importlib.metadata import version
from pathlib import Path

import numpy as np
from scipy.ndimage import distance_transform_edt

CANDIDATES = {"spandrel": ("realesrgan", "lollypop", "aomr"),
              "onnx": ("gameup",), "nearest": ("nearest",)}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def padded_rgb(rgba):
    """Propagate colour only, never alpha. A blank frame has no colour source."""
    missing = rgba[:, :, 3] == 0
    rgb = rgba[:, :, :3]
    if missing.all():
        return np.zeros_like(rgb)
    if not missing.any():
        return rgb
    indices = distance_transform_edt(missing, return_distances=False, return_indices=True)
    return rgb[tuple(indices)]


def nearest(image):
    return image.repeat(2, axis=0).repeat(2, axis=1)


def double_rgb(output, h, w, scale):
    require(output.shape == (1, 3, scale*h, scale*w), "wrong model output dimensions")
    require(np.isfinite(output).all(), "non-finite model output")
    rgb = output[0].transpose(1, 2, 0).astype(np.float32).clip(0, 1)
    if scale == 4:
        rgb = rgb.reshape(h*2, 2, w*2, 2, 3).mean(axis=(1, 3))
    return np.rint(rgb * 255).astype(np.uint8)


def spatial(data, suffix, scale, device, recipe):
    import torch
    import spandrel

    require(version("spandrel") == "0.4.2", "use spandrel==0.4.2")
    if suffix == ".safetensors":
        import safetensors.torch
        params = safetensors.torch.load(data)
        recipe["safetensors"] = version("safetensors")
    else:
        require(suffix in (".pt", ".pth"), "expected trusted .pt, .pth or .safetensors")
        params = torch.load(io.BytesIO(data), map_location="cpu", weights_only=True)
    model = spandrel.ModelLoader().load_from_state_dict(params)
    require(isinstance(model, spandrel.ImageModelDescriptor) and model.scale == scale
            and model.input_channels == model.output_channels == 3, "expected RGB image model at native scale")
    model.eval().to(device=device, dtype=torch.float32)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    recipe.update(precision="float32", torch=str(torch.__version__), spandrel=version("spandrel"),
                  architecture=str(model.architecture.id))
    if device == "cuda":
        recipe["gpu"] = torch.cuda.get_device_name()

    def predict(images):
        tensor = torch.from_numpy(images).to(device)
        with torch.inference_mode():
            return model(tensor).cpu().numpy()

    return predict


FIXED_DIMS = ("batch_size", "height", "width")  # GameUp's symbolic input dimensions


def fixed_session(ort, data, provider, provider_options, h, w):
    """One session per H×W. With dynamic H/W, ORT keeps shape nodes (Gather,
    Unsqueeze) on CPU, which the forbidden CPU fallback turns into a failure."""
    options = ort.SessionOptions()
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    options.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
    for name, size in zip(FIXED_DIMS, (1, h, w)):
        options.add_free_dimension_override_by_name(name, size)
    # Disable the Python wrapper's fallback at entry, before an EP error can
    # trigger a CPU retry or print non-JSON output. The session option above
    # separately disables CPU graph placement.
    session = ort.InferenceSession(data, sess_options=options, providers=[(provider, provider_options)],
                                   enable_fallback=False)
    require(session.get_providers()[0] == provider, f"failed to activate {provider}")
    item, = session.get_inputs()
    require(item.shape == [1, 15, h, w], f"fixed {h}x{w} shape not applied; input dims must be named "
            + "/".join(FIXED_DIMS))
    return session


def temporal(data, device, recipe):
    import onnxruntime as ort

    provider = "CUDAExecutionProvider" if device == "cuda" else "CPUExecutionProvider"
    require(provider in ort.get_available_providers(), f"{provider} missing: check installed runtime")
    if device == "cuda":
        # Probe one 64×64 session before any group: activation, I/O contract, recipe.
        provider_options = {"device_id": "0", "use_tf32": "0"}
        session = fixed_session(ort, data, provider, provider_options, 64, 64)
    else:
        options = ort.SessionOptions()
        session = ort.InferenceSession(data, sess_options=options, providers=[(provider, {})])
        session.disable_fallback()
        require(session.get_providers()[0] == provider, f"failed to activate {provider}")
    item, = session.get_inputs()
    result, = session.get_outputs()
    require(len(item.shape) == 4 and item.shape[1] == 15, "expected five stacked RGB frames (N,15,H,W)")
    require(len(result.shape) == 4, "expected a single RGB centre frame")
    dtype = {"tensor(float)": np.float32, "tensor(float16)": np.float16}.get(item.type)
    require(dtype is not None, "expected float or half input")
    recipe.update(onnxruntime=ort.__version__, provider=provider, precision=dtype.__name__,
                  output_type=result.type, provider_options=session.get_provider_options().get(provider, {}))
    if device != "cuda":
        return lambda batch: session.run([result.name], {item.name: batch.astype(dtype, copy=False)})[0]
    # ORT NodeArgs may keep their native session alive. Retain names, not
    # the probe metadata, so a canvas change drops the probe before allocation.
    input_name, output_name = item.name, result.name
    recipe["onnx_session"] = "fixed-shape per HxW"
    active = {"shape": (64, 64), "session": session}
    del session, item, result

    def predict(batch):
        shape = tuple(batch.shape[2:])
        if active["shape"] != shape:
            active.update(shape=None, session=None)  # free GPU memory before the next session
            active.update(shape=shape, session=fixed_session(ort, data, provider, provider_options, *shape))
        return active["session"].run([output_name], {input_name: batch.astype(dtype, copy=False)})[0]

    return predict


def adapter(model, device, config, root):
    scale = 4 if model == "lollypop" else 2
    params = dict(scale=2, native_scale=scale, reduction="box2" if scale == 4 else None,
                  alpha="nearest", palette="per-palette", tiling=False, batch=1)
    recipe = dict(model=model, parameters=params, device=device, weight_sha256=None,
                  numpy=np.__version__, pillow=version("pillow"), scipy=version("scipy"),
                  code={p.name: sha(p.read_bytes()) for p in (Path(__file__), Path(__file__).with_name("infer.py"))})
    if model == "nearest":
        require(device == "cpu", "nearest is CPU only")
        recipe["precision"] = "uint8"
        return recipe, None
    item = config[model]
    path = (root / item["path"]).resolve(strict=True)
    require(path.is_relative_to(root) and path.is_file(), "weight must be inside local weights folder")
    data = path.read_bytes()
    require(sha(data) == item["sha256"], f"{model} weight SHA-256 mismatch; verify H5 receipt")
    recipe["weight_sha256"] = item["sha256"]
    params["transparent_rgb"] = "nearest-visible"
    if model == "gameup":
        params.update(window=5, boundary="clamp", alignment="anchor", pad_multiple=64)
        return recipe, temporal(data, device, recipe)
    return recipe, spatial(data, path.suffix.lower(), scale, device, recipe)


def render(recipe, predict, cells, load, i):
    src = load(i)
    rgba = nearest(src)
    if predict is None:
        return rgba
    h, w = src.shape[:2]
    params = recipe["parameters"]
    if "window" in params:
        # Keep each palette/rotation isolated. Place the same ART anchor on
        # the same pixel of a common canvas, crop only the predicted centre.
        ax = max(c["anchor"][0] for c in cells)
        ay = max(c["anchor"][1] for c in cells)

        def start(j):
            x, y = cells[j]["anchor"]
            return ax-x, ay-y

        def extent(k):
            length = max(start(j)[k] + cell["logical_size"][k] for j, cell in enumerate(cells))
            return ((length + 63) // 64) * 64

        cw, ch = extent(0), extent(1)
        require(cw * ch <= 4096**2, "aligned sequence canvas too large")
        clip = []
        for offset in range(-2, 3):
            j = min(max(i + offset, 0), len(cells)-1)
            x, y = start(j)
            image = load(j)
            canvas = np.zeros((ch, cw, 4), dtype=np.uint8)
            canvas[y:y+len(image), x:x+image.shape[1]] = image
            clip.append(padded_rgb(canvas))
        x, y = start(i)
    else:
        clip, cw, ch, x, y = [padded_rgb(src)], w, h, 0, 0
    batch = np.ascontiguousarray(np.concatenate(clip, axis=2).transpose(2, 0, 1)[None],
                                 dtype=np.float32) / 255
    rgb = double_rgb(predict(batch), ch, cw, params["native_scale"])
    rgba[:, :, :3] = rgb[2*y:2*(y+h), 2*x:2*(x+w)]
    rgba[rgba[:, :, 3] == 0] = 0
    return rgba
