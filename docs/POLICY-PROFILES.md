# Plan policy profiles for consumers retaining different obligations

A, B and C use the release-approval fixtures. A and C require the status rule to accept conditional approval. B retains the reviewed intermediate decision that rejects it. The original shared-policy decision is blocked. If these consumers can use separate policy profiles, the release owner can test an explicit placement before changing any system.

## Bind the complete roster and the allowed choices

Use the original `roster.json` and `delivery.json` from [joint qualification](JOINT-QUALIFICATION.md). Keep every consumer's original pin. The commands below assume that walkthrough's `cli` and `examples` variables. The catalog names the only policies eligible for this decision.

```sh
"$cli" profile-catalog \
  --member current "$examples/release-approval/policy-after.json" \
  --member legacy "$examples/release-approval/policy-before.json" --output catalog.json
printf '%s\n' '{"max_profiles":2,"together":[["a","c"]]}' > placement.json
"$cli" profile-request roster.json catalog.json placement.json --output request.json
"$cli" profile-plan roster.json delivery.json catalog.json request.json --strict-exit --output plan.json
"$cli" profile-verify roster.json delivery.json catalog.json request.json plan.json --strict-exit
```

Retain the request independently along with the roster and catalog used to create it. The request binds their fingerprints, the profile limit, and which consumers must share a policy. Overlapping declarations are transitive. Consumers absent from `together` remain individually eligible for placement. Changing the request constitutes a new placement decision.

The result is `placeable` with an exact minimum of two profiles. The plan assigns A and C to `current` and B to `legacy`. Every original consumer appears once. `eligible_by_consumer` identifies the catalog policies that meet each consumer's complete pinned case obligations. `groups` lists policies that qualify every member of each required co-location group. `policy_digests` identifies the normalized definitions used. No consumer receives a weaker fixture, replacement pin or partial success in this calculation.

## Export and qualify the groups

Each export replays the complete plan against the retained inputs and rechecks the selected group with ordinary joint qualification. Existing CLI consumers can use the files directly.

```sh
for name in current legacy; do
  for field in roster delivery policy qualification; do
    "$cli" profile-export roster.json delivery.json catalog.json request.json plan.json \
      --profile "$name" --component "$field" --output "$name-$field.json"
  done
  "$cli" joint-qualify "$name-roster.json" "$name-delivery.json" "$name-policy.json" --strict-exit
  "$cli" joint-verify "$name-roster.json" "$name-delivery.json" "$name-policy.json" "$name-qualification.json" --strict-exit
done
```

Across these two exported deliveries, the six case routes reproduce their original verdict and selected rule reasons. The original three-consumer roster remains blocked on either shared policy. Local profile artifacts describe a possible placement only. This tool does not install policies, change consumer configuration, or route traffic.

To restore the artifacts in a fresh directory, copy the independent roster, complete original delivery, catalog and selected request. Replay the plan, then re-export and verify each group's four files. An edited plan or a changed catalog under the same request blocks export. An input path cannot double as an output.

## Read a blocked result

- With `max_profiles` set to 1 on the same two-policy catalog, the result is `profile_limit_exceeded`. The minimum remains 2. No assignments can be exported.
- If A and B must share one profile, `uncovered_group` identifies a group with no jointly qualifying catalog policy. The minimum is JSON `null`. Adding more profile slots cannot resolve that pair within the given catalog.
- Omitting B from the delivery under the original request is an input error. Preserve the full delivery or obtain a new independent roster for a genuinely different membership decision.

`profile-plan --strict-exit` returns 1 for a valid blocked decision. `profile-verify --strict-exit` returns 0 for a reproduced positive or negative report and 1 for a modified report. Invalid scope, omitted inputs and attempts to export an incomplete placement return 2.

The exact search supports 1–16 consumers and 1–16 distinct normalized catalog policies. It evaluates each policy once per distinct pinned response, subject to the combined 8,192 response-rule limit and the existing 1,000,000-byte artifact limits. It minimizes profile count over the supplied catalog. Among equal minima it selects the lexicographically first policy-name combination, then assigns each required group to the first selected name it qualifies for. Results cover the retained fixtures only. Roster, catalog and placement authority and freshness depend on independent custody.

To check that a recipient received every component under its planned profile name, see [profile handoff](PROFILE-HANDOFF.md).
