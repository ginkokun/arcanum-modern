"""Check changed C-family lines in two commits, without editing the checkout."""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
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


def upstream_base(head, ref):
    if not ref:
        return None
    result = subprocess.run(["git", "merge-base", "--all", head, commit(ref)], stdout=subprocess.PIPE)
    if result.returncode == 1:  # unrelated histories
        return None
    result.check_returncode()
    bases = result.stdout.decode().split()
    if len(bases) != 1:
        raise ValueError(f"Expected a unique upstream merge base, got {bases}")
    return bases[0]


def is_ancestor(ancestor, base):
    result = subprocess.run(["git", "merge-base", "--is-ancestor", ancestor, base])
    if result.returncode != 1:
        result.check_returncode()
    return result.returncode == 0


def upstream_blob(upstream, name):
    # No rename detection here: exemption requires the exact same regular path.
    entry = git("ls-tree", "-z", upstream, "--", ":(literal)" + name)
    if entry.startswith(b"100"):
        return entry.split(b"\t", 1)[0].split()[2].decode()
    return None


def added(old, new):
    patch = git("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--text",
                "--unified=0", "--inter-hunk-context=0", old, new)
    return [(int(m[1]), int(m[2] or 1)) for m in HUNK.finditer(patch) if m[2] != b"0"]


def numbers(spans):
    return {i for start, count in spans for i in range(start, start + count)}


def upstream_windows(rows, upstream_rows):
    positions = defaultdict(list)
    for i, row in enumerate(upstream_rows):
        positions[row].append(i)

    counts = Counter(rows)
    seen = Counter()
    for i, row in enumerate(rows, 1):
        # With equal counts each occurrence has one rank, including runs of
        # identical lines. Otherwise allow the slack for inserted/deleted
        # occurrences (but not an arbitrary match anywhere in the file).
        rank = seen[row]
        seen[row] += 1
        matches = positions.get(row, ())
        delta = len(matches) - counts[row]
        first = max(0, rank + min(delta, 0))
        last = min(len(matches) - 1, rank + max(delta, 0))
        if first <= last:
            yield i, matches[first], matches[last]


def moved(rows, upstream):
    # A diff can prefer a moved block over the shorter line it crossed.
    # Check inversions between occurrence windows, in both directions so
    # either side of the crossing remains a candidate for formatting.
    windows = list(upstream_windows(rows, git("cat-file", "blob", upstream).split(b"\n")))
    high = -1
    for i, first, last in windows:
        if last < high:
            yield i
        high = max(high, first)
    low = float("inf")
    for i, first, last in reversed(windows):
        if first > low:
            yield i
        low = min(low, last)


def sync_spans(data, new, spans, upstream):
    if new == upstream:
        return []
    # Intersect *head positions*, never sets of upstream texts. If Git picks
    # opposite copies of a duplicate in the two diffs, keep checking the
    # base additions rather than let both copies through unchecked.
    local = numbers(spans)
    incoming = numbers(added(upstream, new))
    rows = data.split(b"\n")
    ambiguous = {rows[i - 1] for i in incoming - local}
    incoming.update(moved(rows, upstream))
    return [(i, 1) for i in sorted(local) if i in incoming or rows[i - 1] in ambiguous]


def changes(base, head, upstream):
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
            spans = added(old, new)
        else:
            spans = [(1, data.count(b"\n") + int(not data.endswith(b"\n")))]
        if spans:
            total = sum(count for _, count in spans)
            reference = upstream_blob(upstream, name) if upstream else None
            if reference:
                spans = sync_spans(data, new, spans, reference)
            yield name, data, spans, total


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
    parser.add_argument("--upstream", help="trusted, freshly fetched upstream main ref")
    args = parser.parse_args()
    base, head = commit(args.base), commit(args.head)
    upstream = upstream_base(head, args.upstream)
    sync = upstream and not is_ancestor(upstream, base)
    failures = {}
    exempt = 0
    checked = 0
    with tempfile.TemporaryDirectory() as tmp:
        style = Path(tmp) / ".clang-format"
        style.write_bytes(git("cat-file", "blob", head + ":source/.clang-format"))
        for name, data, spans, total in changes(base, head, upstream if sync else None):
            count = sum(size for _, size in spans)
            exempt += total - count
            if not count:
                continue
            checked += count
            lines = violations(name, data, spans, style)
            if lines:
                failures[name] = lines
    print(json.dumps(dict(base=base, head=head, mode="sync" if sync else "ordinary",
                          upstream_base=upstream, exempt_lines=exempt,
                          checked_lines=checked, unformatted=failures)))
    return int(bool(failures))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError, ET.ParseError, KeyError) as error:
        print(json.dumps({"error": str(error), "hint": "Check Git history, source/.clang-format and clang-format-14."}))
        sys.exit(2)
