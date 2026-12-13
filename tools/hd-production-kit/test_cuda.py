"""Driver protocol doubles only: never load a driver or execute PTX."""
import ctypes as c
import hashlib
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

smoke = runpy.run_path(str(Path(__file__).with_name("cuda_smoke.py")))["smoke"]


class Driver:
    def __init__(self, fail=None, free=512 << 20, api=12000, corrupt=False):
        self.fail, self.free, self.api, self.corrupt = fail, free, api, corrupt
        self.calls = []
        self.buffer = (c.c_uint32 * 256)()

    def __getattr__(self, symbol):
        def call(*args):
            self.calls.append(symbol)
            if symbol == self.fail:
                return 42
            if symbol == "cuDriverGetVersion":
                args[0]._obj.value = self.api
            elif symbol == "cuDeviceGetName":
                args[0].value = b"mock"
            elif symbol == "cuDeviceGetAttribute":
                args[0]._obj.value = {75: 8, 76: 6}[args[1]]
            elif symbol == "cuMemGetInfo_v2":
                args[0]._obj.value = self.free
                args[1]._obj.value = 4 << 30
            elif symbol == "cuMemAlloc_v2":
                assert args[1].value == c.sizeof(self.buffer)
                args[0]._obj.value = c.addressof(self.buffer)
            elif symbol == "cuMemcpyHtoD_v2":
                c.memmove(self.buffer, args[1], args[2].value)
            elif symbol == "cuLaunchKernel":
                assert args[1:7] == (1, 1, 1, 256, 1, 1)
                assert c.c_uint64.from_address(args[9][0]).value == c.addressof(self.buffer)
                for i, word in enumerate(self.buffer):
                    self.buffer[i] = 3*word + 7
                if self.corrupt:
                    self.buffer[-1] = 0
            elif symbol == "cuMemcpyDtoH_v2":
                assert "cuCtxSynchronize" in self.calls
                c.memmove(args[0], self.buffer, args[2].value)
            return 0
        return call


class Protocol(unittest.TestCase):
    def run_driver(self, driver):
        with patch.dict(os.environ), patch.dict(smoke.__globals__, pinned_driver=lambda _: driver):
            result = smoke("0"*64)
            self.assertEqual(os.environ["CUDA_CACHE_DISABLE"], "1")
            return result

    def test_pin_before_load(self):
        module = smoke.__globals__
        with tempfile.TemporaryDirectory() as tmp, patch.object(c, "WinDLL", create=True) as load:
            path = Path(tmp) / "nvcuda.dll"
            path.write_bytes(b"synthetic")
            with self.assertRaises(module["Rejected"]):
                module["checked_load"](path, "0"*64)
            load.assert_not_called()
            module["checked_load"](path, hashlib.sha256(b"synthetic").hexdigest())
            load.assert_called_once_with(str(path), winmode=0x800)

    def test_protocol(self):
        driver = Driver()
        result = self.run_driver(driver)
        self.assertNotIn("error", result)
        self.assertEqual(result["device_name"], "mock")
        self.assertEqual(result["total_bytes"], 4 << 30)
        self.assertTrue(result["synchronized"])
        self.assertEqual(result["verified_words"], 256)
        self.assertEqual(result["result_sha256"],
                         "2427a79bb514fe7fd132c8b6d7bfc74fe1a4a3f12e34fdb759f65dac1e367e28")
        self.assertEqual(driver.calls[-3:], ["cuMemFree_v2", "cuModuleUnload", "cuCtxDestroy_v2"])

    def test_no_fallback(self):
        for driver in [Driver(api=11000), Driver(free=1), Driver(corrupt=True)]:
            result = self.run_driver(driver)
            self.assertIn("error", result)
            self.assertNotIn("verified_words", result)
        for symbol in ("cuInit", "cuDeviceGet", "cuCtxCreate_v2", "cuModuleLoadData",
                       "cuMemAlloc_v2", "cuLaunchKernel", "cuCtxSynchronize", "cuMemcpyDtoH_v2",
                       "cuMemFree_v2", "cuModuleUnload", "cuCtxDestroy_v2"):
            driver = Driver(fail=symbol)
            result = self.run_driver(driver)
            self.assertIn("error", result)
            self.assertEqual((result["stage"], result["cuda_error"]), (symbol, 42))
            if symbol not in ("cuInit", "cuDeviceGet", "cuCtxCreate_v2"):
                self.assertEqual(driver.calls[-1], "cuCtxDestroy_v2")


if __name__ == "__main__":
    unittest.main()
