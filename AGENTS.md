# Repository Guidelines

## Scope

Read the [engineering manifesto](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/sources/research/MANIFESTO.md)
before planning, implementing or reviewing. Read the [current owner decisions](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/decisions.md) and [Roles from 2026-12-14](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/engineering.md#roles-from-2026-12-14).
They supersede conflicting historical [CONTEXT.md](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/sources/research/CONTEXT.md) and older prompts. Approved ADRs and the current plan govern scope; the [roadmap](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/sources/ROADMAP.md)
is not a live task queue. Prefer the smallest reversible change. Preserve Renaissance
gameplay, saves, input, timing and the required Classic reference. Escalate material
scope, architecture, cost or rights decisions to Ilya before proceeding.

For artwork, asset restoration, visual themes, lighting, atmosphere, animation and
artistic review, follow the [creative canon and art direction](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/sources/research/CREATIVE-CANON.md).
Use approved references and keep HD restoration separate from optional HD+ artwork;
this guidance does not authorize gameplay changes, asset publication or new scope.

Work in `ginkokun/arcanum-modern`, PRs to `deck/workflow` only. Verify the actual
remote before pushing. Treat `adraenor/arcanum-modern` as fetch-only. No upstream
PR, paid compute, system change or publication is authorized by this guide.

Never write to the player's installation, saves, protected paths or faulty SD card.
Use isolated copies for tests and only authorized inputs. The local `game/` is a
working copy, not a source of assets for Git.

## Git commit identity

For new Arcanum commits made on Ilya’s behalf (including branches prepared for upstream), use `ginkokun <290965345+ginkokun@users.noreply.github.com>` for both Git author and committer. Put that exact identity and the verification requirement in every handoff message to an agent that may commit. Set it in the repository, not in global Git config. Preserve existing published commits and other contributors’ authorship.

## Source Organization

Engine and Renaissance modules are versioned directly in `source/`. UI code
lives in `source/src/ui/`, gameplay code in `source/src/game/`, and platform
support in `source/first_party/`. Preserve the authorship, revision reference
and license notices documented in `source/README.md`.
`game/modern-ui/` contains the mod's fonts, background, and local preferences.

## Development and Verification

Include every new test in CI when preparing or merging a pull request.
Use the engine regression workflow for standalone engine tests and the
appropriate platform or packaging job for tests with specific requirements.

For each newly reported bug whose existing diagnostics do not explain the failure,
add focused persistent logging as part of the investigation or fix. Record useful
context, timing and outcomes; bound log growth and exclude personal save contents.
Test the logging and do not present an unconfirmed cause as established.
For save failures and crash reports, read `docs/save-diagnostics.md` first. It
documents log locations, fields, rotation, limitations and isolated verification.

Edit engine files directly and use `./build.sh` to compile and install the
executable atomically into the repository-local `game/` directory. Compilation
uses the checked-in source; no separate Arcanum CE checkout is required.

Run `python3 tests/test_keyboard_capture.py` for input routing changes. Test live
menu transitions on an isolated game copy. Include physical key holds and delayed
releases when checking keyboard behavior; instantaneous synthetic taps can hide
event-order bugs. Identify the test process and window before automating input.

## Agent-first Tooling

- Provide a documented CLI for each supported workflow. For services called by agents, provide a documented API or MCP tool. No workflow should depend on clicking through a GUI.
- Define predictable inputs and machine-readable output, and use exit codes or structured errors that explain what failed and how to proceed.
- Verify the documented entry point as an agent would run it, without interactive prompts, and specify how to verify the result. Call out genuinely human-only acceptance steps separately.

## Mandatory LLM Wiki knowledge lifecycle

The [Arcanum LLM Wiki](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/index.md) is the single internal knowledge entry point. All agents and subagents must read its index, relevant topics, [operating contract](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/SCHEMA.md) and authoritative evidence before substantive work. Use the Wiki in research `main`; use exact revisions when citing evidence.

Register and synthesize every durable research result, architecture proposal/decision, completed implementation, review, negative finding, experiment, defect, test, device verification, acceptance, operational procedure and lesson learned through the wiki. Do not leave lasting information solely in a chat, PR, task comment or local report. Submit a reviewable research-repo wiki update with exact source/PR/test/MRV IDs, affected pages, log and lint results before handoff. If no durable knowledge changed, state why. If access or review blocks the update, provide a precise ingest packet to the coordinator and track documentation pending on the associated Marvin card. Documentation is complete only after merge and readback.

Marvin remains the live task and acceptance authority. Code, approved ADRs/specs and exact test evidence retain their own authority; the wiki is the single maintained synthesis and navigation layer, not a duplicate backlog. Required code-adjacent build/user docs remain with code; link them. Do not delete original material until a lossless, versioned migration is verified, all live references and consumers are checked, and redundant copies can safely be removed. A summary is not a substitute for original evidence. No new release, task gate, paid work or scope authority is implied. Use independent review and authorized merge as elsewhere in this guide.

## Git and Documentation

Track code, tests, scripts, docs and cleared interface resources only. Keep protected
originals and derivatives, archives, binaries, saves, captures, logs, credentials
and personal settings out of Git. Inspect the exact staged list before any
commit. Do not commit unless requested.

Release preparation below applies only to a separately approved release. Batch
changes, validate locally and verify distribution rights before release preflight.
Neither a merge nor a green check authorizes tagging, publishing or live deployment.

All agents and subagents must be CONCISE and precise in responses and documentation.
Include only useful information. Omit development anecdotes, conversation history,
and repetition. Discussions between commits do not automatically belong in docs
or release notes; include only information with lasting value for readers.

Edit the main README carefully: it is a user and contributor guide, not a changelog.
Keep it focused on installation,
features, controls, configuration, build instructions, and limitations. Do not add
chronological progress reports, descriptions of our own bug fixes, or manual test
diaries. Report task-specific changes and test results in the handoff and ingest durable knowledge through the LLM Wiki.

## Release Preparation

- Run `.github/workflows/release.yml` with `workflow_dispatch` on the candidate
  branch before tagging. Record the candidate commit and wait for Linux, macOS,
  Windows, Windows installation, WorldED and Script Editor checks to pass. The
  dispatch run builds validation packages without publishing a release.
- A Windows build or portable Python test is not proof of macOS compatibility.
  Validate the actual packaged launcher, movie decoder and native helpers on
  their target OS. Keep installer install/reinstall/uninstall tests on disposable
  CI runners; never bypass their runner guard on a personal game installation.
- Inspect the actual uploaded artifact layout when paths change. Multiple upload
  directories retain paths relative to their common ancestor. Consumers must use
  those paths, not assumed basenames.
- Finalize macOS `Info.plist`, including the launcher entry point, before signing
  the engine. Sign nested code first and the outer app last, then require
  `codesign --verify --strict --deep` and packaged runtime checks to pass.
- Keep dependency downloads pinned by SHA-256. Use bounded fallback attempts and
  timeouts, verify before caching, and remove partial files on failure. Never
  bypass TLS or checksums to get a release through. Test recovery and rejection
  of corrupted downloads without relying on the live network.
- Classify failures from their logs before retrying. Retry failed jobs for a
  transient outage; repeated failures require investigating the download or build
  path. Do not restart successful jobs or move the tag merely to retry a network
  failure. Use the existing GitHub connector and normal authenticated Git flow;
  do not extract stored credentials to initialize another tool.
- Tag the validated commit only after preflight is green. Any code change needs
  appropriate revalidation. Never move a published tag or replace its assets;
  post-release documentation updates belong in a separate commit.
- Before publishing, verify all five runtime packages, the three optional
  `ArcanumModern-dependency-sources-*.zip` assets, and `SHA256SUMS.txt`,
  matching tag/manifest revisions, and checksums of the final files. Confirm the
  public release and latest-release endpoint afterwards. Report exactly which
  tests ran and where; do not promise that passing tests proves absence of bugs.
- Keep dependency sources and build scripts out of runtime ZIPs and installers.
  Publish matching FFmpeg/7-Zip sources separately with the same GitHub release;
  preserve licenses and versioned source links in runtime packages. Verify source
  hashes and the presence of all optional source assets before publishing. Do not
  expand source trees into a game installation or a Nexus runtime download.
- For Nexus distribution, provide the exact verified installer or runtime ZIP.
  Check current Nexus requirements; antivirus quarantine requires investigation,
  not speculative repacking. Keep release
  highlights focused on user features; put build incident details in the requested
  report and these contributor instructions.

## Localization

Whenever player-facing text is added or changed, update the corresponding
translations in every existing language pack repository as part of the same
task. Check the launcher catalogue and the pack repositories, including text
with built-in fallbacks. Push directly to repositories owned by the project
owner. For third-party repositories, submit a pull request instead. Validate
each affected pack and report any outstanding pull requests.

Reuse the installed game's MES entries and engine text accessors for labels,
descriptions and feedback. Do not hardcode translated copies or track extracted
game text. Keep encoding conversion at the presentation boundary and check long
translations, accented names and scrollable descriptions.

## Interface Integration

When adding a command or preference, place it in the existing list or group for
that type of control, alongside related commands. Follow the existing ordering,
layout and interaction patterns instead of adding a separate special-purpose row.
Before declaring UI work complete, inspect the full rendered screen, including
pagination and footer controls, against the user's request.

## Steam Deck Agent Workflow

Follow the [PR and handoff checklist](docs/deck-workflow.md#pr-and-handoff) in
cloud and local work. Check Marvin, open PRs and active branches first. Use one
branch and isolated worktree per task. Follow [Roles from 2026-12-14](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/engineering.md#roles-from-2026-12-14): Holly
coordinates and checks Done when, Claude CLI takes the critical path and Deck
checks, cloud agents take independent parallel work, and Codex CLI on the Deck
is reserve for prepared commands only. An independent reviewer must be a cloud
agent who did not author the change. Every engine PR is reviewed against the
[extension-point rules](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/implementation-plan.md#extension-points-to-keep-open-now); name the rule in any finding. Workers never merge.
Require approval of the exact revision and relevant green CI before an
authorized merge. Holly does not change plan order or accept work; Ilya accepts.
Development Deck checks may use a named unmerged SHA; acceptance checks use a
merged SHA. Ingest the numerical Deck report through a research PR before any
cleanup. Keep engineering, physical verification and owner acceptance separate.

On Deck, follow the [local loop](docs/deck-workflow.md#task-loop). Use `ard` on
the isolated test install only, honor `ARD_PROTECTED` and check `ard preflight`
before long runs. One heavy job at a time. Never use `sudo`, disable SteamOS
read-only mode, bypass a guard or change credentials. Machine paths stay in
`~/.config/arcanum-dev/env`. Stop if the task forbids reads required by a step.
