# Qualify a shared policy for several consumers

A release owner supports three consumers of the same policy. Each independently selected a reviewed contract. The public example uses three points in one decision history. A and C accept conditional approval; B has retained the intermediate decision that revoked that exception. Checking the proposed policy separately reports a failure for B. A joint review shows that editing the policy cannot meet all three selections.

## Assemble the selected inputs

Save the checkout's examples directory in `examples="$PWD/examples"`, then follow [the lineage walkthrough](SELECTED-LINEAGE.md) to produce `genesis.json`, `prefix.json`, `complete.json` and the two-hop `selection.json`. From its fixture directory, use the retained native reviews to reproduce each consumer's selection. The example stores everything together for reproducibility.

```sh
cli=constitutional-agent-testbench
printf '[]\n' > a-reviews.json
python -c 'import json; from pathlib import Path; p=Path("ab-review.json"); Path("b-reviews.json").write_text(json.dumps([json.loads(p.read_text())]))'
"$cli" lineage-select a-pin.json a-run.json origin.json a-reviews.json a-pin.json a-run.json origin.json --output a-selection.json
"$cli" lineage-select a-pin.json a-run.json origin.json b-reviews.json b-pin.json b-run.json ab-contract.json --output b-selection.json

"$cli" consumer-pin genesis.json a-selection.json --output a.pin
"$cli" consumer-pin prefix.json b-selection.json --output b.pin
"$cli" consumer-pin complete.json selection.json --output c.pin
"$cli" joint-roster --member a a.pin --member b b.pin --member c c.pin --output roster.json

"$cli" consumer-pack genesis.json a-selection.json --output a.pack
"$cli" consumer-pack prefix.json b-selection.json --output b.pack
"$cli" consumer-pack complete.json selection.json --output c.pack
"$cli" joint-delivery --member a a.pack --member b b.pack --member c c.pack --output delivery.json
```

The release owner chooses the current consumer names and gets the pin for each through independent custody. Retain `roster.json` or its file SHA-256 separately from incoming deliveries. A pack supplier who can replace both roster and delivery could omit a dissenting consumer. Each registered name must have exactly one matching pack. Multiple consumers can legitimately select the same contract. A delivery includes their fixture responses and should be handled like the source packs. The commands read only paths explicitly supplied on the command line.

## Decide whether to change the proposal or reconcile requirements

```sh
"$cli" joint-obligations roster.json delivery.json --strict-exit --output obligations.json
"$cli" joint-qualify roster.json delivery.json "$examples/release-approval/policy-after.json" --strict-exit --output report.json
"$cli" joint-verify roster.json delivery.json "$examples/release-approval/policy-after.json" report.json --strict-exit
```

The first two commands exit 1. Six consumer case routes cover just two unique responses. A and C require the empty-queue response to pass; B requires it to fail. Each response also carries incompatible reasons for `status-approved`: B requires `VALUE_NOT_ALLOWED`, while A and C require `RULE_SATISFIED`. The queued response still fails overall under both policies. Each conflict names the affected consumers, source cases and target cohorts. A rule required absent anywhere and present elsewhere also creates a direct conflict, even across different responses. Reference failures on unselected peer rules are diagnostic and do not create obligations.

The candidate runs once per distinct canonical response. The joint decision is `conflicting_obligations` when the review locates a direct contradiction. `candidate_mismatch` means this policy fails some selected behavior and the direct checks found no contradiction. `qualified` means this policy actually meets every routed verdict and selected reason. The review only detects incompatible verdicts and selected reasons on identical inputs, plus unconditional rule-identity presence conflicts. Absence of such a conflict alone does not prove any policy can satisfy all declarations.

In `report.json`, `review.conflicts` identifies requirements that need a policy-owner decision, and `consumers.<name>.mismatches` gives the proposed policy's case outcomes, selected reason changes and differences in failing rules. `joint-verify` exits 0 for a faithful replay of any of the three decisions. Read its `recomputed_decision` before using the result.

## Recover the delivery or approve a new roster

If B is missing from a delivery under the original roster, qualification exits 2. Reacquire the same pinned pack and reassemble all three entries in any order. The original report will verify. Substituting a valid pack tied to a different pin also exits 2.

If the owner independently selects A and C as a **new scope**, keep both old files and create new ones:

```sh
"$cli" joint-roster --member a a.pin --member c c.pin --output ac-roster.json
"$cli" joint-delivery --member a a.pack --member c c.pack --output ac-delivery.json
"$cli" joint-obligations ac-roster.json ac-delivery.json --strict-exit
"$cli" joint-qualify ac-roster.json ac-delivery.json "$examples/release-approval/policy-after.json" --strict-exit
"$cli" joint-qualify ac-roster.json ac-delivery.json "$examples/release-approval/policy-before.json" --strict-exit
```

The approved policy qualifies in this new scope. The narrower policy produces `candidate_mismatch` and exits 1. Removing B from the delivery alone never alters the independently selected roster. Replacing an individual consumer selection requires a fresh pin and an explicit roster change.

The workflow supports 1–16 named consumers, the existing 32-anchor per-pack limit, 8,192 unique response-rule evaluations, and the existing 1,000,000-byte JSON input/output limits. It qualifies a single declarative policy on the pinned fixtures. It cannot establish the roster's freshness, authenticate reviewer identities, or exercise release authority.

To reconcile a reviewed successor while retaining every consumer, see [roster advancement](ROSTER-ADVANCEMENT.md).

If every consumer retains its original pin and the owner permits separate policy profiles, see [minimum-profile placement](POLICY-PROFILES.md).
