# HD-slice art palette callback boundary

HD/Classic palette adjustment in an ARC_HD_SLICE build calls the existing
registered provider exactly once through a synchronous callback boundary.
The HD stamp starts UNKNOWN before dispatch; after successful boundary return
ordinary palette results and tint classification are unchanged. The legacy
(non-slice) callback expression and implementation are not compiled through
the new guard. No new external provider identity, capability or ABI is added.

Entry checks run before mutable art-cache work: initialization, shutdown,
flush/mirroring, registration/refresh, cache lookup including hit metadata,
cache rasterization, fullness/load/unload/compaction, header load, dirty/cache
buffer destruction, and the outward art preparation/blit entries. Read-only
ID getters remain available to the built-in light provider. The provider
registered by light initialization uses those getters and scalar light state.
The callback guard and epoch are local to the calling thread. Only an
operation in the active synchronous palette callback chain is refused
under the guard code. Ordinary calls are not rejected for thread identity;
this is not a cache lock or a new main-thread policy. The existing engine
serializes art cache use; the Linux map, trace, movie, and save workers
are not art-cache clients in the reviewed source. The guard does not
establish or support arbitrary concurrent use of the existing cache.

A forbidden operation stops before mutation. The child does not write,
flush, allocate, call logging or perform app cleanup. POSIX uses `_exit`.
For Windows the helper uses self-`TerminateProcess` (with immediate CRT
exit only if that call returns); the HD slice itself currently builds
only on Linux. No Windows execution assertion is made.

The external collector must classify exit status 86
(`ART_PALETTE_EXIT_GUARD`, forbidden synchronous callback work) or 87
(`ART_PALETTE_EXIT_EPOCH`, invalid/inconsistent epoch) as a failed run.
It may discard only its own unpublished census output, if any. This
change does not introduce or change a collector or launcher. No function
name, stderr receipt, or Classic fallback is expected from the child.
The epoch is secondary to the entry guard, not a way to make formerly
concurrent art-cache use safe.

Standalone authored canary: `python3 -B tests/hd_slice/test_art_palette_guard.py`.
It links neither TIG nor SDL and exercises a benign dummy callback plus
invented active/differing-epoch/saturated states in independent subprocesses,
including a full blocking stderr pipe for guard and epoch exit cases. A
dummy independent thread proves guard state is not inherited by a separate
ordinary call chain; neither thread uses the engine cache.
No real cache operation, native engine, game, or device is involved. It does
not verify the full C build, non-slice binary identity, production byte-identity,
or integration-level mutator coverage. Those require exact-head review and
supported benign build/tests; this change adds no census or launch permission.

## Palette ownership precondition

Palette callbacks are descriptor providers: they report whether an
adjustment applies and initialize its scalar descriptor fields. The art
code installs source/destination pointers only after the callback returns.
In the Legacy branch the pre-return descriptor is not initialized with
borrowed palette handles. In the HD ambient branch it is zero-initialized,
not populated with borrowed handles. Callbacks do not own any cache-issued
palette, may not retain borrowed pointers, and may not mutate or destroy
them through lower-level TIG palette APIs or direct memory. Do not route
cache-owned palette handles through a provider's separate state.

The current production provider `light.c:2027–2088` reads light state
and scalar art-ID fields and writes only the tint descriptor. It never
reads incoming palette pointers or reaches cache-owned palette storage.
The entry audit covers art-cache work reachable through the listed art
operations; it does not mediate arbitrary pointer writes or direct
`tig_palette_*` operations on a previously borrowed handle. The
precondition is an explicit ownership/lifetime contract, not a memory
sandbox or global palette mutation audit.
