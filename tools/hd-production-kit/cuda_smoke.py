"""Fixed, non-production Driver API check. No arbitrary library, kernel or input path."""
from contextlib import ExitStack
import ctypes as c
import hashlib
import os
from pathlib import Path
import stat

# One block, one uint32 per lane. No barriers, loops, external includes or libdevice.
PTX = b""".version 7.0
.target sm_80
.address_size 64
.visible .entry affine(.param .u64 values)
{
    .reg .b64 %base, %offset, %addr;
    .reg .b32 %index, %value;
    ld.param.u64 %base, [values];
    mov.u32 %index, %tid.x;
    mul.wide.u32 %offset, %index, 4;
    add.u64 %addr, %base, %offset;
    ld.global.u32 %value, [%addr];
    mad.lo.u32 %value, %value, 3, 7;
    st.global.u32 [%addr], %value;
    ret;
}
"""
LANES = 256
FLOOR = 128 << 20  # conservative guard after context creation, not a memory estimate
SYSTEM32 = 0x800  # LOAD_LIBRARY_SEARCH_SYSTEM32


class Rejected(Exception):
    pass


def pinned_driver(pin):
    if os.name != "nt":
        raise Rejected("requires Windows x64 and a trusted NVIDIA driver")
    folder = c.create_unicode_buffer(32768)
    length = c.WinDLL("kernel32.dll", winmode=SYSTEM32).GetSystemDirectoryW(folder, len(folder))
    if not 0 < length < len(folder):
        raise Rejected("could not identify the Windows system directory")
    path = Path(folder.value) / "nvcuda.dll"
    return checked_load(path, pin)


def checked_load(path, pin):
    if (path.is_symlink() or not path.is_file()
            or getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise Rejected("requires the existing regular System32 NVIDIA driver DLL")
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
        if digest.hexdigest() != pin:
            raise Rejected("driver pin differs; verify the installed driver before retrying")
    # Use the absolute checked DLL, never a PATH or working-directory candidate.
    return c.WinDLL(str(path), winmode=SYSTEM32)


def execute(lib, report):
    def call(symbol, *args):
        if symbol not in ("cuCtxDestroy_v2", "cuModuleUnload", "cuMemFree_v2"):
            report["stage"] = symbol
        rc = getattr(lib, symbol)(*args)
        if rc:
            report.update(stage=symbol, cuda_error=rc)
            raise Rejected(f"{symbol} failed; check the NVIDIA driver, free memory and PTX support")

    api, device = c.c_int(), c.c_int()
    call("cuInit", 0)
    call("cuDriverGetVersion", c.byref(api))
    report["driver_api"] = api.value
    if api.value < 11080:
        raise Rejected("requires CUDA Driver API 11.8 or newer")
    call("cuDeviceGet", c.byref(device), 0)
    name = c.create_string_buffer(256)
    call("cuDeviceGetName", name, len(name), device)
    major, minor = c.c_int(), c.c_int()
    call("cuDeviceGetAttribute", c.byref(major), 75, device)  # compute capability major
    call("cuDeviceGetAttribute", c.byref(minor), 76, device)
    report.update(device_index=0, device_name=name.value.decode("ascii", "replace"),
                  compute_capability=[major.value, minor.value])
    if major.value < 8:
        raise Rejected("select a host with compute capability 8.0 or newer")

    def memory(label):
        free, total = c.c_size_t(), c.c_size_t()
        call("cuMemGetInfo_v2", c.byref(free), c.byref(total))
        report.update(total_bytes=total.value, **{label: free.value})
        return free.value

    ctx, module, kernel = c.c_void_p(), c.c_void_p(), c.c_void_p()
    address = c.c_uint64()  # CUdeviceptr on x64
    data = (c.c_uint32 * LANES)(*(i * 13 + 1 for i in range(LANES)))
    size = c.c_size_t(c.sizeof(data))
    with ExitStack() as cleanup:
        call("cuCtxCreate_v2", c.byref(ctx), 0, device)
        cleanup.callback(call, "cuCtxDestroy_v2", ctx)
        if memory("free_before_bytes") < FLOOR:
            raise Rejected("less than 128 MiB free after context creation; free GPU memory")
        call("cuModuleLoadData", c.byref(module), PTX)
        cleanup.callback(call, "cuModuleUnload", module)
        call("cuModuleGetFunction", c.byref(kernel), module, b"affine")
        call("cuMemAlloc_v2", c.byref(address), size)
        cleanup.callback(call, "cuMemFree_v2", address)
        call("cuMemcpyHtoD_v2", address, data, size)
        params = (c.c_void_p * 1)(c.addressof(address))
        call("cuLaunchKernel", kernel, 1, 1, 1, LANES, 1, 1, 0, None, params, None)
        call("cuCtxSynchronize")
        report["synchronized"] = True
        call("cuMemcpyDtoH_v2", data, address, size)
        memory("free_after_bytes")
        report["stage"] = "validate"
        if any(value != 39*i + 10 for i, value in enumerate(data)):
            raise Rejected("GPU result mismatch; stop before attempting real workloads")
        report.update(verified_words=LANES, result_sha256=hashlib.sha256(bytes(data)).hexdigest())


def smoke(pin):
    report = dict(backend="cuda-driver", synthetic=True, synchronized=False, stage="driver",
                  kernel_sha256=hashlib.sha256(PTX).hexdigest(), driver_sha256=pin)
    try:
        # Process-local: do not leave a JIT cache on the test machine.
        os.environ["CUDA_CACHE_DISABLE"] = "1"
        execute(pinned_driver(pin), report)
    except Rejected as exc:
        report["error"] = str(exc)
    except (OSError, AttributeError, c.ArgumentError):
        report["error"] = "check installed NVIDIA Driver API and entry points"
    else:
        report["stage"] = "verified"
    return report
