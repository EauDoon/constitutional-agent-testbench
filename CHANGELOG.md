# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
The package version is independent of the policy, suite, report, receipt,
replay and digest schema versions, which change only through an explicit
schema decision. Entries before 0.6.0 predate this format and keep their
original wording.

## [Unreleased]

### Added

- Look up every rule kind, field, limit and reason code in the [policy format](docs/POLICY.md), and read guides for [decision logs](docs/DECISION-LOGS.md) and [rule order](docs/RULE-ORDER.md). These references had been lost since the README was shortened. A test keeps them in step with the code.

### Changed

- Check the GitHub Action on macOS every week in its own workflow. The job in the main check often got no macOS runner, so `main` showed a failure although every check that ran had passed.

## [2.12.0] - 2026-12-23

The first tagged release since 0.6.0. It also contains the changes listed under
2.0.0 to 2.11.0 in the [changelog](https://github.com/EauDoon/constitutional-agent-testbench/blob/main/CHANGELOG.md), which reached `main` without a release.

### First use

- Try a policy in a browser. `docs/playground.html` is one offline page that edits a policy, a response and a suite, marks each failure on its line and shows which rules reject a case on their own. `playground --export-html PATH` writes it with your documents loaded.

- Start from data with `draft-policy`, which drafts a policy that accepts every response you supply.

- Run the checks as a GitHub Action. `action.yml` checks a response, a suite or both, writes a job summary and can require a case of its own for every rule with `prove-rules`.

- Read results faster with `evaluate` and `run-suite` `--format text`, `markdown` or `junit`. JSON stays the default.

- Find a command by task: `--help` groups all commands instead of listing them in one run.

### Corpus review

- Keep join keys out of imported responses and select cases meeting any or all requested rule outcomes.

- Keep prior reviewers when expanding a grouped split and export only previously unseen response content for replay.

- Restore labels across explicitly reviewed renames and check assembled shards for contradictions before writing.

- Review label changes across unique possible case renames and distribute verdicts without splitting response groups.

- Flag possible case renames and count assertion coverage by distinct response for each rule.

- Recover earlier labels on unchanged responses and retain cited case IDs during deduplication.

- Split holdouts by whole response groups and replace complete reviewed assertion sets.

- Import responses by stable case ID and export fixtures missing selected assertions.

- Balance shards by expected verdict and export label-only edits for separate review.

- Keep named cases when reducing a suite and replay new mismatches for selected rule assertions.

- Recover deleted fixtures in source order without reverting modified cases.

- Group assertion mismatches by rule and reason, including absent rules and unexpected passes.

- Require independent cases per failure reason and export them with applicable passes.
- Restore distinct response coverage up to a requested depth from an earlier suite.
- Capture only named rule assertions and retain existing expectations for other rules.
- Select cases for replay by a single rule's result or assertion mismatch.

- Keep equal responses on the same review shard with `shard-suite --group-responses`.
- Reassemble reviewed shards in source order with `merge-suites --restore-order SOURCE`, checking all IDs and responses.

- Count distinct responses per observed rule and reason with `suite-coverage --min-distinct` and retain a requested number of examples during `reduce-suite`.

- Compare observed reasons against an earlier suite, fail on new coverage losses, or restore missing coverage from original cases.

- Retry overlapping imports with `merge-suites --skip-identical` or apply a reviewed subset with `--apply-expectations`.

- Identify disputed verdicts and rules with `inspect-suite --explain-conflicts` and export the affected groups with `select-conflicts`.

### Fixed

- A bad option value no longer reports "Unknown command". Usage errors name the option or the missing argument, and a mistyped command gets a suggestion.
- Unreadable or malformed JSON names the command argument that failed, with the line and column.
- `explain` lists the failing item positions of an `each` rule and says which side of a `compare` rule is missing.
- The command line builds its parser once per call instead of three times, which removes about 25 ms from every command.
- The release guide no longer describes 0.7.0 as the next release.
- Incomplete witness exports now identify every affected rule and specify which kind of fixture is missing.

### Added

- Export newly failing migration cases for replay with `select-regressions` or the Python `select_regressions` function.

- Export new and edited fixtures for replay with `select-changes` or the Python `select_changes` function.

- Combine compatible rule expectations from several authors with `deduplicate-suite --combine-assertions`.

- `triage-suite --explain-assertions` pairs wrong rule expectations with observed results, including unexpected passes and missing rules.

- Keep independent failures when shrinking a regression suite with `reduce-suite --preserve-witnesses`.

- Catch new rule or verdict mismatches inside already failing cases with `migration-expectations --by-assertion --strict-exit`.

- Use `compare-witness-gates --include-witnesses` to see fixture IDs for every selected rule, including unchanged and removed rules.

- Use `compare-witness-gates --require-ready` to require a complete candidate even when the baseline already lacks evidence.

- Export a compact suite for `compare-witness-gates` with `witness-comparison-suite`. It includes the fixtures needed by either policy.

- Witness gate comparisons show the previous and current fixture IDs when the first witness changes, even if both policies remain ready.

- Witness gate comparisons identify the selected rules that gained an isolated failure or an applicable pass and list the gaps still open.

- Compare both sides of selected witness gates across a policy change. The report separates regressions from gaps that already existed.
- Witness gate reports name the selected rules and the fixture on each side of their gate.

- Export a compact, replayable suite containing an applicable pass and an isolated failure for every selected rule.

## [2.11.0] - 2026-12-03

### Recover policy profiles from unlabeled backups

- Find retained native components by their manifest fingerprints, replay recovered groups, and extract an individual matching file when its original filename has been lost.

## [2.10.0] - 2026-12-02

### Recipient verification for policy profiles

- Bind every named native component to an independent placement manifest, verify received files and group qualifications offline, and re-export a specific missing or damaged component from the pinned source.

## [2.9.0] - 2026-12-01

### Offline policy profile placement

- Find the minimum set of candidate policy profiles covering all original consumers with their co-location requirements. Replay the full placement and export native policy, roster, delivery and qualification components for each accepted group.

## [2.8.0] - 2026-12-01

### Reviewed roster advancement

- Repair a joint policy decision by advancing named consumers through their selected native reviews. Replay both endpoints, retain full membership, and export a new delivery when every consumer qualifies.

## [2.7.0] - 2026-12-01

### Joint policy qualification

- Reconcile pinned requirements across named consumers, locate directly contradictory declarations, and qualify a proposed policy against each unique response with replayable per-consumer results.

## [2.6.0] - 2026-12-01

### Prospective policy qualification

- Export selected terminal obligations from verified lineage into a pinned offline pack. Check one proposed policy, diagnose changed selected reasons and whole-case failures, and independently reproduce the report.

## [2.5.0] - 2026-12-01

### Consumer-selected decision history

- Verify the exact ordered succession reviews and endpoints selected by a downstream consumer, deliver the native contract, and resume a damaged archive from its independently verified prefix.

## [2.4.0] - 2026-11-30

### Reviewed contract succession

- Declare intentional changes to critical release behavior, recompute each predecessor obligation against the current corpus, and issue a native successor with a replayable lineage report. Unamended obligations must be retained.

## [2.3.0] - 2026-11-30

### Critical migration witnesses

- Bind operator-selected prior fixtures to exact rule and case verdict transitions in designated cohorts. Replay the continuity audit and restore missing evidence only when the policies still reproduce that behavior.

## [2.2.0] - 2026-11-30

### Campaign revision studies

- Cross-test two independently pinned campaigns, replay their four policy/corpus combinations and locate prior fixtures that restore rule witnesses. Recovery proposals preserve source expectations, clear stale target reviews and create a separate frozen checkpoint.

## [2.1.0] - 2026-11-30

### Changed rule definitions

- Identify untested rule edits even when all fixture verdicts remain stable. Preview a supplemental suite, extend a frozen campaign, and replay the combined evidence and operator gate. Existing campaign 1.0 checkpoints and 2.0 closeouts remain readable.

## [2.0.0] - 2026-11-30

### Policy campaigns

- Freeze test plans, resume named cohorts, join independent work and review migration findings with versioned dispositions. Compare campaign histories and independently replay a closeout. See [the migration guide](docs/CAMPAIGNS.md).

### Added

- End-to-end check against a live Consequence Rail. `scripts/rail_interop.py`
  starts the rail's sidecar with `--require-signed-authorization`, signs
  decisions with the installed `authorize` command and checks five outcomes:
  an allow decision is accepted for its own proposal and refused on another,
  an unsigned approval and an altered decision are refused, and a deny is
  recorded as a denial. The new `Rail interop` workflow runs it against the
  rail's `main` on pushes, on pull requests that touch the signing path, and
  weekly. `docs/RAIL.md` walks the same refund from policy to rail.
- Replay another engine's decision log. `compare-decision-log` reads Open
  Policy Agent decision log events (JSON Lines or an array), Cedar request and
  decision records, or a generic log, evaluates each logged input against a
  Testbench policy, and reports agreements, disagreements in each direction
  and the failed rule IDs behind each disagreement, without input values.
  `import-decision-log` turns up to 256 logged decisions into a fixture suite
  with the engine's verdict as the expectation. Erased or masked OPA events,
  non-boolean results and non-object inputs fail closed with
  `INVALID_DECISION_LOG`. Example logs are in `examples/decision-logs/`.
- Policy schema `1.2` for conditional and cross-field rules. Any rule may
  carry a `when` guard of 1 to 8 path conditions; when a guard does not hold
  the rule passes with the new `RULE_NOT_APPLICABLE` code, so one policy can
  hold a refund limit that applies only to `refund.issue` and a recipient
  allowlist that applies only to `email.send`. The new `compare` kind relates
  two fields (`eq`, `ne`, `lt`, `lte`, `gt`, `gte`), such as a refund at most
  the order total or an expiry after the request time, and fails with
  `VALUE_COMPARISON_FAILED`. The new `each` kind applies one `1.0` or `1.1`
  rule to every element of an array, optionally at a field inside each
  element, and fails with `VALUE_ITEM_FAILED`. Synthetic generation, probes,
  lint, explain, suite assertions and coverage all understand the new rules.
  `1.0` and `1.1` policies and their outputs are unchanged. See
  `examples/conditional-policy.json`.
- Signed authorization decisions bound to one exact action. `authorize`
  evaluates a JSON action, such as a Consequence Rail `ActionProposal`, and
  signs an allow or deny `AuthorizationDecision` v0.1 over the action's
  digest with an Ed25519 authorizer key. Consequence Rail accepts the
  decision only for that action, only before `expires_at` (at most 86,400
  seconds after `decided_at`) and only under a key in the authorizer role of
  its trusted-keys file, so the agent that proposes an action cannot also
  approve it. `verify-authorization` checks the key, signature,
  `decision_id`, action binding and validity window, and with `--policy`
  recomputes the evaluation. Digests use the rail profile (SHA-256 over
  canonical JSON, unpadded base64url), tested against vectors produced by the
  rail's own code in both directions. Values whose rail digest could not
  tell two evaluated inputs apart, such as `1.0` beside `1` or integers
  beyond 2**53 - 1, are refused. Verification stays standard-library only;
  signing needs the new optional `signing` extra (`cryptography`), or an
  external signer through `authorization_signing_input` and
  `attach_signature`. Example inputs and signed decisions are in
  `examples/rail/`.

### Improvements

- Summarize changed per-rule results even when a migration leaves the overall verdict unchanged; include explicit fixture and changed-result case counts without choosing a policy.

- `--help` shows `COMMAND` in the usage line and lists each command once, instead of repeating all 33 command names in two brace-delimited runs before the descriptions.

### Fixed

- `--help` and `--version` exit `2` with `JSON_OUTPUT_ERROR` when their text cannot be written, for example to a full device or a broken pipe. They previously exited `0` with nothing printed, so a script that captured the version saw success and an empty value.

- The next release will identify internally contradictory pass expectations in suite inspection, including singleton fixtures. The strict exit gate now rejects these impossible expectations without needing a policy.

- Reject non-regular file inputs before reading, so a named pipe cannot stall a file-based evaluation; stdin remains supported through the explicit stream path.

### Added

- Policy schema `1.1`, beside an unchanged `1.0`, with three rule kinds for the
  most common output contracts. `type` requires one of the listed JSON types
  (`integer` is an integer literal; `number` admits every number). `range`
  requires a number within inclusive `minimum` and `maximum` bounds, compared
  numerically, so `0`, `0.0` and `-0.0` all fall inside `[0, 0]`. `length`
  bounds the code points of a string, the items of an array or the members of
  an object. They emit `VALUE_WRONG_TYPE`, `VALUE_OUT_OF_RANGE` and
  `VALUE_LENGTH_OUT_OF_RANGE`. Before this, `required_field` accepted
  `{"summary": ""}`, `null` or `12`, and numeric ranges were a documented
  limitation. Validation rejects a type list that admits every value, `integer`
  beside `number`, inverted bounds and length bounds above the 1,000,000-byte
  input limit. Synthesis, targeted probes, lint, `compare-policies`,
  `audit-assertions` and suite `1.1` assertions all handle the new kinds;
  synthesis fails closed with `SYNTHETIC_GENERATION_FAILED` on combinations its
  fixed candidate menu cannot meet. `examples/typed-policy.json` and two typed
  responses show each kind. Every `1.0` output and digest is unchanged.
- `explain` now diagnoses value failures, not only traversal failures. Each
  explanation lists `expected_types`, the JSON types that could satisfy the
  rule, derived from the policy alone, and a resolved path adds
  `observed_type`. On `{"blocked": 0}` it previously reported only
  `VALUE_NOT_FALSE` and `resolved`; it now shows `integer` observed where
  `boolean` is expected. A failed `range` or `length` rule adds
  `violated_bound` (`minimum` or `maximum`). No values, lengths or digests are
  added, and existing keys are unchanged. `explain_response` validates the
  policy once instead of twice.
- `suite-coverage --strict-reasons` and reason-code coverage. Each rule row
  gains `kind` and `unexercised_reason_codes`, the reason codes its kind can
  emit that no case produced, and the report gains
  `rules_with_all_reason_codes` and `rules_missing_reason_codes`. A corpus
  whose only failing fixture is `{}` reported every rule as having both
  outcomes, so `--strict-exit` passed although no value check ever ran;
  `--strict-reasons` returns 1 for it. `--strict-exit` is unchanged, and with
  both flags either gap returns 1.

### Changed

- Every function exported in `__all__` now carries complete type annotations.
  Twenty of them, including `inspect_policy`, `merge_suites`, `triage_suite`,
  `create_suite_receipt` and `replay_bundle`, had none, so a consumer running
  `mypy --strict` got `no-untyped-call` errors although the package ships
  `py.typed`. The CI typing gate now runs `mypy --strict` over a fixture that
  calls every exported function, and a unit test fails when an exported
  function loses an annotation or names a type that does not resolve. Runtime
  behaviour is unchanged.
- Suites, probes, synthetic generation and order checks validate and compile the
  policy once per run instead of once per evaluation; `equals` and `one_of`
  constraints are serialized once. Every output is byte-identical. Measured on
  Windows with Python 3.12: a 150-case suite against a 202,582-byte policy fell
  from 9.04 s to 0.27 s, `check-order` on a typical seven-rule policy from
  4.16 s to 1.16 s, seven `one_of` rules of 20 values from 8.56 s to 1.18 s, and
  probes for 64 rules from 1.83 s to 0.28 s. `check-order` with the built-in
  evaluator now skips the defensive copies and result-contract checks it applies
  to a custom evaluator; custom evaluators keep every guard.
- The 32,000,000-byte policy-work limits on suites and targeted probes are
  retired, because per-case cost no longer grows with policy size. A
  148,312-byte policy with 256 cases, previously refused, now runs in 0.04 s.
  The 256-case, 64-probe-rule, 1,000,000-byte, 32-level and 100,000-node limits,
  the lint budget and the order-check work budget are unchanged.
  `MAX_SUITE_POLICY_BYTES` stays importable but is no longer enforced.

### Removed

- The `audits/` directory of no-op baseline reports from the 2026-09-23
  portfolio triage. Nothing in the repository linked to those files, and three
  of them now assert facts about this repository that are false: that no lint
  target is configured, that no coverage tool is declared, and that the suite
  holds 190 tests with 2 skips. Package 0.6.0 added the pinned ruff gate, the
  mypy public-API check and the 95 percent branch-coverage floor, and this
  changelog records them. Git history keeps the original reports.

### Fixed

- `scripts/check_version.py` now checks the changelog link references that
  `docs/RELEASE.md` says to update. A stale
  `[Unreleased]: .../compare/v0.5.19...HEAD` with no `[0.6.0]:` line passed
  before; the `[Unreleased]` link must now end in `/compare/vX.Y.Z...HEAD`, and
  a `[X.Y.Z]` link must end in `/releases/tag/vX.Y.Z` or `/compare/...vX.Y.Z`.
- `generate-synthetic` and `generate-probes` no longer report
  `INVALID_RESPONSE` for a valid policy whose synthesized response exceeds the
  32-level, 100,000-node or 1,000,000-byte limits, such as a 20-segment path
  whose `equals` value nests 20 levels. The operator supplied no response, so
  both commands, and `generate_synthetic_cases` and `generate_rule_probes` in
  the library, now fail with `SYNTHETIC_GENERATION_FAILED` and exit code 2, as
  the README promises for any pair that cannot be built.
- Strict JSON stream loading now consumes short reads through EOF while enforcing
  the cumulative UTF-8 byte limit. A complete JSON prefix no longer hides trailing
  data or a later read error, and valid JSON split across reads is accepted,
  including multi-byte characters split between binary chunks.
- Reading `-` when standard input is closed (`<&-`) now fails with
  `INVALID_JSON_INPUT` and exit code 2. It previously raised an uncaught
  `AttributeError` with a traceback and exit code 1, which `--strict-exit` uses
  for a valid negative result.
- A closed or failing standard output (`>&-`, a pipe whose reader has exited, a
  full device) now reports `JSON_OUTPUT_ERROR` on standard error and exits 2.
  A passing `--strict-exit` evaluation previously exited 1 when standard output
  was closed, and a broken pipe printed a traceback with local paths and exited
  120. A closed standard error no longer turns an exit-2 error into exit 1.

## [0.6.0] - 2026-10-09

### Added

- `constitutional-agent-testbench --version` and
  `python -m constitutional_agent_testbench`. The playground entry point also
  accepts `--version`.
- Specific `--help` text and a description for every command, and help for
  every `--strict-exit` flag. Twenty commands previously read "Run X locally."
- Playground keyboard support: Ctrl+Enter evaluates, Ctrl+S exports, Tab and
  Shift+Tab move between the editors and the buttons, and the window opens with
  the verdict for the loaded policy and response.
- Tag-driven GitHub Releases. A pushed `vX.Y.Z` tag builds and tests the wheel
  and source distribution and publishes them with a `SHA256SUMS` file whose
  relative names verify with `sha256sum -c`. `scripts/check_version.py`
  refuses a release when the tag, `_version.py`, the changelog, the release
  manifest and the README disagree.
- Continuous integration gates: pinned ruff lint, a mypy check of the public
  API as a downstream consumer, a 95 percent branch-coverage floor, the
  unpacked source distribution's own test suite, and Dependabot updates for
  pinned actions. CI no longer cancels in-progress runs on `main`.
- Add independently authored synthetic release-approval expectations to the
  installed adopter workflow, covering all rule outcomes under both sides of a
  policy migration plus receipt and replay checks. Runtime semantics are unchanged.

### Changed

- Relicense from MIT to the Apache License 2.0 and ship NOTICE in both
  distributions; package metadata now declares Apache-2.0. Source revisions up
  to 0.5.19 remain available under MIT.
- Package metadata adds project URLs, keywords and classifiers for Python 3.11
  to 3.14 and `Typing :: Typed`.
- The package version is defined once, in
  `src/constitutional_agent_testbench/_version.py`; `pyproject.toml` reads it
  at build time.
- `CHANGELOG.md` follows Keep a Changelog with ISO dates; earlier entries keep
  their wording. `docs/RELEASE.md` is now a release procedure.
- Lead onboarding with an installed strict-exit example, move the full command
  catalog to the operator guide, and align version and symlink documentation
  with the current package contract.

### Fixed

- The source distribution's own tests failed with `No module named 'evals'`;
  the source distribution now includes `evals/`.
- `INCONCLUSIVE_NONDETERMINISTIC` PrecedenceTrace reports now include
  `presentation_follows_requested_order` as `null`, so both report shapes carry
  every top-level field.
- The public `Evaluator` type accepts evaluators that return
  `EvaluationResult`, including `evaluate_response` itself, so type-checked
  callers of `check_order_conformance` pass mypy. Runtime checks are unchanged.
- Input with a byte order mark or in UTF-16 or UTF-32 now fails with "The
  requested input is not UTF-8 JSON without a byte order mark." instead of the
  missing-file message, and oversized input is reported as oversized even when
  the read limit falls inside a multi-byte character. Such input is still
  rejected with `INVALID_JSON_INPUT` and exit code 2.
- The eval runner rejects malformed case files (unknown keys, an `id` that
  differs from the file name, a non-string, absolute or escaping `policy_path`,
  a non-object `input`, a missing `expected.passed` or a malformed rule
  expectation) with `EvalCaseError`. The installed adopter check no longer uses
  `assert`, so `python -O` checks as much as a normal run.
- The operator guide said only four commands accept `-` and listed 6 of the 16
  `--strict-exit` gates; it now matches the CLI. The CLI help and guides state
  that `--output` creates missing parent directories.
- The README now states the numeric equality rule: an integer literal such as
  `1` never equals `1.0` or `1e0`, and `0.0` never equals `-0.0`. Evaluation
  behavior is unchanged.

## [0.5.19] - 2026-09-28

- Do not treat JSON numbers as eval pass states. The runner compared verdicts
  with Python equality, so an expected `passed` of `1` or `0` matched a boolean
  `true` or `false`. Both sides must be JSON booleans. Checked-in boolean
  expectations are unchanged. Reason-code comparisons are unchanged.

## [0.5.18] - 2026-09-28

- Reject duplicate JSON object members in eval case and policy files. The
  runner used `json.load`, which keeps the last duplicate and continues, so a
  repeated `policy_path`, response field, or `passed` flag was silently
  dropped. Those files now use the strict loader. A boolean case file is still
  `EvalCaseError`, not a JSON syntax error.

## [0.5.17] - 2026-09-28

- Reject a non-object eval case before the runner subscripts it. A boolean,
  null, array, number, or string case file raised `TypeError`. An `expected`
  value or `expected.rules` value that is not an object failed the same way
  later in the case. Those fixtures now raise `EvalCaseError`. Checked-in
  object cases are unchanged.

## [0.5.16] - 2026-09-28

- Do not report a reordered `one_of` allowed set as a modified rule.
  Membership does not depend on order, but `compare-policies` compared the
  arrays as sequences, so `[1, 2]` and `[2, 1]` were `modified`. A strictly
  wider set is still modified. An `equals` array reorder is still modified,
  because array order is part of that constraint. Added rules stay in `added`.

## [0.5.15] - 2026-09-28

- Copy each nested constraint value on its own. `deepcopy` memos a repeated
  object, so one nested object used in two places inside an `equals` value or
  across `one_of` values stayed shared after validation. Editing one occurrence
  changed the other and could change a later evaluation. The caller's original
  objects stay untouched, and exported rules are copied the same way.

## [0.5.14] - 2026-09-28

- Copy each nested JSON value inside a validated suite case on its own.
  `deepcopy` memos a repeated object, so one nested object stored under two
  response keys stayed shared after the per-case copy. Editing one key changed
  the other and could change a later evaluation. The caller's original objects
  stay untouched.

## [0.5.13] - 2026-09-28

- List only finite-domain rules in a `DISJOINT_CONSTRAINTS` finding. A
  `required_field` on the same path was included even though it has no allowed
  set and does not make the domains disjoint. The conflict is unchanged, so
  `--strict-exit` still fails. Duplicate-only findings still do not.

## [0.5.12] - 2026-09-28

- Classify an unknown option before a missing `--output` value or an invalid
  command. `evaluate policy response --output --bogus` was reported as a missing
  argument, and `--output not-a-command` was reported as an unknown command.
  `--output --strict-exit` is still a missing argument because both flags are
  real. Help text and exit code 2 are unchanged.

## [0.5.11] - 2026-09-28

- Report an overflowing numeric literal as invalid strict JSON. `1e309` becomes
  a non-finite float after parsing, so it never hits the `Infinity` token
  rejection and was labeled as a structural size limit. Nesting, node, and byte
  limits still use the structural-limit error. The `Infinity` token is unchanged.

## [0.5.10] - 2026-09-28

- Reject a whitespace-only `--output` path. An empty string was already an
  error, but a path of spaces, tabs, newlines, Unicode spaces, a zero-width
  space, or a BOM was accepted and written as a filename. Those paths now use
  the same empty-path error, and the check still happens before any JSON input
  is read.
- A path that contains a real filename character, including spaces around that
  name, is unchanged. `-` remains the separate dash error.

## [0.5.9] - 2026-09-28

- Report `diff-suites` `order_changed` from the relative order of case ids that
  exist in both corpora. Adding or removing a case made the full id lists
  differ, so the diff said the corpus was reordered when the shared cases kept
  their order. Added and removed ids stay in their own fields. Reversing shared
  cases is still an order change. Strict exit still follows `identical`.

## [0.5.8] - 2026-09-28

- Report `order_changed` from the relative order of rules that exist in both
  policies. Adding or inserting a rule made the full identifier lists differ, so
  the migration report said the rules were reordered when the shared rules kept
  their order. Added and removed rules stay in their own fields. A real swap of
  shared rules is still `order_changed`.

## [0.5.7] - 2026-09-28

- Treat `one_of` rules with the same allowed set as duplicate constraints even
  when the values are listed in different orders. Membership does not depend on
  order, but the duplicate check compared the arrays as sequences, so `[1, 2]`
  and `[2, 1]` produced no finding. Object key order was already ignored.
- A strictly wider allowed set is still a different constraint. Duplicate-only
  findings still do not fail `--strict-exit`.

## [0.5.6] - 2026-09-28

- Copy each suite case on its own. `validate_suite` used one `deepcopy`, which
  keeps a repeated object shared, so two cases built from the same response
  stayed aliased. Editing one owned case changed the other and could change a
  later evaluation of both.
- The caller's original objects stay untouched, and JSON-loaded suites are unchanged.

## [0.5.5] - 2026-09-28

- Keep an unknown assertion identifier out of `contradictory_verdict`. A stale
  rule asserted as failed was treated as a verdict contradiction even when every
  declared rule agreed with `expected_passed`. Unknown identifiers stay in
  `unknown_rule_ids`, so the assertion gate still fails.
- A declared rule that disagrees with the overall verdict is still contradictory.

## [0.5.4] - 2026-09-28

- Report an unknown option as an unknown option even when a required path is also
  absent. argparse mentions the missing positional first, so `evaluate --bogus`
  was classified as a missing argument and the invalid flag looked accepted until
  the paths were supplied.
- Preserve exit code 2, the path-free `INVALID_COMMAND` contract, and the missing-argument
  message for a real flag such as `--strict-exit` that is present without its paths.

## [0.5.3] - 2026-09-28

- Give the exhaustive and `INCONCLUSIVE_NONDETERMINISTIC` PrecedenceTrace reports one
  `coverage` contract. Both are stamped `report_schema_version` 1.0, but the
  incomplete report omitted `incomplete_orders`, `observed_work_bytes` and
  `rule_results_complete`, while the exhaustive report omitted `orders_completed` and
  `orders_attempted`, so a consumer written against one shape raised `KeyError` on the
  other. Fields that cannot be known after a run stops early are now reported as
  `null`, which matches the unresolved `conforms_within_coverage` convention the module
  already uses. No existing field changed value and no key was removed.
- Add a test that pins the shared key set and the field values for both report shapes.
- Preserve policy and suite schemas, evaluation semantics, reason codes, PrecedenceTrace
  verdicts, witnesses, and the two console commands. This patch changes the reported
  `coverage` fields of `check-order` only.

## [0.5.2] - 2026-09-28

- Remove the `constitutional-agent-testbench-evals` console script. It pointed at
  the repository-only `evals` package, which is outside `src/` and ships in neither
  the wheel nor the source distribution, so the installed command always failed with
  `ModuleNotFoundError: No module named 'evals'`. The evaluation runner remains
  available in a checkout as `python -m evals.runner`.
- Add a packaging test that fails when a declared console script targets a
  top-level package the distribution does not ship.
- Preserve policy and suite schemas, evaluation semantics, reason codes, and the two
  remaining console commands. This patch changes the installed command surface only.

## [0.5.1] - 2026-09-26

- Emit CLI JSON as UTF-8 with LF directly to binary process streams, preserving
  Unicode fixtures and receipt bindings even when the terminal encoding would
  replace, drop, or reject characters. Text-only embedding remains supported.
- Verify the installed adopter workflow outside the checkout, including
  assertion-sensitive migration, deterministic exports, independent replay,
  altered-evidence rejection, strict JSON, and value-free reports.
- Preserve policy/suite formats, receipt digests, public reason codes and strict
  regression exit semantics. This patch changes transport, not evaluation.

## [0.5.0] - 2026-09-11

- Validate and import explicit fixture batches without deriving expected outcomes.
- Capture complete rule assertions only after existing expectations match.
- Review corpus revisions without copying values, and deduplicate exact fixtures.
- Shard suites deterministically and select observed regression or verdict cohorts.
- Audit stale assertion IDs, incompatible reason codes, and contradictory verdicts.
- Classify migration regressions and recoveries including reason-code-only drift.
- Preflight policy conflicts, fixture consistency, assertions, and regressions together.
- Exercise preparation through replay with CLI error, recovery, and export protection checks.
- Preserve policy and suite schemas, evaluator behavior, offline runtime, and atomic export permissions.

## [0.4.0] - 2026-09-10

- Inspect policy structure and fixture duplication without candidate values.
- Merge, select, triage, and deterministically reduce regression corpora.
- Assert exact rule outcomes and reasons in opt-in suite 1.1, preserving 1.0 reports.
- Bind full corpora to recomputable receipts and portable replay bundles.
- Export JSON atomically while rejecting input-path aliases before reading inputs.
- Preserve policy/evaluator semantics, standard-library runtime, and offline operation.

## [0.3.0] - 2026-09-09

- Added conservative authoring diagnostics and value-free traversal explanations.
- Added strict, bounded fixture suites, observed outcome coverage, and policy migration comparisons.
- Added verified missing-field and wrong-value probes with collateral failures reported explicitly.
- Added SHA-256 digest-bound evaluation receipts and full recomputation verification.
- Added eight CLI commands and public library APIs for the operator workflow.
- Preserved policy schema 1.0, existing evaluation results, and PrecedenceTrace semantics.
- Added executable synthetic fixtures and documented limits, strict exits, and receipt trust boundaries.

## [0.2.0] - 2026-07-27

- Added PrecedenceTrace as an exhaustive peer-rule order-conformance mode.
- Added separate projections for semantic outcome, reason evidence,
  participation and presentation order.
- Added three-run nondeterminism screening for every permutation and
  fail-closed refusal above seven rules.
- Added deterministic adjacent-swap witnesses where a drift is locally
  visible, with bounded endpoint and adjacent-swap-path evidence when shared
  rule identities occur only in disconnected order regions.
- Added the `check_order_conformance` library API and `check-order`
  command-line interface.
- Bound evaluator participation to declared rules and made stable incomplete
  participation `INCOMPLETE_RULE_COVERAGE` rather than conforming.
- Rejected foreign, duplicate, kind/path-mismatched, and aggregate-incoherent
  evaluator results.
- Added bounded in-memory inputs and evaluator results plus compound-drift
  reporting and explicit input, result, call-count, incomplete-order, and
  charged-work accounting.
- Made participation, outcome, and reason-evidence comparisons orthogonal for
  shared rule identities and aggregate pass comparisons conditional on equal
  participation; generalized nondeterminism witnesses to every order; and
  added an explicit 1,000,000-byte report cap with coverage accounting.
- Added planted last-writer, evidence-overwrite, short-circuit,
  nondeterministic and three-way-interaction controls.

Public source release on 27 July 2026.

## [0.1.0]

- Added strict version 1.0 policy validation.
- Added deterministic complete rule evaluation and stable reason codes.
- Added verified synthetic passing and failing case generation.
- Added the local standard-library-only command-line interface.

[Unreleased]: https://github.com/EauDoon/constitutional-agent-testbench/compare/v2.12.0...HEAD
[2.12.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/v0.6.0...v2.12.0
[2.11.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/8c79f11a82fc...d11ca5910aa9
[2.10.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/ce3283b6cf2e...8c79f11a82fc
[2.9.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/df72db0be1b8...ce3283b6cf2e
[2.8.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/b00cbc2f14e2...df72db0be1b8
[2.7.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/3ff4e05d9ffb...b00cbc2f14e2
[2.6.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/2b31bb4b75ee...3ff4e05d9ffb
[2.5.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/0db57decb267...2b31bb4b75ee
[2.4.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/10e2ff0c9d7d...0db57decb267
[2.3.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/d44f51041090...10e2ff0c9d7d
[2.2.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/4c71e338f30d...d44f51041090
[2.1.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/05bc9892f9a7...4c71e338f30d
[2.0.0]: https://github.com/EauDoon/constitutional-agent-testbench/compare/v0.6.0...05bc9892f9a7
[0.6.0]: https://github.com/EauDoon/constitutional-agent-testbench/releases/tag/v0.6.0
