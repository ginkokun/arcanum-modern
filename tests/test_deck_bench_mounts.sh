#!/usr/bin/env bash
# Assert the Podman boundary for both Deck layouts without starting a container.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export ARD_ROOT=$tmp ARD_REPO=$tmp/src ARD_WT=$tmp/wt ARD_CONFIG=$tmp/no-config
export ARD_MIN_FREE_HOME_GB=0 ARD_BACKUPS=$tmp/backups ARD_STATE=$tmp/state
export ARD_GAME=$tmp/player ARD_TEST_ROOT=$tmp/test ARD_PROTECTED=$tmp/protected
mkdir -p "$ARD_BACKUPS"
echo dummy > "$ARD_BACKUPS/saves-player-test.tar.gz"
export PATH="$tmp:$PATH"
cat > "$tmp/podman" <<'STUB'
#!/usr/bin/env bash
[[ $1 == image ]] && exit 0
printf '%s\n' "$@" > "$ARD_ROOT/args"
STUB
chmod +x "$tmp/podman"
git init -q "$ARD_REPO"
git -C "$ARD_REPO" -c user.name=test -c user.email=test@example.invalid commit -qm init --allow-empty
git -C "$ARD_REPO" worktree add -q --detach "$ARD_WT/check"
for wt in "$ARD_REPO" "$ARD_WT/check"; do
    tools/deck/ard bench-package "$wt"
    {
        echo "$wt:$wt:ro"
        if [[ $wt != "$ARD_REPO" ]]; then echo "$ARD_REPO/.git:$ARD_REPO/.git:ro"; fi
        for path in "$wt"/build/{linux-x64-bench,launcher,uap-tools} "$wt/dist/bench"; do
            echo "$path:$path:rw"
        done
    } > "$tmp/expected"
    awk '$0=="-v" {getline; print}' "$tmp/args" | diff -u "$tmp/expected" -
    tools/deck/ard route-package "$wt"
    sed 's@/linux-x64-bench@/linux-x64-route@g; s@/dist/bench@/dist/route@g' "$tmp/expected" > "$tmp/route"
    awk '$0=="-v" {getline; print}' "$tmp/args" | diff -u "$tmp/route" -
    test "$(tail -1 "$tmp/args")" = route
    for var in ARD_BACKUPS ARD_GAME ARD_TEST_ROOT ARD_PROTECTED; do
        if env "$var=$wt/private" tools/deck/ard bench-package "$wt"; then exit 1; fi
    done
    mv "$wt/dist" "$wt/dist.orig"
    ln -s "$ARD_BACKUPS" "$wt/dist"
    if tools/deck/ard bench-package "$wt"; then exit 1; fi
done
