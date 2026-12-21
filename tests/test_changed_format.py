"""Run the changed-line gate on a disposable Git history with real clang-format."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


root = Path(__file__).resolve().parents[1]
checker = root / "tools/check-changed-format.py"
with tempfile.TemporaryDirectory() as tmp:
    repo = Path(tmp)
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, env=env)

    def commit():
        git("add", ".")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")

    def check(code, lines=None, *args, **extra):
        result = subprocess.run([sys.executable, checker, *(args or ("HEAD^",))], cwd=repo, env={**env, **extra},
                                capture_output=True, text=True)
        assert result.returncode == code, (result.returncode, result.stdout, result.stderr)
        output = json.loads(result.stdout)
        if not args and code != 2:
            assert output["mode"] == "ordinary" and output["exempt_lines"] == 0, output
        if lines is not None:
            assert output["unformatted"] == lines, output
        return output

    git("init", "-q")
    (repo / "source").mkdir()
    style = repo / "source/.clang-format"
    style.write_bytes((root / "source/.clang-format").read_bytes())
    # No nearest-file style lookup: this would reject the WebKit brace placement.
    (repo / ".clang-format").write_text("BasedOnStyle: LLVM\n")
    old = repo / "source/legacy.c"
    old.write_text("int   foo  (  int legacy,\n    int before);\nint   untouched=42;\n")
    removed = repo / "gone.c"
    removed.write_text("int   stale=1;\n")
    commit()

    new = repo / "source/renamed [1].c"
    old.rename(new)
    new.write_text(new.read_text().replace("before", "after"))
    removed.unlink()
    other = repo / "fixture.inc"
    other.write_text("void f()\n{\n    int n = 1;\n}\n")
    commit()
    assert check(0, {})["checked_lines"] == 5

    new.write_text(new.read_text().replace("int after", "int   bad"))
    other.write_text("void f()\n{\n  int n = 1;\n}\n")
    header = repo / "extra.hpp"
    header.write_text("// café\nint x=1;\n")
    commit()
    # Read committed blobs even when the working tree has different contents.
    header.write_text("// café\nint x = 1;\n")
    before = git("status", "--porcelain")
    check(1, {"source/renamed [1].c": [2], "fixture.inc": [3], "extra.hpp": [2]})
    check(2, CLANG_FORMAT=str(repo / "missing-formatter"))
    assert git("status", "--porcelain") == before and "x = 1" in header.read_text()
    commit()
    check(0, {})

    other.write_text("void f()\n{\n}\n")
    commit()
    assert check(0, {})["checked_lines"] == 0
    # Two independent hunks in the same file, with an inherited bad line between.
    new.write_text("int foo(int legacy,\n    int after);\nint   untouched=42;\nint    tail=0;\n")
    commit()
    check(1, {"source/renamed [1].c": [4]})
    style.write_text("NotAFormatOption: true\n")
    new.write_text(new.read_text().replace("tail=0", "tail=1"))
    commit()
    check(2)
    print("PASS: inherited context, rename, added file, indentation, deletion, multiple hunks and tool errors")

    # Assemble real commit graphs without depending on the installed merge
    # strategy. The two parents can disagree on conflict.c; the tree is the
    # candidate resolution, just as on a PR head or its GitHub merge commit.
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    style.write_bytes((root / "source/.clang-format").read_bytes())
    ref = "refs/i4/upstream-main"
    bad = "int   upstream=1;\n"
    anchors = "int a;\nint b;\nint c;\n"
    source = "source/sync [1].c"
    conflict = "conflict.c"
    extra = "extra.c"

    def revision(*parents, body=anchors, setting="initial", copy=""):
        (repo / source).write_text(body)
        (repo / conflict).write_text(f"int {setting};\n")
        (repo / extra).write_text(copy)
        git("add", ".")
        tree = git("write-tree").decode().strip()
        links = [arg for parent in parents for arg in ("-p", parent)]
        return git("commit-tree", tree, *links, "-m", "graph fixture").decode().strip()

    start = revision()
    base = revision(start, setting="fork")
    upstream = revision(start, body=bad + anchors)
    git("update-ref", ref, upstream)
    clean = revision(base, upstream, body=bad + anchors, setting="fork")
    after = revision(clean, body=bad + anchors, setting="fork", copy="int n = 2;\n")

    def sync(head, lines, count=None, *, target=base, expected=upstream):
        out = check(int(bool(lines)), lines, target, head, "--upstream", ref)
        assert out["mode"] == "sync" and out["upstream_base"] == expected, out
        if count is not None:
            assert out["checked_lines"] == count and out["exempt_lines"] == 1, out
        return out

    sync(clean, {}, 0)
    sync(after, {}, 1)
    push = revision(base, after, body=bad + anchors, setting="fork", copy="int n = 2;\n")
    sync(push, {}, 1)
    # Fetch failure: omit the flag even if the private ref is left over.
    out = check(1, {source: [1]}, base, clean)
    assert out["mode"] == "ordinary" and out["upstream_base"] is None and not out["exempt_lines"]
    # A normal PR once upstream is already in the target.
    ordinary = revision(push, body=bad + anchors, setting="fork", copy=bad)
    out = check(1, {extra: [1]}, push, ordinary, "--upstream", ref)
    assert out["mode"] == "ordinary" and out["upstream_base"] == upstream and not out["exempt_lines"]

    # Non-conflicting merge edits, follow-ups, cross-path copies, same-file
    # duplicate and move, and even a whitespace-only upstream alteration.
    def merged(body, *parents, copy=""):
        return revision(*(parents or (base, upstream)), body=body, setting="fork", copy=copy)

    sync(merged(bad + anchors + "int n=2;\n"), {source: [5]}, 1)
    sync(merged(bad + anchors, clean, copy="int n=2;\n"), {extra: [1]}, 1)
    sync(merged(bad + anchors, copy=bad), {extra: [1]}, 1)
    sync(merged(bad + anchors + bad), {source: [5]}, 1)
    sync(merged(anchors + bad), {source: [4]})
    sync(merged(bad.replace("   ", "  ") + anchors), {source: [1]})
    # Two equal-length alignments of a move must not hide a new violation.
    sync(merged("int a;\n" + bad + "int b;\nint c;\n"), {source: [2]})
    # Two parents can align different copies, leaving an empty intersection.
    opposite = revision(start, body=anchors + bad, setting="fork")
    sync(merged(bad + anchors + bad, opposite, upstream), {source: [1]}, target=opposite)
    # Same blob moved to a new path is not a same-path exemption.
    sync(merged("", copy=bad + anchors), {extra: [1]})

    foreign = revision(start, body=bad + anchors, copy="int other;\n")
    for head in (merged(bad + anchors, base, foreign), merged(bad + anchors, base)):
        out = check(1, {source: [1]}, base, head, "--upstream", ref)
        assert out["mode"] == "ordinary" and out["exempt_lines"] == 0, out
    modified = revision(upstream, body=bad + anchors, copy=bad)
    sync(merged(bad + anchors, base, modified, copy=bad), {extra: [1]}, 1)

    divergent = revision(upstream, body=bad + anchors, setting="upstream")
    git("update-ref", ref, divergent)
    sync(after, {}, 1)  # upstream main advanced, but U is still the synced revision
    resolved = revision(base, divergent, body=bad + anchors, setting="resolved")
    sync(resolved, {}, 1, expected=divergent)
    broken = revision(base, divergent, body=bad + anchors, setting="  broken")
    sync(broken, {conflict: [1]}, 1, expected=divergent)
    # Git aligns the longer moved block as unchanged and marks the shorter
    # anchor as an insertion. Both moved upstream lines still need checking.
    block = bad + "int   second=2;\n"
    moved = revision(start, body="int a;\n" + block + "int b;\nint c;\n")
    git("update-ref", ref, moved)
    sync(merged(block + anchors, base, moved), {source: [1, 2]}, expected=moved)
    # Repeated anchors must be tracked by occurrence, not by their text's
    # full-file first/last positions. Keep the 2 bad lines after the first
    # tick for the clean control, then move them past the second tick.
    begin = "void f()\n{\n"
    tick = "    tick();\n"
    end = "}\n"
    repeat_start = revision(body=begin + tick * 3 + end)
    repeat_base = revision(repeat_start, body=begin + tick * 3 + end, setting="fork")
    for block in ("    n  = 2;\n" * 2, "    n  = 2;\n    total  += 1;\n"):
        upstream_body = begin + tick + block + tick * 2 + end
        repeat_upstream = revision(repeat_start, body=upstream_body)
        git("update-ref", ref, repeat_upstream)
        unchanged = merged(upstream_body, repeat_base, repeat_upstream)
        out = sync(unchanged, {}, target=repeat_base, expected=repeat_upstream)
        assert out["checked_lines"] == 0 and out["exempt_lines"] == 2, out
        moved_body = begin + tick * 2 + block + tick + end
        moved_block = merged(moved_body, repeat_base, repeat_upstream)
        out = sync(moved_block, {source: [5, 6]}, target=repeat_base, expected=repeat_upstream)
        assert out["checked_lines"] == 2 and out["exempt_lines"] == 0, out

        # A new tick alone shifts coordinates but does not move the block.
        # With one more occurrence, shifting across two ticks still crosses
        # at least one inherited occurrence, so formatting must fail.
        append_tick = merged(begin + tick + block + tick * 3 + end, repeat_base, repeat_upstream)
        out = sync(append_tick, {}, target=repeat_base, expected=repeat_upstream)
        assert out["checked_lines"] == 1 and out["exempt_lines"] == 2, out
        unequal_move = merged(begin + tick * 3 + block + tick + end, repeat_base, repeat_upstream)
        sync(unequal_move, {source: [6, 7]}, target=repeat_base, expected=repeat_upstream)
    # An occurrence after a stable anchor cannot account for a missing
    # occurrence before it. The restored trailing tick must not hide a move.
    block = "    n  = 2;\n    total  += 1;\n"
    for tail in ("    tail();\n", "    tail();\n" * 2):
        before = revision(body=begin + tick * 3 + tail + end)
        with_tick = revision(before, body=begin + tick * 3 + tail + tick + end, setting="fork")
        lit = revision(before, body=begin + tick + block + tick * 2 + tail + end)
        git("update-ref", ref, lit)
        clean_tail = merged(begin + tick + block + tick * 2 + tail + tick + end, with_tick, lit)
        out = sync(clean_tail, {}, target=with_tick, expected=lit)
        assert out["checked_lines"] == 0 and out["exempt_lines"] == 2, out
        moved_tail = merged(begin + tick * 2 + block + tick + tail + tick + end, with_tick, lit)
        out = sync(moved_tail, {source: [5, 6]}, target=with_tick, expected=lit)
        assert out["checked_lines"] == 2 and out["exempt_lines"] == 0, out

    # Without a common anchor distinguishing two possible source positions,
    # do not exempt the copy Git picks when the other copy was deleted.
    duplicate = revision(start, body=bad * 2 + anchors)
    git("update-ref", ref, duplicate)
    ambiguous_copy = merged(bad + anchors, base, duplicate)
    sync(ambiguous_copy, {source: [1]}, expected=duplicate)
    # Unrelated upstream: no exemption, even for an identical blob.
    git("update-ref", ref, revision(body=bad + anchors, setting="unrelated"))
    out = check(1, {source: [1]}, base, clean, "--upstream", ref)
    assert out["mode"] == "ordinary" and out["upstream_base"] is None, out
    # Crisscross common history already in the target: check every changed
    # line, even when it is identical to an upstream blob.
    left = revision(start, setting="left")
    right = revision(start, setting="right")
    target = revision(left, right, setting="target")
    git("update-ref", ref, revision(right, left, body=bad + anchors))
    clean_feature = revision(target, setting="target", copy="int n = 2;\n")
    bad_feature = revision(target, setting="target", body=bad + anchors)
    for code, lines, head in [(0, {}, clean_feature), (1, {source: [1]}, bad_feature)]:
        out = check(code, lines, target, head, "--upstream", ref)
        assert out["mode"] == "ordinary" and out["upstream_base"] is None, out
        assert out["checked_lines"] == 1 and out["exempt_lines"] == 0, out
    # Cross merges introducing new common history: fail closed on ambiguity.
    git("update-ref", ref, revision(divergent, base))
    err = check(2, None, base, resolved, "--upstream", ref)
    assert "unique upstream merge base" in err["error"], err
    print("PASS: sync PR/push, ordinary fallback, resolutions, copies, moves, foreign and ambiguous histories")
