"""Run the policy checks for ``action.yml`` from the checked-out source.

The action installs nothing. Inputs arrive as ``TESTBENCH_*`` environment
variables. The step summary, annotations and log name rules, paths, case IDs and
reason codes, never a response value.

Exit 0 when the checks pass or ``strict`` is false, 1 when a check fails, and 2
when an input is invalid. Invalid input fails the step even without ``strict``.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from constitutional_agent_testbench import (evaluate_response, evaluate_suite,  # noqa: E402
                                            render_evaluation, render_suite, validate_policy, witness_gate)
from constitutional_agent_testbench.common import TestbenchError, load_json, write_text  # noqa: E402


class ActionInputError(TestbenchError):
    """Raised when the workflow passes an unusable input."""

    code = "INVALID_ACTION_INPUT"


class _Reported(Exception):
    """An input error that already has its annotation."""


def _flag(name: str) -> bool:
    value = os.environ.get(f"TESTBENCH_{name}", "").strip().lower()
    if value not in ("true", "false"):
        raise ActionInputError(f"{name.lower().replace('_', '-')} must be true or false.")
    return value == "true"


def _escape(text: str, *, is_property: bool = False) -> str:
    """Escape text for a workflow command so that it cannot start another one."""

    pairs = [("%", "%25"), ("\r", "%0D"), ("\n", "%0A")]
    if is_property:
        pairs += [(":", "%3A"), (",", "%2C")]
    for raw, escaped in pairs:
        text = text.replace(raw, escaped)
    return text


def _annotate(path: str, message: str, line: int | None = None) -> None:
    position = f",line={line}" if line is not None else ""
    print(f"::error file={_escape(path, is_property=True)}{position}::{_escape(message)}")


def _append(variable: str, text: str) -> None:
    target = os.environ.get(variable)
    if target:
        with open(target, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(text)


@contextmanager
def _blame(name: str, path: str) -> Iterator[None]:
    """Attach an input error to the file that caused it."""

    try:
        yield
    except TestbenchError as exc:
        _annotate(path, f"{name}: {exc}", getattr(exc, "line", None))
        raise _Reported from exc


def _merge_junit(documents: list[str]) -> str:
    """Join single-suite JUnit documents under one root."""

    suites = [document.split("\n", 2)[2].removesuffix("</testsuites>\n") for document in documents]
    return '<?xml version="1.0" encoding="UTF-8"?>\n<testsuites>\n' + "".join(suites) + "</testsuites>\n"


def _rule_proof(policy, suite) -> tuple[bool, str]:
    """Say which rules the suite never sees reject a response on their own."""

    rules = [rule.rule_id for rule in policy.rules]
    gate = witness_gate(policy, suite, rules)
    if gate["ready"]:
        return True, "Every rule rejects at least one case on its own and passes another.\n"
    lines = []
    for key, text in (("missing_isolated_negative", "No case is rejected by this rule alone"),
                      ("missing_applicable_positive", "No case passes this rule while it applies")):
        lines.extend(f"- {text}: `{rule}`\n" for rule in gate[key])
    return False, "**Unproven rules**\n\n" + "".join(lines)


def run() -> bool:
    policy_path, response_path, suite_path, junit_path = (
        os.environ.get(f"TESTBENCH_{name}", "") for name in ("POLICY", "RESPONSE", "SUITE", "JUNIT"))
    prove_rules = _flag("PROVE_RULES")
    if not policy_path:
        raise ActionInputError("policy is required.")
    if not response_path and not suite_path:
        raise ActionInputError("Give response, suite or both.")
    if prove_rules and not suite_path:
        raise ActionInputError("prove-rules needs a suite.")
    if junit_path and Path(junit_path).resolve() in {
            Path(path).resolve() for path in (policy_path, response_path, suite_path) if path}:
        raise ActionInputError("junit must not overwrite an input file.")

    with _blame("policy", policy_path):
        policy = validate_policy(load_json(policy_path))
    passed, reports, junit = True, [], []
    if response_path:
        with _blame("response", response_path):
            result = evaluate_response(policy, load_json(response_path))
        reports.append((render_evaluation(result, "text"), render_evaluation(result, "markdown")))
        junit.append(render_evaluation(result, "junit"))
        if not result["passed"]:
            passed = False
            _annotate(response_path, reports[-1][0].strip())
    if suite_path:
        with _blame("suite", suite_path):
            suite = load_json(suite_path)
            report = evaluate_suite(policy, suite)
        reports.append((render_suite(report, "text"), render_suite(report, "markdown")))
        junit.append(render_suite(report, "junit"))
        if report["mismatch_count"]:
            passed = False
            _annotate(suite_path, reports[-1][0].strip())
        if prove_rules:
            proven, text = _rule_proof(policy, suite)
            reports.append((text, text))
            if not proven:
                passed = False
                _annotate(suite_path, text.replace("*", "").strip())
    for text, markdown in reports:
        print(text)
        _append("GITHUB_STEP_SUMMARY", markdown + "\n")
    if junit_path:
        write_text(junit_path, _merge_junit(junit))
    return passed


def main() -> int:
    # Windows runners pipe the log through a legacy code page that cannot hold every path.
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    passed = False
    try:
        strict = _flag("STRICT")
        passed = run()
        return 0 if passed or not strict else 1
    except _Reported:
        return 2
    except TestbenchError as exc:
        print(f"::error::{_escape(f'{exc.code}: {exc}')}")
        return 2
    finally:
        _append("GITHUB_OUTPUT", f"passed={'true' if passed else 'false'}\n")


if __name__ == "__main__":
    raise SystemExit(main())
