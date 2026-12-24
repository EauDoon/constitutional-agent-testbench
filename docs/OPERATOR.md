# Local policy operator workflow

See the [corpus guide](CORPUS.md) for a complete executable curation,
assertion, receipt, replay, and atomic-export workflow.

## Command catalog

Use the installed `constitutional-agent-testbench` command after
`python -m pip install --no-deps .`. For source-only development, set
`PYTHONPATH=src` and use `python -m constitutional_agent_testbench` instead.
`constitutional-agent-testbench --version` prints the installed package version.

| Command | Purpose |
| --- | --- |
| `draft-policy` | Draft a policy that accepts every response in a JSON array you supply. |
| `validate-policy` | Validate a policy and report its identifier and schema version. |
| `evaluate` | Evaluate a response and return the overall result plus every rule result. |
| `check-order` | Run PrecedenceTrace against one fixed response and two to seven declared peer rules. See [rule order](RULE-ORDER.md). |
| `generate-synthetic` | Produce a verified passing and failing case, either on standard output or in an explicitly selected file. |
| `playground` | Open the desktop playground, export the browser playground with `--export-html`, or run a headless smoke check. |
| `lint-policy` | Identify exact-path conflicts, incompatible descendants, and duplicate constraints. |
| `explain` | Show absent members, non-object parents, observed and expected JSON types and violated bounds without copying candidate values. |
| `generate-probes` | Produce verified per-rule mutations and an executable fixture suite. |
| `run-suite` | Compare every fixture result with its explicit expected pass state. |
| `suite-coverage` | Count observed pass/fail outcomes and reason codes for each rule, and list reachable reason codes no case produced. |
| `compare-policies` | Show definition changes and fixture impact between two independently evaluated policies. |
| `create-receipt` | Bind policy and response digests to their deterministic evaluation. |
| `campaign-create` through `campaign-compare` | Freeze a migration campaign, join cohort checkpoints, review changes and replay a closeout. [Campaign guide](CAMPAIGNS.md) |
| `verify-receipt` | Recompute and compare the complete receipt against supplied inputs. |
| `inspect-policy` / `inspect-suite` | Inventory paths or detect duplicate inputs and conflicting assertions without values. |
| `merge-suites` / `select-suite` | Combine corpora safely or select exact case IDs. |
| `triage-suite` / `reduce-suite` | Diagnose regressions or retain a deterministic subset preserving observed evidence. |
| `create-suite-receipt` / `verify-suite-receipt` | Bind and recompute whole-corpus evidence. |
| `validate-suite` / `import-responses` | Validate fixture syntax or import response arrays with explicit verdict expectations. |
| `capture-assertions` / `audit-assertions` | Capture matching observed rule results or audit assertion intent against a policy. |
| `select-regressions` | Export new migration failures for replay. Use `--by-assertion` to catch new mismatches in already failing cases. |
| `select-changes` | Export incoming additions and edits, or use `--removed` to replay deleted originals. |
| `diff-suites` / `deduplicate-suite` | Review corpus edits without values or retain the first exact fixture duplicate. |
| `shard-suite` / `select-outcomes` | Split executable suites or select observed verdict and regression cohorts. |
| `migration-expectations` / `check-suite` | Gate expectation regressions or combine policy and fixture preflight checks. |
| `create-replay` / `replay` | Create and independently check portable JSON replay bundles. |
| `authorize` | Evaluate one action and sign an allow or deny decision bound to its exact digest, in the Consequence Rail `AuthorizationDecision` v0.1 format. Needs the optional `signing` extra. |
| `verify-authorization` | Check a signed decision against the authorizer role of a trusted-keys document, its action binding, its validity window and, with `--policy`, a recomputed evaluation. |
| `compare-decision-log` | Replay an OPA, Cedar or generic decision log through a policy and report where the engine's verdicts and the policy's differ, without input values. See [decision logs](DECISION-LOGS.md). |
| `import-decision-log` | Turn up to 256 logged decisions into a version 1.0 suite with the engine's verdict as `expected_passed`. |

Operational results and controlled errors are JSON with sorted object keys;
help remains plain text. `evaluate` and `run-suite` also accept `--format text`,
`markdown` or `junit`; the [CI guide](CI.md) compares them. JSON is the stable contract.

Unknown commands or options and missing or extra arguments return
`INVALID_COMMAND`. The message names the option or argument to correct and never
echoes what was typed. `INVALID_JSON_INPUT` adds `argument`, the command argument
that could not be read, and `line` and `column` when the parser stopped at a known
position. It never includes a path or input content.

Every JSON input argument of every command except `playground` accepts `-` for
bounded strict JSON on standard input. At most one input argument may use
standard input. The same 1,000,000-byte and structural limits apply to files and
standard input. `--output` selects a file, does not accept `-`, and creates any
missing parent directories; playground inputs are file paths only.

File arguments must refer to regular files (symlinks to regular files are accepted).
Named pipes, devices and directories are rejected without reading; use the explicit
`-` stdin input for pipelines. Inputs must be UTF-8 without a byte order mark. On Windows, PowerShell 5.1
`Out-File` and the `>` redirection write UTF-16 with a byte order mark, which is
rejected as `INVALID_JSON_INPUT` with a message naming the encoding. Use
PowerShell 7 `Set-Content -Encoding utf8NoBOM`, or let the command write its
result with `--output`.

For `evaluate` and `check-order`, a completed nonconformance result returns `0`
unless `--strict-exit` is supplied. With it, conformance returns `0`, valid
nonconformance or drift returns `1`, and invalid or unresolved input returns `2`.
Other commands have the command-specific gates described below. Inspect the JSON
result as well as the exit status.

## Corpus inspection and curation

`reduce-suite POLICY SUITE` returns an executable subset, retaining every observed
rule/pass/reason combination, verdict/expectation category, and every mismatching
fixture. A greedy algorithm breaks ties by original order; final cases retain
source order. It supports up to 256 rules. It is deterministic, not a globally
minimal suite or a guarantee about unobserved inputs. Responses are included.

Use `triage-suite POLICY SUITE --group-assertions` to find repeated assertion
mismatches across cases. Each group names the rule, expected reason, actual
reason and case IDs in input order. A null actual reason means the rule is
absent. Unexpected passes stay visible even with no observed rule failures.
Add `--explain-assertions` for details in each case.

`triage-suite POLICY SUITE --strict-exit` reports only cases whose explicit
expectations failed, groups their actual failures by rule/path/reason, and retains
unexpected passes and rule-assertion mismatches. It omits response values. Strict
exit follows regression expectations, not whether all responses passed policy.

`select-suite SUITE SELECTION` creates a focused executable corpus from a JSON
array of exact case IDs. It preserves source order and rejects unknown IDs,
duplicates, or an empty selection. The result includes selected response values.
Use this to reproduce a named case without editing the original fixture file.

`merge-suites LEFT RIGHT` appends same-version suites in input order, returning a
directly executable suite. Duplicate IDs fail by default. Use `--skip-identical`
to retry exact overlaps or `--apply-expectations` to apply reviewed verdicts and
named assertions to matching cases. See [merge modes](CORPUS.md#retry-an-import-or-apply-a-review).
The combined size and case limits still apply.
This output includes original responses, so export only to an intended destination.

`inspect-suite SUITE --strict-exit` identifies repeated canonical responses and
conflicting expectations without exposing response content or hashes. Strict exit
is 1 for conflicting expectations. JSON booleans and numbers remain distinct.
Duplicates with identical assertions are informational, not a failing gate.

`inspect-policy POLICY` inventories rule kinds, exact paths, and declared ancestor
relationships without displaying constraint values. The library equivalent is
`inspect_policy`. Inspection supports up to 256 rules and a 1,000,000-byte
formatted report; exceeding a workflow bound fails closed with `INVALID_WORKFLOW`.

Authoring and regression tools use the same evaluator for policy schemas 1.0,
1.1 and 1.2. The [policy format](POLICY.md) lists every rule kind and reason code. A rule whose schema 1.2 `when` guard does not hold passes with
`RULE_NOT_APPLICABLE`, so suite assertions and coverage treat that code as a
pass. All rules still participate. Input content never selects authority,
executes an action, or overrides another policy. Runtime dependencies remain
limited to Python's standard library.

## Draft a policy from accepted responses

`draft-policy RESPONSES` reads a JSON array of 1 to 256 response objects and returns
a schema 1.1 policy that accepts all of them. It checks each response against the
draft before it writes anything.

```text
constitutional-agent-testbench draft-policy accepted.json --policy-id release-gate --output policy.json
constitutional-agent-testbench draft-policy accepted.json --with-notes
```

- Only a field present in every response gets a rule. A field inside an object
  replaces a rule for the object itself.
- With fewer than four responses, the draft declares presence and type only.
- With four or more, a field that is always `false` or always `[]` gets that rule.
  Text with at most eight distinct values, each seen at least twice, becomes an
  allowed set.
- Numbers get a type and no range, because a sample cannot show where a limit is.

`--with-notes` wraps the policy as `policy` and adds the fields seen in some
responses only, the parents of keys that a policy path cannot name, and whether
values were considered. A draft describes the sample. Read every rule, then add the
limits and conditions that you know and the sample cannot show. A draft contains
values from your responses.

## Author and debug

```text
constitutional-agent-testbench lint-policy examples/policy.json --strict-exit
constitutional-agent-testbench explain examples/policy.json examples/failing-response.json
constitutional-agent-testbench generate-probes examples/policy.json
```

Lint reports duplicate constraints, disjoint finite domains at identical paths,
and a finite ancestor domain with no candidate satisfying all declared descendants.
It does not rewrite rules or prove satisfiability when it finds no conflicts.
Explanations distinguish a missing object member from a non-object parent. Each
also lists `expected_types`, the JSON types that could satisfy the rule, derived
from the policy alone (`null` for `required_field`, which accepts any type;
`number` brings in `integer`). When the path resolves, `observed_type` names the
type found there, so an observed type outside `expected_types` diagnoses a type
failure, such as `0` under a `false` rule. A failed `each` rule adds
`failed_item_count` and `failed_items`, the zero-based positions of up to 20 items
that broke the rule. A `compare` rule also resolves its second path, in
`other_resolution` with `other_at` or `other_observed_type`, so `FIELD_MISSING` says
which side is absent. A failed schema 1.1 `range` rule on a
number, or `length` rule on a string, array or object, adds `violated_bound`:
`minimum` or `maximum`. Explanations include declared paths, rule identifiers and
type names, but no response or constraint values, lengths or digests.

Probes start from a verified synthetic pass, then remove each rule's field and,
where applicable, substitute a verified disallowed value. Each probe records all
failed rules, so related-path collateral failures remain visible. The `suite`
member is directly accepted by `run-suite`; the entire probe bundle is not a suite.
Generated responses can contain declared policy values. They are synthetic
fixtures, not evidence of model behavior, independent rule isolation, or safety.

## Run regression fixtures and inspect gaps

Suite version `1.1` optionally adds `expected_rules` to each case, mapping rule IDs
to `{"passed": false, "reason_code": "FIELD_MISSING"}` assertions. Each assertion
requires both fields and a consistent public reason code. Omitted rules are not
asserted. `run-suite` reports `rule_assertion_mismatches` and fails the expectation
when an asserted rule disappears or its outcome/reason differs, even when the
overall expected failure still occurs. This also participates in strict exit and
migration expectation reports. Version 1.0 inputs and result shapes are unchanged.
An empty assertion map asserts only the overall verdict. Same-version curation
preserves assertions; changing suite versions is an explicit authoring decision.

```text
constitutional-agent-testbench run-suite examples/policy.json examples/regression-suite.json --strict-exit
constitutional-agent-testbench suite-coverage examples/policy.json examples/regression-suite.json --strict-exit
constitutional-agent-testbench suite-coverage examples/policy.json examples/regression-suite.json --strict-reasons
constitutional-agent-testbench compare-policies examples/policy.json examples/migration-policy.json examples/regression-suite.json
```

A version 1.0 suite is exactly `{"suite_version":"1.0","cases":[...]}`. Each case has exactly
`case_id`, `response`, and boolean `expected_passed`. Case identifiers must be
unique, start with an ASCII letter or digit, and contain only letters, digits,
periods, underscores, or hyphens (maximum 128 characters). Responses must be
objects. Expected failure is a successful regression assertion when the response
fails evaluation. Unknown fields, duplicate JSON members, and truthy numeric
expectations are rejected.

Policy comparisons include `case_count`, `rule_result_changed_case_count` (cases with
any changed per-rule result), and `stable_verdict_changed_results` (their case IDs
when the overall pass/fail verdict did not change). A still-failing fixture can
hide a regression in a different rule. Added/removed rules and changed result
metadata count too; these are review signals, not proof of a behavioral regression.
A pure rule reorder does not count as a changed per-rule result.

Coverage counts observed outcomes, even when a fixture expectation was wrong.
An unexercised outcome is a corpus gap, not evidence that the rule is unreachable.
Pass and fail counts alone can hide a gap: a corpus whose only failing case is
`{}` fails every rule with `FIELD_MISSING`, so no value check ever runs. Each rule
row therefore carries its `kind` and `unexercised_reason_codes`, the reason codes
its kind can emit (`RULE_SATISFIED`, `FIELD_MISSING` and the kind's own failure
code; `required_field` has only the first two) that no case produced. Every
listed code is reachable for every valid rule. The report adds
`rules_with_all_reason_codes` and `rules_missing_reason_codes`. `--strict-reasons`
returns 1 when any rule has such a gap, a stricter gate than `--strict-exit`;
with both flags, either gap returns 1.

Two case IDs can exercise the same response. Check how many distinct responses
support each observed rule and reason before trimming a suite.

```sh
constitutional-agent-testbench suite-coverage policy.json current.json --min-distinct 2
constitutional-agent-testbench reduce-suite policy.json current.json --min-distinct 2 --output reduced.json
```

Coverage reports `distinct_reason_counts` per rule and exits 1 if
`underrepresented_reasons` lists any shortfalls. Object key order, case IDs
and expectations do not distinguish responses. Any difference in the canonical
response counts, including fields outside the rule. These counts measure
fixture variety only. Add `--strict-reasons` to check missing reasons as well.
With `--baseline`, the minimum applies to the current suite. Run restoration
separately.

Reduction keeps every mismatch, then chooses responses covering the most
remaining shortfalls before retaining any further evidence required by the
usual reduction. The minimum is 1 to 256. An unattainable request exits 2
and leaves the output untouched. Use `--preserve-witnesses` to keep isolated
failures too.

To check a suite edit when the previous suite already had gaps, keep the policy
fixed and compare observed rule and reason pairs.

```sh
constitutional-agent-testbench suite-coverage policy.json current.json --baseline prior.json --fail-on-loss
constitutional-agent-testbench suite-coverage policy.json current.json --baseline prior.json --restore-lost --output restored.json
constitutional-agent-testbench run-suite policy.json restored.json --strict-exit
```

The first command lists `lost_reasons` and `gained_reasons` in rule and reason order.
Only newly lost pairs trigger `--fail-on-loss`. Changes in frequency alone do not.
Add the absolute gates if needed. Expectations are evaluated separately by `run-suite`.

The second command emits a suite containing the current fixtures followed by
selected original baseline cases in baseline order. Each step chooses the first
available case covering the most remaining gaps. This greedy choice need not
produce the smallest suite. With no losses it returns the current suite.
Both suites must have matching versions and satisfy their declared expectations.
Existing IDs are reserved. Unrecoverable collisions and suite limits fail before
writing. Use the recovery option separately from coverage gates.

Migration comparisons list added, removed, modified, and reordered rules plus
case verdict and rule-result changes. Both policies are evaluated independently.
A result on the supplied corpus does not establish general equivalence or decide
which policy should govern a real workflow.

## Create and verify a receipt

`create-replay POLICY SUITE` produces one self-contained JSON bundle with policy,
fixtures and their receipt. **Bundles contain original policy and response values.**
`replay BUNDLE --strict-exit` recomputes evidence using the installed evaluator.
Exit 0 requires both valid bindings and matching fixture expectations; exit 1
means a valid inconsistency or regression, and malformed artifacts return 2.
When bindings fail, `matches_expectations` is null rather than a trusted claim.
Replay never loads a module, follows a path, calls a model, or executes a command
from bundle contents. All fields are strict, versioned data. Combined bundles
must fit the existing JSON nesting/node and 1,000,000-byte formatted limits.

`create-suite-receipt POLICY SUITE` and `verify-suite-receipt POLICY SUITE RECEIPT
--strict-exit` extend receipt consistency checking to entire corpora. They bind
case order, responses, expected verdicts, optional rule assertions, and all actual
rule results. Receipts omit raw responses. Verification independently recomputes
the complete report; changing a boolean to a number fails consistency checking.
These are separate versioned artifacts, preserving existing single-response
receipts. Anyone with the inputs can recreate them; they are not signatures.

```text
constitutional-agent-testbench create-receipt examples/policy.json examples/passing-response.json > receipt.json
constitutional-agent-testbench verify-receipt examples/policy.json examples/passing-response.json receipt.json --strict-exit
```

The explicit shell redirection saves the receipt. Commands otherwise print JSON
and do not persist inputs. Verification recomputes policy and response digests
and every evaluation field, including rule order. Canonical JSON uses sorted
object keys, compact separators, UTF-8, and strict finite numbers; array order
and numeric representations remain significant. The same canonical form decides
`equals` and `one_of` evaluation, not only digests: an integer literal such as
`1` never equals `1.0` or `1e0`, and `0.0` never equals `-0.0`. Policy digests include policy
identifiers and declared rule order. Whitespace and object member order do not
change digests.

Receipts contain no raw response, signature, timestamp, or identity assertion.
Anyone with inputs can create one. Verification proves consistency with the
supplied inputs and current evaluator, not authenticity or real-world safety.
Digests can still disclose equality or permit guessing of low-entropy inputs.

## Exit codes and boundaries

All successful computations default to exit 0, including valid negative results.
Controlled invalid input or exceeded limits return JSON on stderr and exit 2.
Reading `-` from a closed standard input is `INVALID_JSON_INPUT`, and a closed
or failing standard output, such as a pipe whose reader has exited, is
`JSON_OUTPUT_ERROR`. Both exit 2, never 1. If standard error cannot be written
either, the exit status alone reports the error.
With `--strict-exit`, exit 1 means:

| Command | Condition |
| --- | --- |
| `evaluate` | The response failed at least one rule. |
| `check-order` | The report does not conform within coverage, including order drift and inconclusive nondeterministic results. |
| `lint-policy` | A conflict was found; duplicate-only findings do not fail. |
| `explain` | The response failed at least one rule. |
| `run-suite` | At least one expected verdict or per-rule assertion did not match. |
| `suite-coverage` | With `--min-distinct`, an observed reason has too few distinct responses. With `--fail-on-loss`, an observed rule and reason pair was lost. With `--strict-exit`, at least one rule lacks an observed pass or fail. With `--strict-reasons` instead or as well: at least one rule never produced a reason code its kind can emit. |
| `compare-policies` | At least one fixture verdict or rule result changed. Definition-only changes may still exit 0. |
| `handoff-locate` | A committed component has no matching backup copy, or a reconstructed profile fails native replay. |
| `handoff-audit` | A named native component is absent, unreadable, or mismatched, or a complete group failed native replay. |
| `profile-plan` | A required group lacks a qualifying catalog policy, or the exact minimum exceeds the selected limit. |
| `profile-verify` | The proposed placement report differs from complete recomputation. |
| `joint-advance-review` | At least one consumer in the proposed full roster fails the candidate policy. |
| `joint-obligations` | At least two selected requirements directly contradict each other. |
| `joint-qualify` | The proposed policy cannot be accepted across the entire selected roster. |
| `joint-verify` | The supplied joint report differs from full replay. |
| `consumer-check` | A selected rule's terminal reason or selected fixture's terminal verdict differs under the proposed policy. |
| `consumer-verify` | A recomputed report differs from the supplied report. |
| `lineage-check` | The archive does not reproduce the consumer's exact ordered decisions and endpoints. |
| `succession-review` | Any predecessor selection lacks valid placement, a continuing witness, or its declared transition. |
| `succession-verify` | The report or successor differs from independent replay, or the reviewed succession is blocked. |
| `continuity-audit` | A selected exact witness lost its cohort, expectations, rule transition or overall verdict transition. |
| `continuity-verify` | Replay disagrees with the supplied continuity audit. |
| `revision-study` | A continuing rule change lost all witnesses across the two actual campaign revisions. |
| `revision-verify` | Independent replay differs from the supplied study. |
| `revision-plan` | The previous corpus cannot fill all selected gaps in the current policy pair. |
| `campaign-impact` | A cohort is pending or a definition change lacks a distinguishing fixture. |
| `campaign-preview` | The proposal adds no witness for an open definition gap. |
| `campaign-impact-close` | Definition evidence is incomplete or the fixture closeout has blockers. |
| `campaign-impact-verify` | A replayed definition closeout differs or its independent frozen plan differs. |
| `campaign-close` | A cohort is pending or a finding is open or blocked. |
| `campaign-verify` | Replay disagrees with the supplied closeout or the separately retained plan. |
| `verify-receipt` | At least one digest or evaluation binding did not match. |
| `inspect-suite` | A case expects both an overall pass and a failed rule, or duplicate responses carry conflicting expectations. |
| `triage-suite` | At least one explicit expectation or rule assertion did not match. |
| `verify-suite-receipt` | At least one suite receipt binding did not match. |
| `replay` | The bundle bindings are inconsistent or its fixture expectations did not match. |
| `diff-suites` | The two corpora differ in any way, including case order alone. |
| `audit-assertions` | At least one rule assertion is incompatible with the policy or the expected verdict. |
| `migration-expectations` | At least one case newly mismatches its expectations under the candidate policy. With `--by-assertion`, any newly mismatched verdict or asserted rule also fails. |
| `check-suite` | Any of the lint, consistency, assertion or regression preflight checks failed. |
| `witness-gate` | At least one selected rule lacks an isolated failure or an applicable pass. |
| `compare-witness-gates` | A selected baseline rule was removed or lost its last isolated failure or applicable pass. Existing gaps alone do not fail this comparison. |
| `compare-witnesses` | A rule was removed or a retained rule lost its last isolated witness. |
| `authorize` | The signed decision is a deny: the action failed at least one rule. The decision is still written. |
| `verify-authorization` | The key is not a trusted authorizer, the signature or `decision_id` is invalid, or a requested action binding, validity window or recomputed evaluation did not match. |
| `compare-decision-log` | At least one replayed decision disagrees with the policy's verdict. |

All JSON input arguments accept `-`, with at most one stdin input per invocation.
Existing playground and output-path exceptions remain unchanged. Inputs retain
the 1,000,000-byte, 32-level, and 100,000-node limits. Suites contain 1 to 256
cases. Suites, probes and order checks validate and compile the policy once and
reuse it for every case, so per-case cost does not grow with policy size; the
32,000,000-byte policy-work charges that suites and probes carried before 2.0.0
are retired. Lint charges at most 32,000,000 bytes of descendant comparison work.
Targeted probes support at most 64 rules and cap accumulating and formatted
output at 1,000,000 bytes. Receipts have the same formatted output cap.
These limits can reject otherwise valid large workloads; splitting fixtures or
reducing synthetic domains is an explicit operator decision.

The library exposes the same functions through `constitutional_agent_testbench`.
Returned diagnostics, suite reports, comparisons, and receipts omit raw candidate
values.

## Playgrounds

The browser playground is one HTML file, [`docs/playground.html`](playground.html).
It edits a policy, a response and a suite, shows each failure on its line, and shows
which rules reject a case on their own. It runs its own copy of the evaluator in
JavaScript. `tests/test_playground_page.py` compares that copy with the Python
evaluator, including error codes, on more than 11,000 cases. A content security
policy blocks every network request, and the page stores nothing between visits.

`playground POLICY RESPONSE --export-html PATH` writes the same page with your
documents loaded. **The exported file contains both documents.** After a change to an
example, run `python scripts/refresh_playground.py`; `--check` detects a stale page.

`playground` without that option opens the desktop editor, which needs Tk and checks
one response at a time.

## Refresh the policy evidence map

After installing the current checkout, run `python scripts/refresh_architecture.py` to rebuild the embedded module imports, verdicts, coverage and migrations in `docs/architecture.html`. Run it with `--check` to detect stale evidence. Open the HTML file directly. The module map covers selected top-level imports between eight core modules. The query shown is a fixed local projection of the embedded data.
