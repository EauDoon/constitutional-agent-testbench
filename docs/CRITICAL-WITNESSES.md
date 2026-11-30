# Keep a critical release exception under test

A run can lose the exact behavior its operator relied on while retaining the
same number of witnesses. In the checked-in example, the old policy rejects
`approved-with-conditions` and the candidate accepts it. Reverse the policies
and both fixtures still distinguish them. All four revision-study witness
counts remain two, but the decision on `conditional-status` reverses.

Version 2.3 lets the release owner pin a particular source response, its
declared expectations, the rule's ordered reason codes and the whole case's
ordered verdicts. The owner also designates the target cohort. The audit
replays the original response against the target policy pair, then looks for
its enrollment and expectations in that cohort. A changed target case ID is
allowed. Source and target campaigns use the existing 1.0 checkpoint format.

## Run the original study

Follow **Reproduce the example** in [Revision studies](REVISION-STUDIES.md).
Keep the same shell and its `work`, `examples` and `catbin` variables. This
provides independently retained previous and current pins and run files, plus
the original 2.2 study. The `previous` cohort contains source case
`conditional-status`. Designate the existing `current` cohort for this check.

```sh
printf '%s\n' '{"anchors":[{"source_cohort":"previous","source_case":"conditional-status","rule_id":"status-approved","target_cohort":"current"}]}' > "$work/anchors"
"$catbin" continuity-contract "$work/previous-pin" "$work/previous-run" "$work/anchors" --output "$work/critical-contract"
sha256sum "$work/critical-contract"
```

Record that file SHA-256 in an independently retained operator record **at the
time of selection**, alongside the two pinned campaign identifiers or their
retained files. Keep the original contract. Before each downstream audit,
verify or recovery, compare its bytes with that independent record. For
example, set `expected_contract_sha` to the previously recorded digest and run:

```sh
printf '%s  %s\n' "$expected_contract_sha" "$work/critical-contract" | sha256sum --check -
```

Continue only when the checksum matches. An operator can choose a different
valid subset from the very same frozen source. A self-consistent audit of
that alternate contract answers a different question. The external checksum
establishes which file was selected. The report's `contract_digest` uses the
package's canonical JSON encoding and serves a different purpose. A file
SHA-256 also changes if the JSON is reformatted.

## Check the target, restore a missing witness and replay

```sh
critical() {
    command_name=$1
    pin=$2
    ran=$3
    shift 3
    "$catbin" "$command_name" "$work/previous-pin" "$work/previous-run" "$pin" "$ran" "$work/critical-contract" "$@"
}
critical continuity-audit "$work/current-pin" "$work/current-run" --output "$work/missing"
critical continuity-verify "$work/current-pin" "$work/current-run" "$work/missing" --strict-exit
critical continuity-restore "$work/current-pin" "$work/current-run" "$work/missing" --output "$work/restored-pin"
"$catbin" campaign-run "$work/restored-pin" "$work/current-cohort" --output "$work/restored-run"
critical continuity-audit "$work/restored-pin" "$work/restored-run" --strict-exit --output "$work/retained"
critical continuity-verify "$work/restored-pin" "$work/restored-run" "$work/retained" --strict-exit
```

The first audit finds identical target behavior on the source response but
no exact enrolled response in `current`. The target permits restoration. A
correctly replayed blocked report can verify successfully. Inspect
`recomputed_retained` to see the actual continuity verdict. After the copied
fixture runs, both reads report retention. Existing checkpoints remain
available to reproduce the original result.

To check the disconfirming example, create a target campaign with
`policy-after.json` as the baseline and `policy-before.json` as the candidate.
Enroll `challenge-suite.json` in its `current` cohort, freeze and run it.
Use its pin and run with the same contract. The audit returns
`behavior_changes: ["rule_reasons", "case_verdicts"]`, `placement: "present"`
and strict exit code 1. Restoring the report returns controlled exit code 2
because adding a fixture cannot repair changed policy behavior.

## Reading the evidence

| Question | Evidence |
| --- | --- |
| Is this the same input under evaluation? | Canonical response digest. Source case IDs choose anchors; target IDs may change. |
| Is the correct oracle still enforced? | Exact expected overall verdict and per-rule assertion map. Absent and empty maps mean no rule assertions. |
| Is the behavior still the same? | Ordered baseline/candidate rule reasons and overall pass/fail verdicts, evaluated on the exact source response. A missing rule uses JSON null. |
| Does it run where intended? | Named cohort, matching target case IDs (up to eight displayed), and complete match count. Presence only in another cohort requires recovery. |
| Can automatic fixture recovery finish? | `restore_ready` includes scope, file, suite and resource limits. A capacity error or occupied deterministic case ID is reported before a new state is written. |

Recovery is all-or-nothing for the selected contract. Behavior drift and
conflicting expectations require an operator decision. A repair creates a
new frozen scope, clears old-scope dispositions and marks only changed
cohorts pending. It preserves unrelated completed run digests. It creates
missing target cohorts and upgrades a legacy 1.0 suite to 1.1 when a copied
case carries per-rule assertions. New case IDs are deterministic. Multiple
anchors on the same exact fixture in the same cohort share one restored
copy. An already retained report returns the existing checkpoint content.

Use explicit new output paths and retain the original pin and checkpoint for
rollback. Source fixtures can contain private values; expanded checkpoints
include those values. Contracts and reports contain identifiers, digests,
reasons and verdicts. An operator may select up to 32 anchors. Replay in each
policy scope must fit 8192 combined rule-case evaluations. These checks
establish continuity for selected fixtures and designated cohorts. They
do not measure all possible policy behavior or authenticate reviewer identity.

## Intentionally change a selected behavior

When an owner intends a new rule or whole-case transition on the same critical
fixture, retain the original contract and review explicit amendments before
issuing its successor. [Contract succession](CONTRACT-SUCCESSION.md)
