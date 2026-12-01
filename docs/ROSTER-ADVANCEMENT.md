# Keep every consumer when advancing a reviewed policy decision

Three consumers share the release-approval policy. B selected the intermediate decision that revoked conditional approvals. B has since selected a reviewed successor restoring the exception. The release owner needs to demonstrate that B advanced from its actual old selection, that A and C retained their obligations, and that the candidate now meets all three consumers' requirements.

Use a separate target roster for the new pins. Keep both rosters, the old delivery and the native decisions so the previous release decision can still be reproduced. The release owner controls roster membership and obtains each current or replacement pin independently. Evidence submitted with the delivery cannot establish who authorized a pin or whether a newer selection exists.

## Review B's successor

Follow the [joint qualification walkthrough](JOINT-QUALIFICATION.md) through its three-consumer decision. Work in the same fixture directory with the same `examples` and `cli` variables. The previous selection for B ends after A→B. The full archive continues through B→C. B's separately selected successor happens to match C's selection in this synthetic example.

```sh
policy="$examples/release-approval/policy-after.json"
"$cli" joint-roster --member a a.pin --member b c.pin --member c c.pin --output successor-roster.json
"$cli" joint-advance-proof complete.json b-selection.json selection.json --output b-proof.json
"$cli" joint-advance-evidence --member b b-proof.json --output evidence.json
"$cli" joint-advance-review roster.json delivery.json "$policy" successor-roster.json evidence.json --strict-exit --output amendment.json
```

The review reconstructs B's old pack from the exact selected prefix and its replacement from the full native history. It checks each against its independently selected roster pin. A and C keep their existing packs. The `changes.b` entry identifies the old and new pack, both hop counts and the appended native review digest. The old release has three conflicts. The proposed release has none and all six routed cases qualify, including the queued response for each consumer.

For multiple simultaneous advances, list each changed consumer once in `joint-advance-evidence` and include its own successor pin in the target roster. Every unchanged consumer still participates in the final qualification. The review identifies its remaining case mismatches or contradictory obligations if a holdout persists. A batch succeeds only when the candidate meets every consumer's obligations.

## Apply and independently recheck

```sh
"$cli" joint-advance-apply roster.json delivery.json "$policy" successor-roster.json evidence.json amendment.json --output successor-delivery.json
"$cli" joint-qualify successor-roster.json successor-delivery.json "$policy" --strict-exit --output qualified.json
"$cli" joint-verify successor-roster.json successor-delivery.json "$policy" qualified.json --strict-exit
"$cli" joint-qualify roster.json delivery.json "$policy" --strict-exit
```

Apply replays the review and writes an ordinary version 1.0 joint delivery. The existing qualification CLI can use that file immediately. The final command reproduces the original blocked release and exits 1. To recover into a clean directory, copy the old roster and delivery, the independently retained target roster, the candidate, the native archive and both selections. Rebuild the proof and named evidence, rerun review and apply, then compare the resulting delivery and qualification report with the retained copies.

## Diagnose a blocked advance

- A directly reviewed A→C shortcut reaches the same terminal contract. It lacks B's previously selected A→B decision and cannot establish a B→C advance.
- A target roster with a deleted or renamed consumer, missing or extra proof, an unchanged selection presented as an advance, a damaged native decision or a different target pin fails with exit 2. Reacquire the correct native files and independent pins.
- The narrower `policy-before.json` remains unacceptable after all three consumers accept conditional status. A valid review exits 1 with `--strict-exit` and identifies the affected consumers and cases. Apply exits 2 for that blocked review and leaves existing files intact.
- An edited or stale review fails replay, including when a different candidate also qualifies. Keep the original inputs alongside the corresponding review, or generate a fresh review for the intended candidate.

An amendment retains the same 1–16 consumer names. Native selections support up to eight hops each and a batch replays at most 32 predecessor-plus-successor hops. Existing artifact size, fixture and rule-evaluation limits continue to apply. Native proof files carry source campaign fixtures and review rationales and require the same access controls as their archives. This workflow qualifies only the selected responses under the supplied policy. It operates on local files and issues no release authority.
