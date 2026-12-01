# Verify the decision history selected by a consumer

A release owner issues contract B after retiring an exception and contract C
after restoring it. A separate direct review from A to C can produce exactly
the same native C contract. A downstream consumer that needs evidence of
both decisions must check their ordered reviews, in addition to its endpoints.

The inputs are ordinary 2.0 campaign checkpoints, 2.3 continuity contracts and
2.4 succession intents and reports. An archive holds copies of this source
material for offline replay. Fixture responses and review rationales may be
sensitive. Keep the archive with the same access restrictions as the campaigns.

## Reproduce the public-fixture case

From the checkout, with the package installed in your current Python
environment, run the following. The fixture helper writes to a new directory
and refuses to replace an existing one. It uses the shipped release-approval
policies and challenge suite to produce the two-hop history A→B→C and a
direct A→C review. Both paths produce the same terminal contract.

```sh
work=$(mktemp -d)
python scripts/lineage_example.py "$work/fixtures"
cd "$work/fixtures"
cli=constitutional-agent-testbench

"$cli" lineage-start a-pin.json a-run.json origin.json --output genesis.json
"$cli" lineage-append genesis.json b-pin.json b-run.json ab-intent.json ab-review.json ab-contract.json --output prefix.json
"$cli" lineage-append prefix.json c-pin.json c-run.json bc-intent.json bc-review.json bc-contract.json --output complete.json
"$cli" lineage-append genesis.json c-pin.json c-run.json ac-intent.json ac-review.json ac-contract.json --output shortcut.json
```

**Consumer trust input.** Independently retain the origin pin, run and
contract, the succession review for each approved decision in order, and the
expected destination pin, run and contract. Use those copies to create a
selection. In this tutorial all files share one temporary directory so the
transcript is reproducible. In actual use, keep the selection or its file
SHA-256 separately from the incoming delivery. A selection derived solely
from the received archive would let the sender choose which history to check.

```sh
"$cli" lineage-select a-pin.json a-run.json origin.json selected-reviews.json c-pin.json c-run.json bc-contract.json --output selection.json
sha256sum selection.json
"$cli" lineage-check complete.json selection.json --strict-exit
"$cli" lineage-deliver complete.json selection.json --output delivered.json
```

The check replays every native succession against the prior verified endpoint
and compares its canonical review digest with the corresponding independent pin.
Both the origin and destination bind a plan, exact checkpoint and native
contract, including operator reviews recorded in the checkpoint. The result
lists the verified review digests in order and the last verified endpoint.
The exported artifact works directly with the existing continuity CLI:

```sh
"$cli" continuity-audit c-pin.json c-run.json c-pin.json c-run.json delivered.json --strict-exit
"$cli" lineage-check shortcut.json selection.json --strict-exit
```

The shortcut check exits 1 with `review_pin_mismatch`. Its step is a valid
individual succession; it does not contain the first independently selected
review. Terminal export on that archive exits 2.

## Recover and resume

A document truncated at the first complete hop is a valid prefix archive.
Trying to deliver from it fails. Recover to a separate output, reacquire the
genuine second decision, and append it:

```sh
"$cli" lineage-check prefix.json selection.json --strict-exit
"$cli" lineage-recover prefix.json selection.json --output recovered-prefix.json
"$cli" lineage-append recovered-prefix.json c-pin.json c-run.json bc-intent.json bc-review.json bc-contract.json --output rebuilt.json
"$cli" lineage-check rebuilt.json selection.json --strict-exit
"$cli" lineage-deliver rebuilt.json selection.json --output rebuilt-contract.json
```

A malformed step, altered native intent, out-of-order review or missing hop
ends replay at the first failure. The reported `verified_hops` counts the
preceding complete and selected decisions. An extra unselected suffix also
blocks delivery; recovery can discard it after checking the selected endpoint.
An origin mismatch or a fully replayed path inconsistent with the destination
pins requires independent reconciliation. There is no recoverable archive
prefix when the document itself cannot be read as bounded strict JSON.

Archives support up to eight decisions and the existing 1,000,000-byte
formatted artifact limit. Native campaign and replay limits apply at every
step. A zero-hop selection requires the origin and destination to agree
exactly. A verified older selection establishes an older history; freshness
and the choice of authorized receipts require a current independent operator
record. The check establishes reproducibility of that history, without
authenticating reviewer identity or exercising any production authority.

For a standalone check of a proposed policy against these selected obligations, see [consumer qualification](CONSUMER-QUALIFICATION.md).
