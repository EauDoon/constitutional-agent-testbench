# Review a policy migration over several fixture suites

A campaign records which policies and fixture cohorts an operator agreed to
test, which runs finished, and how each observed change was handled. Package
2.0 adds campaign schema 1.0. Existing policy schemas 1.0–1.2 and suite schemas
1.0–1.1 work directly. The one-suite commands and their exit codes still work.

## Freeze the inputs

Run these commands from the repository root with the CLI installed. Use a new
local directory for the artifacts. The cohort argument is a JSON string.
Keep the frozen checkpoint separately for replay.

```sh
mkdir review
printf '%s\n' '{"campaign_id":"approval-november"}' > review/config.json
printf '%s\n' '"approvals"' > review/cohort.json
src=examples/release-approval
constitutional-agent-testbench campaign-create "$src/policy-before.json" "$src/policy-after.json" review/config.json --output review/draft.json
constitutional-agent-testbench campaign-enroll review/draft.json review/cohort.json "$src/suite-before.json" --output review/enrolled.json
constitutional-agent-testbench campaign-freeze review/enrolled.json --output review/frozen.json
```

Enroll additional cohorts before freezing. A name is unique within the plan.
Case IDs are scoped to their cohort. The freeze digest includes the campaign
ID, both policies, cohort names and every fixture and expectation. Changing any
of these starts a new campaign. Checkpoints contain the complete policies and
fixture responses. Store them with the same access controls as those inputs.

## Resume or combine runs

```sh
constitutional-agent-testbench campaign-run review/frozen.json review/cohort.json --output review/ran.json
constitutional-agent-testbench campaign-findings review/ran.json --output review/queue.json
constitutional-agent-testbench campaign-close review/ran.json --strict-exit
```

The last command exits 1 for this example. The conditional-status fixture
newly passes. The conditional-status-with-queue fixture still fails overall,
but its status-rule assertion now mismatches. Both changes require review.

Run another cohort from the latest checkpoint to resume sequential work.
Parallel operators can run distinct cohorts from the same frozen plan and
join their output with `campaign-join LEFT RIGHT --output JOINED`. Runs are
idempotent. The join replays results. A conflicting result or divergent review
history fails and leaves both inputs intact. For conflicting reviews, examine
the histories, choose a common base or one operator's branch, and enter a
reconciled disposition with a rationale. Keep the originals as evidence.

## Record a decision and produce a closeout

For each item in `queue.json`, copy its full `id` into a JSON decision. Supply
a reviewer identifier and a rationale suitable for inclusion in the report.

```json
{
  "finding_id": "<full finding digest>",
  "reviewer": "release-owner",
  "disposition": "block",
  "rationale": "The conditional status requires an owner decision before adoption.",
  "previous": null
}
```

```sh
constitutional-agent-testbench campaign-review review/ran.json review/decision.json --output review/reviewed.json
constitutional-agent-testbench campaign-close review/reviewed.json --output review/interim.json
```

Each review starts from the latest state. Set the disposition to `accept` to
record intentional drift. To revise a decision, use its `last_digest` from the
interim closeout as `previous`. A stale predecessor fails. A repeated identical
decision at the head is safe to retry. Earlier decisions and their rationale
remain in the history. When all cohorts ran and the latest disposition for
every finding is `accept`, close the final state and verify independently.

```sh
constitutional-agent-testbench campaign-close review/final-state.json --strict-exit --output review/closeout.json
constitutional-agent-testbench campaign-verify review/frozen.json review/final-state.json review/closeout.json --strict-exit
```

Verification compares the frozen plan, recomputes each recorded cohort and
reconstructs the entire closeout. It can verify a faithful report that still
has blockers. Check `recomputed_ready` or use the close command's strict gate
for the adoption decision. A reviewer name is operator-supplied. These
unsigned files provide reproducibility; establish authorship or custody
separately when needed.

## Compare two campaigns

Use `campaign-compare PRIOR_STATE CURRENT_STATE` once all cohorts have run.
It reports introduced, recurring, changed and resolved findings for identical
cases. A case added, removed or replaced is reported separately so removing
a failing fixture cannot count as a resolution. Changed expectations or
responses under an existing case ID count as replacement. Cohort renaming
changes case identity. The comparison covers observed fixture behavior.

## Limits and recovery

Campaigns support 16 cohorts and 8192 rule-case evaluations, counted as the
number of cases times the combined rule counts of both policies. Each finding
supports 32 review entries and each rationale 500 characters. Strict JSON
input and artifact size limits apply to every step, including the richer
findings and closeout. Split large migrations into smaller frozen campaigns
if evidence exceeds the limit. Keep previous exports to resume after a failed
operation. Every command accepts a single stdin input and can write atomically
with `--output`. The destination must differ from every input. Exit code 2
means the operation failed validation. The evaluator treats fixture strings,
including command-like text, as ordinary data.

## Find definition changes that existing fixtures miss

Package 2.1 reads existing campaign 1.0 checkpoints. Use the definition
evidence gate when the review needs a distinguishing fixture for each changed
rule. The original fixture closeout and its verifier retain their 2.0 contract.

For a runnable example, create a campaign from the two release-approval
policies as above. Enroll `examples/definition-review/initial-suite.json`
as the original cohort, freeze, and run it. The resulting `review/ran.json`
passes the original closeout. Both initial responses yield the same rule
results under both policies. The candidate also allows a conditional status
that neither response uses.

```sh
constitutional-agent-testbench campaign-impact review/ran.json --strict-exit
printf '%s\n' '"challenge"' > review/challenge.json
suite=examples/definition-review/challenge-suite.json
constitutional-agent-testbench campaign-preview review/ran.json review/challenge.json "$suite" --strict-exit
constitutional-agent-testbench campaign-extend review/ran.json review/challenge.json "$suite" --output review/expanded-frozen.json
constitutional-agent-testbench campaign-run review/expanded-frozen.json review/challenge.json --output review/expanded-run.json
constitutional-agent-testbench campaign-impact review/expanded-run.json --strict-exit
constitutional-agent-testbench campaign-impact-close review/expanded-run.json --strict-exit
```

The first impact gate exits 1 and identifies `status-approved`. The preview
shows two distinguishing fixtures. One still fails overall because of a
second rule. Extension preserves completed cohort digests after recomputation
and creates a new plan digest. Earlier dispositions refer to the previous
plan. Re-review findings against the expanded scope, retaining old checkpoints
for audit. The last command above exits 1 until the operator reviews the new
findings, even though definition coverage passes.

Use `campaign-findings` and `campaign-review` as above, then produce the
strong closeout and replay it against the expanded frozen plan:

```sh
constitutional-agent-testbench campaign-impact-close review/final-expanded-state.json --strict-exit --output review/impact-closeout.json
constitutional-agent-testbench campaign-impact-verify review/expanded-frozen.json review/final-expanded-state.json review/impact-closeout.json --strict-exit
```

Rule IDs connect baseline and candidate definitions. Modified rules require
a changed rule reason on a fixture. Added or removed rules require a failing
case on the side where they exist. A skipped guard and an applicable passing
rule have different reasons. The report records total witnesses and the first
eight case references per rule, and counts cases on which either side applied.
Per-case verdict changes can involve several rules. Definition values and
fixture responses stay in the source checkpoint.

Simple ordering changes to a `one_of` value set or `type` list are recorded
as representation changes. Relative reordering of shared rules is reported
separately; use `check-order` to investigate ordering. Policy metadata is
bound by the plan digest. Other equivalent rewrites can produce definition
gaps that no input can close, such as reordered guard conditions. The strong
gate remains open in that case. A green gate demonstrates at least one
distinguishing observation per changed rule across the complete campaign;
it gives no exhaustive behavior or branch-coverage guarantee. Verification
can succeed on an accurate blocked report. Inspect `recomputed_ready` to
see the adoption result.

## Compare campaign revisions

Use a revision study when both the policy pair and the fixture population have changed. The guide walks through independently pinning both campaigns, replaying the comparison and carrying selected evidence forward. [Revision studies](REVISION-STUDIES.md)
