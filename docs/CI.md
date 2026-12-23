# Run the checks in CI

## GitHub Actions

The repository is a composite action. It runs from the checked-out source, installs
nothing and needs only `contents: read`.

```yaml
name: Response policy
on: [push, pull_request]
permissions:
  contents: read
jobs:
  policy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      # Replace main with a commit SHA to pin the version.
      - uses: EauDoon/constitutional-agent-testbench@main
        with:
          policy: policy.json
          suite: suite.json
          prove-rules: true
          junit: reports/policy.xml
```

| Input | Default | Purpose |
| --- | --- | --- |
| `policy` | required | Policy JSON file. |
| `response` | none | One JSON response to check. |
| `suite` | none | Saved cases with expected results. Give `response`, `suite` or both. |
| `prove-rules` | `false` | Also fail when a rule never rejects a case on its own, or never passes one while it applies. Needs `suite`. |
| `junit` | none | Path for a JUnit XML report. |
| `strict` | `true` | Fail the step when a check fails. With `false`, read the `passed` output. |

The `passed` output is `true` or `false`. The step exits 1 when a check fails and 2
when an input is missing or invalid; `strict: false` changes only the first case.
The log, annotations and job summary name rules, paths, case IDs and reason codes.
They never copy a response value.

The runner needs Python 3.11 or newer. The current `ubuntu-latest`, `windows-latest`
and `macos-latest` images have it. Add `actions/setup-python` first on older images
or a self-hosted runner.

### Check what an agent produced in the same job

```yaml
      - run: ./my-agent --json > response.json
      - uses: EauDoon/constitutional-agent-testbench@main
        with:
          policy: policy.json
          response: response.json
```

A later step runs only when the response passes.

## Other CI systems

Install from the repository, then use `--strict-exit` as the gate. Pin a commit in
the URL for repeatable builds.

```sh
python -m pip install "git+https://github.com/EauDoon/constitutional-agent-testbench@<COMMIT>"
constitutional-agent-testbench run-suite policy.json suite.json --format junit --output policy.xml --strict-exit
```

`--format` works on `evaluate` and `run-suite`:

| Format | Use |
| --- | --- |
| `json` | The default and the stable contract. Parse this one. |
| `text` | A short table for a terminal or a build log, failures first. |
| `markdown` | A table for a job summary or a pull request comment. |
| `junit` | A test report. Each rule or case is one test. |

The format never changes the exit code. The wording of the three readable formats
can change between versions.
