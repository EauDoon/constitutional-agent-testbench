"""Readable and CI-native views of an evaluation or a suite report.

The JSON report stays the contract. These views are derived from it, name only
rules, paths, case IDs and reason codes, and never copy a response value.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from xml.sax.saxutils import quoteattr

from .workflow import WorkflowInputError

FORMATS = ("json", "text", "markdown", "junit")

REASON_TEXT = {
    "RULE_SATISFIED": "satisfied",
    "RULE_NOT_APPLICABLE": "guard not met, rule skipped",
    "FIELD_MISSING": "required field is missing",
    "VALUE_NOT_EQUAL": "value differs from the declared value",
    "VALUE_NOT_ALLOWED": "value is outside the allowed set",
    "VALUE_NOT_FALSE": "value is not the boolean false",
    "VALUE_NOT_EMPTY_LIST": "value is not an empty array",
    "VALUE_WRONG_TYPE": "value has the wrong JSON type",
    "VALUE_OUT_OF_RANGE": "value is not a number inside the range",
    "VALUE_LENGTH_OUT_OF_RANGE": "length is outside the range",
    "VALUE_COMPARISON_FAILED": "comparison with the other field failed",
    "VALUE_ITEM_FAILED": "not an array, or an item broke the item rule",
}


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _rule_state(row: Mapping[str, Any]) -> str:
    if not row["passed"]:
        return "fail"
    return "skip" if row["reason_code"] == "RULE_NOT_APPLICABLE" else "pass"


def _columns(rows: list[tuple[str, ...]]) -> list[str]:
    widths = [max(len(row[index]) for row in rows) for index in range(len(rows[0]) - 1)]
    return ["  " + "  ".join([*(cell.ljust(width) for cell, width in zip(row, widths)), row[-1]])
            for row in rows]


def _evaluation_headline(result: Mapping[str, Any]) -> str:
    rules = result["rule_results"]
    failed = sum(not row["passed"] for row in rules)
    if failed:
        return f"FAIL {result['policy_id']}: {failed} of {_count(len(rules), 'rule')} failed"
    return f"PASS {result['policy_id']}: {_count(len(rules), 'rule')} checked"


def _case_problem(case: Mapping[str, Any]) -> str:
    """Say why one case missed its expectation, without response values."""

    evaluation = case["evaluation"]
    parts = []
    if evaluation["passed"] != case["expected_passed"]:
        wanted, got = (("pass", "fail") if case["expected_passed"] else ("fail", "pass"))
        parts.append(f"expected {wanted}, got {got}")
    parts.extend(f"{row['rule_id']} {row['reason_code']}" for row in evaluation["rule_results"]
                 if not row["passed"] and case["expected_passed"])
    if case.get("rule_assertion_mismatches"):
        parts.append("rule expectations differ: " + ", ".join(case["rule_assertion_mismatches"]))
    return "; ".join(parts)


def _suite_headline(report: Mapping[str, Any]) -> str:
    total, wrong = report["case_count"], report["mismatch_count"]
    if wrong:
        return (f"FAIL {report['policy_id']}: {wrong} of {_count(total, 'case')} "
                "did not match the expected result")
    return f"PASS {report['policy_id']}: {_count(total, 'case')} matched the expected result"


def _suite_rows(report: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    ordered = sorted(report["cases"], key=lambda case: case["matches_expectation"])
    return [("ok" if case["matches_expectation"] else "wrong", case["case_id"],
             "accepted" if case["matches_expectation"] and case["evaluation"]["passed"]
             else "rejected as expected" if case["matches_expectation"] else _case_problem(case))
            for case in ordered]


def _junit(name: str, rows: list[tuple[str, str, str | None]]) -> str:
    """Render ``(classname, name, failure message or None)`` rows as JUnit XML."""

    failures = sum(message is not None for _, _, message in rows)
    counts = f'tests="{len(rows)}" failures="{failures}" errors="0" skipped="0"'
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', f"<testsuites {counts}>",
             f"  <testsuite name={quoteattr(name)} {counts}>"]
    for classname, test, message in rows:
        opening = f"    <testcase classname={quoteattr(classname)} name={quoteattr(test)}"
        if message is None:
            lines.append(opening + "/>")
        else:
            lines.extend([opening + ">", f"      <failure message={quoteattr(message)}/>",
                          "    </testcase>"])
    return "\n".join([*lines, "  </testsuite>", "</testsuites>"]) + "\n"


def _markdown(headline: str, header: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    # Every cell is a validated identifier, path or fixed phrase, so none can
    # hold a pipe, backtick or newline.
    return "\n".join([f"### {headline}", "", f"| {' | '.join(header)} |",
                      "|" + " --- |" * len(header),
                      *(f"| {' | '.join(row)} |" for row in rows)]) + "\n"


def _require_style(style: str) -> None:
    if style not in FORMATS[1:]:
        raise WorkflowInputError("The report style must be text, markdown or junit.")


def render_evaluation(result: Mapping[str, Any], style: str) -> str:
    """Render one ``evaluate`` result as text, markdown or junit."""

    _require_style(style)
    rows = sorted(result["rule_results"], key=lambda row: row["passed"])
    if style == "junit":
        return _junit(result["policy_id"], [
            (row["path"], row["rule_id"],
             None if row["passed"] else f"{row['reason_code']}: {REASON_TEXT[row['reason_code']]}")
            for row in result["rule_results"]])
    headline = _evaluation_headline(result)
    if style == "markdown":
        return _markdown(headline, ("Result", "Rule", "Path", "Reason"), [
            (_rule_state(row), f"`{row['rule_id']}`", f"`{row['path']}`",
             f"`{row['reason_code']}` {REASON_TEXT[row['reason_code']]}") for row in rows])
    return "\n".join([headline, *_columns([
        (_rule_state(row), row["rule_id"], row["path"], REASON_TEXT[row["reason_code"]])
        for row in rows])]) + "\n"


def render_suite(report: Mapping[str, Any], style: str) -> str:
    """Render one ``run-suite`` report as text, markdown or junit."""

    _require_style(style)
    if style == "junit":
        return _junit(report["policy_id"], [
            (report["policy_id"], case["case_id"],
             None if case["matches_expectation"] else _case_problem(case))
            for case in report["cases"]])
    headline, rows = _suite_headline(report), _suite_rows(report)
    if style == "markdown":
        return _markdown(headline, ("Result", "Case", "Detail"),
                         [(state, f"`{case}`", detail) for state, case, detail in rows])
    return "\n".join([headline, *_columns(rows)]) + "\n"
