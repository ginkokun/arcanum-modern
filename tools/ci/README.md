# Fork CI maintenance

GitHub Actions' Qt installer can leave separate copies of the same dependency
under each PR merge ref, including after the PR closes. These entries consume
the fork's cache quota even though other PR refs cannot restore them.
Cache pressure can cause eviction and re-downloads; it does not by itself
explain why a job stayed queued.

In the existing fork maintenance routine, on the trusted fork checkout, run:

```sh
python3 tools/ci/qt-cache-prune.py
```

This read-only default prints a JSON plan for `ginkokun/arcanum-modern`.
After reviewing that plan, pass only intended IDs to delete:

```sh
python3 tools/ci/qt-cache-prune.py --apply-id ID1 --apply-id ID2
```

Use authenticated `gh` with cache API access. Each requested ID must be in
the fresh plan. Before deleting it, the tool checks the matching ref, key
and size again and confirms the PR is still closed. Writes use the exact
cache ID, never a branch, key prefix, or all-ref delete. GitHub does not offer
an atomic check-and-delete across PR and cache APIs, so recheck immediately
before each DELETE. Reopened or changed entries are skipped; API errors stop
further deletions, and the JSON identifies the IDs already deleted. Each
listing must have a stable total across pages and match its distinct row
count; truncated, duplicate, or malformed responses also stop deletions. A cache
that a still-finishing workflow creates later is handled on a subsequent
maintenance pass.

The tool ignores all branch refs, including `main`, `deck/workflow`, and
missing branches (absence alone does not establish an intended deletion).
Open PRs, unrelated cache keys, artifacts, and branch data are out of scope.
No Actions workflow lives on the upstream-mirroring default branch for this
cleanup, and no privileged PR event runs fork code.

Offline test: `python3 -B tools/ci/test_qt_cache_prune.py`.
