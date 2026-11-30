# Explain and recover witness loss across revisions

A release team changes a policy and refreshes its fixture corpus. A previously
witnessed rule edit now has no distinguishing case. A 2.2 revision study runs
both policy pairs on both fixture populations to determine which substitutions
alter the observed coverage.

Each input revision comprises a separately retained frozen campaign and its
complete run checkpoint. The study checks the plan digest against its pin and
replays every cohort checkpoint. It accepts existing campaign schema 1.0
states and suite schemas 1.0 and 1.1. Open fixture findings are allowed
because the study investigates evidence before adoption. Use
`campaign-impact-close` for the operator acceptance decision.

## Reproduce the example

Install the CLI and run the following shell transcript from the repository
root. It creates artifacts under a new temporary directory.

```sh
work=$(mktemp -d)
examples="$PWD/examples"
catbin=constitutional-agent-testbench

build_revision() {
    label=$1
    candidate=$2
    suite=$3
    printf '{"campaign_id":"%s"}\n' "$label" > "$work/$label-config"
    printf '"%s"\n' "$label" > "$work/$label-cohort"
    "$catbin" campaign-create "$examples/release-approval/policy-before.json" "$candidate" "$work/$label-config" --output "$work/$label-draft"
    "$catbin" campaign-enroll "$work/$label-draft" "$work/$label-cohort" "$suite" --output "$work/$label-enrolled"
    "$catbin" campaign-freeze "$work/$label-enrolled" --output "$work/$label-pin"
    "$catbin" campaign-run "$work/$label-pin" "$work/$label-cohort" --output "$work/$label-run"
}

build_revision previous "$examples/release-approval/policy-after.json" "$examples/definition-review/challenge-suite.json"
build_revision current "$examples/definition-review/revision-policy.json" "$examples/definition-review/initial-suite.json"
compare() {
    command_name=$1
    shift
    "$catbin" "$command_name" "$work/previous-pin" "$work/previous-run" "$work/current-pin" "$work/current-run" "$@"
}

compare revision-study --output "$work/study"
compare revision-verify "$work/study" --strict-exit
```

For `status-approved`, both policy pairs show two witnesses on the previous
corpus and zero on the current corpus. The study classifies this as
`corpus_only`. The `revision-study --strict-exit` gate returns 1 for that
loss. Independently replaying the accurate report returns 0 and reports
`recomputed_no_witness_loss: false`.

The report names both policy digests, each enrolled cohort and suite digest,
and the checkpoint and plan digests. Each rule row provides the exact
witness count and first witness for each of the four combinations.
A missing observation is zero. A rule with no definition change within a
policy pair has a null count. Cohort namespaces may differ. Moving a case to
a renamed cohort affects its reference but preserves its rule-level witness
if the fixture and policies are otherwise identical.

| Contrast | Interpretation on the supplied fixtures |
| --- | --- |
| `corpus_only` / `policy_only` | Only that substitution, made alone, changes whether the rule has any witness. |
| `either_change` | Either substitution alone changes witness presence in the direction of the final observation. |
| `combined` | Witness presence changes only when both substitutions are made. |
| `offsetting` | The original and final witness-presence states agree, but at least one mixed combination differs. |
| `stable` | All four combinations agree on witness presence. Counts may differ. |
| `new_obligation` / `retired_obligation` | A rule ID changes definition within only one of the policy pairs. A rule rename can produce a pair of these rows. |

The strict study gate covers loss from a previously witnessed, continuing
rule definition change. The separate `current_gaps` field includes all
unwitnessed current changes, including new obligations. Rule IDs establish
correspondence. The evidence describes these policies and corpora rather
than all possible inputs.

## Recover fixtures from the prior corpus

```sh
printf '%s\n' '{"rules":["status-approved"],"cohort":"recovered"}' > "$work/request"
compare revision-plan "$work/request" --strict-exit --output "$work/proposal"
compare revision-apply "$work/proposal" --output "$work/expanded-pin"
printf '%s\n' '"recovered"' > "$work/recovered-name"
"$catbin" campaign-run "$work/expanded-pin" "$work/recovered-name" --output "$work/expanded-run"
"$catbin" revision-study "$work/previous-pin" "$work/previous-run" "$work/expanded-pin" "$work/expanded-run" --strict-exit
```

Planning accepts up to 32 distinct current gaps. It evaluates prior fixtures
against the **current** policy pair. At each step it selects the fixture that
covers the most remaining requested rules, breaking ties by source cohort
and case ID. It considers every witness, including cases beyond the
eight-reference display limit in campaign impact reports. The greedy result
is deterministic and can differ from a globally smallest cover.

Inspect the proposal's source case IDs, digests, covered rules and proposed
plan digest. A partial proposal names the unrecoverable rules and cannot be
applied. Supply new fixtures through `campaign-preview` and
`campaign-extend` if the prior corpus lacks evidence. Each counterfactual
cell must fit the same 8192 combined rule-case budget as a native campaign.
The existing campaign, fixture, JSON and export bounds also apply.

Applying a complete proposal replays it and checks the current checkpoint,
including its latest reviews. If a colleague has reviewed the same campaign
since planning, run the plan again on that state. Copied cases keep their
original responses and assertions, with deterministic case IDs derived from
source provenance. They can expose mismatches under the new policies.
Existing target cohorts retain verified run digests. The recovered cohort
starts pending. Review newly bound findings after running it.

To return to the original scope, use the retained current pin and run files
again. No rollback command or in-place mutation is required. Proposal and
study reports omit fixture responses. Expanded checkpoints contain the
original fixture data. The hashes provide reproducibility under operator-
retained pins; reviewer identity and artifact custody are managed separately.

For release decisions that depend on one named exception, use a critical-witness contract after the revision study. [Critical witnesses](CRITICAL-WITNESSES.md)
