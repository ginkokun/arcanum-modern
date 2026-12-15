"""Check changed C-family lines in two commits, without editing the checkout."""
import argparse
from bisect import bisect_right
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


SUFFIXES = (".c", ".h", ".inc", ".cc", ".hh", ".cpp", ".hpp", ".cxx", ".hxx", ".inl", ".m", ".mm")
HUNK = re.compile(rb"^@@ -[0-9,]+ \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


def git(*args):
    return subprocess.check_output(["git", *args])


def commit(ref):
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()


def changes(base, head):
    # Raw blob IDs avoid path quoting, pathspecs, working tree edits and symlinks.
    raw = git("diff", "--raw", "--no-abbrev", "-z", "--find-renames", "--diff-filter=AMRT", base, head, "--")
    fields = iter(raw.split(b"\0"))
    for entry in fields:
        if not entry:
            break
        old_mode, mode, old, new, kind = entry.decode().split()
        before = os.fsdecode(next(fields))
        name = os.fsdecode(next(fields)) if kind.startswith("R") else before
        if not mode.startswith("100") or not name.lower().endswith(SUFFIXES):
            continue
        existing = old_mode.startswith(":100") and before.lower().endswith(SUFFIXES)
        if existing and old == new:
            continue
        data = git("cat-file", "blob", new)
        if not data:
            continue
        if existing:
            patch = git("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--text",
                        "--unified=0", "--inter-hunk-context=0", old, new)
            spans = [(int(m[1]), int(m[2] or 1)) for m in HUNK.finditer(patch) if m[2] != b"0"]
        else:
            spans = [(1, data.count(b"\n") + int(not data.endswith(b"\n")))]
        if spans:
            yield name, data, spans


def violations(name, data, spans, style):
    # clang-format expands --lines to statements. Intersect actual edits with
    # the added lines, not its expanded range. Offsets count bytes, not Unicode.
    ranges = [f"--lines={start}:{start + count - 1}" for start, count in spans]
    command = [os.environ.get("CLANG_FORMAT", "clang-format-14"), "--Werror",
               f"--style=file:{style}", f"--assume-filename={name}", "--output-replacements-xml", *ranges]
    result = ET.fromstring(subprocess.check_output(command, input=data))
    if result.tag != "replacements" or result.get("incomplete_format") != "false":
        raise ValueError(f"{name}: incomplete clang-format result")
    newlines = [m.end() for m in re.finditer(b"\n", data)]
    touched = set()
    for change in result:
        start = int(change.attrib["offset"])
        length = int(change.attrib["length"])
        first = 1 + bisect_right(newlines, start)
        # Reindentation often replaces the *preceding* newline and spaces.
        old = data[start:start + length].split(b"\n")
        new = (change.text or "").encode().split(b"\n")
        if len(old) == len(new):
            touched.update(first + i for i, part in enumerate(old) if part != new[i])
        else:
            touched.update(range(first, first + len(old)))
    return sorted(touched.intersection(i for start, count in spans for i in range(start, start + count)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="base revision, normally the PR merge base")
    parser.add_argument("head", nargs="?", default="HEAD")
    args = parser.parse_args()
    base, head = commit(args.base), commit(args.head)
    failures = {}
    checked = 0
    with tempfile.TemporaryDirectory() as tmp:
        style = Path(tmp) / ".clang-format"
        style.write_bytes(git("cat-file", "blob", head + ":source/.clang-format"))
        for name, data, spans in changes(base, head):
            checked += sum(count for _, count in spans)
            lines = violations(name, data, spans, style)
            if lines:
                failures[name] = lines
    print(json.dumps(dict(base=base, head=head, checked_lines=checked, unformatted=failures)))
    return int(bool(failures))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError, ET.ParseError, KeyError) as error:
        print(json.dumps({"error": str(error), "hint": "Check Git history, source/.clang-format and clang-format-14."}))
        sys.exit(2)
