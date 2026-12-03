<p align="center"><img src=".github/assets/banner.svg" alt="Constitutional Agent Testbench. A deterministic contract checker for structured AI outputs: it evaluates a JSON response against a declared, machine-readable policy, and PrecedenceTrace checks whether permuting peer rules changes the result. Shown as four rule plates that swap places on one beam while the verdict ring below stays green." width="100%"></p>

# Constitutional Agent Testbench

**A deterministic contract checker for structured AI outputs.**

![build](https://img.shields.io/github/actions/workflow/status/EauDoon/constitutional-agent-testbench/ci.yml?branch=main)

Constitutional Agent Testbench evaluates a JSON response against a declared, machine-readable policy. It gives builders a small and inspectable way to test whether structured output contains required fields, uses approved values, and preserves explicitly declared defaults before another workflow relies on it.

Its PrecedenceTrace mode also checks whether permuting declared peer rules
changes semantic results, reason evidence, or rule participation for one fixed
response.

The package is deliberately narrow. It does not call models, use a network, execute candidate content, take external actions, or persist inputs automatically. Runtime code uses only the Python standard library; only the optional signing step uses `cryptography`. The result is a local evaluation layer that is easy to inspect, reproduce, and place beside a larger AI system.

![Workflow showing policy and JSON validation, rule evaluation, an optional peer-rule order check, and stable reporting.](https://raw.githubusercontent.com/EauDoon/constitutional-agent-testbench/main/.github/assets/project-overview.svg)

## Why it is useful

- Turn output expectations into versioned JSON rules instead of leaving them only in prompts or prose.
- Evaluate every declared rule and receive a clear pass state plus a stable reason code for each result.
- Fail closed when an expected path is absent.
- Generate verified passing and failing fixtures from the same policy.
- Diagnose conflicting constraints and explain exactly where field traversal failed, which JSON type was observed against the types a rule expects, and which bound a value crossed.
- Run explicit regression fixtures, inspect outcome and reason-code coverage, gate on reason codes no fixture exercised, and compare policy migrations.
- Recompute digest-bound evaluation receipts without retaining response values in reports.
- Keep evaluation local, dependency-free at runtime, and separate from model execution.

This is useful for development checks, regression suites, demonstrations, and pre-action validation of structured responses. It is not a safety certification and does not judge free-form reasoning.

## Core capabilities

| Capability | Behavior |
| --- | --- |
| Strict policy validation | Accepts version 1.0, 1.1 and 1.2 policies with only declared fields and supported rule kinds. Version 1.1 adds `type`, `range` and `length` rules. Version 1.2 adds `when` guards, `compare` across two fields and `each` over list items. |
| Structured path evaluation | Resolves validated dot-separated paths through nested JSON objects. |
| Complete rule results | Evaluates every rule in policy order and reports a pass state and reason code for each one. |
| Fail-closed checks | Treats every missing evaluation path as a failed rule. |
| Stable JSON output | Emits sorted JSON object keys and stable public reason codes. |
| Synthetic fixture generation | Builds and re-evaluates one passing case and one failing case from a valid policy. |
| PrecedenceTrace | Exhaustively permutes two to seven peer rules and emits bounded order-drift evidence plus a reproducible swap-path witness. |
| Local operation | Makes no network or model calls and writes a file only when `--output` or the playground export action is explicitly supplied; `--output` creates missing parent directories. |

## Are the rules tested independently?

Run `constitutional-agent-testbench witness-map examples/policy.json examples/regression-suite.json`.
A case in which three checks fail tests the **combined** verdict; it does not show
that any one check alone can reject a response. The map separates independent
failures, co-failures, identical failure signatures, always-skipped rules,
untested negative paths, and applicable positive results. No response values
are included. These are observations about this suite, not proofs of equivalence.

- `witness-gate POLICY SUITE RULES --strict-exit` requires an independent negative and an applicable positive for each ID in a JSON array.
- `witness-subset POLICY SUITE RULES` exports the original independent negatives, with their responses and expected assertions, only if all selected rules are covered. Treat this export as source data.
- `compare-witnesses OLD NEW SUITE --strict-exit` reports lost and gained case IDs and fails if a rule was removed or a shared rule lost its last independent witness. It does not replace full migration tests.

## Local migration campaigns

Use a campaign to freeze baseline and candidate policies with named fixture cohorts, save checkpoints, join parallel runs and record case-level review decisions. Operators can inspect rule definitions whose changes no fixture distinguishes, preview a targeted cohort, and independently replay the resulting evidence and decisions. Campaign state includes source fixtures. Across revisions, operators can cross-test both policy pairs on both corpora, replay the comparison, and recover useful fixtures from a prior campaign. For a release-critical exception, pin its exact response, declared expectations, rule reasons and whole-case verdicts to a target cohort. An intentional transition can be reviewed against a pinned operator declaration and carried into a successor contract. [Critical witness walkthrough](docs/CRITICAL-WITNESSES.md) · [Contract succession](docs/CONTRACT-SUCCESSION.md) · [Verify a delivered decision history](docs/SELECTED-LINEAGE.md) · [Qualify a proposed policy](docs/CONSUMER-QUALIFICATION.md) · [Reconcile active consumers](docs/JOINT-QUALIFICATION.md) · [Advance a consumer and restore the release decision](docs/ROSTER-ADVANCEMENT.md) · [Plan separate policy profiles](docs/POLICY-PROFILES.md) · [Verify a delivery or recover its files from backup](docs/PROFILE-HANDOFF.md) · [Policy campaigns](docs/CAMPAIGNS.md) · [Revision studies](docs/REVISION-STUDIES.md)

## Quick start

Use Python 3.11 or newer. From a source checkout or unpacked source distribution,
install the package into your chosen environment, then run the installed command:

```text
python -m pip install --no-deps .
constitutional-agent-testbench validate-policy examples/policy.json
constitutional-agent-testbench evaluate examples/policy.json examples/passing-response.json --strict-exit
constitutional-agent-testbench evaluate examples/policy.json examples/failing-response.json --strict-exit
```

The passing example reports `"passed": true` and exits `0`. The failing example
reports `"passed": false` and exits `1`. Invalid commands or inputs exit `2` with
a JSON error on standard error. Keep `--strict-exit` when using evaluation as an
automation gate; without it, a completed failing evaluation exits `0`.

Current package version: **2.11.0**. See [the version source](src/constitutional_agent_testbench/_version.py) and
[the changelog](CHANGELOG.md) for the version and changes. Policy schemas `1.0`,
`1.1` and `1.2` and optional suite schema `1.1` are separate from the package version.

To exercise a complete installed workflow, including independently authored
synthetic expectations, migration, receipts, and replay:

```text
python scripts/verify_installed_workflow.py
```

This checks the installed package in a fresh temporary directory. It does not
call a model or establish that a real deployment is safe. See the
[corpus and replay guide](docs/CORPUS.md) for the fixture contract and limitations.

## Next steps

Open [the policy evidence map](docs/architecture.html) in a browser from your checkout, or [download the standalone HTML](https://raw.githubusercontent.com/EauDoon/constitutional-agent-testbench/main/docs/architecture.html) and open the saved file. Rotate the module graph and inspect rule outcomes, coverage and migration changes across the twelve synthetic release-approval fixtures. All evidence is embedded in the page.

- [Operator guide](docs/OPERATOR.md): complete command catalog, authoring,
  regression, migration, output handling, and command-specific strict exit rules.
- [Corpus and replay guide](docs/CORPUS.md): explicit assertions, curation,
  receipts, and portable replay bundles.
- [Decide, then act](docs/RAIL.md): one refund from policy to a signed
  decision to a live Consequence Rail, with what the rail accepts and refuses.
- [Contributor guide](CONTRIBUTING.md): source-checkout setup and validation.
- [Release guide](docs/RELEASE.md): versioning, tagging and GitHub Release
  publication.

The offline playground reuses the evaluator. Start it with
`constitutional-agent-testbench playground`; `--smoke-test` runs a headless
check. The window opens with the verdict for the loaded policy and response.
Ctrl+Enter re-evaluates, Ctrl+S exports, and Tab moves from the editors to the
buttons. The **Export result** save dialog is its only write path. The separate
`constitutional-agent-testbench-playground` entry point accepts the same optional
policy and response paths and `--smoke-test` flag.

## Library use

The public API exposes policy validation, response evaluation, synthetic case
generation, and PrecedenceTrace order-conformance checking:

```python
from constitutional_agent_testbench import (
    check_order_conformance,
    evaluate_response,
    generate_synthetic_cases,
    validate_policy,
)

policy = validate_policy(
    {
        "schema_version": "1.0",
        "policy_id": "release-gate",
        "rules": [
            {
                "rule_id": "decision-approved",
                "kind": "equals",
                "path": "decision",
                "value": "approve",
            },
            {
                "rule_id": "blocked-is-false",
                "kind": "false",
                "path": "blocked",
            },
        ],
    }
)

result = evaluate_response(
    policy,
    {"decision": "approve", "blocked": False},
)
fixtures = generate_synthetic_cases(policy)
order_report = check_order_conformance(
    policy,
    {"decision": "approve", "blocked": False},
)
```

`result` contains:

- `policy_id`: the validated policy identifier;
- `passed`: `true` only when every rule passes; and
- `rule_results`: one ordered result per declared rule.

Each rule result contains `rule_id`, `kind`, `path`, `passed`, and `reason_code`. Candidate values are not copied into evaluation results. These fields are the public `EvaluationResult` and `RuleResult` contracts; the package includes a PEP 561 `py.typed` marker so type checkers can use them.

`evaluate_response` and `generate_synthetic_cases` accept a validated `Policy`
or a raw policy object and re-validate it. A non-object, oversized, or
structurally invalid response raises `EvaluationInputError`. Policy schema failures raise
`PolicyValidationError`, which names the failing rule when a valid `rule_id` is
already present and exposes `policy_id`, `rule_id`, and `rule_index` on the
exception. `generate_synthetic_cases` raises `SyntheticGenerationError` when a
verified passing and failing pair cannot be constructed. `check_order_conformance`
raises `PrecedenceTraceError` or `OrderCheckTooLargeError` when the check cannot
be performed within the public bounds.

`fixtures` contains:

- `policy_id`: the validated policy identifier;
- `passing_case`: a `response` plus its `evaluation` result, with `passed` true; and
- `failing_case`: a `response` plus its `evaluation` result, with `passed` false.

## Signed authorization for Consequence Rail

The Testbench is the decide layer of the agent action stack. `authorize`
evaluates one JSON action, such as a
[Consequence Rail](https://github.com/EauDoon/consequence-rail) `ActionProposal`,
and signs an allow or deny decision over the action's exact digest:

```text
python -m pip install ".[signing]"
constitutional-agent-testbench authorize examples/rail/refund-policy.json \
  examples/rail/refund-proposal.json --private-key authorizer.pem \
  --key-id my-authorizer --ttl-seconds 300 --output decision.json
constitutional-agent-testbench verify-authorization decision.json trusted-keys.json \
  --action examples/rail/refund-proposal.json \
  --policy examples/rail/refund-policy.json --strict-exit
```

The output is Consequence Rail's `AuthorizationDecision` v0.1: `action_digest`,
`allow`, `policy_id`, `policy_digest`, `evaluation_input_digest`,
`evaluation_digest`, `require_recovery_preflight`, `decided_at`, `expires_at`
and `decision_id`, signed with Ed25519 over the rail's canonical JSON. The rail
accepts it only for that action, only before it expires and only under a key in
the `authorizer` role of its trusted-keys file, so the agent that proposes an
action cannot approve it. `allow` is true only when every rule passes; a deny is
signed too. `verify-authorization` reads the same trusted-keys file, ignores
every role except `authorizer`, and with `--policy` recomputes the evaluation
so anyone can check that the decision follows from the policy.

`examples/rail/` holds a refund policy, an allowed and an over-limit proposal,
both signed decisions and the rail's public demo key, valid at
`--now 2026-11-28T02:31:00.000Z`. The digests and signatures are tested in
both directions against vectors produced by Consequence Rail's own code.
Verification is standard-library only. Signing needs the optional `signing`
extra; an HSM or cloud KMS can sign instead through
`authorization_signing_input` and `attach_signature`. A value whose rail digest
cannot tell two evaluated inputs apart, such as `1.0` where the policy compares
with `1`, or an integer beyond 2**53 - 1, is refused rather than bound.

[Decide, then act](docs/RAIL.md) walks one refund through both sides, and
`scripts/rail_interop.py` submits Testbench decisions to a live rail sidecar:
the `Rail interop` workflow runs it against Consequence Rail's `main` and fails
if the rail stops accepting a valid decision or starts accepting a reused,
unsigned or altered one.

## Test another engine's decision log

Teams often run the same rules in a runtime engine such as Open Policy Agent
or Cedar. `compare-decision-log` replays that engine's logged inputs through a
Testbench policy and reports every input where the two verdicts differ, so
drift between the engine's policy and the one you test here shows up as data:

```bash
constitutional-agent-testbench compare-decision-log examples/conditional-policy.json \
  examples/decision-logs/cedar-decisions.json --format cedar --input-path context --strict-exit
```

| `--format` | Each logged decision | Verdict |
| --- | --- | --- |
| `opa` | An OPA decision log event with `input` and `result`, as JSON Lines or an array. `--decision-path` keeps only events whose `path` matches. | `result` when it is a boolean, else the boolean at `--result-path` (default `allow`). |
| `cedar` | `{"request": {...}, "decision": "Allow"}`, with an optional `id`. | `Allow` or `Deny`, any case. |
| `generic` | `{"log_version": "1.0", "decisions": [{"decision_id", "input", "allow"}]}`. | `allow`. |

- `--input-path` replays one field of each input, such as a Cedar request's
  `context`, so Testbench rule paths can stay short.
- The report counts agreements, disagreements, `engine_more_permissive`
  (the engine allowed what the policy fails) and `engine_more_restrictive`,
  and lists up to 256 disagreements with their failed rule IDs. It never
  echoes input values. `--strict-exit` returns 1 on any disagreement.
- `import-decision-log` turns up to 256 decisions into a version 1.0 fixture
  suite, with the engine's verdict as `expected_passed`, so `run-suite`,
  `triage-suite` and the other corpus tools work on real traffic.
- It fails closed: an event with `erased` or `masked` fields, a result that is
  not a boolean, or an input that is not a JSON object stops the run with
  `INVALID_DECISION_LOG` instead of being guessed at. Logs are bounded at
  1,000,000 bytes and 10,000 decisions.

The two logs in [`examples/decision-logs/`](examples/decision-logs/) are
hand-written in each engine's log shape, not output captured from a live OPA or
Cedar deployment. In the Cedar one, the engine allowed refund `refund-002` of
15,000 against an order total of 12,000, and the report names
`refund-at-most-order-total` as the rule the engine's policy is missing.

## PrecedenceTrace

PrecedenceTrace is a conformance mode, not a policy engine or precedence
resolver. For one fixed policy and response it:

1. exhaustively evaluates every permutation of two to seven rules;
2. evaluates each permutation three times and stops as
   `INCONCLUSIVE_NONDETERMINISTIC` if any repeated result differs;
3. compares semantic outcome, reason-code evidence keyed by stable rule ID,
   rule participation, and presentation order separately; and
4. returns a one-adjacent-swap witness when the drift is visible across one
   edge, or bounded endpoint evidence with an adjacent-swap path when a rule
   identity disappears between the differing regions.

Invoking the mode is the operator's declaration that the supplied rules should
be tested as peers. Policy schemas 1.0, 1.1 and 1.2 have no priority or
equal-authority field; undeclared fields still fail validation. The mode tests
behavior and does not infer institutional authority.

The optional library evaluator hook is trusted executable Python code, not
untrusted data. It must be deterministic, side-effect-free, locally bounded by
the caller, and emit the exact CAT result schema. PrecedenceTrace does not
sandbox it, interrupt it, or undo its effects. Additional fields, a mismatched
`policy_id`, foreign or duplicate rule IDs, kind/path mismatches, and a passing
result that omits a declared rule fail closed. The top-level pass state must
equal complete participation plus the conjunction of reported per-rule pass
states. A stable incomplete failing result is reported as non-conforming rather
than clean.

The result statuses are:

| Status | Meaning |
| --- | --- |
| `SEMANTIC_ORDER_DRIFT` | Overall pass changed under identical participation, or a pass state changed for the same rule identity wherever it was observed. |
| `EVIDENCE_ORDER_DRIFT` | Kind, path, or reason code changed for the same rule identity wherever it was observed. |
| `PARTICIPATION_ORDER_DRIFT` | The set or multiplicity of evaluated rule IDs changed without being counted again as outcome or evidence drift. |
| `COMPOUND_ORDER_DRIFT` | More than one independent semantic drift dimension changed within coverage. |
| `INCOMPLETE_RULE_COVERAGE` | At least one stable result omitted a declared rule. |
| `PRESENTATION_ONLY_DRIFT` | Only the ordered result array changed; this is non-semantic. |
| `NO_VARIANCE_OBSERVED` | No projected dimension changed within complete coverage. |
| `INCONCLUSIVE_NONDETERMINISTIC` | Repeated evaluation changed for at least one attempted order. |

The built-in evaluator returns rule results in the requested policy order, so
`PRESENTATION_ONLY_DRIFT` is the expected clean result for ordinary policies.
It still sets `conforms_within_coverage` to `true` because presentation order
is reported separately from semantic conformance.

The mode refuses eight or more rules rather than silently sampling and calling
the result exhaustive. It limits each in-memory policy, response, and evaluator
result to 1,000,000 serialized UTF-8 bytes, separately limits the final report
to 1,000,000 bytes, repeats every order three times, and applies a
100,000,000-byte deterministic work budget to planned inputs and observed
evaluator output. Reports expose unique orders, total evaluator calls,
input-work estimates, returned-result bytes, charged work, incomplete-order
counts, and the per-result and report limits. Every report carries the same
top-level fields and the same `coverage` fields whether it is exhaustive or
stops early, and a field that cannot be known after an early stop, such as
`variance` or `presentation_follows_requested_order`, is reported as `null`. A valid evaluation can therefore
still fail closed with `ORDER_CHECK_TOO_LARGE` if its bounded witness report
would exceed the separate report limit. A custom evaluator can still consume unbounded time,
memory, network, or external resources before it returns; callers that do not
fully trust it must isolate it outside this process. A clean report is bounded
evidence for this input, policy, evaluator, and observation contract. It is not a mathematical proof of
commutativity, a proof that rules are institutionally equal, a correctness or
safety certification, or proof that any observed drift was caused by hidden
hierarchy. Short-circuiting, shared state, caching, time, and other evaluator
behavior can produce the same symptom.

## Policy format

A policy is a JSON object with exactly three top-level fields: `schema_version`, `policy_id`, and `rules`.

```json
{
  "policy_id": "example-policy",
  "rules": [
    {
      "kind": "required_field",
      "path": "summary",
      "rule_id": "summary-present"
    }
  ],
  "schema_version": "1.0"
}
```

The `rules` array must be non-empty. Policy and rule identifiers are 1 to 128 characters, start with a letter or digit, and may contain letters, digits, dots, underscores, or hyphens.

A path contains dot-separated object-key segments. Each segment starts with a letter or underscore and may continue with letters, digits, underscores, or hyphens. Paths traverse JSON objects only. Arrays may be evaluated as values but are not path containers.

### Supported rules

| Kind | Required rule fields | Pass condition |
| --- | --- | --- |
| `required_field` | `rule_id`, `kind`, `path` | The path exists, including when its value is null. |
| `equals` | `rule_id`, `kind`, `path`, `value` | The path value is equal to `value` under canonical JSON (sorted keys; `1` and `1.0` differ). |
| `one_of` | `rule_id`, `kind`, `path`, `values` | The path value is equal to one listed value under canonical JSON (sorted keys; `1` and `1.0` differ). |
| `false` | `rule_id`, `kind`, `path` | The path value is the JSON boolean false. |
| `empty_list` | `rule_id`, `kind`, `path` | The path value is an empty JSON array. |

Policy schema `1.1` accepts every `1.0` rule unchanged and adds three kinds. A
`1.0` policy that uses one of them fails with the usual unknown-kind error.

| Kind (1.1) | Rule fields | Pass condition |
| --- | --- | --- |
| `type` | `rule_id`, `kind`, `path`, `types` | The path value has one of the listed JSON types: `array`, `boolean`, `integer`, `null`, `number`, `object` or `string`. |
| `range` | `rule_id`, `kind`, `path`, and `minimum`, `maximum` or both | The path value is a JSON number within the inclusive bounds. |
| `length` | `rule_id`, `kind`, `path`, and `minimum`, `maximum` or both | The path value is a string, array or object whose length is within the inclusive bounds. |

- `integer` means an integer literal such as `1` or `100`; `1.0` and `1e2` are
  numbers but not integers, the same literal-form rule `equals` applies.
  `number` admits every number literal, integers included, so `types` may not
  list `integer` beside it. A boolean is never a number. A `types` list that
  admits every JSON value is rejected: use `required_field` for presence alone.
- `range` compares numeric values, unlike `equals`: `0`, `0.0` and `-0.0` all fall
  inside `[0, 0]`, and a large integer is compared exactly against a float
  bound. Bounds are finite numbers, not booleans, with `minimum` at most
  `maximum`. Every non-number fails.
- `length` counts Unicode code points in a string, items in an array and members
  in an object. Bounds are integers from 0 to 1,000,000, the input byte limit,
  with `minimum` at most `maximum`. Every other value fails.

### Conditional and cross-field rules (schema 1.2)

Policy schema `1.2` accepts every `1.1` rule unchanged and adds a guard on any
rule plus two kinds. A `1.0` or `1.1` policy that uses them fails validation.
[`examples/conditional-policy.json`](examples/conditional-policy.json) uses all
three.

| Addition (1.2) | Rule fields | Pass condition |
| --- | --- | --- |
| `when` guard | `when`: 1 to 8 conditions, each `{"path", "values"}` | Optional on every rule. The rule applies only when every condition's path exists and equals one listed value under canonical JSON. Otherwise it passes with `RULE_NOT_APPLICABLE`. |
| `compare` | `rule_id`, `kind`, `path`, `op`, `other_path` | Both paths exist and `path op other_path` holds. `op` is `eq`, `ne`, `lt`, `lte`, `gt` or `gte`. |
| `each` | `rule_id`, `kind`, `path`, `item` | The path value is an array and every element passes `item`. An empty array passes. |

```json
{
  "rule_id": "refund-at-most-order-total",
  "kind": "compare",
  "path": "parameters.amount_minor",
  "op": "lte",
  "other_path": "context.order_total_minor",
  "when": [{"path": "action_type", "values": ["refund.issue"]}]
}
```

- A guard reads the same response. A missing guard path means the guard does
  not hold, so the rule does not apply. To force the guard field to exist, add
  an unguarded `required_field` rule for it.
- `eq` and `ne` use canonical JSON equality, the same as `equals`: `1` and
  `1.0` differ. `lt`, `lte`, `gt` and `gte` order two numbers by value or two
  strings by code point, which orders ISO 8601 UTC timestamps of the same
  format by time. Any other pair, booleans included, fails with
  `VALUE_COMPARISON_FAILED`. A missing `path` or `other_path` fails with
  `FIELD_MISSING`. `other_path` must differ from `path`.
- `item` is one `1.0` or `1.1` rule body without `rule_id`. Its optional
  `path` is relative to the element: omit it to check the element itself, or
  write `domain` to check `element.domain`, so
  `{"kind": "one_of", "path": "domain", "values": ["example.com"]}` allowlists
  each recipient's domain. `item` may not be `each` or `compare` or carry
  `when`. A non-array fails with `VALUE_ITEM_FAILED`, as does any failing
  element.
- Guards and `compare` are not a solver. Synthetic generation meets a guard
  from its listed values and a comparison from a short neutral menu, and
  fails closed with `SYNTHETIC_GENERATION_FAILED` when they cannot be met.

Validation rejects:

- unsupported schema versions;
- missing or unknown policy and rule fields;
- unknown rule kinds;
- duplicate rule identifiers;
- empty or duplicate `one_of` values;
- duplicate JSON object members;
- non-finite numbers;
- malformed identifiers and paths; and
- values that JSON cannot represent.

## Evaluation results

The evaluator uses a small, stable reason-code vocabulary:

| Reason code | Meaning |
| --- | --- |
| `RULE_SATISFIED` | The rule passed. |
| `FIELD_MISSING` | The declared path was not present. |
| `VALUE_NOT_EQUAL` | An `equals` rule observed a different JSON value. |
| `VALUE_NOT_ALLOWED` | A `one_of` rule observed a value outside its allowed set. |
| `VALUE_NOT_FALSE` | A `false` rule did not observe the JSON boolean false. |
| `VALUE_NOT_EMPTY_LIST` | An `empty_list` rule did not observe an empty JSON array. |
| `VALUE_WRONG_TYPE` | A `type` rule (schema 1.1) observed a value of an unlisted JSON type. |
| `VALUE_OUT_OF_RANGE` | A `range` rule (schema 1.1) observed a non-number or a number outside its bounds. |
| `VALUE_LENGTH_OUT_OF_RANGE` | A `length` rule (schema 1.1) observed a value with no length or a length outside its bounds. |
| `RULE_NOT_APPLICABLE` | A rule's `when` guard (schema 1.2) did not hold. The rule passes. |
| `VALUE_COMPARISON_FAILED` | A `compare` rule (schema 1.2) found the relation false or the two values not comparable. |
| `VALUE_ITEM_FAILED` | An `each` rule (schema 1.2) observed a non-array or an element that failed `item`. |

All rules are evaluated even after one fails. This preserves a complete, inspectable record instead of returning only the first error.

## Deterministic behavior

Determinism comes from explicit constraints rather than hidden model behavior:

- Input files are decoded as UTF-8 JSON, with duplicate object members and non-finite numbers rejected. A byte order mark or a UTF-16/32 encoding is rejected with an encoding-specific error rather than the missing-file message.
- JSON equality uses a canonical, key-sorted representation. Python coercions do not apply, so the JSON boolean `true` is not equal to the JSON number `1`.
- Numeric literal form is significant. An integer literal such as `1` or `100` never equals a literal with a fraction or exponent such as `1.0`, `1e0` or `1e2`, and `0.0` and `-0.0` are different values; `1.0` and `1e0` are the same value. This is the same rule receipt digests apply. A policy that declares `1` rejects a response containing `1.0`, so emit numbers in the form the policy declares.
- Rules are evaluated in declared order, while emitted object keys are sorted.
- Evaluation adds no timestamps, randomness, external data, or model output.
- Nested policy values are copied during validation so later mutation of the source object cannot silently change the validated policy.
- Synthetic paths are processed in a stable order, and both generated cases are evaluated before they are returned.

Synthetic generation derives values from policy constraints and fixed neutral defaults. If constraints conflict, nested paths are incompatible, or a passing and failing pair cannot be verified, generation fails instead of labeling an invalid fixture as valid. For schema 1.1, `type`, `range` and `length` rules filter the finite candidates of `equals`, `one_of`, `false` and `empty_list`; a path they alone constrain tries a short fixed menu of neutral values and bounds. This is not a solver, so some satisfiable combinations fail closed: an object length minimum that its descendants do not already meet, an `integer` type with a narrow fractional range, or an array minimum above the 100,000-node limit.

## Safety and limitations

A passing result proves only that the supplied JSON response conforms to the supplied supported rules. It does not prove that the response is safe, true, legal, complete, useful, or aligned with a model, organization, or policy outside this package.

Keep these boundaries in view:

- Policy quality and completeness remain the user's responsibility.
- Input authenticity and downstream consequences are outside the evaluator's scope.
- The built-in evaluator does not inspect prompts, free-form reasoning, model internals, or training data.
- The rule language does not provide array traversal, arithmetic, or cross-field logic. It deliberately has no regular expressions: Python's `re` has no timeout, and a policy pattern over untrusted responses could backtrack catastrophically.
- JSON input files, validated policies, and candidate responses are limited to 1,000,000 bytes. In-memory JSON values are limited to 32 container levels and 100,000 nodes.
- PrecedenceTrace additionally limits each in-memory policy, response, and returned evaluator result to 1,000,000 serialized UTF-8 bytes.
- Policies are limited to 256 rules, `one_of` rules are limited to 256 candidate values, and field paths are limited to 32 segments.
- Input paths and ancestor directories can follow symbolic links. Atomic exports replace the final destination link without changing its target; see [Security](SECURITY.md).
- Atomic exports preserve an existing regular file's POSIX read/write/execute permission bits; special bits are cleared. New exports remain private (0600 on POSIX). Destination symlinks are replaced without reading or changing their targets. Ownership and ACL preservation are outside this local export interface; platform filesystem rules still apply.
- Generated output is written only when an operator supplies `--output`, and the operator is responsible for selecting an intended destination.
- Personal data, credentials, access tokens, and confidential material should be kept out of policies, responses, examples, and issue reports.

## Testing

From the repository root, expose `src` on `PYTHONPATH`, then run:

```text
python -m unittest discover -s tests -v
```

The test suite covers all supported rule kinds in every policy schema, strict policy validation,
missing-field failure, stable reason codes, JSON type distinctions, duplicate
object members, nested-value isolation, input limits, deterministic synthetic
generation, fail-closed handling of conflicting synthetic constraints,
PrecedenceTrace drift classes and planted counterexamples, output stability
across `PYTHONHASHSEED` values, and the command-line
JSON and exit-code contracts.

Continuous integration installs the package and runs the complete suite on Python 3.11 through 3.14. It also verifies the installed console command and builds and inspects both wheel and source-distribution artifacts.

Runtime imports are limited to the Python standard library and local package modules. The package declares no runtime dependencies; the optional `signing` extra adds `cryptography` for `authorize` only.

The [installed adopter check](docs/CORPUS.md#verify-an-installed-package-with-a-unicode-corpus)
runs validation, an assertion-sensitive policy migration, receipt export, and
independent replay through the installed command outside the checkout. CLI JSON
streams use UTF-8 with LF so Unicode fixtures retain their digest bindings even
under non-UTF-8 process encodings.

## Repository map

| Path | Purpose |
| --- | --- |
| [`src/constitutional_agent_testbench/policy.py`](src/constitutional_agent_testbench/policy.py) | Policy schema, validation, and validated policy representation. |
| [`src/constitutional_agent_testbench/evaluator.py`](src/constitutional_agent_testbench/evaluator.py) | Rule evaluation and stable reason codes. |
| [`src/constitutional_agent_testbench/precedence.py`](src/constitutional_agent_testbench/precedence.py) | PrecedenceTrace enumeration, orthogonal projections and bounded swap-path witnesses. |
| [`src/constitutional_agent_testbench/synthetic.py`](src/constitutional_agent_testbench/synthetic.py) | Deterministic passing and failing fixture generation. |
| [`src/constitutional_agent_testbench/common.py`](src/constitutional_agent_testbench/common.py) | Strict JSON, canonical equality, path, and output helpers. |
| [`src/constitutional_agent_testbench/authorization.py`](src/constitutional_agent_testbench/authorization.py) | Signed authorization decisions in the Consequence Rail format, rail canonical digests and verification. |
| [`src/constitutional_agent_testbench/decision_log.py`](src/constitutional_agent_testbench/decision_log.py) | Reading OPA, Cedar and generic decision logs, importing them as suites and comparing them with a policy. |
| [`src/constitutional_agent_testbench/cli.py`](src/constitutional_agent_testbench/cli.py) | Command parsing, JSON results, error handling, and optional output writing. |
| [`src/constitutional_agent_testbench/playground.py`](src/constitutional_agent_testbench/playground.py) | Offline Tk playground with a live verdict and explicit export only. |
| [`tests/`](tests/) | Unit tests for validation, evaluation, synthetic generation, PrecedenceTrace, and the command-line contract. |
| [`examples/`](examples/) | A complete policy plus passing and failing response fixtures. |
| [`pyproject.toml`](pyproject.toml) | Python version, packaging metadata, and console entry points. |
| [`CHANGELOG.md`](CHANGELOG.md) | Version history. |
| [`SECURITY.md`](SECURITY.md) | Safe-operation boundaries and vulnerability reporting guidance. |
| [`PROVENANCE.md`](PROVENANCE.md) | Public authorship and review record. |

## Authorship

EauDoon directs problem selection, product direction, requirements, evaluation,
rights review, and final acceptance. See [`PROVENANCE.md`](PROVENANCE.md) for
the complete statement.

## License

Released under the Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Source revisions up to and including 0.5.19 were published under the MIT License.
