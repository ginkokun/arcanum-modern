# Steam Deck scheduler diagnostic

Use this procedure for a single Classic stationary-dialogue window when the existing benchmark shows long `SDL_RenderPresent` calls. The diagnostic separates time on CPU, time runnable on a run queue and time blocked before a scheduler wakeup. Keep historical A/A results separate. A new measurement cannot establish the cause of an earlier spike.

## One-time access setup

The ordinary Deck session could record its own user-space task clock, but both the tracefs event descriptors and the kernel's tracepoint recording interface denied access to scheduler events. On the tested SteamOS configuration, `perf_event_paranoid` was 2 and tracefs event IDs were readable only by root. The [Linux perf security documentation](https://docs.kernel.org/admin-guide/perf-security.html) describes the kernel permission check. Keep these system settings in place.

Only a dedicated, reviewed recorder runs as root. The owner installs it once and enters the password in the terminal. The test runner, observer, Podman container and game run as `deck`. The recorder and its policy are local system files. This document does not supply an executable to install as root.

The recorder installed for MRV-736 has the following contract.

- Install the reviewed executable as root-owned, mode `0755`, at `/var/lib/mrv736-scheduler/record` in a root-owned directory whose contents `deck` cannot change.
- Accept zero command-line arguments and either the literal `probe` or one decimal game TID from standard input. Check the caller UID, game UID, thread-group leader and SHA-256 of its executable. Reject unknown binaries. The MRV-736 diagnostic binary SHA-256 was `5b9f9f75b0b88a82856bd0d4911d9c81ecf0c396c98b9e8f515c63e938c8aa55`. A new binary needs an administrator to review and update the allowlist.
- Use the system `perf` executable, fixed events, a fixed timeout of 112 seconds and a clean environment. Capture `sched_switch` across CPUs with `prev_pid == TID || next_pid == TID`, and `sched_wakeup` with `pid == TID`. Obtain acknowledgment that both tracepoints are enabled before starting the game window.
- Keep raw perf data in a root-only temporary directory and remove it when finished. Export only the selected thread's numeric timestamp, CPU, switch direction or wakeup and outgoing scheduler state, plus recording status and loss count. A concurrent capture is rejected.

Install the following rule in `/etc/sudoers.d/zz-mrv736-scheduler`, owned by root with mode `0440`. Use `visudo` to validate the rule before enabling it.

```sudoers
deck ALL=(root) NOSETENV: NOPASSWD: /var/lib/mrv736-scheduler/record ""
```

For a fresh install, set `kit` to the directory containing the reviewed `record` executable and the `mrv736-scheduler.sudoers` file with the rule above. Run these once as the Deck owner. The staged policy name contains a period so sudo does not load it before validation.

```sh
sudo -v
sudo -n install -d -o root -g root -m 0755 /var/lib/mrv736-scheduler
sudo -n install -o root -g root -m 0755 "$kit/record" /var/lib/mrv736-scheduler/record
sudo -n install -o root -g root -m 0440 "$kit/mrv736-scheduler.sudoers" /etc/sudoers.d/zz-mrv736-scheduler.pending
sudo -n visudo -c -f /etc/sudoers.d/zz-mrv736-scheduler.pending
sudo -n mv -T -- /etc/sudoers.d/zz-mrv736-scheduler.pending /etc/sudoers.d/zz-mrv736-scheduler
sudo -n visudo -c
```

The empty argument string limits the grant to the helper invoked without command-line arguments. The helper validates the input on stdin separately. The `zz-` prefix matters on this SteamOS installation. The first file was named `mrv736-scheduler`, so the later `wheel` rule took precedence and the command still required a password. `sudo -n -ll` showed both matches. The owner renamed only this drop-in to put it after `wheel`. Sudo reads included files in lexical order and the last matching policy applies. [Sudoers manual](https://github.com/sudo-project/sudo/blob/main/docs/sudoers.man.in)

For an existing installation with the earlier filename, the owner can apply the same correction once.

```sh
sudo mv -- /etc/sudoers.d/mrv736-scheduler /etc/sudoers.d/zz-mrv736-scheduler
sudo visudo -c
```

Verify the new rule without relying on cached authentication. The probe records scheduler events for the helper's own short-lived test activity. Require a `complete` record with a zero loss count and observed switches and wakeups. If it asks for a password or fails to open either event, stop before launching the game.

```sh
printf 'probe\n' | sudo -k -n /var/lib/mrv736-scheduler/record
```

To remove the grant, the owner removes the drop-in and revalidates sudoers. Remove the helper separately after active captures finish.

```sh
sudo rm -- /etc/sudoers.d/zz-mrv736-scheduler
sudo visudo -c
```

## Automatic capture

The local runner uses `retry_setup.py` to create a fresh private directory and fresh working copy of the derived test save for each setup attempt. Setup can retry before requesting a scheduler capture. Once capture has started, failure stops the run. On a Deck with the local kit and calibration installed, launch `bash "$kit/run.sh"` as `deck`. The local runner and calibration files are provisioned separately from this repository.

1. Check the diagnostic binary hash, the comparator revision and the derived test save manifest. Repeat the probe above as an unprivileged user. Confirm AC, KDE/Xwayland, external 3440×1440 at 59.97 Hz and logical 1720×720. Use the same private scene, dialogue line, camera, cursor and settings as the previous diagnostic.
2. Launch Classic in the disposable overlay. Open the dialogue and verify the start state. Resolve the isolated game's container PID to a host TID with `podman top`. Confirm that it is the game's main thread and shares the host time namespace. The main gameplay present path is called on that thread.
3. Send that TID to the root-owned helper. Wait for its readiness record. Keep the scene stable for 30 seconds, then record the two observed cues 60 seconds apart with `compare.py record`. Close the game normally to seal the v2 trace and run `compare.py preflight` against the original route.
4. Remove the overlay and compare the isolated test install and derived save hashes to their baselines. Keep the raw traces, save files, calibration and screenshots private. Share only aggregate evidence and hashes.

## Clock and accounting checks

The diagnostic binary was built from `b1b75c4f7d26c9b687de3d47d10c59eeef895cfe` with wall time and thread CPU time around each present. Use the benchmark comparator from `b083cf2f917c1620f93f1dde60afcf2053007cc2`. Perf uses `CLOCK_MONOTONIC_RAW`, which is also the clock used by this Linux SDL build. The observer reads SDL's `tick_start` from its own game child after validating the symbol offset for that binary. Add the epoch to each SDL `entry_ns` and return timestamp. Compare the conversion to the independent v2 `sync_sdl` / `sync_mono` pair and a bracketed RAW-to-MONOTONIC sample taken near startup. The runner refuses a bridge disagreement above 1 ms. Record the observed residual and bracket width.

Use consecutive main returns for the frame interval and the later row's present entry and return for the time breakdown. Across all CPUs, switch-in begins CPU time. A runnable switch-out starts run-queue time. A sleeping switch-out starts blocked time, and wakeup ends that time and begins run-queue time. Match present IDs and check that the parts sum to the present wall time. Compare scheduler running time to the independent CPU clock. Missing transitions, incomplete coverage, unexplained clock differences or reported losses stay unknown. The local analyzer treats a CPU-time disagreement above 0.25 ms as unresolved.

Compare each main interval at or above 34 ms with ordinary intervals below the window's p95. Report how many were dominated by extra on-CPU, runnable or blocked time, plus mixed or unknown cases. Include the longest interval and the recorder's loss count. A clean window with no recurring long interval is inconclusive. Blocked time alone gives no attribution to SDL, Xwayland or the GPU.
