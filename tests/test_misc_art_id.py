#!/usr/bin/env python3
"""Exercise the real misc art-ID constructor under native sanitizers."""
from pathlib import Path
import os
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1] / "source/first_party/tig"
source = (root / "src/art.c").read_text()
art = (root / "include/tig/art.h").read_text()
types = (root / "include/tig/types.h").read_text()

# Extract the production definitions, not a reconstruction of the expression.
def extract(text, pattern):
    return re.search(pattern, text, re.MULTILINE | re.DOTALL).group(0)


code = "#include <assert.h>\n#include <limits.h>\n#include <stdio.h>\n"
code += extract(types, r"^typedef unsigned int tig_art_id_t;$") + "\n"
code += extract(types, r"^typedef enum TigError \{.*?^\} TigError;$") + "\n"
code += extract(art, r"^typedef enum TigArtType \{.*?^\} TigArtType;$") + "\n"
for name in ("ART_ID_TYPE_SHIFT", "ART_ID_MAX_NUM", "ART_ID_NUM_SHIFT",
             "MAX_PALETTES", "ART_ID_PALETTE_SHIFT"):
    code += extract(source, rf"^#define {name} [0-9]+$") + "\n"
for name in ("tig_art_misc_id_create", "tig_art_type"):
    code += extract(source, rf"^int {name}\([^\n]*\)\n\{{.*?^\}}") + "\n"
code += r'''
static void reject(unsigned int num, unsigned int palette)
{
    tig_art_id_t id = 0xDEADBEEFu;
    assert(tig_art_misc_id_create(num, palette, &id) == TIG_ERR_INVALID_PARAM);
    assert(id == 0xDEADBEEFu);
}
int main(void)
{
    // Check all valid combinations against the documented packed bit layout,
    // independently of the extracted shift definitions.
    for (unsigned int num = 0; num < 512; ++num) {
        for (unsigned int palette = 0; palette < 4; ++palette) {
            tig_art_id_t id = 0;
            assert(tig_art_misc_id_create(num, palette, &id) == TIG_OK);
            assert(id == 0x80000000u + num * 0x80000u + palette * 0x10u);
            assert(tig_art_type(id) == TIG_ART_TYPE_MISC);
        }
    }
    reject(512, 0);
    reject(UINT_MAX, 0);
    reject(0, 4);
    reject(511, UINT_MAX);
    reject(512, 4);
    puts("misc art ID: 2048 valid IDs and 5 invalid inputs passed");
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    path.write_text(code)
    subprocess.run(shlex.split(os.environ.get("CC", "cc")) +
                   ["-std=c17", "-Wall", "-Wextra", "-Werror", str(path),
                    "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
