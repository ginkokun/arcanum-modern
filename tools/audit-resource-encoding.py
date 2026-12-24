#!/usr/bin/env python3
"""Read one explicitly supplied local DAT/PATCH; emit no resource text.

Required inputs: archive and (for managed archives) expected SHA-256 from the
installation contract. No traversal, extraction, network access or writes.
A successful audit is necessary, not sufficient, for a CP1252 declaration:
a human must classify every non-ASCII valid-UTF8 coincidence.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path
from map_archive import Archive


def fingerprint(path):
    with path.open("rb") as src:
        h = hashlib.sha256()
        for block in iter(lambda: src.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def audit(path, expected=None):
    before = fingerprint(path)
    if expected and before != expected.lower():
        raise ValueError("archive SHA-256 differs from expected pin")
    archive = Archive(path)
    total = nonascii = 0
    undefined = {}
    coincidences = []
    for name in sorted(archive.entries):
        if not name.endswith((".mes", ".dlg")):
            continue
        data = archive.read(name)
        total += 1
        high = collections.Counter(b for b in data if b >= 128)
        if not high:
            continue
        nonascii += 1
        # The Python strict CP1252 codec rejects the five unassigned bytes.
        try:
            data.decode("cp1252", errors="strict")
        except UnicodeDecodeError:
            undefined[name] = {f"{b:02x}": high[b] for b in (0x81, 0x8d, 0x8f, 0x90, 0x9d) if high[b]}
        # Whole-file validity does not prove UTF-8. Also report valid
        # multibyte sequences inside an otherwise non-UTF8 file.
        sequences = collections.Counter()
        i = 0
        while i < len(data):
            b = data[i]
            n = 2 if 0xc2 <= b <= 0xdf else 3 if 0xe0 <= b <= 0xef else 4 if 0xf0 <= b <= 0xf4 else 0
            if n and i + n <= len(data):
                candidate = data[i:i+n]
                try:
                    candidate.decode("utf-8", errors="strict")
                except UnicodeDecodeError:
                    pass
                else:
                    sequences[f"{i}:{n}"] += 1
                    i += n
                    continue
            i += 1
        if sequences:
            try:
                data.decode("utf-8", errors="strict")
                whole = True
            except UnicodeDecodeError:
                whole = False
            coincidences.append({"path": name, "sha256": hashlib.sha256(data).hexdigest(),
                                 "whole_file_valid_utf8": whole,
                                 "sequence_count": sum(sequences.values()),
                                 "offset_length": sorted(sequences)})
    if fingerprint(path) != before:
        raise ValueError("archive changed during audit")
    return {"archive": path.name, "archive_sha256": before, "expected_sha256": expected,
            "text_files": total, "nonascii_files": nonascii, "undefined_cp1252": undefined,
            "valid_utf8_coincidences": coincidences,
            "strict_cp1252": not undefined, "encoding_classification": "human-review-required"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--expected-sha256")
    args = parser.parse_args()
    receipt = audit(args.archive, args.expected_sha256)
    print(json.dumps(receipt, ensure_ascii=True, indent=2))
    raise SystemExit(0 if receipt["strict_cp1252"] else 1)
