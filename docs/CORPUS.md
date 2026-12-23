# Author, curate, and replay a regression corpus

Version 0.4.0 added corpus workflows to the policy evaluator; they accept policy
schemas 1.0 and 1.1 alike.
All commands run locally. No artifact selects a plugin, evaluator, file path,
shell command, network request, or model. Install with `pip install --no-deps .`.

## Run the complete workflow

```text
constitutional-agent-testbench inspect-policy examples/policy.json
constitutional-agent-testbench inspect-suite examples/assertion-suite.json --strict-exit
constitutional-agent-testbench run-suite examples/policy.json examples/assertion-suite.json --strict-exit
constitutional-agent-testbench triage-suite examples/policy.json examples/assertion-suite.json --strict-exit
constitutional-agent-testbench select-suite examples/assertion-suite.json examples/case-selection.json --output focused.json
constitutional-agent-testbench reduce-suite examples/policy.json examples/assertion-suite.json --output reduced.json
constitutional-agent-testbench create-suite-receipt examples/policy.json reduced.json --output suite-receipt.json
constitutional-agent-testbench verify-suite-receipt examples/policy.json reduced.json suite-receipt.json --strict-exit
constitutional-agent-testbench create-replay examples/policy.json reduced.json --output replay.json
constitutional-agent-testbench replay replay.json --strict-exit
```

`merge-suites LEFT RIGHT --output combined.json` appends same-version corpora in
input order. By default duplicate IDs fail instead of silently dropping, overwriting or
renaming cases. `select-suite` accepts a JSON array of exact IDs, rejects unknown
or duplicate IDs and empty selections, and preserves original case order.

### Recover earlier labels without losing new responses

Run `merge-suites current.json earlier.json --restore-labels --output recovered.json`
to recover earlier verdicts and rule expectations for every unchanged response
under the same case ID. This restores even omitted rule maps. Current order,
edited responses and new cases stay intact. Deleted cases stay deleted.
Both suites must use the same version. No matching response or conflicting
expectations stop the export. Review the result with `diff-suites`.

If you reviewed a possible rename in `diff-suites earlier.json current.json`,
add `--rename OLD NEW` to `--restore-labels` for that pair. Repeat for distinct
pairs. Only unique unchanged response matches qualify. The recovered case
keeps its new ID. An ambiguous pair stops the entire export.

Add `--require-consistent` to `merge-suites` to check the combined labels
before writing. This also works with `--restore-order SOURCE` when different
reviewers labelled the same response under different IDs. A contradiction
exits 2 and leaves the destination alone.

### Retry an import or apply a review

Use `merge-suites original.json batch.json --skip-identical --output joined.json`
to resume a partially imported batch. Only exact matches under the same ID
are skipped. A change to a verdict, response or assertion stops the import.
Different IDs remain separate even when their responses match.

Use `merge-suites original.json reviewed.json --apply-expectations --output corrected.json`
to apply a reviewed subset. Each ID and response must already match.
The incoming verdict replaces the original verdict. Supplied rule assertions
replace or add expectations by rule ID. Omitted rules stay in place.
The original case order and responses are preserved. An unknown ID, changed
response or remaining contradiction in the combined suite stops the update.
Use `inspect-suite` to check consistency and `run-suite` to check results against
your policy. The two merge options are mutually exclusive.

## Assertions and diagnostics

Suite 1.0 remains unchanged. Suite 1.1 adds optional `expected_rules` per case:

```json
{"decision-accepted": {"passed": false, "reason_code": "FIELD_MISSING"}}
```

Both assertion fields are required. Valid reason codes are the evaluator's public
codes, and `passed` is true exactly when `reason_code` is `RULE_SATISFIED`.
Unspecified rules are not asserted. An absent asserted rule is a mismatch, so a
policy migration cannot silently remove an assertion. Expected overall failure
can therefore fail regression when it occurs for the wrong reason.

`inspect-policy` reports kind counts, paths and ancestor relationships for up to
256 rules. `inspect-suite` groups identical canonical responses; incompatible
expected verdicts or overlapping rule assertions are conflicts. Compatible
partial assertions remain compatible. `contradictory_case_ids` names cases that
require both an overall pass and a failed rule. Even a single such case fails
the strict gate. This check needs no policy. Boolean and numeric values stay distinct.
Neither inspection report copies constraint or response values.

`triage-suite` lists only expectation mismatches, including unexpected passes,
and groups actual failures by rule, path and reason. Add `--explain-assertions`
to see each mismatched rule in `assertion_details`. Compare `expected` and
`actual` by pass flag and reason code. A null `actual` means the rule is
absent from the policy. A verdict-only mismatch has an empty list.
Response and constraint values stay out of the report.

`reduce-suite` greedily
retains every observed rule/outcome/reason, explicit rule assertion, and verdict/expectation category,
plus every mismatching case. Ties use source order; output retains source order.
It supports up to 256 rules. It is not guaranteed to find the smallest corpus,
preserve case frequencies, or cover unseen inputs.

Use `reduce-suite policy.json suite.json --preserve-witnesses --output compact.json`
to keep an isolated negative wherever the original suite has one. Without
the flag, a shared failure can cover both rules and replace their individual
negative tests. Both modes keep applicable passes separate from guard skips.
Run `witness-gate` on the result to check for gaps already present in the source.
The selected witness IDs may change.

## Replay and data boundaries

Suite receipts bind canonical policy, complete fixtures, case order, assertions,
and every evaluation result. Verification recomputes all bindings. Replay bundles
contain policy, suite and receipt together; they never fetch external inputs.
`verified` means consistent bindings. `replay_passed` additionally requires
matching regression expectations. If verification fails, `matches_expectations`
is null and the stored report is not treated as trustworthy.

Inspection, triage and replay reports omit raw candidate values. **Merged,
selected and reduced suites and replay bundles contain original response values.**
Receipts omit values but hashes can reveal equality or allow low-entropy guessing.
Anyone with the inputs can generate these artifacts; they are not signatures,
independent observations, proofs of safety, or evidence of real model behavior.

Workflow artifacts must fit 1,000,000 formatted UTF-8 bytes, 32 nesting levels
and 100,000 nodes. Bundling adds nesting and bytes, so separate valid inputs may
not fit together. Suites retain the 256-case limit; the policy is validated and
compiled once per run, so the 32,000,000 policy-byte evaluation-work limit of
earlier releases is retired. Oversized workflows fail closed, never silently sample.

## Files and automation

All JSON commands accept `--output PATH`; playground retains its explicit export
dialog. Output is serialized before opening a destination and atomically replaces
an existing file only after the temporary write succeeds. The prior file survives
write/replace errors. This is atomic replacement, not a cross-filesystem backup or
power-loss guarantee. Output paths equal to an input, including resolved and
hard-link aliases, are rejected before any JSON input is read. `--output -` is
invalid. Missing parent directories of the destination are created, so check the
path before relying on it; a mistyped directory is created rather than rejected.
These local preflight checks do not provide a sandbox against a separate
process concurrently changing paths or directories.

Without `--output`, commands print JSON. With it, they print a path-free
acknowledgment while retaining the original computation's strict exit status.
At most one JSON input per invocation may be `-` (stdin).

Default exit 0 means a completed computation. `--strict-exit` on `inspect-suite`
requires consistent expectations; `triage-suite` requires matching expectations;
`verify-suite-receipt` requires consistent bindings; `replay` requires both.
Valid negative results return 1 and malformed inputs or exceeded bounds return 2.
Existing commands preserve their prior strict-exit semantics.


## Validate a corpus before choosing a policy

`validate-suite suite.json` validates versions 1.0 and 1.1, case identifiers,
response objects, assertions, and existing size limits without evaluating a policy.
The value-free acknowledgement gives the version and case count. Invalid suites
return exit 2. `inspect-suite` remains the separate expectation-consistency check.


## Resolve conflicting expectations

Run `inspect-suite suite.json --explain-conflicts --strict-exit` to identify
disputed verdicts, differences in an asserted rule's result or reason code,
and passing cases that explicitly expect a failed rule. The report names
the relevant case IDs and rule IDs without including response values.

Use `select-conflicts suite.json --output review.json` to collect every
affected response group, including peers with complementary assertions,
and any isolated contradictions. This **fixture file contains responses**.
It preserves suite version, case order and expectations for review. A
consistent suite returns 2 and leaves any existing export unchanged.
Run the inspection again after reconciling the original cases.

### Replace a complete set of reviewed assertions

Use `merge-suites original.json reviewed.json --replace-expectations --output edited.json`
when a reviewer has retired an assertion. Each reviewed case must keep its ID
and response and supply an explicit `expected_rules` object in a 1.1 suite.
The verdict and whole rule map replace the originals for those IDs. An empty
object clears the assertions. An omitted map, stale response or contradictory
result stops the export. Use `--apply-expectations` for partial updates.

## Capture reason-code regression assertions

`capture-assertions policy.json suite.json --output asserted.json` upgrades a
suite to 1.1 and records every observed rule result. Capture first requires all
existing verdict and rule assertions to match, so it cannot silently bless a
regression. It preserves responses and case order and leaves inputs untouched.
Review the captured baseline before relying on it; observed behavior is not an
independent correctness oracle.

For a smaller review, choose the new rules explicitly.

```sh
constitutional-agent-testbench capture-assertions policy.json suite.json --rule ready --rule hold --output focused.json
```

This adds the selected observations to every case and preserves all other
assertions. Any existing mismatch still blocks the operation, including one
on a rule outside the selection. Use distinct IDs from the current policy.


## Review fixture changes

`diff-suites before.json after.json --strict-exit` reports added/removed IDs,
changed field names, order changes, and version changes without response or
assertion values. JSON booleans and numbers remain distinct. Strict exit is 1
for any difference, including order alone, and 0 only for identical corpora.

Review `possible_renames` before treating every removed case as lost. A pair
requires one occurrence of the same canonical response in each suite and
a removed ID paired with an added ID. Check `changed_fields` for label edits.
These matches leave both ID lists intact and never relabel a case.


To replay cases dropped during an edit, keep the files in their original order.

```sh
constitutional-agent-testbench select-changes before.json after.json --removed --output removed.json &&
  constitutional-agent-testbench run-suite policy.json removed.json --strict-exit
```

The export keeps the earlier version, case order, responses and expectations for
IDs absent from the new suite. It excludes earlier copies of edited cases. If no
IDs were removed the command exits 2 and leaves any previous export intact.
Review the recovered fixtures before using them in a merge.

To run only the additions and edits from that comparison, use the same two input files.

```sh
constitutional-agent-testbench select-changes before.json after.json --output changes.json &&
  constitutional-agent-testbench run-suite policy.json changes.json --strict-exit
```

The export contains the full incoming fixtures, including response values and expectations,
in their incoming order. It includes edits to rule assertions or verdicts even if the
response stayed the same. Deletions, reordering and suite version changes alone produce
no runnable cases. In that situation the first command exits 2 and preserves any prior
export. Run the second command only after a successful export. Run the full suite
when changing a policy because unedited cases may also behave differently.

For a separate label review, run
`select-changes before.json after.json --expectations-only --output labels.json`.
Add `--include-renames` to also review edited labels when the same response
appears exactly once on each side under a removed ID and a new ID. These
are possible renames. Check the pairing with `diff-suites` before acting.
An unchanged label or ambiguous match does not qualify by this rule.
Without that option, the export includes only existing IDs whose response stayed equal and whose verdict
or rule expectations changed. Use the default export as well to review added
cases and mixed edits. An empty selection or combining this with `--removed`
exits 2 without writing.

## Replay migration regressions

Use the same policies and suite as `migration-expectations` to export just
the cases that cause its strict check to fail.

```sh
constitutional-agent-testbench select-regressions before.json candidate.json suite.json --by-assertion --output regressions.json &&
  constitutional-agent-testbench run-suite candidate.json regressions.json --strict-exit
```

By default the export includes cases that matched before and now fail an
expectation. Use `--by-assertion` to include a new rule or verdict mismatch
even if a different assertion was already wrong. A recovery alone does
not qualify. The export contains full original responses and expectations
in suite order. If nothing qualifies the command exits 2 and leaves the
previous output untouched. A successful export should reproduce the failure
on the candidate. Run the full suite again after making a correction.

## Separate a holdout by response

Use the same revision and array of selected IDs for both exports.

```sh
constitutional-agent-testbench select-suite suite.json ids.json --with-peers --output held.json
constitutional-agent-testbench select-suite suite.json ids.json --with-peers --exclude --output remaining.json
```

The first file includes all cases sharing a selected response, even if
object key order or assertions differ. The second contains the complement.
Both preserve original order. Use `--exclude` alone to remove exact IDs.
Unknown IDs and empty results return exit 2 without replacing the output.

To replay only previously unseen response content, run
`select-changes before.json after.json --novel-responses`. A new ID or
edited verdict alone does not trigger replay. All incoming cases with novel
content stay together in input order. An empty selection exits 2.

## Split a corpus across local CI jobs

`shard-suite suite.json partition.json --output shard.json` accepts
`{"index": 0, "count": 2}` for the first of two round-robin shards. Indices are
zero-based; count cannot exceed case count. Every source case belongs to exactly
one shard, and each shard is an executable nonempty suite. Partitioning depends
on corpus order, so use the same corpus revision and count for every job.

To grow a reviewed corpus, run `shard-suite expanded.json partition.json
--stratify-groups --extend-from original.json` on each job. Use the same
grouping mode and shard count as the original run. The earlier suite must
remain intact, though case order may change. New duplicates follow their
original reviewer. Remaining groups are balanced after accounting for that
work. This reconstructs the original split from one reference suite. It
cannot reconstruct earlier extensions from a different sequence of inputs.

For grouped review with mixed verdicts, use `--stratify-groups` on every job.
This standalone mode assigns the largest response groups first. It fills
empty shards, then favors the smallest increase in squared pass and fail
counts, with ties going to the smaller shard and then its lower index.
A large group can still prevent exact balance. Source order is preserved.

Add `--group-responses` on every job to keep equal responses with one reviewer.
This lets `inspect-suite` catch conflicting expectations even when JSON object
keys appear in different orders. The largest groups go first to the lightest
shard. Ties use first appearance and then the lowest shard index. Each shard
keeps source order. The count cannot exceed the number of distinct responses.

If round robin concentrates expected failures on one reviewer, use
`--balance-verdicts` on every job. The splitter deals expected passes first,
then expected failures in the same rotation and restores source order within
each shard. Both the total and each verdict count differ by at most one
across shards. A rare verdict can still be absent. This mode can split equal
responses and cannot be combined with `--group-responses`.

To recover the original case order after separate reviews, use

```sh
constitutional-agent-testbench merge-suites second.json first.json --restore-order suite.json --output reviewed.json
```

For more than two shards, append the others with ordinary `merge-suites`
and supply the reference only on the final merge. Every source ID must occur
exactly once with the same response and suite version. Reviewed verdicts and
rule assertions come from the shards. Inspect the result for consistency.
A changed response or incomplete review leaves the output untouched.


## Extract a regression cohort

`select-outcomes policy.json suite.json selection.json --output regressions.json`
uses a JSON string: `"mismatched"`, `"matched"`, `"passed"`, or `"failed"`.
Mismatch includes per-rule assertions. A correctly expected failure is matched;
it is not a regression. The selected suite preserves original assertions and
responses. An empty cohort returns exit 2 and produces no file, because empty
suites cannot provide a regression gate.


Use `select-outcomes policy.json suite.json selection.json --rule ready`
to focus on one current rule. With `"passed"` or `"failed"`, selection uses
the observed rule result even when the case has no assertion for that rule.
With `"matched"` or `"mismatched"`, only cases with an explicit assertion
for that rule participate. Both the result and reason code must match.
Other rules and the overall verdict do not affect selection. The output
retains full cases in source order.

For multiple rules use `--any-rule ready --any-rule complete` to take
the union, or `--all-rule ready --all-rule complete` to require both.
Each rule must be distinct and present in the policy. For `"matched"`
and `"mismatched"`, an unasserted rule satisfies neither condition.
Other asserted rules can still qualify a case for the union.

## Remove duplicate fixtures

`deduplicate-suite suite.json --output unique.json` retains the first case for
each identical response plus expectation payload. Different verdict assertions,
partial rule assertions, and JSON booleans versus numbers are preserved. This
never resolves contradictory fixtures automatically. Use `diff-suites` to review
which case IDs were removed and `inspect-suite` to check remaining conflicts.

If another report cites a later copy, use `deduplicate-suite suite.json --keep cited-id`.
Repeat `--keep` for distinct groups. Retained cases stay in source order.
Unknown or repeated IDs and competing choices for one group stop the export.
With `--combine-assertions`, the preferred case takes all compatible assertions.

When reviewers assert different rules for the same response, run
`deduplicate-suite suite.json --combine-assertions --output combined.json`.
The first ID for each identical response keeps all compatible assertions.
Any conflicting verdict, incompatible assertion or expected pass with a
failed rule stops the export. Use `inspect-suite` to locate the cases.
This checks agreement among authors. Replay the combined suite against
the policy to verify its behavior. Keep the original if reports need every ID.


## Audit assertion intent before evaluation

`audit-assertions policy.json suite.json --strict-exit` finds removed or
misspelled rule IDs, reason codes impossible for the declared rule kind, and
contradictions between explicit rule assertions and the overall expected verdict.
It also lists unasserted rule IDs. Partial assertions are valid; strict exit 1
means incompatible assertions, not merely incomplete assertion coverage. This
checks declared intent without reading response values into the report.

Check `assertion_coverage` for each rule before adding more copies of an input.
Each distinct response counts once. An incompatible reason takes precedence,
then conflicting explicit assertions, then a single pass, failure or guard skip.
A response with no assertion for that rule on any copy counts as unasserted.
These are labels supplied by the author. The existing strict exit checks each
case separately. Use `inspect-suite` to gate conflicts between copies.


For a review packet of incomplete cases, run
`select-unasserted policy.json suite.json --rule ready --output pending.json`.
Repeat `--rule` for a set of distinct rule IDs, or omit it for all current
rules. A case enters the packet once if any requested assertion is missing.
The export retains every original response and expectation in suite order
without evaluating the policy. Unknown or duplicate rules and an empty
selection exit 2. Use the audit separately to check existing assertion values.

## Gate expectation regressions during policy migration

`migration-expectations policy.json candidate.json suite.json --strict-exit`
groups case IDs into regressions, recoveries, still matched, and still mismatched.
It detects reason-code assertion changes even when both policies return the same
overall verdict. Strict exit 1 means a newly mismatching case; existing failures
remain visible in `still_mismatched` and `candidate_matches_expectations`.
Use `run-suite candidate.json suite.json --strict-exit` to require every candidate
expectation to pass, and `compare-policies` for definition and verdict details.


Add `--by-assertion` when a case already fails multiple checks. The optional
`assertion_changes` lists newly mismatched and recovered rule IDs and any
overall verdict regression or recovery in suite order. With this flag,
`--strict-exit` checks `no_new_mismatches`. It returns 1 even if one rule
recovers while another breaks in the same case. An assertion that still
mismatches under a different reason remains a mismatch. The original
case groups and `no_regressions` keep their case-level meaning.


## Run a single local preflight

`check-suite policy.json suite.json --strict-exit` combines conservative policy
lint, duplicate-response expectation consistency, assertion compatibility, and
fixture regression checks. Exit 0 requires all four checks; exit 1 reports a
completed failing preflight; invalid or bounded-out input returns 2. Expected
failures alone cannot hide a contradictory policy. Duplicate constraints remain
advisory. This gate does not require both observed outcomes or complete rule
assertions; inspect `suite-coverage` separately for those coverage needs.


## Import an existing response batch

`import-responses responses.json expectations.json --output imported.json`
accepts a strict JSON array of 1 to 256 response objects and an equally sized
array of boolean expected verdicts. It generates stable positional IDs
`case-001`, `case-002`, and so on. Expectations must be supplied independently;
the importer never evaluates a policy to invent expected outcomes. Review IDs
before merging separately imported batches because positional IDs can collide.
The result preserves response content and can be validated, run, asserted,
sharded, reduced, or packaged into a replay using the existing commands.

If your responses already carry distinct case IDs, keep them across batch
reordering with `import-responses responses.json verdicts.json --id-field ticket`.
For records with ticket values `sale-04` and `refund-08`, supply a verdict
object such as `{"sale-04": true, "refund-08": false}`. The top-level field
must contain valid case ID strings. Responses retain every field, including
the ticket, in input order. Verdict keys must match the IDs exactly. Missing,
duplicate or extra IDs stop the import. Choose IDs suitable for sharing
because case IDs appear in reports.

When the top-level ticket is only a join key, add `--drop-id-field` to
`--id-field ticket`. The case keeps its ID and verdict, but the evaluated
response omits the top-level ticket. Nested fields remain intact. The
import still checks the complete label mapping before writing.

## Verify an installed package with a Unicode corpus

From an unpacked source distribution or checkout, install the package into your
chosen Python 3.11+ environment and run:

```text
python -m pip install --no-deps .
python scripts/verify_installed_workflow.py
```

The script uses that environment's installed console command in a fresh temporary
directory and rejects editable source imports. It first checks the
[independently authored release-approval oracle](ADOPTER-ORACLE.md): twelve cases,
all per-rule verdicts and reason codes under two policies, and the explicit
difference between verdict changes and expectation regressions. Those checked-in
expectations were frozen before evaluator execution, not captured from outputs.
Each policy/suite pair also passes receipt verification and replay.

It then creates four explicit synthetic
fixtures: a passing Unicode response, a missing field, a non-object parent, and
numeric zero where JSON `false` is required. It validates the policy and corpus,
then changes the rule from `false` to `equals false`. Verdicts stay unchanged,
but the numeric-zero failure reason changes; the explicit assertion correctly
makes the migration gate exit 1.

It exports a value-free receipt and a self-contained replay bundle, independently
replays both, and checks altered assertions and stored results are rejected. It
also checks invalid JSON, protected input paths, preserved exports after errors,
and deterministic output. Its final JSON lists command exit statuses without
response values. Working copies and generated bundles are temporary; a successful run is
local contract evidence, not an observation of a model or a safety certification.

Since 0.5.1, CLI JSON stdout and stderr use UTF-8 bytes with LF, regardless of the
process stream's text encoding. Previously, a non-UTF-8 stream could replace or
drop Unicode response characters, return exit 0, and produce a bundle that failed
its own receipt verification. The script exercises strict, replacing, and ignoring
encodings and compares stdout bytes with `--output` exports. Shells that themselves
transcode redirected output are outside this boundary; `--output` writes UTF-8
directly to the destination. Embedded `main()` callers supplying text-only streams
receive Unicode text and control its subsequent encoding.

Replay bundles still contain original policy and response values. Only the
receipt and replay report omit raw values; share a bundle only with recipients
who may receive its inputs. Receipts are recomputable consistency checks, not
signatures: a party able to replace both inputs and receipt can create new valid
evidence. Comparing against a separately retained receipt detects changed inputs.

## Hand off both sides of a witness gate

Save the rule IDs to check as a JSON array in `rules.json`. Export and verify the handoff with the same policy and selection:

```sh
constitutional-agent-testbench witness-gate-suite policy.json suite.json rules.json --output handoff.json
constitutional-agent-testbench witness-gate policy.json handoff.json rules.json --strict-exit
```

The export keeps the first isolated failure and first applicable pass for each rule, counts a shared case once, and preserves source order and assertions. A skipped conditional rule cannot supply its positive case. If evidence is incomplete, the export exits 2 and leaves any existing handoff untouched. The error lists all selected rules missing an isolated failure and all those missing an applicable pass. A rule missing both appears in both lists. The negative-only `witness-subset` export reports only missing isolated failures.

The gate report maps each selected rule to the IDs of its first isolated negative and applicable positive under `witnesses`. A missing side is `null`. These IDs identify the cases to inspect in the exported suite.

## Check a policy revision against the same handoff

A suite exported for one policy can omit the fixtures that support its replacement. To reproduce the full comparison on another machine, start with the original suite and export both revisions together.

```sh
constitutional-agent-testbench witness-comparison-suite policy.json candidate.json suite.json rules.json --output handoff.json
```

Send the resulting suite with both policies and the same rule selection. It keeps the first isolated failure and applicable pass available under either policy, in source order, with shared cases included once. The fixtures include their original responses and assertions. Missing witnesses and removed rules remain visible when the recipient runs the comparison. If neither revision has any selected evidence, export exits 2 and preserves the previous output. Use the original suite for that comparison.

Run the following command on the recipient.

```sh
constitutional-agent-testbench compare-witness-gates policy.json candidate.json handoff.json rules.json --strict-exit
```

Select rule IDs from the original policy. A narrower condition can preserve an isolated failure while making the only passing fixture inapplicable. The comparison lists such rules in `lost_applicable_positive`. It lists rules that lost their last isolated failure in `lost_isolated_negative` and removed selections in `removed_rules`. A replacement fixture counts if it supplies the same kind of evidence. Matching uses rule IDs.

When repairing an incomplete suite, check `gained_isolated_negative` and `gained_applicable_positive` for rules that now have a witness on that side. The corresponding `missing_isolated_negative` and `missing_applicable_positive` lists show every remaining gap on selected rules still present in the candidate. A removed rule appears only in `removed_rules` among these changes.

Inspect `witness_changes` when a revision stays ready but a different fixture now supplies the evidence. For each retained selection whose first witnesses changed, `before` and `after` give the same `isolated_negative` and `applicable_positive` case IDs as separate `witness-gate` calls. A missing side is `null`. The map omits unchanged pairs and removed rules. Replacing a witness alone keeps the comparison passing.

A missing field can be an isolated failure even when no case tests the wrong value on its own.
Add `--all-failure-reasons` to `witness-gate` and `witness-gate-suite` to cover each way a selected rule can fail.
The gate reports the first independent case for each reason in `isolated_by_reason` and lists gaps in
`missing_isolated_reasons`. Use `--strict-exit` to exit 1 on gaps. A guard skip cannot supply an applicable pass.
A complete export includes the first applicable pass and the first independent failure per reason in source order.
Incomplete exports exit 2 before writing.

To restore variety after a suite shrinks, run

```sh
constitutional-agent-testbench suite-coverage policy.json current.json --baseline prior.json --restore-lost --restore-distinct 2 --output repaired.json
```

This targets two distinct responses per baseline rule and reason, or the earlier count when it was smaller.
Copies with different IDs count once. Current responses count toward the goal. The command prefers available
prior cases that fill the most gaps and breaks ties by source order. It appends the selected originals
in source order and preserves current IDs and expectations. If occupied IDs prevent recovery, the destination
stays unchanged. Use `--min-distinct` separately for an absolute floor.

To check all selected rules in one report, pass `--include-witnesses` to `compare-witness-gates` or `include_witnesses=True` to `compare_witness_gates`. The extra `witnesses` map includes unchanged pairs. A removed rule keeps its `before` IDs and has `after: null`. For a rule that still exists, only the missing witness fields are `null`. This option leaves `witness_changes` and both exit checks unchanged.

Strict mode exits 1 for any of those losses. An existing gap on both sides can yield `retained_witnesses: true` and `candidate_ready: false`. Add `--require-ready` to the comparison to return 1 whenever the candidate lacks either witness for any selected rule, including a pre-existing gap or a removed rule. The comparison report stays the same. With both flags, either failure returns 1. Invalid inputs still return 2. The original `compare-witnesses` command still compares isolated failure IDs across all rules.

## Keep a reference case and route a migration failure

A release example can cover the same outcomes as an earlier fixture.
Use `reduce-suite policy.json suite.json --keep-case release-example` to keep it
in the reduced corpus. Named cases count toward coverage before the remaining
cases are selected. Repeat the option for distinct existing IDs. Original order,
mismatches and any requested witness or distinct-response constraints still apply.

To send a reviewer only the cases where a specific rule assertion started failing,
run `select-regressions before.json after.json suite.json --rule ready --output ready.json`.
Repeat `--rule` to include new mismatches on any named assertion. This implies
assertion comparison. A verdict change alone, a recovered assertion or a
pre-existing mismatch cannot select a case. Every selected case keeps all of
its original assertions. Unknown, unasserted or repeated IDs and empty selections
return 2 without replacing an existing output.
