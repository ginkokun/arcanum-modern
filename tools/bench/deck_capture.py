#!/usr/bin/env python3
"""Save one 3440x1440 X11 window as a PNG. Private: it shows game art.

A separate process on purpose: Xlib ends the whole process on a protocol error,
and that must not take the check, and with it container cleanup, down.
"""

import ctypes as c
import os
import struct
import sys
import zlib


def capture(window, path):
    class XImage(c.Structure):
        _fields_ = ([(k, c.c_int) for k in ("width", "height", "xoffset", "format")] + [("data", c.c_void_p)]
                    + [(k, c.c_int) for k in ("byte_order", "bitmap_unit", "bitmap_bit_order",
                                              "bitmap_pad", "depth", "bytes_per_line", "bits_per_pixel")]
                    + [(k, c.c_ulong) for k in ("red_mask", "green_mask", "blue_mask")])

    x = c.CDLL("libX11.so.6")
    x.XOpenDisplay.restype = c.c_void_p
    x.XOpenDisplay.argtypes = [c.c_char_p]
    x.XCloseDisplay.argtypes = [c.c_void_p]
    x.XGetImage.restype = c.POINTER(XImage)
    x.XGetImage.argtypes = [c.c_void_p, c.c_ulong, c.c_int, c.c_int, c.c_uint, c.c_uint, c.c_ulong, c.c_int]
    x.XDestroyImage.argtypes = [c.POINTER(XImage)]
    display = x.XOpenDisplay(None)
    if not display:
        raise RuntimeError("cannot open the X display")
    try:
        image = x.XGetImage(display, window, 0, 0, 3440, 1440, c.c_ulong(-1).value, 2)
        if not image:
            raise RuntimeError("window capture failed")
        v = image.contents
        if (v.bits_per_pixel, v.byte_order, v.red_mask) != (32, 0, 0xFF0000):
            raise RuntimeError("unexpected pixel format")
        buffer = c.string_at(v.data, v.bytes_per_line * 1440)
        rows = []
        for y in range(0, 1440, 3):  # Every third pixel: the 1147x480 reference grid.
            pixels = buffer[y * v.bytes_per_line:y * v.bytes_per_line + 4 * 3440]
            rgb = bytearray(3 * 1147)
            rgb[0::3], rgb[1::3], rgb[2::3] = pixels[2::12], pixels[1::12], pixels[0::12]
            rows.append(b"\0" + rgb)
        x.XDestroyImage(image)
    finally:
        x.XCloseDisplay(display)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "wb") as out:
        out.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1147, 480, 8, 2, 0, 0, 0))
                  + chunk(b"IDAT", zlib.compress(b"".join(rows), 1)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    capture(int(sys.argv[1]), sys.argv[2])
