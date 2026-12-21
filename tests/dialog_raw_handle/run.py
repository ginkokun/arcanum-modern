"""Build the authored raw-handle fixture; run from a native VS dev shell on Windows."""
import argparse
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def extract(text, signature):
    start = text.index(signature + "\n{")
    return text[start:text.index("\n}", start) + 2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-windows", action="store_true")
    args = parser.parse_args()
    windows = os.name == "nt"
    if args.require_windows and not windows:
        parser.error("this proof requires a native Windows CRT")

    src = (ROOT / "source/src/game/dialog.c").read_text()
    mes_h = (ROOT / "source/src/game/mes.h").read_text()
    with tempfile.TemporaryDirectory(prefix="dialog-raw-handle-") as directory:
        out = Path(directory)
        line = next(line for line in mes_h.splitlines() if line.startswith("#define MAX_STRING "))
        (out / "legacy_reader.inc").write_text("\n".join([
            line,
            "static char dialog_file_tmp_str[MAX_STRING];",
            "static size_t dialog_file_tmp_str_pos, dialog_file_tmp_str_size;",
            extract(src, "int dialog_file_fgetc(TigFile* stream)"),
            extract(src, "bool dialog_parse_field(TigFile* stream, char* str, int* line_ptr)"),
        ]))
        fixture = Path(__file__).with_name("probe.c")
        includes = ROOT / "source/src"
        if windows:
            exe = out / "probe.exe"
            command = ["cl.exe", "/nologo", "/std:c17", "/W4", "/WX",
                       "/D_CRT_SECURE_NO_WARNINGS", "/DARCANUM_REQUIRE_NATIVE_WINDOWS",
                       f"/I{includes}", f"/I{out}",
                       str(fixture), f"/Fe:{exe}"]
        else:
            exe = out / "probe"
            command = shlex.split(os.environ.get("CC", "cc")) + [
                "-std=c17", "-Wall", "-Wextra", "-Werror", "-I", str(includes),
                "-I", str(out), str(fixture), "-o", str(exe)]
        subprocess.run(command, cwd=out, check=True)
        subprocess.run([str(exe)], cwd=out, check=True)
    print("PASS: native Windows CRT same-handle proof" if windows
          else "PASS: portable fixture subset; Windows CRT behavior unverified")


if __name__ == "__main__":
    main()
