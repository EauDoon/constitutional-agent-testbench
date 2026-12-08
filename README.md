<p align="center"><img src=".github/assets/banner.svg" alt="Constitutional Agent Testbench. A deterministic contract checker for structured AI outputs: it evaluates a JSON response against a declared, machine-readable policy, and PrecedenceTrace checks whether permuting peer rules changes the result. Shown as four rule plates that swap places on one beam while the verdict ring below stays green." width="100%"></p>

# Constitutional Agent Testbench

**A deterministic contract checker for structured AI outputs.**

![build](https://img.shields.io/github/actions/workflow/status/EauDoon/constitutional-agent-testbench/ci.yml?branch=main)

Check a JSON response against explicit rules before another workflow relies on it. For example, require a summary, reject an unexpected decision, or check that a list of actions is empty. The checker tests the fields you declare, not whether an answer is true or safe.

![Workflow showing policy and JSON validation, rule evaluation, an optional peer-rule order check, and stable reporting.](https://raw.githubusercontent.com/EauDoon/constitutional-agent-testbench/main/.github/assets/project-overview.svg)

## Quick start

From a source checkout or unpacked source distribution, use Python 3.11 or newer. No model, API key or agent installation is needed.

```sh
python -m pip install --no-deps .
constitutional-agent-testbench validate-policy examples/policy.json
constitutional-agent-testbench evaluate examples/policy.json examples/passing-response.json --strict-exit
constitutional-agent-testbench evaluate examples/policy.json examples/failing-response.json --strict-exit
```

The passing fixture exits **0**; the failing fixture intentionally exits **1**. Invalid inputs or command arguments exit **2**. Keep `--strict-exit` in automated checks: otherwise a completed evaluation exits 0 even when the response fails its policy.

## Read the result

The evaluator returns a verdict for each rule, with a stable reason code. It can check required fields, allowed values, types, ranges and lengths. Newer policy schemas support conditional checks, comparisons between fields and checks on each list item. A missing required path fails. See the [example policy](examples/policy.json) and [CLI guide](docs/OPERATOR.md).

A passing example doesn't prove a rule can catch a failure. Use `witness-map` to see which rules have their own negative test rather than failing only alongside another rule:

```sh
constitutional-agent-testbench witness-map examples/policy.json examples/regression-suite.json
```

## Go further

- [Policy evidence map](docs/architecture.html): open in a browser from the checkout to explore the checks.
- [Fixture and replay guide](docs/CORPUS.md): test your own examples and reproduce a receipt.
- [Migration campaigns](docs/CAMPAIGNS.md): compare an old and new policy on the same cases.
- **PrecedenceTrace** checks whether changing the order of two to seven peer rules changes results for a fixed response. It is not proof about other responses.
- [Consequence Rail](docs/RAIL.md): inspect a separate authorization record. The checker never executes the action. Cryptographic signing is optional; the core evaluator uses the standard library.

Current package version: **2.11.0**. [Changelog](CHANGELOG.md) · [Provenance](PROVENANCE.md)

## License

[Apache License 2.0](LICENSE) and [NOTICE](NOTICE). Revisions through 0.5.19 were published under MIT.
