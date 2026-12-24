# Check that rule order does not matter

`check-order` runs PrecedenceTrace. It takes one policy with two to seven rules and one
response, evaluates every order of the rules, and reports anything that changes.

```sh
constitutional-agent-testbench check-order examples/policy.json examples/passing-response.json --strict-exit
```

The built-in evaluator reports rules in the order you give them, so a clean result for
most policies is `PRESENTATION_ONLY_DRIFT` with `conforms_within_coverage` set to `true`.
The check is most useful for your own evaluator, which you pass to
`check_order_conformance(policy, response, evaluator=...)` in Python.

| Status | Meaning |
| --- | --- |
| `NO_VARIANCE_OBSERVED` | Nothing changed. |
| `PRESENTATION_ONLY_DRIFT` | Only the order of the results changed. |
| `SEMANTIC_ORDER_DRIFT` | The overall verdict or the verdict of a rule changed. |
| `EVIDENCE_ORDER_DRIFT` | The kind, path or reason code of a rule changed. |
| `PARTICIPATION_ORDER_DRIFT` | The set of rules that were evaluated changed. |
| `COMPOUND_ORDER_DRIFT` | More than one of the three changes above happened. |
| `INCOMPLETE_RULE_COVERAGE` | A stable result left out a declared rule. |
| `INCONCLUSIVE_NONDETERMINISTIC` | The same order gave different results when it ran again. |

Each order runs three times. A policy with eight or more rules, more than 100,000,000 bytes
of work or a report above 1,000,000 bytes is refused with `ORDER_CHECK_TOO_LARGE`. The tool
never samples some orders and calls the result complete.

An evaluator you pass in is trusted Python code. The check does not sandbox it or stop it.
A clean result covers this policy and this response. It is not a proof for others.
