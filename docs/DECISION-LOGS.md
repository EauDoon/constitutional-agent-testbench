# Compare with another engine's decision log

If the same rules also run in Open Policy Agent (OPA) or Cedar, replay the decisions that
engine logged through your Testbench policy. The report lists every input where the two
verdicts differ.

```sh
constitutional-agent-testbench compare-decision-log examples/conditional-policy.json \
  examples/decision-logs/cedar-decisions.json --format cedar --input-path context --strict-exit
```

This example exits 1. The engine allowed `refund-002`, a refund larger than its order, and
the report names `refund-at-most-order-total` as the rule that the engine's policy lacks.

| Format | One logged decision | The engine's verdict |
| --- | --- | --- |
| `opa` | A decision log event with `input` and `result`, as JSON Lines or an array | `result` when it is a boolean, otherwise the boolean at `--result-path` (default `allow`) |
| `cedar` | `{"request": {...}, "decision": "Allow"}`, with an optional `id` | `Allow` or `Deny`, in any case |
| `generic` | One item of `{"log_version": "1.0", "decisions": [{"decision_id": "a", "input": {...}, "allow": true}]}`; `decision_id` is optional | `allow` |

- `--input-path` replays one field of each input, such as the `context` of a Cedar request.
- `--decision-path` keeps only the OPA events with that `path`. The rest count as `skipped`.
- The report counts `engine_more_permissive` (the engine allowed what the policy fails) and
  `engine_more_restrictive`. It lists up to 256 disagreements with their failed rules and
  never copies an input value. `--strict-exit` returns 1 when there is a disagreement.
- `import-decision-log` turns up to 256 decisions into a fixture suite, with the engine's
  verdict as `expected_passed`. Then `run-suite` and the [corpus tools](CORPUS.md) work on
  them. The suite contains the original inputs.
- An event with `erased` or `masked` fields, a verdict that is not a boolean, or an input
  that is not an object stops the run with `INVALID_DECISION_LOG`. A log holds at most
  10,000 decisions and 1,000,000 bytes.

The files in [`examples/decision-logs/`](../examples/decision-logs) were written by hand in
each engine's format. They were not captured from a running engine.
