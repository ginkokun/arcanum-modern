#!/usr/bin/env bash
# Synthetic screens in invisible KWin displays. Never touches the real desktop, a game or a save.
# usage: run_isolated.sh ASSETS_DIR [LOCK_FILE]
set -u
here=$(cd "$(dirname "$0")" && pwd)
assets=$(realpath "$1")
if [ -n "${2:-}" ]; then exec 9<"$2"; flock -n 9 || { echo "SKIP: lock is taken"; exit 75; }; fi
if pgrep -x 'arcanum-modern|renaissance-lau' >/dev/null; then echo "SKIP: a game is running"; exit 75; fi
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY
one() {
    local run rc
    run=$(mktemp -d /dev/shm/edge-location.XXXXXX)
    XDG_RUNTIME_DIR=$run HOME=$run XDG_CONFIG_HOME=$run EDGE_LOCATION_ISOLATED=1 PYTHONDONTWRITEBYTECODE=1 \
        timeout -k 5 280 nice dbus-run-session -- kwin_wayland --virtual --xwayland --no-lockscreen --width 1600 --height 1000 \
        --socket edge --exit-with-session "bash -c 'python3 $here/check_isolated.py $assets $* >$run/out 2>$run/err; echo \$? >$run/rc'" >/dev/null 2>"$run/kwin"
    cat "$run/out"; rc=$(cat "$run/rc" 2>/dev/null || echo 1)
    [ "$rc" = 0 ] || { tail -n 5 "$run/err"; tail -n 5 "$run/kwin"; }
    rm -rf "$run"
    return "$rc"
}
if [ -n "${SCENARIOS:-}" ]; then one $SCENARIOS; exit; fi
one full & a=$!
one returning always_blank foreign frozen & b=$!
one back skipped only_combat only_no_hud & c=$!
one wrong_character_screen only_dialogue only_silent_dialogue & d=$!
status=0
for p in $a $b $c $d; do wait "$p" || status=1; done
[ $status = 0 ] && echo "ALL PASS" || echo "SOME FAILED"
exit $status
