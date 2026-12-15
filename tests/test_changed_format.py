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

    def check(code, lines=None, **extra):
        result = subprocess.run([sys.executable, checker, "HEAD^"], cwd=repo, env={**env, **extra},
                                capture_output=True, text=True)
        assert result.returncode == code, (result.returncode, result.stdout, result.stderr)
        output = json.loads(result.stdout)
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
