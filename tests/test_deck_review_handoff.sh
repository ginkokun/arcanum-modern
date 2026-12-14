#!/usr/bin/env bash
# Test the local Deck tooling without agents, containers, network, or game assets.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export ARD_ROOT=$tmp ARD_REPO=$tmp/src ARD_WT=$tmp/wt ARD_CONFIG=$tmp/no-config
export ARD_STATE=$tmp/state ARD_GAME=$tmp/player ARD_TEST_ROOT=$tmp/test
export ARD_MIN_FREE_HOME_GB=0 ARD_MIN_FREE_TEST_GB=0
mkdir -p "$ARD_STATE" "$ARD_GAME" "$tmp/bin"
touch "$ARD_GAME/arcanum1.dat"  # Empty synthetic marker; no data is opened.
git init -q "$ARD_REPO"
git -C "$ARD_REPO" config user.name test
git -C "$ARD_REPO" config user.email test@example.invalid
git -C "$ARD_REPO" remote add upstream https://example.invalid/no-fetch
git -C "$ARD_REPO" commit -qm base --allow-empty
base=$(git -C "$ARD_REPO" rev-parse HEAD)
printf 'ordinary content\n' > "$ARD_REPO/change"
git -C "$ARD_REPO" add change
git -C "$ARD_REPO" commit -qm change
head=$(git -C "$ARD_REPO" rev-parse HEAD)
cat > "$tmp/bin/podman" <<'STUB'
#!/usr/bin/env bash
[[ "$1 $2" == 'image exists' ]]
STUB
for tool in bash git podman date cut head uname findmnt grep dirname df awk flock; do
    [[ "$tool" == podman ]] || ln -s "$(command -v "$tool")" "$tmp/bin/$tool"
done
chmod +x "$tmp/bin/podman"
PATH="$tmp/bin" /bin/bash tools/deck/ard preflight > "$tmp/preflight"
grep -Eq 'warn +Codex CLI \(optional reserve\)' "$tmp/preflight"
mv -- "$ARD_GAME/arcanum1.dat" "$tmp/missing"
if PATH="$tmp/bin" /bin/bash tools/deck/ard preflight > "$tmp/fail"; then exit 1; fi
grep -Eq 'FAIL +player game copy readable' "$tmp/fail"

cat > "$tmp/bin/codex" <<'STUB'
#!/usr/bin/env bash
touch "$ARD_ROOT/unexpected-agent-run"
exit 3
STUB
chmod +x "$tmp/bin/codex"
export PATH="$tmp/bin:$PATH"
out=$(tools/deck/ard review "$ARD_REPO" "$base")
[[ "$out" == "{\"review_status\":\"pending\",\"base_sha\":\"$base\",\"head_sha\":\"$head\",\"merge_base_sha\":\"$base\"}" ]]
[[ ! -e "$ARD_ROOT/unexpected-agent-run" ]]
if tools/deck/ard review "$ARD_REPO" --all >"$tmp/bad" 2>&1; then exit 1; fi
grep -q 'unknown base' "$tmp/bad"
touch "$ARD_REPO/untracked"
if tools/deck/ard review "$ARD_REPO" "$base" >"$tmp/bad" 2>&1; then exit 1; fi
grep -q 'clean worktree' "$tmp/bad"
rm -- "$ARD_REPO/untracked"
printf 'trailing space \n' > "$ARD_REPO/change"
git -C "$ARD_REPO" commit -qam 'whitespace'
if tools/deck/ard review "$ARD_REPO" "$base" >"$tmp/bad" 2>&1; then exit 1; fi
grep -q 'diff check failed' "$tmp/bad"
[[ ! -e "$ARD_ROOT/unexpected-agent-run" ]]
