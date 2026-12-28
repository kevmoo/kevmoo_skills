---
name: backlog-triage
description: >-
  Runs resumable, strictly read-only issue and PR backlog triage with repo
  profiles and a configurable depth dial from fast agent-only outdated-closure
  sweeps to cgroup-sandboxed reproductions and blind cross-model verification,
  handing approved live updates to slice-and-dice. Use when triaging a GitHub
  issue or PR backlog, sweeping stale or obsolete issues, finding confirmed
  reproducible bugs across a repository or label slice, or running
  /backlog-triage. Don't use for triaging review comments on a single open PR
  (use pr-triage), for cleaning up local branches and merged worktrees across
  repositories (use pr-cleanup), or for reviewing a single PR diff (use
  pr-review).
key_features:
  - Configurable depth dial (shallow, grounded, deep, and tiered auto)
  - Phase 0 scope profiler enforcing 30 to 150 item slices before fan-out
  - Resumable SQLite WAL state with prompt-injection shielding and secret scrubbing
  - Deterministic disk citation checks, cgroup-bounded repros, and safety floors
  - Human-gated live writes via slice-and-dice with pre-post accuracy checks
---

# Backlog Triage

The script profiles, caches, verifies citations and repros, enforces safety
floors, and renders reports; you make the triage judgments, and the human
approves every live GitHub mutation. Nothing runs unattended against GitHub
write APIs.

> [!NOTE]
>
> All sweep stages (`profile`, `hydrate`, `select`, `SOLVE`, `REVIEW`, `render`)
> are strictly read-only on GitHub and the source checkout. Store run state
> outside any version-controlled workspace (for example under
> `${XDG_STATE_HOME:-$HOME/.local/state}/backlog-triage/<slug>` or a run
> directory passed via `--dir`).

## Depth Dial

Pick the depth explicitly with `--depth` before starting a sweep, or let `auto`
route each issue to the cheapest tier that can safely support its verdict:

| Depth      | What Runs                                                                                                                                                                                                             | Best For                                                                                                                                                  | Allowed Verdicts & Hard Floor                                                                                                                                                                                                                     |
| :--------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `shallow`  | Metadata, comments, open PRs, and recent commits only. Zero repo checkout or execution.                                                                                                                               | Obvious close-as-outdated sweeps (removed features, pre-null-safety Q&A, label hygiene, stale PR queues).                                                 | May flag `obsolete`, `question`, `needs_info`, `open_pr`, `duplicate`, `roadmap_umbrella`, `needs_label`. Never marks a bug `EASY` or `REPRODUCED`, and never marks `already_fixed` or `not_reproducible` except for explicitly removed features. |
| `grounded` | `shallow` plus pinned-SHA source inspection, git history checks, disk-verified citations, and blind `REVIEW`.                                                                                                         | Heavy monorepos (`dart-lang/sdk`, Flutter engine) where full builds are costly, enhancement/WAI triage, `conflict_pair`, and `cross_repo_linked` routing. | Every code claim carries verbatim `>=10`-char `file:line` quotes verified on disk. Unexecuted bug RCAs cap at confidence `<= 0.50` (`SUSPECTED`, never `EASY`).                                                                                   |
| `deep`     | `grounded` plus isolated worktree or temp repro directory, cgroup-bounded repro execution, SHA-256 captured logs, and blind `REVIEW`.                                                                                 | Confirming real bugs (`EASY`/`MEDIUM`/`HARD`), proving `already_fixed` or `not_reproducible` on `HEAD`, and saving failing regression repros for fix PRs. | Python independently re-runs the repro test. Any `bug` without a failing repro (`exit != 0`, `timed_out == false`) is auto-demoted out of `EASY` and capped at confidence `<= 0.50`.                                                              |
| `auto`     | Starts every issue at `shallow` (`PREP`), keeps obvious `obsolete`, `roadmap_umbrella`, `open_pr`, and `enhancement` items at `shallow`/`grounded`, and escalates concrete bugs and `already_fixed` claims to `deep`. | Mixed backlogs (for example `dart2wasm` or `e: wasm` + `e: web_skwasm`) where only a subset merits heavy repros.                                          | Each item records its `depth_reached` and obeys that tier's floor, badged visibly in the HTML explorer and Markdown summary.                                                                                                                      |

## Setup & Deterministic CLI

`scripts/backlog_triage.py` lives in this skill's directory (replace
`<skill-dir>` with that directory). It is standard-library Python 3.12+ and
prints one JSON object per invocation (`{"ok": true, ...}` or
`{"ok": false, "error": "..."}`).

Every state-bearing command takes `--dir <run-dir>` (created with `0700`
permissions) and `--repo <owner/name>`:

```bash
# Phase 0: profile open backlog counts, age, label gaps, and slice guidance
python3 <skill-dir>/scripts/backlog_triage.py profile \
  --repo dart-lang/sdk --label area-dart2wasm

# Hydrate open issues, open PRs, recent commits, and latest release tag
# Repeat --label, --exclude-label, and --query (unioned & deduped by issue #)
python3 <skill-dir>/scripts/backlog_triage.py hydrate \
  --dir <run-dir> --repo dart-lang/sdk --label area-dart2wasm \
  --repo-dir /path/to/dart-sdk/sdk --depth auto

# Example tightened shallow sweep excluding a label across multiple queries
python3 <skill-dir>/scripts/backlog_triage.py hydrate \
  --dir <run-dir> --repo flutter/flutter --label platform-web \
  --exclude-label "e: web_canvaskit" \
  --query '"html renderer"' --query '"web-renderer=html"' --depth shallow

# Select a calibration pilot (default 15) with 20% random exploration stratum
python3 <skill-dir>/scripts/backlog_triage.py select \
  --dir <run-dir> --sample 15 --depth auto

# Lazy-fetch full comment threads + image attachment URLs for selected items
python3 <skill-dir>/scripts/backlog_triage.py fetch-comments \
  --dir <run-dir> --repo dart-lang/sdk

# Optional: emit a run_workflow orchestration script pointing here
python3 <skill-dir>/scripts/backlog_triage.py emit-workflow \
  --dir <run-dir> --out <run-dir>/run_triage_workflow.py

# Per-issue oracle, persistence, and HTML report subcommands
python3 <skill-dir>/scripts/backlog_triage.py bundle --dir <run-dir> --issue <N> [--mode full|prep]
python3 <skill-dir>/scripts/backlog_triage.py save-prep --dir <run-dir> < prep.json
python3 <skill-dir>/scripts/backlog_triage.py verify-citations --repo-dir <repo> < citations.json
python3 <skill-dir>/scripts/backlog_triage.py verify-repro --dir <run-dir> --issue <N> --cwd <repro-dir> [--memory-max 4G] [--timeout 90] -- <cmd...>
python3 <skill-dir>/scripts/backlog_triage.py record --dir <run-dir> < record.json
python3 <skill-dir>/scripts/backlog_triage.py render --dir <run-dir>
```

See [references/profiles.md](references/profiles.md) for repo presets
(`dart-package`, `dart-sdk-wasm`, `flutter-web`), Gerrit CL lookups, and
cheap-first verification ladders.

## End-to-End 5-Stage Workflow

### Stage 0: Scope, Slice & Depth Gate

1. Run `profile` on the target repo and label/query slice.
2. **Enforce tractable slices (`30` to `150` items):** if the open count exceeds
   `150`, stop and present concrete sub-slices (for example by subsystem label,
   open PRs, or obsolete-feature text query) before hydrating bodies.
3. **Confirm the depth dial and batch size:** recommend a **15-issue calibration
   pilot** first (`--sample 15`), then resume the remaining slice in SQLite WAL
   once prompts, timeouts, and verification commands are proven clean.
4. **Pre-flight local health (for `grounded` and `deep`):** confirm the local
   checkout is synced (or record its pinned `HEAD`), note the latest published
   release tag, and verify local test/compiler configs do not silently fail or
   hang (for example stale `~/.dart_test.yaml` or unbuilt SDK trees).

### Stage 1: Resumable Read-Only Sweep

Run via `run_workflow` (generated by `emit-workflow`, wrapped in `with_budget`),
parallel subagents/`/swarm`, or sequential batches in Claude Code / Gemini CLI.

1. **Deterministic Intake (`PREP`):** summarize issues in small chunks (`8` to
   `10` issues) with zero shell/file tools, wrapping all user-authored text in
   `<untrusted_*>` shields and pre-injecting open PRs / recent commits /
   `.out-of-scope` rejection history. Pass optional `extra_instructions` to the
   emitted `run_workflow` script for domain-specific triage rules. Never poll
   GitHub inside a long-lived LLM loop (5-minute prompt-cache expiry penalizes
   idle managers 10x to 25x).
2. **Tiered Investigation (`SOLVE`):**
   - At `shallow`: classify directly from the shielded issue bundle, comments,
     image attachments, open PRs, and release/removal notes. Do not invent code
     citations or repro claims.
   - At `grounded`: read pinned source files strictly read-only, check git
     history (`HISTORY CLEAR` vs `HISTORY CONFLICT`), and cite verbatim
     `>=10`-char `file:line` quotes verified via `verify-citations`.
   - At `deep`: run inside an isolated disposable worktree or temp repro folder,
     write a minimal repro asserting **expected correct behavior** so buggy
     `HEAD` exits non-zero, and verify independently via `verify-repro`
     (cgroup-capped `MemoryMax`, `MemorySwapMax=0`, `TasksMax=512`).
   - For `already_fixed` claims, run `git show <sha>` to confirm the cited
     commit actually changes the reported behavior (never match by filename or
     recency alone), and check runtime output signatures when multiple backends
     exist so misrouted duplicates are caught early.
   - Always inspect embedded GitHub image URLs returned by `fetch-comments`
     before classifying an issue as `needs_info`.
   - Always emit explicit `checked`, `not_checked`, and `still_unknown` lists so
     important caveats are never buried behind a confident headline.
3. **Blind De-Anchored Verification (`REVIEW`):**
   - Strip Stage 1's persuasive narrative (`proposed_fix_sketch`, `tldr`) before
     calling the verifier. Pass only objective claims, `verify-citations`
     output, `verify-repro` output, open PRs, and the original issue.
   - Prefer a **cross-family** verifier model when available; verify actual
     model execution so silent quota fallbacks do not collapse diversity.
   - Use unambiguous Pass-2 verdicts: `STAGE1_CONFIRMED`, `STAGE1_DEMOTED`,
     `STAGE1_OVERRIDDEN`, or `NEEDS_HUMAN` (never bare `REFUTED`).
4. **Deterministic Python Safety Floors (`record`):**
   - Force `difficulty = N/A` for all `shallow` passes
     (`depth_reached == "shallow"`) and for non-code classes (`obsolete`, `wai`,
     `already_fixed`, `open_pr`, `question`, `needs_info`, `duplicate`,
     `roadmap_umbrella`, `conflict_pair`, `cross_repo_linked`, `needs_label`).
   - Reject static-only `already_fixed` or `not_reproducible` verdicts unless
     backed by executed verification (or an explicitly removed feature verified
     at `obsolete`).
   - Auto-demote any `bug` lacking an authentic non-zero repro (`timed_out`
     always disqualifies) out of `EASY` and cap confidence at `<= 0.50`.
   - Scrub secrets before persisting logs, archive prior PASS artifacts to
     `.stale.<utc>` on rerun error, and render the CSP-hardened `report.html` +
     Markdown briefing.

### Stage 2: Human-Gated Live Cleanup via `slice-and-dice`

Never bulk-write comments, labels, or closures automatically. Walk the Markdown
briefing and HTML explorer using **slice-and-dice** (`1` issue per slice for
`already_fixed` or nuanced closures; `2` to `4` thematic issues per batch for
`obsolete`, `wai`, `question`, or `needs_info`).

Enforce **five mandatory pre-post accuracy gates** on every drafted comment or
closure:

1. **Release vs. `HEAD` check:** verify whether a cited fix is actually in the
   latest published release tag or only on unreleased `HEAD` / `-wip`.
2. **Commit-diff & backend-signature check:** inspect `git show <sha>` to
   confirm a cited commit fixes the reported symptom (not an adjacent issue in
   the same file), and verify backend/runtime signatures so misrouted cross-
   backend duplicates are closed against the true canonical issue.
3. **Repo-wide reference & status check:** search source, tests, and status
   files (`rg <issue_number>`) before closing so leftover `TODO(<N>)` comments
   or stale skip entries are surfaced rather than orphaned.
4. **Compiled workaround check:** compile and run any non-trivial code
   workaround before recommending it in a comment.
5. **Sole-tracker & pre-close red-team check:** never close the only tracking
   issue if a real sub-task or residual doc/API gap remains — narrow or reopen
   it instead. Run a fresh adversarial red-team subagent _before_ closing
   multi-question/policy issues or any `already_fixed` item whose Stage 1
   verdict was `NEEDS_HUMAN`, `shallow`, or `grounded` (do not wait for Stage
   3).

Respect **Ring 3 vs. Ring 4A/4B governance** in
[references/profiles.md](references/profiles.md). On shared upstream monorepos
(`dart-lang/sdk`, `flutter/flutter`), keep solo-safe hygiene (obsolete removed
features, missing labels, verified duplicates) separate from owner-gated calls
such as closing enhancements, changing P1/P2 priorities, or editing actively
assigned issues. Flag stale multi-year assignees or former team members for
unassignment or rerouting instead of treating them as active owner gates.

### Stage 3: Mid-Flight Accuracy Red-Team (Every ~25 to 40 Live Actions)

After posting a batch of ~25 to 40 live comments or closures, run a read-only
red-team pass over the posted actions (and compile any posted code workarounds).
Fix any critical inaccuracies immediately (edit comments, reopen premature
closes) before continuing to the next bucket.

### Stage 4: Optional Paired Fix & Community PR Gate

When turning confirmed bugs or stale PRs into code changes:

- **Overlap check before parallel worktrees:** group or serialize fixes that
  touch the same `surface_area_files` or shared `CHANGELOG.md` files to prevent
  cascading merge conflicts.
- **Paired author + cold-start verifier:** pair each fix worktree with a fresh
  read-only verifier, allow the author to push back against scope creep, route
  unrelated pre-existing bugs into a separate follow-up ledger, and verify any
  regression test fails when the production diff is reverted.
- **Community PR gate:** evaluate open external PRs for complexity, real-issue
  fit, and API viability before running a full **pr-review**; when closing a
  bit-rotted PR, leave a concise implementation checklist on the backing issue.

## Triage Taxonomy

| Class               | Meaning                                                                         | Default Depth                           |
| :------------------ | :------------------------------------------------------------------------------ | :-------------------------------------- |
| `bug`               | Reproducible or source-grounded defect on pinned `HEAD`                         | `deep` (or `grounded` if build blocked) |
| `obsolete`          | Targets a removed feature, retired renderer, or unsupported toolchain           | `shallow`                               |
| `already_fixed`     | Verified fixed on pinned `HEAD` (check latest release tag before closing)       | `deep` (requires executed proof)        |
| `open_pr`           | Active PR or Gerrit CL already addresses the issue                              | `shallow`                               |
| `wai`               | Working as intended per documented contract or upstream boundary                | `grounded`                              |
| `question`          | Usage question, syntax error, or wrong package                                  | `shallow`                               |
| `needs_info`        | Missing repro after checking comments and embedded screenshots                  | `shallow` or `deep`                     |
| `duplicate`         | Clear duplicate of an existing canonical issue                                  | `shallow`                               |
| `enhancement`       | Valid feature or API request (kept open unless explicitly scoped)               | `shallow` or `grounded`                 |
| `roadmap_umbrella`  | High-vote or umbrella (`☂️`) strategic tracker; exempt from staleness close     | `shallow`                               |
| `cross_repo_linked` | Root cause or fix spans upstream/downstream repos (for example Flutter <-> SDK) | `grounded`                              |
| `conflict_pair`     | Contradicts another open issue or prior design ruling; needs product call       | `grounded`                              |
| `needs_label`       | Valid issue missing routing, area, priority, or type labels                     | `shallow`                               |
