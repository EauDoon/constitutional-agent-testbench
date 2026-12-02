# Verify profile handoffs at the receiving end

The two native cohorts from [policy profile placement](POLICY-PROFILES.md) can each pass `joint-verify` even when the sender has accidentally delivered the same one twice. A receiving operator needs to know which cohort was assigned to each profile and which files to request again.

## Prepare the independent manifest

On the source side, retain the complete roster, delivery, catalog, placement request and accepted plan. Use the name of each profile in the plan when exporting its four native files. This example continues the two-profile walkthrough and uses the same filenames.

```sh
cli=constitutional-agent-testbench
"$cli" profile-manifest roster.json delivery.json catalog.json request.json plan.json --output manifest.json
sha256sum manifest.json
```

Retain the manifest or its file fingerprint independently of the incoming files. The recipient must know which source manifest is intended. A sender able to replace both the files and the trusted manifest could select a different placement. The manifest contains the source plan fingerprint, profile names, assigned consumer names, and the canonical JSON SHA-256 of each native policy, roster, delivery and qualification. It omits the responses and policy definitions. Component fingerprints survive changes in JSON key order and whitespace. The optional file fingerprint above covers the exact manifest bytes.

## Check the received files

On the recipient side, place the trusted manifest and the received files in a clean directory. No source roster, full catalog, original request or plan is required. The following Bash example labels the eight explicit file paths; the CLI does not follow paths from a manifest.

```bash
items=()
for name in current legacy; do
  for field in policy roster delivery qualification; do
    items+=(--item "$name" "$field" "$name-$field.json")
  done
done
constitutional-agent-testbench handoff-audit manifest.json "${items[@]}" --strict-exit --output audit.json
```

`ready: true` means every named slot matched its commitment, every grouped roster matched its assigned consumer names, and both ordinary joint qualification reports replayed as qualifying. In this example `current` carries A and C and `legacy` carries B. Swapping both complete cohorts leaves all three consumers represented and both native packets internally valid, but all eight slots differ from this manifest.

The audit returns 1 in strict mode for incomplete or inconsistent deliveries. `needed` names each missing, unreadable or mismatched slot. An omitted slot is `missing`; an explicitly named file that cannot be read as bounded strict JSON is `unreadable`. A profile's `native_replay` is `null` until all its components match, then true or false. If all component fingerprints match but native replay fails, compare the independently retained manifest and the original source artifacts. There is no mismatching file to redeliver in that case. Unknown profiles, duplicate slots, unsupported components and malformed manifests exit 2.

## Redeliver one original component

If the audit identifies only `legacy.delivery`, the operator at the source can supply the original native file under a new output path.

```sh
constitutional-agent-testbench handoff-redeliver roster.json delivery.json catalog.json request.json plan.json audit.json \
  --profile legacy --component delivery --output restored-legacy-delivery.json
```

The source rebuilds its manifest, checks that the audit belongs to that handoff and verifies the requested slot is listed as deficient. A valid request returns exactly that native component. A healthy slot, a foreign audit or an inconsistent list of deficiencies exits 2 before writing output. The audit records a recipient's observations; it does not authenticate its author or prove that a file remains missing.

At the recipient, point that slot's `--item` path to the replacement, keep the other seven files, then rerun the full audit. Interrupted repairs remain incomplete on the next audit. A clean recovery requires the separately retained manifest and the native component files. The source can regenerate the same files from its original inputs and accepted plan.

Each native component and each manifest or audit is a separate bounded JSON artifact with the existing 1,000,000-byte limit. Files are checked one profile at a time, with up to 16 profiles, four components per profile and 16 original consumers in total. The audit describes these pinned offline artifacts and does not install policies or route traffic.
