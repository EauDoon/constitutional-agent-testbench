# Qualify one proposed policy against a delivered contract

A policy owner has a proposed policy and needs to decide whether it preserves the behavior a consumer selected. In the shipped release example, the original suite asserts that both conditional approvals fail the status rule. The reviewed terminal policy accepts that status. The queued case must still fail overall. Running the old suite would reject the approved policy, and checking only the final verdict would miss a status regression in the queued case.

## Prepare the two inputs

From a checkout, save the path to the examples before working through [the selected-lineage walkthrough](SELECTED-LINEAGE.md).

```sh
examples="$PWD/examples"
```

After the walkthrough has written `complete.json` and `selection.json`, run this in its fixture directory. The producer exports the selected fixture responses with their terminal obligations. An independent operator derives the pin from their trusted copy of the archive and their separately retained selection. Both commands replay every selected decision. A direct shortcut between the same endpoints fails if the selected history traverses an intermediate review.

```sh
cli=constitutional-agent-testbench
"$cli" consumer-pack complete.json selection.json --output pack.json
# At the operator's trusted source, using its own inputs
"$cli" consumer-pin complete.json selection.json --output trusted-pin.json
```

Deliver the pack to the consumer. Keep the pin under independent control or retain its file SHA-256 separately for comparison. Accepting a replacement pack and pin from one sender lets that sender change the selection. The pack includes the exact response for each selected source cohort, case and target cohort, the expected terminal verdict, each selected rule's terminal reason, and the rules that failed under the reference policy. It omits the other fixtures and review rationales. Handle the responses under the same access controls as the source cases.

## Evaluate a proposal

In the fixture directory, copy just the pack and independent pin to a fresh consumer directory. Use one local policy file at a time.

```sh
consumer=$(mktemp -d)
cp pack.json trusted-pin.json "$consumer/"
cd "$consumer"
"$cli" consumer-check pack.json trusted-pin.json "$examples/release-approval/policy-after.json" --strict-exit --output approved.json
"$cli" consumer-check pack.json trusted-pin.json "$examples/definition-review/revision-policy.json" --strict-exit --output widened.json
"$cli" consumer-check pack.json trusted-pin.json "$examples/release-approval/policy-before.json" --strict-exit --output narrowed.json
```

The approved and wider policies both qualify on these cases. Their report fingerprints distinguish the normalized policy definitions. The narrower policy exits 1. The empty-queue case changes to a failure. The queued case still fails overall, yet its selected rule changes from `RULE_SATISFIED` to `VALUE_NOT_ALLOWED`. Both case routes appear under `affected_by_selected_rule.status-approved`.

To exercise the opposite failure using the same public example, remove only the existing queue rule.

```sh
python - "$examples/release-approval/policy-after.json" <<'PY'
import json
import sys
from pathlib import Path

policy = json.loads(Path(sys.argv[1]).read_text())
policy["rules"] = [rule for rule in policy["rules"] if rule["rule_id"] != "queue-empty"]
Path("no-queue.json").write_text(json.dumps(policy))
PY
"$cli" consumer-check pack.json trusted-pin.json no-queue.json --strict-exit --output unexpected-pass.json
"$cli" consumer-verify pack.json trusted-pin.json no-queue.json unexpected-pass.json --strict-exit
```

Removing the queue rule changes only the queued case's verdict. Its report identifies the lost `VALUE_NOT_EMPTY_LIST` failure under `queue-empty` and marks that rule as unselected. It exits 1 for the unexpected pass. Verifying that same report exits 0 because replay reproduces the negative qualification. The `recomputed_qualifies` field remains false. A selected rule's absence is recorded as JSON `null` and differs from a present rule passing or skipping a guard.

## Read the gate and recover

`consumer-check --strict-exit` returns 0 when all selected rule reasons and all selected whole-case verdicts survive, and 1 when a well-formed proposal changes any of them. `failure_changes` lists the changed failing rules on each route. A change in an unselected failing rule is diagnostic unless it changes the whole-case verdict. `consumer-verify --strict-exit` returns 1 for a readable report that differs from its full replay. Without strict exit, both commands emit their decision and return 0 for valid inputs.

A mismatched pin, invalid JSON or malformed policy exits 2. Re-export a damaged pack from the retained archive and selection, compare against the original independent pin, then rerun the candidate. To repair an incomplete archive, first [recover its verified prefix](SELECTED-LINEAGE.md#recover-and-resume). Output may be written to a separate path with `--output`. An input file cannot be used as an output.

A pack carries at most 32 selected anchors. Admission checks apply the campaign limit of 8,192 rule-case evaluations and the existing 1,000,000-byte JSON artifact limit. Qualification measures the selected responses under a single policy. It does not establish behavior on unselected inputs, enroll a cohort, establish pin freshness or reviewer identity, or authorize an action.

To check one proposal across several independently selected consumers, follow [joint qualification](JOINT-QUALIFICATION.md).
