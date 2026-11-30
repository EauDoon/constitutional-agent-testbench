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
