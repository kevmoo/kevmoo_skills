# Review Rubric: 13 Angles & The Inquisitor Doctrine

Model-agnostic code review rubric evaluating diffs through 13 analytical lenses
and filtering findings via the adversarial Inquisitor doctrine to eliminate
reviewer theater and LLM noise.

## 🏛️ Part 1: The 13 Analytical Angles

### 1. Line Scan

- Nullability mismatches, unsafe `!`, unhandled `null` branches, and off-by-one
  slice/index/loop bounds.
- Unchecked casts (`as Foo` without `is Foo`), boolean precedence bugs, or
  accidental assignments in conditions.

### 2. Removed Behavior

- Check removed invariants, error branches, cleanups (streams, timers, handles),
  or premature fallback deletions breaking untouched callers.
- **Inverse of Added Behavior**: For each behavior the diff adds, name its
  inverse (input deleted, flag switched back, object disposed mid-`await`,
  empty, duplicate, or CRLF input) and confirm the code handles it; add a test
  only when that check finds a real failure.
- **Reflection-Based Drift Tests (`dart:mirrors` Removal)**: When removing
  `dart:mirrors` drift tests (e.g., `Object` or SDK mixin members), migrate to
  static `package:analyzer` (`AnalysisContextCollection`) when `analyzer` is
  already a transitive dev dep (`dart_style`, `build_test`) instead of deleting
  coverage.
- **Shared Contract Helpers Across Wrapper Subtypes**: When refactoring wrapper
  tests, verify shared contract helpers (`testIterable()`) stay wired on every
  concrete delegating subtype (`DelegatingList`, `DelegatingSet`,
  `DelegatingQueue`).

### 3. Cross-File Tracer

- Verify updated signatures, interfaces, and test-fixture mocks across all call
  sites.
- **Other Readers of Changed Data**: When the diff changes what a file, key, or
  format contains, search for every other reader and for earlier changes to it
  (`git log -S <symbol>`) before scoping the fix to one consumer.
- Confirm entrypoints (`index.ts`, `__init__.py`, `mod.rs`, Dart
  `lib/<pkg>.dart`) avoid leaking internal symbols and follow Angle 9
  (`dart-complexity-and-helpers`).

### 4. Language Pitfalls

- **Dart / Flutter**: Unawaited futures; mutating collections during iteration
  or missing `toList()` on lazy iterables; uncancelled stream subscriptions in
  `dispose()`; non-const expressions in `const` constructors or mutable
  defaults.
- **Go**: Goroutine leaks; blocking unbuffered channels; loop-variable capture
  across goroutines; missing `context.Context` deadlines.
- **Python**: Mutable defaults (`def foo(bar=[])`); unbounded global dicts; bare
  `except:` swallowing `KeyboardInterrupt` or `SystemExit`.

### 5. Invariants & Wrappers

- Enforce domain invariants in constructors/factories; keep state transitions
  atomic and avoid leaking raw internal primitives through wrappers.

<!-- BEGIN SPOT: dart-load-bearing-boundaries -->

- **Load-Bearing Library Boundary Rule (`part` / `part of` vs. Separate
  Libraries)**:
  - **Core Principle**: Prefer the boundary the language compiler enforces
    (library privacy + class modifiers) over one an annotation suggests
    (`@internal`, which is only an analyzer lint and still leaks into `api.txt`
    when attached to a member of an exported `PublicClass`).
  - **Tier 1 — Standalone `lib/src/` Library (Default When Boundary Is Not
    Load-Bearing)**: Extract declarations into a separate library under
    `lib/src/` with explicit `import` / `show` **only** when the cut requires
    **zero** visibility widening (`0` cross-cut `_private` member accesses) and
    crosses **zero** library-scoped class modifier boundaries (`sealed`,
    `final`, `interface`, `base`, or private generative constructors `._()`).
  - **Tier 2 — `part` / `part of` (Preferred When the Library Boundary Is
    Load-Bearing)**: Whenever multiple types require privileged library-level
    access to each other—such as subtyping a `sealed`, `final`, `interface`, or
    `base` class/mixin, calling a private constructor `._()` for subtype
    capability, or accessing `_private` members on a public or shared
    class—**keep them in the same library using `part` / `part of`**. Never
    force tightly privileged types into a single giant file just to avoid
    `part`, and never widen `PublicClass._member` to `@internal` just to split
    libraries.

<!-- END SPOT: dart-load-bearing-boundaries -->

### 6. Error Handling

- Flag swallowed exceptions, ambiguous `null`/`-1` returns where typed errors
  belong, and lost context when wrapping or re-throwing.

### 7. Testing (Seam Discipline, Behavioral Assertions & Proportionality)

Flag **newly added or literal-updated change-detector and tautological tests**
in the diff as **`[BLOCKING]`** (`CHANGES_REQUESTED`), and pre-existing ones as
`[SUGGESTION]`:

<!-- BEGIN SPOT: dart-test-hermeticity -->

- **Test Seam Discipline (Package Integration vs. `lib/src/` Unit Tests)**:
  - **Package-Level & Integration Tests**: Import `package:<pkg>/<pkg>.dart`
    (the public entrypoint seam) and keep `lib/<pkg>.dart` exports strictly
    scoped to public consumers.
  - **Subsystem Unit Tests (`lib/src/`)**: Import internal **deep modules**
    (`package:<pkg>/src/<subsystem>.dart`)—such as unexported parsers, state
    machines, data models, or algorithms with simple interfaces and rich
    internal behavior—to unit-test edge cases directly; test thin single-caller
    helpers through their owning module's entrypoint.
- **Real Implementations & First-Party Fakes ("Tests That Can Fail")**: Exercise
  real dependencies and first-party fakes so tests fail when production
  contracts break—use `package:test_descriptor` (`d.sandbox`, `d.dir`, `d.file`)
  or `Directory.systemTemp.createTempSync()` (always registered with
  `addTearDown(() => tempDir.deleteSync(recursive: true))`) for filesystem I/O,
  in-memory databases or loopback `HttpServer` instances for services,
  `package:http/testing.dart` (`MockClient`) for HTTP, hand-written fakes/stubs
  for custom interfaces, and `@TestOn('browser')` for DOM and JS/Wasm interop.
- **Deterministic Async & Matcher Diagnostics (`fakeAsync` &
  `package:checks`)**: Avoid real `await Future.delayed(...)` sleeps in unit
  tests (which cause flakiness and slow test suites); prefer `fakeAsync`
  (`package:fake_async`), controllable `Completer`s, or injected clock/runner
  callbacks. Verify `Stream` expectations with `emitsInOrder` / `expectLater`
  rather than unawaited `stream.listen(expectAsync1(...))` without error
  propagation, and prefer specific matchers
  (`throwsA(isA<StateError>().having((e) => e.message, 'message', contains('...')))`,
  `completion(...)`, `unorderedEquals(...)`) over `expect(x == y, isTrue)` or
  manual `try { ...; fail('...'); } catch (e) {}` blocks.

<!-- END SPOT: dart-test-hermeticity -->

<!-- BEGIN SPOT: dart-test-no-change-detectors -->

- **Behavioral, Structural & Relational Assertions (No Change-Detector Tests)**:
  - **Test Consumer Behavior on Synthetic Inputs**: Assert observable outputs,
    state transitions, and boundary conditions of the code that _consumes_
    constants, configs, and models using synthetic unit inputs (e.g., passing
    280 vs. 281 characters into a validator, or passing synthetic temp
    directories into a repo classifier) rather than writing tautological
    change-detector tests that echo constant literals, pin item membership in
    static config sets (`publishedPackages.contains('foo')`), hard-code named
    production entities (`classifyRepo('specific-repo')`), or substring-match
    literal action names, CLI flags, or pinned tool versions/SHAs inside a
    single static template constant. When updating a config set, template
    constant, or dataset causes an existing change-detector assertion to fail,
    **delete** the change-detector assertion rather than updating its literal to
    match.
  - **Assert Structural & Relational Invariants on Live Data & Templates**: When
    testing live catalogs, JSON datasets, registries, or canonical templates
    that evolve independently of logic, assert **structural validity and
    cross-artifact relational invariants** (e.g., `isNotEmpty`, required schema
    keys present, `mergedCount + openCount == totalCount`, or workflow template
    job ID matching the branch-protection check name) rather than hard-coding
    total entry counts (`hasLength(33)`), literal config items, or
    single-constant template substrings (reserve exact count/value equality for
    deterministic unit inputs).
- **Direct Execution & Rendering Verification**: Verify runtime behavior,
  control flow, and UI/CLI output by invoking functions, running CLI commands,
  or rendering components directly. Use raw file-text reads
  (`readAsStringSync()`) specifically for static documentation drift
  (`README.md` `--help` blocks), build/package metadata sync (`BUILD`,
  `pubspec.yaml`), and code-generator input/output fixtures.
- **Perf/Refactor Minimalism vs. Bug-Fix Regression Tests**: Audit existing
  cross-backend and package suites before adding new test files. Keep pure
  perf/refactor tests concise (`~40–80` lines) and scoped strictly to newly
  introduced algorithm or chunking boundaries rather than exhaustive matrices
  for unchanged behavior; bug fixes still require a concise failing-without-fix
  regression test.

<!-- END SPOT: dart-test-no-change-detectors -->

- Verify bug fixes cover negative/error paths with a concise deterministic
  regression test; on pure perf/refactor diffs, flag exhaustive or duplicated
  test suites that tax reviewer budget.
- **Flutter Web Test Bundling vs. `@TestOn('vm')`**: Unlike
  `dart test -p chrome`, `flutter test --platform=chrome` compiles all
  discovered `*_test.dart` files into one web entrypoint before evaluating
  `@TestOn('vm')`. Isolate `dart:io`/ `dart:ffi` tests by directory (`test/vm/`
  vs. `test/web/`) or conditional imports.
- **Fixtures From the Real Producer**: Take fixture names and shapes from the
  real producer's output (run the generator, compiler, or runtime once) rather
  than hand-written guesses, and flag doubles that bypass the behavior under
  test.
- **Fixture Variable Shadowing**: In refactored test blocks, flag local
  `final server = ...` / `var client = ...` declarations shadowing suite `setUp`
  variables needed by `tearDown`.

### 8. Reuse

- Flag reimplemented helpers already in stdlib/SDK or dependencies
  (`package:collection`, `package:path`, `lodash`, `guava`) and duplicated logic
  across sibling modules.

### 9. Simplification

- Eliminate over-engineering; flatten nested branches with early returns or
  switch expressions.
- **Diff-Budget & Test-Proportionality Alarm**: On `Ring 4A/4B` upstream diffs
  `> 300–400` LOC, or non-bugfix perf/refactor diffs where new test LOC exceeds
  `3x` prod LOC (`> 150` test LOC), flag the diff to prune redundant tests or
  split before requesting review.

<!-- BEGIN SPOT: dart-complexity-and-helpers -->

- **Public Package / Subsystem Boundary (`lib/<pkg>.dart` & `api.txt`)**: Must
  be **Deep**. Export only top-level orchestrators, immutable configuration
  value objects, and result records. Hide AST walkers, SQL builders, and parser
  helpers inside `lib/src/` (never re-exported in `lib/<pkg>.dart`). Use
  explicit `export 'src/...' show ...;` **only in public `lib/<pkg>.dart`
  entrypoints**; when splitting an internal `lib/src/` file, update internal
  `import` sites directly rather than leaving `export ... show` bridge shims
  inside `lib/src/` files (which obscure symbol provenance and risk circular
  imports).
- **Public API Surface Verification (`dart run api_summary@^1.1.0`)**: After any
  file split or refactoring in a Dart package (Dart 3.12+ remote package
  runner—zero `pubspec.yaml` edits or global install required):
  - If `api.txt` is tracked: run `dart run api_summary@^1.1.0 --check` and
    require exit code `0`.
  - If `api.txt` is not tracked: capture
    `dart run api_summary@^1.1.0 -o /tmp/api_before.txt` before refactoring and
    `diff -u /tmp/api_before.txt /tmp/api_after.txt` after, requiring zero diff
    unless a public API change was requested.
- **Internal Decomposition & Shallow-Helper Guardrail (`lib/src/`)**: **Stop
  rule:** only declarations above `cognitive_complexity` 15 (production) or 40
  (`_test.dart`) are work items; stop once the max is `<= 15` (Target Zone
  `8–15`, not `0`). On borderline functions (`CC 16–22`), exhaust in-place and
  cross-method simplifications first (shared `FanIn >= 2` helpers, promoting
  multi-branch nested closures, coalescing identical-return branches, folding
  twin blocks into 2-element loops, hoisting outer-scope loop invariants) and
  never extract single-caller helpers at `callNestingDepth == 0` (`0` net file
  CC saved) or asymmetrically extract one arm of a peer dispatch. When
  decomposing, forbid stateful `_Populator` / `_Runner` classes that mutate
  caller collections in-place; require **file-private pure functions
  (`_computeX(input) -> output`)** with zero out-parameters and `<= 4`
  parameters (`<= 3` preferred, `sliceScoreAtRoot >= 3`). Treat
  `cognitive_complexity:shallow` findings as advisory; benchmark hot per-element
  inner loops (2D matrix/grid, pixel, byte, token kernels) and keep them inline
  with `// cognitive_complexity:ignore <reason>`. Details: the
  `dart-cognitive-complexity` skill.

<!-- END SPOT: dart-complexity-and-helpers -->

### 10. Efficiency

- Flag expensive work (parsing, regex compilation, reflection, I/O), avoidable
  allocations, or $O(N)$ scans where $O(1)$ `Set`/`Map` lookups fit inside hot
  loops.

### 11. Altitude

- Verify the change belongs in this layer and solves the underlying structural
  problem rather than patching a symptom.
- **Prior Art, Symmetry & Engine Invariants**: On `Ring 4A/4B` changes, check
  open upstream issues/PRs, inspect originating commit intent
  (`git log -S <symbol> -p`), audit sibling directions (e.g., `from*` vs.
  `to*`), and verify runtime/JIT invariants (such as V8 inlinee size caps or
  engine `memcpy` ceilings) rather than micro-optimizing a local loop.

### 12. Readability & Conventions

- Check clear public docstrings, intent-revealing names, and repo formatters
  (`dart format`, `gofmt`, `black`).

### 13. Cyclomatic Complexity

- Flag long (`> 50` lines) or deeply nested (`> 3` levels) functions; for Dart,
  enforce Angle 9 (`dart-complexity-and-helpers`).

## ⚖️ Part 2: The Inquisitor Doctrine ("Presumption of Theater")

**Every candidate finding is theater until proven with a concrete runtime defect
or measurable maintenance harm.** Filter candidates against six pathologies:

1. **Imaginary Architecture**: Unverified execution/threading/API assumptions
   with no cited call site or contract -> `[DISMISSED: INVENTED_ARCHITECTURE]`.
2. **Defensive Paranoia**: Locks, mutexes, or checks for impossible
   interleavings -> `[DISMISSED: PARANOIA]`.
3. **Pedantic Escalation**: Elevating minor style nits or small setup repetition
   with zero maintainability/safety harm -> `[DISMISSED: PEDANTIC_ESCALATION]`
   (never use this to wave off reachable ABI/integer-truncation bounds or
   hundreds of lines of redundant test sprawl).
4. **Harmless Belt-and-Suspenders**: Concise defensive null-checks or idempotent
   cleanups that do not hurt readability, perf, or reviewer budget ->
   `[DISMISSED: HARMLESS]` (does not shield multi-hundred-line speculative
   tests).
5. **Hallucinated APIs**: Suggesting unverified symbols or absent dependencies
   -> `[DISMISSED: HALLUCINATED_API]`.
6. **Test-Bloat Theater**: Demanding exhaustive edge-case matrices on unchanged
   behavior or pure perf/refactor diffs where existing suites already cover the
   contract -> `[DISMISSED: TEST_BLOAT_THEATER]`.

<!-- BEGIN SPOT: dart-inquisitor-dismissal-filters -->

- **Dart Inquisitorial Review Dismissal Filters (`[DISMISSED: DART_THEATER]`)**:
  - **Exhaustive `switch` vs. Lookup Map Theater**: Never replace an exhaustive
    Dart 3 `switch` statement or `switch` expression over an `enum` or
    `sealed class` with a `Map<Enum, Handler>` lookup table or polymorphic
    Strategy class (which destroys compile-time exhaustiveness checking and adds
    heap allocation).
  - **Low-Cognitive-Complexity Split Theater**: Never split a Dart function
    whose AST `cognitive_complexity` score is `<= 15` (production) or `<= 40`
    (`_test.dart`) solely because of line count (`~50 lines`) or multi-phase
    procedural structure.
  - **High-Arity / Shallow Helper Extraction Theater**: Never extract a private
    helper that requires `>= 4` parameters (`HIGH_ARITY`), returns a
    record/tuple of mutated local state, or would be flagged by
    `cognitive_complexity:shallow` (`SAFE_INLINE`, `MICRO_HELPER`, `SIG_HEAVY`,
    `LOW_COMPLEXITY_PAYOFF`).
  - **Modern Dart 3.14+ Syntax (Primary Constructors)**: Never flag valid Dart
    `3.14+` primary constructor declarations (`class Foo(this.x)`,
    `final class _Foo(final T x)`, `final class const _Bar()`,
    `enum Kind(this.label)`) or `new(...)` / `const new(...)` constructor heads
    as syntax errors when the package SDK constraint is `>= 3.14.0` (or the
    `primary-constructors` experiment is enabled).
  - **Foreign-Language Idiom & Unverified Linter Duplication**: Never recommend
    `kConstantName` (instead of `lowerCamelCase`), explicit `break;` inside Dart
    3 `switch` cases, `sprintf`/string builders for single-expression string
    interpolation, or manual null checks where null-aware operators (`?.`, `??`,
    `??=`) or pattern matching (`if (x case final y?)`) already apply; do not
    flag unused imports, dead variables, or formatting issues already enforced
    by `dart analyze` and `dart format` unless corroborated by static analysis
    tools (`undead --suggest-private`, `dedupe`, `cognitive_complexity`).

<!-- END SPOT: dart-inquisitor-dismissal-filters -->

## 🎯 Part 3: Severity Verdicts

- **🚨 `[BLOCKING]`**: Correctness bugs, data loss, races, broken/tautological
  tests, security flaws, or public API breaks.
- **💡 `[SUGGESTION]`**: Measurable perf wins, meaningful simplification or
  diff/test pruning, eliminating duplication, or missing high-signal regression
  coverage for changed behavior.
- **🧹 `[HYGIENE_NIT]`**: Minor polish; suppress entirely when zero blocking
  defects and zero suggestions exist.

## ✂️ Part 4: Outbound Comment Compression

Keep forensic proof in `Internal Proof (Do Not Post)`, never in outbound
comments:

1. **Hard Ceiling (`<= 50 words`, 2–3 sentences)**: Sentence 1 states what
   breaks/regresses on the pinned line; sentence 2 (or a ` ```suggestion `
   block) gives the fix or direct question.
2. **Zero Call-Stack Narration**: Never narrate the author's diff back to them.
3. **No Rubric Metadata**: Strip `[BLOCKING]`, `[SUGGESTION]`, `🚨`, `💡`, and
   angle numbers before posting.
