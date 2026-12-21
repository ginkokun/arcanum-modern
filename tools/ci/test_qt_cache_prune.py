"""Offline checks for the Qt cache maintenance CLI."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, call

spec = importlib.util.spec_from_file_location("qt_cache_prune", Path(__file__).with_name("qt-cache-prune.py"))
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


def row(cache_id, ref="refs/pull/42/merge", key="install-qt-action-test"):
    return {"id": cache_id, "ref": ref, "key": key, "size_in_bytes": 100}


def pages(*rows):
    return json.dumps([{"actions_caches": page, "total_count": sum(map(len, rows))} for page in rows])


def pr(state="closed", number=42, repo=cli.REPO):
    return json.dumps({"number": number, "state": state, "base": {"repo": {"full_name": repo}}})


class QtCachePrune(unittest.TestCase):
    def invoke(self, args, responses):
        api = Mock(side_effect=responses)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main(args, call=api)
        return rc, json.loads(out.getvalue()), api.mock_calls

    def test_paginated_dry_run_ignores_non_qt_open_and_branch(self):
        rc, result, calls = self.invoke([], [
            pages([row(1), row(2, "refs/heads/main"), row(3, "refs/heads/deck/workflow")],
                  [row(4, "refs/pull/43/merge"), row(5, key="pip"), row(6, "refs/heads/old")]),
            pr(), pr("open", 43),
        ])
        self.assertEqual((rc, result["mode"], result["estimated_bytes"]), (0, "dry-run", 100))
        self.assertEqual([x["id"] for x in result["candidates"]], [1])
        self.assertEqual(calls, [
            call(f"{cli.ROOT}/actions/caches?per_page=100", "--paginate", "--slurp"),
            call(f"{cli.ROOT}/pulls/42"), call(f"{cli.ROOT}/pulls/43"),
        ])

    def test_apply_requires_current_qt_cache_and_closed_pr(self):
        rc, result, calls = self.invoke(["--apply-id", "1"], [pages([row(1)]), pr(), pages([row(1)]), pr(), ""])
        self.assertEqual((rc, result["deleted"]), (0, [1]))
        self.assertEqual(calls[-3:], [
            call(f"{cli.ROOT}/actions/caches?per_page=100&ref=refs%2Fpull%2F42%2Fmerge", "--paginate", "--slurp"),
            call(f"{cli.ROOT}/pulls/42"),
            call("--method", "DELETE", f"{cli.ROOT}/actions/caches/1", "--silent"),
        ])

    def test_unknown_id_refuses_entire_batch_before_write(self):
        rc, result, calls = self.invoke(["--apply-id", "1", "--apply-id", "3"], [pages([row(1)]), pr()])
        self.assertEqual((rc, result["deleted"], len(calls)), (1, [], 2))

    def test_reopened_ref_is_skipped(self):
        rc, result, calls = self.invoke(["--apply-id", "1"], [pages([row(1)]), pr(), pages([row(1)]), pr("open")])
        self.assertEqual((rc, result["deleted"], len(calls)), (0, [], 4))
        self.assertEqual(result["skipped"], [{"id": 1, "reason": "pr_reopened"}])

    def test_disappearing_or_changed_cache_is_skipped(self):
        for changed in ([], [row(1, key="other")]):
            with self.subTest(changed=changed):
                rc, result, calls = self.invoke(["--apply-id", "1"], [pages([row(1)]), pr(), pages(changed)])
                self.assertEqual((rc, result["deleted"], len(calls)), (0, [], 3))
                self.assertEqual(result["skipped"], [{"id": 1, "reason": "missing_or_changed"}])

    def test_api_failure_wrong_repo_and_invalid_state_do_not_delete(self):
        for response in (subprocess.CalledProcessError(1, "gh"), pr(repo="other/project"), pr("unknown")):
            with self.subTest(response=response):
                rc, result, calls = self.invoke(["--apply-id", "1"], [pages([row(1)]), pr(), pages([row(1)]), response])
                self.assertEqual((rc, result["deleted"], len(calls)), (1, [], 4))

    def test_http_failure_preserves_completed_deletions_in_receipt(self):
        rc, result, calls = self.invoke(["--apply-id", "1", "--apply-id", "2"], [
            pages([row(1), row(2)]), pr(), pages([row(1)]), pr(), "",
            pages([row(2)]), pr(), subprocess.CalledProcessError(1, "gh"),
        ])
        self.assertEqual((rc, result["deleted"], len(calls)), (1, [1], 8))

    def test_conflicting_duplicate_cache_id_fails(self):
        rc, result, calls = self.invoke([], [pages([row(1)], [row(1, "refs/pull/43/merge")])])
        self.assertEqual((rc, result["deleted"], len(calls)), (1, [], 1))

    def test_truncated_initial_plan_fails_before_write(self):
        bad = json.dumps([{"actions_caches": [row(1)], "total_count": 2}])
        rc, result, calls = self.invoke(["--apply-id", "1"], [bad])
        self.assertEqual((rc, result["status"], result["deleted"], len(calls)), (1, "error", [], 1))

    def test_truncated_recheck_stops_batch_before_delete(self):
        bad = json.dumps([{"actions_caches": [row(1)], "total_count": 2}])
        rc, result, calls = self.invoke(["--apply-id", "1", "--apply-id", "2"], [
            pages([row(1), row(2)]), pr(), bad,
        ])
        self.assertEqual((rc, result["status"], result["deleted"], len(calls)), (1, "error", [], 3))

    def test_malformed_pagination_or_row_fails_with_json_receipt(self):
        valid = {"actions_caches": [row(1)], "total_count": 1}
        for payload in (
            [{}], [None], [dict(valid, total_count=True)], [dict(valid, total_count=-1)],
            [dict(valid, total_count="1")], [dict(valid, actions_caches=None)],
            [dict(valid, actions_caches=[None])], [dict(valid, actions_caches=[dict(row(1), key=42)])],
            [dict(valid, actions_caches=[dict(row(1), ref=[])])],
            [dict(valid, actions_caches=[dict(row(1), size_in_bytes=True)])],
            [valid, dict(valid, actions_caches=[row(2)], total_count=2)],
        ):
            with self.subTest(payload=payload):
                rc, result, calls = self.invoke(["--apply-id", "1"], [json.dumps(payload)])
                self.assertEqual((rc, result["status"], result["deleted"], len(calls)), (1, "error", [], 1))

    def test_identical_duplicate_and_wrong_exact_ref_fail_closed(self):
        for bad in (pages([row(1)], [row(1)]), pages([row(1, "refs/heads/main")])):
            with self.subTest(bad=bad):
                rc, result, calls = self.invoke(["--apply-id", "1"], [pages([row(1)]), pr(), bad])
                self.assertEqual((rc, result["status"], result["deleted"], len(calls)), (1, "error", [], 3))


if __name__ == "__main__":
    unittest.main()
