<p align="center"><img src=".github/assets/banner.svg" alt="Constitutional Agent Testbench. A deterministic contract checker for structured AI outputs: it evaluates a JSON response against a declared, machine-readable policy, and PrecedenceTrace checks whether permuting peer rules changes the result. Shown as four rule plates that swap places on one beam while the verdict ring below stays green." width="100%"></p>

# Constitutional Agent Testbench

**A deterministic contract checker for structured AI outputs.**

![build](https://img.shields.io/github/actions/workflow/status/EauDoon/constitutional-agent-testbench/ci.yml?branch=main)

Your model or agent returns JSON, and another step acts on it. Declare the rules that JSON must meet, and get the same verdict every time: on your laptop, in CI, or in the workflow that receives the response. The checker tests the fields you declare. It does not judge whether an answer is true or safe.

It needs Python 3.11 or newer and nothing else: no model, API key or runtime dependency.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/EauDoon/constitutional-agent-testbench/main/.github/assets/playground-dark.png">
  <img src="https://raw.githubusercontent.com/EauDoon/constitutional-agent-testbench/main/.github/assets/playground-light.png" alt="The browser playground. A policy with four rules on the left, a rejected release response in the middle with the failing line marked, and the verdict for each rule on the right." width="100%">
</picture>

## Try it in a browser

Download [`docs/playground.html`](docs/playground.html) and open it. Edit a policy and a response side by side, and each failure appears on the line that caused it. The page makes no network requests and stores nothing. Its results match the command line tool, which a test checks on more than 11,000 generated cases.

To open your own files in it:

```sh
constitutional-agent-testbench playground policy.json response.json --export-html playground.html
```

## Quick start

```sh
git clone https://github.com/EauDoon/constitutional-agent-testbench
cd constitutional-agent-testbench
python -m pip install --no-deps .
constitutional-agent-testbench evaluate examples/policy.json examples/failing-response.json --format text --strict-exit
```

```text
FAIL public-example-policy: 4 of 5 rules failed
  fail  decision-accepted   decision    value differs from the declared value
  fail  risk-level-allowed  risk_level  value is outside the allowed set
  fail  blocked-is-false    blocked     value is not the boolean false
  fail  actions-empty       actions     value is not an empty array
  pass  summary-present     summary     satisfied
```

This fixture fails on purpose, so the command exits **1**. A passing response exits **0**, and invalid input exits **2**. Keep `--strict-exit` in automated checks: without it, a completed evaluation exits 0 even when the response fails.

## Use it on your own responses

**1. Draft a policy.** Put some responses you already accept in a JSON array. The draft accepts all of them, so your work is to tighten it.

```sh
constitutional-agent-testbench draft-policy accepted.json --output policy.json
```

**2. Check a response.** Without `--format`, the result is stable JSON with a reason code for each rule.

```sh
constitutional-agent-testbench evaluate policy.json response.json --strict-exit
constitutional-agent-testbench explain policy.json response.json
```

**3. Keep a suite.** Save good and bad cases with the result you expect. Then ask which rules have a case that they reject on their own. A rule without one could be deleted and no test would notice.

```sh
constitutional-agent-testbench run-suite policy.json suite.json --format text --strict-exit
constitutional-agent-testbench witness-map policy.json suite.json
```

Rules cover required fields, exact and allowed values, types, ranges, lengths, conditions, comparisons between two fields, and every item of a list. The [policy format](docs/POLICY.md) lists every rule kind and its fields. Start from the [basic](examples/policy.json), [typed](examples/typed-policy.json) or [conditional](examples/conditional-policy.json) example.

## Run it in GitHub Actions

```yaml
permissions:
  contents: read
steps:
  - uses: actions/checkout@v7
  # Replace main with a commit SHA to pin the version.
  - uses: EauDoon/constitutional-agent-testbench@main
    with:
      policy: policy.json
      suite: suite.json
      prove-rules: true
```

The step fails when a case does not match its expected result, and it writes a table to the job summary. `prove-rules` also fails it when a rule has no case of its own. See the [CI guide](docs/CI.md) for every input, JUnit reports and other CI systems.

## Call it from Python

```python
from constitutional_agent_testbench import evaluate_response, validate_policy

policy = validate_policy(policy_document)
result = evaluate_response(policy, response)
if not result["passed"]:
    failed = [rule["rule_id"] for rule in result["rule_results"] if not rule["passed"]]
```

The package is typed. Its public functions are listed in [`__init__.py`](src/constitutional_agent_testbench/__init__.py).

## Go further

| To do this | Read |
| --- | --- |
| Look up a rule kind, its fields or a reason code | [Policy format](docs/POLICY.md) |
| Look up a command, flag or exit code | [Operator guide](docs/OPERATOR.md) |
| Build, split, reduce and replay a fixture suite | [Corpus guide](docs/CORPUS.md) |
| Move from one policy to the next with evidence | [Migration campaigns](docs/CAMPAIGNS.md) |
| Compare a policy with an OPA or Cedar decision log | [Decision log guide](docs/DECISION-LOGS.md) |
| Sign an allow or deny decision for one exact action | [Consequence Rail guide](docs/RAIL.md) |
| Check that rule order does not change a result | [Rule order guide](docs/RULE-ORDER.md) |
| See how the modules and evidence fit together | [Evidence map](docs/architecture.html), open it from a checkout |

Current package version: **2.12.0**. [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Provenance](PROVENANCE.md)

## License

[Apache License 2.0](LICENSE) and [NOTICE](NOTICE). Revisions through 0.5.19 were published under MIT.
