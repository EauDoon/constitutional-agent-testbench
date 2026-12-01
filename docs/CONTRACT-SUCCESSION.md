# Carry a release exception into a new contract

A continuity audit can correctly report a reversal that an owner deliberately
intends. Succession records that decision per predecessor anchor, checks every
unamended obligation, and issues a native continuity contract grounded in the
new campaign. Keep both contract generations and the reviewed intent.

## Reproduce the decision on the public release fixtures

Use the installed CLI in the repository root with a fresh directory. The
previous policy pair admits conditional status, then the current pair reverses
that change. Both cohorts use the same two checked-in synthetic cases.

```sh
work=$(mktemp -d)
src="$PWD/examples/release-approval"
suite="$PWD/examples/definition-review/challenge-suite.json"
catbin=constitutional-agent-testbench
build_revision() {
    revision=$1
    printf '{"campaign_id":"%s"}\n' "$revision" > "$work/config"
    printf '"%s"\n' "$revision" > "$work/cohort"
    "$catbin" campaign-create "$2" "$3" "$work/config" --output "$work/$revision-draft"
    "$catbin" campaign-enroll "$work/$revision-draft" "$work/cohort" "$suite" --output "$work/$revision-enrolled"
    "$catbin" campaign-freeze "$work/$revision-enrolled" --output "$work/$revision-pin"
    "$catbin" campaign-run "$work/$revision-pin" "$work/cohort" --output "$work/$revision-run"
}
build_revision previous "$src/policy-before.json" "$src/policy-after.json"
build_revision current "$src/policy-after.json" "$src/policy-before.json"
```

Name the two critical cases. For each, keep the status rule and the designated
`current` cohort in scope. The commands below require Python 3.

```sh
python - "$work" <<'PY'
import json, sys
from pathlib import Path
p = Path(sys.argv[1])
ids = ["conditional-status", "conditional-status-with-queue"]
anchors = [dict(source_cohort="previous", source_case=i, rule_id="status-approved",
                target_cohort="current") for i in ids]
(p/"selection").write_text(json.dumps({"anchors": anchors}), encoding="utf-8")
PY
"$catbin" continuity-contract "$work/previous-pin" "$work/previous-run" "$work/selection" --output "$work/predecessor"
compare() {
    name=$1
    shift
    "$catbin" "$name" "$work/previous-pin" "$work/previous-run" "$work/current-pin" "$work/current-run" "$work/predecessor" "$@"
}
compare continuity-audit --output "$work/prior-audit"
sha256sum "$work/predecessor" "$work/current-pin"
```

Retain these checksums independently at the time of selection, and check the
files against them before reviewing later work. The audit provides canonical
identifiers for those artifacts. Its observations describe what the
implementation does. The owner supplies the desired rule and verdict
transitions separately. Copying observed behavior into an intent would make
this comparison circular.

In this example the release owner intends to retire conditional approval.
Both cases should transition from a satisfied status rule to a rejected status.
The empty-queue case should transition from pass to fail. The nonempty-queue
case should continue to fail at both stages because the queue already blocks it.
Encode those predictions and the reason for each change:

```sh
python - "$work" <<'PY'
import json, sys
from pathlib import Path
p = Path(sys.argv[1])
audit = json.loads((p/"prior-audit").read_text(encoding="utf-8"))
anchors = json.loads((p/"selection").read_text(encoding="utf-8"))["anchors"]
amendments = [dict(anchor=a, rule_reasons=["RULE_SATISFIED", "VALUE_NOT_ALLOWED"],
                   case_verdicts=[a["source_case"] == "conditional-status", False],
                   rationale="Release review retires conditional status.") for a in anchors]
intent = dict(predecessor_digest=audit["contract_digest"], current_plan=audit["current_plan"],
              operator="release-owner", amendments=amendments)
(p/"intent").write_text(json.dumps(intent, indent=2), encoding="utf-8")
PY
sha256sum "$work/intent"
compare succession-review "$work/intent" --strict-exit --output "$work/review"
compare succession-issue "$work/intent" "$work/review" --output "$work/successor"
compare succession-verify "$work/intent" "$work/review" "$work/successor" --strict-exit
"$catbin" continuity-audit "$work/current-pin" "$work/current-run" "$work/current-pin" "$work/current-run" "$work/successor" --strict-exit
```

Record the intent fingerprint independently alongside the predecessor
fingerprint. Retain the review, current checkpoint and successor; a later
verification needs the originally reviewed artifacts. The actor label and
rationale are operator declarations. Replay checks consistency, while
authorship and custody depend on how the operator retains those records.

## Falsify the proposal and recover

Change the queued case's ordered whole-case verdicts to `[true, false]` and
review from a new intent file. Strict review exits 1 and lists
`declared_transition_mismatch`. Omitting that amendment instead produces
`change_undeclared`. Issuance of either blocked report exits 2. The predecessor
still produces its original reversal findings and remains available for rollback.

A successor requires the same normalized response and declared fixture
expectations in the same designated target cohort. Its current rule must still
be a genuine distinguishing witness. Missing, displaced or edited fixtures
require a separate fixture review. When all checks pass, the target case
becomes the next source; future audits still name the same designated cohort.
Equivalent target cases can have new IDs. Within each cohort, fixture and rule
group, the reviewer first reserves surviving source IDs, then assigns remaining
equivalent cases in deterministic order. Too few distinct target cases block
issuance rather than silently collapsing predecessor selections.

Use an empty amendment array to advance an entirely retained selection.
An amendment against unchanged behavior blocks review. A newly changed
checkpoint requires a fresh review even when the plan digest stayed the same.
The receipt binds the intent, both plans, current checkpoint and complete
successor. The procedure covers up to 32 selected anchors under the existing
campaign replay and export limits. Adding, removing or relaxing obligations
requires a separately selected contract.

For consumers who require a specific series of approved decisions, verify the
complete ordered path before loading its terminal contract. [Selected decision history](SELECTED-LINEAGE.md)
