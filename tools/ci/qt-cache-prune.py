#!/usr/bin/env python3
"""Report stale Qt caches in the Arcanum fork; delete explicitly approved IDs only."""
import argparse
import json
import re
import subprocess
import sys
from urllib.parse import urlencode

HOST = "github.com"
REPO = "ginkokun/arcanum-modern"
ROOT = f"repos/{REPO}"
MERGE_REF = re.compile(r"refs/pull/([1-9][0-9]*)/merge")
QT_PREFIX = "install-qt-action-"


def gh(*args):
    return subprocess.check_output(
        ["gh", "api", "--hostname", HOST, *args], text=True, timeout=60
    )


def cache_rows(call, ref=None):
    query = {"per_page": 100}
    if ref is not None:
        query["ref"] = ref
    pages = json.loads(call(f"{ROOT}/actions/caches?{urlencode(query)}", "--paginate", "--slurp"))
    rows = {}
    if not isinstance(pages, list) or not pages:
        raise ValueError("unexpected cache pagination")
    for page in pages:
        for row in page["actions_caches"]:
            cache_id = row["id"]
            if type(cache_id) is not int or cache_id < 1:
                raise ValueError("invalid cache ID")
            if cache_id in rows and row != rows[cache_id]:
                raise ValueError(f"cache {cache_id} changed during pagination")
            rows[cache_id] = row
    return rows


def candidate(row):
    ref = row["ref"]
    key = row["key"]
    size = row["size_in_bytes"]
    match = MERGE_REF.fullmatch(ref)
    if not match or not key.startswith(QT_PREFIX):
        return None
    if type(size) is not int or size < 0:
        raise ValueError("invalid cache size")
    return dict(id=row["id"], ref=ref, key=key, size_in_bytes=size, pr=int(match[1]))


def pr_state(call, number):
    data = json.loads(call(f"{ROOT}/pulls/{number}"))
    if (data["number"] != number or data["base"]["repo"]["full_name"] != REPO
            or data["state"] not in ("open", "closed")):
        raise ValueError(f"cannot verify PR #{number} in {REPO}")
    return data["state"]


def run(call, apply_ids, report):
    report["mode"] = "apply" if apply_ids else "dry-run"
    rows = cache_rows(call)
    candidates = {}
    states = {}
    for cache_id, row in sorted(rows.items()):
        item = candidate(row)
        if item is None:
            continue
        if item["pr"] not in states:
            states[item["pr"]] = pr_state(call, item["pr"])
        if states[item["pr"]] == "closed":
            candidates[cache_id] = item
    report["candidates"] = list(candidates.values())
    report["estimated_bytes"] = sum(x["size_in_bytes"] for x in candidates.values())
    if not apply_ids:
        return
    invalid = set(apply_ids) - candidates.keys()
    if invalid:
        raise ValueError(f"IDs not in the live plan: {sorted(invalid)}")
    for cache_id in apply_ids:
        approved = candidates[cache_id]
        rows = cache_rows(call, approved["ref"])
        row = rows.get(cache_id)
        if row is None or candidate(row) != approved:
            report["skipped"].append({"id": cache_id, "reason": "missing_or_changed"})
            continue
        if pr_state(call, approved["pr"]) != "closed":
            report["skipped"].append({"id": cache_id, "reason": "pr_reopened"})
            continue
        call("--method", "DELETE", f"{ROOT}/actions/caches/{cache_id}", "--silent")
        report["deleted"].append(cache_id)


def positive_id(value):
    if not re.fullmatch(r"[1-9][0-9]*", value):
        raise argparse.ArgumentTypeError("expected a positive numeric cache ID")
    return int(value)


def main(argv=None, call=gh):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply-id", action="append", type=positive_id, default=[],
                        help="delete this exact eligible cache ID; repeat for more IDs")
    args = parser.parse_args(argv)
    report = {"repo": REPO, "status": "ok", "deleted": [], "skipped": []}
    try:
        run(call, list(dict.fromkeys(args.apply_id)), report)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        report.update(status="error", error=str(error))
    print(json.dumps(report, sort_keys=True))
    return int(report["status"] == "error")


if __name__ == "__main__":
    sys.exit(main())
