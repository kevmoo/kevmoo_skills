# Backlog Triage Repo Profiles & Verification Ladders

Pluggable repository presets for `skills/backlog-triage`. Pick the profile
closest to your target repo when running `profile`, `hydrate`, and `SOLVE`.

## Governance Modes (Ring 3 vs. Ring 4A/4B)

| Ring / Repo Type                                                                                     | Solo-Safe Actions (With Human Approval in Stage 2)                                                                                                                                                                                                                                                       | Owner-Gated Actions (Never Unilateral)                                                                                                                                  |
| :--------------------------------------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Ring 3 — Maintained Dart Package** (for example `google/json_serializable.dart`, `dart-lang/core`) | Close `already_fixed`, `wai`, `question`, `needs_info`, `obsolete`; close bit-rotted PRs with fresh design checklists; open targeted fix PRs with regression tests.                                                                                                                                      | Breaking public API changes, major version bumps, or architectural rewrites.                                                                                            |
| **Ring 4A/4B — Shared Upstream Monorepo** (`dart-lang/sdk`, `flutter/flutter`)                       | Propose/apply missing routing/type/`triaged` labels, close unambiguously obsolete removed-feature issues (for example retired HTML renderer), flag verified duplicates, post diagnostic repros, link cross-repo issues, and flag stale multi-year or former-member assignees for unassignment/rerouting. | Closing feature/enhancement requests, reprioritizing `P0`/`P1`/`P2`, modifying actively assigned issues, or landing compiler/engine patches without owning-team review. |

## Profile 1: `dart-package` (`google/json_serializable.dart`, `dart-lang/core`)

- **Typical scale:** `50` to `250` open issues (fits in a single sweep after a
  15-issue pilot).
- **Default depth:** `auto` (escalates concrete bugs and `already_fixed` claims
  to `deep`; keeps `enhancement` / `question` / `open_pr` at `shallow` or
  `grounded`).
- **PR/CL source:** GitHub PRs (`gh pr list -R <repo> --state open`).
- **Verification ladder:**
  1. Tier 1 (`grounded`): pinned git worktree source + `git log -n 25`.
  2. Tier 2 (`deep`): disposable worktree under `<run-dir>/worktrees/wt-<slot>`
     with `dart pub get --offline` and `dart test --timeout 30s -r expanded`
     wrapped in `systemd-run --user --scope -p MemoryMax=4G -p MemorySwapMax=0`.
- **Safe concurrency:** `4` to `6` parallel workers.
- **Watch-outs:** check `surface_area_files` and `CHANGELOG.md` overlap before
  spawning parallel fix worktrees.

## Profile 2: `dart-sdk-wasm` (`dart-lang/sdk`, `area-dart2wasm`)

- **Typical scale:** `~130` open `area-dart2wasm` issues (`+130` unlabeled
  shadow issues mentioning `dart2wasm` without `area-dart2wasm`). Fits in one
  sweep after a 15-issue pilot.
- **Default depth:** `auto` (`shallow` for roadmap umbrellas, unlabeled
  detection, and obvious duplicates; `grounded` for compiler/WasmGC/spec design
  issues; `deep` for standalone codegen/runtime bugs reproducible via
  `dart compile wasm` + `d8`).
- **PR/CL source:** Gerrit (`dart-review.googlesource.com`), not GitHub PRs.
  Cross-check active CLs via Gerrit search or CLI (for example a saved
  `open_gerrit_cls.txt` snapshot) when investigating `open_pr` / in-flight
  fixes.
- **Verification ladder (cheap-first):**
  1. Tier 1 (`grounded`): sync the local `dart-lang/sdk` checkout (check `HEAD`
     staleness first) and inspect `pkg/dart2wasm/`, `sdk/lib/_internal/wasm/`,
     and `git log` (verify cited fixes with `git show <sha>`, and distinguish
     `dart2wasm` `<X0>` runtime type formatting from `dart:_rti` DDC/`dart2js`
     `<T1>` formatting to catch misrouted duplicates).
  2. Tier 2 (`deep`, fast path ~50% of bugs): compile a standalone repro Dart
     file in a temp dir using prebuilt `dart compile wasm` and run on bundled
     `d8` (`third_party/d8/linux/x64/d8`) + `wasm-tools validate` inside an `8G`
     to `12G` `systemd-run` cgroup (`MemorySwapMax=0` prevents compiler OOM bugs
     from starving the host).
  3. Tier 3 (`deep`, shortlisted only): full SDK source rebuilds or
     multi-browser WasmGC probes. Route issues requiring C++/SDK rebuilds or
     browser-only quirks into `grounded` with explicit `not_checked` notes
     rather than stalling the sweep.
- **Safe concurrency:** `2` to `3` compile/repro workers (`4` to `6` for
  `shallow`/`grounded` passes).
- **Mandatory protections:** classify high-vote trackers and umbrella (`☂️`)
  issues as `roadmap_umbrella` (exempt from staleness closure), and tag
  Flutter-coupled Wasm issues as `cross_repo_linked`.

## Profile 3: `flutter-web` (`flutter/flutter`, `platform-web` / `team-web`)

- **Typical scale:** `1,000+` open issues — **always slice in Phase 0** into
  `30` to `150` item batches before hydrating bodies:
  - `e: wasm` union `e: web_skwasm` (`~60` issues) -> `--depth auto`
  - Legacy HTML renderer ghosts
    (`--label platform-web --exclude-label "e: web_canvaskit"` with unioned
    `--query '"html renderer"'`, `--query '"web-renderer=html"'`, and
    `--query 'html in:title'`, `~80` issues) -> `--depth shallow` (high
    immediate obsolete-close yield)
  - Open `team-web` PRs (`~70` PRs) -> Stage 4 Community PR Gate
  - Operational queue (`team-web -label:triaged-web`, `P1`, `fyi-web`,
    `customer: web10`, `~50` to `60` issues) -> `--depth grounded`
  - Web accessibility (`platform-web` + `a: accessibility`, `~80` issues) ->
    `--depth auto` with Chrome CDP AXTree checks
- **PR/CL source:** GitHub PRs
  (`gh pr list -R flutter/flutter --label team-web`).
- **Verification ladder (cheap-first):**
  1. Tier 0 pre-flight: check `~/.dart_test.yaml` and local `flutter --version`
     so broken local configs fail loud instead of triggering silent workarounds.
     Fast-filter non-Linux OS/hardware labels (`safari-ios`, `safari-macos`,
     `chrome-android`, hardware WebGL2) out of automated Linux Chrome repros
     (note a simulator or real device is required for Safari autofill and iOS
     quirks).
  2. Tier 1 (`grounded`): read the local `flutter/flutter` checkout read-only
     (`engine/src/flutter/lib/web_ui/`, `packages/flutter_tools/`,
     `packages/flutter/`) and seed repository `AGENTS.md` or team debugging
     notes into worker prompts.
  3. Tier 2 (`deep`): create minimal isolated repro apps in `<run-dir>/repros/`
     keeping `$FLUTTER_ROOT` read-only; pass `--no-web-resources-cdn`, OS port
     `0`, fresh `--user-data-dir`, SwiftShader flags, and `8G` cgroup caps.
  4. Tier 3 (`deep`, shortlisted UI/Skwasm/a11y bugs): capture visual frames /
     contact sheets, Chrome CDP AXTree dumps, or multi-browser Wasm probes.
- **Safe concurrency:** `2` to `4` browser/build workers (`6` for `shallow`).
- **Watch-outs:** remember `e: wasm` (not `a: wasm`) is the canonical Wasm
  label; `e: web_html` has `0` open issues even though `100+` open issues still
  reference the removed HTML renderer in text.
